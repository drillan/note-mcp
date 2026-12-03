"""Browser-based article preview using API access token.

Provides functionality to show article preview in browser via API.
This approach is faster and more stable than the editor-based approach.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx2
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from note_mcp.api.preview import build_preview_url, get_preview_access_token
from note_mcp.browser.manager import BrowserManager
from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.urls import url_without_query, without_url_queries

if TYPE_CHECKING:
    from playwright.async_api import Response

    from note_mcp.models import Session


async def show_preview(
    session: Session,
    article_key: str,
) -> None:
    """Show article preview in browser via API.

    Gets preview access token via API and navigates directly
    to preview URL. Faster and more stable than editor-based approach.

    Args:
        session: Authenticated session with username
        article_key: Article key (e.g., "n1234567890ab")

    Raises:
        NoteAPIError: If token fetch fails, or the preview page answers with an HTTP error
            (NOT_AUTHENTICATED for 401, otherwise API_ERROR)
        RuntimeError: If browser navigation fails. The message holds the URL without its
            query, which is the preview token.
    """
    # Get preview access token via API
    access_token = await get_preview_access_token(session, article_key)

    # Build preview URL
    preview_url = build_preview_url(article_key, access_token)

    # Get browser page
    manager = BrowserManager.get_instance()
    page = await manager.get_page()

    # Inject session cookies into browser context
    playwright_cookies: list[dict[str, Any]] = []
    for name, value in session.cookies.items():
        playwright_cookies.append(
            {
                "name": name,
                "value": value,
                "domain": ".note.com",
                "path": "/",
            }
        )
    await page.context.add_cookies(playwright_cookies)  # type: ignore[arg-type]

    # Navigate directly to preview URL (no editor involved)
    failure: str | None = None
    response: Response | None = None
    try:
        response = await page.goto(preview_url, wait_until="domcontentloaded")
        if response is not None and response.ok:
            await page.wait_for_load_state("networkidle")
    except PlaywrightTimeoutError:
        failure = f"Preview page load timed out: {url_without_query(preview_url)}"
    except PlaywrightError as e:
        failure = f"Browser navigation failed: {without_url_queries(str(e))}"
    if failure is not None:
        # Not raised from Playwright's error: it quotes the URL with the preview token, and the log shows the chain
        raise RuntimeError(failure)

    if response is None:
        raise RuntimeError(f"Browser navigation got no response: {url_without_query(preview_url)}")
    if not response.ok:
        raise NoteAPIError(
            code=ErrorCode.NOT_AUTHENTICATED if response.status == httpx2.codes.UNAUTHORIZED else ErrorCode.API_ERROR,
            message=f"プレビューのページを表示できませんでした（HTTP {response.status}）。記事キー: {article_key}",
            details={"article_key": article_key, "status_code": response.status},
        )
