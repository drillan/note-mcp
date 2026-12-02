"""Unit tests for listing articles (api/listing.py).

The list responses here are made for the tests, not recorded. They mix drafts and
published articles whatever is asked for, because note.com did so for every
publish_status on the dev account (2026-12-02, Issue #465).
"""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import AsyncMock

import pytest

from note_mcp.api.listing import list_articles
from note_mcp.models import ArticleListResult, ArticleStatus, ErrorCode, NoteAPIError, Session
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


def _note(number: int, status: str = "draft") -> dict[str, Any]:
    return {"id": number, "key": f"n{number:012d}", "name": f"記事{number}", "status": status}


def _client(pages: list[list[dict[str, Any]]]) -> AsyncMock:
    """Return a client answering each page number with its notes, and an empty last page beyond them."""
    total = sum(len(notes) for notes in pages)

    def get(path: str, params: dict[str, Any]) -> dict[str, Any]:
        page = params["page"]
        notes = pages[page - 1] if page <= len(pages) else []
        return {"data": {"notes": notes, "totalCount": total, "isLastPage": page >= len(pages)}}

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None
    client.get.side_effect = get
    return client


async def _list(client: AsyncMock, **kwargs: Any) -> ArticleListResult:
    with patch_api_client() as mock_client_class:
        mock_client_class.return_value = client
        return await list_articles(create_mock_session(), **kwargs)


async def _walk(client: AsyncMock, **kwargs: Any) -> list[ArticleListResult]:
    """Follow has_more from page 1, as the tool's output tells its caller to."""
    results = [await _list(client, page=1, **kwargs)]
    while results[-1].has_more:
        assert len(results) < 50, "has_more never became False"
        results.append(await _list(client, page=len(results) + 1, **kwargs))
    return results


def _ids(results: list[ArticleListResult]) -> list[int]:
    return [int(article.id) for result in results for article in result.articles]


@pytest.mark.asyncio
class TestListArticles:
    async def test_lists_every_status_without_filter(self) -> None:
        result = await _list(_client([[_note(1, "published"), _note(2)]]))

        assert [(a.id, a.title, a.status) for a in result.articles] == [
            ("1", "記事1", ArticleStatus.PUBLISHED),
            ("2", "記事2", ArticleStatus.DRAFT),
        ]
        assert (result.total, result.page, result.has_more) == (2, 1, False)

    @pytest.mark.parametrize(
        ("status", "expected"),
        [(ArticleStatus.DRAFT, [1, 3]), (ArticleStatus.PUBLISHED, [2, 4])],
    )
    async def test_status_filters_a_mixed_response(self, status: ArticleStatus, expected: list[int]) -> None:
        # 4 is a published article with unpublished edits, which keeps its status (measured)
        edited = {**_note(4, "published"), "noteDraft": {"name": "変更後"}}
        client = _client([[_note(1), _note(2, "published"), _note(3), edited]])

        result = await _list(client, status=status)

        assert _ids([result]) == expected
        assert result.total == len(expected)
        assert result.has_more is False


@pytest.mark.asyncio
class TestListArticlesPaging:
    """Issue #465: following the pages gives every matching article exactly once."""

    @pytest.mark.parametrize("limit", [1, 3, 10])
    async def test_one_long_page_of_note_com(self, limit: int) -> None:
        # 12 articles came in one page of note.com (measured)
        client = _client([[_note(n) for n in range(1, 13)]])

        results = await _walk(client, limit=limit)

        assert _ids(results) == list(range(1, 13))
        assert {result.total for result in results} == {12}
        assert len(results) == -(-12 // limit)

    async def test_filtered_across_several_pages_of_note_com(self) -> None:
        notes = [_note(n, "published" if n % 3 == 0 else "draft") for n in range(1, 31)]
        client = _client([notes[:7], notes[7:20], notes[20:]])

        results = await _walk(client, status=ArticleStatus.DRAFT, limit=4)

        assert _ids(results) == [n for n in range(1, 31) if n % 3]
        assert {result.total for result in results} == {20}
        # 20 is a multiple of 4: the last full page is the last
        assert len(results) == 5

    async def test_page_beyond_the_last_is_empty(self) -> None:
        result = await _list(_client([[_note(1)]]), page=2)

        assert (result.articles, result.total, result.page, result.has_more) == ([], 1, 2, False)


@pytest.mark.asyncio
class TestListArticlesInvalidInput:
    @pytest.mark.parametrize(
        "arguments", [{"limit": 0}, {"limit": -1}, {"limit": 11}, {"page": 0}, {"page": -1}], ids=str
    )
    async def test_out_of_range_is_rejected_before_any_request(self, arguments: dict[str, int]) -> None:
        client = _client([[_note(1)]])

        with pytest.raises(NoteAPIError) as exc_info:
            await _list(client, **arguments)

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert exc_info.value.details == arguments
        client.get.assert_not_called()


@pytest.mark.asyncio
class TestListArticlesUnfinishedList:
    """The rules of Issue #307 hold for the list as for the bulk deletion."""

    async def test_empty_page_not_marked_last_raises(self) -> None:
        client = _client([[_note(1)], [], [_note(2)]])

        with pytest.raises(NoteAPIError) as exc_info:
            await _list(client)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert exc_info.value.details == {"page": 2, "listed_count": 1}
        assert "削除" not in exc_info.value.message

    async def test_more_than_the_maximum_of_pages_raises(self) -> None:
        client = _client([[_note(n)] for n in range(1, 102)])

        with pytest.raises(NoteAPIError) as exc_info:
            await _list(client)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert exc_info.value.details == {"max_pages": 100, "listed_count": 100}
        assert client.get.call_count == 100
        assert "削除" not in exc_info.value.message
