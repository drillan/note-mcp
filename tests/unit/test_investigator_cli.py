"""Tests for the investigator CLI's analyze and export commands (Issue #301, #394, #401, #440, #447).

analyze and export read capture files written from mitmproxy's test helpers. No
mitmdump is started and no traffic is recorded.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import get_type_hints
from unittest.mock import patch

import pytest
from mitmproxy import io as mitmproxy_io
from mitmproxy.exceptions import FlowReadException
from mitmproxy.flow import Flow
from mitmproxy.http import HTTPFlow
from mitmproxy.test import tflow
from typer.testing import CliRunner

from note_mcp.investigator.cli import app, capture
from tests.mitmdump import FLOWS, rename_last_key, run_analyze, write_flows

NO_MATCH_MESSAGE = "No matching requests found."
# Keys of a flow whose loss makes FlowReader raise KeyError and AssertionError instead of FlowReadException
BROKEN_KEYS = ("request", "backup")
# Text of a body that looks like what analyze shows for a flow
LOOKALIKE_BODY = (
    "127.0.0.1:22: GET http://note.com:22/fake\n << 200 OK 7b\n\n127.0.0.1:22: GET http://note.com:22/fake2"
)
LONG_QUERY_END = "is_temp_saved=true"
LONG_PATH = f"/api/v1/text_notes/draft_save?id=12345678&padding={'x' * 300}&{LONG_QUERY_END}"
# Terminal widths; mitmdump cuts the URL at max(width - 25, 50) characters
TERMINAL_WIDTHS = ("40", "80", "1000")


@pytest.fixture
def capture_file(tmp_path: Path) -> Path:
    """A capture file with the flows of FLOWS."""
    path = tmp_path / "traffic.flow"
    write_flows(path)
    return path


def _http_flow(path: str, *, method: str = "GET", request_body: str = "", response_body: str = "") -> HTTPFlow:
    flow = tflow.tflow(resp=True)
    assert flow.response is not None
    flow.request.host = "note.com"
    flow.request.method = method
    flow.request.path = path
    flow.request.text = request_body
    flow.response.text = response_body
    return flow


def _write(tmp_path: Path, flows: Sequence[Flow]) -> str:
    path = tmp_path / "custom.flow"
    with path.open("wb") as file:
        writer = mitmproxy_io.FlowWriter(file)
        for flow in flows:
            writer.add(flow)
    return str(path)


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


class TestCaptureHelp:
    def test_domain_examples_are_the_host_of_the_api(self) -> None:
        """note.com's API is at https://note.com/api/…, which api.note.com does not record (Issue #504)."""
        # Not the output of --help: rich wraps and styles it depending on the terminal
        option = get_type_hints(capture, include_extras=True)["domain"].__metadata__[0]

        assert "'note.com'" in option.help
        assert capture.__doc__ is not None
        assert "capture --domain note.com" in capture.__doc__


