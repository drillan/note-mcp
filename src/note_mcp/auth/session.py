"""Session management with keyring storage.

Provides secure session storage using the system keyring.
Includes diagnostic information when keyring is not available.

Set USE_FILE_SESSION=1 to use file-based session storage instead: the
dev account's e2e and investigator read the session from a file, so they
never touch the keyring, which may hold the production session.
"""

from __future__ import annotations

import json
import os
import platform

import keyring
import keyring.errors
from keyring.errors import PasswordDeleteError

from note_mcp.auth.file_session import FileBasedSessionManager, parse_stored_session
from note_mcp.models import Session

# Environment variable selecting the file backend when its value is "1"
USE_FILE_SESSION_ENV = "USE_FILE_SESSION"


class KeyringError(Exception):
    """Exception raised when keyring operations fail.

    Includes diagnostic information to help users troubleshoot
    keyring configuration issues.

    Attributes:
        message: Human-readable error message
        os_info: Operating system information
        backend_info: Keyring backend information
        setup_instructions: Steps to configure keyring
    """

    def __init__(
        self,
        message: str,
        os_info: str,
        backend_info: str | None = None,
        setup_instructions: list[str] | None = None,
    ) -> None:
        """Initialize KeyringError with diagnostic information.

        Args:
            message: Human-readable error message
            os_info: Operating system information
            backend_info: Keyring backend information (if available)
            setup_instructions: Steps to configure keyring
        """
        self.message = message
        self.os_info = os_info
        self.backend_info = backend_info
        self.setup_instructions = setup_instructions or []
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        """Format the error message with diagnostic information."""
        parts = [self.message]
        parts.append(f"\nOS: {self.os_info}")
        if self.backend_info:
            parts.append(f"Backend: {self.backend_info}")
        if self.setup_instructions:
            parts.append("\nSetup instructions:")
            for instruction in self.setup_instructions:
                parts.append(f"  - {instruction}")
        return "\n".join(parts)


def _get_os_info() -> str:
    """Get operating system information for diagnostics."""
    return f"{platform.system()} {platform.release()}"


def _get_backend_info() -> str | None:
    """Get keyring backend information for diagnostics."""
    try:
        backend = keyring.get_keyring()
    except (keyring.errors.KeyringError, RuntimeError):
        # Diagnostics only: the caller is already reporting a keyring failure
        return None
    return type(backend).__name__


def _get_setup_instructions() -> list[str]:
    """Get setup instructions based on the current platform."""
    system = platform.system()
    instructions: list[str] = []

    if system == "Linux":
        instructions = [
            # Not libsecret-1-0: keyring's libsecret backend also needs PyGObject, which is not a dependency
            "Install a keyring backend (Ubuntu/Debian): sudo apt install gnome-keyring",
            "Check the backend in use with: python -c 'import keyring; print(keyring.get_keyring())'",
            # Not keyrings.alt: its PlaintextKeyring stores the cookies unencrypted without saying so
            "Where no keyring is available (a headless server), set USE_FILE_SESSION=1 to store the session "
            "in a file that only you can read; the login cookies in it are not encrypted",
        ]
    elif system == "Darwin":
        instructions = [
            "macOS should use Keychain automatically",
            "If issues persist, try: security unlock-keychain",
            "Check Keychain Access app for any locked keychains",
        ]
    elif system == "Windows":
        instructions = [
            "Windows should use Windows Credential Locker automatically",
            "If issues persist, check Windows Credential Manager",
            "Try running as administrator if access is denied",
        ]
    else:
        instructions = [
            "Install a compatible keyring backend",
            "See: https://pypi.org/project/keyring/",
        ]

    return instructions


