"""A failed tool is an MCP error (isError), and an answer or a partly failed result is not (Issue #482).

The tools are called through fastmcp's Client, so what is compared is the whole text a client gets.
The API functions are replaced; nothing is sent to note.com and no browser or mitmdump is started.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client, FastMCP
from mcp_types import TextContent
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from note_mcp.auth.file_session import FileBasedSessionManager
from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.investigator.mcp_tools import register_investigator_tools
from note_mcp.models import (
    Article,
    ArticleStatus,
    ArticleSummary,
    BulkDeleteResult,
    ErrorCode,
    FailedArticle,
    NoteAPIError,
    Session,
)
from note_mcp.server import mcp

_SESSION = Session(cookies={"_note_session_v5": "s"}, user_id="1", username="u", created_at=1)
_SESSION_INVALID = "セッションが無効です。note_loginでログインしてください。"
_NO_CAPTURE = "Error: No active capture session. Start one first."


async def _call(name: str, arguments: dict[str, Any] | None = None, server: FastMCP = mcp) -> tuple[bool, str]:
    """Call a tool as a client does and return isError and the text."""
    async with Client(server) as client:
        result = await client.call_tool(name, arguments or {}, raise_on_error=False)
    (content,) = result.content
    assert isinstance(content, TextContent)
    return result.is_error, content.text


@pytest.fixture
def logged_in() -> Generator[MagicMock]:
    """A saved session, as the server's session manager, which is returned."""
    with (
        patch("note_mcp.decorators._session_manager") as decorator_manager,
        patch("note_mcp.server._session_manager") as manager,
    ):
        decorator_manager.load.return_value = _SESSION
        manager.load.return_value = _SESSION
        yield manager


# Every tool that needs a session, with the arguments its schema requires
_SESSION_TOOLS: dict[str, dict[str, Any]] = {
    "note_set_username": {"username": "u"},
    "note_create_draft": {"title": "t", "body": "b"},
    "note_get_article": {"article_id": "n1"},
    "note_update_article": {"article_id": "n1", "title": "t", "body": "b"},
    "note_upload_eyecatch": {"file_path": "a.png", "note_id": "n1"},
    "note_upload_body_image": {"file_path": "a.png"},
    "note_insert_body_image": {"file_path": "a.png", "article_id": "n1"},
    "note_insert_attachment": {"file_path": "a.pdf", "article_id": "n1"},
    "note_show_preview": {"article_key": "n1"},
    "note_get_preview_html": {"article_key": "n1"},
    "note_publish_article": {"article_id": "n1"},
    "note_list_articles": {},
    "note_create_from_file": {"file_path": "a.md"},
    "note_delete_draft": {"article_key": "n1"},
    "note_delete_all_drafts": {},
}


