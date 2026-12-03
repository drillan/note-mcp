"""Tests for the note.com response contract (api/responses.py).

Fixtures in tests/fixtures/note_responses/ were recorded from the dev account
on 2026-11-30, with tokens and signatures replaced by "REDACTED".

note_detail_published*.json were recorded from the dev account on 2026-12-01
(Issue #318) and cut down to the fields read here: one article was published,
GET /v3/notes/{key} was recorded right after publishing (note_detail_published)
and after note_update_article saved a new title and body
(note_detail_published_draft_edits), then the article was deleted.

create_note_with_tags.json and note_list_with_tags.json were recorded from the
dev account on 2026-12-01 (Issue #321): a draft was created with the tags
e2etest321a and e2etest321b, the creation response and the draft list were
recorded (cut down to that draft, without user), then the draft was deleted.
Neither response has a field for tags. note_detail_deleted.json is
GET /v3/notes/{key} of another draft right after it was deleted.

note_detail_draft_true_*.json are GET /v3/notes/{key}?draft=true of one article,
recorded from the dev account on 2026-12-02 (Issue #457) and cut down to the
same fields and embedded_contents: as a draft, right after publishing, with
unpublished edits (one embed registered, one not), and deleted.

attachment_upload.json is POST /v2/attachments/upload of a PDF, recorded from
the dev account on 2026-12-02 (Issue #462), with attachment_key and
embedded_content_key replaced by made-up values.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import BaseModel

from note_mcp.api.responses import (
    AccessTokenResponse,
    ActionResultResponse,
    AttachmentUploadResponse,
    CreateNoteResponse,
    CurrentUserResponse,
    DraftDetailResponse,
    ExternalEmbedResponse,
    EyecatchUploadResponse,
    NoteDetailResponse,
    NoteEmbedResponse,
    NoteListResponse,
    PresignedPostResponse,
    PublishUpdateResponse,
    extract_note_error,
    parse_response,
    raise_for_note_error,
)
from note_mcp.models import ArticleStatus, ErrorCode, NoteAPIError
from tests.fixtures import load_note_response

OPERATION = "テスト用の操作"
_fixture = load_note_response


def _without(body: dict[str, Any], path: tuple[str | int, ...]) -> dict[str, Any]:
    """Return a deep copy of body with the item at path removed."""
    result = copy.deepcopy(body)
    target: Any = result
    for part in path[:-1]:
        target = target[part]
    del target[path[-1]]
    return result


def _with(body: dict[str, Any], path: tuple[str | int, ...], value: object) -> dict[str, Any]:
    """Return a deep copy of body with the item at path replaced."""
    result = copy.deepcopy(body)
    target: Any = result
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    return result


class TestExtractNoteError:
    def test_returns_message_from_error_object(self) -> None:
        assert extract_note_error({"error": {"code": "not_found", "message": "ユーザーが見つかりません"}}) == (
            "ユーザーが見つかりません"
        )

    @pytest.mark.parametrize(
        "error", [{"code": "invalid_param"}, {"code": "invalid_param", "message": ""}], ids=["no message", "empty"]
    )
    def test_returns_code_without_a_message(self, error: dict[str, str]) -> None:
        # Not recorded: the recorded error objects have a message
        assert extract_note_error({"error": error}) == "invalid_param"

    def test_returns_error_string(self) -> None:
        # Recorded from GET /api/v1/stats/pv without a filter (HTTP 400)
        assert extract_note_error({"error": "filter is missing"}) == "filter is missing"

    @pytest.mark.parametrize(
        "body",
        [
            {"data": {"id": 1}},
            {"error": {}},
            {"error": {"code": ""}},
            {"error": {"code": 1}},
            {"error": {"message": ""}},
            {"error": {"message": 1}},
            {"error": ""},
            {"error": None},
            "not a dict",
            None,
            [{"error": {"message": "in a list"}}],
        ],
    )
    def test_returns_none_without_usable_message_or_code(self, body: object) -> None:
        assert extract_note_error(body) is None


class TestParseResponse:
    def test_error_wrapper_raises_with_message_and_operation(self) -> None:
        body = _fixture("current_user_unauthenticated.json")

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(CurrentUserResponse, body, OPERATION)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "ユーザーが見つかりません" in exc_info.value.message
        assert OPERATION in exc_info.value.message

    def test_missing_field_names_operation_and_path(self) -> None:
        body = _without(_fixture("note_detail.json"), ("data", "id"))

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(NoteDetailResponse, body, OPERATION)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert OPERATION in exc_info.value.message
        assert "data.id" in exc_info.value.message
        assert exc_info.value.details["operation"] == OPERATION
        assert exc_info.value.details["fields"] == ["data.id"]
        assert exc_info.value.details["response"] == body

    def test_missing_data_wrapper_is_reported(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(ActionResultResponse, {}, OPERATION)

        assert exc_info.value.details["fields"] == ["data"]

    def test_empty_required_string_is_rejected(self) -> None:
        body = _with(_fixture("note_detail.json"), ("data", "key"), "")

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(NoteDetailResponse, body, OPERATION)

        assert "data.key" in exc_info.value.message

    def test_unknown_fields_are_ignored(self) -> None:
        body = _with(_fixture("draft_save.json"), ("data", "field_added_by_note_com"), {"a": 1})

        result = parse_response(ActionResultResponse, body, OPERATION)

        assert result.data.result is True

    def test_non_object_body_is_rejected(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(ActionResultResponse, ["unexpected"], OPERATION)

        assert OPERATION in exc_info.value.message


class TestRaiseForNoteError:
    def test_recorded_create_body_passes(self) -> None:
        raise_for_note_error(_fixture("create_note.json"), OPERATION)

    def test_error_string_in_data_passes(self) -> None:
        """In a successful body, data.error may be a field of the result (Issue #500)."""
        raise_for_note_error({"data": {"error": "a"}}, OPERATION)

    def test_error_body_raises(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            raise_for_note_error({"error": {"message": "削除できません"}}, OPERATION)

        assert "削除できません" in exc_info.value.message
        assert OPERATION in exc_info.value.message


# (model, fixture, path of a required item)
_REQUIRED_ITEMS: list[tuple[type[BaseModel], str, tuple[str | int, ...]]] = [
    (NoteDetailResponse, "note_detail.json", ("data", "id")),
    (NoteDetailResponse, "note_detail.json", ("data", "key")),
    (NoteDetailResponse, "note_detail.json", ("data", "status")),
    (NoteDetailResponse, "note_detail.json", ("data", "hashtag_notes")),
    (DraftDetailResponse, "note_detail_draft_true_draft.json", ("data", "embedded_contents")),
    (DraftDetailResponse, "note_detail_draft_true_draft.json", ("data", "embedded_contents", 0, "key")),
    (DraftDetailResponse, "note_detail_draft_true_published.json", ("data", "embedded_contents")),
    (DraftDetailResponse, "note_detail_draft_true_published_edits.json", ("data", "embedded_contents")),
    (DraftDetailResponse, "note_detail_draft_true_deleted.json", ("data", "embedded_contents")),
    (CreateNoteResponse, "create_note.json", ("data", "id")),
    (CreateNoteResponse, "create_note.json", ("data", "key")),
    (ActionResultResponse, "draft_save.json", ("data", "result")),
    (ActionResultResponse, "delete_note.json", ("data", "result")),
    (NoteListResponse, "note_list.json", ("data", "notes")),
    (NoteListResponse, "note_list.json", ("data", "totalCount")),
    (NoteListResponse, "note_list.json", ("data", "isLastPage")),
    (NoteListResponse, "note_list.json", ("data", "notes", 0, "id")),
    (NoteListResponse, "note_list.json", ("data", "notes", 0, "key")),
    (NoteListResponse, "note_list.json", ("data", "notes", 0, "status")),
    (AccessTokenResponse, "access_token.json", ("data", "preview_access_token")),
    (EyecatchUploadResponse, "eyecatch_upload.json", ("data", "url")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "attachment_key")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "size")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "filename")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "embedded_content_key")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "html_for_embed")),
    (AttachmentUploadResponse, "attachment_upload.json", ("data", "type")),
    (PresignedPostResponse, "presigned_post.json", ("data", "action")),
    (PresignedPostResponse, "presigned_post.json", ("data", "url")),
    (PresignedPostResponse, "presigned_post.json", ("data", "post")),
    (NoteEmbedResponse, "note_embed.json", ("data", "embedded_content", "key")),
    (NoteEmbedResponse, "note_embed.json", ("data", "embedded_content", "html_for_embed")),
    (ExternalEmbedResponse, "external_embed.json", ("data", "key")),
    (ExternalEmbedResponse, "external_embed.json", ("data", "html_for_embed")),
    (CurrentUserResponse, "current_user.json", ("data", "id")),
    (CurrentUserResponse, "current_user.json", ("data", "urlname")),
]


