"""Stand-in for mitmdump: accepts connections on a port and ignores SIGTERM.

Usage: python fake_mitmdump.py <port> <pid file>

Run by tests through ProxyManager with its Popen redirected here, so no mitmdump
is started. It exits by itself after LIFETIME_SEC if a test fails to stop it.
"""

from __future__ import annotations

import os
import signal
import socket
import sys
from pathlib import Path

LIFETIME_SEC = 60


def main() -> None:
    port, pid_file = int(sys.argv[1]), Path(sys.argv[2])
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.alarm(LIFETIME_SEC)
    with socket.create_server(("127.0.0.1", port)) as server:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
        while True:
            connection, _ = server.accept()
            connection.close()


if __name__ == "__main__":
    main()