class TestWithoutSession:
    @pytest.mark.asyncio
    async def test_every_tool_is_covered(self) -> None:
        names = {tool.name for tool in await mcp.list_tools() if tool.name.startswith("note_")}

        assert names == {*_SESSION_TOOLS, "note_login", "note_check_auth", "note_logout"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("expired", [False, True])
    @pytest.mark.parametrize(("name", "arguments"), _SESSION_TOOLS.items())
    async def test_is_an_error(self, name: str, arguments: dict[str, Any], expired: bool) -> None:
        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = _SESSION.model_copy(update={"expires_at": 1}) if expired else None

            assert await _call(name, arguments) == (True, _SESSION_INVALID)


class TestNoteAPIError:
    @pytest.mark.asyncio
    async def test_is_an_error_with_the_code_and_message(self, logged_in: MagicMock) -> None:
        error = NoteAPIError(code=ErrorCode.ARTICLE_NOT_FOUND, message="記事がありません")
        with patch("note_mcp.server.get_article", AsyncMock(side_effect=error)):
            result = await _call("note_get_article", {"article_id": "n1"})

        assert result == (True, "エラー [article_not_found]: 記事がありません")

    @pytest.mark.asyncio
    async def test_stored_cookies_are_neither_shown_nor_logged(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What #476 hid must stay hidden: fastmcp handles the exception after handle_api_error now."""
        secret = "SECRETCOOKIE482"
        stored = {"cookies": f"_note_session_v5={secret}", "user_id": "1", "username": "u", "created_at": 1}
        (tmp_path / "session.json").write_text(json.dumps(stored), encoding="utf-8")
        monkeypatch.setattr("note_mcp.decorators._session_manager", FileBasedSessionManager(data_dir=tmp_path))
        # fastmcp's logger does not propagate, so caplog would not see it
        monkeypatch.setattr(logging.getLogger("fastmcp"), "propagate", True)

        with caplog.at_level(logging.DEBUG):
            is_error, text = await _call("note_get_article", {"article_id": "n1"})

        assert is_error
        assert text.startswith("エラー [session_corrupted]: ")
        assert "NoteAPIError in note_get_article: code=session_corrupted" in caplog.text
        assert "Error calling tool 'note_get_article'" in caplog.text
        assert secret not in text
        assert secret not in caplog.text


class TestInvalidArguments:
    """The failures the note_* tools word themselves."""

    @pytest.mark.asyncio
    async def test_set_username(self, logged_in: MagicMock) -> None:
        assert await _call("note_set_username", {"username": "名前"}) == (
            True,
            "無効なユーザー名です。英数字、アンダースコア、ハイフンのみ使用できます。",
        )
        logged_in.save.assert_not_called()

    @pytest.mark.asyncio
    async def test_list_articles_status(self, logged_in: MagicMock) -> None:
        with patch("note_mcp.server.list_articles", AsyncMock()) as list_articles:
            result = await _call("note_list_articles", {"status": "x"})

        assert result == (True, "無効なステータスです: x。draft/published/allのいずれかを指定してください。")
        list_articles.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("arguments", [{}, {"title": "t"}, {"body": "b"}])
    async def test_publish_without_an_article(self, logged_in: MagicMock, arguments: dict[str, str]) -> None:
        with patch("note_mcp.server.publish_article", AsyncMock()) as publish:
            result = await _call("note_publish_article", arguments)

        assert result == (True, "article_idまたは（titleとbody）のいずれかを指定してください。")
        publish.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("name", "arguments"), [("note_publish_article", {"article_id": "n1"}), ("note_create_from_file", {})]
    )
    async def test_file(self, logged_in: MagicMock, tmp_path: Path, name: str, arguments: dict[str, str]) -> None:
        missing, untitled = tmp_path / "missing.md", tmp_path / "untitled.md"
        untitled.write_text("本文だけ", encoding="utf-8")
        with (
            patch("note_mcp.server.publish_article", AsyncMock()) as publish,
            patch("note_mcp.server.create_draft", AsyncMock()) as create,
        ):
            results = [await _call(name, {**arguments, "file_path": str(path)}) for path in (missing, untitled)]

        assert results == [
            (True, f"ファイルが見つかりません: {missing}"),
            (True, f"ファイル解析エラー: タイトルが見つかりません: {untitled}"),
        ]
        publish.assert_not_awaited()
        create.assert_not_awaited()


class TestCheckAuth:
    """The answers to the question are results; not being able to answer is an error."""

    @pytest.mark.asyncio
    async def test_answers_are_results(self, logged_in: MagicMock) -> None:
        logged_in.has_session.return_value = False
        assert await _call("note_check_auth") == (False, "未認証です。note_loginを使用してログインしてください。")

        logged_in.has_session.return_value = True
        logged_in.load.return_value = _SESSION.model_copy(update={"expires_at": 1})
        assert await _call("note_check_auth") == (
            False,
            "セッションの有効期限が切れています。note_loginで再ログインしてください。",
        )

        logged_in.load.return_value = _SESSION
        rejected = NoteAPIError(code=ErrorCode.NOT_AUTHENTICATED, message="x")
        with patch("note_mcp.server.read_user", AsyncMock(side_effect=rejected)):
            assert await _call("note_check_auth") == (
                False,
                "保存済みのセッションは、note.comに受け付けられませんでした。note_loginで再ログインしてください。",
            )

    @pytest.mark.asyncio
    async def test_failed_check_is_an_error(self, logged_in: MagicMock) -> None:
        error = NoteAPIError(code=ErrorCode.API_ERROR, message="HTTP 503")
        with patch("note_mcp.server.read_user", AsyncMock(side_effect=error)):
            assert await _call("note_check_auth") == (True, "エラー [api_error]: HTTP 503")

    @pytest.mark.asyncio
    async def test_unreadable_session_is_an_error(self, logged_in: MagicMock) -> None:
        logged_in.load.side_effect = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="壊れています")

        assert await _call("note_check_auth") == (True, "エラー [session_corrupted]: 壊れています")


class TestPartlyFailedResult:
    @staticmethod
    def _bulk(deleted: int, failed: int) -> BulkDeleteResult:
        return BulkDeleteResult(
            success=failed == 0,
            total_count=deleted + failed,
            deleted_count=deleted,
            failed_count=failed,
            deleted_articles=[ArticleSummary(article_id="1", article_key="n1", title="消えた")] * deleted,
            failed_articles=[FailedArticle(article_id="2", article_key="n2", title="残った", error="拒否")] * failed,
            message="まとめ",
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("deleted", "failed", "expected"),
        [
            (0, 1, (True, "まとめ\n\n削除失敗:\n  - 残った: 拒否")),
            (1, 1, (False, "まとめ\n\n削除成功:\n  - 消えた\n\n削除失敗:\n  - 残った: 拒否")),
            (1, 0, (False, "まとめ\n\n削除成功:\n  - 消えた")),
            (0, 0, (False, "まとめ")),
        ],
    )
    async def test_bulk_deletion_is_an_error_only_when_nothing_was_deleted(
        self, logged_in: MagicMock, deleted: int, failed: int, expected: tuple[bool, str]
    ) -> None:
        with patch("note_mcp.server.delete_all_drafts", AsyncMock(return_value=self._bulk(deleted, failed))):
            assert await _call("note_delete_all_drafts", {"confirm": True}) == expected

    @pytest.mark.asyncio
    async def test_created_draft_with_failed_parts_is_a_result(self, logged_in: MagicMock, tmp_path: Path) -> None:
        source = tmp_path / "a.md"
        source.write_text("# 題\n\n![x](./missing.png)\n", encoding="utf-8")
        article = Article(
            id="1",
            key="n1",
            title="題",
            body="",
            status=ArticleStatus.DRAFT,
            failed_embed_urls=["https://www.python.org/"],
        )
        with patch("note_mcp.server.create_draft", AsyncMock(return_value=article)):
            from_file = await _call("note_create_from_file", {"file_path": str(source)})
            draft = await _call("note_create_draft", {"title": "題", "body": "b"})

        assert not from_file[0]
        assert "      - ./missing.png: ファイルが見つかりません" in from_file[1].splitlines()
        assert not draft[0]
        assert "  - https://www.python.org/" in draft[1].splitlines()


