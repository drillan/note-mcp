"""Article operations for note.com API: create, update and read articles.

Publishing, listing, deletion and preview live in publishing.py, listing.py,
deletion.py and preview.py. Article IDs and GET /v3/notes/{key} live in
note_ids.py.
"""

from __future__ import annotations

import html
import logging
import uuid
from typing import Any

import httpx2

from note_mcp.api.client import NOT_SENT_ERRORS, NoteAPIClient, is_server_error
from note_mcp.api.embeds import EMBED_FIGURE_PATTERN, resolve_embed_keys
from note_mcp.api.note_ids import fetch_note_detail, is_article_key, is_numeric_id, resolve_numeric_id
from note_mcp.api.responses import (
    CreateNote,
    CreateNoteResponse,
    parse_response,
    raise_for_note_error,
    require_result_true,
)
from note_mcp.models import (
    Article,
    ArticleInput,
    ArticleStatus,
    ErrorCode,
    NoteAPIError,
    Session,
    with_article_key,
    with_draft_may_exist,
)

# The module, not its function: markdown_to_html imports note_mcp.api, so when it
# is imported first, the function does not exist yet at this point (Issue #451)
from note_mcp.utils import markdown_to_html
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.table_of_contents import has_table_of_contents

logger = logging.getLogger(__name__)

# Operation names shown in response-contract errors
_OP_CREATE_NOTE = "記事の作成"
_OP_SAVE_DRAFT = "下書きの保存"

# Default image dimensions used by note.com's editor (Issue #114)
NOTE_DEFAULT_IMAGE_WIDTH: int = 620
NOTE_DEFAULT_IMAGE_HEIGHT: int = 457


def generate_image_html(
    image_url: str,
    caption: str = "",
    width: int = NOTE_DEFAULT_IMAGE_WIDTH,
    height: int = NOTE_DEFAULT_IMAGE_HEIGHT,
) -> str:
    """Generate note.com figure HTML for an image.

    Creates HTML in the format expected by note.com's editor.
    The default dimensions (620x457) match note.com's standard image size.

    Args:
        image_url: CDN URL of the uploaded image
        caption: Optional caption text (default: empty)
        width: Image width in pixels (default: 620)
        height: Image height in pixels (default: 457)

    Returns:
        HTML string: <figure name="..." id="..."><img ...><figcaption>...</figcaption></figure>
    """
    element_id = str(uuid.uuid4())
    # Escape caption and URL to prevent XSS attacks
    escaped_caption = html.escape(caption)
    escaped_url = html.escape(image_url)
    return (
        f'<figure name="{element_id}" id="{element_id}">'
        f'<img src="{escaped_url}" alt="" width="{width}" height="{height}" '
        f'contenteditable="false" draggable="false">'
        f"<figcaption>{escaped_caption}</figcaption></figure>"
    )


def append_image_to_body(existing_body: str, image_html: str) -> str:
    """Append image HTML to article body.

    Simply appends the image HTML to the end of the existing body.
    Use this when inserting images via API without browser automation.

    Args:
        existing_body: Current HTML body of the article
        image_html: Generated figure HTML to append

    Returns:
        Updated HTML body with image appended at the end
    """
    return existing_body + image_html


def unsaved_upload_note(article_key: str, figure: str, *, uploaded: str, added: str, again: str) -> str:
    """Tell how to put an uploaded file in the body without uploading it again.

    Whether the body was saved is not claimed: a save that timed out may have succeeded.

    Args:
        article_key: Key of the article
        figure: HTML of the figure that was to be saved at the end of the body
        uploaded: What was uploaded (e.g. "ファイル")
        added: What the figure is in the body (e.g. "添付")
        again: What uploading again would cause
    """
    return (
        f"{uploaded}はアップロード済みですが、記事（{article_key}）の本文に{added}を保存できていない可能性があります。"
        f"note_get_article(article_id={article_key!r}) で本文を確認し、次の行が無ければ、"
        f"前後に空行を置いて本文に足し、note_update_article で保存してください（{again}）。\n"
        f"{html_to_markdown(figure)}"
    )


async def _save_draft(session: Session, numeric_id: str, payload: dict[str, Any]) -> None:
    """Save a draft body with POST /v1/text_notes/draft_save.

    The only caller of draft_save (FR-015). Issue #155: the response holds only
    the save result, not the article.

    Raises:
        NoteAPIError: If the request fails or the response's result is not true
    """
    async with NoteAPIClient(session) as client:
        response = await client.post(f"/v1/text_notes/draft_save?id={numeric_id}&is_temp_saved=true", json=payload)
    require_result_true(response, _OP_SAVE_DRAFT)


