"""Unit tests cannot reach the network, keyring or browser through what src uses."""

import ast
import importlib
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import httpx2
import pytest
from playwright.async_api import async_playwright
from playwright.async_api._context_manager import PlaywrightContextManager as AsyncPlaywrightContextManager
from playwright.sync_api import sync_playwright
from playwright.sync_api._context_manager import PlaywrightContextManager as SyncPlaywrightContextManager

from note_mcp.browser.manager import BrowserManager
from note_mcp.investigator.core import CaptureSession
from tests.isolation import _blocked, _blocked_async

# If the block is missing, the request fails with ConnectError instead of reaching a real host
UNREACHABLE_URL = "http://127.0.0.1:9/"

TESTS_DIR = Path(__file__).resolve().parents[1]


async def test_httpx2_async_client_send_is_blocked() -> None:
    async with httpx2.AsyncClient() as client:
        with pytest.raises(RuntimeError, match="must not use the real network"):
            await client.get(UNREACHABLE_URL)


def test_httpx2_client_send_is_blocked() -> None:
    with httpx2.Client() as client, pytest.raises(RuntimeError, match="must not use the real network"):
        client.get(UNREACHABLE_URL)


def test_async_playwright_start_is_blocked() -> None:
    # async_playwright().start() and "async with async_playwright()" both go through __aenter__,
    # which starts the Playwright driver before any browser can be launched
    assert AsyncPlaywrightContextManager.__aenter__ is _blocked_async


def test_sync_playwright_start_is_blocked() -> None:
    assert SyncPlaywrightContextManager.__enter__ is _blocked


# The tests below would start the Playwright driver if the block were missing, so they
# only run with it in place (the identity checks above fail first without it)


async def test_async_playwright_cannot_start() -> None:
    with pytest.raises(RuntimeError, match="must not use the real network, keyring or browser"):
        await async_playwright().start()


async def test_async_playwright_cannot_be_entered() -> None:
    with pytest.raises(RuntimeError, match="must not use the real network, keyring or browser"):
        async with async_playwright():
            pass


def test_sync_playwright_cannot_start() -> None:
    with pytest.raises(RuntimeError, match="must not use the real network, keyring or browser"):
        sync_playwright().start()


async def test_browser_manager_cannot_open_a_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    # BrowserManager keeps its Playwright objects on the class; start from none and restore them afterwards
    for attribute in ("_instance", "_playwright", "_browser", "_context", "_page", "_lock"):
        monkeypatch.setattr(BrowserManager, attribute, None)

    with pytest.raises(RuntimeError, match="must not use the real network, keyring or browser"):
        await BrowserManager.get_instance().get_page()

    assert BrowserManager._browser is None


async def test_capture_session_cannot_open_a_browser(tmp_path: Path) -> None:
    # CaptureSession imports async_playwright inside start(); the proxy (mitmdump) is patched out
    capture = CaptureSession()

    with (
        patch.object(capture.proxy, "start"),
        pytest.raises(RuntimeError, match="must not use the real network, keyring or browser"),
    ):
        await capture.start(tmp_path / "capture.flow", restore_session=False)

    assert capture._browser is None


def _httpx_block_gap(httpx_module: ModuleType | SimpleNamespace) -> str | None:
    """Describe how httpx can bypass tests/isolation.py, or None when it cannot."""
    # httpx2.alias_httpx() makes "import httpx" resolve to httpx2, which the block covers
    if httpx_module is httpx2:
        return None
    if httpx_module.AsyncClient.send is _blocked_async and httpx_module.Client.send is _blocked:
        return None
    return (
        "httpx is installed and not blocked: block httpx.AsyncClient.send and httpx.Client.send in tests/isolation.py"
    )


def test_httpx_is_absent_aliased_or_blocked() -> None:
    # tests/isolation.py blocks httpx2 only. If a dependency brings httpx back, a test that
    # misses a patch could reach note.com through it
    if importlib.util.find_spec("httpx") is not None:
        gap = _httpx_block_gap(importlib.import_module("httpx"))
        assert gap is None, gap


def _conftest_imports_block(conftest: Path) -> bool:
    tree = ast.parse(conftest.read_text(encoding="utf-8"))
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "tests.isolation"
        and any(alias.name == "_isolate_external_access" for alias in node.names)
        for node in ast.walk(tree)
    )


def _is_isolated(test_file: Path, tests_dir: Path) -> bool:
    directory = test_file.parent
    while directory != tests_dir:
        conftest = directory / "conftest.py"
        if conftest.exists() and _conftest_imports_block(conftest):
            return True
        directory = directory.parent
    return False


def _unisolated_test_files(tests_dir: Path, python_files: list[str]) -> list[str]:
    """Test files outside tests_dir/e2e that no conftest under tests_dir isolates."""
    e2e_dir = tests_dir / "e2e"
    test_files = {path for pattern in python_files for path in tests_dir.rglob(pattern)}
    return sorted(
        str(path.relative_to(tests_dir))
        for path in test_files
        if e2e_dir not in path.parents and not _is_isolated(path, tests_dir)
    )


def test_every_test_file_outside_e2e_is_isolated(pytestconfig: pytest.Config) -> None:
    # pytest collects by python_files (default: test_*.py and *_test.py), so the check uses the same patterns
    python_files: list[str] = pytestconfig.getini("python_files")
    assert python_files

    assert _unisolated_test_files(TESTS_DIR, python_files) == []


def test_tests_root_conftest_does_not_import_block() -> None:
    # Importing tests/isolation.py rewrites NOTE_MCP_DATA_DIR for the whole pytest run,
    # so a block in the root conftest would break the e2e environment in the same run
    assert not _conftest_imports_block(TESTS_DIR / "conftest.py")


def _fake_httpx(async_send: object, sync_send: object) -> SimpleNamespace:
    return SimpleNamespace(
        AsyncClient=type("AsyncClient", (), {"send": async_send}),
        Client=type("Client", (), {"send": sync_send}),
    )


def _real_send(*_args: object, **_kwargs: object) -> None:
    return None


def test_httpx_gap_reported_when_httpx_is_installed_and_not_blocked() -> None:
    gap = _httpx_block_gap(_fake_httpx(_real_send, _real_send))

    assert gap is not None
    assert "block httpx.AsyncClient.send and httpx.Client.send in tests/isolation.py" in gap


def test_httpx_gap_closed_by_blocking_httpx_in_isolation() -> None:
    assert _httpx_block_gap(_fake_httpx(_blocked_async, _blocked)) is None


def test_httpx_gap_closed_when_httpx_resolves_to_httpx2() -> None:
    assert _httpx_block_gap(httpx2) is None


def test_unisolated_files_follow_every_python_files_pattern(tmp_path: Path) -> None:
    block_import = "from tests.isolation import _isolate_external_access\n"
    files = {
        "conftest.py": "",
        "e2e/test_e2e.py": "",
        "e2e/e2e_test.py": "",
        "loose/test_prefixed.py": "",
        "loose/suffixed_test.py": "",
        "loose/helper.py": "",
        "safe/conftest.py": block_import,
        "safe/nested/suffixed_test.py": "",
    }
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    unisolated = _unisolated_test_files(tmp_path, ["test_*.py", "*_test.py"])

    assert unisolated == ["loose/suffixed_test.py", "loose/test_prefixed.py"]
