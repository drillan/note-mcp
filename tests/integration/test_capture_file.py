"""Tests for the capture file: whole URLs and its mode (Issue #440), one entry per flow (Issue #444).

get_traffic reads files the tests write. Neither mitmdump nor the proxy is
started: ProxyManager.start runs with Popen and the port check patched, and the
file is written with mitmproxy's Save addon, which handles mitmdump's `-w`.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from mitmproxy.addons.save import Save
from mitmproxy.flow import Error, Flow
from mitmproxy.http import HTTPFlow
from mitmproxy.test import taddons, tflow

from note_mcp.investigator.core import CaptureSession
from tests.mitmdump import proxy_start_command, save_flows

LONG_QUERY_END = "is_temp_saved=true"
LONG_PATH = f"/api/v1/text_notes/draft_save?id=12345678&padding={'x' * 300}&{LONG_QUERY_END}"
# Terminal widths; mitmdump's output with flow_detail=1 cuts the URL at max(width - 25, 50) characters
TERMINAL_WIDTHS = ("40", "80", "1000")


def _http_flow(
    path: str, *, method: str = "GET", resp: bool = True, err: bool = False, error_message: str | None = None
) -> HTTPFlow:
    flow = tflow.tflow(resp=resp, err=err)
    flow.request.host = "note.com"
    flow.request.port = 80
    flow.request.method = method
    flow.request.path = path
    if error_message is not None:
        flow.error = Error(error_message)
    return flow


def _session(path: Path, flows: Sequence[Flow]) -> CaptureSession:
    """Return a session whose capture file holds flows."""
    save_flows(path, flows)
    session = CaptureSession()
    session.proxy.output_file = path
    return session


class TestGetTrafficUrl:
    """The URL is returned and searched in full, whatever the terminal's width."""

    @pytest.mark.parametrize("width", TERMINAL_WIDTHS)
    def test_a_long_url_is_whole_and_its_end_matches(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, width: str
    ) -> None:
        monkeypatch.setenv("COLUMNS", width)
        session = _session(tmp_path / "c.flow", [_http_flow(LONG_PATH), _http_flow("/other")])

        assert session.get_traffic(LONG_QUERY_END) == [
            {"method": "GET", "url": f"http://note.com{LONG_PATH}", "status": 200}
        ]

    def test_a_space_does_not_cut_the_url(self, tmp_path: Path) -> None:
        http2 = _http_flow("/c d")
        http2.request.http_version = "HTTP/2.0"
        session = _session(tmp_path / "c.flow", [_http_flow("/a b"), http2])

        assert [entry["url"] for entry in session.get_traffic()] == ["http://note.com/a b", "http://note.com/c d"]


