"""Unit tests for draft deletion (api/deletion.py): delete_draft and delete_all_drafts."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import httpx2
import pytest

from note_mcp.api.deletion import delete_all_drafts, delete_draft
from note_mcp.api.listing import NOTE_LIST_MAX_PAGES
from note_mcp.models import (
    ArticleStatus,
    BulkDeletePreview,
    BulkDeleteResult,
    DeletePreview,
    DeleteResult,
    ErrorCode,
    NoteAPIError,
    Session,
)
from tests.api_patch import patch_api_client
from tests.fixtures import load_note_response


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
        user_id="test_user_123",
        username="testuser",
        created_at=1700000000,
    )


def create_mock_article_data(
    article_id: str = "12345678",
    article_key: str = "n1234567890ab",
    title: str = "テスト記事",
    status: str = "draft",
) -> dict[str, Any]:
    """Create mock article data for API responses."""
    return {
        "id": article_id,
        "key": article_key,
        "name": title,
        "body": "<p>Test content</p>",
        "status": status,
        # Sent for drafts, published and deleted articles alike (recorded, Issue #321)
        "hashtag_notes": [],
    }


class TestDeleteDraftConfirmFalse:
    """T021: Unit tests for delete_draft with confirm=False."""

    @pytest.mark.asyncio
    async def test_delete_draft_confirm_false_returns_preview(self) -> None:
        """Test that confirm=False returns a DeletePreview without deleting."""
        session = create_mock_session()
        article_data = create_mock_article_data()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            result = await delete_draft(session, "n1234567890ab", confirm=False)

            # Verify preview is returned
            assert isinstance(result, DeletePreview)
            assert result.article_id == "12345678"
            assert result.article_key == "n1234567890ab"
            assert result.article_title == "テスト記事"
            assert result.status == ArticleStatus.DRAFT
            assert "confirm=True" in result.message

            # Verify delete was NOT called
            mock_client.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_draft_confirm_false_message_content(self) -> None:
        """Test that preview message includes article title and confirmation prompt."""
        session = create_mock_session()
        article_data = create_mock_article_data(title="重要な下書き")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            result = await delete_draft(session, "n1234567890ab", confirm=False)

            assert isinstance(result, DeletePreview)
            assert "重要な下書き" in result.message
            assert "削除しますか" in result.message


class TestDeleteDraftConfirmTrue:
    """T022: Unit tests for delete_draft with confirm=True."""

    @pytest.mark.asyncio
    async def test_delete_draft_confirm_true_executes_deletion(self) -> None:
        """Test that confirm=True actually deletes the article."""
        session = create_mock_session()
        article_data = create_mock_article_data()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client.delete.return_value = load_note_response("delete_note.json")
            mock_client_cls.return_value = mock_client

            result = await delete_draft(session, "n1234567890ab", confirm=True)

            # Verify DeleteResult is returned
            assert isinstance(result, DeleteResult)
            assert result.success is True
            assert result.article_id == "12345678"
            assert result.article_key == "n1234567890ab"
            assert result.article_title == "テスト記事"
            assert "削除しました" in result.message

            # Verify delete WAS called with correct path
            mock_client.delete.assert_called_once_with("/v1/notes/n/n1234567890ab")

    @pytest.mark.asyncio
    async def test_delete_draft_success_message_includes_article_info(self) -> None:
        """Test that success message includes article title and key."""
        session = create_mock_session()
        article_data = create_mock_article_data(
            article_key="n9876543210dc",
            title="完成した下書き",
        )

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client.delete.return_value = load_note_response("delete_note.json")
            mock_client_cls.return_value = mock_client

            result = await delete_draft(session, "n9876543210dc", confirm=True)

            assert isinstance(result, DeleteResult)
            assert "完成した下書き" in result.message
            assert "n9876543210dc" in result.message


class TestDeleteDraftUnauthenticated:
    """T023: Unit tests for delete_draft when unauthenticated."""

    @pytest.mark.asyncio
    async def test_delete_draft_unauthenticated_raises_error(self) -> None:
        """Test that unauthenticated requests raise NoteAPIError."""
        session = create_mock_session()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = NoteAPIError(
                code=ErrorCode.NOT_AUTHENTICATED,
                message="Authentication required. Please log in first.",
                details={"status_code": 401},
            )
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n1234567890ab", confirm=True)

            assert exc_info.value.code == ErrorCode.NOT_AUTHENTICATED


class TestDeleteDraftPublishedArticle:
    """T028: Unit tests for delete_draft with published article."""

    @pytest.mark.asyncio
    async def test_delete_draft_published_article_raises_error(self) -> None:
        """Test that attempting to delete a published article raises an error."""
        session = create_mock_session()
        article_data = create_mock_article_data(status="published")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n1234567890ab", confirm=True)

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert "公開済み記事は削除できません" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_delete_draft_published_article_no_delete_call(self) -> None:
        """Test that delete API is NOT called for published articles."""
        session = create_mock_session()
        article_data = create_mock_article_data(status="published")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError):
                await delete_draft(session, "n1234567890ab", confirm=True)

            # Verify delete was NOT called
            mock_client.delete.assert_not_called()


class TestDeleteDraftDeletedArticle:
    """Unit tests for delete_draft with deleted article.

    Issue #209: delete_draft should raise an error when attempting to
    delete an already deleted article.
    """

    @pytest.mark.asyncio
    async def test_delete_draft_deleted_article_raises_error(self) -> None:
        """Test that attempting to delete a deleted article raises an error."""
        session = create_mock_session()
        article_data = create_mock_article_data(status="deleted")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n1234567890ab", confirm=True)

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
            assert "deleted" in exc_info.value.message.lower()

    @pytest.mark.asyncio
    async def test_delete_draft_deleted_article_no_delete_call(self) -> None:
        """Test that delete API is NOT called for deleted articles."""
        session = create_mock_session()
        article_data = create_mock_article_data(status="deleted")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError):
                await delete_draft(session, "n1234567890ab", confirm=True)

            # Verify delete was NOT called
            mock_client.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_draft_deleted_article_preview_mode(self) -> None:
        """Test that confirm=False also raises error for deleted article."""
        session = create_mock_session()
        article_data = create_mock_article_data(status="deleted")

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": article_data}
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n1234567890ab", confirm=False)

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND


class TestDeleteDraftNotFound:
    """T039: Unit tests for delete_draft when article not found."""

    @pytest.mark.asyncio
    async def test_delete_draft_not_found_raises_error(self) -> None:
        """Test that deleting non-existent article raises ARTICLE_NOT_FOUND error."""
        session = create_mock_session()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = NoteAPIError(
                code=ErrorCode.ARTICLE_NOT_FOUND,
                message="Resource not found.",
                details={"status_code": 404},
            )
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n0000000000xx", confirm=True)

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND


class TestDeleteDraftAccessDenied:
    """T040: Unit tests for delete_draft when access denied."""

    @pytest.mark.asyncio
    async def test_delete_draft_access_denied_raises_error(self) -> None:
        """Test that deleting another user's article raises API_ERROR."""
        session = create_mock_session()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = NoteAPIError(
                code=ErrorCode.API_ERROR,
                message="Access denied.",
                details={"status_code": 403},
            )
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(session, "n0ther0user0article", confirm=True)

            assert exc_info.value.code == ErrorCode.API_ERROR