class TestRecordedResponses:
    @pytest.mark.parametrize(
        ("model", "fixture"),
        list(dict.fromkeys((model, fixture) for model, fixture, _ in _REQUIRED_ITEMS)),
    )
    def test_recorded_response_is_valid(self, model: type[BaseModel], fixture: str) -> None:
        parse_response(model, _fixture(fixture), OPERATION)

    @pytest.mark.parametrize(("model", "fixture", "path"), _REQUIRED_ITEMS)
    def test_missing_required_item_names_its_path(
        self, model: type[BaseModel], fixture: str, path: tuple[str | int, ...]
    ) -> None:
        body = _without(_fixture(fixture), path)

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(model, body, OPERATION)

        expected = ".".join(str(part) for part in path)
        assert OPERATION in exc_info.value.message
        assert expected in exc_info.value.message


class TestCreateNoteStatus:
    @pytest.mark.parametrize("status", ["", None, "draft"])
    def test_empty_or_draft_status_means_draft(self, status: str | None) -> None:
        body = _with(_fixture("create_note.json"), ("data", "status"), status)

        result = parse_response(CreateNoteResponse, body, OPERATION)

        assert result.data.to_article().status == ArticleStatus.DRAFT

    def test_absent_status_means_draft(self) -> None:
        body = _without(_fixture("create_note.json"), ("data", "status"))

        result = parse_response(CreateNoteResponse, body, OPERATION)

        assert result.data.to_article().status == ArticleStatus.DRAFT

    def test_recorded_create_response_has_empty_status(self) -> None:
        # note.com returns status "" for a new draft (FR-005)
        assert _fixture("create_note.json")["data"]["status"] == ""

    def test_other_status_is_rejected(self) -> None:
        body = _with(_fixture("create_note.json"), ("data", "status"), "published")

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(CreateNoteResponse, body, OPERATION)

        assert "data.status" in exc_info.value.message

    def test_to_article_uses_ids_from_response(self) -> None:
        body = _fixture("create_note.json")

        article = parse_response(CreateNoteResponse, body, OPERATION).data.to_article()

        assert article.id == str(body["data"]["id"])
        assert article.key == body["data"]["key"]
        assert article.title == body["data"]["name"]
        assert article.body == ""

    def test_create_response_carries_no_tags(self) -> None:
        # Issue #321: POST /v1/text_notes returns no tags even when tags were sent
        body = _fixture("create_note_with_tags.json")

        article = parse_response(CreateNoteResponse, body, OPERATION).data.to_article()

        assert article.tags == []


