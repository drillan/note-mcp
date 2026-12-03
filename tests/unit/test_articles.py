"""Unit tests for article operations."""

from __future__ import annotations

import logging
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest

from note_mcp.api.articles import (
    _build_article_payload,
    _parse_create_response,
    get_article,
    get_article_raw_html,
    get_article_via_api,
)
from note_mcp.api.embeds import EmbedResolution
from note_mcp.models import (
    Article,
    ArticleInput,
    ArticleStatus,
    ErrorCode,
    NoteAPIError,
    Session,
)
from tests.api_patch import patch_api_client
from tests.fixtures import load_note_response


class TestBuildArticlePayload:
    """Tests for _build_article_payload function."""

    def test_body_length_matches_html_not_markdown(self) -> None:
        """body_length should match HTML body length, not Markdown body length.

        This is critical because note.com API validates body_length against
        the actual body content. Using Markdown length when body is HTML
        causes 400 errors.
        """
        # Markdown body (short)
        markdown_body = "![image](https://example.com/img.png)"

        # HTML body (much longer after conversion)
        html_body = (
            '<figure name="abc123" id="abc123">'
            '<img src="https://example.com/img.png" alt="" width="620" height="457">'
            "<figcaption></figcaption></figure>"
        )

        article_input = ArticleInput(
            title="Test Article",
            body=markdown_body,
        )

        payload = _build_article_payload(article_input, html_body)

        # body_length must match HTML body length, not Markdown body length
        assert payload["body_length"] == len(html_body)
        assert payload["body_length"] != len(markdown_body)
        assert payload["body"] == html_body

    def test_body_length_with_no_body(self) -> None:
        """body_length should not be set when include_body=False."""
        article_input = ArticleInput(
            title="Test Article",
            body="Some content",
        )

        payload = _build_article_payload(article_input, include_body=False)

        assert "body" not in payload
        assert "body_length" not in payload

    def test_payload_includes_title(self) -> None:
        """Payload should always include the title."""
        article_input = ArticleInput(
            title="My Test Title",
            body="Content",
        )

        payload = _build_article_payload(article_input, "<p>Content</p>")

        assert payload["name"] == "My Test Title"

    @pytest.mark.parametrize("include_body", [True, False])
    def test_tags_are_not_sent(self, include_body: bool) -> None:
        """Creation and draft_save get no hashtags: note.com does not save them on a draft (Issue #324)."""
        article_input = ArticleInput(
            title="Test Article",
            body="Content",
            tags=["python", "#testing"],
        )

        payload = _build_article_payload(article_input, "<p>Content</p>", include_body=include_body)

        assert "hashtags" not in payload

    def test_body_not_included_when_html_body_is_none(self) -> None:
        """body and body_length should not be set when html_body is None.

        This handles the edge case where include_body=True (default) but
        html_body is not provided. The payload should omit body fields
        to avoid sending invalid data to the API.
        """
        article_input = ArticleInput(
            title="Test Article",
            body="Markdown content",
        )

        # html_body=None with include_body=True (default)
        payload = _build_article_payload(article_input, html_body=None)

        # body and body_length should NOT be in payload
        assert "body" not in payload
        assert "body_length" not in payload
        # But title should still be included
        assert payload["name"] == "Test Article"


class TestGetArticleViaApiNumericIdValidation:
    """Tests for numeric ID validation in get_article_via_api()."""

    @pytest.fixture
    def mock_session(self) -> Session:
        """Create a mock session for testing."""
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    @pytest.mark.asyncio
    async def test_get_article_via_api_rejects_numeric_id(self, mock_session: Session) -> None:
        """get_article_via_api() should reject numeric IDs.

        Issue #154: /v3/notes/ endpoint does not support numeric IDs.
        """
        with pytest.raises(NoteAPIError) as exc_info:
            await get_article_via_api(mock_session, "123456789")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "Numeric article ID" in exc_info.value.message
        assert "123456789" in exc_info.value.message
        assert "n1234567890ab" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_get_article_raw_html_rejects_numeric_id(self, mock_session: Session) -> None:
        """get_article_raw_html() should reject numeric IDs.

        Issue #154: /v3/notes/ endpoint does not support numeric IDs.
        """
        with pytest.raises(NoteAPIError) as exc_info:
            await get_article_raw_html(mock_session, "987654321")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "Numeric article ID" in exc_info.value.message
        assert "987654321" in exc_info.value.message
        assert "n1234567890ab" in exc_info.value.message


