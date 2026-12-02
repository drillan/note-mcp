"""Tests for the capture file: reading it with mitmdump and who may read it (Issue #440).

mitmdump is started only with `-r` on files the tests write. The proxy is never
started: ProxyManager.start runs with Popen and the port check patched, and the
file is written with mitmproxy's Save addon, which handles mitmdump's `-w`.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from mitmproxy import io as mitmproxy_io
from mitmproxy.addons.save import Save
from mitmproxy.flow import Flow
from mitmproxy.http import HTTPFlow
from mitmproxy.test import taddons, tflow

from note_mcp.investigator.core import CaptureSession
from tests.mitmdump import proxy_start_command

LONG_QUERY_END = "is_temp_saved=true"
LONG_PATH = f"/api/v1/text_notes/draft_save?id=12345678&padding={'x' * 300}&{LONG_QUERY_END}"
# Terminal widths; with flow_detail=1 mitmdump cuts the URL at max(width - 25, 50) characters
TERMINAL_WIDTHS = ("40", "80", "1000")


def _http_flow(path: str, *, method: str = "GET", resp: bool = True, err: bool = False) -> HTTPFlow:
    flow = tflow.tflow(resp=resp, err=err)
    flow.request.host = "note.com"
    flow.request.port = 80
    flow.request.method = method
    flow.request.path = path
    return flow


def _session(path: Path, flows: Sequence[Flow]) -> CaptureSession:
    """Return a session whose capture file holds flows."""
    with path.open("wb") as file:
        writer = mitmproxy_io.FlowWriter(file)
        for flow in flows:
            writer.add(flow)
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


class TestGetTrafficPartlyWrittenFile:
    """A file whose last flow is not written to its end is an error, not a shorter list."""

    @pytest.mark.parametrize("flow_count", [1, 3])
    def test_raises(self, tmp_path: Path, flow_count: int) -> None:
        path = tmp_path / "c.flow"
        session = _session(path, [_http_flow("/a")] * flow_count)
        path.write_bytes(path.read_bytes()[:-50])

        with pytest.raises(RuntimeError, match="mitmdump failed reading"):
            session.get_traffic()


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