class TestPresignedPost:
    def test_post_fields_keep_order_and_unknown_fields(self) -> None:
        body = _fixture("presigned_post.json")

        result = parse_response(PresignedPostResponse, body, OPERATION)

        assert list(result.data.post) == list(body["data"]["post"])
        assert "x-amz-security-token" in result.data.post

    @pytest.mark.parametrize(
        "field",
        ["key", "policy", "x-amz-credential", "x-amz-algorithm", "x-amz-date", "x-amz-signature"],
    )
    def test_missing_s3_field_is_named(self, field: str) -> None:
        body = _without(_fixture("presigned_post.json"), ("data", "post", field))

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(PresignedPostResponse, body, OPERATION)

        assert field in exc_info.value.message
        assert "data.post" in exc_info.value.message


class TestPublishUpdate:
    """PUT /v1/text_notes/{id} (recorded 2026-12-01, Issue #322)."""

    def test_recorded_response_is_read(self) -> None:
        result = parse_response(PublishUpdateResponse, _fixture("publish_text_note.json"), OPERATION)

        assert result.data.key == "nd564208e9422"
        assert result.data.status == ArticleStatus.PUBLISHED

    @pytest.mark.parametrize("field", ["key", "status"])
    def test_missing_field_fails(self, field: str) -> None:
        body = _fixture("publish_text_note.json")
        del body["data"][field]

        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(PublishUpdateResponse, body, OPERATION)

        assert f"data.{field}" in exc_info.value.message


