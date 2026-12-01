"""The filters api-investigator gives mitmdump are options the installed mitmproxy knows and applies (Issue #301).

mitmdump is run only with `--options` and with `-r` on a capture file the test
writes from mitmproxy's test helpers. No proxy is started, nothing is written
with `-w` and no traffic is recorded.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.mitmdump import (
    analyze_command,
    mitmdump_option_names,
    proxy_start_command,
    run_analyze,
    set_option_names,
    write_flows,
)

# A request line of `mitmdump -r ... --set flow_detail=1` for a flow written by write_flows
REQUEST_LINE_MARK = "http://"


@pytest.fixture(scope="module")
def known_options() -> set[str]:
    return mitmdump_option_names()


@pytest.fixture
def capture_file(tmp_path: Path) -> Path:
    path = tmp_path / "traffic.flow"
    write_flows(path)
    return path


def _request_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if REQUEST_LINE_MARK in line]


class TestOptionNamesAreKnown:
    """mitmdump silently drops a `--set` name it does not know, so each name is checked against its list."""

    def test_capture_command(self, known_options: set[str]) -> None:
        names = set_option_names(proxy_start_command("note.com"))

        assert names
        assert set(names) <= known_options

    def test_analyze_command(self, capture_file: Path, known_options: set[str]) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "note.com", "--method", "POST"])
        names = set_option_names(cmd)

        assert names
        assert set(names) <= known_options


class TestAnalyzeReadsCaptureFile:
    """analyze shows only the flows matching --domain and --method."""

    def test_domain_and_method(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "note.com", "--method", "POST"])

        assert result.exit_code == 0, result.output
        lines = _request_lines(result.stdout)
        assert len(lines) == 1
        assert "POST http://note.com:" in lines[0]
        assert "/note.com-POST" in lines[0]

    def test_domain_only(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "note.com"])

        assert result.exit_code == 0, result.output
        lines = _request_lines(result.stdout)
        assert [line.rsplit("/", 1)[1] for line in lines] == ["note.com-GET", "note.com-POST"]

    def test_no_filter_shows_every_flow(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file)])

        assert result.exit_code == 0, result.output
        assert len(_request_lines(result.stdout)) == 3

    def test_invalid_filter_is_an_error(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "(("])

        assert result.exit_code == 1
        assert "Invalid filter expression" in result.stderr