class TestGetTrafficEntries:
    """Which flows give an entry is as it was before Issue #440."""

    def test_methods_and_flows_without_a_response(self, tmp_path: Path) -> None:
        flows = [_http_flow(f"/{m}", method=m) for m in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS")]
        flows += [_http_flow("/unanswered", resp=False), _http_flow("/error", resp=False, err=True)]

        traffic = _session(tmp_path / "c.flow", flows).get_traffic()

        assert [(entry["method"], entry["url"].rsplit("/", 1)[1], entry["status"]) for entry in traffic] == [
            ("GET", "GET", 200),
            ("POST", "POST", 200),
            ("PUT", "PUT", 200),
            ("DELETE", "DELETE", 200),
            ("PATCH", "PATCH", 200),
            ("GET", "error", 0),
        ]

    def test_pattern_is_case_sensitive(self, tmp_path: Path) -> None:
        session = _session(tmp_path / "c.flow", [_http_flow("/Notes")])

        assert session.get_traffic("notes") == []
        assert len(session.get_traffic("Notes")) == 1

    def test_flows_other_than_http_give_no_entry_and_a_websocket_gives_one(self, tmp_path: Path) -> None:
        websocket = tflow.twebsocketflow()
        # Set here because twebsocketflow(err=True) leaves error None
        websocket.error = Error("connection lost")
        flows = [tflow.ttcpflow(err=True), tflow.tudpflow(), tflow.tdnsflow(resp=True), websocket]

        traffic = _session(tmp_path / "c.flow", flows).get_traffic()

        assert traffic == [{"method": "GET", "url": "http://example.com/ws", "status": 101}]


class TestGetTrafficStatus:
    """A flow gives one entry, whose status comes only from its response (Issue #444)."""

    @pytest.mark.parametrize("message", ["connection lost", "got 502 from upstream"])
    def test_a_response_and_an_error_are_one_entry(self, tmp_path: Path, message: str) -> None:
        flows = [_http_flow("/both", error_message=message), _http_flow("/next")]

        traffic = _session(tmp_path / "c.flow", flows).get_traffic()

        assert traffic == [
            {"method": "GET", "url": "http://note.com/both", "status": 200},
            {"method": "GET", "url": "http://note.com/next", "status": 200},
        ]

    @pytest.mark.parametrize(
        "message",
        ["got 502 from upstream", "lost\n127.0.0.1:1: GET http://note.com/fake HTTP/2.0\n << 200 OK"],
    )
    def test_an_error_message_gives_no_status_and_no_entry(self, tmp_path: Path, message: str) -> None:
        flows = [_http_flow("/error", resp=False, error_message=message)]

        traffic = _session(tmp_path / "c.flow", flows).get_traffic()

        assert traffic == [{"method": "GET", "url": "http://note.com/error", "status": 0}]


class TestGetTrafficUnreadableFile:
    """A file that cannot be read to its end is an error, not a shorter list."""

    @pytest.mark.parametrize("flow_count", [1, 3])
    def test_partly_written_last_flow_raises(self, tmp_path: Path, flow_count: int) -> None:
        path = tmp_path / "c.flow"
        session = _session(path, [_http_flow("/a")] * flow_count)
        path.write_bytes(path.read_bytes()[:-50])

        with pytest.raises(RuntimeError, match="^Failed reading .*c.flow: FlowReadException: "):
            session.get_traffic()

    def test_flow_without_a_request_raises(self, tmp_path: Path) -> None:
        # FlowReader lets the KeyError of such a flow through instead of raising FlowReadException
        path = tmp_path / "c.flow"
        session = _session(path, [_http_flow("/a"), _http_flow("/b")])
        before, separator, after = path.read_bytes().rpartition(b"7:request;")
        assert separator
        path.write_bytes(before + b"7:reqXest;" + after)

        with pytest.raises(RuntimeError, match="^Failed reading .*c.flow: KeyError: "):
            session.get_traffic()

    def test_directory_raises(self, tmp_path: Path) -> None:
        session = CaptureSession()
        session.proxy.output_file = tmp_path

        with pytest.raises(RuntimeError, match="^Failed reading .*: IsADirectoryError: "):
            session.get_traffic()

    def test_url_that_is_not_utf8_raises(self, tmp_path: Path) -> None:
        flow = _http_flow("/a")
        flow.request.data.path = b"/\xff"

        with pytest.raises(RuntimeError, match="not valid UTF-8"):
            _session(tmp_path / "c.flow", [flow]).get_traffic()


@pytest.fixture
def set_umask() -> Iterator[Callable[[int], None]]:
    """Change the process umask for one test and restore it afterwards."""
    original = os.umask(0o022)

    def change(mask: int) -> None:
        os.umask(mask)

    try:
        yield change
    finally:
        os.umask(original)


@pytest.mark.skipif(os.name != "posix", reason="checks POSIX modes")
class TestCaptureFileMode:
    """mitmdump writes to the 600 file ProxyManager.start made, however the path is spelled."""

    @staticmethod
    def _write_as_mitmdump(cmd: list[str]) -> None:
        save = Save()
        with taddons.context(save) as context:
            context.configure(save, save_stream_file=cmd[cmd.index("-w") + 1])
            flow = _http_flow("/a")
            save.request(flow)
            save.response(flow)
            save.done()

    # "+" first means append to mitmdump, "~" the home directory and "%" strftime
    # A directory made with umask 0o277 cannot hold files, so "new/" is not tried with it
    @pytest.mark.parametrize(
        ("umask", "name"),
        [
            (0o000, "c.flow"),
            (0o022, "c.flow"),
            (0o277, "c.flow"),
            (0o022, "+c.flow"),
            (0o022, "~c.flow"),
            (0o022, "%Y.flow"),
            (0o022, "new/c.flow"),
        ],
    )
    def test_written_file_is_600(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        set_umask: Callable[[int], None],
        umask: int,
        name: str,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        set_umask(umask)

        self._write_as_mitmdump(proxy_start_command(None, Path(name)))

        files = [path for path in tmp_path.rglob("*") if path.is_file()]
        assert files == [tmp_path / name]
        assert files[0].stat().st_size > 0
        assert stat.S_IMODE(files[0].stat().st_mode) == 0o600

    def test_an_existing_644_file_is_replaced_by_a_600_file(self, tmp_path: Path) -> None:
        path = tmp_path / "c.flow"
        path.write_bytes(b"old")
        path.chmod(0o644)

        with path.open("rb") as old_reader:
            self._write_as_mitmdump(proxy_start_command(None, path))

            assert old_reader.read() == b"old"
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.stat().st_size > len(b"old")
