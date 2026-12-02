"""The filters api-investigator gives mitmdump are options the installed mitmproxy knows and applies (Issue #301).

mitmdump is run only with `--options` and with `-r` on a capture file the test
writes from mitmproxy's test helpers. No proxy is started, nothing is written
with `-w` and no traffic is recorded.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from note_mcp.investigator.core import PROXY_HOST
from tests.mitmdump import (
    FLOWS,
    REQUEST_BODY_FORMAT,
    RESPONSE_BODY_FORMAT,
    SET_FLAG,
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

        assert "listen_host" in names
        assert set(names) <= known_options

    def test_analyze_command(self, capture_file: Path, known_options: set[str]) -> None:
        cmd, _ = analyze_command([str(capture_file), "--domain", "note.com", "--method", "POST", "--body"])
        names = set_option_names(cmd)

        assert set(names) == {"dumper_filter", "flow_detail"}
        assert set(names) <= known_options


class TestCaptureListensOnLoopback:
    """The capture's proxy listens only on 127.0.0.1, not on every interface (Issue #405).

    `mitmdump --options` prints the defaults, not the values given with `--set`, so
    the address is read the way mitmproxy reads it: the `--mode` spec has no host,
    and mitmproxy's servers take `mode.listen_host(options.listen_host)`.
    """

    def test_mode_takes_listen_host(self) -> None:
        from mitmproxy.proxy.mode_specs import ProxyMode

        cmd = proxy_start_command(None)
        mode = ProxyMode.parse(cmd[cmd.index("--mode") + 1])
        values = dict(cmd[index + 1].split("=", 1) for index, element in enumerate(cmd) if element == SET_FLAG)

        assert mode.custom_listen_host is None
        assert mode.listen_host(values["listen_host"]) == PROXY_HOST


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

    def test_no_filter_shows_every_flow(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file)])

        assert result.exit_code == 0, result.output
        assert len(_request_lines(result.stdout)) == len(FLOWS)

    def test_invalid_filter_is_an_error(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--method", "(("])

        assert result.exit_code == 1
        assert "Invalid filter expression" in result.stderr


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
