"""Unit tests for preview API functions.

Tests for:
- show_preview (browser-based preview via API token)
- get_preview_html (programmatic HTML fetch)"""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest

from note_mcp.api.client import DEFAULT_TIMEOUT
from note_mcp.api.preview import get_preview_access_token, get_preview_html
from note_mcp.models import ErrorCode, NoteAPIError, Session
from tests.api_patch import patch_api_client
from tests.tool_error import tool_error


@pytest.fixture
def mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        username="testuser",
        user_id="12345",
        cookies={"session": "test_cookie", "XSRF-TOKEN": "test_xsrf"},
        created_at=1700000000,
    )


class TestShowPreview:
    """Tests for show_preview function (browser-based preview)."""

    @pytest.mark.asyncio
    async def test_show_preview_gets_token_and_navigates(self, mock_session: Session) -> None:
        """show_preview should get token via API and navigate to preview URL."""
        from note_mcp.browser.preview import show_preview

        # Mock the API token fetch
        with (
            patch(
                "note_mcp.browser.preview.get_preview_access_token",
                new_callable=AsyncMock,
            ) as mock_get_token,
            patch("note_mcp.browser.preview.build_preview_url") as mock_build_url,
            patch("note_mcp.browser.preview.BrowserManager") as mock_browser_manager,
        ):
            mock_get_token.return_value = "a1b2c3d4e5f607081920304050600a0b"
            mock_build_url.return_value = (
                "https://note.com/preview/n1234567890ab?prev_access_key=a1b2c3d4e5f607081920304050600a0b"
            )

            # Mock browser page
            mock_page = AsyncMock()
            mock_page.context = MagicMock()
            mock_page.context.add_cookies = AsyncMock()

            mock_manager = MagicMock()
            mock_manager.get_page = AsyncMock(return_value=mock_page)
            mock_browser_manager.get_instance.return_value = mock_manager

            await show_preview(mock_session, "n1234567890ab")

            # Verify API token was fetched
            mock_get_token.assert_called_once_with(mock_session, "n1234567890ab")

            # Verify URL was built
            mock_build_url.assert_called_once_with("n1234567890ab", "a1b2c3d4e5f607081920304050600a0b")

            # Verify browser navigated to preview URL
            mock_page.goto.assert_called_once()
            call_args = mock_page.goto.call_args
            assert "preview" in call_args[0][0]

    @pytest.mark.asyncio
    async def test_show_preview_injects_cookies(self, mock_session: Session) -> None:
        """show_preview should inject session cookies into browser."""
        from note_mcp.browser.preview import show_preview

        with (
            patch(
                "note_mcp.browser.preview.get_preview_access_token",
                new_callable=AsyncMock,
            ) as mock_get_token,
            patch("note_mcp.browser.preview.build_preview_url") as mock_build_url,
            patch("note_mcp.browser.preview.BrowserManager") as mock_browser_manager,
        ):
            mock_get_token.return_value = "token123"
            mock_build_url.return_value = "https://note.com/preview/test"

            mock_page = AsyncMock()
            mock_page.context = MagicMock()
            mock_page.context.add_cookies = AsyncMock()

            mock_manager = MagicMock()
            mock_manager.get_page = AsyncMock(return_value=mock_page)
            mock_browser_manager.get_instance.return_value = mock_manager

            await show_preview(mock_session, "n1234567890ab")

            # Verify cookies were added
            mock_page.context.add_cookies.assert_called_once()
            cookies = mock_page.context.add_cookies.call_args[0][0]
            assert any(c["name"] == "session" for c in cookies)

    @pytest.mark.asyncio
    async def test_show_preview_propagates_api_errors(self, mock_session: Session) -> None:
        """show_preview should propagate API errors from token fetch."""
        from note_mcp.browser.preview import show_preview

        api_error = NoteAPIError(
            code=ErrorCode.ARTICLE_NOT_FOUND,
            message="Article not found",
            details={"status_code": 404},
        )

        with patch(
            "note_mcp.browser.preview.get_preview_access_token",
            new_callable=AsyncMock,
            side_effect=api_error,
        ):
            with pytest.raises(NoteAPIError) as exc_info:
                await show_preview(mock_session, "n_nonexistent")

            assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND


