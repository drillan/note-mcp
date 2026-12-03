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
                "embedded_contents": [],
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
                "embedded_contents": [],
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
                "embedded_contents": [],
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
                "embedded_contents": [],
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
                "embedded_contents": [],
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
                    "embedded_contents": [],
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
                    "embedded_contents": [],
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


# The embeds of note_detail.json: both are in its embedded_contents
_RECORDED_KEY = "n65f7c5929080"
_UNREGISTERED_URL = "https://example.com/a?x=1&y=2"
_UNREGISTERED_FIGURE = (
    '<figure name="u" id="u" data-src="https://example.com/a?x=1&amp;y=2" embedded-service="external-article" '
    'embedded-content-key="embunregistered" contenteditable="false"></figure>'
)


async def _publish_recorded_draft(extra_body: str = "", **changes: object) -> AsyncMock:
    """Publish the recorded draft with extra_body added to its body; return the client."""
    detail = load_note_response("note_detail.json")
    detail["data"]["note_draft"]["body"] += extra_body
    detail["data"].update(changes)
    return await _publish_detail(detail)


async def _publish_detail(detail: dict[str, Any]) -> AsyncMock:
    client = _mock_client(detail)
    with (
        patch_api_client() as mock_client_class,
        patch("note_mcp.api.publishing.get_article_via_api", new_callable=AsyncMock),
    ):
        mock_client_class.return_value = client
        try:
            await publish_article(create_mock_session(), article_id=_RECORDED_KEY)
        except NoteAPIError:
            client.put.assert_not_awaited()
            client.post.assert_not_awaited()
            raise
    return client


