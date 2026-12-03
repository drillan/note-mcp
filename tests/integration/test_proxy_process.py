"""ProxyManager.stop ends the process that holds the port, not only a launcher (Issue #477).

A stand-in that ignores SIGTERM is started instead of mitmdump.
"""

from __future__ import annotations

import os
import signal
from collections.abc import Iterator
from pathlib import Path

import pytest

from note_mcp.investigator.core import ProxyManager
from tests.integration.proxy_child import free_port, is_alive, use_fake_mitmdump

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the stand-in ignores SIGTERM")


@pytest.fixture
def proxy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[ProxyManager, int]]:
    """A started ProxyManager and the process ID of the stand-in."""
    port = free_port()
    pid_file = tmp_path / "pid"
    use_fake_mitmdump(monkeypatch, port, pid_file)
    manager = ProxyManager(port)
    manager.start(tmp_path / "capture.flow")
    pid = int(pid_file.read_text(encoding="utf-8"))
    try:
        yield manager, pid
    finally:
        if is_alive(pid):
            os.kill(pid, signal.SIGKILL)


def test_a_process_ignoring_sigterm_is_gone_after_stop(proxy: tuple[ProxyManager, int]) -> None:
    manager, pid = proxy

    manager.stop()

    assert not is_alive(pid)


def test_the_process_stays_in_the_callers_group(proxy: tuple[ProxyManager, int]) -> None:
    # The terminal sends Ctrl-C and its hang-up to the foreground group, so mitmdump gets them too
    _, pid = proxy

    assert os.getpgid(pid) == os.getpgrp()


def test_an_exit_during_the_capture_is_reported(proxy: tuple[ProxyManager, int]) -> None:
    manager, pid = proxy
    assert manager.exit_report() is None

    os.kill(pid, signal.SIGKILL)
    assert manager.process is not None
    manager.process.wait()

    report = manager.exit_report()
    assert report is not None
    assert report.startswith(f"mitmdump exited with exit code {-signal.SIGKILL}")


def test_a_stopped_proxy_has_no_exit_to_report(proxy: tuple[ProxyManager, int]) -> None:
    manager, _ = proxy

    manager.stop()

    assert manager.exit_report() is None