class TestNoteDetailToArticle:
    def _detail(self, **data: object) -> dict[str, Any]:
        base: dict[str, object] = {"id": 123, "key": "n123abc", "status": "draft", "hashtag_notes": []}
        base.update(data)
        return {"data": base}

    def _article(self, **data: object) -> Any:
        return parse_response(NoteDetailResponse, self._detail(**data), OPERATION).data.to_article()

    def test_recorded_detail(self) -> None:
        body = _fixture("note_detail.json")

        article = parse_response(NoteDetailResponse, body, OPERATION).data.to_article()

        assert article.id == str(body["data"]["id"])
        assert article.key == body["data"]["key"]
        assert article.status == ArticleStatus.DRAFT
        assert article.title == body["data"]["name"]
        assert article.url == body["data"]["note_url"]
        assert article.created_at == body["data"]["created_at"]

    @pytest.mark.parametrize("fixture", ["note_detail_published.json", "note_detail_published_draft_edits.json"])
    def test_tags_from_recorded_hashtag_notes(self, fixture: str) -> None:
        # Issue #321: the tags are in hashtag_notes, named with a leading "#"
        body = _fixture(fixture)

        article = parse_response(NoteDetailResponse, body, OPERATION).data.to_article()

        assert article.tags == ["e2etest318"]

    def test_recorded_article_without_tags(self) -> None:
        assert parse_response(NoteDetailResponse, _fixture("note_detail.json"), OPERATION).data.to_article().tags == []

    def test_tags_keep_order_and_lose_hash_prefix(self) -> None:
        article = self._article(
            hashtag_notes=[{"hashtag": {"name": "#python"}}, {"hashtag": {"name": "programming"}}],
        )

        assert article.tags == ["python", "programming"]

    @pytest.mark.parametrize(
        "entry",
        [{}, {"hashtag": None}, {"hashtag": {}}, {"hashtag": {"name": None}}, {"hashtag": {"name": ""}}],
    )
    def test_hashtag_without_name_is_rejected(self, entry: dict[str, object]) -> None:
        # A nameless entry is not in any record; skipping it would hide a
        # change of shape the way the hashtags field hid the tags (Issue #321)
        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(NoteDetailResponse, self._detail(hashtag_notes=[entry]), OPERATION)

        assert "data.hashtag_notes.0" in exc_info.value.message

    def test_title_from_note_draft(self) -> None:
        article = self._article(note_draft={"name": "Draft Title", "body": "<p>x</p>"})

        assert article.title == "Draft Title"

    def test_empty_body_is_valid(self) -> None:
        assert self._article(body="").body == ""

    def test_deleted_status(self) -> None:
        # Issue #209: note.com returns status "deleted" instead of 404
        assert self._article(status="deleted").status == ArticleStatus.DELETED

    def test_recorded_deleted_article(self) -> None:
        # Issue #321: a deleted article's response keeps hashtag_notes, so the
        # required field does not turn ARTICLE_NOT_FOUND into a shape error
        result = parse_response(NoteDetailResponse, _fixture("note_detail_deleted.json"), OPERATION)

        assert result.data.status == ArticleStatus.DELETED

    def test_unknown_status_is_rejected(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            parse_response(NoteDetailResponse, self._detail(status="archived"), OPERATION)

        assert "data.status" in exc_info.value.message

    def test_draft_body_prefers_note_draft(self) -> None:
        detail = parse_response(
            NoteDetailResponse,
            self._detail(body="<p>sanitized</p>", note_draft={"name": "t", "body": "<h2>full</h2>"}),
            OPERATION,
        ).data

        assert detail.draft_body() == "<h2>full</h2>"

    def test_draft_body_without_note_draft_uses_body(self) -> None:
        detail = parse_response(NoteDetailResponse, self._detail(body="<p>b</p>"), OPERATION).data

        assert detail.draft_body() == "<p>b</p>"

    def _detail_model(self, **data: object) -> Any:
        return parse_response(NoteDetailResponse, self._detail(**data), OPERATION).data

    def test_draft_title_prefers_note_draft(self) -> None:
        # Issue #261: a published article with draft edits keeps the old title in name
        detail = self._detail_model(name="Old", note_draft={"name": "New", "body": "<p>x</p>"})

        assert detail.draft_title() == "New"

    def test_draft_title_without_note_draft_uses_name(self) -> None:
        assert self._detail_model(name="Title").draft_title() == "Title"

    @pytest.mark.parametrize("draft_name", [None, ""])
    def test_draft_title_without_draft_name_uses_name(self, draft_name: str | None) -> None:
        detail = self._detail_model(name="Title", note_draft={"name": draft_name, "body": "<p>x</p>"})

        assert detail.draft_title() == "Title"

    def test_draft_title_without_any_title_is_empty(self) -> None:
        assert self._detail_model(name="", note_draft={"name": None}).draft_title() == ""

    def test_article_is_draft_edits_of_published_article(self) -> None:
        # Issue #318: note_update_article saves to note_draft while name and body
        # keep the published ones; get_article returns what was saved (and what
        # note_publish_article would publish), so editing it keeps the draft edits
        body = _fixture("note_detail_published_draft_edits.json")

        article = parse_response(NoteDetailResponse, body, OPERATION).data.to_article()

        assert article.title == body["data"]["note_draft"]["name"]
        assert article.body == body["data"]["note_draft"]["body"]
        assert article.status == ArticleStatus.PUBLISHED

    def test_article_of_published_article_without_draft_edits(self) -> None:
        # Issue #318: right after publishing, note_draft is null
        body = _fixture("note_detail_published.json")

        article = parse_response(NoteDetailResponse, body, OPERATION).data.to_article()

        assert article.title == body["data"]["name"]
        assert article.body == body["data"]["body"]


class TestNoteListToArticle:
    def test_recorded_list(self) -> None:
        body = _fixture("note_list.json")

        result = parse_response(NoteListResponse, body, OPERATION).data

        assert result.total_count == body["data"]["totalCount"]
        assert result.is_last_page is body["data"]["isLastPage"]
        first = body["data"]["notes"][0]
        article = result.notes[0].to_article()
        assert article.id == str(first["id"])
        assert article.key == first["key"]
        assert article.created_at == first["createdAt"]

    def test_title_from_note_draft_when_name_is_empty(self) -> None:
        body = {
            "data": {
                "notes": [{"id": 1, "key": "n1", "status": "draft", "name": "", "noteDraft": {"name": "Draft"}}],
                "totalCount": 1,
                "isLastPage": True,
            }
        }

        article = parse_response(NoteListResponse, body, OPERATION).data.notes[0].to_article()

        assert article.title == "Draft"

    def test_title_prefers_note_draft(self) -> None:
        # Issue #319: the draft edits' title, as NoteDetail.draft_title()
        body = _fixture("note_list.json")
        notes = parse_response(NoteListResponse, body, OPERATION).data.notes
        item = next(note for note in notes if note.key == "n65f7c5929080")
        recorded = next(note for note in body["data"]["notes"] if note["key"] == "n65f7c5929080")
        assert recorded["name"] != recorded["noteDraft"]["name"]

        assert item.to_article().title == recorded["noteDraft"]["name"]

    @pytest.mark.parametrize("note_draft", [None, {"name": None}, {"name": ""}])
    def test_title_without_draft_name_uses_name(self, note_draft: dict[str, object] | None) -> None:
        body = {
            "data": {
                "notes": [{"id": 1, "key": "n1", "status": "draft", "name": "Title", "noteDraft": note_draft}],
                "totalCount": 1,
                "isLastPage": True,
            }
        }

        article = parse_response(NoteListResponse, body, OPERATION).data.notes[0].to_article()

        assert article.title == "Title"

    def test_list_carries_no_tags(self) -> None:
        # Issue #321: GET /v2/note_list/contents returns no tags for a draft with tags
        body = _fixture("note_list_with_tags.json")

        article = parse_response(NoteListResponse, body, OPERATION).data.notes[0].to_article()

        assert article.tags == []
