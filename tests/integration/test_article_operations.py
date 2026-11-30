"""Integration tests for article operations."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, patch

import pytest

from note_mcp.api.articles import create_draft, get_article, update_article
from note_mcp.api.embeds import EmbedResolution
from note_mcp.models import Article, ArticleInput, ArticleStatus, Session
from tests.api_patch import patch_api_client

if TYPE_CHECKING:
    pass


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


class TestCreateDraft:
    """Tests for create_draft function."""

    @pytest.mark.asyncio
    async def test_create_draft_success(self) -> None:
        """Test successful draft creation via API."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="Test Article",
            body="# Hello\n\nThis is a test article.",
            tags=["test", "python"],
        )

        mock_response = {
            "data": {
                "id": "123456",
                "key": "n1234567890ab",
                "name": "Test Article",
                "body": "<h1>Hello</h1>\n<p>This is a test article.</p>\n",
                "status": "draft",
                "hashtags": [{"hashtag": {"name": "test"}}, {"hashtag": {"name": "python"}}],
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(side_effect=[mock_response, {"data": {"result": True}}])

            article = await create_draft(session, article_input)

            assert article.id == "123456"
            assert article.title == "Test Article"
            assert article.status == ArticleStatus.DRAFT
            assert "test" in article.tags
            assert "python" in article.tags
            # create_draft calls POST twice: /v1/text_notes and /v1/text_notes/draft_save
            assert mock_client.post.call_count == 2

    @pytest.mark.asyncio
    async def test_create_draft_converts_markdown_to_html(self) -> None:
        """Test that create_draft converts Markdown body to HTML."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="Test",
            body="**Bold** and *italic*",
        )

        mock_response = {
            "data": {
                "id": "123",
                "key": "n123",
                "name": "Test",
                "body": "<p><strong>Bold</strong> and <em>italic</em></p>\n",
                "status": "draft",
                "hashtags": [],
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(side_effect=[mock_response, {"data": {"result": True}}])

            await create_draft(session, article_input)

            # Verify that the API was called with HTML body
            call_args = mock_client.post.call_args
            assert call_args is not None
            _, kwargs = call_args
            payload = kwargs.get("json", {})
            # Body should be HTML, not Markdown
            assert "<strong>Bold</strong>" in payload.get("body", "")
            assert "<em>italic</em>" in payload.get("body", "")


class TestUpdateArticle:
    """Tests for update_article function."""

    @pytest.mark.asyncio
    async def test_update_article_success(self) -> None:
        """Test successful article update."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="Updated Title",
            body="Updated content",
        )

        # Issue #155: draft_save API returns {result, note_days_count, updated_at}, not article data
        mock_response = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": "2026-01-13T00:00:00Z",
            }
        }

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
            patch("note_mcp.api.articles.resolve_embed_keys") as mock_resolve_embeds,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            # Uses POST to draft_save endpoint
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.get = AsyncMock(return_value={"data": {"key": "n1234567890ab"}})
            mock_resolve.return_value = "123456"
            mock_resolve_embeds.return_value = EmbedResolution(html="<p>Updated content</p>\n", failed_urls=[])

            article = await update_article(session, "123456", article_input)

            # Article is constructed from input since draft_save doesn't return full article data
            assert article.id == "123456"
            assert article.title == "Updated Title"

    @pytest.mark.asyncio
    async def test_update_article_partial_update(self) -> None:
        """Test partial article update (title only)."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="New Title Only",
            body="",  # Empty body means no update
        )

        # Issue #155: draft_save API returns {result, note_days_count, updated_at}, not article data
        mock_response = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": "2026-01-13T00:00:00Z",
            }
        }

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
            patch("note_mcp.api.articles.resolve_embed_keys") as mock_resolve_embeds,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            # Uses POST to draft_save endpoint
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client.get = AsyncMock(return_value={"data": {"key": "n1234567890ab"}})
            mock_resolve.return_value = "123456"
            mock_resolve_embeds.return_value = EmbedResolution(html="", failed_urls=[])

            article = await update_article(session, "123456", article_input)

            # Article is constructed from input since draft_save doesn't return full article data
            assert article.title == "New Title Only"


class TestGetArticle:
    """Tests for get_article function."""

    @pytest.mark.asyncio
    async def test_get_article_success(self) -> None:
        """Test successful article retrieval via API."""

        session = create_mock_session()

        mock_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Existing Article",
            body="This is the existing content.\n\nWith multiple paragraphs.",
            status=ArticleStatus.DRAFT,
            tags=[],
        )

        with patch("note_mcp.api.articles.get_article_via_api") as mock_get:
            mock_get.return_value = mock_article

            article = await get_article(session, "123456")

            assert article.id == "123456"
            assert article.title == "Existing Article"
            assert "existing content" in article.body
            mock_get.assert_called_once_with(session, "123456")

    @pytest.mark.asyncio
    async def test_get_article_preserves_newlines(self) -> None:
        """Test that article body preserves newlines."""

        session = create_mock_session()

        mock_article = Article(
            id="123",
            key="n123",
            title="Test",
            body="Line 1\n\nLine 2\n\nLine 3",
            status=ArticleStatus.DRAFT,
            tags=[],
        )

        with patch("note_mcp.api.articles.get_article_via_api") as mock_get:
            mock_get.return_value = mock_article

            article = await get_article(session, "123")

            assert article.body.count("\n") >= 2

    @pytest.mark.asyncio
    async def test_get_article_returns_article_object(self) -> None:
        """Test that get_article returns proper Article object."""

        session = create_mock_session()

        mock_article = Article(
            id="789",
            key="n789",
            title="Test Title",
            body="Test body content",
            status=ArticleStatus.DRAFT,
            tags=[],
        )

        with patch("note_mcp.api.articles.get_article_via_api") as mock_get:
            mock_get.return_value = mock_article

            article = await get_article(session, "789")

            assert isinstance(article, Article)
            assert article.title == "Test Title"
            assert article.status == ArticleStatus.DRAFT


class TestCreateDraftWithEmbeds:
    """Integration tests for create_draft with embed URL resolution."""

    @pytest.mark.asyncio
    async def test_create_draft_resolves_youtube_embed(self) -> None:
        """Test that create_draft resolves YouTube embed keys via API."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="Article with YouTube",
            body="Check out this video:\n\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

        # Mock response for article creation
        mock_create_response = {
            "data": {
                "id": "123456",
                "key": "n1234567890ab",
                "name": "Article with YouTube",
                "body": "",
                "status": "draft",
                "hashtags": [],
            }
        }

        # Mock response for draft_save
        embed_html = (
            '<figure data-src="https://www.youtube.com/watch?v=dQw4w9WgXcQ" '
            'embedded-content-key="emb0076d44f4f7f"></figure>'
        )
        # Issue #155: draft_save returns only the save result
        mock_save_response = {"data": {"result": True, "note_days_count": 1, "updated_at": "2026-11-30T22:40:14+09:00"}}

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_embed_keys") as mock_resolve_embeds,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()

            # Different responses for different endpoints
            def mock_post(endpoint: str, **kwargs: object) -> dict[str, Any]:
                if "/v1/text_notes/draft_save" in endpoint:
                    return mock_save_response
                return mock_create_response

            mock_client.post = AsyncMock(side_effect=mock_post)
            mock_resolve_embeds.return_value = EmbedResolution(
                html=embed_html, failed_urls=["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
            )

            article = await create_draft(session, article_input)

            assert article.id == "123456"
            # Failed embed URLs are reported on the result (Issue #282, FR-007)
            assert article.failed_embed_urls == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
            # Verify both create and draft_save were called
            assert mock_client.post.call_count == 2
            # Verify resolve_embed_keys was called with correct article_key
            mock_resolve_embeds.assert_called_once()
            call_args = mock_resolve_embeds.call_args[0]
            assert call_args[2] == "n1234567890ab"  # article_key

    @pytest.mark.asyncio
    async def test_create_draft_fails_without_article_key(self) -> None:
        """Test that create_draft raises error when API returns no article key."""
        from note_mcp.models import NoteAPIError

        session = create_mock_session()
        article_input = ArticleInput(
            title="Test Article",
            body="Content",
        )

        # Mock response missing the key field
        mock_response = {
            "data": {
                "id": "123456",
                # "key" is missing!
                "name": "Test Article",
                "status": "draft",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client.post = AsyncMock(return_value=mock_response)

            with pytest.raises(NoteAPIError, match=r"data\.key"):
                await create_draft(session, article_input)

    @pytest.mark.asyncio
    async def test_create_draft_fails_without_article_id(self) -> None:
        """Test that create_draft raises error when API returns no article ID."""
        from note_mcp.models import NoteAPIError

        session = create_mock_session()
        article_input = ArticleInput(
            title="Test Article",
            body="Content",
        )

        # Mock response missing the id field
        mock_response = {
            "data": {
                # "id" is missing!
                "key": "n1234567890ab",
                "name": "Test Article",
                "status": "draft",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client.post = AsyncMock(return_value=mock_response)

            with pytest.raises(NoteAPIError, match=r"data\.id"):
                await create_draft(session, article_input)


class TestUpdateArticleWithEmbeds:
    """Integration tests for update_article with embed URL resolution."""

    @pytest.mark.asyncio
    async def test_update_article_resolves_embed_keys(self) -> None:
        """Test that update_article resolves embed keys for new embeds."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="Updated with Twitter",
            body="Check this tweet:\n\nhttps://twitter.com/user/status/1234567890",
        )

        # Mock response for draft_save
        twitter_embed_html = (
            '<figure data-src="https://twitter.com/user/status/1234567890" '
            'embedded-content-key="emb1234567890abc"></figure>'
        )
        # Issue #155: draft_save API returns {result, note_days_count, updated_at}, not article data
        mock_save_response = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": "2026-01-13T00:00:00Z",
            }
        }

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
            patch("note_mcp.api.articles.resolve_embed_keys") as mock_resolve_embeds,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_save_response)

            mock_resolve.return_value = "123456"
            mock_resolve_embeds.return_value = EmbedResolution(html=twitter_embed_html, failed_urls=[])

            # Embeds are registered per article key, so the key is passed
            article = await update_article(session, "n1234567890ab", article_input)

            # Article is constructed from input since draft_save doesn't return full article data
            assert article.id == "123456"
            assert article.key == "n1234567890ab"
            mock_resolve_embeds.assert_called_once()
            assert mock_resolve_embeds.call_args.args[2] == "n1234567890ab"
