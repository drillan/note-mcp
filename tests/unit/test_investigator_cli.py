"""Tests for the investigator CLI's analyze and export commands (Issue #301, #394).

subprocess.run is patched, so no mitmdump is started. export reads a capture
file written from mitmproxy's test helpers.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from note_mcp.investigator.cli import app
from note_mcp.investigator.filters import domain_filter_expression
from tests.mitmdump import SET_FLAG, analyze_command, set_option_names, write_flows

NO_MATCH_MESSAGE = "No matching requests found."
# The detail level analyze asks for with --body: bodies are printed without being cut
FULL_DETAIL = "flow_detail=4"


@pytest.fixture
def capture_file(tmp_path: Path) -> Path:
    """An existing capture file; its content is not read because mitmdump is patched."""
    path = tmp_path / "traffic.flow"
    path.write_bytes(b"")
    return path


class TestCaptureRequiresFileSession:
    """capture restores no keyring session: without the file session's location it starts nothing (Issue #405)."""

    def test_without_file_session_exits_before_proxy_and_browser(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("USE_FILE_SESSION", raising=False)

        with (
            patch("note_mcp.investigator.core.ProxyManager.start") as proxy_start,
            patch("playwright.async_api.async_playwright") as async_playwright,
        ):
            result = CliRunner().invoke(app, ["capture", "--output", str(tmp_path / "traffic.flow")])

        assert result.exit_code == 1
        assert "USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>" in result.output
        proxy_start.assert_not_called()
        async_playwright.assert_not_called()


class TestAnalyzeFilter:
    """--domain and --method become mitmdump's display filter, joined with ' & '."""

    def test_domain_and_method_are_joined_into_the_dumper_filter(self, capture_file: Path) -> None:
        cmd, result = analyze_command([str(capture_file), "--domain", "api.note.com", "--method", "post"])

        assert result.exit_code == 0
        index = cmd.index(f"dumper_filter={domain_filter_expression('api.note.com')} & ~m POST")
        assert cmd[index - 1] == SET_FLAG
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_domain_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert f"dumper_filter={domain_filter_expression('api.note.com')}" in cmd
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_method_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--method", "get"])

        assert "dumper_filter=~m GET" in cmd
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_no_filter_sets_no_option(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file)])

        assert set_option_names(cmd) == []


class TestAnalyzeBody:
    """--body asks mitmdump to print request and response bodies without cutting them."""

    def test_body_sets_full_detail(self, capture_file: Path) -> None:
        cmd, result = analyze_command([str(capture_file), "--body"])

        assert result.exit_code == 0
        index = cmd.index(FULL_DETAIL)
        assert cmd[index - 1] == SET_FLAG
        assert set_option_names(cmd) == ["flow_detail"]

    def test_without_body_the_detail_is_not_set(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert "flow_detail" not in set_option_names(cmd)


class TestAnalyzeRunsMitmdump:
    """analyze runs mitmdump through `uv run`, as the capture and get_traffic do."""

    def test_runs_uv_run_mitmdump(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file)])

        assert cmd[:3] == ["uv", "run", "mitmdump"]

    def test_missing_uv_is_an_error(self, capture_file: Path) -> None:
        with patch("note_mcp.investigator.cli.subprocess.run", side_effect=FileNotFoundError("uv")):
            result = CliRunner().invoke(app, ["analyze", str(capture_file)])

        assert result.exit_code == 1
        assert "uv not found" in result.stderr


class TestAnalyzeMitmdumpFailure:
    """A non-zero exit of mitmdump is an error, not "no matching requests"."""

    def test_non_zero_exit_reports_exit_code_and_stderr(self, capture_file: Path) -> None:
        _, result = analyze_command(
            [str(capture_file), "--method", "(("],
            stderr="mitmdump: Invalid filter expression: '~m (('\n",
            returncode=1,
        )

        assert result.exit_code == 1
        assert "exit code 1" in result.stderr
        assert "Invalid filter expression: '~m (('" in result.stderr
        assert NO_MATCH_MESSAGE not in result.output

    def test_zero_exit_without_output_is_no_match(self, capture_file: Path) -> None:
        _, result = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert result.exit_code == 0
        assert NO_MATCH_MESSAGE in result.output


class TestExportDomain:
    """export --domain keeps the flows whose host contains the text as is, ignoring case, as analyze does."""

    @staticmethod
    def _exported_paths(tmp_path: Path, domain: str) -> list[str]:
        flows = tmp_path / "traffic.flow"
        write_flows(flows)
        output = tmp_path / "out.json"

        result = CliRunner().invoke(app, ["export", str(flows), "--output", str(output), "--domain", domain])

        assert result.exit_code == 0, result.output
        exported = json.loads(output.read_text(encoding="utf-8"))
        return [entry["request"]["url"].rsplit("/", 1)[1] for entry in exported]

    def test_dot_matches_only_a_dot(self, tmp_path: Path) -> None:
        assert self._exported_paths(tmp_path, "api.note.com") == ["api.note.com-GET"]

    def test_host_containing_the_text(self, tmp_path: Path) -> None:
        assert self._exported_paths(tmp_path, "note.com") == ["note.com-GET", "note.com-POST", "api.note.com-GET"]

    def test_ignores_case(self, tmp_path: Path) -> None:
        assert self._exported_paths(tmp_path, "API.NOTE.COM") == ["api.note.com-GET"]
