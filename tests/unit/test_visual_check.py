"""The script of the visual-check skill touches only the dev account and only its own drafts (Issue #487).

note.com and the browser are fakes; the session file, the key file and the links file are real.
"""

from __future__ import annotations

import json
import os
import re
import stat
import traceback
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
import visual_check
from fastmcp.exceptions import ToolError
from playwright.async_api import Error as PlaywrightError

from note_mcp.auth.session import SessionManager
from note_mcp.models import Article, ArticleInput, ArticleStatus, ErrorCode, NoteAPIError, Session
from note_mcp.utils.file_parser import parse_markdown_file
from tests.e2e.helpers.dev_account import DevAccountError

REPO_ROOT = Path(__file__).resolve().parents[2]
DEV_USER = "dev_user"
TOKEN = "a1b2c3d4e5f607081920304050600a0b"
ARTICLE_FILES = sorted(visual_check.ARTICLES_DIR.glob("*.md"))
URL_PATTERN = re.compile(r"https?://[^\s)<>\"|]+")


class FakeNote:
    """Stands in for note.com: keeps the drafts and records what was deleted."""

    def __init__(self) -> None:
        self.drafts: dict[str, Article] = {}
        self.deleted: list[str] = []
        self.fail_create_at: int | None = None
        self.create_error: Exception = ToolError("failed")
        self.create_note = ""
        self.fail_delete: dict[str, Exception] = {}
        self.change_on_update = False

    async def create_from_file(self, file_path: str) -> str:
        number = len(self.drafts) + 1
        if self.fail_create_at == number:
            raise self.create_error
        key = f"n{number:012x}"
        parsed = parse_markdown_file(file_path)
        self.drafts[key] = Article(
            id=str(number), key=key, title=parsed.title, body=parsed.body, status=ArticleStatus.DRAFT
        )
        return f"✅ 下書きを作成しました\n   記事ID: {number}\n   記事キー: {key}{self.create_note}"

    async def get(self, _session: Session, key: str) -> Article:
        return self.drafts[key]

    async def update(self, _session: Session, key: str, article_input: ArticleInput) -> Article:
        body = article_input.body + ("x" if self.change_on_update else "")
        self.drafts[key] = self.drafts[key].model_copy(update={"title": article_input.title, "body": body})
        return self.drafts[key]

    async def delete(self, _session: Session, key: str, *, confirm: bool) -> None:
        assert confirm
        if key in self.fail_delete:
            raise self.fail_delete[key]
        self.deleted.append(key)


@pytest.fixture
def note() -> Generator[FakeNote]:
    fake = FakeNote()
    with (
        patch.object(visual_check, "read_user", AsyncMock(return_value=SimpleNamespace(urlname=DEV_USER))),
        patch.object(visual_check, "note_create_from_file", fake.create_from_file),
        patch.object(visual_check, "get_article", fake.get),
        patch.object(visual_check, "update_article", fake.update),
        patch.object(visual_check, "delete_draft", fake.delete),
        patch.object(
            visual_check,
            "insert_image_via_api",
            AsyncMock(return_value={"image_url": "https://assets.st-note.com/img/a.png"}),
        ),
        patch.object(visual_check, "insert_attachment", AsyncMock()),
        patch.object(visual_check, "get_preview_access_token", AsyncMock(return_value=TOKEN)),
    ):
        yield fake


@pytest.fixture(autouse=True)
def dev_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("USE_FILE_SESSION", "1")
    monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(data_dir))
    monkeypatch.setenv("NOTE_MCP_E2E_DEV_USER", DEV_USER)
    _save_session(DEV_USER)


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    return tmp_path / "work"


def _save_session(username: str) -> None:
    SessionManager().save(Session(cookies={"_note_session_v5": "s"}, user_id="1", username=username, created_at=1))


def _drafts(work_dir: Path) -> dict[str, str]:
    drafts: dict[str, str] = json.loads((work_dir / "drafts.json").read_text(encoding="utf-8"))
    return drafts


