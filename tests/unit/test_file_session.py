"""Tests for file-based session management."""

from __future__ import annotations

import json
import os
import stat
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TextIO
from unittest.mock import patch

import pytest

from note_mcp.auth.file_session import FileBasedSessionManager, _get_default_data_dir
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


def _session(cookie: str = "new-cookie") -> Session:
    return Session(
        cookies={"_note_session_v5": cookie},
        user_id="test_user",
        username="test_username",
        created_at=int(time.time()),
    )


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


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


@pytest.mark.skipif(os.name != "posix", reason="POSIX の権限を確かめるテスト")
class TestSavePermissions:
    """保存したセッションは自分だけが読み書きできる（Issue #429）."""

    # 0o277 は所有者の書き込みも落とす umask。作るときの mode だけでは 600 にならない
    @pytest.mark.parametrize("umask", [0o000, 0o022, 0o277], ids=oct)
    def test_new_file_is_600(self, tmp_path: Path, set_umask: Callable[[int], None], umask: int) -> None:
        set_umask(umask)

        FileBasedSessionManager(data_dir=tmp_path).save(_session())

        assert _mode(tmp_path / "session.json") == 0o600

    @pytest.mark.parametrize("umask", [0o000, 0o022], ids=oct)
    def test_overwritten_644_file_becomes_600(
        self, tmp_path: Path, set_umask: Callable[[int], None], umask: int
    ) -> None:
        set_umask(umask)
        session_file = tmp_path / "session.json"
        session_file.write_text("{}", encoding="utf-8")
        session_file.chmod(0o644)
        manager = FileBasedSessionManager(data_dir=tmp_path)
        session = _session()

        manager.save(session)

        assert _mode(session_file) == 0o600
        assert manager.load() == session

    @pytest.mark.parametrize("existing", [False, True], ids=["new", "existing-644"])
    def test_file_is_600_before_content_is_written(
        self, tmp_path: Path, set_umask: Callable[[int], None], monkeypatch: pytest.MonkeyPatch, existing: bool
    ) -> None:
        """書いた後の chmod では、書いている間に読まれる."""
        set_umask(0o000)
        if existing:
            session_file = tmp_path / "session.json"
            session_file.write_text("{}", encoding="utf-8")
            session_file.chmod(0o644)
        modes: list[int] = []
        real_dump = json.dump

        def dump(obj: object, fp: TextIO, *, ensure_ascii: bool, indent: int) -> None:
            modes.append(stat.S_IMODE(os.fstat(fp.fileno()).st_mode))
            real_dump(obj, fp, ensure_ascii=ensure_ascii, indent=indent)

        monkeypatch.setattr(json, "dump", dump)

        FileBasedSessionManager(data_dir=tmp_path).save(_session())

        assert modes == [0o600]

    def test_reader_of_the_old_file_does_not_see_the_new_cookie(self, tmp_path: Path) -> None:
        """644 のときに開かれたファイルは、権限を狭めても読み続けられる."""
        session_file = tmp_path / "session.json"
        session_file.write_text("{}", encoding="utf-8")
        session_file.chmod(0o644)

        with open(session_file, encoding="utf-8") as reader:
            FileBasedSessionManager(data_dir=tmp_path).save(_session("new-cookie"))

            assert "new-cookie" not in reader.read()

    @pytest.mark.parametrize("umask", [0o000, 0o022], ids=oct)
    def test_new_data_dir_is_700(self, tmp_path: Path, set_umask: Callable[[int], None], umask: int) -> None:
        set_umask(umask)
        data_dir = tmp_path / "parent" / "data"

        FileBasedSessionManager(data_dir=data_dir).save(_session())

        assert _mode(data_dir) == 0o700

    def test_existing_data_dir_keeps_its_mode(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        data_dir.chmod(0o755)

        FileBasedSessionManager(data_dir=data_dir).save(_session())

        assert _mode(data_dir) == 0o755


class TestSaveFailure:
    """保存に失敗したら例外を送出し、cookie の入った一時ファイルを残さない（Issue #429）."""

    def test_mode_cannot_be_set(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        session_file = tmp_path / "session.json"
        session_file.write_text("old", encoding="utf-8")

        def fchmod(fd: int, mode: int) -> None:
            raise PermissionError("denied")

        monkeypatch.setattr(os, "fchmod", fchmod)

        with pytest.raises(PermissionError, match="denied"):
            FileBasedSessionManager(data_dir=tmp_path).save(_session())

        assert list(tmp_path.iterdir()) == [session_file]
        assert session_file.read_text(encoding="utf-8") == "old"

    def test_write_fails_midway(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        session_file = tmp_path / "session.json"
        session_file.write_text("old", encoding="utf-8")

        def dump(obj: object, fp: TextIO, *, ensure_ascii: bool, indent: int) -> None:
            fp.write("new-cookie")
            raise OSError("disk full")

        monkeypatch.setattr(json, "dump", dump)

        with pytest.raises(OSError, match="disk full"):
            FileBasedSessionManager(data_dir=tmp_path).save(_session())

        assert list(tmp_path.iterdir()) == [session_file]
        assert session_file.read_text(encoding="utf-8") == "old"

    def test_session_file_cannot_be_replaced(self, tmp_path: Path) -> None:
        session_file = tmp_path / "session.json"
        session_file.mkdir()

        with pytest.raises(OSError):
            FileBasedSessionManager(data_dir=tmp_path).save(_session())

        assert list(tmp_path.iterdir()) == [session_file]

    def test_failed_removal_is_noted_on_the_original_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """一時ファイルを消せないときは、元の例外にそのことを残す."""
        (tmp_path / "session.json").mkdir()

        def unlink(self: Path, missing_ok: bool = False) -> None:
            raise PermissionError("cannot remove")

        monkeypatch.setattr(Path, "unlink", unlink)

        with pytest.raises(OSError) as exc_info:
            FileBasedSessionManager(data_dir=tmp_path).save(_session())

        (note,) = exc_info.value.__notes__
        assert str(tmp_path) in note
        assert "cannot remove" in note


DOCKER_DATA_DIR = Path("/app/data")


@pytest.fixture
def writable_docker_data_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make /app/data look like an existing, writable directory without touching it."""
    real_exists = Path.exists
    real_access = os.access

    def exists(self: Path, *, follow_symlinks: bool = True) -> bool:
        if self == DOCKER_DATA_DIR:
            return True
        return real_exists(self, follow_symlinks=follow_symlinks)

    def access(path: str | os.PathLike[str], mode: int, **kwargs: bool) -> bool:
        if Path(path) == DOCKER_DATA_DIR:
            return True
        return real_access(path, mode, **kwargs)

    monkeypatch.setattr(Path, "exists", exists)
    monkeypatch.setattr(os, "access", access)


@pytest.fixture
def home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point Path.home() at a temporary directory."""
    home_dir = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home_dir))
    return home_dir


class TestDefaultDataDir:
    """The directory FileBasedSessionManager uses when no data_dir is given (Issue #354)."""

    def test_uses_note_mcp_data_dir(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(tmp_path / "data"))

        assert _get_default_data_dir() == tmp_path / "data"

    @pytest.mark.usefixtures("writable_docker_data_dir")
    def test_note_mcp_data_dir_wins_over_writable_app_data(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(tmp_path / "data"))

        assert _get_default_data_dir() == tmp_path / "data"

    def test_uses_home_when_unset(self, monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
        monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)

        assert _get_default_data_dir() == home / ".note-mcp"

    @pytest.mark.usefixtures("writable_docker_data_dir")
    def test_ignores_writable_app_data_when_unset(self, monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
        monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)

        assert _get_default_data_dir() == home / ".note-mcp"

    def test_empty_value_is_treated_as_unset(self, monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
        monkeypatch.setenv("NOTE_MCP_DATA_DIR", "")

        assert _get_default_data_dir() == home / ".note-mcp"

    @pytest.mark.usefixtures("writable_docker_data_dir")
    def test_manager_without_data_dir_ignores_writable_app_data(
        self, monkeypatch: pytest.MonkeyPatch, home: Path
    ) -> None:
        monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)

        manager = FileBasedSessionManager()

        assert manager.session_file == home / ".note-mcp" / "session.json"
