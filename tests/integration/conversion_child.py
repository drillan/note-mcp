"""Child process of tests/integration/test_import_order.py: save articles without reaching note.com.

Usage:
    python -m tests.integration.conversion_child <sent> import <module>
        Import <module> before anything else of note_mcp, then call create_draft and update_article.
    python -m tests.integration.conversion_child <sent> serve
        Run the package as `python -m note_mcp` does (stdio), with a made-up session in a temporary directory.

What a process imports first decides what a circular import binds (Issue #451),
so nothing here may import note_mcp at module level. Requests to the two
endpoints that save a draft get the recorded responses, and the HTML body of
each draft_save is appended to <sent> as a JSON line; any other request raises.
This process does not go through the conftest that isolates tests, so it blocks
the network, keyring and browser itself.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import runpy
import sys
from pathlib import Path

import httpx2
import pytest

from tests.fixtures import load_note_response

# Importing tests.isolation also points NOTE_MCP_DATA_DIR at a temporary directory
from tests.isolation import block_external_access

IMPORT_MODE = "import"
SERVE_MODE = "serve"
TITLE = "import order"
MARKDOWN_BODY = "**bold**"
NUMERIC_ID = "194309928"

_CREATE_PATH = "/api/v1/text_notes"
_SAVE_PATH = "/api/v1/text_notes/draft_save"
_SESSION = {
    "cookies": {"_note_session_v5": "made-up"},
    "user_id": "1",
    "username": "made-up",
    "expires_at": None,
    "created_at": 0,
}


def _answer_with_recorded_responses(monkeypatch: pytest.MonkeyPatch, sent: Path) -> None:
    async def send(_client: httpx2.AsyncClient, request: httpx2.Request, **_kwargs: object) -> httpx2.Response:
        if request.method == "POST" and request.url.path == _CREATE_PATH:
            return httpx2.Response(200, json=load_note_response("create_note.json"), request=request)
        if request.method == "POST" and request.url.path == _SAVE_PATH:
            with sent.open("a", encoding="utf-8") as file:
                file.write(json.dumps(json.loads(request.content)["body"]) + "\n")
            return httpx2.Response(200, json=load_note_response("draft_save.json"), request=request)
        msg = f"Unexpected request: {request.method} {request.url}"
        raise RuntimeError(msg)

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)


async def _create_and_update() -> None:
    from note_mcp.api.articles import create_draft, update_article
    from note_mcp.models import ArticleInput, Session

    session = Session.model_validate(_SESSION)
    article_input = ArticleInput(title=TITLE, body=MARKDOWN_BODY)
    await create_draft(session, article_input)
    await update_article(session, NUMERIC_ID, article_input)


def _run() -> None:
    sent, mode, *rest = sys.argv[1:]
    # Never undone: the block lasts until this process exits
    monkeypatch = pytest.MonkeyPatch()
    block_external_access(monkeypatch)
    _answer_with_recorded_responses(monkeypatch, Path(sent))
    os.environ.pop("INVESTIGATOR_MODE", None)

    if mode == IMPORT_MODE:
        importlib.import_module(rest[0])
        asyncio.run(_create_and_update())
    elif mode == SERVE_MODE:
        # Written by hand: saving it through note_mcp would import note_mcp before runpy does
        os.environ["USE_FILE_SESSION"] = "1"
        (Path(os.environ["NOTE_MCP_DATA_DIR"]) / "session.json").write_text(json.dumps(_SESSION), encoding="utf-8")
        sys.argv[1:] = []
        runpy.run_module("note_mcp", run_name="__main__", alter_sys=True)
    else:
        msg = f"Unknown mode: {mode}"
        raise ValueError(msg)


if __name__ == "__main__":
    _run()