class TestGetArticleRawHtmlDeletedArticle:
    """Tests for deleted article handling in get_article_raw_html().

    Issue #209: get_article_raw_html should also check for deleted status
    to prevent operations on deleted articles (e.g., image operations).
    """

    @pytest.fixture
    def mock_session(self) -> Session:
        """Create a mock session for testing."""
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    @pytest.mark.asyncio
    async def test_get_article_raw_html_raises_error_for_deleted_article(self, mock_session: Session) -> None:
        """get_article_raw_html() should raise NoteAPIError for deleted articles.

        Issue #209: When API returns status='deleted', the function should
        raise NoteAPIError with ARTICLE_NOT_FOUND code.
        """
        # Recorded from the dev account on 2026-12-01 (Issue #321): a draft was
        # created, deleted, then fetched; hashtag_notes is still sent
        mock_api_response = load_note_response("note_detail_deleted.json")

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_api_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await get_article_raw_html(mock_session, "n123abc")

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
            assert "deleted" in exc_info.value.message.lower()
            assert exc_info.value.details == {"article_key": "n123abc"}


class TestGetArticleDraftEdits:
    """get_article on a published article with draft edits (Issue #318)."""

    @pytest.mark.asyncio
    async def test_returns_draft_edits_of_published_article(self) -> None:
        """get_article returns the title and body saved by note_update_article.

        The response was recorded from the dev account on 2026-12-01 (see
        tests/unit/test_responses.py): name and body hold the published ones,
        note_draft the saved ones. Editing the published ones and saving them
        would discard the draft edits.
        """
        response = load_note_response("note_detail_published_draft_edits.json")
        session = Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=response)

            article = await get_article(session, response["data"]["key"])

        assert article.title == "[E2E-TEST-318] 下書きのタイトル"
        assert article.body == "下書きの本文。"


class TestGetArticleViaApiDeletedArticle:
    """Tests for deleted article handling in get_article_via_api().

    Issue #209: note.com API returns 'deleted' status for deleted articles
    instead of 404 error. get_article_via_api should raise NoteAPIError
    when accessing a deleted article.
    """

    @pytest.fixture
    def mock_session(self) -> Session:
        """Create a mock session for testing."""
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    @pytest.mark.asyncio
    async def test_get_article_via_api_raises_error_for_deleted_article(self, mock_session: Session) -> None:
        """get_article_via_api() should raise NoteAPIError for deleted articles.

        Issue #209: When API returns status='deleted', the function should
        raise NoteAPIError with ARTICLE_NOT_FOUND code.
        """
        # Recorded response for a deleted article (note_detail_deleted.json)
        mock_api_response = load_note_response("note_detail_deleted.json")

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_api_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await get_article_via_api(mock_session, "n123abc")

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
            assert "deleted" in exc_info.value.message.lower()
            assert exc_info.value.details == {"article_key": "n123abc"}


class TestParseCreateResponse:
    """Tests for _parse_create_response function."""

    def test_parses_valid_response(self) -> None:
        """_parse_create_response should extract id, key, and data from valid response."""
        response = {
            "data": {
                "id": 123456789,
                "key": "n1234567890ab",
                "name": "Test Article",
            }
        }

        created = _parse_create_response(response)

        assert created.id == 123456789
        assert created.key == "n1234567890ab"
        assert created.name == "Test Article"

    def test_raises_when_id_missing(self) -> None:
        """_parse_create_response should raise NoteAPIError when id is missing."""
        response: dict[str, Any] = {
            "data": {
                "key": "n1234567890ab",
                "name": "Test Article",
            }
        }

        with pytest.raises(NoteAPIError) as exc_info:
            _parse_create_response(response)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "data.id" in exc_info.value.message

    def test_raises_when_key_missing(self) -> None:
        """_parse_create_response should raise NoteAPIError when key is missing."""
        response: dict[str, Any] = {
            "data": {
                "id": 123456789,
                "name": "Test Article",
            }
        }

        with pytest.raises(NoteAPIError) as exc_info:
            _parse_create_response(response)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "data.key" in exc_info.value.message

    def test_raises_when_data_empty(self) -> None:
        """_parse_create_response should raise NoteAPIError when data is empty."""
        response: dict[str, Any] = {"data": {}}

        with pytest.raises(NoteAPIError) as exc_info:
            _parse_create_response(response)

        assert exc_info.value.code == ErrorCode.API_ERROR