class SessionManager:
    """Manages session storage using keyring or file-based backend.

    Provides secure storage of session data in the system keyring.
    When keyring is not available, provides clear diagnostic information.

    Set USE_FILE_SESSION=1 to use file-based session storage instead of
    keyring (the dev account's e2e and investigator do).

    Attributes:
        service_name: The keyring service name used for storage
    """

    DEFAULT_SERVICE_NAME = "note-mcp"
    SESSION_KEY = "session"

    def __init__(self, service_name: str | None = None) -> None:
        """Initialize SessionManager.

        Args:
            service_name: Keyring service name (default: "note-mcp")
        """
        self.service_name = service_name or self.DEFAULT_SERVICE_NAME

        # Use file-based backend when USE_FILE_SESSION=1
        if os.environ.get(USE_FILE_SESSION_ENV) == "1":
            self._backend: FileBasedSessionManager | None = FileBasedSessionManager()
        else:
            self._backend = None  # Use keyring directly

    def save(self, session: Session) -> None:
        """Save session to keyring or file backend.

        Args:
            session: Session object to save

        Raises:
            KeyringError: If keyring operation fails (when using keyring)
            OSError: If file operation fails (when using file backend)
        """
        if self._backend:
            self._backend.save(session)
            return

        try:
            session_data = session.model_dump()
            session_json = json.dumps(session_data)
            keyring.set_password(self.service_name, self.SESSION_KEY, session_json)
        except Exception as e:
            raise KeyringError(
                message=f"Failed to save session to keyring: {e}",
                os_info=_get_os_info(),
                backend_info=_get_backend_info(),
                setup_instructions=_get_setup_instructions(),
            ) from e

    def load(self) -> Session | None:
        """Load session from keyring or file backend.

        Returns:
            Session object, or None when no session is stored.

        Raises:
            KeyringError: If keyring operation fails (when using keyring)
            NoteAPIError: SESSION_CORRUPTED if a stored session cannot be parsed
        """
        if self._backend:
            return self._backend.load()

        try:
            session_json = keyring.get_password(self.service_name, self.SESSION_KEY)
        except Exception as e:
            raise KeyringError(
                message=f"Failed to load session from keyring: {e}",
                os_info=_get_os_info(),
                backend_info=_get_backend_info(),
                setup_instructions=_get_setup_instructions(),
            ) from e

        if session_json is None:
            return None

        # A stored but unusable value is not "logged out" (Issue #282)
        return parse_stored_session(session_json, f"キーリング: {self.service_name}")

    def clear(self) -> None:
        """Clear session from keyring or file backend.

        Does not raise an error if no session exists. The stored value is not
        parsed, so a corrupted session can be cleared too.

        Raises:
            KeyringError: If the keyring entry cannot be deleted, is still there after the
                deletion, or the keyring cannot be read to check this
            OSError: If the session file exists but cannot be deleted
        """
        if self._backend:
            self._backend.clear()
            return

        delete_error: PasswordDeleteError | None = None
        try:
            keyring.delete_password(self.service_name, self.SESSION_KEY)
        except PasswordDeleteError as e:
            # Not raised here: the backends raise it when no session exists, but those for macOS
            # and KWallet raise it for other failures too, so what is stored decides (below)
            delete_error = e
        except Exception as e:
            # A session left in the keyring after logout must not go unnoticed
            raise KeyringError(
                message=f"Failed to clear session from keyring: {e}",
                os_info=_get_os_info(),
                backend_info=_get_backend_info(),
                setup_instructions=_get_setup_instructions(),
            ) from e

        if self.has_session():
            reason = f": {delete_error}" if delete_error is not None else ""
            raise KeyringError(
                message=f"Failed to clear session from keyring, the session is still stored{reason}",
                os_info=_get_os_info(),
                backend_info=_get_backend_info(),
                setup_instructions=_get_setup_instructions(),
            ) from delete_error

    def has_session(self) -> bool:
        """Check if a session exists in keyring or file backend.

        Returns:
            True if a session is stored (it may still be corrupted or expired)

        Raises:
            KeyringError: If the keyring cannot be read
        """
        if self._backend:
            return self._backend.has_session()

        try:
            session_json = keyring.get_password(self.service_name, self.SESSION_KEY)
        except Exception as e:
            raise KeyringError(
                message=f"Failed to read session from keyring: {e}",
                os_info=_get_os_info(),
                backend_info=_get_backend_info(),
                setup_instructions=_get_setup_instructions(),
            ) from e
        return session_json is not None
