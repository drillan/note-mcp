"""Tests for read_flows, which analyze, export and get_traffic read a capture file with (Issue #447).

The files are written from mitmproxy's test helpers. No traffic is recorded.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from mitmproxy import io as mitmproxy_io
from mitmproxy.http import HTTPFlow

from note_mcp.investigator.flow_file import read_flows
from tests.mitmdump import FLOWS, rename_last_key, write_flows


@pytest.fixture
def capture_file(tmp_path: Path) -> Path:
    """A capture file with the flows of FLOWS."""
    path = tmp_path / "traffic.flow"
    write_flows(path)
    return path


def test_returns_every_flow_in_order(capture_file: Path) -> None:
    flows = read_flows(capture_file)

    assert [(f.request.host, f.request.method) for f in flows if isinstance(f, HTTPFlow)] == list(FLOWS)


def test_an_empty_file_has_no_flow(tmp_path: Path) -> None:
    path = tmp_path / "empty.flow"
    path.write_bytes(b"")

    assert read_flows(path) == []


@pytest.mark.parametrize(("key", "error"), [("request", KeyError), ("backup", AssertionError)])
def test_any_exception_of_the_reading_is_a_runtime_error(capture_file: Path, key: str, error: type[Exception]) -> None:
    rename_last_key(capture_file, key)

    with pytest.raises(RuntimeError) as exc_info:
        read_flows(capture_file)

    assert str(exc_info.value).startswith(f"Failed reading {capture_file}: {error.__name__}: ")
    assert isinstance(exc_info.value.__cause__, error)


def test_a_file_that_cannot_be_opened_is_a_runtime_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="^Failed reading .*: IsADirectoryError: "):
        read_flows(tmp_path)


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_an_interruption_is_not_a_read_failure(
    monkeypatch: pytest.MonkeyPatch, capture_file: Path, error: type[BaseException]
) -> None:
    def stream(self: mitmproxy_io.FlowReader) -> None:
        raise error

    monkeypatch.setattr(mitmproxy_io.FlowReader, "stream", stream)

    with pytest.raises(error):
        read_flows(capture_file)


def test_missing_mitmproxy_is_an_import_error(monkeypatch: pytest.MonkeyPatch, capture_file: Path) -> None:
    monkeypatch.setitem(sys.modules, "mitmproxy", None)

    with pytest.raises(ImportError):
        read_flows(capture_file)