def create_mock_article_list_response(
    articles: list[dict[str, Any]],
    total_count: int | None = None,
    is_last_page: bool = True,
) -> dict[str, Any]:
    """Create mock list_articles response."""
    return {
        "data": {
            "notes": articles,
            "totalCount": total_count if total_count is not None else len(articles),
            "isLastPage": is_last_page,
        }
    }


def create_paginated_get_side_effect(
    first_page_articles: list[dict[str, Any]],
) -> Any:
    """Create a side_effect function for paginated GET responses.

    Returns articles on page 1, empty list on subsequent pages.
    """
    first_response = create_mock_article_list_response(first_page_articles)
    empty_response = create_mock_article_list_response([])

    def side_effect(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if params and params.get("page", 1) == 1:
            return first_response
        return empty_response

    return side_effect


def create_mock_draft_article(
    article_id: str,
    article_key: str,
    title: str,
) -> dict[str, Any]:
    """Create mock draft article data."""
    return {
        "id": article_id,
        "key": article_key,
        "name": title,
        "body": "<p>Test content</p>",
        "status": "draft",
    }


class TestDeleteAllDraftsConfirmFalse:
    """T031: Unit tests for delete_all_drafts with confirm=False."""

    @pytest.mark.asyncio
    async def test_delete_all_drafts_confirm_false_returns_preview(self) -> None:
        """Test that confirm=False returns a BulkDeletePreview without deleting."""
        session = create_mock_session()
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "下書き1"),
            create_mock_draft_article("222", "n2222222222bb", "下書き2"),
            create_mock_draft_article("333", "n3333333333cc", "下書き3"),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=False)

            # Verify preview is returned
            assert isinstance(result, BulkDeletePreview)
            assert result.total_count == 3
            assert len(result.articles) == 3
            assert result.articles[0].title == "下書き1"
            assert result.articles[1].title == "下書き2"
            assert result.articles[2].title == "下書き3"
            assert "3件" in result.message
            assert "confirm=True" in result.message

            # Verify delete was NOT called
            mock_client.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_all_drafts_confirm_false_includes_article_details(
        self,
    ) -> None:
        """Test that preview includes article details."""
        session = create_mock_session()
        drafts = [
            create_mock_draft_article("123", "nabc123def456", "重要な下書き"),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=False)

            assert isinstance(result, BulkDeletePreview)
            assert result.articles[0].article_id == "123"
            assert result.articles[0].article_key == "nabc123def456"
            assert result.articles[0].title == "重要な下書き"


