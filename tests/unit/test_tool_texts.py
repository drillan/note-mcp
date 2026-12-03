"""What the tools say about articles, names and their own behaviour (Issue #476)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from note_mcp.models import Article, ArticleListResult, ArticleStatus, Session
from note_mcp.server import mcp, note_list_articles, note_set_username
from tests.tool_error import tool_error

_SESSION = Session(cookies={"_note_session_v5": "s"}, user_id="1", username="u", created_at=1)


class TestListStatusLabel:
    @pytest.mark.parametrize(
        ("status", "label"),
        [
            (ArticleStatus.DRAFT, "下書き"),
            (ArticleStatus.PUBLISHED, "公開済み"),
            # Not called published: what note.com means by these was not measured
            (ArticleStatus.PRIVATE, "private"),
            (ArticleStatus.DELETED, "deleted"),
        ],
    )
    @pytest.mark.asyncio
    async def test_label_names_the_status(self, status: ArticleStatus, label: str) -> None:
        article = Article(id="1", key="n1", title="題", body="", status=status)
        result = ArticleListResult(articles=[article], total=1, page=1, has_more=False)
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.list_articles", AsyncMock(return_value=result)),
        ):
            manager.load.return_value = _SESSION
            text = await note_list_articles()

        assert f"  - [{label}] 題 (ID: 1、キー: n1)" in text.splitlines()


class TestSetUsername:
    @pytest.mark.parametrize("username", ["name\n", "na\nme", "", "名前"])
    @pytest.mark.asyncio
    async def test_invalid_name_is_not_saved(self, username: str) -> None:
        with (
            patch("note_mcp.decorators._session_manager") as decorator_manager,
            patch("note_mcp.server._session_manager") as manager,
        ):
            decorator_manager.load.return_value = _SESSION
            text = await tool_error(note_set_username(username))

        assert text == "無効なユーザー名です。英数字、アンダースコア、ハイフンのみ使用できます。"
        manager.save.assert_not_called()


class TestToolDescriptions:
    @staticmethod
    async def _tool(name: str) -> tuple[str, dict[str, dict[str, str]]]:
        tool = await mcp.get_tool(name)
        assert tool is not None
        assert tool.description is not None
        return tool.description, tool.parameters["properties"]

    @pytest.mark.asyncio
    async def test_preview_says_that_no_window_is_shown_by_default(self) -> None:
        description, _ = await self._tool("note_show_preview")

        assert "NOTE_MCP_TEST_HEADLESS=false" in description
        assert "画面には何も表示されません" in description

    @pytest.mark.parametrize("name", ["note_get_article", "note_insert_body_image", "note_publish_article"])
    @pytest.mark.asyncio
    async def test_article_id_that_must_be_a_key_says_so(self, name: str) -> None:
        _, parameters = await self._tool(name)

        assert "記事のキー（例: n1234567890ab" in parameters["article_id"]["description"]
        assert "数値" not in parameters["article_id"]["description"]

    @pytest.mark.parametrize(
        ("name", "parameter"), [("note_update_article", "article_id"), ("note_upload_eyecatch", "note_id")]
    )
    @pytest.mark.asyncio
    async def test_id_that_takes_both_forms_says_so(self, name: str, parameter: str) -> None:
        _, parameters = await self._tool(name)

        assert "記事のキー（例: n1234567890ab）または数字のID" in parameters[parameter]["description"]

    @pytest.mark.asyncio
    async def test_set_username_says_that_it_is_not_normally_used(self) -> None:
        """A login that cannot get the username fails and saves no session (Issue #504)."""
        description, _ = await self._tool("note_set_username")

        assert "通常は使いません" in description
        assert "取得に失敗した場合に使用" not in description

    @pytest.mark.asyncio
    async def test_image_insertion_does_not_claim_to_use_the_editor(self) -> None:
        description, _ = await self._tool("note_insert_body_image")

        assert "ProseMirror" not in description