class TestUnregisteredEmbeds:
    """Issue #457: a draft whose body has an unregistered embed is not published."""

    @pytest.mark.asyncio
    async def test_registered_embeds_are_published(self) -> None:
        client = await _publish_recorded_draft()

        assert "embba330427bca0" in client.put.call_args[1]["json"]["free_body"]

    @pytest.mark.asyncio
    async def test_body_and_list_are_read_from_one_draft_response(self) -> None:
        """Without draft=true the list belongs to the published body, not to the draft edits."""
        client = await _publish_recorded_draft()

        client.get.assert_awaited_once_with(f"/v3/notes/{_RECORDED_KEY}", params={"draft": "true"})

    @pytest.mark.asyncio
    async def test_unregistered_embed_is_reported_without_publishing(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_recorded_draft(_UNREGISTERED_FIGURE)

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert error.details == {"article_key": _RECORDED_KEY, "failed_embed_urls": [_UNREGISTERED_URL]}
        assert _UNREGISTERED_URL in error.message
        assert "NMHcEDcympM" not in error.message
        assert _RECORDED_KEY in error.message
        assert "もう一度実行" in error.message
        assert "URL を直" in error.message
        assert "<URL>" in error.message
        assert error.message.index("note_update_article") < error.message.index("note_publish_article")

    @pytest.mark.asyncio
    async def test_every_unregistered_embed_is_listed(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_recorded_draft(embedded_contents=[])

        assert exc_info.value.details["failed_embed_urls"] == [
            "https://www.youtube.com/watch?v=NMHcEDcympM",
            "https://note.com/drillan/n/n7379c02632c9",
        ]

    @pytest.mark.asyncio
    async def test_unpublished_edits_of_a_published_article(self) -> None:
        """Recorded: the edited body has one registered embed and one that is not."""
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_detail(load_note_response("note_detail_draft_true_published_edits.json"))

        assert exc_info.value.details["failed_embed_urls"] == ["https://www.youtube.com/watch?v=NMHcEDcympM"]

    @pytest.mark.asyncio
    async def test_edited_title_and_body_are_published(self) -> None:
        """Recorded: draft=true keeps the edits in note_draft; the missing embed is added to the list here."""
        detail = load_note_response("note_detail_draft_true_published_edits.json")
        detail["data"]["embedded_contents"].append({"key": "emb0123456789abc"})

        client = await _publish_detail(detail)

        payload = client.put.call_args[1]["json"]
        assert payload["name"] == "[CHECK-457] 編集後のタイトル"
        assert payload["free_body"] == detail["data"]["note_draft"]["body"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("fixture", ["note_detail_draft_true_draft.json", "note_detail_draft_true_published.json"])
    async def test_recorded_article_without_unregistered_embeds_is_published(self, fixture: str) -> None:
        """Right after publishing, the response has no note_draft and the article's own values are sent."""
        detail = load_note_response(fixture)

        client = await _publish_detail(detail)

        payload = client.put.call_args[1]["json"]
        assert payload["name"] == "[CHECK-457] 動作確認"
        assert payload["free_body"] == detail["data"]["body"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "block",
        [
            '<figure name="a" id="a"><img src="https://assets.st-note.com/x.png"><figcaption></figcaption></figure>',
            '<figure name="a" id="a"><blockquote><p>q</p></blockquote><figcaption>c</figcaption></figure>',
            '<table-of-contents name="a" id="a"></table-of-contents>',
            '<figure name="a" id="a" embedded-service="attachment" embedded-content-key="embfile"></figure>',
            '<figure name="a" id="a" embedded-service="note-slide" embedded-content-key="embslide"></figure>',
        ],
        ids=["image", "quote", "toc", "attachment", "note-slide"],
    )
    async def test_other_blocks_are_not_embeds(self, block: str) -> None:
        client = await _publish_recorded_draft(block)

        client.put.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_missing_list_is_an_error(self) -> None:
        """The list is never taken as empty when note.com does not send it."""
        detail = load_note_response("note_detail.json")
        del detail["data"]["embedded_contents"]

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_detail(detail)

        assert "data.embedded_contents" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_deleted_article_is_not_found(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_detail(load_note_response("note_detail_draft_true_deleted.json"))

        assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND


# The recorded draft (create_note.json, note_detail.json) that the fake client serves
_NEW_KEY = "n65f7c5929080"
_NEW_ID = "194309928"
_YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"


class _NewArticleClient:
    """Fake NoteAPIClient serving the recorded responses of creating and publishing a draft.

    GET /v3/notes/{key} returns note_detail.json with the draft edits that
    draft_save received, as note.com does. Its embedded_contents holds the
    embed registered by GET /v2/embed_by_external_api, unless registered_listed
    is False.
    """

    def __init__(
        self,
        embed_error: Exception | None = None,
        put_error: Exception | None = None,
        reread_error: Exception | None = None,
        registered_listed: bool = True,
    ) -> None:
        self._registered_listed = registered_listed
        self._registered: list[dict[str, Any]] = []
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
        self.calls.append(("GET", f"{endpoint}?draft=true" if params == {"draft": "true"} else endpoint))
        if endpoint == "/v2/embed_by_external_api":
            if self._embed_error is not None:
                raise self._embed_error
            registered = load_note_response("external_embed.json")
            self._registered.append(registered["data"])
            return registered
        if endpoint == f"/v3/notes/{_NEW_KEY}":
            if self._reread_error is not None and self.put_payload is not None:
                raise self._reread_error
            assert self.saved is not None, "the article is read before draft_save"
            detail = load_note_response("note_detail.json")
            detail["data"]["note_draft"]["name"] = self.saved["name"]
            detail["data"]["note_draft"]["body"] = self.saved["body"]
            detail["data"]["embedded_contents"] = self._registered if self._registered_listed else []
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
            ("GET", f"/v3/notes/{_NEW_KEY}?draft=true"),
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
        # Registering can succeed the next time (Issue #457)
        assert "もう一度実行" in error.message

    @pytest.mark.asyncio
    async def test_created_draft_with_unlisted_embed_is_reported_once(self) -> None:
        """The check before publishing reports the draft itself; publish_article adds nothing (Issue #457)."""
        client = _NewArticleClient(registered_listed=False)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body=f"Intro\n\n{_YOUTUBE_URL}\n"))

        assert ("PUT", f"/v1/text_notes/{_NEW_ID}") not in client.calls
        error = exc_info.value
        assert error.details == {"article_key": _NEW_KEY, "failed_embed_urls": [_YOUTUBE_URL]}
        assert error.message.count("作成済み") == 1
        assert error.message.count("note_update_article") == 1
        assert error.message.count("note_publish_article") == 1
        assert "公開し直す" not in error.message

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
        cause = NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests", details={"status_code": 429})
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


def _http_error(status: int) -> NoteAPIError:
    """Build the error NoteAPIClient raises for a response of this HTTP status."""
    return NoteAPIError(code=ErrorCode.API_ERROR, message=f"HTTP {status}", details={"status_code": status})


# Failures of the PUT that do not tell whether note.com published the article
_UNKNOWN_FAILURES = [
    pytest.param(httpx2.ReadTimeout(""), id="read timeout"),
    pytest.param(httpx2.WriteError("broken pipe"), id="write error"),
    pytest.param(httpx2.RemoteProtocolError("disconnected"), id="disconnected"),
    pytest.param(_http_error(502), id="5xx"),
    pytest.param(_http_error(200), id="2xx that is not JSON"),
    pytest.param(_http_error(302), id="redirect"),
]

# Failures of the PUT after which the article is not published
_NOT_PUBLISHED_FAILURES = [
    pytest.param(httpx2.ConnectTimeout("timed out"), id="not sent"),
    pytest.param(_http_error(403), id="4xx"),
]


async def _publish_existing(
    client: AsyncMock, reread: AsyncMock | None = None, tags: list[str] | None = None
) -> Article:
    with (
        patch_api_client() as mock_client_class,
        patch("note_mcp.api.publishing.get_article_via_api", reread or AsyncMock()),
    ):
        mock_client_class.return_value = client
        return await publish_article(create_mock_session(), article_id=_RECORDED_KEY, tags=tags)


# The tags of a failed publish, and the arguments its advice to publish again must show.
# Without tags the advice is as it was.
_TAGS_IN_ADVICE = [
    pytest.param(["python", "#入門"], ", tags=['python', '#入門'])", id="tags"),
    pytest.param([], ")", id="no tags"),
]


class TestTagsWithoutAName:
    """A tag without a name is refused before anything is sent; it was published as "#" (Issue #474)."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tag", ["", "#", "##", " ", "# ", "　"])
    @pytest.mark.parametrize("new_article", [True, False], ids=["new article", "existing draft"])
    async def test_sends_nothing(self, tag: str, new_article: bool) -> None:
        tags = ["python", tag]
        article_input = ArticleInput(title="New", body="Content.", tags=tags) if new_article else None

        with patch_api_client() as mock_client_class, pytest.raises(NoteAPIError) as exc_info:
            await publish_article(
                create_mock_session(),
                article_id=None if new_article else _RECORDED_KEY,
                article_input=article_input,
                tags=None if new_article else tags,
            )

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert repr(tag) in exc_info.value.message
        assert exc_info.value.details["tags"] == tags
        mock_client_class.assert_not_called()


class TestPublishAgainAdviceKeepsTags:
    """Issue #470: tags are saved only by publishing, so the advised call must carry them."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tags", "expected"), _TAGS_IN_ADVICE)
    @pytest.mark.parametrize("cause", [httpx2.ConnectTimeout("timed out"), httpx2.ReadTimeout("")])
    async def test_new_article_unpublished_or_unknown(self, cause: Exception, tags: list[str], expected: str) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(
                _NewArticleClient(put_error=cause), ArticleInput(title="New", body="Content.", tags=tags)
            )

        assert f"note_publish_article(article_id={_NEW_KEY!r}{expected} で公開し直" in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tags", "expected"), _TAGS_IN_ADVICE)
    @pytest.mark.parametrize("fixture", ["note_detail_draft_true_draft.json", "note_detail_draft_true_published.json"])
    async def test_existing_article_unknown(self, fixture: str, tags: list[str], expected: str) -> None:
        client = _mock_client(load_note_response(fixture))
        client.put.side_effect = httpx2.ReadTimeout("")

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client, tags=tags)

        assert f"note_publish_article(article_id={_RECORDED_KEY!r}{expected} で公開し直" in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tags", "expected"), _TAGS_IN_ADVICE)
    async def test_response_of_another_shape(self, tags: list[str], expected: str) -> None:
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))
        client.put.return_value = {"data": {}}

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client, tags=tags)

        assert f"note_publish_article(article_id={_RECORDED_KEY!r}{expected} で公開し直" in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tags", "expected"), _TAGS_IN_ADVICE)
    async def test_unregistered_embed_of_an_existing_draft(self, tags: list[str], expected: str) -> None:
        detail = load_note_response("note_detail.json")
        detail["data"]["note_draft"]["body"] += _UNREGISTERED_FIGURE

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(_mock_client(detail), tags=tags)

        assert f"note_publish_article(article_id={_RECORDED_KEY!r}{expected} で公開して" in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tags", "expected"), _TAGS_IN_ADVICE)
    @pytest.mark.parametrize(
        "client_args",
        [
            pytest.param({"embed_error": NoteAPIError(code=ErrorCode.API_ERROR, message="failed")}, id="not resolved"),
            pytest.param({"registered_listed": False}, id="not listed"),
        ],
    )
    async def test_unregistered_embed_of_a_new_article(
        self, client_args: dict[str, Any], tags: list[str], expected: str
    ) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(
                _NewArticleClient(**client_args), ArticleInput(title="New", body=f"{_YOUTUBE_URL}\n", tags=tags)
            )

        assert f"note_publish_article(article_id={_NEW_KEY!r}{expected} で公開して" in exc_info.value.message


