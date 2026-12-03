"""Contract for note.com JSON API responses.

Every response body is validated here before the API layer reads it, so a
change on note.com's side fails at the boundary with the operation name and
the path of the field that changed (spec FR-001 to FR-006). Field names and
types follow responses recorded from the dev account on 2026-11-30
(tests/fixtures/note_responses/).

Common rules:
    - Unknown fields are ignored, so note.com may add fields freely.
    - Required fields have no default. Required strings must be non-empty.
    - Numeric IDs are declared as int (Pydantic v2 does not coerce int to str)
      and converted to str when building user-facing models.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator

from note_mcp.models import Article, ArticleStatus, ErrorCode, NoteAPIError, Tag

# Fields the S3 presigned POST cannot work without (the policy may require more).
REQUIRED_PRESIGNED_FIELDS: tuple[str, ...] = (
    "key",
    "policy",
    "x-amz-credential",
    "x-amz-algorithm",
    "x-amz-date",
    "x-amz-signature",
)


class _Contract(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


def extract_note_error(body: object) -> str | None:
    """Return the message of a note.com error body, or None if body is not one.

    note.com reports errors as {"error": {"code": ..., "message": ...}} (also
    with HTTP 200) and sometimes as {"error": "message"}. An error object
    without a message is an error too and is shown by its code (Issue #474);
    none is recorded. {"data": {"error": "message"}} is not read here, because
    in a successful body it may be a field of the result: see
    extract_http_error_message.

    Args:
        body: Decoded JSON body of any shape.

    Returns:
        The non-empty error message, the non-empty code if there is no message, or None.
    """
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    if isinstance(error, str) and error:
        return error
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message:
            return message
    return extract_note_error_code(body) or None


def extract_http_error_message(body: object) -> str | None:
    """Return note.com's message in the body of an HTTP error (4xx, 5xx), or None if it has none.

    Besides the shapes of extract_note_error, note.com reports an error as
    {"data": {"error": "message"}}: recorded with HTTP 500 from POST
    /v2/attachments/upload at the daily limit (dev account, 2026-12-03, Issue #500).

    Args:
        body: Decoded JSON body of any shape.

    Returns:
        The non-empty message or code, or None.
    """
    note_error = extract_note_error(body)
    if note_error is not None:
        return note_error
    if not isinstance(body, dict):
        return None
    data = body.get("data")
    if not isinstance(data, dict):
        return None
    error = data.get("error")
    return error if isinstance(error, str) and error else None


def extract_note_error_code(body: object) -> str | None:
    """Return the code of a note.com error body, or None if body has none.

    Args:
        body: Decoded JSON body of any shape.

    Returns:
        error.code of {"error": {"code": ..., "message": ...}}, or None.
    """
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    if not isinstance(error, dict):
        return None
    code = error.get("code")
    return code if isinstance(code, str) else None


def raise_for_note_error(body: object, operation: str) -> None:
    """Raise if a successful (HTTP 2xx) body is a note.com error.

    Used directly where a note.com error is handled differently from a body
    of another shape (creating a draft).

    Args:
        body: Decoded JSON body.
        operation: What was being done, shown in the error.

    Raises:
        NoteAPIError: API_ERROR with note.com's message.
    """
    note_error = extract_note_error(body)
    if note_error is not None:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"{operation}に失敗しました: {note_error}",
            details={"operation": operation, "response": body},
        )


def parse_response[M: BaseModel](model: type[M], body: object, operation: str) -> M:
    """Validate a successful (HTTP 2xx) note.com response body.

    Args:
        model: Response model for the endpoint.
        body: Decoded JSON body.
        operation: What was being done, shown in the error (e.g. "記事の取得").

    Returns:
        The validated model instance.

    Raises:
        NoteAPIError: API_ERROR if the body is a note.com error, or if it does
            not match the model. The message names the operation and the paths
            of the fields that failed.
    """
    raise_for_note_error(body, operation)
    try:
        return model.model_validate(body)
    except ValidationError as e:
        problems = [(".".join(str(part) for part in err["loc"]), err["msg"]) for err in e.errors()]
        fields = [path for path, _ in problems]
        summary = "; ".join(f"{path or '(本文)'}: {msg}" for path, msg in problems)
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"{operation}の応答が想定と違います（note.com の仕様が変わった可能性があります）: {summary}",
            details={"operation": operation, "fields": fields, "response": body},
        ) from e


# --- Articles ---------------------------------------------------------------


class Hashtag(_Contract):
    # Recorded with a leading "#" ("#e2etest318")
    name: str = Field(min_length=1)


class HashtagNote(_Contract):
    """One element of `hashtag_notes` in GET /v3/notes/{key}."""

    # Required, as in every recorded element: skipping a nameless entry would
    # hide a change of shape the way the unread `hashtags` field hid the tags
    # (Issue #321)
    hashtag: Hashtag


def _tag_names(hashtag_notes: list[HashtagNote]) -> list[str]:
    return [Tag.normalize(entry.hashtag.name) for entry in hashtag_notes]


class NoteDraft(_Contract):
    """Unsaved draft content inside an article (`note_draft` / `noteDraft`)."""

    name: str | None = None
    body: str | None = None


def _draft_title(note_draft: NoteDraft | None, name: str | None) -> str:
    """Return the draft's title, or the article's title when the draft has none.

    A published article with draft edits keeps the published title in `name`
    and the edited one in the draft (Issue #261, #319).
    """
    if note_draft and note_draft.name:
        return note_draft.name
    return name or ""


class NoteDetail(_Contract):
    """GET /v3/notes/{key}."""

    id: int
    key: str = Field(min_length=1)
    status: ArticleStatus
    name: str | None = None
    body: str | None = None
    # Present in every recorded response, [] for an article without tags.
    # No default: a response without it fails instead of reading no tags
    # (Issue #321: the tags were read from `hashtags`, which is not sent)
    hashtag_notes: list[HashtagNote]
    created_at: str | None = None
    publish_at: str | None = None
    note_url: str | None = None
    note_draft: NoteDraft | None = None

    def draft_title(self) -> str:
        """Return the draft title, or the article title when the draft has none.

        Issue #261: a published article with draft edits keeps the published
        title in `name`, so the draft's title wins, as in draft_body().
        """
        return _draft_title(self.note_draft, self.name)

    def draft_body(self) -> str:
        """Return the draft body, or the article body when there is no draft body.

        `body` can be a sanitized copy for drafts, so the draft's body wins.
        """
        if self.note_draft and self.note_draft.body:
            return self.note_draft.body
        return self.body or ""

    def to_article(self) -> Article:
        return Article(
            id=str(self.id),
            key=self.key,
            # Issue #318: the draft edits, not the published title and body, so
            # get_article -> edit -> update_article keeps them
            title=self.draft_title(),
            body=self.draft_body(),
            status=self.status,
            tags=_tag_names(self.hashtag_notes),
            created_at=self.created_at,
            published_at=self.publish_at,
            url=self.note_url,
        )


class NoteDetailResponse(_Contract):
    data: NoteDetail


class RegisteredEmbed(_Contract):
    """One element of `embedded_contents` in GET /v3/notes/{key}."""

    key: str = Field(min_length=1)


class DraftDetail(NoteDetail):
    """GET /v3/notes/{key}?draft=true, read before publishing (Issue #457).

    `embedded_contents` lists the registered embeds used in the draft edits
    (without draft=true, in the published body). It is required here and not in
    NoteDetail, because only publishing reads it: reading or deleting an article
    must not fail on it. No default: a response without it would make every
    embed look unregistered.
    """

    embedded_contents: list[RegisteredEmbed]


class DraftDetailResponse(_Contract):
    data: DraftDetail


class CreateNote(_Contract):
    """POST /v1/text_notes.

    The response has no tags, even when tags were sent (recorded 2026-12-01,
    Issue #321), so the article built from it has none.
    """

    id: int
    key: str = Field(min_length=1)
    name: str | None = None
    # note.com returns "" for a newly created draft (FR-005); absent or null
    # means the same. Any other state would not be a new draft.
    status: Literal["draft", ""] | None = None

    def to_article(self) -> Article:
        return Article(
            id=str(self.id),
            key=self.key,
            title=self.name or "",
            body="",
            status=ArticleStatus.DRAFT,
        )


class CreateNoteResponse(_Contract):
    data: CreateNote


class ActionResult(_Contract):
    """POST /v1/text_notes/draft_save (Issue #155: only the save result) and DELETE /v1/notes/n/{key}.

    Only true is recorded for both. Strict, so "true" or 1 is not read as true.
    """

    result: StrictBool


class ActionResultResponse(_Contract):
    data: ActionResult


def require_result_true(body: object, operation: str) -> None:
    """Raise unless note.com answered {"data": {"result": true}} (Issue #470).

    Args:
        body: Decoded JSON body.
        operation: What was being done, shown in the error.

    Raises:
        NoteAPIError: API_ERROR if the body is a note.com error, does not match
            ActionResultResponse, or its result is false.
    """
    if not parse_response(ActionResultResponse, body, operation).data.result:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"{operation}に失敗しました。note.com の応答の result が false です。",
            details={"operation": operation, "response": body},
        )


class PublishUpdate(_Contract):
    """PUT /v1/text_notes/{id} (recorded 2026-12-01 on the dev account, Issue #322).

    The response is the article, with no `result` field
    (tests/fixtures/note_responses/publish_text_note.json).
    """

    key: str = Field(min_length=1)
    status: ArticleStatus


class PublishUpdateResponse(_Contract):
    data: PublishUpdate


class NoteListItem(_Contract):
    """One element of GET /v2/note_list/contents (camelCase field names).

    The element has no tags (recorded 2026-12-01 for a draft with tags, Issue
    #321; a published article's element is not recorded), so the article built
    from it has none.
    """

    id: int
    key: str = Field(min_length=1)
    status: ArticleStatus
    name: str | None = None
    body: str | None = None
    created_at: str | None = Field(default=None, alias="createdAt")
    publish_at: str | None = Field(default=None, alias="publishAt")
    note_draft: NoteDraft | None = Field(default=None, alias="noteDraft")

    def title(self) -> str:
        """Return the draft's title, or the article's title when the draft has none.

        Issue #319: as NoteDetail.draft_title(), so the list shows the title
        that get_article returns and note_publish_article publishes.
        """
        return _draft_title(self.note_draft, self.name)

    def to_article(self) -> Article:
        return Article(
            id=str(self.id),
            key=self.key,
            title=self.title(),
            body=self.body or "",
            status=self.status,
            created_at=self.created_at,
            published_at=self.publish_at,
        )


class NoteList(_Contract):
    notes: list[NoteListItem]
    total_count: int = Field(alias="totalCount")
    is_last_page: bool = Field(alias="isLastPage")


class NoteListResponse(_Contract):
    data: NoteList


class AccessToken(_Contract):
    """POST /v2/notes/{key}/access_tokens."""

    preview_access_token: str = Field(min_length=1)


class AccessTokenResponse(_Contract):
    data: AccessToken


# --- Images -----------------------------------------------------------------


class EyecatchUpload(_Contract):
    """POST /v1/image_upload/note_eyecatch. Only `url` is returned in practice."""

    url: str = Field(min_length=1)
    key: str | None = None


class EyecatchUploadResponse(_Contract):
    data: EyecatchUpload


class PresignedPost(_Contract):
    """POST /v3/images/upload/presigned_post."""

    action: str = Field(min_length=1)
    url: str = Field(min_length=1)
    # Kept as a plain dict so every field is forwarded in the order received.
    # Declaring the fields would drop unknown ones such as
    # x-amz-security-token, which caused the S3 403 in Issue #267.
    post: dict[str, str]

    @field_validator("post")
    @classmethod
    def _has_required_fields(cls, post: dict[str, str]) -> dict[str, str]:
        missing = [name for name in REQUIRED_PRESIGNED_FIELDS if not post.get(name)]
        if missing:
            raise ValueError(f"missing S3 field(s): {', '.join(missing)}")
        return post


class PresignedPostResponse(_Contract):
    data: PresignedPost


# --- Attachments ------------------------------------------------------------


class AttachmentUpload(_Contract):
    """POST /v2/attachments/upload (recorded 2026-12-02 on the dev account, Issue #462).

    Every field was in each of the three recorded responses.
    """

    attachment_key: str = Field(min_length=1)
    # For display, such as "2.14 KB"
    size: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    embedded_content_key: str = Field(min_length=1)
    html_for_embed: str = Field(min_length=1)
    # Not a Literal: another type gets an error of its own (insert_attachment)
    type: str = Field(min_length=1)


class AttachmentUploadResponse(_Contract):
    data: AttachmentUpload


# --- Embeds -----------------------------------------------------------------


class EmbedContent(_Contract):
    key: str = Field(min_length=1)
    html_for_embed: str = Field(min_length=1)


class NoteEmbed(_Contract):
    """POST /v1/embed (note.com articles)."""

    embedded_content: EmbedContent


class NoteEmbedResponse(_Contract):
    data: NoteEmbed


class ExternalEmbedResponse(_Contract):
    """GET /v2/embed_by_external_api (YouTube and other services)."""

    data: EmbedContent


# --- User -------------------------------------------------------------------


class CurrentUser(_Contract):
    """GET /api/v1/current_user (v2 also returns the e-mail address)."""

    id: int
    urlname: str = Field(min_length=1)


class CurrentUserResponse(_Contract):
    data: CurrentUser


__all__ = [
    "REQUIRED_PRESIGNED_FIELDS",
    "AccessTokenResponse",
    "ActionResultResponse",
    "AttachmentUpload",
    "AttachmentUploadResponse",
    "CreateNoteResponse",
    "CurrentUser",
    "CurrentUserResponse",
    "DraftDetail",
    "DraftDetailResponse",
    "ExternalEmbedResponse",
    "EyecatchUploadResponse",
    "NoteDetail",
    "NoteDetailResponse",
    "NoteEmbedResponse",
    "NoteListItem",
    "NoteListResponse",
    "PresignedPostResponse",
    "PublishUpdateResponse",
    "extract_http_error_message",
    "extract_note_error",
    "extract_note_error_code",
    "parse_response",
    "raise_for_note_error",
    "require_result_true",
]