@pytest.fixture
def investigator() -> FastMCP:
    server: FastMCP = FastMCP("investigator-test")
    register_investigator_tools(server)
    return server


# (tool, arguments, session method the tool calls)
_CAPTURE_TOOLS: list[tuple[str, dict[str, str], str]] = [
    ("investigator_navigate", {"url": "https://www.python.org/"}, "navigate"),
    ("investigator_click", {"selector": "button"}, "click"),
    ("investigator_type", {"selector": "input", "text": "x"}, "type_text"),
    ("investigator_press_key", {"key": "Enter"}, "press_key"),
    ("investigator_type_keys", {"text": "x"}, "type_keys"),
    ("investigator_screenshot", {}, "screenshot"),
    ("investigator_get_page_content", {}, "get_page_content"),
    ("investigator_get_traffic", {}, "get_traffic"),
    ("investigator_analyze", {"pattern": "/api/"}, "analyze_traffic"),
    ("investigator_export", {"output_path": "x.traffic.json"}, "export_traffic"),
]


class TestInvestigator:
    @staticmethod
    def _active(method: str, error: Exception) -> Any:
        """Make the active session's method, synchronous or not, raise error."""
        session = MagicMock()
        getattr(session, method).side_effect = error
        return patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=session))

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("name", "arguments", "method"), _CAPTURE_TOOLS)
    async def test_without_a_capture(
        self, investigator: FastMCP, name: str, arguments: dict[str, str], method: str
    ) -> None:
        with patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=None)):
            assert await _call(name, arguments, investigator) == (True, _NO_CAPTURE)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("name", "arguments", "method"), _CAPTURE_TOOLS)
    async def test_failed_operation(
        self, investigator: FastMCP, name: str, arguments: dict[str, str], method: str
    ) -> None:
        with self._active(method, RuntimeError("mitmdump exited")):
            assert await _call(name, arguments, investigator) == (True, "Error: mitmdump exited")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("index", "expected"),
        [
            (0, "Error: Navigation to https://www.python.org/ timed out."),
            (1, "Error: Click on 'button' timed out."),
            (2, "Error: Typing into 'input' timed out."),
        ],
    )
    async def test_playwright_timeout(self, investigator: FastMCP, index: int, expected: str) -> None:
        name, arguments, method = _CAPTURE_TOOLS[index]
        with self._active(method, PlaywrightTimeoutError("Timeout 30000ms exceeded.")):
            assert await _call(name, arguments, investigator) == (True, expected)

    @pytest.mark.asyncio
    async def test_unwritable_export(self, investigator: FastMCP) -> None:
        with self._active("export_traffic", OSError("disk full")):
            assert await _call("investigator_export", {"output_path": "x"}, investigator) == (
                True,
                "Error: Failed to write file: disk full",
            )

    @pytest.mark.asyncio
    async def test_failed_start(self, investigator: FastMCP) -> None:
        with patch.object(CaptureSessionManager, "get_or_create", AsyncMock(side_effect=RuntimeError("port in use"))):
            assert await _call("investigator_start_capture", {"domain": "note.com"}, investigator) == (
                True,
                "Error: Failed to start capture session: port in use",
            )

    @pytest.mark.asyncio
    async def test_status_without_a_capture_is_an_answer(self, investigator: FastMCP) -> None:
        with patch.object(CaptureSessionManager, "_instance", None):
            is_error, text = await _call("investigator_get_status", {}, investigator)

        assert not is_error
        assert json.loads(text) == {"active": False}

    @pytest.mark.asyncio
    async def test_no_matching_traffic_is_an_answer(self, investigator: FastMCP) -> None:
        session = MagicMock()
        session.analyze_traffic.return_value = "No traffic matching pattern: /api/"
        with patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=session)):
            assert await _call("investigator_analyze", {"pattern": "/api/"}, investigator) == (
                False,
                "No traffic matching pattern: /api/",
            )