class TestDeleteAllDraftsConfirmTrue:
    """T032: Unit tests for delete_all_drafts with confirm=True."""

    @pytest.mark.asyncio
    async def test_delete_all_drafts_confirm_true_executes_bulk_deletion(self) -> None:
        """Test that confirm=True actually deletes all drafts."""
        session = create_mock_session()
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "下書き1"),
            create_mock_draft_article("222", "n2222222222bb", "下書き2"),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
            mock_client.delete.return_value = load_note_response("delete_note.json")
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=True)

            # Verify BulkDeleteResult is returned
            assert isinstance(result, BulkDeleteResult)
            assert result.success is True
            assert result.total_count == 2
            assert result.deleted_count == 2
            assert result.failed_count == 0
            assert len(result.deleted_articles) == 2
            assert len(result.failed_articles) == 0
            assert "2件" in result.message

            # Verify delete was called for each draft
            assert mock_client.delete.call_count == 2
            mock_client.delete.assert_any_call("/v1/notes/n/n1111111111aa")
            mock_client.delete.assert_any_call("/v1/notes/n/n2222222222bb")


class TestDeleteAllDraftsNoDrafts:
    """T033: Unit tests for delete_all_drafts when no drafts exist."""

    @pytest.mark.asyncio
    async def test_delete_all_drafts_no_drafts_returns_empty_preview(self) -> None:
        """Test that having no drafts returns appropriate preview."""
        session = create_mock_session()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect([])
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=False)

            assert isinstance(result, BulkDeletePreview)
            assert result.total_count == 0
            assert len(result.articles) == 0
            assert "削除対象の下書きがありません" in result.message

    @pytest.mark.asyncio
    async def test_delete_all_drafts_no_drafts_confirm_true_returns_empty_result(
        self,
    ) -> None:
        """Test that trying to delete when no drafts returns empty result."""
        session = create_mock_session()

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect([])
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=True)

            assert isinstance(result, BulkDeleteResult)
            assert result.success is True  # Nothing to fail
            assert result.total_count == 0
            assert result.deleted_count == 0
            assert result.failed_count == 0


