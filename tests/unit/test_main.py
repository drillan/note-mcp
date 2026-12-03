"""Arguments main() passes to the HTTP server (Issue #309).

No server is started: mcp.run_async is replaced, so nothing listens on a
non-loopback address. The check itself is run over HTTP on 127.0.0.1 in
tests/integration/test_main.py.
"""

from __future__ import annotations

import sys
from unittest.mock import AsyncMock

import pytest

import note_mcp.server as server
from note_mcp.__main__ import main

LOOPBACK_HOST = "127.0.0.1"
ALL_INTERFACES = "0.0.0.0"


@pytest.fixture
def run_async(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    mock = AsyncMock()
    monkeypatch.setattr(server.mcp, "run_async", mock)
    return mock


def _run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["note_mcp", *args])
    main()


class TestHttpArguments:
    def test_listens_on_loopback_without_host(self, monkeypatch: pytest.MonkeyPatch, run_async: AsyncMock) -> None:
        _run_main(monkeypatch, "--http")

        run_async.assert_awaited_once()
        assert run_async.await_args is not None
        assert run_async.await_args.kwargs["host"] == LOOPBACK_HOST

    @pytest.mark.parametrize("host", [LOOPBACK_HOST, ALL_INTERFACES])
    def test_host_and_origin_are_always_checked(
        self, monkeypatch: pytest.MonkeyPatch, run_async: AsyncMock, host: str
    ) -> None:
        _run_main(monkeypatch, "--http", "--host", host)

        run_async.assert_awaited_once()
        assert run_async.await_args is not None
        assert run_async.await_args.kwargs["host"] == host
        # Not "auto", which checks only when listening on loopback
        assert run_async.await_args.kwargs.get("host_origin_protection") is True

    def test_help_warns_that_there_is_no_authentication(
        self, monkeypatch: pytest.MonkeyPatch, run_async: AsyncMock, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            _run_main(monkeypatch, "--help")

        assert "no authentication" in " ".join(capsys.readouterr().out.split())
        run_async.assert_not_awaited()

    def test_help_warns_that_files_of_the_server_can_be_read(
        self, monkeypatch: pytest.MonkeyPatch, run_async: AsyncMock, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            _run_main(monkeypatch, "--help")

        # Issue #476: note_insert_attachment and note_create_from_file take any path of this machine
        assert "read files this server's user can read" in " ".join(capsys.readouterr().out.split())
