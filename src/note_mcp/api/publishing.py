"""Publishing articles (PUT /v1/text_notes/{id})."""

from __future__ import annotations

from typing import Any

from note_mcp.api.articles import create_draft, get_article_via_api
from note_mcp.api.client import NOT_SENT_ERRORS, NoteAPIClient, is_client_error
from note_mcp.api.embeds import FAILED_EMBED_ADVICE, find_unregistered_embed_urls
from note_mcp.api.note_ids import fetch_draft_detail
from note_mcp.api.responses import PublishUpdateResponse, parse_response, raise_for_note_error
from note_mcp.models import (
    Article,
    ArticleInput,
    ArticleStatus,
    ErrorCode,
    NoteAPIError,
    Session,
    Tag,
    with_article_key,
)
from note_mcp.utils.table_of_contents import has_table_of_contents

_OP_PUBLISH = "記事の公開"


def _publish_call(article_key: str, tags: list[str] | None) -> str:
    """Write the call that publishes the article, for the advice in an error.

    It carries the tags of the failed publish: note.com saves tags only when
    publishing, so a call without them would publish the article untagged (Issue #470).
    """
    tags_argument = f", tags={tags!r}" if tags else ""
    return f"note_publish_article(article_id={article_key!r}{tags_argument})"


class _UnregisteredEmbedError(NoteAPIError):
    """The body has embeds that are not registered, so nothing was published (Issue #457).

    Its message already has the article key and what to do, so publish_article
    does not add the note of other failures ("publish it again").
    """

    def __init__(self, article_key: str, urls: list[str], article_state: str, tags: list[str] | None) -> None:
        super().__init__(
            code=ErrorCode.API_ERROR,
            message=(
                f"note.com に登録されていない埋め込みがあるため公開しませんでした: {', '.join(urls)}。"
                f"{article_state}{FAILED_EMBED_ADVICE}"
                f"直した後に {_publish_call(article_key, tags)} で公開してください。"
            ),
            details={"article_key": article_key, "failed_embed_urls": urls},
        )