class TestDeleteAllDraftsPartialFailure:
    """T034: Unit tests for delete_all_drafts with partial failures."""

    @pytest.mark.asyncio
    async def test_delete_all_drafts_partial_failure_returns_detailed_result(
        self,
    ) -> None:
        """Test that partial failures are reported in result."""
        session = create_mock_session()
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "成功する下書き"),
            create_mock_draft_article("222", "n2222222222bb", "失敗する下書き"),
            create_mock_draft_article("333", "n3333333333cc", "もう一つ成功"),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)

            # First and third succeed, second fails
            def delete_side_effect(path: str) -> dict[str, Any]:
                if "n2222222222bb" in path:
                    raise NoteAPIError(
                        code=ErrorCode.API_ERROR,
                        message="削除に失敗しました",
                        details={"status_code": 500},
                    )
                return load_note_response("delete_note.json")

            mock_client.delete.side_effect = delete_side_effect
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=True)

            # Verify partial success result
            assert isinstance(result, BulkDeleteResult)
            assert result.success is False  # Not all succeeded
            assert result.total_count == 3
            assert result.deleted_count == 2
            assert result.failed_count == 1
            assert len(result.deleted_articles) == 2
            assert len(result.failed_articles) == 1

            # Check failed article details
            failed = result.failed_articles[0]
            assert failed.article_id == "222"
            assert failed.article_key == "n2222222222bb"
            assert failed.title == "失敗する下書き"
            assert "削除に失敗しました" in failed.error

    @pytest.mark.asyncio
    async def test_delete_all_drafts_all_fail_returns_failure_result(self) -> None:
        """Test that complete failure is properly reported."""
        session = create_mock_session()
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "失敗1"),
            create_mock_draft_article("222", "n2222222222bb", "失敗2"),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
            mock_client.delete.side_effect = NoteAPIError(
                code=ErrorCode.API_ERROR,
                message="サーバーエラー",
                details={"status_code": 500},
            )
            mock_client_cls.return_value = mock_client

            result = await delete_all_drafts(session, confirm=True)

            assert isinstance(result, BulkDeleteResult)
            assert result.success is False
            assert result.total_count == 2
            assert result.deleted_count == 0
            assert result.failed_count == 2
            assert len(result.deleted_articles) == 0
            assert len(result.failed_articles) == 2


class TestDeleteAllDraftsIncompleteListItem:
    """FR-010: a list item without id or key stops the operation instead of being skipped."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("missing", ["id", "key"])
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_missing_field_raises_and_deletes_nothing(self, missing: str, confirm: bool) -> None:
        broken = create_mock_draft_article("222", "n2222222222bb", "壊れた下書き")
        del broken[missing]
        drafts = [create_mock_draft_article("111", "n1111111111aa", "下書き1"), broken]

        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(session=create_mock_session(), confirm=confirm)

            mock_client.delete.assert_not_called()

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert f"data.notes.1.{missing}" in exc_info.value.message


class TestDeleteAllDraftsArticle6Compliance:
    """Tests for delete_all_drafts Article 6 (Data Accuracy Mandate) compliance.

    Article 6 requires:
    - No implicit fallback to default values for required fields
    - Missing id/key stops the whole operation (TestDeleteAllDraftsIncompleteListItem)
    """

    @pytest.fixture
    def mock_session(self) -> Session:
        """Create a mock session for testing."""
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    @pytest.mark.asyncio
    async def test_accepts_notes_with_missing_title(self, mock_session: Session) -> None:
        """Notes with missing 'name' (title) should be accepted with empty title."""
        # Title is optional for display purposes
        page1_response = {
            "data": {
                "notes": [
                    {"id": "111", "key": "n111aaa", "name": "Has Title", "status": "draft"},
                    {"id": "222", "key": "n222bbb", "status": "draft"},  # Missing name - OK, it's display-only
                ],
                "totalCount": 2,
                "isLastPage": False,
            }
        }
        page2_response: dict[str, Any] = {"data": {"notes": [], "totalCount": 2, "isLastPage": True}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=[page1_response, page2_response])

            result = await delete_all_drafts(mock_session, confirm=False)

            # Both notes should be included (title is optional)
            assert result.total_count == 2
            assert isinstance(result, BulkDeletePreview)
            assert result.articles[0].title == "Has Title"
            assert result.articles[1].title == ""


def _patch_list_pages(mock_client_cls: Any, pages: list[dict[str, Any]]) -> AsyncMock:
    """Make the patched client return the given list pages in order."""
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.get.side_effect = pages
    mock_client.delete.return_value = load_note_response("delete_note.json")
    mock_client_cls.return_value = mock_client
    return mock_client


class TestDeleteAllDraftsLastPage:
    """Issue #307: the list ends at the page with isLastPage, and an unfinished list raises."""

    @pytest.mark.asyncio
    async def test_stops_at_first_page_marked_last(self) -> None:
        page = create_mock_article_list_response(
            [create_mock_draft_article("111", "n1111111111aa", "下書き1")], is_last_page=True
        )

        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, [page])

            result = await delete_all_drafts(create_mock_session(), confirm=False)

        assert isinstance(result, BulkDeletePreview)
        assert result.total_count == 1
        assert mock_client.get.call_count == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_collects_every_page_until_the_last(self, confirm: bool) -> None:
        pages = [
            create_mock_article_list_response(
                [create_mock_draft_article("111", "n1111111111aa", "下書き1")], total_count=2, is_last_page=False
            ),
            create_mock_article_list_response(
                [create_mock_draft_article("222", "n2222222222bb", "下書き2")], total_count=2, is_last_page=True
            ),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, pages)

            result = await delete_all_drafts(create_mock_session(), confirm=confirm)

        assert result.total_count == 2
        assert mock_client.get.call_count == 2
        assert [call.kwargs["params"]["page"] for call in mock_client.get.call_args_list] == [1, 2]
        if confirm:
            assert isinstance(result, BulkDeleteResult)
            assert [a.article_key for a in result.deleted_articles] == ["n1111111111aa", "n2222222222bb"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_raises_without_deleting_when_max_pages_reached(self, confirm: bool) -> None:
        pages = [
            create_mock_article_list_response(
                [create_mock_draft_article(str(n), f"n{n:012d}", f"下書き{n}")], is_last_page=False
            )
            for n in range(1, NOTE_LIST_MAX_PAGES + 1)
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, pages)

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=confirm)

        mock_client.delete.assert_not_called()
        assert mock_client.get.call_count == NOTE_LIST_MAX_PAGES
        assert exc_info.value.code == ErrorCode.API_ERROR
        assert f"{NOTE_LIST_MAX_PAGES}ページ" in exc_info.value.message
        assert "削除は行っていません" in exc_info.value.message
        assert exc_info.value.details == {
            "max_pages": NOTE_LIST_MAX_PAGES,
            "listed_count": NOTE_LIST_MAX_PAGES,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_raises_without_deleting_on_empty_page_not_marked_last(self, confirm: bool) -> None:
        pages = [
            create_mock_article_list_response(
                [create_mock_draft_article("111", "n1111111111aa", "下書き1")], total_count=2, is_last_page=False
            ),
            create_mock_article_list_response([], total_count=2, is_last_page=False),
        ]

        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, pages)

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=confirm)

        mock_client.delete.assert_not_called()
        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "削除は行っていません" in exc_info.value.message
        assert exc_info.value.details == {"page": 2, "listed_count": 1}


