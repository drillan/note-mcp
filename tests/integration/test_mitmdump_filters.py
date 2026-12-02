"""The filters api-investigator gives mitmdump are options the installed mitmproxy knows and applies (Issue #301, #401).

mitmdump is run only with `--options` and with `-r` on a capture file the test
writes from mitmproxy's test helpers. No proxy is started, nothing is written
with `-w` and no traffic is recorded.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.mitmdump import (
    FLOWS,
    REQUEST_BODY_FORMAT,
    RESPONSE_BODY_FORMAT,
    analyze_command,
    mitmdump_option_names,
    proxy_start_command,
    run_analyze,
    set_option_names,
    write_flows,
)

# A request line of `mitmdump -r ... --set flow_detail=1` for a flow written by write_flows
REQUEST_LINE_MARK = "http://"
NO_MATCH_MESSAGE = "No matching requests found."
FOUND_COUNT = re.compile(r"Found (\d+) matching request\(s\):")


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


def _request_paths(output: str) -> list[str]:
    """Return the last path segment ("<host>-<method>") of each request line."""
    return [line.rsplit("/", 1)[1] for line in _request_lines(output)]


class TestOptionNamesAreKnown:
    """mitmdump silently drops a `--set` name it does not know, so each name is checked against its list."""

    def test_capture_command(self, known_options: set[str]) -> None:
        names = set_option_names(proxy_start_command("note.com"))

        assert names
        assert set(names) <= known_options

    def test_analyze_command(self, capture_file: Path, known_options: set[str]) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "note.com", "--method", "POST", "--body"])
        names = set_option_names(cmd)

        assert set(names) == {"dumper_filter", "flow_detail"}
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
        assert _request_paths(result.stdout) == ["note.com-GET", "note.com-POST", "api.note.com-GET"]

    def test_dot_in_domain_matches_only_a_dot(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "api.note.com"])

        assert result.exit_code == 0, result.output
        assert _request_paths(result.stdout) == ["api.note.com-GET"]

    def test_domain_with_filter_syntax_characters(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "(("])

        assert result.exit_code == 0, result.output
        assert NO_MATCH_MESSAGE in result.stdout

    def test_method_with_filter_syntax_characters(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--method", "(("])

        assert result.exit_code == 0, result.output
        assert NO_MATCH_MESSAGE in result.stdout

    def test_no_filter_shows_every_flow(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file)])

        assert result.exit_code == 0, result.output
        assert len(_request_lines(result.stdout)) == len(FLOWS)
        found = FOUND_COUNT.search(result.stdout)
        assert found is not None
        assert found.group(1) == str(len(FLOWS))


class TestAnalyzeBody:
    """--body prints the request and response bodies of the flows shown."""

    def test_body_shows_bodies(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "api.note.com", "--body"])

        assert result.exit_code == 0, result.output
        flow_path = "/api.note.com-GET"
        assert REQUEST_BODY_FORMAT.format(path=flow_path) in result.stdout
        assert RESPONSE_BODY_FORMAT.format(path=flow_path) in result.stdout
        assert RESPONSE_BODY_FORMAT.format(path="/note.com-GET") not in result.stdout

    def test_without_body_no_body_is_shown(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "api.note.com"])

        assert result.exit_code == 0, result.output
        assert RESPONSE_BODY_FORMAT.format(path="/api.note.com-GET") not in result.stdout

    def test_body_found_count_is_the_flow_count(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--domain", "api.note.com", "--body"])

        assert result.exit_code == 0, result.output
        found = FOUND_COUNT.search(result.stdout)
        assert found is not None
        assert found.group(1) == "1"
        assert result.stdout.count(REQUEST_LINE_MARK) >= 1


class TestAnalyzePatternWithBody:
    """--pattern keeps whole flows, so --body lines that do not match stay (Issue #401)."""

    def test_pattern_matching_the_body_keeps_headers_and_request_line(self, capture_file: Path) -> None:
        body = RESPONSE_BODY_FORMAT.format(path="/api.note.com-GET")
        result = run_analyze([str(capture_file), "--pattern", re.escape(body), "--body"])

        assert result.exit_code == 0, result.output
        found = FOUND_COUNT.search(result.stdout)
        assert found is not None
        assert found.group(1) == "1"
        assert "GET http://api.note.com:" in result.stdout
        assert REQUEST_BODY_FORMAT.format(path="/api.note.com-GET") in result.stdout
        assert body in result.stdout
        assert RESPONSE_BODY_FORMAT.format(path="/note.com-GET") not in result.stdout