class TestAnalyzeMethod:
    """--method keeps the flows with exactly that method, ignoring case, as investigator_analyze does."""

    def test_ignores_case(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--method", "post"])

        assert result.exit_code == 0, result.output
        assert "Found 2 matching request(s):" in result.stdout

    @pytest.mark.parametrize("method", ["GET|POST", "P.ST", "POS", "OST", "((", ".*"])
    def test_anything_but_the_whole_method_matches_nothing(self, capture_file: Path, method: str) -> None:
        result = run_analyze([str(capture_file), "--method", method])

        assert result.exit_code == 0, result.output
        assert NO_MATCH_MESSAGE in result.stdout

    def test_metacharacters_match_themselves(self, tmp_path: Path) -> None:
        file = _write(tmp_path, [_http_flow("/custom", method="M+X"), _http_flow("/other", method="MMX")])

        result = run_analyze([file, "--method", "m+x"])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout
        assert "/custom" in result.stdout

    def test_a_flow_without_a_method_does_not_match(self, tmp_path: Path) -> None:
        file = _write(tmp_path, [tflow.ttcpflow(), _http_flow("/get")])

        result = run_analyze([file, "--method", "GET"])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout


class TestAnalyzeCount:
    """N of "Found N matching request(s)" is the number of flows shown."""

    @pytest.mark.parametrize("options", [[], ["--body"]])
    def test_counts_flows(self, capture_file: Path, options: list[str]) -> None:
        result = run_analyze([str(capture_file), *options])

        assert result.exit_code == 0, result.output
        assert f"Found {len(FLOWS)} matching request(s):" in result.stdout

    @pytest.mark.parametrize("options", [[], ["--body"]])
    def test_a_websocket_flow_is_one_flow(self, tmp_path: Path, options: list[str]) -> None:
        result = run_analyze([_write(tmp_path, [tflow.twebsocketflow()]), *options])

        assert result.exit_code == 0, result.output
        assert "WebSocket text message" in result.stdout
        assert "Found 1 matching request(s):" in result.stdout

    def test_a_flow_with_an_error_is_shown(self, tmp_path: Path) -> None:
        result = run_analyze([_write(tmp_path, [tflow.tflow(err=True)])])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout

    def test_bodies_that_look_like_flows_are_not_counted(self, tmp_path: Path) -> None:
        flows = [_http_flow(f"/{n}", request_body=LOOKALIKE_BODY, response_body=LOOKALIKE_BODY) for n in range(2)]

        result = run_analyze([_write(tmp_path, flows), "--body"])

        assert result.exit_code == 0, result.output
        assert "Found 2 matching request(s):" in result.stdout


class TestAnalyzePattern:
    """--pattern keeps or drops whole flows, by the text shown for each."""

    def test_shows_every_line_of_a_matching_flow_and_none_of_the_others(self, tmp_path: Path) -> None:
        flows = [
            _http_flow("/first", request_body="first-request", response_body=f"first line\nNEEDLE\n{LOOKALIKE_BODY}"),
            _http_flow("/second", request_body="second-request", response_body=LOOKALIKE_BODY),
        ]

        result = run_analyze([_write(tmp_path, flows), "--body", "--pattern", "needle"])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout
        for shown in ("/first", "header: qvalue", "first-request", "header-response: svalue", "first line", "fake2"):
            assert shown in result.stdout
        assert "second" not in result.stdout

    def test_request_line_match_also_shows_the_response_line(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--pattern", "example.org"])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout
        assert "<< 200 OK" in result.stdout

    @pytest.mark.parametrize("pattern", ["request-body", "qvalue"])
    def test_headers_and_bodies_are_searched_only_with_body(self, capture_file: Path, pattern: str) -> None:
        without_body = run_analyze([str(capture_file), "--pattern", pattern])
        with_body = run_analyze([str(capture_file), "--pattern", pattern, "--body"])

        assert NO_MATCH_MESSAGE in without_body.stdout
        assert f"Found {len(FLOWS)} matching request(s):" in with_body.stdout

    def test_anchors_match_at_each_line(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--pattern", "/note.com-POST$"])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout

    def test_alternation(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--pattern", "example|apix"])

        assert result.exit_code == 0, result.output
        assert "Found 2 matching request(s):" in result.stdout

    def test_invalid_pattern_is_an_error(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file), "--pattern", "(("])

        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit)
        assert "Invalid --pattern '(('" in result.stderr
        assert NO_MATCH_MESSAGE not in result.output


class TestAnalyzeUrl:
    """The URL is shown and searched in full, whatever the terminal's width."""

    @pytest.mark.parametrize("width", TERMINAL_WIDTHS)
    def test_the_end_of_a_long_query_matches(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, width: str) -> None:
        monkeypatch.setenv("COLUMNS", width)

        result = run_analyze([_write(tmp_path, [_http_flow(LONG_PATH)]), "--pattern", LONG_QUERY_END])

        assert result.exit_code == 0, result.output
        assert "Found 1 matching request(s):" in result.stdout
        assert LONG_PATH in result.stdout

    @pytest.mark.parametrize("options", [[], ["--body"]])
    def test_the_output_does_not_depend_on_the_width(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, options: list[str]
    ) -> None:
        file = _write(tmp_path, [_http_flow(LONG_PATH, response_body="y" * 300)])
        outputs: set[str] = set()
        for width in TERMINAL_WIDTHS:
            monkeypatch.setenv("COLUMNS", width)
            outputs.add(run_analyze([file, *options]).stdout)

        assert len(outputs) == 1
        assert LONG_PATH in outputs.pop()

    def test_without_body_no_header_is_shown(self, capture_file: Path) -> None:
        result = run_analyze([str(capture_file)])

        assert result.exit_code == 0, result.output
        assert "qvalue" not in result.stdout
        assert "svalue" not in result.stdout

    def test_domain_matches_the_host_header_without_body(self, tmp_path: Path) -> None:
        flow = _http_flow("/by-header")
        flow.request.headers["Host"] = "api.example.org"

        result = run_analyze([_write(tmp_path, [flow]), "--domain", "api.example.org"])

        assert result.exit_code == 0, result.output
        assert "/by-header" in result.stdout


class TestAnalyzeUnreadableFile:
    """A file that cannot be read is an error, not "no matching requests"."""

    def test_not_a_capture_file(self, tmp_path: Path) -> None:
        path = tmp_path / "garbage.flow"
        path.write_bytes(b"not a flow file")

        self._assert_error(path)

    def test_a_file_cut_in_the_middle_shows_no_flow(self, capture_file: Path) -> None:
        capture_file.write_bytes(capture_file.read_bytes()[:-50])

        self._assert_error(capture_file)

    def test_a_directory(self, tmp_path: Path) -> None:
        self._assert_error(tmp_path)

    @pytest.mark.parametrize("key", BROKEN_KEYS)
    def test_a_flow_the_reader_fails_on_with_another_exception(self, capture_file: Path, key: str) -> None:
        rename_last_key(capture_file, key)

        self._assert_error(capture_file)

    def test_an_empty_capture_is_no_match(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.flow"
        path.write_bytes(b"")

        result = run_analyze([str(path)])

        assert result.exit_code == 0, result.output
        assert NO_MATCH_MESSAGE in result.stdout

    @staticmethod
    def _assert_error(path: Path) -> None:
        result = run_analyze([str(path)])

        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit)
        assert f"❌ Failed reading {path}: " in result.stderr
        assert NO_MATCH_MESSAGE not in result.output
        assert "Found" not in result.output


class TestOtherFailures:
    """Only a failure of the reading is reported as one (Issue #447)."""

    @pytest.mark.parametrize("error", [OSError("boom"), FlowReadException("boom"), RuntimeError("boom")])
    @pytest.mark.parametrize(
        ("target", "args"),
        [
            ("mitmproxy.addons.dumper.Dumper.response", ["analyze"]),
            ("mitmproxy.flowfilter.match", ["analyze", "--domain", "note.com"]),
            ("mitmproxy.flowfilter.match", ["export", "--domain", "note.com"]),
        ],
    )
    def test_a_failure_of_the_display_or_the_filter_is_raised(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capture_file: Path,
        target: str,
        args: list[str],
        error: Exception,
    ) -> None:
        def fail(*_: object) -> None:
            raise error

        monkeypatch.chdir(tmp_path)  # export writes traffic.json to the current directory by default
        monkeypatch.setattr(target, fail)

        result = CliRunner().invoke(app, [*args, str(capture_file)])

        assert result.exception is error
        assert "Failed reading" not in result.output
        assert not (tmp_path / "traffic.json").exists()

    @pytest.mark.parametrize("command", ["analyze", "export"])
    def test_missing_mitmproxy(self, monkeypatch: pytest.MonkeyPatch, capture_file: Path, command: str) -> None:
        monkeypatch.setitem(sys.modules, "mitmproxy", None)

        result = CliRunner().invoke(app, [command, str(capture_file)])

        assert result.exit_code == 1
        assert result.stderr == "❌ mitmproxy not installed. Run: uv sync --group dev\n"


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


class TestExportUnreadableFile:
    """export reports an unreadable capture as analyze does, and leaves the output alone (Issue #440)."""

    @pytest.mark.parametrize("existing", [False, True])
    @pytest.mark.parametrize("kind", ["garbage", "cut", "directory", *BROKEN_KEYS])
    def test_is_an_error_and_writes_nothing(
        self, tmp_path: Path, capture_file: Path, kind: str, existing: bool
    ) -> None:
        path = capture_file
        if kind in BROKEN_KEYS:
            rename_last_key(path, kind)
        elif kind == "garbage":
            path.write_bytes(b"not a flow file")
        elif kind == "cut":
            path.write_bytes(path.read_bytes()[:-50])
        else:
            path = tmp_path / "directory"
            path.mkdir()
        output = tmp_path / "out.json"
        if existing:
            output.write_text("old", encoding="utf-8")

        result = CliRunner().invoke(app, ["export", str(path), "--output", str(output)])

        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit)
        assert f"❌ Failed reading {path}: " in result.stderr
        assert "Exported" not in result.output
        if existing:
            assert output.read_text(encoding="utf-8") == "old"
        else:
            assert not output.exists()


@pytest.mark.skipif(os.name != "posix", reason="checks POSIX modes")
class TestExportMode:
    """The exported JSON holds headers such as cookies, so only its owner may use it (Issue #440)."""

    @pytest.mark.parametrize("existing", [False, True])
    def test_json_is_600(self, tmp_path: Path, capture_file: Path, existing: bool) -> None:
        output = tmp_path / "out.json"
        if existing:
            output.write_text("old", encoding="utf-8")
            output.chmod(0o644)

        result = CliRunner().invoke(app, ["export", str(capture_file), "--output", str(output)])

        assert result.exit_code == 0, result.output
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
        assert len(json.loads(output.read_text(encoding="utf-8"))) == len(FLOWS)

    def test_mode_failure_is_raised(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capture_file: Path) -> None:
        output = tmp_path / "out.json"

        def fchmod(fd: int, mode: int) -> None:
            raise PermissionError("denied")

        monkeypatch.setattr(os, "fchmod", fchmod)

        result = CliRunner().invoke(app, ["export", str(capture_file), "--output", str(output)])

        assert isinstance(result.exception, PermissionError)
        assert not output.exists()
