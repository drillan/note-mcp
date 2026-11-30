"""Tests for file-based session management."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import pytest

from note_mcp.auth.file_session import FileBasedSessionManager
from note_mcp.models import ErrorCode, NoteAPIError, Session


class TestFileBasedSessionManager:
    """Tests for FileBasedSessionManager."""

    def test_save_and_load(self, tmp_path: Path) -> None:
        """Test session save and load cycle."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        session = Session(
            cookies={"test_cookie": "test_value"},
            user_id="test_user_id",
            username="test_username",
            created_at=int(time.time()),
        )

        manager.save(session)
        loaded = manager.load()

        assert loaded is not None
        assert loaded.username == "test_username"
        assert loaded.user_id == "test_user_id"
        assert loaded.cookies == {"test_cookie": "test_value"}

    def test_load_nonexistent(self, tmp_path: Path) -> None:
        """Test loading when no session file exists."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        loaded = manager.load()
        assert loaded is None

    def test_has_session(self, tmp_path: Path) -> None:
        """Test has_session returns correct values."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        session = Session(
            cookies={"test": "cookie"},
            user_id="test_user",
            username="test_username",
            created_at=int(time.time()),
        )

        assert manager.has_session() is False

        manager.save(session)
        assert manager.has_session() is True

    def test_clear(self, tmp_path: Path) -> None:
        """Test session clear deletes the file."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        session = Session(
            cookies={"test": "cookie"},
            user_id="test_user",
            username="test_username",
            created_at=int(time.time()),
        )

        manager.save(session)
        assert manager.has_session() is True

        manager.clear()
        assert manager.has_session() is False

    def test_clear_nonexistent(self, tmp_path: Path) -> None:
        """Test clear does not raise when file does not exist."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        # Should not raise
        manager.clear()
        assert manager.has_session() is False

    def test_creates_directory(self, tmp_path: Path) -> None:
        """Test that save creates the data directory if it doesn't exist."""
        nested_dir = tmp_path / "nested" / "data" / "dir"
        manager = FileBasedSessionManager(data_dir=nested_dir)
        session = Session(
            cookies={"test": "cookie"},
            user_id="test_user",
            username="test_username",
            created_at=int(time.time()),
        )

        manager.save(session)

        assert nested_dir.exists()
        assert manager.has_session() is True

    @pytest.mark.parametrize(
        "content",
        ["not valid json", '{"cookies": "not a dict"}', '["a", "list"]'],
        ids=["invalid-json", "invalid-fields", "not-an-object"],
    )
    def test_load_corrupted_file_raises_with_location(self, tmp_path: Path, content: str) -> None:
        """壊れたファイルは未ログインにせず、場所と復旧の手順を示す例外にする（Issue #282、FR-009）."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        session_file = tmp_path / "session.json"
        session_file.write_text(content, encoding="utf-8")

        with pytest.raises(NoteAPIError) as exc_info:
            manager.load()

        assert exc_info.value.code is ErrorCode.SESSION_CORRUPTED
        assert str(session_file) in exc_info.value.message
        assert "note_logout" in exc_info.value.message

    def test_load_unreadable_file_raises(self, tmp_path: Path) -> None:
        """読めないファイル（ディレクトリになっている）も例外にする."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        (tmp_path / "session.json").mkdir()

        with pytest.raises(NoteAPIError) as exc_info:
            manager.load()

        assert exc_info.value.code is ErrorCode.SESSION_CORRUPTED

    def test_clear_corrupted_file(self, tmp_path: Path) -> None:
        """壊れたファイルでも clear で消せる."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        (tmp_path / "session.json").write_text("not valid json", encoding="utf-8")

        manager.clear()

        assert manager.has_session() is False

    def test_clear_failure_raises(self, tmp_path: Path) -> None:
        """消せないときは失敗を握りつぶさない."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        (tmp_path / "session.json").write_text("{}", encoding="utf-8")

        with patch.object(Path, "unlink", side_effect=PermissionError("denied")), pytest.raises(OSError):
            manager.clear()

    def test_session_with_expires_at(self, tmp_path: Path) -> None:
        """Test session with expiration timestamp."""
        manager = FileBasedSessionManager(data_dir=tmp_path)
        expires_at = int(time.time()) + 3600  # 1 hour from now
        session = Session(
            cookies={"test": "cookie"},
            user_id="test_user",
            username="test_username",
            expires_at=expires_at,
            created_at=int(time.time()),
        )

        manager.save(session)
        loaded = manager.load()

        assert loaded is not None
        assert loaded.expires_at == expires_at
        assert not loaded.is_expired()
