"""Tests for E2E cleanup helper functions.

Tests that the delete_draft_with_retry helper deletes a draft, and that
opening and closing the preview with preview_page_context keeps the article.

Issue #200: E2E tests were not cleaning up created articles.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from note_mcp.api.articles import create_draft, get_article
from note_mcp.api.deletion import delete_draft
from note_mcp.models import Article, ArticleInput, ErrorCode, NoteAPIError, Session
from tests.e2e.helpers import preview_page_context
from tests.e2e.helpers.cleanup import delete_draft_with_retry
from tests.e2e.helpers.titles import e2e_title

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_auth,
    pytest.mark.asyncio,
]


class TestDeleteDraftWithRetry:
    """Tests for delete_draft_with_retry helper."""

    @pytest_asyncio.fixture
    async def test_article(self, real_session: Session) -> str:
        """Create a test article and return its key (no auto-cleanup)."""
        title = e2e_title("Cleanup Test")
        article_input = ArticleInput(
            title=title,
            body="# Test Article\n\nThis is a test article for cleanup testing.",
        )
        article = await create_draft(real_session, article_input)
        return article.key

    async def test_delete_draft_with_retry_success(
        self,
        real_session: Session,
        test_article: str,
    ) -> None:
        """delete_draft_with_retry successfully deletes an article."""
        try:
            # Act
            await delete_draft_with_retry(real_session, test_article)

            # Assert: Article should no longer exist (a 403 or 5xx is a NoteAPIError too)
            with pytest.raises(NoteAPIError) as exc_info:
                await get_article(real_session, test_article)
            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
        except BaseException:
            # Not Exception: pytest.raises fails with a BaseException (Issue #435).
            # Not delete_draft_with_retry: it is what failed
            await delete_draft(real_session, test_article, confirm=True)
            raise

    async def test_delete_draft_with_retry_nonexistent(
        self,
        real_session: Session,
    ) -> None:
        """delete_draft_with_retry does not raise for non-existent article."""
        # Act & Assert: Should not raise, just log warning
        await delete_draft_with_retry(real_session, "n_nonexistent_key")


class TestPreviewPageContext:
    """Tests for preview_page_context."""

    async def test_preview_page_context_keeps_article(
        self,
        real_session: Session,
        draft_article: Article,  # Use fixture for auto-cleanup
    ) -> None:
        """The article still exists after the preview is opened and closed."""
        # Act: Open and close the preview
        async with preview_page_context(
            real_session,
            draft_article.key,
        ) as preview_page:
            assert preview_page is not None

        # Assert: Article should still exist (draft_article fixture will clean up)
        article = await get_article(real_session, draft_article.key)
        assert article.key == draft_article.key
