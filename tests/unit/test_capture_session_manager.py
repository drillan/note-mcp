"""Tests for CaptureSessionManager singleton."""

from __future__ import annotations

import re
from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from note_mcp.investigator.core import CaptureSessionManager


class TestCaptureSessionManager:
    """Tests for CaptureSessionManager."""

    @pytest.fixture(autouse=True)
    def reset_manager(self) -> None:
        """Reset singleton state before each test."""
        # Reset singleton state
        CaptureSessionManager._instance = None
        CaptureSessionManager._domain = None
        CaptureSessionManager._output_file = None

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

    @pytest.fixture(autouse=True)
    def reset_manager(self) -> Generator[None]:
        """Reset singleton state before and after each test."""
        CaptureSessionManager._instance = None
        CaptureSessionManager._domain = None
        CaptureSessionManager._output_file = None
        yield
        CaptureSessionManager._instance = None
        CaptureSessionManager._domain = None
        CaptureSessionManager._output_file = None

    @pytest.fixture
    def capture_session_cls(self) -> Generator[MagicMock]:
        """CaptureSession that starts no proxy or browser."""
        with patch("note_mcp.investigator.core.CaptureSession") as cls:
            cls.return_value.start = AsyncMock()
            yield cls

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

        with pytest.raises(RuntimeError, match="APP_DATA_DIR"):
            await CaptureSessionManager.get_or_create("note.com", 8080)

        capture_session_cls.assert_not_called()
        assert CaptureSessionManager._instance is None
        assert CaptureSessionManager.get_status() == {"active": False}

    @pytest.mark.asyncio
    async def test_saves_capture_under_app_data_dir(
        self,
        capture_session_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        data_dir = tmp_path / "captures"
        monkeypatch.setenv("APP_DATA_DIR", str(data_dir))

        await CaptureSessionManager.get_or_create("note.com", 8080)

        assert data_dir.is_dir()
        start = capture_session_cls.return_value.start
        start.assert_awaited_once()
        output = start.await_args.kwargs["output"]
        assert output.parent == data_dir
        assert re.fullmatch(r"capture_\d+\.flow", output.name)
        assert start.await_args.kwargs["domain_filter"] == "note.com"
        assert start.await_args.kwargs["restore_session"] is True
        assert CaptureSessionManager._output_file == output