def _mock_client_deleting(
    drafts: list[dict[str, Any]],
    delete_side_effect: Any,
) -> AsyncMock:
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.get.side_effect = create_paginated_get_side_effect(drafts)
    mock_client.delete.side_effect = delete_side_effect
    return mock_client


def _failing_on(failures: dict[str, BaseException]) -> Any:
    def side_effect(path: str) -> dict[str, Any]:
        for key, error in failures.items():
            if key in path:
                raise error
        return load_note_response("delete_note.json")

    return side_effect


class TestDeleteAllDraftsInterrupted:
    """Issue #374: a failure other than NoteAPIError stops the deletion and reports what was done."""

    @pytest.mark.asyncio
    async def test_transport_error_stops_and_reports_deleted_and_remaining(self) -> None:
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "一つ目"),
            create_mock_draft_article("222", "n2222222222bb", "二つ目"),
            create_mock_draft_article("333", "n3333333333cc", "三つ目"),
        ]
        cause = httpx2.ReadTimeout("timed out")
        with patch_api_client() as mock_client_cls:
            mock_client = _mock_client_deleting(drafts, _failing_on({"n2222222222bb": cause}))
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=True)

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert error.__cause__ is cause
        assert error.details == {
            "cause_type": "ReadTimeout",
            "total_count": 3,
            "interrupted_article_key": "n2222222222bb",
            "deleted_article_keys": ["n1111111111aa"],
            "failed_articles": [],
            "remaining_count": 1,
        }
        assert mock_client.delete.call_count == 2
        assert error.message == (
            "ReadTimeout: timed out。下書き3件のうち「二つ目」(n2222222222bb)の削除中に失敗したため中断しました。"
            "この下書きは削除されたか分かりません。1件は削除していません。\n"
            "\n"
            "削除成功:\n"
            "  - 一つ目 (キー: n1111111111aa)"
        )

    @pytest.mark.asyncio
    async def test_reports_note_api_errors_collected_before_the_interruption(self) -> None:
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "失敗した"),
            create_mock_draft_article("222", "n2222222222bb", "消えた"),
            create_mock_draft_article("333", "n3333333333cc", "中断した"),
            create_mock_draft_article("444", "n4444444444dd", "残った"),
        ]
        failures: dict[str, BaseException] = {
            "n1111111111aa": NoteAPIError(code=ErrorCode.API_ERROR, message="サーバーエラー"),
            "n3333333333cc": httpx2.ConnectTimeout("timed out"),
        }
        with patch_api_client() as mock_client_cls:
            mock_client_cls.return_value = _mock_client_deleting(drafts, _failing_on(failures))

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=True)

        error = exc_info.value
        assert error.details["deleted_article_keys"] == ["n2222222222bb"]
        assert error.details["failed_articles"] == [
            {"article_key": "n1111111111aa", "title": "失敗した", "error": "サーバーエラー"}
        ]
        assert error.details["interrupted_article_key"] == "n3333333333cc"
        assert error.details["remaining_count"] == 1
        assert error.message.endswith(
            "削除成功:\n  - 消えた (キー: n2222222222bb)\n\n削除失敗:\n  - 失敗した: サーバーエラー"
        )

    @pytest.mark.asyncio
    async def test_interruption_on_first_draft_lists_no_deletion(self) -> None:
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "一つ目"),
            create_mock_draft_article("222", "n2222222222bb", "二つ目"),
        ]
        with patch_api_client() as mock_client_cls:
            mock_client_cls.return_value = _mock_client_deleting(
                drafts, _failing_on({"n1111111111aa": httpx2.ReadTimeout("timed out")})
            )

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=True)

        error = exc_info.value
        assert error.details["deleted_article_keys"] == []
        assert error.details["remaining_count"] == 1
        assert error.message == (
            "ReadTimeout: timed out。下書き2件のうち「一つ目」(n1111111111aa)の削除中に失敗したため中断しました。"
            "この下書きは削除されたか分かりません。1件は削除していません。"
        )

    @pytest.mark.asyncio
    async def test_cancellation_propagates_unchanged(self) -> None:
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "一つ目"),
            create_mock_draft_article("222", "n2222222222bb", "二つ目"),
            create_mock_draft_article("333", "n3333333333cc", "三つ目"),
        ]
        with patch_api_client() as mock_client_cls:
            mock_client = _mock_client_deleting(drafts, _failing_on({"n2222222222bb": asyncio.CancelledError()}))
            mock_client_cls.return_value = mock_client

            with pytest.raises(asyncio.CancelledError):
                await delete_all_drafts(create_mock_session(), confirm=True)

        assert mock_client.delete.call_count == 2


