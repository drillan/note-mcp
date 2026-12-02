"""Unit tests for publishing (api/publishing.py)."""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx2
import pytest

from note_mcp.api.publishing import publish_article
from note_mcp.models import Article, ArticleInput, ArticleStatus, ErrorCode, NoteAPIError, Session
from tests.api_patch import patch_api_client
from tests.fixtures import load_note_response


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


class TestPublishArticle:
    """Tests for publish_article function."""

    @pytest.mark.asyncio
    async def test_publish_existing_draft(self) -> None:
        """Test that publishing an existing draft returns the published article."""
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article",
                "body": "",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        # Recorded response of PUT /v1/text_notes/{numeric_id} (Issue #322)
        mock_put_response: dict[str, Any] = load_note_response("publish_text_note.json")

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            article = await publish_article(session, article_id="n1234567890ab")

            # Verify GET /v3/notes/{article_id} was called to fetch article title
            mock_client.get.assert_called_once()

            # Verify PUT /v1/text_notes/{numeric_id} was called with free_body and status
            # Issue #252: PUT requires 'free_body' (not 'body') for publish
            mock_client.put.assert_called_once()
            call_args = mock_client.put.call_args
            assert call_args is not None
            assert "/v1/text_notes/123456" in call_args[0][0]
            put_payload = call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article",
                "free_body": "",
                "body_length": 0,
                "status": "published",
                "index": False,
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")

            assert article.id == "123456"
            assert article.status == ArticleStatus.PUBLISHED
            assert article.url == "https://note.com/testuser/n/n1234567890ab"

    @pytest.mark.asyncio
    async def test_publish_requires_id_or_input(self) -> None:
        """Test that publish_article requires either article_id or article_input."""
        session = create_mock_session()

        with pytest.raises(ValueError) as exc_info:
            await publish_article(session)

        assert "article_id" in str(exc_info.value) or "article_input" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_rejects_numeric_article_id(self) -> None:
        """Test that publish_article rejects numeric article IDs.

        Issue #250: Numeric IDs are rejected early to prevent data inconsistency
        where the article gets published but get_article_via_api fails.
        """
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        with pytest.raises(NoteAPIError) as exc_info:
            await publish_article(session, article_id="123456")

        assert "Numeric article ID" in str(exc_info.value)
        assert "article key format" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_validates_api_response(self) -> None:
        """A publish response whose status is not published raises.

        Issue #250: API may return success HTTP status but logical failure.
        Issue #322: the recorded response has no result field; its status is checked.
        """
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id}
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Test Article",
                "body": "",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        # The recorded response with a status other than published
        mock_put_response = load_note_response("publish_text_note.json")
        mock_put_response["data"]["status"] = "draft"

        with (
            patch_api_client() as mock_client_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await publish_article(session, article_id="n1234567890ab")

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert "n1234567890ab" in exc_info.value.message
            assert "draft" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_publish_handles_put_request_failure(self) -> None:
        """Test that publish_article propagates PUT request failures."""
        from note_mcp.models import NoteAPIError

        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id}
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Test Article",
                "body": "",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        with (
            patch_api_client() as mock_client_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(
                side_effect=NoteAPIError(
                    code=ErrorCode.API_ERROR,
                    message="Server error",
                )
            )

            with pytest.raises(NoteAPIError) as exc_info:
                await publish_article(session, article_id="n1234567890ab")

            assert "Server error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_publish_existing_draft_with_tags(self) -> None:
        """Test that publishing an existing draft with tags includes tags in PUT request.

        Issue #252: When publishing an existing draft with tags, the tags should be
        included in the PUT request payload with # prefix format.
        """
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data with note_draft
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article with Tags",
                "body": "",
                "status": "draft",
                "hashtag_notes": [],
                "note_draft": {"body": "<p>Content</p>"},
            }
        }

        # Recorded response of PUT /v1/text_notes/{numeric_id} (Issue #322)
        mock_put_response: dict[str, Any] = load_note_response("publish_text_note.json")

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article with Tags",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
            tags=["Python", "test"],
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)

            article = await publish_article(session, article_id="n1234567890ab", tags=["Python", "test"])

            # Verify GET /v3/notes/{article_id} was called to fetch article data
            mock_client.get.assert_called_once()
            get_call_args = mock_client.get.call_args
            assert get_call_args is not None
            assert "/v3/notes/n1234567890ab" in get_call_args[0][0]

            # Verify PUT /v1/text_notes/{numeric_id} was called with free_body, status, and hashtags
            # Issue #252: PUT requires 'free_body' (not 'body') and hashtags with # prefix
            # Body comes from note_draft.body since data.body is empty
            mock_client.put.assert_called_once()
            put_call_args = mock_client.put.call_args
            assert put_call_args is not None
            assert "/v1/text_notes/123456" in put_call_args[0][0]
            put_payload = put_call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article with Tags",
                "free_body": "<p>Content</p>",
                "body_length": 14,
                "status": "published",
                "index": False,
                "hashtags": ["#Python", "#test"],
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")

            assert article.id == "123456"
            assert article.status == ArticleStatus.PUBLISHED
            assert "Python" in article.tags
            assert "test" in article.tags

    @pytest.mark.asyncio
    async def test_publish_existing_draft_without_tags(self) -> None:
        """Test that publishing an existing draft without tags skips tag saving.

        Issue #252: Backward compatibility - when no tags are provided,
        the draft_save API should NOT be called.
        """
        session = create_mock_session()

        # Mock response from GET /v3/notes/{article_id} - raw article data
        mock_get_response: dict[str, Any] = {
            "data": {
                "id": 123456,
                "key": "n1234567890ab",
                "name": "Published Article",
                "body": "",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        # Recorded response of PUT /v1/text_notes/{numeric_id} (Issue #322)
        mock_put_response: dict[str, Any] = load_note_response("publish_text_note.json")

        # Mock article returned by get_article_via_api after publishing
        mock_published_article = Article(
            id="123456",
            key="n1234567890ab",
            title="Published Article",
            body="Content",
            status=ArticleStatus.PUBLISHED,
            url="https://note.com/testuser/n/n1234567890ab",
        )

        with (
            patch_api_client() as mock_client_class,
            patch(
                "note_mcp.api.publishing.get_article_via_api",
                new_callable=AsyncMock,
                return_value=mock_published_article,
            ) as mock_get_article,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_get_response)
            mock_client.put = AsyncMock(return_value=mock_put_response)
            mock_client.post = AsyncMock()  # Should not be called

            await publish_article(session, article_id="n1234567890ab")

            # Verify GET was called to fetch article title
            mock_client.get.assert_called_once()

            # Verify PUT for publish was called with free_body and status
            # Issue #252: PUT requires 'free_body' (not 'body')
            mock_client.put.assert_called_once()
            put_call_args = mock_client.put.call_args
            assert put_call_args is not None
            put_payload = put_call_args[1]["json"]
            assert put_payload == {
                "name": "Published Article",
                "free_body": "",
                "body_length": 0,
                "status": "published",
                "index": False,
            }

            # Verify get_article_via_api was called once (after publish)
            mock_get_article.assert_called_once_with(session, "n1234567890ab")


def _mock_client(get_response: dict[str, Any]) -> AsyncMock:
    """Return an API client mock whose GET returns get_response and PUT succeeds."""
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.get = AsyncMock(return_value=get_response)
    client.put = AsyncMock(return_value=load_note_response("publish_text_note.json"))
    return client


class TestPublishTitle:
    """Which title publish_article sends (Issue #261)."""

    @pytest.mark.asyncio
    async def test_pending_draft_title_is_published(self) -> None:
        """A published article with draft edits is published with the draft's title and body.

        Issue #261 (reported by PR #265): note_update_article saves the new title
        to note_draft.name while name keeps the published title, so publishing
        sent the old title with the new body.

        The response shape is built by hand: no response of a published article
        with note_draft is recorded, so it is unconfirmed against a real one.
        It follows the issue report (checked on a real article on 2026-06-10)
        and tests/fixtures/note_responses/note_list.json, where a draft's name
        differs from noteDraft.name.
        """
        session = create_mock_session()
        client = _mock_client(
            {
                "data": {
                    "id": 123456,
                    "key": "n1234567890ab",
                    "status": "published",
                    "hashtag_notes": [],
                    "name": "Old Published Title",
                    "body": "<p>old body</p>",
                    "note_draft": {"name": "New Draft Title", "body": "<p>new body</p>"},
                }
            }
        )

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.publishing.get_article_via_api", new_callable=AsyncMock),
        ):
            mock_client_class.return_value = client
            await publish_article(session, article_id="n1234567890ab")

        put_payload = client.put.call_args[1]["json"]
        assert put_payload["name"] == "New Draft Title"
        assert put_payload["free_body"] == "<p>new body</p>"

    @pytest.mark.asyncio
    async def test_no_title_raises_without_publishing(self) -> None:
        """An article without a title in the draft or the article is not published."""
        from note_mcp.models import NoteAPIError

        session = create_mock_session()
        client = _mock_client(
            {
                "data": {
                    "id": 123456,
                    "key": "n1234567890ab",
                    "status": "draft",
                    "hashtag_notes": [],
                    "name": "",
                    "body": "",
                    "note_draft": {"name": None, "body": "<p>Content</p>"},
                }
            }
        )

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.publishing.get_article_via_api", new_callable=AsyncMock),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            mock_client_class.return_value = client
            await publish_article(session, article_id="n1234567890ab")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        client.put.assert_not_called()


# The recorded draft (create_note.json, note_detail.json) that the fake client serves
_NEW_KEY = "n65f7c5929080"
_NEW_ID = "194309928"
_YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"


class _NewArticleClient:
    """Fake NoteAPIClient serving the recorded responses of creating and publishing a draft.

    GET /v3/notes/{key} returns note_detail.json with the draft edits that
    draft_save received, as note.com does.
    """

    def __init__(
        self,
        embed_error: Exception | None = None,
        put_error: Exception | None = None,
        reread_error: Exception | None = None,
    ) -> None:
        self.calls: list[tuple[str, str]] = []
        self.saved: dict[str, Any] | None = None
        self.put_payload: dict[str, Any] | None = None
        self._embed_error = embed_error
        self._put_error = put_error
        self._reread_error = reread_error

    async def __aenter__(self) -> _NewArticleClient:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def post(self, endpoint: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append(("POST", endpoint))
        if endpoint == "/v1/text_notes":
            return load_note_response("create_note.json")
        if endpoint.startswith("/v1/text_notes/draft_save"):
            self.saved = json
            return load_note_response("draft_save.json")
        raise AssertionError(f"unexpected POST {endpoint}")

    async def get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append(("GET", endpoint))
        if endpoint == "/v2/embed_by_external_api":
            if self._embed_error is not None:
                raise self._embed_error
            return load_note_response("external_embed.json")
        if endpoint == f"/v3/notes/{_NEW_KEY}":
            if self._reread_error is not None and self.put_payload is not None:
                raise self._reread_error
            assert self.saved is not None, "the article is read before draft_save"
            detail = load_note_response("note_detail.json")
            detail["data"]["note_draft"]["name"] = self.saved["name"]
            detail["data"]["note_draft"]["body"] = self.saved["body"]
            return detail
        raise AssertionError(f"unexpected GET {endpoint}")

    async def put(self, endpoint: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        self.calls.append(("PUT", endpoint))
        self.put_payload = json
        if self._put_error is not None:
            raise self._put_error
        return load_note_response("publish_text_note.json")


async def _publish_new(client: _NewArticleClient, article_input: ArticleInput) -> Article:
    with patch_api_client() as mock_client_class:
        mock_client_class.return_value = client
        return await publish_article(create_mock_session(), article_input=article_input)


class TestPublishNewArticle:
    """Issue #322: a new article is created as a draft and then published."""

    @pytest.mark.asyncio
    async def test_creates_a_draft_and_publishes_it(self) -> None:
        client = _NewArticleClient()

        article = await _publish_new(client, ArticleInput(title="New", body="# Hello\n\nContent."))

        assert client.calls == [
            ("POST", "/v1/text_notes"),
            ("POST", f"/v1/text_notes/draft_save?id={_NEW_ID}&is_temp_saved=true"),
            ("GET", f"/v3/notes/{_NEW_KEY}"),
            ("PUT", f"/v1/text_notes/{_NEW_ID}"),
            ("GET", f"/v3/notes/{_NEW_KEY}"),
        ]
        assert article.key == _NEW_KEY

    @pytest.mark.asyncio
    async def test_tags_are_sent_with_the_publish_request(self) -> None:
        client = _NewArticleClient()

        await _publish_new(client, ArticleInput(title="New", body="Content.", tags=["python", "#mcp"]))

        assert client.put_payload is not None
        assert client.put_payload["hashtags"] == ["#python", "#mcp"]

    @pytest.mark.asyncio
    async def test_publishes_the_saved_body_with_resolved_embed_keys(self) -> None:
        client = _NewArticleClient()

        await _publish_new(client, ArticleInput(title="New", body=f"Intro\n\n{_YOUTUBE_URL}\n"))

        assert client.saved is not None
        assert client.put_payload is not None
        assert "emb4a53571a820a" in client.saved["body"]
        assert client.put_payload["name"] == "New"
        assert client.put_payload["free_body"] == client.saved["body"]

    @pytest.mark.asyncio
    async def test_unresolved_embed_is_not_published(self) -> None:
        client = _NewArticleClient(embed_error=NoteAPIError(code=ErrorCode.API_ERROR, message="embed failed"))

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body=f"Intro\n\n{_YOUTUBE_URL}\n"))

        assert ("PUT", f"/v1/text_notes/{_NEW_ID}") not in client.calls
        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert _NEW_KEY in error.message
        assert _YOUTUBE_URL in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.details["failed_embed_urls"] == [_YOUTUBE_URL]
        # Publishing the draft as it is would show no embed (Issue #262)
        assert "公開し直す" not in error.message
        assert error.message.index("note_update_article") < error.message.index("note_publish_article")
        assert "<URL>" in error.message

    @pytest.mark.asyncio
    async def test_failure_inside_create_draft_is_reported_once(self) -> None:
        """create_draft reports its own failure with the key; publish_article does not wrap it again (Issue #338)."""
        cause = httpx2.ConnectTimeout("timed out")
        client = _NewArticleClient(embed_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body=f"Intro\n\n{_YOUTUBE_URL}\n"))

        assert ("PUT", f"/v1/text_notes/{_NEW_ID}") not in client.calls
        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert error.details["article_key"] == _NEW_KEY
        assert error.message.count("作成済み") == 1
        assert "埋め込みのキーの取得に失敗しました" in error.message
        assert "note_publish_article" not in error.message
        assert error.__cause__ is cause

    @pytest.mark.asyncio
    async def test_publish_api_error_reports_the_unpublished_draft(self) -> None:
        cause = NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests")
        client = _NewArticleClient(put_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body="Content."))

        error = exc_info.value
        assert error.code == ErrorCode.RATE_LIMITED
        assert _NEW_KEY in error.message
        assert "未公開" in error.message
        assert "公開は済んでいます" not in error.message
        assert "note_publish_article" in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.__cause__ is cause

    @pytest.mark.asyncio
    async def test_publish_other_error_reports_the_unpublished_draft(self) -> None:
        cause = httpx2.ConnectTimeout("timed out")
        client = _NewArticleClient(put_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body="Content."))

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert _NEW_KEY in error.message
        assert "未公開" in error.message
        assert "公開は済んでいます" not in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.details["cause_type"] == "ConnectTimeout"
        assert error.__cause__ is cause

    @pytest.mark.asyncio
    async def test_reread_api_error_reports_the_published_article(self) -> None:
        cause = NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests")
        client = _NewArticleClient(reread_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body="Content."))

        assert ("PUT", f"/v1/text_notes/{_NEW_ID}") in client.calls
        error = exc_info.value
        assert error.code == ErrorCode.RATE_LIMITED
        assert _NEW_KEY in error.message
        assert "公開は済んでいます" in error.message
        assert "未公開" not in error.message
        assert f"note_get_article({_NEW_KEY!r})" in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.__cause__ is cause

    @pytest.mark.asyncio
    async def test_reread_other_error_reports_the_published_article(self) -> None:
        cause = httpx2.ConnectTimeout("timed out")
        client = _NewArticleClient(reread_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body="Content."))

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert _NEW_KEY in error.message
        assert "公開は済んでいます" in error.message
        assert "未公開" not in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.details["cause_type"] == "ConnectTimeout"
        assert error.__cause__ is cause