class TestPublishResultIsUnknown:
    """Issue #470: after the PUT was sent, "unpublished" is said only when note.com said so."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cause", _UNKNOWN_FAILURES)
    async def test_new_article_is_not_called_unpublished(self, cause: Exception) -> None:
        client = _NewArticleClient(put_error=cause)

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(client, ArticleInput(title="New", body="Content."))

        error = exc_info.value
        assert f"記事（{_NEW_KEY}）が公開されたか分かりません" in error.message
        assert f"note_get_article({_NEW_KEY!r})" in error.message
        assert "未公開" not in error.message
        assert "公開は済んでいます" not in error.message
        assert error.details["article_key"] == _NEW_KEY
        assert error.details["may_be_published"] is True
        assert error.__cause__ is cause
        # No automatic retry
        assert [method for method, _ in client.calls].count("PUT") == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cause", _UNKNOWN_FAILURES)
    async def test_existing_draft_reports_the_unknown_result(self, cause: Exception) -> None:
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))
        client.put.side_effect = cause

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client)

        error = exc_info.value
        assert f"記事（{_RECORDED_KEY}）が公開されたか分かりません" in error.message
        assert f"note_get_article({_RECORDED_KEY!r})" in error.message
        assert error.details["article_key"] == _RECORDED_KEY
        assert error.details["may_be_published"] is True
        assert error.__cause__ is cause
        client.put.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_published_article_is_checked_on_its_page(self) -> None:
        """Its status is published either way, and note_get_article returns unpublished edits."""
        client = _mock_client(load_note_response("note_detail_draft_true_published.json"))
        client.put.side_effect = httpx2.ReadTimeout("")

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client)

        message = exc_info.value.message
        assert "公開されたか分かりません" in message
        assert "公開中の記事のページ" in message
        assert "ステータスが published なら" not in message

    @pytest.mark.asyncio
    async def test_response_of_another_shape_is_unknown(self) -> None:
        """Made for this test, not recorded: the article without its status."""
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))
        response = load_note_response("publish_text_note.json")
        del response["data"]["status"]
        client.put.return_value = response

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client)

        assert "data.status" in exc_info.value.message
        assert "公開されたか分かりません" in exc_info.value.message
        assert exc_info.value.details["may_be_published"] is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("note_error", "shown"),
        [({"message": "公開できません"}, "公開できません"), ({"code": "invalid_param"}, "invalid_param")],
        ids=["message", "code only"],
    )
    async def test_note_error_body_means_not_published(self, note_error: dict[str, str], shown: str) -> None:
        """note.com answered that it failed. The bodies are made for this test, not recorded."""
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))
        client.put.return_value = {"error": note_error}

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client)

        assert shown in exc_info.value.message
        assert "分かりません" not in exc_info.value.message

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cause", _NOT_PUBLISHED_FAILURES)
    async def test_new_article_not_sent_or_refused_is_unpublished(self, cause: Exception) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_new(_NewArticleClient(put_error=cause), ArticleInput(title="New", body="Content."))

        assert "未公開のまま残っています" in exc_info.value.message
        assert "may_be_published" not in exc_info.value.details

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cause", _NOT_PUBLISHED_FAILURES)
    async def test_existing_draft_not_sent_or_refused_is_raised_as_is(self, cause: Exception) -> None:
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))
        client.put.side_effect = cause

        with pytest.raises(type(cause)) as exc_info:
            await _publish_existing(client)

        assert exc_info.value is cause

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cause", [httpx2.ReadTimeout(""), _http_error(502)])
    async def test_failed_reread_of_an_existing_draft_says_published(self, cause: Exception) -> None:
        client = _mock_client(load_note_response("note_detail_draft_true_draft.json"))

        with pytest.raises(NoteAPIError) as exc_info:
            await _publish_existing(client, AsyncMock(side_effect=cause))

        error = exc_info.value
        assert f"記事（{_RECORDED_KEY}）の公開は済んでいます" in error.message
        assert f"note_get_article({_RECORDED_KEY!r})" in error.message
        assert error.details["article_key"] == _RECORDED_KEY
        assert error.__cause__ is cause