class TestGetPreviewHtml:
    """Tests for get_preview_html function (programmatic HTML fetch)."""

    @pytest.mark.asyncio
    async def test_get_preview_html_success(self, mock_session: Session) -> None:
        """get_preview_html should return HTML content."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body><h1>Test Article</h1></body></html>"

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
            ) as mock_get_token,
            patch("note_mcp.api.preview.build_preview_url") as mock_build_url,
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            mock_get_token.return_value = "token123"
            mock_build_url.return_value = "https://note.com/preview/test?prev_access_key=token123"

            # Mock httpx2 response
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = mock_html
            mock_response.is_success = True

            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            assert html == mock_html
            mock_get_token.assert_called_once_with(mock_session, "n1234567890ab")

    @pytest.mark.asyncio
    async def test_page_fetch_uses_the_timeout_and_user_agent_of_the_api_client(self, mock_session: Session) -> None:
        """The preview page is waited for as long as note.com's API (Issue #474)."""
        requests: dict[str, httpx2.Request] = {}

        async def send(_client: httpx2.AsyncClient, request: httpx2.Request, **_kwargs: object) -> httpx2.Response:
            requests[request.method] = request
            body = {"data": {"preview_access_token": "a1b2c3d4e5f607081920304050600a0b"}}
            return httpx2.Response(200, json=body, request=request)

        with patch.object(httpx2.AsyncClient, "send", send):
            await get_preview_html(mock_session, "n1234567890ab")

        expected = httpx2.Timeout(DEFAULT_TIMEOUT).as_dict()
        assert {method: request.extensions["timeout"] for method, request in requests.items()} == {
            "POST": expected,
            "GET": expected,
        }
        assert requests["GET"].headers["User-Agent"] == requests["POST"].headers["User-Agent"]

    @pytest.mark.asyncio
    async def test_get_preview_html_propagates_token_errors(self, mock_session: Session) -> None:
        """get_preview_html should propagate token fetch errors."""
        from note_mcp.api.preview import get_preview_html

        api_error = NoteAPIError(
            code=ErrorCode.NOT_AUTHENTICATED,
            message="Not authenticated",
            details={"status_code": 401},
        )

        with patch(
            "note_mcp.api.preview.get_preview_access_token",
            new_callable=AsyncMock,
            side_effect=api_error,
        ):
            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            assert exc_info.value.code == ErrorCode.NOT_AUTHENTICATED

    @pytest.mark.asyncio
    async def test_get_preview_html_handles_http_errors(self, mock_session: Session) -> None:
        """get_preview_html should raise error on HTTP failure."""
        from note_mcp.api.preview import get_preview_html

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
            ) as mock_get_token,
            patch("note_mcp.api.preview.build_preview_url") as mock_build_url,
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            mock_get_token.return_value = "token123"
            mock_build_url.return_value = "https://note.com/preview/test"

            # Mock 403 response
            mock_response = MagicMock()
            mock_response.status_code = 403
            mock_response.is_success = False

            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            assert exc_info.value.code == ErrorCode.API_ERROR


