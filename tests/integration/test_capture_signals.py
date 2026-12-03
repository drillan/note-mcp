"""The CLI's capture stops mitmdump and exits with the signal's code on Ctrl-C and SIGTERM (Issue #477).

The capture runs in a child process and a process group of its own, with a
stand-in for mitmdump that ignores SIGTERM and doubles for the browser.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.integration.proxy_child import free_port, is_alive

pytestmark = pytest.mark.skipif(os.name != "posix", reason="sends POSIX signals")

READY_TIMEOUT_SEC = 30.0
EXIT_TIMEOUT_SEC = 15.0


def _run_and_signal(tmp_path: Path, send: Callable[[subprocess.Popen[str]], None]) -> tuple[int, str, int]:
    """Start the capture, send a signal once it waits for the browser, and wait for its exit.

    Args:
        tmp_path: Where the child writes.
        send: Sends the signal to the child, the leader of its own group.

    Returns:
        The exit code, the output, and the process ID of the stand-in for mitmdump.
    """
    pid_file, ready_file = tmp_path / "pid", tmp_path / "ready"
    arguments = [str(free_port()), str(pid_file), str(tmp_path / "capture.flow"), str(ready_file)]
    child = subprocess.Popen(
        [sys.executable, "-m", "tests.integration.capture_child", *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + READY_TIMEOUT_SEC
        while not ready_file.exists():
            assert child.poll() is None, child.communicate()[0]
            assert time.monotonic() < deadline, "the capture did not start"
            time.sleep(0.05)
        send(child)
        # The stand-in inherits no pipe of the child, so this ends with the child even if it is left
        output, _ = child.communicate(timeout=EXIT_TIMEOUT_SEC)
        return child.returncode, output, int(pid_file.read_text(encoding="utf-8"))
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def _assert_gone(pid: int) -> None:
    if is_alive(pid):
        os.kill(pid, signal.SIGKILL)
        pytest.fail("the stand-in for mitmdump was left running")


def test_sigterm_stops_mitmdump_and_exits_143(tmp_path: Path) -> None:
    code, output, pid = _run_and_signal(tmp_path, lambda child: child.send_signal(signal.SIGTERM))

    _assert_gone(pid)
    assert code == 128 + signal.SIGTERM, output
    assert "Capture interrupted" in output
    assert "Capture saved" not in output


def test_ctrl_c_stops_mitmdump_and_exits_130(tmp_path: Path) -> None:
    # As the terminal does, to every process of the foreground group
    code, output, pid = _run_and_signal(tmp_path, lambda child: os.killpg(child.pid, signal.SIGINT))

    _assert_gone(pid)
    assert code == 128 + signal.SIGINT, output
    assert "Capture interrupted" in output
    assert "Capture saved" not in output


def test_sigint_to_the_capture_alone_stops_mitmdump(tmp_path: Path) -> None:
    code, output, pid = _run_and_signal(tmp_path, lambda child: child.send_signal(signal.SIGINT))

    _assert_gone(pid)
    assert code == 128 + signal.SIGINT, output