def _saved_draft(article_id: str, numeric_id: str, title: str, html_body: str) -> Article:
    """Build the Article for a saved draft from the inputs (draft_save returns no article)."""
    return Article(
        id=numeric_id,
        key=article_id if is_article_key(article_id) else "",
        title=title,
        body=html_body,
        status=ArticleStatus.DRAFT,
    )


def _draft_payload(title: str, html_body: str | None) -> dict[str, Any]:
    """Build the payload shared by article creation and draft_save.

    It carries no hashtags: note.com saves no tags on a draft and still returns
    success, in either format (Issue #324). Tags are set when publishing.
    """
    payload: dict[str, Any] = {
        "name": title,
        "index": html_body is not None and has_table_of_contents(html_body),
        "is_lead_form": False,
    }
    if html_body is not None:
        payload["body"] = html_body
        payload["body_length"] = len(html_body)
    return payload


def _build_article_payload(
    article_input: ArticleInput,
    html_body: str | None = None,
    include_body: bool = True,
) -> dict[str, Any]:
    """Build common article payload for API requests.

    Args:
        article_input: Article content and metadata
        html_body: Pre-converted HTML body (optional)
        include_body: Whether to include body in payload

    Returns:
        Payload dict for note.com API. article_input.tags is not sent (Issue #324).
    """
    return _draft_payload(article_input.title, html_body if include_body else None)


def _parse_create_response(response: dict[str, Any]) -> CreateNote:
    """Parse response from article creation endpoint (POST /v1/text_notes).

    Args:
        response: Raw API response

    Returns:
        The created note's id, key, name and status

    Raises:
        NoteAPIError: If the response does not match CreateNoteResponse
    """
    return parse_response(CreateNoteResponse, response, _OP_CREATE_NOTE).data


async def get_article_raw_html(
    session: Session,
    article_id: str,
) -> Article:
    """Get article with raw HTML body (no conversion to Markdown).

    Unlike get_article(), this returns the HTML body as-is. Use this when you
    need to manipulate the HTML content directly (e.g., appending image HTML).

    Args:
        session: Authenticated session
        article_id: Article key (e.g., "n1234567890ab"). Numeric IDs are not
            accepted by GET /v3/notes (Issue #154).

    Returns:
        Article object with raw HTML body

    Raises:
        NoteAPIError: INVALID_INPUT for a numeric ID, ARTICLE_NOT_FOUND for a
            deleted article, or if the API request fails
    """
    detail = await fetch_note_detail(session, article_id)
    return detail.to_article()


async def update_article_raw_html(
    session: Session,
    article_id: str,
    title: str,
    html_body: str,
) -> Article:
    """Update article with raw HTML body (no Markdown conversion).

    Unlike update_article(), this saves the HTML body directly. Use this when
    the body is already in HTML format (e.g., after appending image HTML).

    Args:
        session: Authenticated session
        article_id: Article key or numeric ID of the article to update
        title: Article title
        html_body: HTML body content (not Markdown)

    Returns:
        Updated Article object

    Raises:
        NoteAPIError: If API request fails
    """
    numeric_id = await resolve_numeric_id(session, article_id)
    await _save_draft(session, numeric_id, _draft_payload(title, html_body))
    return _saved_draft(article_id, numeric_id, title, html_body)


def _left_draft_note(step: str, article_key: str) -> str:
    """Tell the caller about the draft left by a failure inside create_draft (Issue #338).

    The draft is not deleted: deleting can fail too, so the caller decides.
    Whether the body was saved is not claimed: a draft_save that timed out or
    returned an unexpected response may have saved it.
    """
    return (
        f"{step}に失敗しました。下書き（{article_key}）は作成済みで、本文は保存されていない可能性があります。"
        f"note_update_article(article_id={article_key!r}, ...) で本文を保存し直すか、"
        f"note_delete_draft(article_key={article_key!r}) で削除してください。"
    )


def _unknown_draft_note(title: str) -> str:
    """Tell the caller how to find a draft whose creation may have succeeded (Issue #340)."""
    return (
        "下書きが作成されたか分かりません。"
        f"note_list_articles(status='draft') で「{title}」の下書きを確かめ、"
        "あれば note_update_article で本文を保存するか、note_delete_draft で削除してください。"
    )


