"""The error for a corrupted saved session never shows what is stored (Issue #476).

The stored content may hold login cookies. It is checked in the tool's message, in every
exception reachable from the raised one, and in the log handle_api_error writes.
"""

from __future__ import annotations

import json
import logging
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from note_mcp.auth.file_session import FileBasedSessionManager
from note_mcp.auth.session import SessionManager
from note_mcp.decorators import handle_api_error
from note_mcp.models import ErrorCode, NoteAPIError, Session

_SECRET = "SECRETCOOKIE476"

_VALID = {"cookies": {"_note_session_v5": _SECRET}, "user_id": "1", "username": "u", "created_at": 1}

# Stored content and what the message must say about it
_CORRUPTED = [
    pytest.param(
        json.dumps({**_VALID, "cookies": f"_note_session_v5={_SECRET}"}).encode(), "cookies", id="cookies-text"
    ),
    pytest.param(
        json.dumps({**_VALID, "cookies": {"_note_session_v5": [_SECRET]}}).encode(), "cookies", id="cookie-list"
    ),
    pytest.param(
        json.dumps({**_VALID, "cookies": {f"_note_session_v5={_SECRET}": 1}}).encode(), "cookies", id="cookie-as-key"
    ),
    pytest.param(json.dumps({**_VALID, "created_at": _SECRET}).encode(), "created_at", id="number-text"),
    pytest.param(json.dumps({"cookies": {"_note_session_v5": _SECRET}}).encode(), "user_id", id="missing-fields"),
    pytest.param(json.dumps([_SECRET]).encode(), "", id="not-an-object"),
    pytest.param(json.dumps(_SECRET).encode(), "", id="text-only"),
    pytest.param(json.dumps(_VALID).encode()[:-1], "JSON", id="cut-json"),
    # More digits than int() accepts by default
    pytest.param(json.dumps(_VALID).encode()[:-2] + b"1" * 5000 + b"}", "JSON", id="too-many-digits"),
]

Load = Callable[[], Session | None]


def _reachable(error: BaseException) -> Iterator[BaseException]:
    """The error and every exception of its chain, including a suppressed __context__."""
    pending: list[BaseException | None] = [error]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        pending += [current.__cause__, current.__context__]


def _shown(error: BaseException) -> str:
    return "\n".join(
        [
            "".join(traceback.format_exception(error)),
            # vars also holds the document a JSONDecodeError keeps
            *(f"{current!r} {current} {vars(current)} {current.args}" for current in _reachable(error)),
        ]
    )


@pytest.fixture(params=["file", "keyring"])
def load_stored(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[bytes], Load]:
    """Store raw content in one of the two backends and return its load."""

    def store(content: bytes) -> Load:
        if request.param == "file":
            (tmp_path / "session.json").write_bytes(content)
            return FileBasedSessionManager(data_dir=tmp_path).load
        monkeypatch.setattr("keyring.get_password", lambda *_: content.decode())
        return SessionManager().load

    return store


class TestCorruptedSessionDoesNotLeak:
    @pytest.mark.parametrize(("content", "named"), _CORRUPTED)
    def test_error_names_the_field_without_the_value(
        self, load_stored: Callable[[bytes], Load], content: bytes, named: str
    ) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            load_stored(content)()

        assert exc_info.value.code is ErrorCode.SESSION_CORRUPTED
        assert named in exc_info.value.message
        assert "note_logout" in exc_info.value.message
        assert _SECRET not in _shown(exc_info.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("content", "named"), _CORRUPTED)
    async def test_tool_result_and_log_do_not_show_the_value(
        self, load_stored: Callable[[bytes], Load], content: bytes, named: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        load = load_stored(content)

        @handle_api_error
        async def tool() -> str:
            load()
            return "loaded"

        with caplog.at_level(logging.DEBUG), pytest.raises(ToolError) as exc_info:
            await tool()

        assert str(exc_info.value).startswith("エラー [session_corrupted]: ")
        assert "Traceback" in caplog.text
        # fastmcp gets the exception with its whole chain (Issue #482)
        assert _SECRET not in _shown(exc_info.value)
        assert _SECRET not in caplog.text

    def test_undecodable_file_does_not_leak(self, tmp_path: Path) -> None:
        (tmp_path / "session.json").write_bytes(json.dumps(_VALID).encode() + b"\xff")

        with pytest.raises(NoteAPIError) as exc_info:
            FileBasedSessionManager(data_dir=tmp_path).load()

        assert exc_info.value.code is ErrorCode.SESSION_CORRUPTED
        assert "UTF-8" in exc_info.value.message
        assert _SECRET not in _shown(exc_info.value)
