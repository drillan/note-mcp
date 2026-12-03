"""Article IDs: the key format check, numeric ID resolution and the article detail.

note.com identifies an article in two forms, and each endpoint accepts one:

    - article key (e.g. "n1234567890ab"): /v3/notes/{key}, /v1/notes/n/{key},
      /v2/notes/{key}/access_tokens
    - numeric ID (e.g. "194292461"): draft_save, PUT /v1/text_notes/{id},
      image uploads

Every check of the form and every GET /v3/notes/{key} lives here (FR-015,
FR-016), so a change to either is fixed in one place.
"""

from __future__ import annotations

import re
from typing import Any

from note_mcp.api.client import NoteAPIClient
from note_mcp.api.responses import (
    DraftDetail,
    DraftDetailResponse,
    NoteDetail,
    NoteDetailResponse,
    parse_response,
)
from note_mcp.models import ArticleStatus, ErrorCode, NoteAPIError, Session

_OP_GET_NOTE = "記事の取得"

# note.com article keys: "n" followed by lowercase letters and digits
_ARTICLE_KEY_PATTERN = re.compile(r"n[a-z0-9]+")
_EXAMPLE_KEY = "n1234567890ab"


def is_numeric_id(article_id: str) -> bool:
    """Return True if article_id is a numeric article ID (ASCII digits only)."""
    # isdigit() alone is also true for "１２３" and "²" (Issue #474)
    return article_id.isascii() and article_id.isdigit()


def is_article_key(article_id: str) -> bool:
    """Return True if article_id is an article key (e.g. "n1234567890ab")."""
    return _ARTICLE_KEY_PATTERN.fullmatch(article_id) is not None


def require_article_key(article_id: str) -> None:
    """Raise unless article_id is an article key.

    Args:
        article_id: The ID given by the caller.

    Raises:
        NoteAPIError: INVALID_INPUT for a numeric ID (the key endpoints do not
            accept it, Issue #154) or any other format.
    """
    if is_article_key(article_id):
        return
    if is_numeric_id(article_id):
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(
                f"Numeric article ID '{article_id}' is not supported. "
                f"Please use the article key format (e.g., '{_EXAMPLE_KEY}'). "
                "You can get the article key from create_draft() or list_articles()."
            ),
            details={"article_id": article_id},
        )
    raise NoteAPIError(
        code=ErrorCode.INVALID_INPUT,
        message=f"Invalid article ID format: '{article_id}'. Use the article key format (e.g., '{_EXAMPLE_KEY}').",
        details={"article_id": article_id},
    )


async def fetch_note_detail(session: Session, article_key: str) -> NoteDetail:
    """Fetch an article with GET /v3/notes/{key}.

    Args:
        session: Authenticated session
        article_key: Article key

    Returns:
        The validated article detail

    Raises:
        NoteAPIError: INVALID_INPUT if article_key is not a key, ARTICLE_NOT_FOUND
            if the article is deleted (note.com returns status "deleted"
            instead of HTTP 404, Issue #209), API_ERROR if the response does
            not match NoteDetailResponse.
    """
    response = await _get_note(session, article_key, draft=False)
    detail = parse_response(NoteDetailResponse, response, _OP_GET_NOTE).data
    _require_not_deleted(detail, article_key)
    return detail


async def fetch_draft_detail(session: Session, article_key: str) -> DraftDetail:
    """Fetch what publishing would publish with GET /v3/notes/{key}?draft=true.

    The title, body and embedded_contents come from one response, so the list
    belongs to the body that is published (Issue #457).

    Args:
        session: Authenticated session
        article_key: Article key

    Returns:
        The validated article detail with the registered embeds

    Raises:
        NoteAPIError: As fetch_note_detail, and API_ERROR if the response has
            no embedded_contents.
    """
    response = await _get_note(session, article_key, draft=True)
    detail = parse_response(DraftDetailResponse, response, _OP_GET_NOTE).data
    _require_not_deleted(detail, article_key)
    return detail


async def _get_note(session: Session, article_key: str, *, draft: bool) -> dict[str, Any]:
    """Send GET /v3/notes/{key}; the key is checked before the request."""
    require_article_key(article_key)
    path = f"/v3/notes/{article_key}"
    async with NoteAPIClient(session) as client:
        if draft:
            return await client.get(path, params={"draft": "true"})
        return await client.get(path)


def _require_not_deleted(detail: NoteDetail, article_key: str) -> None:
    if detail.status == ArticleStatus.DELETED:
        raise NoteAPIError(
            code=ErrorCode.ARTICLE_NOT_FOUND,
            message="Article has been deleted (status='deleted')",
            details={"article_key": article_key},
        )


async def resolve_numeric_id(session: Session, article_id: str) -> str:
    """Return the numeric ID of an article given as a numeric ID or a key.

    Args:
        session: Authenticated session
        article_id: Numeric ID or article key

    Returns:
        Numeric ID as a string

    Raises:
        NoteAPIError: INVALID_INPUT for any other format, or the errors of
            fetch_note_detail.
    """
    if is_numeric_id(article_id):
        return article_id
    detail = await fetch_note_detail(session, article_id)
    return str(detail.id)