class TestCreateDraftResponses:
    """create_draft reads both responses through the contract (FR-005)."""

    @staticmethod
    def _session() -> Session:
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    async def _create(
        self,
        create_body: dict[str, Any],
        save_body: dict[str, Any],
        article_input: ArticleInput | None = None,
        mock_client: AsyncMock | None = None,
    ) -> Article:
        from note_mcp.api.articles import create_draft
        from note_mcp.api.embeds import EmbedResolution

        with (
            patch_api_client() as mock_client_cls,
            patch(
                "note_mcp.api.articles.resolve_embed_keys",
                AsyncMock(return_value=EmbedResolution(html="<p>本文</p>", failed_urls=[])),
            ),
        ):
            client = mock_client or AsyncMock()
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
            client.post.side_effect = [create_body, save_body]
            mock_client_cls.return_value = client
            return await create_draft(self._session(), article_input or ArticleInput(title="タイトル", body="本文"))

    @pytest.mark.asyncio
    async def test_empty_status_is_draft_without_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        create_body = {"data": {"id": 1, "key": "n1234567890ab", "name": "タイトル", "status": ""}}

        with caplog.at_level(logging.WARNING, logger="note_mcp"):
            article = await self._create(create_body, {"data": {"result": True}})

        assert article.status == ArticleStatus.DRAFT
        assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []

    @pytest.mark.asyncio
    async def test_draft_save_without_result_raises(self) -> None:
        create_body = {"data": {"id": 1, "key": "n1234567890ab", "name": "タイトル", "status": ""}}

        with pytest.raises(NoteAPIError) as exc_info:
            await self._create(create_body, {"data": {}})

        assert "data.result" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_tags_are_sent_in_neither_request(self) -> None:
        """Neither the creation nor draft_save carries the tags (Issue #324)."""
        create_body = {"data": {"id": 1, "key": "n1234567890ab", "name": "タイトル", "status": ""}}
        client = AsyncMock()

        await self._create(
            create_body,
            {"data": {"result": True}},
            ArticleInput(title="タイトル", body="本文", tags=["a"]),
            client,
        )

        payloads = [call.kwargs["json"] for call in client.post.call_args_list]
        assert len(payloads) == 2
        assert all("hashtags" not in payload for payload in payloads)


