"""Starting ProxyManager with tests/integration/fake_mitmdump.py in place of mitmdump (Issue #477)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

FAKE_MITMDUMP = Path(__file__).with_name("fake_mitmdump.py")
# Shorter than the real one: the fake ignores SIGTERM, so every stop waits this long
STOP_TIMEOUT_SEC = 0.5


def free_port() -> int:
    """Return a port nothing listens on."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        port: int = server.getsockname()[1]
        return port


def use_fake_mitmdump(monkeypatch: pytest.MonkeyPatch, port: int, pid_file: Path) -> None:
    """Make ProxyManager start the fake where its command line names mitmdump.

    What comes before mitmdump in the command line (a launcher such as `uv run`) is kept.

    Args:
        monkeypatch: Where the replacement is registered.
        port: The port the fake listens on.
        pid_file: Where the fake writes its process ID.
    """
    popen = subprocess.Popen

    def start(cmd: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        launcher = cmd[: [Path(element).stem for element in cmd].index("mitmdump")]
        return popen([*launcher, sys.executable, str(FAKE_MITMDUMP), str(port), str(pid_file)], **kwargs)

    monkeypatch.setattr("note_mcp.investigator.core.subprocess.Popen", start)
    monkeypatch.setattr("note_mcp.investigator.core.PROXY_STOP_TIMEOUT_SEC", STOP_TIMEOUT_SEC)


def is_alive(pid: int) -> bool:
    """Return whether a process with this ID exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
