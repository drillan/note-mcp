"""Unit tests for listing articles (api/listing.py)."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock

import pytest

from note_mcp.api.listing import list_articles
from note_mcp.models import ArticleStatus, Session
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


class TestListArticles:
    """Tests for list_articles function."""

    @pytest.mark.asyncio
    async def test_list_articles_success(self) -> None:
        """Test successful article listing."""
        session = create_mock_session()

        # Mock response matches /v2/note_list/contents API structure
        mock_response = {
            "data": {
                "notes": [
                    {
                        "id": "123",
                        "key": "n123",
                        "name": "Article 1",
                        "status": "published",
                        "createdAt": "2024-01-01T00:00:00Z",
                        "updatedAt": "2024-01-02T00:00:00Z",
                        "noteUrl": "https://note.com/testuser/n/n123",
                    },
                    {
                        "id": "456",
                        "key": "n456",
                        "name": "Article 2",
                        "status": "draft",
                        "createdAt": "2024-01-03T00:00:00Z",
                        "updatedAt": "2024-01-04T00:00:00Z",
                        "noteUrl": "https://note.com/testuser/n/n456",
                    },
                ],
                "totalCount": 2,
                "isLastPage": True,
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)

            result = await list_articles(session)

            assert len(result.articles) == 2
            assert result.total == 2
            assert result.articles[0].id == "123"
            assert result.articles[0].title == "Article 1"
            assert result.articles[1].id == "456"
            assert result.articles[1].status == ArticleStatus.DRAFT

    @pytest.mark.asyncio
    async def test_list_articles_with_status_filter(self) -> None:
        """Test listing articles with status filter."""
        session = create_mock_session()

        # Mock response matches /v2/note_list/contents API structure
        mock_response = {
            "data": {
                "notes": [
                    {
                        "id": "123",
                        "key": "n123",
                        "name": "Draft Article",
                        "status": "draft",
                        "createdAt": "2024-01-01T00:00:00Z",
                        "updatedAt": "2024-01-02T00:00:00Z",
                    }
                ],
                "totalCount": 1,
                "isLastPage": True,
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)

            result = await list_articles(session, status=ArticleStatus.DRAFT)

            assert len(result.articles) == 1
            assert result.articles[0].status == ArticleStatus.DRAFT

    @pytest.mark.asyncio
    async def test_list_articles_pagination(self) -> None:
        """Test listing articles with pagination."""
        session = create_mock_session()

        # Mock response matches /v2/note_list/contents API structure
        mock_response = {
            "data": {
                "notes": [
                    {
                        "id": "789",
                        "key": "n789",
                        "name": "Page 2 Article",
                        "status": "published",
                        "createdAt": "2024-01-01T00:00:00Z",
                        "updatedAt": "2024-01-02T00:00:00Z",
                    }
                ],
                "totalCount": 11,
                "isLastPage": False,
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)

            result = await list_articles(session, page=2, limit=10)

            assert result.page == 2
            assert result.has_more is True
            assert result.total == 11