class TestCreateDraftFailureAfterCreation:
    """A failure after POST /v1/text_notes reports the created draft's key (Issue #338)."""

    _KEY = "n65f7c5929080"

    @staticmethod
    def _session() -> Session:
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    async def _create(
        self,
        client: AsyncMock,
        resolve: AsyncMock | None = None,
    ) -> Article:
        from note_mcp.api.articles import create_draft

        resolver = resolve or AsyncMock(return_value=EmbedResolution(html="<p>本文</p>", failed_urls=[]))
        with (
            patch_api_client() as mock_client_cls,
            patch("note_mcp.api.articles.resolve_embed_keys", resolver),
        ):
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
            mock_client_cls.return_value = client
            return await create_draft(self._session(), ArticleInput(title="タイトル", body="本文"))

    def _assert_left_draft(self, error: NoteAPIError, step: str) -> None:
        assert error.details["article_key"] == self._KEY
        assert f"{step}に失敗しました。下書き（{self._KEY}）は作成済みで" in error.message
        assert "本文は保存されていない可能性があります" in error.message
        assert f"note_update_article(article_id={self._KEY!r}" in error.message
        assert f"note_delete_draft(article_key={self._KEY!r})" in error.message

    @pytest.mark.asyncio
    async def test_embed_resolution_error_reports_the_draft_key(self) -> None:
        cause = httpx2.ConnectTimeout("timed out")
        client = AsyncMock()
        client.post.side_effect = [load_note_response("create_note.json")]

        with pytest.raises(NoteAPIError) as exc_info:
            await self._create(client, AsyncMock(side_effect=cause))

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert error.details["cause_type"] == "ConnectTimeout"
        assert error.__cause__ is cause
        self._assert_left_draft(error, "埋め込みのキーの取得")
        # draft_save is not sent after the failure
        assert client.post.call_count == 1

    @pytest.mark.asyncio
    async def test_draft_save_api_error_keeps_its_code_and_reports_the_draft_key(self) -> None:
        client = AsyncMock()
        client.post.side_effect = [load_note_response("create_note.json"), {"data": {}}]

        with pytest.raises(NoteAPIError) as exc_info:
            await self._create(client)

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert "data.result" in error.message
        assert isinstance(error.__cause__, NoteAPIError)
        self._assert_left_draft(error, "本文の保存")

    @pytest.mark.asyncio
    async def test_draft_save_other_error_reports_the_draft_key(self) -> None:
        cause = httpx2.ReadTimeout("timed out")
        client = AsyncMock()
        client.post.side_effect = [load_note_response("create_note.json"), cause]

        with pytest.raises(NoteAPIError) as exc_info:
            await self._create(client)

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert error.details["cause_type"] == "ReadTimeout"
        assert error.__cause__ is cause
        self._assert_left_draft(error, "本文の保存")

    @pytest.mark.asyncio
    async def test_creation_error_is_not_given_a_key(self) -> None:
        """No key is known when POST /v1/text_notes itself fails."""
        cause = NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests")
        client = AsyncMock()
        client.post.side_effect = [cause]

        with pytest.raises(NoteAPIError) as exc_info:
            await self._create(client)

        assert exc_info.value is cause
        assert "article_key" not in exc_info.value.details


