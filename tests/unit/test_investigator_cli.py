"""Tests for the investigator CLI's analyze and export commands (Issue #301, #394, #401).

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
from note_mcp.investigator.filters import domain_filter_expression, method_filter_expression
from tests.mitmdump import SET_FLAG, analyze_command, set_option_names, write_flows

NO_MATCH_MESSAGE = "No matching requests found."
# The detail level analyze asks for with --body: bodies are printed without being cut
FULL_DETAIL = "flow_detail=4"
# Two flows as mitmdump prints them at the default flow_detail (request + response line each)
TWO_FLOWS_DEFAULT = (
    "127.0.0.1:22: GET http://note.com:22/note.com-GET\n"
    "           << 200 OK 26b\n"
    "127.0.0.1:22: POST http://example.org:22/example.org-POST\n"
    "           << 200 OK 30b\n"
)
# The same two flows with headers and bodies (flow_detail=4); the body of the GET holds "citation"
TWO_FLOWS_WITH_BODY = (
    "127.0.0.1:22: GET http://note.com:22/note.com-GET\n"
    "    header: qvalue\n"
    "\n"
    "    request-body-with-citation\n"
    "\n"
    " << 200 OK 26b\n"
    "    header-response: svalue\n"
    "\n"
    "    response-body/note.com-GET\n"
    "\n"
    "127.0.0.1:22: POST http://example.org:22/example.org-POST\n"
    "    header: qvalue\n"
    "\n"
    "    request-body/example.org-POST\n"
    "\n"
    " << 200 OK 30b\n"
    "    header-response: svalue\n"
    "\n"
    "    response-body/example.org-POST\n"
)


@pytest.fixture
def capture_file(tmp_path: Path) -> Path:
    """An existing capture file; its content is not read because mitmdump is patched."""
    path = tmp_path / "traffic.flow"
    path.write_bytes(b"")
    return path


class TestAnalyzeFilter:
    """--domain and --method become mitmdump's display filter, joined with ' & '."""

    def test_domain_and_method_are_joined_into_the_dumper_filter(self, capture_file: Path) -> None:
        cmd, result = analyze_command([str(capture_file), "--domain", "api.note.com", "--method", "post"])

        assert result.exit_code == 0
        joined = f"{domain_filter_expression('api.note.com')} & {method_filter_expression('post')}"
        index = cmd.index(f"dumper_filter={joined}")
        assert cmd[index - 1] == SET_FLAG
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_domain_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert f"dumper_filter={domain_filter_expression('api.note.com')}" in cmd
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_method_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--method", "get"])

        assert f"dumper_filter={method_filter_expression('get')}" in cmd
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
            [str(capture_file)],
            stderr="mitmdump: failed to read flows\n",
            returncode=1,
        )

        assert result.exit_code == 1
        assert "exit code 1" in result.stderr
        assert "failed to read flows" in result.stderr
        assert NO_MATCH_MESSAGE not in result.output

    def test_zero_exit_without_output_is_no_match(self, capture_file: Path) -> None:
        _, result = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert result.exit_code == 0
        assert NO_MATCH_MESSAGE in result.output


class TestAnalyzeFlowCountAndPattern:
    """Found N counts flows, and --pattern keeps whole flows (Issue #401)."""

    def test_found_counts_flows_not_output_lines(self, capture_file: Path) -> None:
        _, result = analyze_command([str(capture_file)], stdout=TWO_FLOWS_DEFAULT)

        assert result.exit_code == 0
        assert "Found 2 matching request(s):" in result.stdout
        assert result.stdout.count("http://") == 2

    def test_found_counts_flows_when_bodies_are_shown(self, capture_file: Path) -> None:
        _, result = analyze_command([str(capture_file), "--body"], stdout=TWO_FLOWS_WITH_BODY)

        assert result.exit_code == 0
        assert "Found 2 matching request(s):" in result.stdout

    def test_pattern_keeps_the_whole_flow_including_body_lines(self, capture_file: Path) -> None:
        _, result = analyze_command(
            [str(capture_file), "--pattern", "citation", "--body"],
            stdout=TWO_FLOWS_WITH_BODY,
        )

        assert result.exit_code == 0
        assert "Found 1 matching request(s):" in result.stdout
        assert "GET http://note.com:22/note.com-GET" in result.stdout
        assert "request-body-with-citation" in result.stdout
        assert "response-body/note.com-GET" in result.stdout
        assert "header: qvalue" in result.stdout
        assert "example.org" not in result.stdout

    def test_pattern_with_no_match_is_no_match(self, capture_file: Path) -> None:
        _, result = analyze_command(
            [str(capture_file), "--pattern", "does-not-appear"],
            stdout=TWO_FLOWS_DEFAULT,
        )

        assert result.exit_code == 0
        assert NO_MATCH_MESSAGE in result.stdout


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
