"""FastMCP server for note.com article management.

Provides MCP tools for creating, updating, and managing note.com articles.
Supports investigator mode for API investigation via INVESTIGATOR_MODE=1.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx2
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.lifespan import lifespan

from note_mcp import __version__
from note_mcp.api.articles import create_draft, get_article, update_article
from note_mcp.api.attachments import insert_attachment
from note_mcp.api.deletion import delete_all_drafts, delete_draft
from note_mcp.api.embeds import FAILED_EMBED_ADVICE
from note_mcp.api.images import insert_image_via_api, upload_body_image, upload_eyecatch_image
from note_mcp.api.listing import list_articles
from note_mcp.api.preview import get_preview_html
from note_mcp.api.publishing import publish_article
from note_mcp.auth.browser import login_with_browser, read_user
from note_mcp.auth.session import SessionManager
from note_mcp.browser.manager import BrowserManager
from note_mcp.browser.preview import show_preview
from note_mcp.decorators import handle_api_error, require_session
from note_mcp.investigator import CaptureSessionManager, register_investigator_tools
from note_mcp.investigator.core import require_file_session
from note_mcp.models import Article, ArticleInput, ArticleStatus, ErrorCode, NoteAPIError, Session, with_article_key
from note_mcp.utils.cleanup import CloseStep, close_all
from note_mcp.utils.file_parser import parse_markdown_file, replace_local_image_path


def exit_close_steps() -> list[CloseStep]:
    """The resources the server closes when it stops: the browser, then the capture session."""
    return [
        ("Closing the browser", BrowserManager.get_instance().close),
        # Not limited to INVESTIGATOR_MODE: close() does nothing without an active session
        ("Closing the capture session", CaptureSessionManager.close),
    ]


@lifespan
async def close_resources_on_exit(server: FastMCP[Any]) -> AsyncIterator[None]:
    """Close the browser and the investigator's capture session when the server stops.

    Runs on the server's own event loop, which created the Playwright objects;
    an atexit hook would run after that loop is closed (Issue #351). Without
    this, mitmdump would outlive the server and keep its port (Issue #364).

    Args:
        server: The FastMCP server being run.

    Yields:
        None, so the lifespan context is empty.

    Raises:
        Exception: The first close failure on a normal exit; later failures are
            attached to it as notes. When the server itself stops with an
            exception, that exception is raised with every close failure in its
            notes.
    """
    try:
        yield None
    except BaseException as server_error:
        await close_all(exit_close_steps(), error=server_error)
        raise
    await close_all(exit_close_steps())


# Create MCP server instance
mcp = FastMCP("note-mcp", version=__version__, lifespan=close_resources_on_exit)


# Session manager instance
_session_manager = SessionManager()

_FAILED_EMBED_HEADER = "⚠️ 埋め込みのキー取得に失敗しました（埋め込みが表示されない可能性があります）:"


def _failed_embed_lines(failed_urls: list[str], indent: str = "") -> list[str]:
    """Format embed URLs whose key could not be fetched (FR-007)."""
    if not failed_urls:
        return []
    return [
        f"{indent}{_FAILED_EMBED_HEADER}",
        *(f"{indent}  - {url}" for url in failed_urls),
        f"{indent}{FAILED_EMBED_ADVICE}",
    ]


# private and deleted are shown as note.com names them: what they mean for an article was not measured
_STATUS_LABELS = {
    ArticleStatus.DRAFT: "下書き",
    ArticleStatus.PUBLISHED: "公開済み",
    ArticleStatus.PRIVATE: ArticleStatus.PRIVATE.value,
    ArticleStatus.DELETED: ArticleStatus.DELETED.value,
}

_DRAFT_TAGS_REJECTED = (
    "下書きの作成・保存ではタグを付けられません（note.com が下書きにタグを保存しないため）。"
    "タグは note_publish_article の tags で付けてください。"
)
_DRAFT_TAGS_ARG = "指定しないでください。指定するとエラーになります（タグは note_publish_article の tags で付けます）"


def _reject_draft_tags(tags: list[str] | None) -> None:
    """Raise for tags given to a draft tool: note.com saves no tags on a draft (Issue #324).

    An empty list carries no tag, so nothing is lost and it is accepted.

    Raises:
        NoteAPIError: INVALID_INPUT when tags is not empty
    """
    if tags:
        raise NoteAPIError(code=ErrorCode.INVALID_INPUT, message=_DRAFT_TAGS_REJECTED, details={"tags": tags})


@mcp.tool()
@handle_api_error
async def note_login(
    timeout: Annotated[int, "ログインのタイムアウト時間（秒）。デフォルトは300秒。"] = 300,
) -> str:
    """note.comにログインします。

    ブラウザウィンドウが開き、手動でログインを行います。
    ログイン完了後、セッション情報が安全に保存されます。

    Args:
        timeout: ログインのタイムアウト時間（秒）

    Returns:
        ログイン結果のメッセージ
    """
    session = await login_with_browser(timeout=timeout)
    _session_manager.save(session)
    return f"ログインに成功しました。ユーザー名: {session.username}"


@mcp.tool()
@handle_api_error
async def note_check_auth() -> str:
    """現在の認証状態を確認します。

    保存されているセッションがnote.comに受け付けられるかを問い合わせ、結果を返します。
    ユーザー名には、note.comが返した名前を表示します。確認できなかったときはエラーを返します。

    Returns:
        認証状態のメッセージ
    """
    if not _session_manager.has_session():
        return "未認証です。note_loginを使用してログインしてください。"

    session = _session_manager.load()
    if session is None:
        return "未認証です。note_loginを使用してログインしてください。"

    if session.is_expired():
        return "セッションの有効期限が切れています。note_loginで再ログインしてください。"

    try:
        user = await read_user(session.cookies)
    except NoteAPIError as e:
        if e.code != ErrorCode.NOT_AUTHENTICATED:
            raise
        return "保存済みのセッションは、note.comに受け付けられませんでした。note_loginで再ログインしてください。"
    except httpx2.HTTPError as e:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=f"認証状態をnote.comに確認できませんでした: {type(e).__name__}: {e}",
            details={"cause_type": type(e).__name__},
        ) from e

    return f"認証済みです。ユーザー名: {user.urlname}"


@mcp.tool()
@handle_api_error
async def note_logout() -> str:
    """note.comからログアウトします。

    保存されているセッション情報を削除します。
    ログイン中は何も削除せず、エラー（login_in_progress）を返します。

    Returns:
        ログアウト結果のメッセージ
    """
    # The login would save its session right after the logout
    BrowserManager.require_no_login()
    _session_manager.clear()
    return "ログアウトしました。"


@mcp.tool()
@handle_api_error
@require_session
async def note_set_username(
    session: Session,
    username: Annotated[str, "note.comのユーザー名（URLに表示される名前、例: your_username）"],
) -> str:
    """保存済みのセッションのユーザー名を手動で書き換えます。

    通常は使いません。note_loginがユーザー名を自動で取得し、取得に失敗すると
    ログイン自体が失敗してセッションを保存しないためです。ユーザーがユーザー名の
    書き換えを明示的に求めたときだけ使ってください。ログイン中のアカウントは変わりません。
    ユーザー名はnote.comのプロフィールURLから確認できます。
    例: https://note.com/your_username → your_username

    Args:
        username: note.comのユーザー名

    Returns:
        設定結果のメッセージ
    """
    # Validate username format
    import re

    if not re.fullmatch(r"[a-zA-Z0-9_-]+", username):
        raise ToolError("無効なユーザー名です。英数字、アンダースコア、ハイフンのみ使用できます。")

    # Create updated session with new username
    updated_session = Session(
        cookies=session.cookies,
        user_id=username,  # Use username as user_id
        username=username,
        expires_at=session.expires_at,
        created_at=session.created_at,
    )

    _session_manager.save(updated_session)
    return f"ユーザー名を '{username}' に設定しました。"


@mcp.tool()
@handle_api_error
@require_session
async def note_create_draft(
    session: Session,
    title: Annotated[str, "記事のタイトル"],
    body: Annotated[str, "記事の本文（Markdown形式）"],
    tags: Annotated[list[str] | None, _DRAFT_TAGS_ARG] = None,
) -> str:
    """note.comに下書き記事を作成します。

    Markdown形式の本文をHTMLに変換してnote.comに送信します。
    blockquote内の引用（— 出典名）はfigcaptionに自動入力されます。
    URLだけの行は埋め込みになります。リンクにするときは <URL> と書きます。
    note.com は下書きにタグを保存しないため、タグは付けられません。
    タグは公開するときに note_publish_article の tags で付けます。

    下書きを作った後に、埋め込みのキーの取得や本文の保存が失敗したときは、
    下書きの記事キーと失敗した工程を含むエラーを返します。下書きは消さずに残します。
    本文は保存されていない可能性があるので、note_update_article で本文を保存し直すか、
    note_delete_draft で削除してください。

    Args:
        title: 記事のタイトル
        body: 記事の本文（Markdown形式）
        tags: 指定しない。空でないタグを指定するとエラー（invalid_input）を返し、下書きは作らない

    Returns:
        作成結果のメッセージ（記事IDを含む）
    """
    _reject_draft_tags(tags)
    article_input = ArticleInput(title=title, body=body)

    article = await create_draft(session, article_input)

    # No tags here: the creation response does not return them (Issue #321)
    lines = [f"下書きを作成しました。ID: {article.id}、キー: {article.key}"]
    return "\n".join([*lines, *_failed_embed_lines(article.failed_embed_urls)])


@mcp.tool()
@handle_api_error
@require_session
async def note_get_article(
    session: Session,
    article_id: Annotated[str, "取得する記事のキー（例: n1234567890ab）"],
) -> str:
    """記事の内容を取得します。

    指定したキーの記事のタイトル、本文、ステータスを取得します。
    記事を編集する前に既存内容を確認する際に使用します。
    公開済みの記事に note_update_article で保存した未公開の変更があるときは、
    公開中の内容ではなく、その変更（note_publish_article で公開される内容）を返します。

    推奨ワークフロー:
    1. note_get_article で既存内容を取得
    2. 取得した内容を元に編集を決定
    3. note_update_article で更新を保存

    Args:
        article_id: 取得する記事のキー（数字のIDはエラー）

    Returns:
        記事の内容（タイトル、本文、ステータス）
    """
    article = await get_article(session, article_id)

    tag_info = f"\nタグ: {', '.join(article.tags)}" if article.tags else ""

    return f"""記事を取得しました。

タイトル: {article.title}
ステータス: {article.status.value}{tag_info}

本文:
{article.body}"""


@mcp.tool()
@handle_api_error
@require_session
async def note_update_article(
    session: Session,
    article_id: Annotated[
        str, "更新する記事のキー（例: n1234567890ab）または数字のID。本文に埋め込みがあるときはキーが必要"
    ],
    title: Annotated[str, "新しいタイトル"],
    body: Annotated[str, "新しい本文（Markdown形式）"],
    tags: Annotated[list[str] | None, _DRAFT_TAGS_ARG] = None,
) -> str:
    """既存の記事を更新します。

    編集前にnote_get_articleで既存内容を取得することを推奨します。
    Markdown形式の本文をHTMLに変換してnote.comに送信します。
    URLだけの行は埋め込みになります（article_id には記事キーが必要）。リンクにするときは <URL> と書きます。
    更新は下書きとして保存され、note.com は下書きにタグを保存しないため、タグは変えられません。
    タグは公開するときに note_publish_article の tags で付けます。

    Args:
        article_id: 更新する記事のキーまたは数字のID（本文に埋め込みがあるときはキー）
        title: 新しいタイトル
        body: 新しい本文（Markdown形式）
        tags: 指定しない。空でないタグを指定するとエラー（invalid_input）を返し、保存しない

    Returns:
        更新結果のメッセージ
    """
    _reject_draft_tags(tags)
    article_input = ArticleInput(title=title, body=body)

    article = await update_article(session, article_id, article_input)

    lines = [f"記事を更新しました。ID: {article.id}"]
    return "\n".join([*lines, *_failed_embed_lines(article.failed_embed_urls)])


@mcp.tool()
@handle_api_error
@require_session
async def note_upload_eyecatch(
    session: Session,
    file_path: Annotated[str, "アップロードする画像ファイルのパス"],
    note_id: Annotated[str, "画像を関連付ける記事のキー（例: n1234567890ab）または数字のID"],
) -> str:
    """記事のアイキャッチ（見出し）画像をアップロードします。

    JPEG、PNG、GIF形式の画像をアップロードできます。
    最大ファイルサイズは10MBです。
    アップロードした画像は記事の見出し画像として設定されます。

    note_list_articlesで記事一覧を取得し、IDを確認できます。

    Args:
        file_path: アップロードする画像ファイルのパス
        note_id: 画像を関連付ける記事のキーまたは数字のID

    Returns:
        アップロード結果（画像URLを含む）
    """
    image = await upload_eyecatch_image(session, file_path, note_id=note_id)
    return f"アイキャッチ画像をアップロードしました。URL: {image.url}"


@mcp.tool()
@handle_api_error
@require_session
async def note_upload_body_image(
    session: Session,
    file_path: Annotated[str, "アップロードする画像ファイルのパス"],
) -> str:
    """記事本文内に埋め込む画像をアップロードします。

    JPEG、PNG、GIF形式の画像をアップロードできます。
    最大ファイルサイズは10MBです。

    **重要**: このツールは画像をアップロードしてURLを返すだけです。
    画像を記事に直接挿入するには note_insert_body_image を使用してください。

    Args:
        file_path: アップロードする画像ファイルのパス

    Returns:
        アップロード結果（画像URLを含む）
    """
    image = await upload_body_image(session, file_path)
    return (
        f"本文用画像をアップロードしました。URL: {image.url}\n\n"
        f"※画像を記事に直接挿入するには note_insert_body_image を使用してください。"
    )


@mcp.tool()
@handle_api_error
@require_session
async def note_insert_body_image(
    session: Session,
    file_path: Annotated[str, "挿入する画像ファイルのパス"],
    article_id: Annotated[str, "画像を挿入する記事のキー（例: n1234567890ab）"],
    caption: Annotated[str | None, "画像のキャプション（オプション）"] = None,
) -> str:
    """記事本文内に画像を直接挿入します。

    API経由で画像をアップロードし、本文の末尾に足して下書きとして保存します。
    JPEG、PNG、GIF形式の画像を挿入できます。
    最大ファイルサイズは10MBです。
    公開済みの記事に note_update_article で保存した未公開の変更があるときは、
    その変更の本文の末尾に画像を足して保存します。公開中の記事は変わりません。

    note_list_articlesで記事一覧を取得し、キーを確認できます。

    Args:
        file_path: 挿入する画像ファイルのパス
        article_id: 画像を挿入する記事のキー（数字のIDはエラー）
        caption: 画像のキャプション（オプション）

    Returns:
        挿入結果のメッセージ
    """
    result = await insert_image_via_api(
        session=session,
        article_id=article_id,
        file_path=file_path,
        caption=caption,
    )

    # insert_image_via_api always returns {"success": True} on success
    # or raises NoteAPIError on failure, so we can assume success here
    caption_info = f"、キャプション: {result['caption']}" if result.get("caption") else ""
    return (
        "画像を挿入しました。\n"
        f"記事ID: {result['article_id']}、キー: {result['article_key']}{caption_info}\n"
        f"画像URL: {result['image_url']}"
    )


@mcp.tool()
@handle_api_error
@require_session
async def note_insert_attachment(
    session: Session,
    file_path: Annotated[str, "添付するファイルのパス"],
    article_id: Annotated[str, "ファイルを添付する記事のキー（例: n1234567890ab）"],
) -> str:
    """記事本文の末尾に、読者がダウンロードできるファイル（PDF、ZIPなど）を添付します。

    ファイルをアップロードし、記事の本文の末尾に添付を足して下書きとして保存します。
    公開中の記事は変わりません。公開するには note_publish_article を使用してください。
    空のファイルと、50MBを超えるファイルは添付できません。
    1日にアップロードできる回数には、note.comの上限があります（無料会員は10回）。

    note_get_article の本文では、添付は <figure embedded-service="attachment" ...> の1行になります。
    その行を残して note_update_article で保存すると添付が残り、行を消すと添付が外れます。

    Args:
        file_path: 添付するファイルのパス
        article_id: ファイルを添付する記事のキー

    Returns:
        添付結果のメッセージ
    """
    attachment = await insert_attachment(session, article_id, file_path)
    return (
        "ファイルを添付しました。\n"
        f"記事ID: {attachment.article_id}、キー: {attachment.article_key}\n"
        f"ファイル: {attachment.filename}（{attachment.size}）"
    )


@mcp.tool()
@handle_api_error
@require_session
async def note_show_preview(
    session: Session,
    article_key: Annotated[str, "プレビューする記事のキー（例: n1234567890ab）"],
) -> str:
    """記事のプレビューをブラウザで表示します。

    指定した記事のプレビューページをブラウザで開きます。
    API経由でプレビューアクセストークンを取得し、直接プレビューURLにアクセスします。
    エディターページを経由しないため、高速かつ安定しています。

    既定ではブラウザをheadlessモードで開くため、画面には何も表示されません。
    ウィンドウを表示するには、サーバーの環境変数にNOTE_MCP_TEST_HEADLESS=falseを設定します。
    内容を読むだけならnote_get_preview_htmlを使います。
    ログイン中はエラー（login_in_progress）を返します。

    Args:
        article_key: プレビューする記事のキー

    Returns:
        プレビュー結果のメッセージ
    """
    await show_preview(session, article_key)
    return f"プレビューを表示しました。記事キー: {article_key}"


@mcp.tool()
@handle_api_error
@require_session
async def note_get_preview_html(
    session: Session,
    article_key: Annotated[str, "取得する記事のキー（例: n1234567890ab）"],
) -> str:
    """プレビューページのHTMLを取得します。

    指定した記事のプレビューページのHTMLを文字列として取得します。
    E2Eテストやコンテンツ検証のために使用します。
    ブラウザを起動せず、API経由で高速に取得します。

    Args:
        article_key: 取得する記事のキー

    Returns:
        プレビューページのHTML
    """
    return await get_preview_html(session, article_key)


@mcp.tool()
@handle_api_error
@require_session
async def note_publish_article(
    session: Session,
    article_id: Annotated[str | None, "公開する下書き記事のキー（例: n1234567890ab。新規作成時は省略）"] = None,
    file_path: Annotated[str | None, "タグを取得するMarkdownファイルのパス"] = None,
    title: Annotated[str | None, "記事タイトル（新規作成時は必須）"] = None,
    body: Annotated[str | None, "記事本文（Markdown形式、新規作成時は必須）"] = None,
    tags: Annotated[list[str] | None, "記事のタグ（#なしでも可）"] = None,
) -> str:
    """記事を公開します。

    既存の下書きを公開するか、新規記事を作成して即公開できます。
    article_idを指定すると既存の下書きを公開します。title/bodyと一緒に指定するとエラーになります。
    title/bodyを指定すると新規記事を作成して公開します。新規記事は下書きを作ってから公開し、
    途中で失敗すると、作った記事の記事キーと、未公開か、公開済みか、公開されたか分からないかをエラーで返します。
    公開されたか分からないときは、公開し直す前に、エラーに書かれた方法で確かめてください（既存の下書きも同じ）。
    未公開の下書きは残るので、article_id にそのキーを渡して公開し直すか、削除してください。
    ただし下書きの本文の保存までに失敗したときは、本文が保存されていない可能性があるので、
    公開し直さずに note_update_article で本文を保存し直すか、削除してください（エラーに書かれます）。
    URLだけの行は埋め込みになります。note.com に登録されていない埋め込みが本文にあるときは、
    既存の下書きも新規記事も公開せず、その URL と記事キーをエラーで返します。
    同じ本文で note_update_article をもう一度実行するか（登録できることがあります）、本文の URL を直すか、
    <URL> と書いてリンクにしてから公開してください。

    既存の下書きを公開する際、tagsが未指定でfile_pathが指定されている場合、
    Markdownファイルのフロントマターからタグを取得します。

    Args:
        article_id: 公開する下書き記事のキー（数字のIDはエラー。新規作成時は省略）
        file_path: タグを取得するMarkdownファイルのパス（既存下書き公開時のみ有効）
        title: 記事タイトル（新規作成時は必須）
        body: 記事本文（Markdown形式、新規作成時は必須）
        tags: 記事のタグ（オプション、file_pathより優先）

    Returns:
        公開結果のメッセージ（記事URLを含む）
    """
    from pathlib import Path

    # Determine whether to publish existing or create new
    if article_id is not None:
        if title is not None or body is not None:
            # Issue #470: they would be ignored and the saved content published
            raise NoteAPIError(
                code=ErrorCode.INVALID_INPUT,
                message=(
                    "article_id と title・body は一緒に指定できません。何も公開していません。"
                    "article_id を指定すると、保存済みの内容を公開します。"
                    "内容を直して公開するときは、note_update_article で保存してから article_id だけで公開してください。"
                    "新規記事を公開するときは、article_id を省略してください。"
                ),
                details={"article_id": article_id},
            )

        # Publish existing draft
        publish_tags = tags

        # Issue #258: If tags not specified but file_path is, get tags from file
        if publish_tags is None and file_path is not None:
            try:
                parsed = parse_markdown_file(Path(file_path))
                publish_tags = parsed.tags if parsed.tags else []
            except FileNotFoundError as e:
                raise ToolError(f"ファイルが見つかりません: {file_path}") from e
            except ValueError as e:
                raise ToolError(f"ファイル解析エラー: {e}") from e

        article = await publish_article(session, article_id=article_id, tags=publish_tags)
    elif title is not None and body is not None:
        # Create and publish new article (file_path is ignored for new articles)
        article_input = ArticleInput(
            title=title,
            body=body,
            tags=tags or [],
        )
        article = await publish_article(session, article_input=article_input)
    else:
        raise ToolError("article_idまたは（titleとbody）のいずれかを指定してください。")

    url_info = f"、URL: {article.url}" if article.url else ""
    return f"記事を公開しました。ID: {article.id}{url_info}"


@mcp.tool()
@handle_api_error
@require_session
async def note_list_articles(
    session: Session,
    status: Annotated[str | None, "フィルタするステータス（draft/published/all）"] = None,
    page: Annotated[int, "ページ番号（1から開始）"] = 1,
    limit: Annotated[int, "1ページあたりの記事数（最大10）"] = 10,
) -> str:
    """自分の記事一覧を取得します。

    ステータスでフィルタリングできます。件数と続きの有無は、フィルタした後の値です。
    続きを取得するときは、status と limit を変えずに page を 1 ずつ増やします。
    公開済みの記事に note_update_article で保存した未公開の変更があるときは、
    その変更のタイトルを表示します。

    Args:
        status: フィルタするステータス（draft/published/all、省略時はall）
        page: ページ番号（1から開始。1未満はエラー）
        limit: 1ページあたりの記事数（1から10。範囲外はエラー）

    Returns:
        記事一覧の情報
    """
    # Convert status string to ArticleStatus enum
    status_filter: ArticleStatus | None = None
    if status is not None and status != "all":
        try:
            status_filter = ArticleStatus(status)
        except ValueError as e:
            raise ToolError(f"無効なステータスです: {status}。draft/published/allのいずれかを指定してください。") from e

    result = await list_articles(session, status=status_filter, page=page, limit=limit)

    if not result.articles:
        return "記事が見つかりませんでした。"

    # Format article list
    lines = [f"記事一覧（{result.total}件中{len(result.articles)}件、ページ{result.page}）:"]
    for article in result.articles:
        status_label = _STATUS_LABELS[article.status]
        lines.append(f"  - [{status_label}] {article.title} (ID: {article.id}、キー: {article.key})")

    if result.has_more:
        lines.append(f"  （続きはpage={result.page + 1}で取得できます）")

    return "\n".join(lines)


def _left_draft_error(error: Exception, article: Article, step: str, *, body_saved: bool = False) -> NoteAPIError:
    """Report a failure of note_create_from_file after its draft was created (Issue #316).

    The draft is not deleted: deleting can fail too, so the caller decides.

    Args:
        error: The failure
        article: The created draft
        step: The step that failed, for the message
        body_saved: Whether the body with the uploaded image URLs was saved

    Returns:
        NoteAPIError with the draft key in the message and in details["article_key"]
    """
    delete = f"note_delete_draft(article_key={article.key!r})"
    if body_saved:
        state = (
            f"本文は保存済みです。アイキャッチは note_upload_eyecatch(note_id={article.id!r}) で設定し直すか、"
            f"{delete} で削除してください。"
        )
    else:
        state = f"本文の画像はローカルのパスのまま残っています。{delete} で削除してから作り直してください。"
    return with_article_key(error, article.key, f"{step}に失敗しました。下書き（{article.key}）は作成済みで、{state}")


@mcp.tool()
@handle_api_error
@require_session
async def note_create_from_file(
    session: Session,
    file_path: Annotated[str, "Markdownファイルのパス"],
    upload_images: Annotated[bool, "ローカル画像をアップロードするかどうか"] = True,
) -> str:
    """Markdownファイルから下書き記事を作成します。

    ファイルからタイトル、本文、タグ、ローカル画像、アイキャッチ画像を抽出し、
    note.comに下書きを作成します。

    YAMLフロントマターがある場合:
    - titleフィールドからタイトルを取得
    - tagsフィールドからタグを取得（note.com は下書きにタグを保存しないため、下書きには送らない。
      公開するときに note_publish_article へ article_id と file_path を渡すと付く）
    - eyecatchフィールドからアイキャッチ画像パスを取得

    フロントマターがない場合:
    - 最初のH1見出しをタイトルとして使用（本文から削除）
    - H1がなければH2を使用

    ローカル画像（./images/example.pngなど）は自動的にアップロードされ、
    本文内のパスがnote.comのURLに置換されます。

    アイキャッチ画像が指定されている場合、自動的にアップロードされ、
    記事のアイキャッチとして設定されます。

    URLだけの行は埋め込みになります。リンクにするときは <URL> と書きます。

    画像ごとの失敗（形式・大きさの誤り、その画像のアップロードの拒否）では続け、
    失敗した画像を結果に書きます。下書きを作った後に、接続のタイムアウトなど
    画像ごとでない失敗や、画像のURLを入れた本文の保存の失敗が起きたときは、
    そこで止まり、下書きの記事キーと失敗した工程を含むエラーを返します。
    下書きを作った直後の、埋め込みのキーの取得や本文の保存の失敗も同じです。
    下書きは消さずに残します。

    Args:
        file_path: Markdownファイルのパス
        upload_images: ローカル画像をアップロードするかどうか（デフォルト: True）
            Falseの場合、ローカルパスがそのまま残り、プレビューで画像が表示されません。

    Returns:
        作成結果のメッセージ（記事IDを含む）
    """
    from pathlib import Path

    try:
        parsed = parse_markdown_file(Path(file_path))
    except FileNotFoundError as e:
        raise ToolError(f"ファイルが見つかりません: {file_path}") from e
    except ValueError as e:
        raise ToolError(f"ファイル解析エラー: {e}") from e

    # The front matter tags are set by note_publish_article(file_path=...), not here (Issue #324)
    article_input = ArticleInput(title=parsed.title, body=parsed.body)

    article = await create_draft(session, article_input)

    uploaded_count = 0
    failed_images: list[str] = []

    # Upload images via API and replace local paths with URLs
    updated_body = parsed.body
    if upload_images and parsed.local_images:
        for img in parsed.local_images:
            if img.absolute_path.exists():
                try:
                    upload_result = await upload_body_image(session, str(img.absolute_path))
                    updated_body = replace_local_image_path(
                        updated_body,
                        img.markdown_path,
                        upload_result.url,
                    )
                    uploaded_count += 1
                except NoteAPIError as e:
                    failed_images.append(f"{img.markdown_path}: {e}")
                except Exception as e:
                    # Not specific to this image (e.g. a timeout): stop, with the draft key (Issue #316)
                    raise _left_draft_error(e, article, f"本文の画像（{img.markdown_path}）のアップロード") from e
            else:
                failed_images.append(f"{img.markdown_path}: ファイルが見つかりません")

    # Update article with image URLs
    if uploaded_count > 0:
        updated_input = ArticleInput(title=parsed.title, body=updated_body)
        try:
            updated = await update_article(session, article.key, updated_input)
        except Exception as e:
            raise _left_draft_error(e, article, "画像の URL を入れた本文の保存") from e
        # The update re-resolves every embed, so its result supersedes the first save.
        failed_embed_urls = updated.failed_embed_urls
    else:
        failed_embed_urls = article.failed_embed_urls

    # Upload eyecatch image if specified
    eyecatch_uploaded = False
    eyecatch_error: str | None = None
    if upload_images and parsed.eyecatch:
        if parsed.eyecatch.exists():
            try:
                await upload_eyecatch_image(
                    session,
                    str(parsed.eyecatch),
                    article.id,
                )
                eyecatch_uploaded = True
            except NoteAPIError as e:
                eyecatch_error = f"{parsed.eyecatch.name}: {e}"
            except Exception as e:
                raise _left_draft_error(
                    e, article, f"アイキャッチ画像（{parsed.eyecatch.name}）のアップロード", body_saved=True
                ) from e
        else:
            eyecatch_error = f"ファイルが見つかりません: {parsed.eyecatch}"

    result_lines = [
        "✅ 下書きを作成しました",
        f"   タイトル: {article.title}",
        f"   記事ID: {article.id}",
        f"   記事キー: {article.key}",
    ]

    if parsed.tags:
        result_lines.append(
            f"   タグ: {', '.join(parsed.tags)}（下書きには保存されません。"
            "note_publish_article で article_id と file_path を渡すと、公開するときに付きます）"
        )

    if uploaded_count > 0:
        result_lines.append(f"   アップロードした画像: {uploaded_count}件")

    if eyecatch_uploaded:
        result_lines.append("   アイキャッチ画像: アップロード完了")

    if failed_images:
        result_lines.append(f"   ⚠️ 画像アップロード失敗: {len(failed_images)}件")
        for msg in failed_images:
            result_lines.append(f"      - {msg}")

    if eyecatch_error:
        result_lines.append(f"   ⚠️ アイキャッチ画像アップロード失敗: {eyecatch_error}")

    result_lines.extend(_failed_embed_lines(failed_embed_urls, indent="   "))

    return "\n".join(result_lines)


@mcp.tool()
@handle_api_error
@require_session
async def note_delete_draft(
    session: Session,
    article_key: Annotated[str, "削除する記事のキー（例: n1234567890ab）"],
    confirm: Annotated[bool, "削除を実行する場合はTrue、確認のみの場合はFalse"] = False,
) -> str:
    """下書き記事を削除します。

    指定した下書き記事を削除します。公開済みなど、下書き以外の記事は削除できません。

    2段階確認フロー:
    1. confirm=False: 削除対象の記事情報を表示（実際の削除は行わない）
    2. confirm=True: 実際に削除を実行

    **注意**: 削除は取り消しできません。

    Args:
        article_key: 削除する記事のキー
        confirm: 削除を実行する場合はTrue（デフォルトはFalse）

    Returns:
        削除結果または確認メッセージ
    """
    result = await delete_draft(session, article_key, confirm=confirm)

    # Check result type and format response
    from note_mcp.models import DeletePreview, DeleteResult

    if isinstance(result, DeletePreview):
        return (
            f"削除対象の記事:\n"
            f"  タイトル: {result.article_title}\n"
            f"  キー: {result.article_key}\n"
            f"  ステータス: {result.status.value}\n\n"
            f"{result.message}"
        )
    if isinstance(result, DeleteResult):
        return result.message

    return str(result)


@mcp.tool()
@handle_api_error
@require_session
async def note_delete_all_drafts(
    session: Session,
    confirm: Annotated[bool, "削除を実行する場合はTrue、確認のみの場合はFalse"] = False,
) -> str:
    """すべての下書き記事を一括削除します。

    認証ユーザーのすべての下書き記事を削除します。
    公開済みの記事は、未公開の変更があっても対象外です。

    2段階確認フロー:
    1. confirm=False: 削除対象の記事一覧を表示（実際の削除は行わない）
    2. confirm=True: 実際に削除を実行

    **注意**: 削除は取り消しできません。

    記事の一覧を最後のページまで読めないとき（上限のページ数を超えたときなど）は、
    確認時も実行時も削除せずにエラーを返します。

    実行時、通信の失敗（時間切れなど）で 1 件の削除が失敗したときは、そこで中断して
    エラーを返します。エラーには、それまでに削除した下書き（タイトルとキー）、削除に
    失敗した下書き、中断した下書き（削除されたか不明）、削除していない件数が並びます。

    note.com が一部の下書きの削除だけを拒否したときは、削除できた下書きと失敗した下書きを
    結果として返します。1 件も削除できなかったときは、失敗した下書きをエラーで返します。

    Args:
        confirm: 削除を実行する場合はTrue（デフォルトはFalse）

    Returns:
        削除結果または確認メッセージ
    """
    result = await delete_all_drafts(session, confirm=confirm)

    # Check result type and format response
    from note_mcp.models import BulkDeletePreview, BulkDeleteResult

    if isinstance(result, BulkDeletePreview):
        if result.total_count == 0:
            return result.message

        lines = [f"削除対象の下書き記事（{result.total_count}件）:"]
        for article in result.articles:
            lines.append(f"  - {article.title} (キー: {article.article_key})")
        # Show remaining count if there are more articles than displayed
        displayed_count = len(result.articles)
        remaining_count = result.total_count - displayed_count
        if remaining_count > 0:
            lines.append(f"  ... 他 {remaining_count}件")
        lines.append("")
        lines.append(result.message)
        return "\n".join(lines)

    if isinstance(result, BulkDeleteResult):
        if result.total_count == 0:
            return result.message

        lines = [result.message]
        if result.deleted_articles:
            lines.append("")
            lines.append("削除成功:")
            for article in result.deleted_articles:
                lines.append(f"  - {article.title}")

        if result.failed_articles:
            lines.append("")
            lines.append("削除失敗:")
            for failed in result.failed_articles:
                lines.append(f"  - {failed.title}: {failed.error}")

        text = "\n".join(lines)
        if result.failed_count > 0 and result.deleted_count == 0:
            raise ToolError(text)
        # Not an error when some were deleted: a client may drop or retry a failed call as if nothing was done
        return text

    return str(result)


def _enable_investigator_mode(server: FastMCP) -> None:
    """Register the investigator tools once the file session's location is checked.

    Checked here, at the server's entry, rather than in each tool: every
    note_* tool, note_login and the capture read the session through
    SessionManager, and the check makes all of them use the file session
    (Issue #405).

    Args:
        server: The FastMCP server to register the tools with.

    Raises:
        RuntimeError: If the file session's location is not given
            (require_file_session); no tool is registered then.
    """
    require_file_session()
    register_investigator_tools(server)


if os.environ.get("INVESTIGATOR_MODE") == "1":
    _enable_investigator_mode(mcp)
