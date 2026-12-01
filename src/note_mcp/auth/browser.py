"""Browser-based login flow for note.com.

Uses Playwright to open a browser for manual user login,
then extracts session cookies for API authentication.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit

import httpx2
from playwright.async_api import TimeoutError as PlaywrightTimeout

from note_mcp.api.responses import CurrentUser, CurrentUserResponse, extract_note_error, parse_response
from note_mcp.auth.session import SessionManager
from note_mcp.browser.manager import BrowserManager
from note_mcp.models import ErrorCode, LoginError, NoteAPIError, Session
from note_mcp.utils.cleanup import close_all

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)

# note.com URLs
NOTE_LOGIN_URL = "https://note.com/login"
NOTE_HOME_URL = "https://note.com/"
NOTE_ACCOUNT_SETTINGS_URL = "https://note.com/settings/account"
NOTE_CURRENT_USER_URL = "https://note.com/api/v1/current_user"
_OP_CURRENT_USER = "ユーザー情報の取得"

# Required cookie names (note_gql_auth_token is optional, set on-demand by note.com)
REQUIRED_COOKIES = ["_note_session_v5"]
XSRF_COOKIE = "XSRF-TOKEN"
OPTIONAL_COOKIES = ["note_gql_auth_token", XSRF_COOKIE]

# Default timeout for login (5 minutes)
DEFAULT_LOGIN_TIMEOUT = 300

# Login form selectors
LOGIN_EMAIL_SELECTOR = 'input[name="email"]'
LOGIN_PASSWORD_SELECTOR = 'input[name="password"]'
LOGIN_SUBMIT_SELECTOR = 'button[type="submit"]'

# Obstacle detection selectors
RECAPTCHA_SELECTOR = '[class*="recaptcha"], iframe[src*="recaptcha"]'
TWO_FACTOR_SELECTOR = '[data-testid="two-factor"], input[name="otp"], input[placeholder*="認証コード"]'

# Timeout constants (in milliseconds)
EMAIL_INPUT_TIMEOUT_MS = 10000
NETWORK_IDLE_TIMEOUT_MS = 15000
REDIRECT_TIMEOUT_MS = 15000


def _url_for_log(url: str) -> str:
    """Drop the query and fragment, which may carry values from the login (an OAuth code)."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def extract_session_cookies(cookies: list[dict[str, Any]]) -> dict[str, str]:
    """Extract required session cookies from browser cookies.

    Args:
        cookies: List of cookie dictionaries from Playwright

    Returns:
        Dictionary with required and optional cookie name-value pairs

    Raises:
        ValueError: If required cookies are missing
    """
    result: dict[str, str] = {}

    all_cookies = REQUIRED_COOKIES + OPTIONAL_COOKIES
    for cookie in cookies:
        # Playwright always sets name and value; a missing one is an error, not an empty session
        name = cookie["name"]
        if name in all_cookies:
            result[name] = cookie["value"]

    # Validate required cookies only
    for required_cookie in REQUIRED_COOKIES:
        if required_cookie not in result:
            raise ValueError(f"Missing required cookie: {required_cookie}")

    return result


async def get_current_user(cookies: dict[str, str], xsrf_token: str | None = None) -> CurrentUser:
    """Get the logged-in user from GET /api/v1/current_user.

    The only source of the user. The statistics and v2 "self" endpoints used
    before no longer return it (measured 2026-11-30), and v2/current_user also
    returns the e-mail address.

    Args:
        cookies: Session cookies for authentication
        xsrf_token: XSRF token, sent as X-XSRF-TOKEN only when given; a real login
            has none (see login_with_browser)

    Returns:
        The user's numeric id and urlname

    Raises:
        NoteAPIError: If the request fails or the response lacks id or urlname
    """
    headers: dict[str, str] = {
        "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
        "Accept": "application/json",
    }
    if xsrf_token:
        headers["X-XSRF-TOKEN"] = xsrf_token

    async with httpx2.AsyncClient() as client:
        response = await client.get(NOTE_CURRENT_USER_URL, headers=headers)

    try:
        body: object = response.json()
    except ValueError as e:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"{_OP_CURRENT_USER}の応答が JSON ではありません（HTTP {response.status_code}）",
            details={"status_code": response.status_code},
        ) from e

    if not response.is_success:
        note_error = extract_note_error(body)
        suffix = f": {note_error}" if note_error else ""
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"{_OP_CURRENT_USER}に失敗しました（HTTP {response.status_code}）{suffix}",
            details={"status_code": response.status_code, "response": body},
        )

    return parse_response(CurrentUserResponse, body, _OP_CURRENT_USER).data