class TestCreateDraftFailureOnCreation:
    """A failure of POST /v1/text_notes after it was sent tells that the draft may exist (Issue #340)."""

    _KEY = "n65f7c5929080"
    _TITLE = "作成の失敗"

    @staticmethod
    def _session() -> Session:
        return Session(
            cookies={"note_gql_auth_token": "test_token", "XSRF-TOKEN": "test_xsrf"},
            user_id="test_user",
            username="testuser",
            created_at=1700000000,
        )

    async def _create(self, client: AsyncMock) -> Article:
        from note_mcp.api.articles import create_draft

        resolver = AsyncMock(return_value=EmbedResolution(html="<p>本文</p>", failed_urls=[]))
        with (
            patch_api_client() as mock_client_cls,
            patch("note_mcp.api.articles.resolve_embed_keys", resolver),
        ):
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
            mock_client_cls.return_value = client
            return await create_draft(self._session(), ArticleInput(title=self._TITLE, body="本文"))

    async def _fail(self, first_post: object) -> tuple[NoteAPIError | BaseException, AsyncMock]:
        client = AsyncMock()
        client.post.side_effect = [first_post]
        with pytest.raises(BaseException) as exc_info:
            await self._create(client)
        return exc_info.value, client

    def _assert_may_exist(self, error: NoteAPIError) -> None:
        assert error.details["draft_may_exist"] is True
        assert "article_key" not in error.details
        assert "下書きが作成されたか分かりません" in error.message
        assert f"note_list_articles(status='draft') で「{self._TITLE}」の下書きを確かめ" in error.message
        assert "note_delete_draft" in error.message

    @staticmethod
    def _contract_violation_with_key() -> dict[str, Any]:
        # Not a recorded response: the recorded one with a state no new draft has
        body = load_note_response("create_note.json")
        body["data"]["status"] = "published"
        return body

    @pytest.mark.asyncio
    async def test_contract_violation_reports_the_raw_key(self) -> None:
        error, client = await self._fail(self._contract_violation_with_key())

        assert isinstance(error, NoteAPIError)
        assert error.code == ErrorCode.API_ERROR
        assert "data.status" in error.message
        assert isinstance(error.__cause__, NoteAPIError)
        assert error.details["article_key"] == self._KEY
        assert f"下書き（{self._KEY}）は作成済みの可能性があり、本文は保存していません。" in error.message
        assert f"note_update_article(article_id={self._KEY!r}" in error.message
        assert f"note_delete_draft(article_key={self._KEY!r})" in error.message
        # Neither embeds nor the body are processed after the failure
        assert client.post.call_count == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            {"data": {"id": 1}},
            {"data": {"id": 1, "key": ""}},
            {"data": {"id": 1, "key": 123}},
            {"data": "x"},
            {"other": 1},
            # JSON bodies that are no object (Issue #474)
            None,
            [],
            "data",
            1,
        ],
    )
    async def test_contract_violation_without_a_key_says_the_draft_may_exist(self, body: object) -> None:
        error, _ = await self._fail(body)

        assert isinstance(error, NoteAPIError)
        assert error.code == ErrorCode.API_ERROR
        assert "記事の作成の応答が想定と違います" in error.message
        assert isinstance(error.__cause__, NoteAPIError)
        self._assert_may_exist(error)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "cause",
        [
            httpx2.ReadTimeout("timed out"),
            httpx2.ReadError("connection reset"),
            httpx2.RemoteProtocolError("server disconnected"),
            httpx2.WriteTimeout("timed out"),
            httpx2.WriteError("broken pipe"),
        ],
    )
    async def test_failure_after_sending_says_the_draft_may_exist(self, cause: httpx2.HTTPError) -> None:
        error, _ = await self._fail(cause)

        assert isinstance(error, NoteAPIError)
        assert error.code == ErrorCode.API_ERROR
        assert error.details["cause_type"] == type(cause).__name__
        assert error.message.startswith(f"{type(cause).__name__}: {cause}。")
        assert error.__cause__ is cause
        self._assert_may_exist(error)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "cause",
        [
            httpx2.ConnectError("refused"),
            httpx2.ConnectTimeout("timed out"),
            httpx2.PoolTimeout("timed out"),
            httpx2.UnsupportedProtocol("ftp"),
            httpx2.ProxyError("proxy"),
            httpx2.LocalProtocolError("bad header"),
        ],
    )
    async def test_failure_before_sending_is_raised_as_is(self, cause: httpx2.HTTPError) -> None:
        """No request reached note.com, so no draft was created."""
        error, _ = await self._fail(cause)

        assert error is cause

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", [500, 502, 503, 504, 599])
    async def test_server_error_says_the_draft_may_exist(self, status: int) -> None:
        """note.com may have created the draft before failing (Issue #410, the maintainer's decision)."""
        cause = NoteAPIError(
            code=ErrorCode.API_ERROR,
            message="Server error. Please try again later.",
            details={"status_code": status, "response": "<html>error</html>"},
        )

        error, _ = await self._fail(cause)

        assert isinstance(error, NoteAPIError)
        assert error.code == ErrorCode.API_ERROR
        assert error.message.startswith("Server error. Please try again later. ")
        assert error.details["status_code"] == status
        assert error.details["response"] == "<html>error</html>"
        assert "cause_type" not in error.details
        assert error.__cause__ is cause
        self._assert_may_exist(error)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "cause",
        [
            NoteAPIError(code=ErrorCode.API_ERROR, message="API request failed", details={"status_code": 400}),
            NoteAPIError(code=ErrorCode.NOT_AUTHENTICATED, message="Authentication", details={"status_code": 401}),
            NoteAPIError(code=ErrorCode.API_ERROR, message="Access denied.", details={"status_code": 403}),
            NoteAPIError(code=ErrorCode.ARTICLE_NOT_FOUND, message="Not found.", details={"status_code": 404}),
            NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Rate limit", details={"status_code": 429}),
            NoteAPIError(code=ErrorCode.API_ERROR, message="Server error.", details={"status_code": 600}),
            NoteAPIError(code=ErrorCode.API_ERROR, message="JSON ではありません", details={"status_code": 200}),
            NoteAPIError(code=ErrorCode.API_ERROR, message="no status", details={}),
        ],
    )
    async def test_received_error_response_is_raised_as_is(self, cause: NoteAPIError) -> None:
        """A 4xx or a non-JSON 2xx is an answer that no draft was made (Issue #410)."""
        error, _ = await self._fail(cause)

        assert error is cause

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("note_error", "shown"),
        [({"message": "作れません"}, "作れません"), ({"code": "invalid_param"}, "invalid_param")],
        ids=["message", "code only"],
    )
    async def test_note_error_body_is_raised_without_a_note(self, note_error: dict[str, str], shown: str) -> None:
        """A 2xx note.com error body is note.com's answer, not a failed transfer."""
        error, _ = await self._fail({"error": note_error})

        assert isinstance(error, NoteAPIError)
        assert error.message == f"記事の作成に失敗しました: {shown}"
        assert "draft_may_exist" not in error.details
        assert "article_key" not in error.details


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


