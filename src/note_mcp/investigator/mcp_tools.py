"""Investigator MCP tools for AI-driven API investigation.

Provides MCP tools for browser automation and HTTP traffic analysis.
These tools enable AI agents to investigate note.com's API behavior
through direct browser interaction and traffic capture.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated

from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

if TYPE_CHECKING:
    from fastmcp import FastMCP

from note_mcp.investigator.core import CaptureSession, CaptureSessionManager


async def _active_session() -> CaptureSession:
    """Return the active capture session.

    Returns:
        The session.

    Raises:
        RuntimeError: If no session is active. The tools raise its message as
            ToolError("Error: ..."), as for the session's own RuntimeErrors.
    """
    session = await CaptureSessionManager.get_active_session()
    if session is None:
        raise RuntimeError("No active capture session. Start one first.")
    return session


def register_investigator_tools(mcp: FastMCP) -> None:
    """Register investigator MCP tools with the server.

    Every failure is a result with isError true. The ones a tool words itself are
    raised as ToolError("Error: ..."), whose message the client gets as it is;
    other exceptions propagate, and fastmcp puts its own words before the message
    ("Error calling tool '<name>': <message>").

    Args:
        mcp: FastMCP server instance to register tools with
    """

    @mcp.tool()
    async def investigator_start_capture(
        domain: Annotated[str, "キャプチャ対象ドメイン（例: api.note.com）"],
        port: Annotated[int, "プロキシポート"] = 8080,
    ) -> str:
        """キャプチャセッションを開始します。

        ブラウザとプロキシを起動し、指定ドメインのHTTPトラフィックを
        キャプチャ可能な状態にします。同じドメインとポートのセッションが動いていれば、
        それをそのまま使います。ドメインかポートが違うとき、またはブラウザかプロキシが
        終わっているときはエラーを返すので、investigator_stop_capture で止めてから
        開始してください。
        """
        try:
            await CaptureSessionManager.get_or_create(domain, port)
        except RuntimeError as e:
            raise ToolError(f"Error: Failed to start capture session: {e}") from e
        return f"Capture session started for domain: {domain}, port: {port}"

    @mcp.tool()
    async def investigator_stop_capture() -> str:
        """キャプチャセッションを停止します。

        ブラウザとプロキシを終了します。記録はキャプチャ中に .flow ファイルへ
        書き込まれており、停止後も残ります。停止後はトラフィックの取得・分析・
        書き出しのツールが使えなくなります。
        """
        await CaptureSessionManager.close()
        return "Capture session stopped"

    @mcp.tool()
    async def investigator_get_status() -> str:
        """現在のキャプチャセッション状態を取得します。

        セッションがアクティブか、キャプチャ中のドメイン等の情報を返します。
        """
        status = CaptureSessionManager.get_status()
        return json.dumps(status, ensure_ascii=False, indent=2)

    @mcp.tool()
    async def investigator_navigate(
        url: Annotated[str, "移動先URL"],
    ) -> str:
        """指定URLに移動します。

        ブラウザを指定URLに移動させ、ページタイトルを返します。
        トラフィックは自動的にキャプチャされます。
        """
        try:
            session = await _active_session()
            return await session.navigate(url)
        except PlaywrightTimeoutError as e:
            raise ToolError(f"Error: Navigation to {url} timed out.") from e
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_click(
        selector: Annotated[str, "CSSセレクタ"],
    ) -> str:
        """セレクタで指定した要素をクリックします。

        CSSセレクタを使用してページ上の要素を特定し、クリックします。
        クリックにより発生するHTTPリクエストはキャプチャされます。
        """
        try:
            session = await _active_session()
            return await session.click(selector)
        except PlaywrightTimeoutError as e:
            raise ToolError(f"Error: Click on '{selector}' timed out.") from e
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_type(
        selector: Annotated[str, "CSSセレクタ"],
        text: Annotated[str, "入力テキスト"],
    ) -> str:
        """指定要素にテキストを入力します。

        CSSセレクタで特定した入力要素にテキストを丸ごと流し込みます（Playwright の fill）。
        題の textarea などに使えます。キーごとの入力が要る場面（ProseMirror のエディタなど）では
        investigator_type_keys を使ってください。
        """
        try:
            session = await _active_session()
            return await session.type_text(selector, text)
        except PlaywrightTimeoutError as e:
            raise ToolError(f"Error: Typing into '{selector}' timed out.") from e
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    # keyboard.press and keyboard.type take no timeout, so no PlaywrightTimeoutError is caught
    # below; an unknown key raises playwright.async_api.Error, which propagates as a tool error
    @mcp.tool()
    async def investigator_press_key(
        key: Annotated[str, "キー（Playwright の書き方。例: Enter, Shift+Enter, Backspace）"],
    ) -> str:
        """今フォーカスがある要素でキーを押します。

        キーの書き方は Playwright の keyboard.press に従います。
        押したことで発生するHTTPリクエストはキャプチャされます。
        """
        try:
            session = await _active_session()
            return await session.press_key(key)
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_type_keys(
        text: Annotated[str, "入力テキスト"],
    ) -> str:
        """今フォーカスがある要素へ、テキストをキーで1文字ずつ入力します。

        Playwright の keyboard.type を使います。ProseMirror のエディタのように
        キーごとの入力が要る要素に使います。先に investigator_click で要素にフォーカスを
        移してください。
        """
        try:
            session = await _active_session()
            return await session.type_keys(text)
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_screenshot() -> Image:
        """現在のページのスクリーンショットを取得します。

        表示中の範囲だけを撮り、PNG の画像で返します。
        スクロールしないと見えない部分は含みません。
        """
        try:
            session = await _active_session()
            return Image(data=await session.screenshot(), format="png")
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_get_page_content() -> str:
        """現在のページのHTMLを取得します。

        ページの完全なHTMLソースを返します。
        """
        try:
            session = await _active_session()
            return await session.get_page_content()
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_get_traffic(
        pattern: Annotated[str | None, "URLパターンでフィルタ（正規表現）"] = None,
    ) -> str:
        """キャプチャしたトラフィック一覧を取得します。

        これまでにキャプチャしたHTTPリクエストの一覧をJSON形式で返します。
        パターンを指定すると、URLが一致するリクエストのみ返します。
        """
        try:
            session = await _active_session()
            traffic = session.get_traffic(pattern)
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e
        return json.dumps(traffic, ensure_ascii=False, indent=2)

    @mcp.tool()
    async def investigator_analyze(
        pattern: Annotated[str, "URLパターン（正規表現）"],
        method: Annotated[str | None, "HTTPメソッドでフィルタ"] = None,
    ) -> str:
        """特定パターンのトラフィックを詳細分析します。

        指定したURLパターンに一致するリクエストを集計・分析し、
        レポート形式で返します。
        """
        try:
            session = await _active_session()
            return session.analyze_traffic(pattern, method)
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e

    @mcp.tool()
    async def investigator_export(
        output_path: Annotated[str, "出力ファイルパス"],
    ) -> str:
        """キャプチャデータをJSONファイルにエクスポートします。

        これまでにキャプチャした全トラフィックの method・url・status を、
        自分だけが読み書きできる（権限 600 の）JSONファイルに保存します。
        """
        try:
            session = await _active_session()
            return session.export_traffic(output_path)
        except OSError as e:
            raise ToolError(f"Error: Failed to write file: {e}") from e
        except RuntimeError as e:
            raise ToolError(f"Error: {e}") from e
