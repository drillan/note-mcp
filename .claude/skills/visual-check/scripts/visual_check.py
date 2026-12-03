"""Create, screenshot and delete the drafts of the visual-check skill, on the dev account only.

Usage (see ../SKILL.md):
    export USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<dev data dir> NOTE_MCP_E2E_DEV_USER=<dev urlname>
    uv run python .claude/skills/visual-check/scripts/visual_check.py {create,shoot,delete} WORK_DIR

Nothing is made public. The preview URLs hold a token that shows the draft to
anyone, so they are written only to preview-links.html in WORK_DIR, readable by
the owner alone, and never to the output or to an exception.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import os
import sys
from collections.abc import Sequence
from pathlib import Path

# Run as a script, only this file's directory is on the path, not the repository with tests/.
# Not through REPO_ROOT: ruff allows only changes of sys.path before the imports (E402)
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

import httpx2
from fastmcp.exceptions import ToolError
from playwright.async_api import Browser, Page, async_playwright
from playwright.async_api import Error as PlaywrightError
from pydantic import TypeAdapter

from note_mcp.api.articles import get_article, update_article
from note_mcp.api.attachments import insert_attachment
from note_mcp.api.deletion import delete_draft
from note_mcp.api.images import insert_image_via_api
from note_mcp.api.preview import build_preview_url, get_preview_access_token
from note_mcp.auth.browser import read_user
from note_mcp.auth.file_session import DATA_DIR_ENV
from note_mcp.auth.session import SessionManager
from note_mcp.models import ArticleInput, NoteAPIError, Session
from note_mcp.server import note_create_from_file
from note_mcp.utils.file_parser import parse_markdown_file
from note_mcp.utils.private_file import replace_with_private_file
from note_mcp.utils.urls import without_url_queries
from tests.e2e.helpers.article_helpers import extract_article_key
from tests.e2e.helpers.dev_account import DEV_USER_ENV, DevAccountError, require_dev_environment, require_dev_session

REPO_ROOT = Path(__file__).resolve().parents[4]
ARTICLES_DIR = Path(__file__).resolve().parents[1] / "articles"
IMAGE_FILE = REPO_ROOT / "tests" / "e2e" / "assets" / "test_image.png"

DRAFTS_FILE = "drafts.json"
LINKS_FILE = "preview-links.html"
SCREENSHOTS_DIR = "screenshots"
ATTACHMENT_FILE = "目視確認の添付.txt"

# The article that the image and the attachment are added to after its creation
IMAGES_ARTICLE = "4-images"
INSERTED_IMAGE_CAPTION = "4-5 のキャプション"
APPENDED_BODY = """

## 4-6 幅 200 の画像

期待: 画像の幅は 200 ピクセルで、本文の幅まで拡大されない。下に「幅 200」と出る。

<figure><img src="{image_url}" alt="小さい画像" width="200" height="200"><figcaption>幅 200</figcaption></figure>

## 4-7 添付ファイル

