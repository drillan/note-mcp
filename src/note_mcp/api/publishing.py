"""Publishing articles (PUT /v1/text_notes/{id}, POST /v3/notes)."""

from __future__ import annotations

from typing import Any

from note_mcp.api.articles import _execute_post, _normalize_tags, get_article_via_api
from note_mcp.api.client import NoteAPIClient
from note_mcp.api.note_ids import fetch_note_detail
from note_mcp.api.responses import NoteDetailResponse, PublishUpdateResponse, parse_response
from note_mcp.models import Article, ArticleInput, ErrorCode, NoteAPIError, Session
from note_mcp.utils import markdown_to_html

_OP_PUBLISH = "記事の公開"


async def publish_article(
    session: Session,
    article_id: str | None = None,
    article_input: ArticleInput | None = None,
    tags: list[str] | None = None,
) -> Article:
    """Publish an article.

    Either publishes an existing draft or creates and publishes a new article.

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
            in the draft edits nor in the article), or if API request fails
    """
    if article_id is None and article_input is None:
        raise ValueError("Either article_id or article_input must be provided")

    if article_id is not None and article_input is not None:
        raise ValueError("Cannot provide both article_id and article_input")

    if article_id is not None:
        # Publish existing draft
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

        # Validate API response for logical failure
        if parse_response(PublishUpdateResponse, response, _OP_PUBLISH).data.result is False:
            raise NoteAPIError(
                code=ErrorCode.API_ERROR,
                message="Failed to publish article: API returned failure",
                details={"article_id": article_id, "response": response},
            )

        return await get_article_via_api(session, article_id)

    # Create and publish new article
    assert article_input is not None  # Type narrowing
    html_body = markdown_to_html(article_input.body)

    new_article_payload: dict[str, Any] = {
        "name": article_input.title,
        "body": html_body,
        "status": "published",
    }

    # Add tags if present (using dict format for /v3/notes endpoint)
    new_article_hashtags = _normalize_tags(article_input.tags)
    if new_article_hashtags:
        new_article_payload["hashtags"] = new_article_hashtags

    return await _execute_post(
        session,
        "/v3/notes",
        lambda response: parse_response(NoteDetailResponse, response, _OP_PUBLISH).data.to_article(),
        payload=new_article_payload,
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
