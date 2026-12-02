"""Tests for CaptureSessionManager singleton."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from note_mcp.investigator.core import CaptureSessionManager


def _reset_manager_state() -> None:
    CaptureSessionManager._instance = None
    CaptureSessionManager._domain = None
    CaptureSessionManager._output_file = None


@pytest.fixture(autouse=True)
def reset_manager() -> Generator[None]:
    """Reset singleton state before and after each test."""
    _reset_manager_state()
    yield
    _reset_manager_state()


def _session_mock() -> MagicMock:
    """CaptureSession double whose start and close are awaitable."""
    session = MagicMock()
    session.start = AsyncMock()
    session.close = AsyncMock()
    return session


@pytest.fixture
def capture_session_cls() -> Generator[MagicMock]:
    """CaptureSession that starts no proxy or browser."""
    with patch("note_mcp.investigator.core.CaptureSession") as cls:
        cls.return_value = _session_mock()
        yield cls


@pytest.fixture
def app_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    data_dir = tmp_path / "captures"
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    return data_dir


def _assert_no_session_left() -> None:
    assert CaptureSessionManager._instance is None
    assert CaptureSessionManager._domain is None
    assert CaptureSessionManager._output_file is None
    assert CaptureSessionManager.get_status() == {"active": False}


class TestCaptureSessionManager:
    """Tests for CaptureSessionManager."""

    def test_get_status_no_session(self) -> None:
        """Test get_status when no session is active."""
        status = CaptureSessionManager.get_status()

        assert status["active"] is False
        assert "domain" not in status
        assert "output_file" not in status

    def test_get_status_returns_dict(self) -> None:
        """Test that get_status returns a dictionary."""
        status = CaptureSessionManager.get_status()
        assert isinstance(status, dict)


class TestCaptureDataDir:
    """The capture file is saved under APP_DATA_DIR, which must be set."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
    async def test_without_app_data_dir_raises_before_creating_session(
        self,
        value: str | None,
        capture_session_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if value is None:
            monkeypatch.delenv("APP_DATA_DIR", raising=False)
        else:
            monkeypatch.setenv("APP_DATA_DIR", value)

        with pytest.raises(RuntimeError, match="APP_DATA_DIR") as exc_info:
            await CaptureSessionManager.get_or_create("note.com", 8080)

        # The Docker setup it once pointed to is removed (Issue #403)
        assert "docker" not in str(exc_info.value).lower()
        capture_session_cls.assert_not_called()
        _assert_no_session_left()

    @pytest.mark.asyncio
    async def test_saves_capture_under_app_data_dir(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        await CaptureSessionManager.get_or_create("note.com", 8080)

        assert app_data_dir.is_dir()
        start = capture_session_cls.return_value.start
        start.assert_awaited_once()
        output = start.await_args.kwargs["output"]
        assert output.parent == app_data_dir
        assert re.fullmatch(r"capture_\d+\.flow", output.name)
        assert start.await_args.kwargs["domain_filter"] == "note.com"
        assert start.await_args.kwargs["restore_session"] is True
        assert CaptureSessionManager._output_file == output


class TestStartFailure:
    """A session whose start fails is closed and not kept."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [
            RuntimeError("Proxy is not accepting connections on port 8080"),
            OSError("browser executable not found"),
            asyncio.CancelledError(),
        ],
        ids=["runtime-error", "os-error", "cancelled"],
    )
    async def test_raises_start_error_and_keeps_no_session(
        self,
        error: BaseException,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        session = capture_session_cls.return_value
        session.start.side_effect = error

        with pytest.raises(type(error)) as raised:
            await CaptureSessionManager.get_or_create("note.com", 8080)

        assert raised.value is error
        _assert_no_session_left()

    @pytest.mark.asyncio
    async def test_closes_partly_started_session(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        session = capture_session_cls.return_value
        session.start.side_effect = RuntimeError("browser launch failed")

        with pytest.raises(RuntimeError):
            await CaptureSessionManager.get_or_create("note.com", 8080)

        session.close.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_next_call_starts_new_session(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        failed = _session_mock()
        failed.start.side_effect = RuntimeError("browser launch failed")
        started = _session_mock()
        capture_session_cls.side_effect = [failed, started]

        with pytest.raises(RuntimeError):
            await CaptureSessionManager.get_or_create("note.com", 8080)
        session = await CaptureSessionManager.get_or_create("api.note.com", 8081)

        assert session is started
        assert capture_session_cls.call_count == 2
        started.start.assert_awaited_once()
        assert CaptureSessionManager._instance is started
        assert CaptureSessionManager._domain == "api.note.com"

    @pytest.mark.asyncio
    async def test_close_failure_is_noted_on_start_error(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        session = capture_session_cls.return_value
        start_error = RuntimeError("browser launch failed")
        session.start.side_effect = start_error
        session.close.side_effect = OSError("mitmdump did not exit")

        with pytest.raises(RuntimeError) as raised:
            await CaptureSessionManager.get_or_create("note.com", 8080)

        assert raised.value is start_error
        notes = getattr(raised.value, "__notes__", [])
        assert len(notes) == 1
        assert "OSError" in notes[0]
        assert "mitmdump did not exit" in notes[0]
        assert notes == ["Closing the session after the failed start also failed: OSError: mitmdump did not exit"]
        _assert_no_session_left()


class TestCloseFailure:
    """A session whose close fails is not kept."""

    @pytest.mark.asyncio
    async def test_raises_close_error_and_keeps_no_session(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        await CaptureSessionManager.get_or_create("note.com", 8080)
        close_error = OSError("mitmdump did not exit")
        capture_session_cls.return_value.close.side_effect = close_error

        with pytest.raises(OSError) as raised:
            await CaptureSessionManager.close()

        assert raised.value is close_error
        _assert_no_session_left()

    @pytest.mark.asyncio
    async def test_next_call_starts_new_session_after_close_failure(
        self,
        capture_session_cls: MagicMock,
        app_data_dir: Path,
    ) -> None:
        first = _session_mock()
        first.close.side_effect = OSError("mitmdump did not exit")
        second = _session_mock()
        capture_session_cls.side_effect = [first, second]
        await CaptureSessionManager.get_or_create("note.com", 8080)

        with pytest.raises(OSError):
            await CaptureSessionManager.close()
        session = await CaptureSessionManager.get_or_create("note.com", 8080)

        assert session is second
        second.start.assert_awaited_once()