def _created_draft_note(article_key: str) -> str:
    """Tell the caller about a draft whose creation response broke the contract (Issue #340)."""
    return (
        f"下書き（{article_key}）は作成済みの可能性があり、本文は保存していません。"
        f"note_update_article(article_id={article_key!r}, ...) で本文を保存するか、"
        f"note_delete_draft(article_key={article_key!r}) で削除してください。"
    )


def _raw_created_key(response: object) -> str | None:
    """Read data.key of a creation response that did not match CreateNoteResponse.

    Returns None when the response has no non-empty string there, or is no
    JSON object; the caller then reports that the draft may exist without a key.
    """
    if not isinstance(response, dict) or "data" not in response:
        return None
    data = response["data"]
    if not isinstance(data, dict) or "key" not in data:
        return None
    key = data["key"]
    if isinstance(key, str) and key:
        return key
    return None


async def _create_note(session: Session, payload: dict[str, Any], title: str) -> CreateNote:
    """Send POST /v1/text_notes and read the created note.

    A failure after note.com may have created the draft is raised with what
    the caller needs to find it (Issue #340): the raw key when the response
    breaks the contract but carries one, or details["draft_may_exist"] and a
    pointer to note_list_articles otherwise (also for HTTP 5xx, Issue #410,
    keeping the error's code, message and details). A failure before sending,
    another HTTP error status, a non-JSON body and a note.com error body are
    raised as is: a response with no draft, or no request sent.

    Raises:
        NoteAPIError: If the request or the response fails
        httpx2.HTTPError: If the request was not sent (NOT_SENT_ERRORS)
    """
    try:
        async with NoteAPIClient(session) as client:
            response = await client.post("/v1/text_notes", json=payload)
    except NOT_SENT_ERRORS:
        raise
    except httpx2.HTTPError as e:
        raise with_draft_may_exist(e, _unknown_draft_note(title)) from e
    except NoteAPIError as e:
        if is_server_error(e):
            raise with_draft_may_exist(e, _unknown_draft_note(title)) from e
        raise

    # Not given the draft notes: note.com answered that it failed, unlike a 5xx
    # (the maintainer's decision on Issue #410)
    raise_for_note_error(response, _OP_CREATE_NOTE)
    try:
        return _parse_create_response(response)
    except NoteAPIError as e:
        article_key = _raw_created_key(response)
        if article_key is None:
            raise with_draft_may_exist(e, _unknown_draft_note(title)) from e
        raise with_article_key(e, article_key, _created_draft_note(article_key)) from e


async def create_draft(
    session: Session,
    article_input: ArticleInput,
) -> Article:
    """Create a new draft article.

    Uses the note.com API to create the draft directly.
    Converts Markdown body to HTML as required by the API.

    Note: This function performs multiple API calls:
    1. POST /v1/text_notes - Creates the article entry (without body)
    2. GET /v2/embed_by_external_api - For each embed URL, fetches server key
    3. POST /v1/text_notes/draft_save - Saves the body content with resolved keys

    The body is sent only via draft_save to preserve HTML structure.
    Embed URLs (YouTube, Twitter, note.com) are processed to obtain
    server-registered keys required for iframe rendering.

    Args:
        session: Authenticated session
        article_input: Article content and metadata. Its tags are not sent:
            note.com saves no tags on a draft (Issue #324). Set them with
            publish_article(tags=...).

    Returns:
        Created Article object. Its tags are empty: the creation response
        does not return tags (Issue #321).

    Raises:
        NoteAPIError: If API request fails. Any failure after the draft was
            created (resolving embed keys, saving the body) is raised as
            NoteAPIError with the draft key in details["article_key"] and in
            the message; the draft is not deleted. A NoteAPIError keeps its
            code; other exceptions become API_ERROR with details["cause_type"].
            A failure of POST /v1/text_notes after it was sent is raised with
            the raw key or details["draft_may_exist"] (Issue #340, _create_note),
            and so is an HTTP 5xx response (Issue #410)
        httpx2.HTTPError: If POST /v1/text_notes was not sent (NOT_SENT_ERRORS)
    """
    # Convert Markdown to HTML for API (embeds get random keys initially)
    html_body = markdown_to_html.markdown_to_html(article_input.body)

    # Step 1 payload: without body to avoid sanitization
    create_payload = _build_article_payload(article_input, include_body=False)

    # Step 1: Create the article entry (without body)
    # The body is saved separately via draft_save to preserve <br> tags
    created = await _create_note(session, create_payload, article_input.title)
    article_id, article_key = str(created.id), created.key

    # Step 2: Resolve embed keys via API
    # Replace random keys with server-registered keys for iframe rendering
    try:
        resolution = await resolve_embed_keys(session, html_body, article_key)
    except Exception as e:
        # The draft exists now; any failure must carry its key (Issue #338)
        raise with_article_key(e, article_key, _left_draft_note("埋め込みのキーの取得", article_key)) from e

    # Step 3: Save the body content with draft_save
    # Use resolved HTML with server-registered embed keys
    save_payload = _build_article_payload(article_input, resolution.html)

    try:
        await _save_draft(session, article_id, save_payload)
    except Exception as e:
        raise with_article_key(e, article_key, _left_draft_note("本文の保存", article_key)) from e

    # The empty status of a new draft is note.com's contract (CreateNote), not a warning
    article = created.to_article()
    return article.model_copy(update={"failed_embed_urls": resolution.failed_urls})