class _UnknownPublishResultError(NoteAPIError):
    """The publish request was sent, but whether note.com published the article is unknown (Issue #470).

    Its message already tells how to check, so publish_article does not add the
    note of other failures ("left unpublished"). details["may_be_published"] is True.
    """

    def __init__(self, error: Exception, article_key: str, tags: list[str] | None, *, was_published: bool) -> None:
        noted = with_article_key(error, article_key, _unknown_result_note(article_key, tags, was_published))
        super().__init__(
            code=noted.code,
            message=noted.message,
            details={**noted.details, "may_be_published": True},
        )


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
        NoteAPIError: INVALID_INPUT, before any request, for a tag without a
            name (empty, whitespace or only "#"); INVALID_INPUT if the existing
            draft has no title (neither in the draft edits nor in the article),
            API_ERROR if the body has an embed that is not registered (nothing
            is published or changed; the URLs are in
            details["failed_embed_urls"] and the key in details["article_key"],
            Issue #457), if the publish response's status is not published, or
            if API request fails.
            A failure after the publish request was sent that does not tell
            whether note.com published the article (a timeout, HTTP 5xx, a
            response of another shape) has details["may_be_published"] and
            details["article_key"], and the message says how to check. A failure
            to read the article back after it was published has
            details["article_key"] and a message saying that it is published
            (Issue #470).
            For a new article whose draft was created, any other failure,
            including an embed that is not registered, is raised as NoteAPIError
            with the draft key in details["article_key"] and in the message; the
            draft is left unpublished
        httpx2.HTTPError: For an existing draft, if reading it fails in transfer
            or the publish request was not sent (NOT_SENT_ERRORS)
    """
    if article_id is None and article_input is None:
        raise ValueError("Either article_id or article_input must be provided")

    if article_id is not None and article_input is not None:
        raise ValueError("Cannot provide both article_id and article_input")

    _require_tag_names(tags if article_input is None else article_input.tags)

    if article_id is not None:
        await _publish_draft(session, article_id, tags, f"記事（{article_id}）に保存した内容は変えていません。")
        return await _read_published(session, article_id)

    # Issue #322: a new article is created as a draft and then published as one.
    # A single create-and-publish request (POST /v3/notes) failed with 404.
    assert article_input is not None  # Type narrowing
    draft = await create_draft(session, article_input)
    if draft.failed_embed_urls:
        raise _UnregisteredEmbedError(
            draft.key, draft.failed_embed_urls, _created_draft_state(draft.key), article_input.tags
        )

    try:
        await _publish_draft(session, draft.key, article_input.tags, _created_draft_state(draft.key))
    except (_UnregisteredEmbedError, _UnknownPublishResultError):
        raise
    except Exception as e:
        # Any failure is reported with the draft key, so the caller always learns
        # that a draft was left behind (not only for NoteAPIError)
        raise with_article_key(e, draft.key, _unpublished_draft_note(draft.key, article_input.tags)) from e

    return await _read_published(session, draft.key)


async def _read_published(session: Session, article_key: str) -> Article:
    """Read the article back after it was published.

    Raises:
        NoteAPIError: If reading fails, with a message saying that the article is published
    """
    try:
        return await get_article_via_api(session, article_key)
    except Exception as e:
        # The article is live now; the caller must learn that, not only that a step failed
        raise with_article_key(e, article_key, _published_note(article_key)) from e


def _created_draft_state(article_key: str) -> str:
    """Say that a new article's draft was created and is left unpublished."""
    return f"下書き（{article_key}）は作成済みで、未公開のまま残っています。"


def _unpublished_draft_note(article_key: str, tags: list[str] | None) -> str:
    """Tell the caller about the draft left unpublished by a failed new-article publish."""
    return f"{_created_draft_state(article_key)}{_publish_call(article_key, tags)} で公開し直すか、削除してください。"


def _published_note(article_key: str) -> str:
    """Tell the caller that the article is published although reading it back failed."""
    return (
        f"記事（{article_key}）の公開は済んでいます。公開後の記事の読み直しに失敗しました。"
        f"note_get_article({article_key!r}) で確かめてください。"
    )


def _unknown_result_note(article_key: str, tags: list[str] | None, was_published: bool) -> str:
    """Tell the caller how to check an article whose publishing may have succeeded (Issue #470)."""
    unknown = f"記事（{article_key}）が公開されたか分かりません。"
    publish_again = f"{_publish_call(article_key, tags)} で公開し直してください。"
    if was_published:
        # note_get_article cannot tell: the status is published either way, and
        # it returns the unpublished edits, not the published content
        return f"{unknown}公開中の記事のページで内容を確かめ、変更が反映されていなければ {publish_again}"
    return (
        f"{unknown}note_get_article({article_key!r}) で確かめてください。"
        f"ステータスが published なら公開済みです。draft なら {publish_again}"
    )


async def _publish_draft(session: Session, article_id: str, tags: list[str] | None, article_state: str) -> None:
    """Publish an existing draft with PUT /v1/text_notes/{id}.

    Args:
        session: Authenticated session
        article_id: Article key of the draft
        tags: Tags to set on the article (optional)
        article_state: What the error says about the article when an embed
            that is not registered stops the publishing

    Raises:
        _UnregisteredEmbedError: If the body has an embed that is not
            registered; no PUT is sent (Issue #457)
        _UnknownPublishResultError: If the PUT was sent and whether note.com
            published the article is unknown (Issue #470)
        NoteAPIError: INVALID_INPUT if the draft has no title (neither in the
            draft edits nor in the article), API_ERROR if the publish response's
            status is not published, or if note.com refuses a request
        httpx2.HTTPError: If reading the draft fails in transfer or the PUT was
            not sent (NOT_SENT_ERRORS)
    """
    # Issue #250: the key is checked (in fetch_draft_detail) before any request
    # that changes the article, so a wrong ID cannot publish and then fail
    detail = await fetch_draft_detail(session, article_id)
    numeric_id = str(detail.id)
    # The title and the full HTML (with headings) of the draft edits are in
    # note_draft. Right after publishing there is no note_draft, and name and
    # body are used (Issue #261; recorded with draft=true, Issue #457)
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

    registered_keys = {embed.key for embed in detail.embedded_contents}
    unregistered_urls = find_unregistered_embed_urls(article_body, registered_keys)
    if unregistered_urls:
        raise _UnregisteredEmbedError(article_id, unregistered_urls, article_state, tags)

    # Issue #252: PUT /v1/text_notes/{id} requires 'free_body' (not 'body')
    # and hashtags in ["#tag1", "#tag2"] format (not dict format)
    payload: dict[str, Any] = {
        "name": article_title,
        "free_body": article_body,
        "body_length": len(article_body),
        "status": "published",
        "index": has_table_of_contents(article_body),
    }

    # Add tags if provided (using publish format with # prefix)
    if tags:
        hashtags = _normalize_tags_for_publish(tags)
        if hashtags:
            payload["hashtags"] = hashtags

    was_published = detail.status == ArticleStatus.PUBLISHED
    # Issue #250: PUT /v1/text_notes/{numeric_id}; there is no
    # POST /v3/notes/{id}/publish endpoint
    try:
        async with NoteAPIClient(session) as client:
            response = await client.put(f"/v1/text_notes/{numeric_id}", json=payload)
    except NOT_SENT_ERRORS:
        raise
    except Exception as e:
        # Only a 4xx is an answer that the article was not published. Not only a
        # 5xx is unknown: a 2xx that is not JSON may come after publishing too.
        if isinstance(e, NoteAPIError) and is_client_error(e):
            raise
        raise _UnknownPublishResultError(e, article_id, tags, was_published=was_published) from e

    # note.com answered that it failed, so the article is not published
    raise_for_note_error(response, _OP_PUBLISH)
    # The response is the article; its status tells whether it went live (Issue #322)
    try:
        published = parse_response(PublishUpdateResponse, response, _OP_PUBLISH).data
    except NoteAPIError as e:
        raise _UnknownPublishResultError(e, article_id, tags, was_published=was_published) from e
    if published.status != ArticleStatus.PUBLISHED:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"記事（{article_id}）を公開できませんでした。公開の応答の status が {published.status} です。",
            details={"article_id": article_id, "status": published.status, "response": response},
        )


def _require_tag_names(tags: list[str] | None) -> None:
    """Raise for a tag without a name, which would be sent as "#" (Issue #474).

    Raises:
        NoteAPIError: INVALID_INPUT if a tag is empty, whitespace or only "#"
    """
    nameless = [tag for tag in tags or [] if not Tag.normalize(tag).strip()]
    if nameless:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(
                f"名前のないタグがあります: {', '.join(repr(tag) for tag in nameless)}。"
                "何も送信していません。タグの名前を指定するか、そのタグを外してください。"
            ),
            details={"tags": tags},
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