class TestUpdateArticleIdResolution:
    """Tests for update_article ID resolution logic (Issue #146).

    The update_article function should:
    1. Not attempt to fetch article key when there are no embeds
    2. Only fetch article key when embeds need resolution
    3. Handle both numeric ID and key format inputs
    """

    @pytest.mark.asyncio
    async def test_update_article_with_numeric_id_no_embeds(self) -> None:
        """Numeric ID + no embeds → Should NOT call /v3/notes/ endpoint.

        This is the fix for Issue #146: when no embeds are present,
        there's no need to fetch the article key, avoiding the 400 error.
        """
        from note_mcp.api.articles import update_article

        session = create_mock_session()
        article_input = ArticleInput(
            title="Test Article",
            body="## Heading\n\nSimple text without embeds.",
        )

        # Issue #155: draft_save returns {result, ...}, not full article data
        mock_response: dict[str, Any] = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": 1234567890,
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client_class.return_value = mock_client

            result = await update_article(session, "12345", article_input)

            # Should call draft_save (POST) once
            assert mock_client.post.call_count == 1
            post_call = mock_client.post.call_args
            assert "/v1/text_notes/draft_save" in post_call[0][0]
            assert "id=12345" in post_call[0][0]

            # Should NOT call /v3/notes/ (GET) to fetch article key
            # because there are no embeds to resolve
            mock_client.get.assert_not_called()

            # Result is constructed from input, not API response
            assert result.id == "12345"
            assert result.title == "Test Article"

    @pytest.mark.asyncio
    async def test_update_article_with_key_no_embeds(self) -> None:
        """Key format + no embeds → Should NOT call /v3/notes/ endpoint.

        When article_id is already in key format and no embeds present,
        resolve_numeric_id is called once, then draft_save is called.
        """
        from note_mcp.api.articles import update_article

        session = create_mock_session()
        article_input = ArticleInput(
            title="Test Article",
            body="Simple text without embeds.",
        )

        # Issue #155: draft_save returns {result, ...}, not full article data
        mock_post_response: dict[str, Any] = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": 1234567890,
            }
        }

        with (
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
            patch_api_client() as mock_client_class,
        ):
            mock_resolve.return_value = "12345"

            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_post_response)
            mock_client_class.return_value = mock_client

            result = await update_article(session, "n12345abcdef", article_input)

            # resolve_numeric_id should be called once
            mock_resolve.assert_called_once_with(session, "n12345abcdef")

            # Should call POST once for draft_save
            assert mock_client.post.call_count == 1

            # Result is constructed from input with key preserved
            assert result.key == "n12345abcdef"
            assert result.title == "Test Article"

    @pytest.mark.asyncio
    async def test_update_article_with_numeric_id_with_embeds(self) -> None:
        """Numeric ID + embeds stops with INVALID_INPUT that asks for the article key.

        Embed keys are registered per article key, and there is no way to get the key
        from a numeric ID (GET /v3/notes accepts keys only), so nothing is saved.
        """
        from note_mcp.api.articles import update_article
        from note_mcp.models import ErrorCode, NoteAPIError

        article_input = ArticleInput(
            title="Test Article",
            body="Check this video:\n\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

        with patch_api_client() as mock_client_class:
            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock()
            mock_client.get = AsyncMock()
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await update_article(create_mock_session(), "12345", article_input)

            mock_client.post.assert_not_called()
            mock_client.get.assert_not_called()

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "記事キー" in exc_info.value.message
        assert "埋め込み" in exc_info.value.message
        assert exc_info.value.details["article_id"] == "12345"

    @pytest.mark.asyncio
    async def test_update_article_with_key_with_embeds(self) -> None:
        """Key format + embeds → Should save once (key already known for embed resolution).

        When article_id is already in key format and embeds are present:
        1. Use provided key directly for embed resolution
        2. Single draft_save with resolved embed HTML
        """
        from note_mcp.api.articles import update_article

        session = create_mock_session()
        # Body with YouTube embed URL
        article_input = ArticleInput(
            title="Test Article",
            body="Check this:\n\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

        # Issue #155: draft_save returns {result, ...}, not full article data
        mock_post_response: dict[str, Any] = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": 1234567890,
            }
        }

        with (
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve_id,
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_embed_keys") as mock_resolve_embeds,
        ):
            mock_resolve_id.return_value = "12345"

            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_post_response)
            mock_client_class.return_value = mock_client

            mock_resolve_embeds.return_value = EmbedResolution(
                html="<p>Check this:</p><figure embedded-content-key='resolved'>",
                failed_urls=["https://www.youtube.com/watch?v=failed"],
            )

            result = await update_article(session, "n12345abcdef", article_input)

            # resolve_numeric_id should be called once
            mock_resolve_id.assert_called_once_with(session, "n12345abcdef")

            # Should call POST only once (key already known for embed resolution)
            assert mock_client.post.call_count == 1

            # resolve_embed_keys should be called with the provided key directly
            mock_resolve_embeds.assert_called_once()
            resolve_call_args = mock_resolve_embeds.call_args[0]
            assert resolve_call_args[2] == "n12345abcdef"  # article_key

            # Result is constructed from input with key preserved
            assert result.key == "n12345abcdef"
            assert result.title == "Test Article"
            # Failed embed URLs are reported on the result (Issue #282, FR-007)
            assert result.failed_embed_urls == ["https://www.youtube.com/watch?v=failed"]


