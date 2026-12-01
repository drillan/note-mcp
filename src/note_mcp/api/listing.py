"""Listing the authenticated user's articles (GET /v2/note_list/contents)."""

from __future__ import annotations

from typing import Any

from note_mcp.api.client import NoteAPIClient
from note_mcp.api.responses import NoteList, NoteListResponse, parse_response
from note_mcp.models import ArticleListResult, ArticleStatus, Session


async def fetch_note_list(client: NoteAPIClient, params: dict[str, Any]) -> NoteList:
    """Fetch one page of the article list. The only caller of the endpoint (FR-015).

    Args:
        client: An open API client (shared across pages)
        params: Query parameters (page, publish_status)

    Returns:
        The validated page. An item without id or key raises (FR-010).

    Raises:
        NoteAPIError: If the request fails or the response does not match NoteListResponse
    """
    response = await client.get("/v2/note_list/contents", params=params)
    return parse_response(NoteListResponse, response, "記事の一覧の取得").data


async def list_articles(
    session: Session,
    status: ArticleStatus | None = None,
    page: int = 1,
    limit: int = 10,
) -> ArticleListResult:
    """List articles for the authenticated user.

    Uses the note_list/contents endpoint which returns both drafts and
    published articles for the authenticated user.

    Args:
        session: Authenticated session
        status: Filter by article status (draft, published, or None for all)
        page: Page number (1-indexed)
        limit: Number of articles per page (max 10)

    Returns:
        ArticleListResult containing articles and pagination info. The
        articles' tags are empty: the list response does not return tags
        (Issue #321). A title is the draft's title when the draft has one
        (Issue #319).

    Raises:
        NoteAPIError: If API request fails
    """
    # Build query parameters for note_list endpoint
    # This endpoint returns both drafts and published articles
    params: dict[str, Any] = {
        "page": page,
    }

    # Add status filter if specified
    # Note: The note_list endpoint uses "publish_status" parameter
    if status is not None:
        params["publish_status"] = status.value

    async with NoteAPIClient(session) as client:
        data = await fetch_note_list(client, params)

    # Apply limit client-side if needed
    articles = [item.to_article() for item in data.notes][:limit]

    return ArticleListResult(
        articles=articles,
        total=data.total_count,
        page=page,
        has_more=not data.is_last_page,
    )