class TestDevAccount:
    @pytest.mark.parametrize("command", ["create", "shoot", "delete"])
    def test_refuses_when_note_com_names_another_user(self, note: FakeNote, work_dir: Path, command: str) -> None:
        # The saved username can be changed by note_set_username, so only note.com's answer tells
        other = AsyncMock(return_value=SimpleNamespace(urlname="production_user"))
        with patch.object(visual_check, "read_user", other), pytest.raises(DevAccountError, match="production_user"):
            visual_check.main([command, str(work_dir)])

        assert note.drafts == {}
        assert note.deleted == []

    def test_refuses_saved_session_of_another_account(self, note: FakeNote, work_dir: Path) -> None:
        _save_session("production_user")

        with pytest.raises(DevAccountError, match="production_user"):
            visual_check.main(["create", str(work_dir)])

        assert note.drafts == {}

    @pytest.mark.parametrize("variable", ["USE_FILE_SESSION", "NOTE_MCP_DATA_DIR", "NOTE_MCP_E2E_DEV_USER"])
    def test_refuses_without_environment(
        self, note: FakeNote, work_dir: Path, monkeypatch: pytest.MonkeyPatch, variable: str
    ) -> None:
        monkeypatch.delenv(variable)

        with pytest.raises(DevAccountError, match=variable):
            visual_check.main(["create", str(work_dir)])

        assert note.drafts == {}

    def test_refuses_without_session(self, note: FakeNote, work_dir: Path) -> None:
        SessionManager().clear()

        with pytest.raises(DevAccountError, match="セッション"):
            visual_check.main(["create", str(work_dir)])

        assert note.drafts == {}