class TestUpdateArticleTags:
    """update_article does not send the tags: note.com does not save them on a draft (Issue #324)."""

    @pytest.mark.asyncio
    async def test_tags_are_not_sent_to_draft_save(self) -> None:
        from note_mcp.api.articles import update_article

        article_input = ArticleInput(title="Test Article", body="本文", tags=["a", "#b"])

        with patch_api_client() as mock_client_class:
            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value={"data": {"result": True}})
            mock_client_class.return_value = mock_client

            await update_article(create_mock_session(), "12345", article_input)

        assert "hashtags" not in mock_client.post.call_args.kwargs["json"]


class TestDraftSaveResult:
    """Issue #470: a body is reported as saved only when note.com answers result true.

    The responses are made for these tests: only result true is recorded (draft_save.json).
    """

    _SESSION = Session(cookies={}, user_id="u", username="u", created_at=1700000000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("response", "expected"),
        [({"data": {"result": False}}, "result が false"), ({"data": {"result": "true"}}, "data.result")],
    )
    async def test_update_raises(self, response: dict[str, Any], expected: str) -> None:
        from note_mcp.api.articles import update_article

        with patch_api_client() as mock_client_cls:
            client = AsyncMock()
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
            client.post.return_value = response
            mock_client_cls.return_value = client

            with pytest.raises(NoteAPIError) as exc_info:
                await update_article(self._SESSION, "123456", ArticleInput(title="タイトル", body="本文"))

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "下書きの保存" in exc_info.value.message
        assert expected in exc_info.value.message

    @pytest.mark.asyncio
    async def test_create_reports_the_created_draft(self) -> None:
        from note_mcp.api.articles import create_draft

        with patch_api_client() as mock_client_cls:
            client = AsyncMock()
            client.__aenter__.return_value = client
            client.__aexit__.return_value = None
            client.post.side_effect = [load_note_response("create_note.json"), {"data": {"result": False}}]
            mock_client_cls.return_value = client

            with pytest.raises(NoteAPIError) as exc_info:
                await create_draft(self._SESSION, ArticleInput(title="タイトル", body="本文"))

        assert "result が false" in exc_info.value.message
        assert "作成済み" in exc_info.value.message
        assert exc_info.value.details["article_key"] == "n65f7c5929080"