async def _check_login_obstacles(page: Page) -> None:
    """ログイン障害（reCAPTCHA/2FA）を検出する。

    Args:
        page: Playwrightページオブジェクト

    Raises:
        LoginError: 障害検出時
    """
    # reCAPTCHA検出
    recaptcha = page.locator(RECAPTCHA_SELECTOR)
    if await recaptcha.count() > 0:
        raise LoginError(
            code="RECAPTCHA_DETECTED",
            message="reCAPTCHAが検出されました",
            resolution="手動でログインしセッションを保存してください",
        )

    # 2FA検出
    two_factor = page.locator(TWO_FACTOR_SELECTOR)
    if await two_factor.count() > 0:
        raise LoginError(
            code="TWO_FACTOR_REQUIRED",
            message="二段階認証が要求されています",
            resolution="手動でログインしセッションを保存してください",
        )

    # ログインエラー検出（認証情報エラー）
    error_message = page.locator('[class*="error"], [class*="alert"]')
    if await error_message.count() > 0:
        error_text = await error_message.first.text_content()
        if error_text and ("パスワード" in error_text or "メールアドレス" in error_text):
            raise LoginError(
                code="INVALID_CREDENTIALS",
                message="認証情報が無効です",
                resolution="ユーザー名とパスワードを確認してください",
            )


async def _perform_auto_login(page: Page, username: str, password: str) -> None:
    """自動ログインを実行する。

    reCAPTCHAや2FAが検出された場合はLoginErrorを送出する。

    Args:
        page: Playwrightページオブジェクト
        username: ログインユーザー名（メールアドレス）
        password: ログインパスワード

    Raises:
        LoginError: reCAPTCHA/2FA検出時、認証失敗時
    """
    # ユーザー名入力
    email_input = page.locator(LOGIN_EMAIL_SELECTOR)
    try:
        await email_input.wait_for(state="visible", timeout=EMAIL_INPUT_TIMEOUT_MS)
    except PlaywrightTimeout as e:
        raise LoginError(
            code="FORM_NOT_FOUND",
            message="ログインフォームが見つかりません",
            resolution="note.comのログインページが正しく読み込まれていることを確認してください",
        ) from e
    await email_input.fill(username)

    # パスワード入力
    password_input = page.locator(LOGIN_PASSWORD_SELECTOR)
    await password_input.fill(password)

    # ログインボタンクリック
    submit_button = page.locator(LOGIN_SUBMIT_SELECTOR)
    await submit_button.click()

    # ログイン結果を待機
    await page.wait_for_load_state("networkidle", timeout=NETWORK_IDLE_TIMEOUT_MS)

    # 障害検出
    await _check_login_obstacles(page)


async def login_with_browser(
    timeout: int = DEFAULT_LOGIN_TIMEOUT,
    credentials: tuple[str, str] | None = None,
) -> Session:
    """Open browser for login and extract session.

    If credentials are provided, performs automatic login.
    If a saved session exists, injects cookies into browser to restore session.
    Otherwise, opens the note.com login page for manual login.

    Does not save the session. The caller saves it with SessionManager.save
    after checking it, as note_login does.

    Closes the browser when the login ends, whether it succeeds or fails, so the
    next preview launches its own browser in the mode NOTE_MCP_TEST_HEADLESS sets.

    Args:
        timeout: Maximum time to wait for login (seconds)
        credentials: Optional tuple of (username, password) for automatic login.
            If provided, attempts automatic login instead of waiting for manual input.

    Returns:
        Session object with cookies and user info

    Raises:
        TimeoutError: If login is not completed within timeout
        ValueError: If required cookies are not found
        LoginError: If automatic login encounters obstacles (reCAPTCHA, 2FA, invalid credentials)
        Exception: If closing the browser fails. After a failed login the login's
            exception is raised instead, with the close failure in its notes; after
            a successful login the close failure is raised and no session is returned.
    """
    manager = BrowserManager.get_instance()

    # Close existing browser to ensure fresh context
    logger.info("Closing existing browser...")
    await manager.close()

    # Closed on failure too: a headed window left open would also be reused by the next preview,
    # which then ignores NOTE_MCP_TEST_HEADLESS (Issue #343)
    try:
        session = await _login_in_new_browser(manager, timeout, credentials)
    except BaseException as login_error:
        logger.info("Closing login browser...")
        await close_all([("Closing the browser", manager.close)], error=login_error)
        raise
    logger.info("Closing login browser...")
    await manager.close()
    return session


