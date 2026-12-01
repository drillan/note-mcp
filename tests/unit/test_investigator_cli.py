"""Tests for the investigator CLI's analyze command (Issue #301).

subprocess.run is patched, so no mitmdump is started.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.mitmdump import SET_FLAG, analyze_command, set_option_names

NO_MATCH_MESSAGE = "No matching requests found."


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
        index = cmd.index("dumper_filter=~d api.note.com & ~m POST")
        assert cmd[index - 1] == SET_FLAG
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_domain_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert "dumper_filter=~d api.note.com" in cmd
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_method_only(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file), "--method", "get"])

        assert "dumper_filter=~m GET" in cmd
        assert set_option_names(cmd) == ["dumper_filter"]

    def test_no_filter_sets_no_option(self, capture_file: Path) -> None:
        cmd, _ = analyze_command([str(capture_file)])

        assert set_option_names(cmd) == []


class TestAnalyzeMitmdumpFailure:
    """A non-zero exit of mitmdump is an error, not "no matching requests"."""

    def test_non_zero_exit_reports_exit_code_and_stderr(self, capture_file: Path) -> None:
        _, result = analyze_command(
            [str(capture_file), "--domain", "(("],
            stderr="mitmdump: Invalid filter expression: '~d (('\n",
            returncode=1,
        )

        assert result.exit_code == 1
        assert "exit code 1" in result.stderr
        assert "Invalid filter expression: '~d (('" in result.stderr
        assert NO_MATCH_MESSAGE not in result.output

    def test_zero_exit_without_output_is_no_match(self, capture_file: Path) -> None:
        _, result = analyze_command([str(capture_file), "--domain", "api.note.com"])

        assert result.exit_code == 0
        assert NO_MATCH_MESSAGE in result.output