class TestDeletesOnlyDrafts:
    """Issue #465: no DELETE is sent for an article whose status is not draft.

    The mixed lists are made by hand after what was measured on the dev account
    (2026-12-02): publish_status filters nothing, and a published article with
    unpublished edits has the status "published" and the edits in noteDraft.
    """

    @staticmethod
    def _mixed_pages() -> list[dict[str, Any]]:
        def note(number: int, status: str, draft_title: str | None = None) -> dict[str, Any]:
            return {
                "id": number,
                "key": f"n{number:012d}",
                "name": f"記事{number}",
                "status": status,
                "noteDraft": {"name": draft_title} if draft_title else None,
            }

        return [
            create_mock_article_list_response(
                [note(1, "published"), note(2, "draft", "変更後2"), note(3, "published", "変更後3")],
                total_count=6,
                is_last_page=False,
            ),
            create_mock_article_list_response(
                [note(4, "private"), note(5, "deleted"), note(6, "draft")], total_count=6
            ),
        ]

    @pytest.mark.asyncio
    async def test_bulk_deletion_skips_other_statuses(self) -> None:
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, self._mixed_pages())

            result = await delete_all_drafts(create_mock_session(), confirm=True)

        assert [call.args[0] for call in mock_client.delete.call_args_list] == [
            "/v1/notes/n/n000000000002",
            "/v1/notes/n/n000000000006",
        ]
        assert isinstance(result, BulkDeleteResult)
        assert (result.total_count, result.deleted_count, result.failed_count) == (2, 2, 0)

    @pytest.mark.asyncio
    async def test_preview_shows_the_same_targets_with_the_draft_title(self) -> None:
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, self._mixed_pages())

            result = await delete_all_drafts(create_mock_session(), confirm=False)

        mock_client.delete.assert_not_called()
        assert isinstance(result, BulkDeletePreview)
        assert result.total_count == 2
        # noteDraft.name first, as note_list_articles (Issue #319)
        assert [(a.article_key, a.title) for a in result.articles] == [
            ("n000000000002", "変更後2"),
            ("n000000000006", "記事6"),
        ]
        assert result.message == (
            "2件の下書き記事を削除しますか？公開済みの記事は対象外です。confirm=True を指定して再度呼び出してください。"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_only_published_articles_means_nothing_to_delete(self, confirm: bool) -> None:
        page = create_mock_article_list_response(
            [{"id": 1, "key": "n000000000001", "name": "公開中", "status": "published"}]
        )
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, [page])

            result = await delete_all_drafts(create_mock_session(), confirm=confirm)

        mock_client.delete.assert_not_called()
        assert result.total_count == 0
        assert result.message == "削除対象の下書きがありません。"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_unknown_status_stops_before_any_deletion(self, confirm: bool) -> None:
        page = create_mock_article_list_response(
            [
                create_mock_draft_article("1", "n000000000001", "下書き"),
                {"id": 2, "key": "n000000000002", "name": "未知", "status": "reserved"},
            ]
        )
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, [page])

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_all_drafts(create_mock_session(), confirm=confirm)

        mock_client.delete.assert_not_called()
        assert "data.notes.1.status" in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize("confirm", [False, True])
    async def test_single_deletion_refuses_a_private_article(self, confirm: bool) -> None:
        # Made by hand: whether note.com returns "private" for an article was not measured
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, [])
            mock_client.get.side_effect = None
            mock_client.get.return_value = {"data": create_mock_article_data(status="private")}

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(create_mock_session(), "n1234567890ab", confirm=confirm)

        mock_client.delete.assert_not_called()
        assert exc_info.value.code == ErrorCode.API_ERROR
        assert exc_info.value.message == "下書き以外の記事は削除できません（ステータス: private）。"
        assert exc_info.value.details == {"article_key": "n1234567890ab", "status": "private"}

    @pytest.mark.asyncio
    async def test_single_deletion_refuses_a_published_article_with_edits(self) -> None:
        recorded = load_note_response("note_detail_published_draft_edits.json")
        with patch_api_client() as mock_client_cls:
            mock_client = _patch_list_pages(mock_client_cls, [recorded])

            with pytest.raises(NoteAPIError):
                await delete_draft(create_mock_session(), recorded["data"]["key"], confirm=True)

        mock_client.delete.assert_not_called()


