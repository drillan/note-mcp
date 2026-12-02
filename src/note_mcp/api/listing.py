"""Listing the authenticated user's articles (GET /v2/note_list/contents)."""

from __future__ import annotations

from note_mcp.api.client import NoteAPIClient
from note_mcp.api.responses import NoteListItem, NoteListResponse, parse_response
from note_mcp.models import ArticleListResult, ArticleStatus, ErrorCode, NoteAPIError, Session

# Pages read before the list is given up as unfinished (stops a list that never
# reports its last page). note.com's number of articles per page is not recorded:
# 12 came in one page (dev account, 2026-12-02).
NOTE_LIST_MAX_PAGES: int = 100
# Largest number of articles list_articles returns at once
LIST_ARTICLES_MAX_LIMIT: int = 10


async def fetch_all_notes(client: NoteAPIClient, *, unfinished_note: str = "") -> list[NoteListItem]:
    """Read the article list to the page marked last. The only caller of the endpoint (FR-015).

    The list mixes drafts and published articles; callers select by each item's status.

    Args:
        client: An open API client (shared across pages)
        unfinished_note: Text added to the error for a list that cannot be read to its end

    Returns:
        Every article, in note.com's order. An item without id or key raises (FR-010).

    Raises:
        NoteAPIError: If a request fails, a response does not match NoteListResponse,
            a page is empty but not marked last, or the last page is not reached
            within NOTE_LIST_MAX_PAGES pages (Issue #307)
    """
    notes: list[NoteListItem] = []
    for page in range(1, NOTE_LIST_MAX_PAGES + 1):
        # No publish_status: note.com returned the same mixed list for draft,
        # published and none (dev account, 2026-12-02, Issue #465), so sending it
        # would only look like a filter
        response = await client.get("/v2/note_list/contents", params={"page": page})
        data = parse_response(NoteListResponse, response, "記事の一覧の取得").data
        notes.extend(data.notes)
        if data.is_last_page:
            return notes
        if not data.notes:
            raise NoteAPIError(
                code=ErrorCode.API_ERROR,
                message=(
                    f"記事の一覧の{page}ページ目が空なのに最後のページではないため、"
                    f"すべての記事を読めません。{unfinished_note}"
                ),
                details={"page": page, "listed_count": len(notes)},
            )
    raise NoteAPIError(
        code=ErrorCode.API_ERROR,
        message=f"記事の一覧が{NOTE_LIST_MAX_PAGES}ページを超えたため、すべての記事を読めません。{unfinished_note}",
        details={"max_pages": NOTE_LIST_MAX_PAGES, "listed_count": len(notes)},
    )


async def list_articles(
    session: Session,
    status: ArticleStatus | None = None,
    page: int = 1,
    limit: int = 10,
) -> ArticleListResult:
    """List articles for the authenticated user.

    Reads note.com's whole list, filters it by status and cuts the requested
    page out of the result (Issue #465). page and limit are not note.com's: its
    pages hold another number of articles and are not filtered, so cutting each
    of them would drop articles.

    Args:
        session: Authenticated session
        status: Filter by article status (draft, published, or None for all)
        page: Page number (1-indexed), in pages of limit articles
        limit: Number of articles per page (1 to LIST_ARTICLES_MAX_LIMIT)

    Returns:
        ArticleListResult containing articles and pagination info, where total
        and has_more count the articles with the status. The
        articles' tags are empty: the list response does not return tags
        (Issue #321). A title is the draft's title when the draft has one
        (Issue #319).

    Raises:
        NoteAPIError: INVALID_INPUT for page or limit out of range, before any
            request, or the errors of fetch_all_notes
    """
    if page < 1:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"page は 1 以上を指定してください: {page}",
            details={"page": page},
        )
    if not 1 <= limit <= LIST_ARTICLES_MAX_LIMIT:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"limit は 1 から {LIST_ARTICLES_MAX_LIMIT} までを指定してください: {limit}",
            details={"limit": limit},
        )

    async with NoteAPIClient(session) as client:
        notes = await fetch_all_notes(client)

    matching = [note for note in notes if status is None or note.status == status]
    end = page * limit

    return ArticleListResult(
        articles=[note.to_article() for note in matching[end - limit : end]],
        total=len(matching),
        page=page,
        has_more=end < len(matching),
    )
