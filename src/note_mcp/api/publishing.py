"""Publishing articles (PUT /v1/text_notes/{id})."""

from __future__ import annotations

from typing import Any

from note_mcp.api.articles import create_draft, get_article_via_api
from note_mcp.api.client import NoteAPIClient
from note_mcp.api.note_ids import fetch_note_detail
from note_mcp.api.responses import PublishUpdateResponse, parse_response
from note_mcp.models import Article, ArticleInput, ArticleStatus, ErrorCode, NoteAPIError, Session

_OP_PUBLISH = "記事の公開"


async def publish_article(
    session: Session,
    article_id: str | None = None,
    article_input: ArticleInput | None = None,
    tags: list[str] | None = None,
) -> Article:
    """Publish an article.

    Either publishes an existing draft or creates and publishes a new article.
    A new article is created as a draft (create_draft) and then published as
    an existing draft (Issue #322).

    Args:
        session: Authenticated session
        article_id: ID of existing draft to publish (mutually exclusive with article_input)
        article_input: New article content to create and publish (mutually exclusive with article_id)
        tags: Tags to set on the article when publishing an existing draft (optional).
            For new articles, use article_input.tags instead.

    Returns:
        Published Article object

    Raises:
        ValueError: If neither or both article_id and article_input are provided
        NoteAPIError: INVALID_INPUT if the existing draft has no title (neither
            in the draft edits nor in the article), API_ERROR if the publish
            response's status is not published, or if API request fails.
            For a new article whose draft was created, any failure before it is
            published, including an embed whose key could not be resolved, is
            raised as NoteAPIError with the draft key in details["article_key"]
            and in the message; the draft is left unpublished. A failure to read
            the article back after it was published is raised the same way, with
            a message saying that it is published
    """
    if article_id is None and article_input is None:
        raise ValueError("Either article_id or article_input must be provided")

    if article_id is not None and article_input is not None:
        raise ValueError("Cannot provide both article_id and article_input")

    if article_id is not None:
        await _publish_draft(session, article_id, tags)
        return await get_article_via_api(session, article_id)

    # Issue #322: a new article is created as a draft and then published as one.
    # A single create-and-publish request (POST /v3/notes) failed with 404.
    assert article_input is not None  # Type narrowing
    draft = await create_draft(session, article_input)
    if draft.failed_embed_urls:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=(
                f"埋め込みのキーを取得できなかった URL があるため公開しませんでした: "
                f"{', '.join(draft.failed_embed_urls)}。{_unpublished_draft_note(draft.key)}"
            ),
            details={"article_key": draft.key, "failed_embed_urls": draft.failed_embed_urls},
        )

    try:
        await _publish_draft(session, draft.key, article_input.tags)
    except Exception as e:
        # Any failure is reported with the draft key, so the caller always learns
        # that a draft was left behind (not only for NoteAPIError)
        raise _with_article_key(e, draft.key, _unpublished_draft_note(draft.key)) from e

    try:
        return await get_article_via_api(session, draft.key)
    except Exception as e:
        # The article is live now; the caller must learn that, not only that a step failed
        raise _with_article_key(e, draft.key, _published_note(draft.key)) from e


def _unpublished_draft_note(article_key: str) -> str:
    """Tell the caller about the draft left unpublished by a failed new-article publish."""
    return (
        f"下書き（{article_key}）は作成済みで、未公開のまま残っています。"
        f"note_publish_article(article_id={article_key!r}) で公開し直すか、削除してください。"
    )


def _published_note(article_key: str) -> str:
    """Tell the caller that the new article is published although reading it back failed."""
    return (
        f"記事（{article_key}）の公開は済んでいます。公開後の記事の読み直しに失敗しました。"
        f"note_get_article({article_key!r}) で確かめてください。"
    )


def _with_article_key(error: Exception, article_key: str, note: str) -> NoteAPIError:
    """Build the NoteAPIError that reports a failure after a new article was created.

    A NoteAPIError keeps its code and details; any other exception becomes
    API_ERROR with its type name in the message and in details["cause_type"].
    """
    if isinstance(error, NoteAPIError):
        return NoteAPIError(
            code=error.code,
            message=f"{error.message} {note}",
            details={**error.details, "article_key": article_key},
        )
    cause_type = type(error).__name__
    return NoteAPIError(
        code=ErrorCode.API_ERROR,
        message=f"{cause_type}: {error}。{note}",
        details={"article_key": article_key, "cause_type": cause_type},
    )


async def _publish_draft(session: Session, article_id: str, tags: list[str] | None) -> None:
    """Publish an existing draft with PUT /v1/text_notes/{id}.

    Args:
        session: Authenticated session
        article_id: Article key of the draft
        tags: Tags to set on the article (optional)

    Raises:
        NoteAPIError: INVALID_INPUT if the draft has no title (neither in the
            draft edits nor in the article), API_ERROR if the publish response's
            status is not published, or if the API request fails
    """
    # Issue #250: the key is checked (in fetch_note_detail) before any request
    # that changes the article, so a wrong ID cannot publish and then fail
    detail = await fetch_note_detail(session, article_id)
    numeric_id = str(detail.id)
    # The title and the full HTML (with headings) of the draft edits are in
    # note_draft; name and body hold the published ones (Issue #261)
    article_title = detail.draft_title()
    article_body = detail.draft_body()
    if not article_title:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(
                f"記事（{article_id}）にタイトルがないため公開できません。"
                "note_update_article でタイトルを保存してから公開してください。"
            ),
            details={"article_id": article_id},
        )

    # Issue #250: PUT /v1/text_notes/{numeric_id}; there is no
    # POST /v3/notes/{id}/publish endpoint
    async with NoteAPIClient(session) as client:
        # Publish the article
        # Issue #252: PUT /v1/text_notes/{id} requires 'free_body' (not 'body')
        # and hashtags in ["#tag1", "#tag2"] format (not dict format)
        payload: dict[str, Any] = {
            "name": article_title,
            "free_body": article_body,
            "body_length": len(article_body),
            "status": "published",
            "index": False,
        }

        # Add tags if provided (using publish format with # prefix)
        if tags:
            hashtags = _normalize_tags_for_publish(tags)
            if hashtags:
                payload["hashtags"] = hashtags

        response = await client.put(f"/v1/text_notes/{numeric_id}", json=payload)

    # The response is the article; its status tells whether it went live (Issue #322)
    published = parse_response(PublishUpdateResponse, response, _OP_PUBLISH).data
    if published.status != ArticleStatus.PUBLISHED:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"記事（{article_id}）を公開できませんでした。公開の応答の status が {published.status} です。",
            details={"article_id": article_id, "status": published.status, "response": response},
        )


def _normalize_tags_for_publish(tags: list[str] | None) -> list[str] | None:
    """Normalize tags to API format for publish.

    Ensures tags have '#' prefix as required by PUT /v1/text_notes/{id}.
    This format is used when publishing articles.

    Args:
        tags: List of tags (may or may not include '#' prefix)

    Returns:
        List of hashtag strings with '#' prefix, or None if no tags
    """
    if not tags:
        return None
    return [f"#{tag.lstrip('#')}" for tag in tags]