# Made for these tests: only result true is recorded (delete_note.json)
_UNSUCCESSFUL_RESPONSES = [
    pytest.param({"data": {"result": False}}, "result が false", id="false"),
    pytest.param({"data": {}}, "data.result", id="no result"),
    pytest.param({"data": {"result": "true"}}, "data.result", id="not a boolean"),
]


class TestDeletionResult:
    """Issue #470: a draft is reported as deleted only when note.com answers result true."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("response", "expected"), _UNSUCCESSFUL_RESPONSES)
    async def test_single_deletion_raises(self, response: dict[str, Any], expected: str) -> None:
        with patch_api_client() as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client.get.return_value = {"data": create_mock_article_data()}
            mock_client.delete.return_value = response
            mock_client_cls.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await delete_draft(create_mock_session(), "n1234567890ab", confirm=True)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "下書きの削除" in exc_info.value.message
        assert expected in exc_info.value.message

    @pytest.mark.asyncio
    async def test_bulk_deletion_collects_it_and_goes_on(self) -> None:
        drafts = [
            create_mock_draft_article("111", "n1111111111aa", "一つ目"),
            create_mock_draft_article("222", "n2222222222bb", "二つ目"),
        ]
        with patch_api_client() as mock_client_cls:
            mock_client_cls.return_value = _mock_client_deleting(
                drafts, [{"data": {"result": False}}, load_note_response("delete_note.json")]
            )

            result = await delete_all_drafts(create_mock_session(), confirm=True)

        assert isinstance(result, BulkDeleteResult)
        assert result.success is False
        assert [failed.article_key for failed in result.failed_articles] == ["n1111111111aa"]
        assert [deleted.article_key for deleted in result.deleted_articles] == ["n2222222222bb"]