class TestGetPreviewHtmlRetry:
    """Tests for get_preview_html retry functionality on token expiration."""

    @pytest.mark.asyncio
    async def test_retry_on_401_fetches_new_token(self, mock_session: Session) -> None:
        """get_preview_html should retry with new token on 401 response."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body>Success</body></html>"
        call_count = {"token": 0, "get": 0}

        async def mock_get_token(session: Session, article_key: str) -> str:
            call_count["token"] += 1
            return f"token_{call_count['token']}"

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                side_effect=mock_get_token,
            ),
            patch("note_mcp.api.preview.build_preview_url") as mock_build_url,
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            mock_build_url.side_effect = lambda key, token: f"https://note.com/preview/{key}?prev_access_key={token}"

            # First call returns 401 (token expired), second call succeeds
            mock_response_401 = MagicMock()
            mock_response_401.status_code = 401
            mock_response_401.is_success = False

            mock_response_200 = MagicMock()
            mock_response_200.status_code = 200
            mock_response_200.text = mock_html
            mock_response_200.is_success = True

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                if call_count["get"] == 1:
                    return mock_response_401
                return mock_response_200

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            # Verify retry happened
            assert call_count["token"] == 2, "Should have fetched token twice"
            assert call_count["get"] == 2, "Should have made two HTTP requests"
            assert html == mock_html

    @pytest.mark.asyncio
    async def test_retry_on_403_fetches_new_token(self, mock_session: Session) -> None:
        """get_preview_html should retry with new token on 403 response."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body>Success</body></html>"
        call_count = {"token": 0, "get": 0}

        async def mock_get_token(session: Session, article_key: str) -> str:
            call_count["token"] += 1
            return f"token_{call_count['token']}"

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                side_effect=mock_get_token,
            ),
            patch("note_mcp.api.preview.build_preview_url") as mock_build_url,
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            mock_build_url.side_effect = lambda key, token: f"https://note.com/preview/{key}?prev_access_key={token}"

            # First call returns 403, second call succeeds
            mock_response_403 = MagicMock()
            mock_response_403.status_code = 403
            mock_response_403.is_success = False

            mock_response_200 = MagicMock()
            mock_response_200.status_code = 200
            mock_response_200.text = mock_html
            mock_response_200.is_success = True

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                if call_count["get"] == 1:
                    return mock_response_403
                return mock_response_200

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            # Verify retry happened
            assert call_count["token"] == 2, "Should have fetched token twice"
            assert html == mock_html

    @pytest.mark.asyncio
    async def test_no_retry_on_other_errors(self, mock_session: Session) -> None:
        """get_preview_html should not retry on non-auth errors (e.g., 500)."""
        from note_mcp.api.preview import get_preview_html

        call_count = {"token": 0}

        async def mock_get_token(session: Session, article_key: str) -> str:
            call_count["token"] += 1
            return "token123"

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                side_effect=mock_get_token,
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            mock_response_500 = MagicMock()
            mock_response_500.status_code = 500
            mock_response_500.is_success = False

            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response_500
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            # Should only try once for non-auth errors
            assert call_count["token"] == 1, "Should have fetched token only once"
            assert exc_info.value.code == ErrorCode.API_ERROR

    @pytest.mark.asyncio
    async def test_raises_after_retry_fails(self, mock_session: Session) -> None:
        """get_preview_html should raise error if retry also fails."""
        from note_mcp.api.preview import get_preview_html

        call_count = {"token": 0}

        async def mock_get_token(session: Session, article_key: str) -> str:
            call_count["token"] += 1
            return f"token_{call_count['token']}"

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                side_effect=mock_get_token,
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
        ):
            # Both attempts return 401
            mock_response_401 = MagicMock()
            mock_response_401.status_code = 401
            mock_response_401.is_success = False

            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response_401
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            # Should have retried once
            assert call_count["token"] == 2, "Should have fetched token twice"
            assert exc_info.value.code == ErrorCode.NOT_AUTHENTICATED