期待: 下に「{attachment}」のファイル名とサイズの付いた枠が出る。
"""

# Printed by note_create_from_file for a failure it goes on after
WARNING_MARK = "⚠️"

VIEWPORT_WIDTH = 1000
VIEWPORT_HEIGHT = 1100
# Less than the viewport, so that neighboring screenshots overlap
SCREENSHOT_STEP = 1000
LOAD_STEP = 600
NAVIGATION_TIMEOUT_MS = 60000
# The embeds load when they come into view, after "load" and at their own pace
LOAD_WAIT_MS = 3000
SCROLL_WAIT_MS = 900

BODY_BOTTOM_JS = """() => {
  const body = document.querySelector('.note-common-styles__textnote-body');
  return body === null ? null : Math.ceil(body.getBoundingClientRect().bottom + window.scrollY);
}"""

_DRAFTS = TypeAdapter(dict[str, str])


class VisualCheckError(Exception):
    """The visual check cannot go on, or it found a problem."""


def require_work_dir(path: Path) -> Path:
    """Create the directory for the working files unless it would be inside a repository.

    Args:
        path: The directory given on the command line.

    Returns:
        The directory, with symbolic links resolved.

    Raises:
        VisualCheckError: If the directory is inside a git repository or worktree.
            Nothing is created then.
    """
    resolved = path.resolve()
    for directory in (resolved, *resolved.parents):
        # A worktree has a .git file instead of a directory
        if directory == REPO_ROOT or (directory / ".git").exists():
            raise VisualCheckError(
                f"作業用のディレクトリ（{resolved}）がリポジトリ（{directory}）の中にあります。"
                "プレビューのリンクをコミットしないよう、リポジトリの外を指定してください"
            )
    resolved.mkdir(mode=0o700, parents=True, exist_ok=True)
    return resolved


async def require_dev_account() -> Session:
    """Return the saved session after note.com confirmed that it is the dev account's.

    Raises:
        DevAccountError: If the environment does not name the dev account's file
            session, there is no session, or it belongs to another account.
        NoteAPIError: If note.com does not accept the session.
        httpx2.HTTPError: If asking note.com fails in transfer.
    """
    dev_user = require_dev_environment(os.environ)
    if not os.environ.get(DATA_DIR_ENV):
        # Without it the session would come from ~/.note-mcp
        raise DevAccountError(f"開発用のデータディレクトリを {DATA_DIR_ENV} で指定してください")
    session = SessionManager().load()
    if session is None or session.is_expired():
        raise DevAccountError(f"有効なセッションが {os.environ[DATA_DIR_ENV]} にありません")
    require_dev_session(session, dev_user)
    # The saved name is not enough: note_set_username changes it and keeps the cookies
    user = await read_user(session.cookies)
    if user.urlname != dev_user:
        raise DevAccountError(
            f"note.com が返したユーザー（{user.urlname}）が {DEV_USER_ENV}（{dev_user}）と違うため、何もしません"
        )
    return session


def load_drafts(work_dir: Path) -> dict[str, str]:
    """Return the recorded article keys by article name.

    Raises:
        FileNotFoundError: If no draft is recorded in work_dir.
        pydantic.ValidationError: If the file does not hold article names and keys.
    """
    return _DRAFTS.validate_json((work_dir / DRAFTS_FILE).read_text(encoding="utf-8"))


def save_drafts(work_dir: Path, drafts: dict[str, str]) -> None:
    """Replace the record of the drafts at once, so that an interruption keeps the previous one."""
    with replace_with_private_file(work_dir / DRAFTS_FILE) as file:
        file.write(_DRAFTS.dump_json(drafts, indent=2).decode("utf-8"))


def _left_draft_key(error: ToolError) -> str | None:
    """The key of the draft that a failed note_create_from_file left, or None if it told none."""
    cause = error.__cause__
    if isinstance(cause, NoteAPIError) and "article_key" in cause.details:
        return str(cause.details["article_key"])
    return None


async def _add_image_and_attachment(session: Session, key: str, work_dir: Path) -> None:
    image = await insert_image_via_api(session, key, str(IMAGE_FILE), caption=INSERTED_IMAGE_CAPTION)
    article = await get_article(session, key)
    body = article.body + APPENDED_BODY.format(image_url=image["image_url"], attachment=ATTACHMENT_FILE)
    await update_article(session, key, ArticleInput(title=article.title, body=body))
    attachment = work_dir / ATTACHMENT_FILE
    attachment.write_text("目視の確認用の添付ファイルです。\n", encoding="utf-8")
    await insert_attachment(session, key, str(attachment))


async def _save_back(session: Session, name: str, key: str, work_dir: Path) -> str | None:
    """Save the article as it was read, and tell whether that changed it."""
    before = await get_article(session, key)
    await update_article(session, key, ArticleInput(title=before.title, body=before.body))
    after = await get_article(session, key)
    if (before.title, before.body) == (after.title, after.body):
        return None
    for label, article in (("before", before), ("after", after)):
        (work_dir / f"{name}-{label}.md").write_text(f"{article.title}\n\n{article.body}", encoding="utf-8")
    return f"{name}: 取得してそのまま保存すると変わりました（{name}-before.md と {name}-after.md を比べてください）"


async def create(session: Session, work_dir: Path) -> None:
    """Create a draft from every article file, recording each key at once.

    Raises:
        VisualCheckError: If drafts are already recorded (nothing is created), or,
            after all drafts were created, if a tool result had a warning or saving
            an article back changed it.
        ToolError: If a creation fails. A draft it left is recorded when its key is known.
    """
    if (work_dir / DRAFTS_FILE).exists():
        raise VisualCheckError(f"前に作った下書きが {work_dir / DRAFTS_FILE} にあります。先に delete で消してください")
    problems: list[str] = []
    drafts: dict[str, str] = {}
    for path in sorted(ARTICLES_DIR.glob("*.md")):
        try:
            result = await note_create_from_file(str(path))
        except ToolError as e:
            left_key = _left_draft_key(e)
            if left_key is not None:
                drafts[path.stem] = left_key
                save_drafts(work_dir, drafts)
            raise
        drafts[path.stem] = extract_article_key(result)
        save_drafts(work_dir, drafts)
        print(result)
        if WARNING_MARK in result:
            problems.append(f"{path.stem}: {result}")

    await _add_image_and_attachment(session, drafts[IMAGES_ARTICLE], work_dir)

    for name, key in drafts.items():
        changed = await _save_back(session, name, key, work_dir)
        if changed is not None:
            problems.append(changed)
    if problems:
        raise VisualCheckError("下書きはすべて作りましたが、次の問題があります:\n" + "\n".join(problems))
    print("取得してそのまま保存しても、どの記事も変わりませんでした")


def _write_links(work_dir: Path, urls: dict[str, str]) -> None:
    items = "\n".join(
        f'<li><a target="_blank" rel="noreferrer" href="{html.escape(url)}">'
        f"{html.escape(parse_markdown_file(ARTICLES_DIR / f'{name}.md').title)}</a></li>"
        for name, url in urls.items()
    )
    with replace_with_private_file(work_dir / LINKS_FILE) as file:
        file.write(
            '<!doctype html>\n<meta charset="utf-8">\n<title>目視の確認用のプレビュー</title>\n'
            f"<h1>目視の確認用のプレビュー</h1>\n<ol>\n{items}\n</ol>\n"
        )


async def _body_bottom(page: Page, name: str) -> int:
    bottom: int | None = await page.evaluate(BODY_BOTTOM_JS)
    if bottom is None:
        raise VisualCheckError(f"{name}: プレビューのページに記事の本文がありません")
    return bottom


async def _scroll_to(page: Page, y: int) -> None:
    await page.evaluate("y => window.scrollTo(0, y)", y)
    await page.wait_for_timeout(SCROLL_WAIT_MS)


async def _take_screenshots(page: Page, name: str, url: str, directory: Path) -> int:
    response = await page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
    if response is None or not response.ok:
        status = "応答なし" if response is None else f"HTTP {response.status}"
        raise VisualCheckError(f"{name}: プレビューのページを開けませんでした（{status}）")
    await page.wait_for_timeout(LOAD_WAIT_MS)

    # Once to the end first: embeds load when they come into view, and the page grows
    y = 0
    while y < await _body_bottom(page, name):
        await _scroll_to(page, y)
        y += LOAD_STEP
    await page.wait_for_timeout(LOAD_WAIT_MS)

    bottom = await _body_bottom(page, name)
    count = 0
    for y in range(0, bottom, SCREENSHOT_STEP):
        await _scroll_to(page, y)
        await page.screenshot(path=directory / f"{name}-{count:02}.png")
        count += 1
    return count


async def _shoot_article(browser: Browser, name: str, url: str, directory: Path) -> int:
    """Take the screenshots of one preview in a context of its own, without cookies."""
    failure: str
    try:
        page = await browser.new_page(viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT})
        count = await _take_screenshots(page, name, url, directory)
        await page.close()
    except PlaywrightError as e:
        failure = without_url_queries(str(e))
    else:
        return count
    # Not raised from Playwright's error: it quotes the URL with the preview token, and the traceback shows the chain
    raise VisualCheckError(f"{name}: 撮影に失敗しました: {failure}")


async def shoot(session: Session, work_dir: Path) -> None:
    """Write the links file, then take screenshots of every recorded draft's preview.

    Raises:
        VisualCheckError: If a preview cannot be opened or photographed. The message has no token.
        FileNotFoundError: If no draft is recorded in work_dir.
    """
    drafts = load_drafts(work_dir)
    urls = {name: build_preview_url(key, await get_preview_access_token(session, key)) for name, key in drafts.items()}
    _write_links(work_dir, urls)

    directory = work_dir / SCREENSHOTS_DIR
    directory.mkdir(exist_ok=True)
    # A shorter article would otherwise leave screenshots of the earlier run
    for old in directory.glob("*.png"):
        old.unlink()
    # Not headless: CodePen's embed can stay empty there
    async with async_playwright() as playwright, await playwright.chromium.launch(headless=False) as browser:
        for name, url in urls.items():
            count = await _shoot_article(browser, name, url, directory)
            print(f"{name}: {count} 枚")
    print(f"スクリーンショット: {directory}\nプレビューへのリンク: {work_dir / LINKS_FILE}")


async def delete(session: Session, work_dir: Path) -> None:
    """Delete the recorded drafts, and no others.

    Raises:
        VisualCheckError: If a draft could not be deleted. The others are deleted, and
            the message and the key file hold the remaining keys.
        FileNotFoundError: If no draft is recorded in work_dir.
    """
    drafts = load_drafts(work_dir)
    failures: list[str] = []
    for name, key in list(drafts.items()):
        try:
            await delete_draft(session, key, confirm=True)
        except (NoteAPIError, httpx2.HTTPError) as e:
            failures.append(f"{name}（{key}）: {type(e).__name__}: {e}")
            continue
        del drafts[name]
        save_drafts(work_dir, drafts)
        print(f"削除しました: {name}（{key}）")
    if failures:
        raise VisualCheckError(
            f"削除できなかった下書きがあります（キーは {work_dir / DRAFTS_FILE} に残しています）:\n"
            + "\n".join(failures)
        )
    (work_dir / DRAFTS_FILE).unlink()
    (work_dir / LINKS_FILE).unlink(missing_ok=True)


COMMANDS = {"create": create, "shoot": shoot, "delete": delete}


async def _run(command: str, work_dir: Path) -> None:
    session = await require_dev_account()
    await COMMANDS[command](session, work_dir)


def main(argv: Sequence[str]) -> None:
    """Run one command.

    Args:
        argv: The command and the directory for the working files.

    Raises:
        Exception: As the command. Not caught, so the exit code is not 0.
    """
    # Not typer, which the investigator uses: its tracebacks can show local variables, and so the preview URLs
    parser = argparse.ArgumentParser(description="開発用アカウントの下書きで、プレビューを目視する準備と片付けをする")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("work_dir", type=Path, help="作業用のファイルを置く、リポジトリの外のディレクトリ")
    args = parser.parse_args(argv)
    asyncio.run(_run(args.command, require_work_dir(args.work_dir)))


if __name__ == "__main__":
    main(sys.argv[1:])
