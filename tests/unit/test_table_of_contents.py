"""The "index" sent to note.com, which shows the table of contents only when it is true (Issue #486)."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx2
import pytest

from note_mcp.api.articles import create_draft, update_article, update_article_raw_html
from note_mcp.api.publishing import publish_article
from note_mcp.models import ArticleInput, Session
from tests.fixtures import load_note_response

# The recorded draft of create_note.json and note_detail.json
_KEY = "n65f7c5929080"
_ID = "194309928"

_CREATE = "POST /api/v1/text_notes"
_SAVE = "POST /api/v1/text_notes/draft_save"
_PUBLISH = f"PUT /api/v1/text_notes/{_ID}"
_READ = f"GET /api/v3/notes/{_KEY}"

_MARKDOWN_BODIES = [
    pytest.param("[TOC]\n\n## 見出し\n\n本文", True, id="toc"),
    pytest.param("## 見出し\n\n本文", False, id="no-toc"),
    pytest.param("```\n<table-of-contents></table-of-contents>\n[TOC]\n```\n\n## 見出し", False, id="code-block"),
    pytest.param("`<table-of-contents>`\n\n## 見出し", False, id="inline-code"),
]

_HTML_BODIES = [
    pytest.param("<table-of-contents></table-of-contents><h2>見出し</h2>", True, id="no-attributes"),
    pytest.param(
        '<p>前</p><table-of-contents name="a" id="a" data-x="1 > 0" contenteditable="false"></table-of-contents>',
        True,
        id="attributes",
    ),
    pytest.param("<table-of-contents\nname='a'><ul><li>見出し</li></ul></table-of-contents>", True, id="not-empty"),
    pytest.param("<h2>見出し</h2><p>本文</p>", False, id="no-toc"),
    pytest.param("", False, id="empty"),
    pytest.param("<pre><code>&lt;table-of-contents&gt;&lt;/table-of-contents&gt;</code></pre>", False, id="code"),
    pytest.param('<img alt="<table-of-contents></table-of-contents>" src="a.png">', False, id="attribute-value"),
    pytest.param("<!-- <table-of-contents></table-of-contents> -->", False, id="comment"),
    pytest.param("<table-of-contents-x></table-of-contents-x>", False, id="other-element"),
]


class _NoteCom:
    """Answers the requests of httpx2 in place of note.com and keeps the JSON they carry."""

    def __init__(self) -> None:
        self.sent: dict[str, dict[str, Any]] = {}
        self.detail = load_note_response("note_detail.json")

    async def send(self, request: httpx2.Request) -> httpx2.Response:
        call = f"{request.method} {request.url.path}"
        answers = {
            _CREATE: load_note_response("create_note.json"),
            _SAVE: load_note_response("draft_save.json"),
            _PUBLISH: load_note_response("publish_text_note.json"),
            _READ: self.detail,
        }
        content = await request.aread()
        if content:
            self.sent[call] = json.loads(content)
        return httpx2.Response(200, json=answers[call], request=request)


@pytest.fixture
def note_com(monkeypatch: pytest.MonkeyPatch) -> _NoteCom:
    server = _NoteCom()

    async def send(_client: httpx2.AsyncClient, request: httpx2.Request, **_kwargs: object) -> httpx2.Response:
        return await server.send(request)

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    return server


@pytest.fixture
def session() -> Session:
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


@pytest.mark.asyncio
class TestIndex:
    @pytest.mark.parametrize(("body", "index"), _MARKDOWN_BODIES)
    async def test_create_draft(self, note_com: _NoteCom, session: Session, body: str, index: bool) -> None:
        """The first POST has no body, so its index is always false."""
        await create_draft(session, ArticleInput(title="題", body=body))

        assert note_com.sent[_CREATE]["index"] is False
        assert note_com.sent[_SAVE]["index"] is index

    @pytest.mark.parametrize(("body", "index"), _MARKDOWN_BODIES)
    async def test_update_article(self, note_com: _NoteCom, session: Session, body: str, index: bool) -> None:
        await update_article(session, _ID, ArticleInput(title="題", body=body))

        assert note_com.sent[_SAVE]["index"] is index

    @pytest.mark.parametrize(("body", "index"), _HTML_BODIES)
    async def test_update_article_raw_html(self, note_com: _NoteCom, session: Session, body: str, index: bool) -> None:
        """Used when an image or attachment is inserted into a saved body."""
        await update_article_raw_html(session, _ID, "題", body)

        assert note_com.sent[_SAVE]["index"] is index

    @pytest.mark.parametrize(("body", "index"), _HTML_BODIES)
    async def test_publish_article(self, note_com: _NoteCom, session: Session, body: str, index: bool) -> None:
        note_com.detail["data"]["note_draft"]["body"] = body
        note_com.detail["data"]["body"] = body

        await publish_article(session, article_id=_KEY)

        assert note_com.sent[_PUBLISH]["free_body"] == body
        assert note_com.sent[_PUBLISH]["index"] is index
