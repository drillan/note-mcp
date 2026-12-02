"""Tests for writing files that only their owner can use (Issue #429, #440).

The session file's tests (test_file_session.py) check the same function through
FileBasedSessionManager.save.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from note_mcp.utils.private_file import replace_with_private_file


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.skipif(os.name != "posix", reason="checks POSIX modes")
def test_the_file_is_600_before_content_is_written(tmp_path: Path) -> None:
    path = tmp_path / "secret.json"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o644)

    with path.open(encoding="utf-8") as old_reader:
        with replace_with_private_file(path) as file:
            assert stat.S_IMODE(os.fstat(file.fileno()).st_mode) == 0o600
            file.write("new")

        assert old_reader.read() == "old"
    assert _mode(path) == 0o600
    assert path.read_text(encoding="utf-8") == "new"


def test_a_failure_while_writing_keeps_the_old_file(tmp_path: Path) -> None:
    path = tmp_path / "secret.json"
    path.write_text("old", encoding="utf-8")

    with pytest.raises(ValueError, match="failed midway"), replace_with_private_file(path) as file:
        file.write("new")
        raise ValueError("failed midway")

    assert list(tmp_path.iterdir()) == [path]
    assert path.read_text(encoding="utf-8") == "old"
