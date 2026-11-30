"""Unit tests for publishing (api/publishing.py)."""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from note_mcp.api.publishing import publish_article
from note_mcp.models import Article, ArticleInput, ArticleStatus, ErrorCode, Session
from tests.api_patch import patch_api_client


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


class TestPublishArticle:
    """Tests for publish_article function."""

    @pytest.mark.asyncio
    async def test_publish_existing_draft(self) -> None:
        """Test that publishing an existing draft returns the published article."""
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article",
                "body": "",
                "status": "draft",
            }
        }

        # Mock response from PUT /v1/text_notes/{numeric_id} - minimal response
        mock_put_response: dict[str, Any] = {
            "data": {
                "result": True,
            }
        }

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            article = await publish_article(session, article_id="n1234567890ab")

            # Verify GET /v3/notes/{article_id} was called to fetch article title
            mock_client.get.assert_called_once()

            # Verify PUT /v1/text_notes/{numeric_id} was called with free_body and status
            # Issue #252: PUT requires 'free_body' (not 'body') for publish
            mock_client.put.assert_called_once()
            call_args = mock_client.put.call_args
            assert call_args is not None
            assert "/v1/text_notes/123456" in call_args[0][0]
            put_payload = call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article",
                "free_body": "",
                "body_length": 0,
                "status": "published",
                "index": False,
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")

            assert article.id == "123456"
            assert article.status == ArticleStatus.PUBLISHED
            assert article.url == "https://note.com/testuser/n/n1234567890ab"

    @pytest.mark.asyncio
    async def test_publish_new_article(self) -> None:
        """Test publishing a new article directly."""
        session = create_mock_session()
        article_input = ArticleInput(
            title="New Published Article",
            body="# Hello\n\nContent here.",
            tags=["test"],
        )

        mock_response = {
            "data": {
                "id": "789",
                "key": "n789",
                "name": "New Published Article",
                "body": "<h1>Hello</h1>\n<p>Content here.</p>\n",
                "status": "published",
                "hashtags": [{"hashtag": {"name": "test"}}],
                "note_url": "https://note.com/testuser/n/n789",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(return_value=mock_response)

            article = await publish_article(session, article_input=article_input)

            assert article.id == "789"
            assert article.status == ArticleStatus.PUBLISHED
            assert "test" in article.tags

    @pytest.mark.asyncio
    async def test_publish_requires_id_or_input(self) -> None:
        """Test that publish_article requires either article_id or article_input."""
        session = create_mock_session()

        with pytest.raises(ValueError) as exc_info:
            await publish_article(session)

        assert "article_id" in str(exc_info.value) or "article_input" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_rejects_numeric_article_id(self) -> None:
        """Test that publish_article rejects numeric article IDs.

        Issue #250: Numeric IDs are rejected early to prevent data inconsistency
        where the article gets published but get_article_via_api fails.
        """
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        with pytest.raises(NoteAPIError) as exc_info:
            await publish_article(session, article_id="123456")

        assert "Numeric article ID" in str(exc_info.value)
        assert "article key format" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_validates_api_response(self) -> None:
        """Test that publish_article validates API response for failure.

        Issue #250: API may return success HTTP status but logical failure.
        """
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id}
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Test Article",
                "body": "",
                "status": "draft",
            }
        }

        # Mock response indicating logical failure
        mock_put_response: dict[str, Any] = {
            "data": {
                "result": False,
            }
        }

        with (
            patch_api_client() as mock_client_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await publish_article(session, article_id="n1234567890ab")

            assert "Failed to publish article" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_handles_put_request_failure(self) -> None:
        """Test that publish_article propagates PUT request failures."""
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id}
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Test Article",
                "body": "",
                "status": "draft",
            }
        }

        with (
            patch_api_client() as mock_client_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(
                side_effect=NoteAPIError(
                    code=ErrorCode.API_ERROR,
                    message="Server error",
                )
            )

            with pytest.raises(NoteAPIError) as exc_info:
                await publish_article(session, article_id="n1234567890ab")

            assert "Server error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_existing_draft_with_tags(self) -> None:
        """Test that publishing an existing draft with tags includes tags in PUT request.

        Issue #252: When publishing an existing draft with tags, the tags should be
        included in the PUT request payload with # prefix format.
        """
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data with note_draft
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article with Tags",
                "body": "",
                "status": "draft",
                "note_draft": {"body": "<p>Content</p>"},
            }
        }

        # Mock response from PUT /v1/text_notes/{numeric_id} - minimal response
        mock_put_response: dict[str, Any] = {
            "data": {
                "result": True,
            }
        }

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article with Tags",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
            tags=["Python", "test"],
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            article = await publish_article(session, article_id="n1234567890ab", tags=["Python", "test"])

            # Verify GET /v3/notes/{article_id} was called to fetch article data
            mock_client.get.assert_called_once()
            get_call_args = mock_client.get.call_args
            assert get_call_args is not None
            assert "/v3/notes/n1234567890ab" in get_call_args[0][0]

            # Verify PUT /v1/text_notes/{numeric_id} was called with free_body, status, and hashtags
            # Issue #252: PUT requires 'free_body' (not 'body') and hashtags with # prefix
            # Body comes from note_draft.body since data.body is empty
            mock_client.put.assert_called_once()
            put_call_args = mock_client.put.call_args
            assert put_call_args is not None
            assert "/v1/text_notes/123456" in put_call_args[0][0]
            put_payload = put_call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article with Tags",
                "free_body": "<p>Content</p>",
                "body_length": 14,
                "status": "published",
                "index": False,
                "hashtags": ["#Python", "#test"],
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")

            assert article.id == "123456"
            assert article.status == ArticleStatus.PUBLISHED
            assert "Python" in article.tags
            assert "test" in article.tags

    @pytest.mark.asyncio
    async def test_publish_existing_draft_without_tags(self) -> None:
        """Test that publishing an existing draft without tags skips tag saving.

        Issue #252: Backward compatibility - when no tags are provided,
        the draft_save API should NOT be called.
        """
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article",
                "body": "",
                "status": "draft",
            }
        }

        # Mock response from PUT /v1/text_notes/{numeric_id}
        mock_put_response: dict[str, Any] = {
            "data": {
                "result": True,
            }
        }

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)
            mock_client.post = AsyncMock()  # Should not be called

            await publish_article(session, article_id="n1234567890ab")

            # Verify GET was called to fetch article title
            mock_client.get.assert_called_once()

            # Verify PUT for publish was called with free_body and status
            # Issue #252: PUT requires 'free_body' (not 'body')
            mock_client.put.assert_called_once()
            put_call_args = mock_client.put.call_args
            assert put_call_args is not None
            put_payload = put_call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article",
                "free_body": "",
                "body_length": 0,
                "status": "published",
                "index": False,
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")