async def _login_in_new_browser(
    manager: BrowserManager,
    timeout: int,
    credentials: tuple[str, str] | None,
) -> Session:
    """Log in through a headed page of a just-closed browser and extract the session.

    Args:
        manager: The browser manager, closed by the caller before and after
        timeout: Maximum time to wait for manual login (seconds)
        credentials: Optional (username, password) for automatic login

    Returns:
        Session object with cookies and user info

    Raises:
        TimeoutError: If login is not completed within timeout
        ValueError: If required cookies are not found
        LoginError: If automatic login encounters obstacles
    """
    # Get fresh page in headful mode (user needs to see browser for manual login)
    logger.info("Getting fresh page in headful mode...")
    page = await manager.get_page(headless=False)

    # Check for saved session and inject cookies if available
    session_manager = SessionManager()
    saved_session = session_manager.load()

    if saved_session and not saved_session.is_expired() and saved_session.cookies:
        logger.info("Found saved session, injecting cookies into browser...")
        # Convert saved cookies to Playwright format
        playwright_cookies: list[dict[str, Any]] = []
        for name, value in saved_session.cookies.items():
            playwright_cookies.append(
                {
                    "name": name,
                    "value": value,
                    "domain": ".note.com",
                    "path": "/",
                }
            )
        await page.context.add_cookies(playwright_cookies)  # type: ignore[arg-type]
        logger.info(f"Injected {len(playwright_cookies)} cookies")

        # Navigate to home page to check if session is valid
        logger.info(f"Navigating to {NOTE_HOME_URL} to verify session...")
        await page.goto(NOTE_HOME_URL, wait_until="domcontentloaded")
    else:
        logger.info("No saved session or session expired, navigating to login page...")
        # Navigate to login page
        await page.goto(NOTE_LOGIN_URL, wait_until="domcontentloaded")

    current_url = page.url
    logger.info("Current URL after navigation: %s", _url_for_log(current_url))

    # Define what a logged-in URL looks like
    def is_logged_in(url: str) -> bool:
        # Must be on note.com but NOT on login-related pages
        if not url.startswith(NOTE_HOME_URL):
            return False
        # Exclude login and auth pages
        login_paths = ["/login", "/signup", "/auth", "/oauth"]
        result = all(f"note.com{path}" not in url for path in login_paths)
        logger.debug("is_logged_in(%s) = %s", _url_for_log(url), result)
        return result

    # Check if already logged in (URL changed during navigation)
    if is_logged_in(current_url):
        logger.info("Already logged in, extracting cookies...")
    elif credentials:
        # Automatic login with provided credentials
        username, password = credentials
        # The username is the e-mail address; the urlname is logged once the login succeeds
        logger.info("Attempting automatic login")
        await _perform_auto_login(page, username, password)
        logger.info("Automatic login completed, verifying...")

        # Verify login succeeded by checking URL
        current_url = page.url
        if not is_logged_in(current_url):
            # Wait for redirect after login
            try:
                await page.wait_for_url(
                    is_logged_in,
                    timeout=REDIRECT_TIMEOUT_MS,
                )
                logger.info("Login redirect detected!")
            except PlaywrightTimeout as e:
                raise LoginError(
                    code="LOGIN_TIMEOUT",
                    message="ログイン後のリダイレクトがタイムアウトしました",
                    resolution="認証情報を確認するか、手動でログインしてください",
                ) from e
    else:
        # Wait for user to complete login (redirected away from login page)
        # This will block until user manually logs in via the browser
        logger.info("Waiting for user to complete login...")
        try:
            await page.wait_for_url(
                is_logged_in,
                timeout=timeout * 1000,  # Convert to milliseconds
            )
            logger.info("Login detected!")
        except PlaywrightTimeout as e:
            raise TimeoutError(f"Login not completed within {timeout} seconds") from e

    # Navigate to account settings page to ensure all cookies are set
    logger.info(f"Navigating to account settings to extract user info: {NOTE_ACCOUNT_SETTINGS_URL}")
    await page.goto(NOTE_ACCOUNT_SETTINGS_URL, wait_until="domcontentloaded")
    # Wait a bit for cookies to be set
    await asyncio.sleep(1)
    logger.info("Account settings URL: %s", _url_for_log(page.url))

    # Extract cookies from browser context
    logger.info("Extracting cookies from browser context...")
    final_cookies = await page.context.cookies()
    logger.info(f"Found {len(final_cookies)} cookies")

    # Log cookie names for debugging
    cookie_names = [c["name"] for c in final_cookies]
    logger.info(f"Cookie names: {cookie_names}")

    # Convert Cookie objects to dicts for extraction
    final_cookie_dicts: list[dict[str, Any]] = [{"name": c["name"], "value": c["value"]} for c in final_cookies]
    cookies = extract_session_cookies(final_cookie_dicts)

    # XSRF-TOKEN is one of OPTIONAL_COOKIES, and its absence is not an error: on the dev account
    # (2026-12-02) the browser had no XSRF-TOKEN cookie after logging in (two logins), and the 165
    # e2e tests, including creating, updating and deleting drafts, passed with a session without it.
    # Requiring it (Issue #349) made every login fail and was reverted (Issue #392).
    xsrf_token: str | None = None
    if XSRF_COOKIE in cookies:
        xsrf_token = cookies[XSRF_COOKIE]

    # Article 6: a single source for the user; a failure stops the login
    user = await get_current_user(cookies, xsrf_token=xsrf_token)
    user_id = str(user.id)
    username = user.urlname
    logger.info(f"User info from API: {username} (ID: {user_id})")

    # Not saved here: that would overwrite the stored session before the caller can check its owner (Issue #311)
    return Session(
        cookies=cookies,
        user_id=user_id,
        username=username,
        expires_at=None,  # No explicit expiry from cookies
        created_at=int(time.time()),
    )
