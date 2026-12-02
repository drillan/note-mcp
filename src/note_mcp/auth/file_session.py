"""File-based session management, selected with USE_FILE_SESSION=1.

Stores the session in a JSON file under NOTE_MCP_DATA_DIR. The dev
account's e2e (scripts/run_e2e_dev.sh) and investigator use it, so they
read the dev account's session and never the keyring, which may hold the
production session.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from note_mcp.models import ErrorCode, NoteAPIError, Session
from note_mcp.utils.cleanup import close_noting_failure

logger = logging.getLogger(__name__)

# Default session filename
SESSION_FILENAME = "session.json"

# The session file holds unencrypted login cookies, so only its owner may use it
SESSION_FILE_MODE = 0o600

# Mode of a data directory created by save
DATA_DIR_MODE = 0o700

# Environment variable naming the directory of the session file
DATA_DIR_ENV = "NOTE_MCP_DATA_DIR"


def corrupted_session_error(location: str, cause: Exception) -> NoteAPIError:
    """Build the error for a stored session that exists but cannot be used.

    Shared by the file and keyring backends so both report the same way.

    Args:
        location: Where the session is stored (file path or keyring service name).
        cause: The underlying read or parse error.

    Returns:
        NoteAPIError with code SESSION_CORRUPTED and recovery steps.
    """
    return NoteAPIError(
        code=ErrorCode.SESSION_CORRUPTED,
        message=(
            f"保存済みのセッションが壊れています（{location}）: {cause}。"
            "note_logoutで削除してから、note_loginでログインし直してください。"
        ),
        details={"location": location},
    )


def _get_default_data_dir() -> Path:
    """Get the default data directory for session storage.

    Returns:
        ``NOTE_MCP_DATA_DIR`` when it is set and not empty; otherwise
        ``~/.note-mcp``. An empty ``NOTE_MCP_DATA_DIR`` is treated as unset.
        Whether ``/app/data`` (the removed Docker setup's volume) exists
        does not matter (Issue #354).
    """
    env_dir = os.environ.get(DATA_DIR_ENV)
    if env_dir:
        return Path(env_dir)
    return Path.home() / ".note-mcp"


class FileBasedSessionManager:
    """File-based session management, selected with USE_FILE_SESSION=1.

    Stores session data in a JSON file instead of system keyring, for the
    dev account's e2e and investigator.

    Attributes:
        data_dir: Directory where session file is stored
        session_file: Full path to the session JSON file
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        """Initialize FileBasedSessionManager.

        Args:
            data_dir: Session file storage directory.
                      Default: NOTE_MCP_DATA_DIR, or ~/.note-mcp when it is unset or empty
        """
        self.data_dir = data_dir or _get_default_data_dir()
        self.session_file = self.data_dir / SESSION_FILENAME

    def save(self, session: Session) -> None:
        """Save session to JSON file, readable and writable only by its owner.

        The session is written to a temporary file in the data directory, which
        then replaces the session file. When saving fails, the previous session
        file is left as it was. A session file that is a symbolic link is
        replaced by a regular file; the link's target is not changed.

        Args:
            session: Session object to save

        Raises:
            OSError: If the mode cannot be set or the file cannot be written
        """
        # The mode of an existing directory is left alone: it may hold other files
        self.data_dir.mkdir(mode=DATA_DIR_MODE, parents=True, exist_ok=True)

        session_data = session.model_dump()
        # Not written into the existing file: whoever opened it while it was readable
        # by others could read the new cookies even after its mode is narrowed
        fd, temp_name = tempfile.mkstemp(prefix=f"{SESSION_FILENAME}.", dir=self.data_dir)
        temp_file = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                # mkstemp's 0o600 is not enough: the umask can take bits away from it
                os.fchmod(f.fileno(), SESSION_FILE_MODE)
                json.dump(session_data, f, ensure_ascii=False, indent=2)
            temp_file.replace(self.session_file)
        except BaseException as e:
            close_noting_failure(f"Removing the temporary session file {temp_file}", temp_file.unlink, e)
            raise

        logger.debug(f"Session saved to {self.session_file}")

    def load(self) -> Session | None:
        """Load session from JSON file.

        Returns:
            Session object, or None when no session file exists.

        Raises:
            NoteAPIError: SESSION_CORRUPTED if the file exists but cannot be
                read or does not hold a valid session (Issue #282). Treating
                it as "not logged in" would hide the broken file.
        """
        if not self.session_file.exists():
            logger.debug("No session file found")
            return None

        try:
            with open(self.session_file, encoding="utf-8") as f:
                session_data = json.load(f)
            return Session(**session_data)
        except (OSError, TypeError, ValueError) as e:
            # json.JSONDecodeError and pydantic.ValidationError are ValueError subclasses
            raise corrupted_session_error(str(self.session_file), e) from e

    def clear(self) -> None:
        """Clear session by deleting the session file.

        The file is deleted without reading it, so a corrupted file can be
        cleared too. Does nothing if no session file exists.

        Raises:
            OSError: If the file exists but cannot be deleted. A session left
                on disk after logout is a security concern, so it is not ignored.
        """
        if not self.session_file.exists():
            logger.debug("No session file to clear")
            return

        self.session_file.unlink()
        logger.debug(f"Session file deleted: {self.session_file}")

    def has_session(self) -> bool:
        """Check if a session file exists.

        Returns:
            True if session file exists, False otherwise
        """
        return self.session_file.exists()