async def update_article(
    session: Session,
    article_id: str,
    article_input: ArticleInput,
) -> Article:
    """Update an existing article.

    Converts the Markdown body to HTML and registers the embeds in it, which
    needs the article key.

    Args:
        session: Authenticated session
        article_id: Article key, or numeric ID (note-writing passes numeric IDs).
            A body with embeds needs the article key.
        article_input: New article content and metadata. Its tags are not
            sent: note.com saves no tags on a draft (Issue #324). Set them
            with publish_article(tags=...).

    Returns:
        Updated Article object. failed_embed_urls lists embeds whose key could
        not be fetched.

    Raises:
        NoteAPIError: INVALID_INPUT for a numeric ID with embeds in the body,
            or if API request fails
    """
    html_body = markdown_to_html.markdown_to_html(article_input.body)
    has_embeds = bool(EMBED_FIGURE_PATTERN.search(html_body))

    if has_embeds and is_numeric_id(article_id):
        # Embed keys are registered per article key, and a numeric ID cannot be
        # turned into a key (GET /v3/notes accepts keys only)
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(
                f"数字の ID（{article_id}）では、埋め込みを含む本文を更新できません。"
                "埋め込みの登録に記事キーが必要なためです。"
                "記事キー（例: n1234567890ab）を指定してください。記事キーは note_list_articles で確認できます。"
            ),
            details={"article_id": article_id},
        )

    numeric_id = await resolve_numeric_id(session, article_id)

    final_html = html_body
    failed_embed_urls: list[str] = []  # stays empty only when the body has no embeds
    if has_embeds:
        # Issue #146: embeds are resolved only when the body has them
        resolution = await resolve_embed_keys(session, html_body, article_id)
        final_html = resolution.html
        failed_embed_urls = resolution.failed_urls

    await _save_draft(session, numeric_id, _build_article_payload(article_input, final_html))
    article = _saved_draft(article_id, numeric_id, article_input.title, final_html)
    return article.model_copy(update={"failed_embed_urls": failed_embed_urls})


async def get_article_via_api(
    session: Session,
    article_id: str,
) -> Article:
    """Get article content by key, with the body converted to Markdown.

    Args:
        session: Authenticated session
        article_id: Article key (e.g., "n1234567890ab")

    Returns:
        Article object with title, body (as Markdown), and status

    Raises:
        NoteAPIError: INVALID_INPUT for a numeric ID, ARTICLE_NOT_FOUND for a
            deleted article, or if the API request fails
    """
    article = await get_article_raw_html(session, article_id)
    if not article.body:
        return article
    return article.model_copy(update={"body": html_to_markdown(article.body)})


async def get_article(
    session: Session,
    article_id: str,
) -> Article:
    """Get article content by ID.

    Retrieves article content via API.
    Use this to retrieve existing content before editing.

    Recommended workflow:
    1. get_article(article_id) - retrieve current content
    2. Edit content as needed
    3. update_article(article_id, ...) - save changes

    Args:
        session: Authenticated session
        article_id: ID of the article to retrieve

    Returns:
        Article object with title, body (as Markdown), and status. For a
        published article with draft edits, the title and body are the draft
        edits (what publish_article would publish), not the published ones.

    Raises:
        NoteAPIError: If API request fails
    """
    return await get_article_via_api(session, article_id)