class TestWorkDir:
    def test_creates_directory_outside_repository(self, work_dir: Path) -> None:
        assert visual_check.require_work_dir(work_dir) == work_dir.resolve()
        assert work_dir.is_dir()

    def test_refuses_directory_in_this_repository(self) -> None:
        target = REPO_ROOT / "visual-check-work"

        with pytest.raises(visual_check.VisualCheckError, match="リポジトリ"):
            visual_check.require_work_dir(target)

        assert not target.exists()

    @pytest.mark.parametrize("git_is_file", [True, False])
    def test_refuses_directory_in_another_repository_or_worktree(self, tmp_path: Path, git_is_file: bool) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        if git_is_file:
            (repo / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        else:
            (repo / ".git").mkdir()

        with pytest.raises(visual_check.VisualCheckError, match="リポジトリ"):
            visual_check.require_work_dir(repo / "a" / "b")

    def test_refuses_symbolic_link_into_repository(self, tmp_path: Path) -> None:
        link = tmp_path / "link"
        link.symlink_to(REPO_ROOT, target_is_directory=True)

        with pytest.raises(visual_check.VisualCheckError, match="リポジトリ"):
            visual_check.require_work_dir(link / "visual-check-work")


class TestCreate:
    def test_records_the_key_of_every_draft(self, note: FakeNote, work_dir: Path) -> None:
        visual_check.main(["create", str(work_dir)])

        assert list(_drafts(work_dir)) == [path.stem for path in ARTICLE_FILES]
        assert list(_drafts(work_dir).values()) == list(note.drafts)

    def test_keeps_recorded_keys_when_a_later_creation_fails(self, note: FakeNote, work_dir: Path) -> None:
        note.fail_create_at = 3

        with pytest.raises(ToolError):
            visual_check.main(["create", str(work_dir)])

        assert list(_drafts(work_dir).values()) == list(note.drafts)
        assert len(note.drafts) == 2

    def test_records_the_draft_left_by_a_failed_creation(self, note: FakeNote, work_dir: Path) -> None:
        left_key = "nffffffffffff"
        note.fail_create_at = 1
        note.create_error = ToolError("failed")
        note.create_error.__cause__ = NoteAPIError(ErrorCode.API_ERROR, "failed", {"article_key": left_key})

        with pytest.raises(ToolError):
            visual_check.main(["create", str(work_dir)])

        assert list(_drafts(work_dir).values()) == [left_key]

    def test_refuses_while_earlier_drafts_are_recorded(self, note: FakeNote, work_dir: Path) -> None:
        visual_check.main(["create", str(work_dir)])
        recorded = _drafts(work_dir)

        with pytest.raises(visual_check.VisualCheckError, match="delete"):
            visual_check.main(["create", str(work_dir)])

        assert _drafts(work_dir) == recorded
        assert len(note.drafts) == len(ARTICLE_FILES)

    def test_raises_when_saving_back_changes_an_article(self, note: FakeNote, work_dir: Path) -> None:
        note.change_on_update = True

        with pytest.raises(visual_check.VisualCheckError, match=ARTICLE_FILES[0].stem):
            visual_check.main(["create", str(work_dir)])

        assert len(_drafts(work_dir)) == len(ARTICLE_FILES)

    def test_raises_when_a_tool_result_has_a_warning(self, note: FakeNote, work_dir: Path) -> None:
        note.create_note = "\n   ⚠️ 画像アップロード失敗: 1件"

        with pytest.raises(visual_check.VisualCheckError, match="画像アップロード失敗"):
            visual_check.main(["create", str(work_dir)])

        assert len(_drafts(work_dir)) == len(ARTICLE_FILES)


class TestDelete:
    def test_deletes_only_recorded_drafts(self, note: FakeNote, work_dir: Path) -> None:
        visual_check.main(["create", str(work_dir)])
        recorded = list(_drafts(work_dir).values())
        note.drafts["naaaaaaaaaaaa"] = note.drafts[recorded[0]]

        visual_check.main(["delete", str(work_dir)])

        assert note.deleted == recorded
        assert not (work_dir / "drafts.json").exists()

    @pytest.mark.parametrize("error", [NoteAPIError(ErrorCode.API_ERROR, "refused"), httpx2.ReadTimeout("slow")])
    def test_failure_deletes_the_others_and_shows_the_remaining_key(
        self, note: FakeNote, work_dir: Path, error: Exception
    ) -> None:
        visual_check.main(["create", str(work_dir)])
        recorded = list(_drafts(work_dir).values())
        note.fail_delete = {recorded[1]: error}

        with pytest.raises(visual_check.VisualCheckError, match=recorded[1]):
            visual_check.main(["delete", str(work_dir)])

        assert list(_drafts(work_dir).values()) == [recorded[1]]
        assert note.deleted == [key for key in recorded if key != recorded[1]]

    def test_raises_without_key_file(self, note: FakeNote, work_dir: Path) -> None:
        with pytest.raises(FileNotFoundError, match="drafts.json"):
            visual_check.main(["delete", str(work_dir)])


@pytest.fixture
def page() -> MagicMock:
    page = MagicMock()
    page.goto = AsyncMock(return_value=MagicMock(ok=True, status=200))
    page.wait_for_timeout = AsyncMock()
    page.evaluate = AsyncMock(return_value=1500)
    page.screenshot = AsyncMock()
    page.close = AsyncMock()
    return page


@pytest.fixture
def launch(page: MagicMock) -> Generator[AsyncMock]:
    browser = MagicMock()
    browser.__aenter__.return_value = browser
    browser.new_page = AsyncMock(return_value=page)
    playwright = MagicMock()
    playwright.chromium.launch = AsyncMock(return_value=browser)
    manager = MagicMock()
    manager.__aenter__.return_value = playwright
    # An exit that returns something truthy would swallow the exception
    manager.__aexit__.return_value = None
    browser.__aexit__.return_value = None
    with patch.object(visual_check, "async_playwright", MagicMock(return_value=manager)):
        yield playwright.chromium.launch


class TestShoot:
    def test_shows_the_window_and_writes_a_private_links_file(
        self, note: FakeNote, work_dir: Path, launch: AsyncMock, capsys: pytest.CaptureFixture[str]
    ) -> None:
        visual_check.main(["create", str(work_dir)])

        visual_check.main(["shoot", str(work_dir)])

        links = work_dir / "preview-links.html"
        assert links.read_text(encoding="utf-8").count(TOKEN) == len(ARTICLE_FILES)
        if os.name == "posix":
            assert stat.S_IMODE(links.stat().st_mode) == 0o600
        launch.assert_awaited_once_with(headless=False)
        output = capsys.readouterr()
        assert TOKEN not in output.out + output.err

    @pytest.mark.parametrize("step", ["goto", "evaluate", "screenshot"])
    def test_browser_failure_does_not_show_the_token(
        self, note: FakeNote, work_dir: Path, launch: AsyncMock, page: MagicMock, step: str
    ) -> None:
        visual_check.main(["create", str(work_dir)])
        getattr(page, step).side_effect = PlaywrightError(
            f'net::ERR_FAILED at https://note.com/preview/n1?prev_access_key={TOKEN}\n  - navigating to "https://note.com/preview/n1?prev_access_key={TOKEN}"'
        )

        with pytest.raises(visual_check.VisualCheckError, match="ERR_FAILED") as raised:
            visual_check.main(["shoot", str(work_dir)])

        assert TOKEN not in "".join(traceback.format_exception(raised.value))
        error: BaseException | None = raised.value
        while error is not None:
            assert TOKEN not in repr(error)
            error = error.__cause__ or error.__context__

    def test_raises_for_an_error_page(self, note: FakeNote, work_dir: Path, launch: AsyncMock, page: MagicMock) -> None:
        visual_check.main(["create", str(work_dir)])
        page.goto.return_value = MagicMock(ok=False, status=404)

        with pytest.raises(visual_check.VisualCheckError, match="404"):
            visual_check.main(["shoot", str(work_dir)])

    def test_raises_for_a_page_without_article_body(
        self, note: FakeNote, work_dir: Path, launch: AsyncMock, page: MagicMock
    ) -> None:
        visual_check.main(["create", str(work_dir)])
        page.evaluate.return_value = None

        with pytest.raises(visual_check.VisualCheckError, match="本文"):
            visual_check.main(["shoot", str(work_dir)])

    def test_removes_screenshots_of_an_earlier_run(self, note: FakeNote, work_dir: Path, launch: AsyncMock) -> None:
        visual_check.main(["create", str(work_dir)])
        old = work_dir / "screenshots" / "old-00.png"
        old.parent.mkdir()
        old.write_bytes(b"")

        visual_check.main(["shoot", str(work_dir)])

        assert not old.exists()


class TestArticles:
    def test_there_are_articles(self) -> None:
        assert [path.name[0] for path in ARTICLE_FILES] == ["1", "2", "3", "4", "5", "6", "7"]

    @pytest.mark.parametrize("path", ARTICLE_FILES, ids=lambda path: path.stem)
    def test_article_has_title_and_existing_images(self, path: Path) -> None:
        parsed = parse_markdown_file(path)

        assert parsed.title.startswith(f"【目視確認 {path.name[0]}】")
        assert all(image.absolute_path.is_file() for image in parsed.local_images)
        assert parsed.eyecatch is None or parsed.eyecatch.is_file()

    @pytest.mark.parametrize("path", ARTICLE_FILES, ids=lambda path: path.stem)
    def test_urls_are_in_the_table_of_test_urls(self, path: Path) -> None:
        table = (REPO_ROOT / ".claude" / "rules" / "test-urls.md").read_text(encoding="utf-8")

        assert set(URL_PATTERN.findall(path.read_text(encoding="utf-8"))) <= set(URL_PATTERN.findall(table))