class TestGetPreviewHtmlTransientErrorRetry:
    """Tests for get_preview_html retry functionality on transient server errors (502/503/504)."""

    @pytest.mark.asyncio
    async def test_retry_on_503_with_backoff(self, mock_session: Session) -> None:
        """get_preview_html should retry with backoff on 503 response."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body>Success</body></html>"
        call_count = {"get": 0}
        sleep_calls: list[float] = []

        async def mock_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", side_effect=mock_sleep),
        ):
            # First call returns 503, second call succeeds
            mock_response_503 = MagicMock()
            mock_response_503.status_code = 503
            mock_response_503.is_success = False
            mock_response_503.text = "Service Unavailable"

            mock_response_200 = MagicMock()
            mock_response_200.status_code = 200
            mock_response_200.text = mock_html
            mock_response_200.is_success = True

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                if call_count["get"] == 1:
                    return mock_response_503
                return mock_response_200

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            assert call_count["get"] == 2, "Should have made two HTTP requests"
            assert html == mock_html
            assert len(sleep_calls) == 1, "Should have slept once"
            assert sleep_calls[0] == 0.5, "First retry should wait 0.5 seconds"

    @pytest.mark.asyncio
    async def test_retry_on_502_with_backoff(self, mock_session: Session) -> None:
        """get_preview_html should retry with backoff on 502 response."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body>Success</body></html>"
        call_count = {"get": 0}

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", new_callable=AsyncMock),
        ):
            mock_response_502 = MagicMock()
            mock_response_502.status_code = 502
            mock_response_502.is_success = False
            mock_response_502.text = "Bad Gateway"

            mock_response_200 = MagicMock()
            mock_response_200.status_code = 200
            mock_response_200.text = mock_html
            mock_response_200.is_success = True

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                if call_count["get"] == 1:
                    return mock_response_502
                return mock_response_200

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            assert call_count["get"] == 2
            assert html == mock_html

    @pytest.mark.asyncio
    async def test_retry_on_504_with_backoff(self, mock_session: Session) -> None:
        """get_preview_html should retry with backoff on 504 response."""
        from note_mcp.api.preview import get_preview_html

        mock_html = "<html><body>Success</body></html>"
        call_count = {"get": 0}

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", new_callable=AsyncMock),
        ):
            mock_response_504 = MagicMock()
            mock_response_504.status_code = 504
            mock_response_504.is_success = False
            mock_response_504.text = "Gateway Timeout"

            mock_response_200 = MagicMock()
            mock_response_200.status_code = 200
            mock_response_200.text = mock_html
            mock_response_200.is_success = True

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                if call_count["get"] == 1:
                    return mock_response_504
                return mock_response_200

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            html = await get_preview_html(mock_session, "n1234567890ab")

            assert call_count["get"] == 2
            assert html == mock_html

    @pytest.mark.asyncio
    async def test_max_retries_exceeded_on_503(self, mock_session: Session) -> None:
        """get_preview_html should fail after max retries on persistent 503."""
        from note_mcp.api.preview import get_preview_html

        call_count = {"get": 0}

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", new_callable=AsyncMock),
        ):
            mock_response_503 = MagicMock()
            mock_response_503.status_code = 503
            mock_response_503.is_success = False
            mock_response_503.text = "Service Unavailable"

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                return mock_response_503

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            # Initial + 3 retries = 4 total attempts
            assert call_count["get"] == 4, "Should have made 4 HTTP requests (initial + 3 retries)"
            assert exc_info.value.code == ErrorCode.API_ERROR

    @pytest.mark.asyncio
    async def test_exponential_backoff_timing(self, mock_session: Session) -> None:
        """get_preview_html should use exponential backoff for retries."""
        from note_mcp.api.preview import get_preview_html

        call_count = {"get": 0}
        sleep_calls: list[float] = []

        async def mock_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", side_effect=mock_sleep),
        ):
            mock_response_503 = MagicMock()
            mock_response_503.status_code = 503
            mock_response_503.is_success = False
            mock_response_503.text = "Service Unavailable"

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                return mock_response_503

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError):
                await get_preview_html(mock_session, "n1234567890ab")

            # Verify exponential backoff timing
            assert len(sleep_calls) == 3, "Should have slept 3 times"
            assert sleep_calls[0] == 0.5, "First retry: 0.5 seconds"
            assert sleep_calls[1] == 1.0, "Second retry: 1.0 seconds"
            assert sleep_calls[2] == 2.0, "Third retry: 2.0 seconds"

    @pytest.mark.asyncio
    async def test_no_retry_on_500_error(self, mock_session: Session) -> None:
        """get_preview_html should not retry on 500 Internal Server Error."""
        from note_mcp.api.preview import get_preview_html

        call_count = {"get": 0}

        with (
            patch(
                "note_mcp.api.preview.get_preview_access_token",
                new_callable=AsyncMock,
                return_value="token123",
            ),
            patch("note_mcp.api.preview.build_preview_url", return_value="https://note.com/preview/test"),
            patch("httpx2.AsyncClient") as mock_client_class,
            patch("note_mcp.api.preview.asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
        ):
            mock_response_500 = MagicMock()
            mock_response_500.status_code = 500
            mock_response_500.is_success = False
            mock_response_500.text = "Internal Server Error"

            mock_client = AsyncMock()

            def mock_get(*args: object, **kwargs: object) -> MagicMock:
                call_count["get"] += 1
                return mock_response_500

            mock_client.get.side_effect = mock_get
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_html(mock_session, "n1234567890ab")

            # Should only try once for 500 error
            assert call_count["get"] == 1, "Should have made only 1 HTTP request"
            assert exc_info.value.code == ErrorCode.API_ERROR
            mock_sleep.assert_not_called()


class TestNoteGetPreviewHtmlTool:
    """Tests for note_get_preview_html MCP tool."""

    @pytest.mark.asyncio
    async def test_tool_returns_html_on_success(self, mock_session: Session) -> None:
        """Tool should return HTML on successful fetch."""
        from note_mcp.server import note_get_preview_html

        mock_html = "<html><body>Test</body></html>"

        with (
            patch(
                "note_mcp.decorators._session_manager.load",
                return_value=mock_session,
            ),
            patch(
                "note_mcp.server.get_preview_html",
                new_callable=AsyncMock,
                return_value=mock_html,
            ),
        ):
            result = await note_get_preview_html("n1234567890ab")
            assert result == mock_html

    @pytest.mark.asyncio
    async def test_tool_returns_error_on_no_session(self) -> None:
        """Tool should return error message when not logged in."""
        from note_mcp.server import note_get_preview_html

        with patch("note_mcp.decorators._session_manager.load", return_value=None):
            result = await tool_error(note_get_preview_html("n1234567890ab"))
            assert "ログイン" in result

    @pytest.mark.asyncio
    async def test_tool_returns_error_on_expired_session(self) -> None:
        """Tool should return error message when session is expired."""
        from note_mcp.server import note_get_preview_html

        expired_session = Session(
            username="testuser",
            user_id="12345",
            cookies={"session": "test"},
            created_at=1700000000,
            expires_at=1,  # Expired
        )

        with patch(
            "note_mcp.decorators._session_manager.load",
            return_value=expired_session,
        ):
            result = await tool_error(note_get_preview_html("n1234567890ab"))
            assert "ログイン" in result or "セッション" in result

    @pytest.mark.asyncio
    async def test_tool_returns_error_message_on_api_error(self, mock_session: Session) -> None:
        """Tool should return error message on API failure."""
        from note_mcp.server import note_get_preview_html

        api_error = NoteAPIError(
            code=ErrorCode.ARTICLE_NOT_FOUND,
            message="記事が見つかりませんでした",
        )

        with (
            patch(
                "note_mcp.decorators._session_manager.load",
                return_value=mock_session,
            ),
            patch(
                "note_mcp.server.get_preview_html",
                new_callable=AsyncMock,
                side_effect=api_error,
            ),
        ):
            result = await tool_error(note_get_preview_html("n1234567890ab"))
            assert "エラー" in result


class TestGetPreviewAccessToken:
    """Tests for get_preview_access_token function."""

    @pytest.fixture
    def mock_session(self) -> Session:
        """Create a mock session for testing."""
        return Session(
            username="testuser",
            user_id="12345",
            cookies={"session": "test_cookie", "XSRF-TOKEN": "test_xsrf"},
            created_at=1700000000,
        )

    @pytest.mark.asyncio
    async def test_get_preview_access_token_success(self, mock_session: Session) -> None:
        """Normal case: successfully get preview_access_token."""
        from note_mcp.api.preview import get_preview_access_token

        mock_response = {"data": {"preview_access_token": "a1b2c3d4e5f607081920304050600a0b"}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            token = await get_preview_access_token(mock_session, "n1234567890ab")

            assert token == "a1b2c3d4e5f607081920304050600a0b"
            mock_client.post.assert_called_once_with(
                "/v2/notes/n1234567890ab/access_tokens",
                json={"key": "n1234567890ab"},
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("article_key", ["12345678", "", "n123/../../x", "n123?a=1"])
    async def test_wrong_article_key_sends_nothing(self, mock_session: Session, article_key: str) -> None:
        """The key goes into the URL, so it is checked as for the other endpoints (Issue #474)."""
        with patch_api_client() as mock_client_class, pytest.raises(NoteAPIError) as exc_info:
            await get_preview_access_token(mock_session, article_key)

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        mock_client_class.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_preview_access_token_returns_32_char_hex(self, mock_session: Session) -> None:
        """preview_access_token should be 32-character hex string."""
        from note_mcp.api.preview import get_preview_access_token

        # Made-up value in the format of the API's token
        hex_token = "0123456789abcdef0123456789abcdef"
        mock_response = {"data": {"preview_access_token": hex_token}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            token = await get_preview_access_token(mock_session, "n1234567890ab")

            # Verify token format
            assert len(token) == 32
            assert all(c in "0123456789abcdef" for c in token)

    @pytest.mark.asyncio
    async def test_get_preview_access_token_raises_on_empty_response(self, mock_session: Session) -> None:
        """Should raise NoteAPIError when token is missing from response."""
        from note_mcp.api.preview import get_preview_access_token

        mock_response: dict[str, dict[str, str]] = {"data": {}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_access_token(mock_session, "n1234567890ab")

            assert exc_info.value.code == ErrorCode.API_ERROR

    @pytest.mark.asyncio
    async def test_get_preview_access_token_propagates_api_errors(self, mock_session: Session) -> None:
        """Should propagate NoteAPIError from API client (e.g., 401, 404)."""
        from note_mcp.api.preview import get_preview_access_token

        api_error = NoteAPIError(
            code=ErrorCode.NOT_AUTHENTICATED,
            message="Unauthorized",
            details={"status_code": 401},
        )

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post.side_effect = api_error
            mock_client.__aenter__.return_value = mock_client
            mock_client.__aexit__.return_value = None
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await get_preview_access_token(mock_session, "n1234567890ab")

            # Verify the original API error is propagated, not wrapped
            assert exc_info.value.code == ErrorCode.NOT_AUTHENTICATED
            assert exc_info.value.message == "Unauthorized"


class TestBuildPreviewUrl:
    """Tests for build_preview_url function."""

    def test_build_preview_url_format(self) -> None:
        """Preview URL should be constructed in correct format."""
        from note_mcp.api.preview import build_preview_url

        url = build_preview_url(
            article_key="n1234567890ab",
            preview_access_token="0123456789abcdef0123456789abcdef",
        )

        expected = "https://note.com/preview/n1234567890ab?prev_access_key=0123456789abcdef0123456789abcdef"
        assert url == expected

    def test_build_preview_url_with_different_key(self) -> None:
        """URL should contain the provided article key."""
        from note_mcp.api.preview import build_preview_url

        url = build_preview_url(
            article_key="n83ec3518a2d0",
            preview_access_token="abcdef1234567890abcdef1234567890",
        )

        assert "n83ec3518a2d0" in url
        assert "prev_access_key=abcdef1234567890abcdef1234567890" in url
