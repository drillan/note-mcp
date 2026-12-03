"""Attaching a file to an article (Issue #462): api/attachments.py and the figure in both conversions.

tests/fixtures/note_responses/attachment_upload.json was recorded from the dev
account on 2026-12-02 (the upload of check.pdf), with attachment_key and
embedded_content_key replaced by made-up values. The other upload responses,
the errors of note.com and the file names with symbols below are made up,
except for the file name whose test says that note.com returned it.
"""

from __future__ import annotations

import copy
import json
import re
import time
from collections.abc import Awaitable, Callable
from email.message import Message
from email.parser import BytesParser
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2
import pytest

from note_mcp.api.attachments import MAX_ATTACHMENT_SIZE, insert_attachment, validate_attachment_file
from note_mcp.api.embeds import EMBED_FIGURE_PATTERN, find_unregistered_embed_urls, resolve_embed_keys
from note_mcp.models import ErrorCode, NoteAPIError, Session
from note_mcp.server import note_insert_attachment
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html
from tests.fixtures import load_note_response
from tests.tool_error import tool_error

_UPLOAD = load_note_response("attachment_upload.json")
_WIDGET = _UPLOAD["data"]["html_for_embed"]
_KEY = _UPLOAD["data"]["embedded_content_key"]
_URL = "https://note.com/api/v2/attachments/download/00000000000000000000000000000001"
_ATTRIBUTES = f'embedded-service="attachment" embedded-content-key="{_KEY}"'
_LINE = f'<figure {_ATTRIBUTES}><a href="{_URL}">check.pdf</a></figure>'
_ARTICLE = load_note_response("note_detail.json")
_ARTICLE_KEY = _ARTICLE["data"]["key"]
# require_session adds the session argument
_TOOL: Callable[..., Awaitable[str]] = note_insert_attachment


def _session() -> Session:
    return Session(
        cookies={"_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=None,
        created_at=int(time.time()),
    )


def _sparse_file(path: Path, size: int) -> Path:
    """A file of the given size that takes no disk space."""
    with path.open("wb") as file:
        file.truncate(size)
    return path


class TestValidateAttachmentFile:
    @pytest.mark.parametrize("name", ["memo.txt", "確認 用.zip", "check.pdf", "no_extension", "a.unknown"])
    def test_any_extension_is_accepted(self, tmp_path: Path, name: str) -> None:
        path = tmp_path / name
        path.write_bytes(b"a")

        validate_attachment_file(str(path))

    def test_largest_size_is_accepted(self, tmp_path: Path) -> None:
        validate_attachment_file(str(_sparse_file(tmp_path / "a.zip", 50 * 1024 * 1024)))

    def test_larger_file_is_rejected(self, tmp_path: Path) -> None:
        path = _sparse_file(tmp_path / "a.zip", 50 * 1024 * 1024 + 1)

        with pytest.raises(NoteAPIError) as exc_info:
            validate_attachment_file(str(path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert exc_info.value.details == {
            "file_path": str(path),
            "size": 50 * 1024 * 1024 + 1,
            "max_size": MAX_ATTACHMENT_SIZE,
        }

    def test_empty_file_is_rejected(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.txt"
        path.touch()

        with pytest.raises(NoteAPIError, match="空") as exc_info:
            validate_attachment_file(str(path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT

    @pytest.mark.parametrize("name", ["missing.txt", "."], ids=["missing", "directory"])
    def test_path_without_a_file_is_rejected(self, tmp_path: Path, name: str) -> None:
        path = tmp_path / name

        with pytest.raises(NoteAPIError, match="ファイルが見つかりません") as exc_info:
            validate_attachment_file(str(path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert str(path) in exc_info.value.message


class _NoteCom:
    """Answers the requests of httpx2 in place of note.com and records them."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.article: dict[str, Any] = _ARTICLE
        self.upload = httpx2.Response(200, json=_UPLOAD)
        self.save: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, json=load_note_response("draft_save.json")
        )

    async def send(self, _client: httpx2.AsyncClient, request: httpx2.Request, **_kwargs: object) -> httpx2.Response:
        await request.aread()
        self.requests.append(request)
        path = request.url.path
        if path == f"/api/v3/notes/{self.article['data']['key']}":
            response = httpx2.Response(200, json=self.article)
        elif path == "/api/v2/attachments/upload":
            response = self.upload
        elif path == "/api/v1/text_notes/draft_save":
            response = self.save()
        else:
            raise AssertionError(f"unexpected request: {request.method} {request.url}")
        response.request = request
        return response

    @property
    def calls(self) -> list[str]:
        return [f"{request.method} {request.url.path}" for request in self.requests]


_GET_ARTICLE = f"GET /api/v3/notes/{_ARTICLE_KEY}"
_POST_UPLOAD = "POST /api/v2/attachments/upload"
_POST_SAVE = "POST /api/v1/text_notes/draft_save"


@pytest.fixture
def note_com(monkeypatch: pytest.MonkeyPatch) -> _NoteCom:
    server = _NoteCom()

    async def send(client: httpx2.AsyncClient, request: httpx2.Request, **kwargs: object) -> httpx2.Response:
        return await server.send(client, request, **kwargs)

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    return server


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    path = tmp_path / "check.pdf"
    path.write_bytes(b"%PDF-1.4 content")
    return path


def _multipart(request: httpx2.Request) -> dict[str, Message]:
    """The parts of a multipart request by field name."""
    header = f"Content-Type: {request.headers['Content-Type']}\r\n\r\n".encode()
    message = BytesParser().parsebytes(header + request.content)
    parts = message.get_payload()
    assert isinstance(parts, list)
    result: dict[str, Message] = {}
    for part in parts:
        assert isinstance(part, Message)
        result[str(part.get_param("name", header="content-disposition"))] = part
    return result


@pytest.mark.asyncio
class TestInsertAttachment:
    async def test_uploads_then_saves_the_article_body(self, note_com: _NoteCom, pdf: Path) -> None:
        await insert_attachment(_session(), _ARTICLE_KEY, str(pdf))

        assert note_com.calls == [_GET_ARTICLE, _POST_UPLOAD, _POST_SAVE]
        assert note_com.requests[2].url.params["id"] == str(_ARTICLE["data"]["id"])

    async def test_sends_the_file_its_name_and_the_article_key(self, note_com: _NoteCom, tmp_path: Path) -> None:
        path = tmp_path / "確認 用.zip"
        path.write_bytes(b"PK content")

        await insert_attachment(_session(), _ARTICLE_KEY, str(path))

        parts = _multipart(note_com.requests[1])
        assert set(parts) == {"file", "file_name", "note_key"}
        assert parts["file"].get_payload(decode=True) == b"PK content"
        assert parts["file_name"].get_payload(decode=True) == "確認 用.zip".encode()
        assert parts["note_key"].get_payload(decode=True) == _ARTICLE_KEY.encode()

    async def test_appends_the_figure_of_the_editor_to_the_draft_edits(self, note_com: _NoteCom, pdf: Path) -> None:
        """The draft edits are kept, not replaced by the published title and body (as for images, Issue #318)."""
        note_com.article = load_note_response("note_detail_published_draft_edits.json")
        key = note_com.article["data"]["key"]
        draft = note_com.article["data"]["note_draft"]

        await insert_attachment(_session(), key, str(pdf))

        payload = json.loads(note_com.requests[2].content)
        assert payload["name"] == draft["name"]
        assert payload["body"].startswith(draft["body"])
        added = payload["body"].removeprefix(draft["body"])
        match = re.fullmatch(
            r'<figure name="([0-9a-f-]{36})" id="([0-9a-f-]{36})" ' + re.escape(f"{_ATTRIBUTES}>{_WIDGET}</figure>"),
            added,
        )
        assert match is not None
        assert match.group(1) == match.group(2)

    async def test_tool_reports_the_article_and_the_file(self, note_com: _NoteCom, pdf: Path) -> None:
        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = _session()
            result = await _TOOL(str(pdf), _ARTICLE_KEY)

        assert result == (
            "ファイルを添付しました。\n"
            f"記事ID: {_ARTICLE['data']['id']}、キー: {_ARTICLE_KEY}\n"
            "ファイル: check.pdf（2.14 KB）"
        )

    async def test_tool_shows_the_file_name_without_references(self, note_com: _NoteCom, pdf: Path) -> None:
        """filename is the value note.com returned for a&b <x> "q" *z*_資料.txt (dev account, 2026-12-02)."""
        body = copy.deepcopy(_UPLOAD)
        body["data"]["filename"] = 'a&amp;b &lt;x&gt; "q" *z*_資料.txt'
        note_com.upload = httpx2.Response(200, json=body)

        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = _session()
            result = await _TOOL(str(pdf), _ARTICLE_KEY)

        assert result.endswith('\nファイル: a&b <x> "q" *z*_資料.txt（2.14 KB）')

    @pytest.mark.parametrize("article_id", ["194309928", "bad-key"])
    async def test_wrong_article_id_sends_nothing(self, note_com: _NoteCom, pdf: Path, article_id: str) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            await insert_attachment(_session(), article_id, str(pdf))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert note_com.calls == []

    async def test_invalid_file_sends_nothing(self, note_com: _NoteCom, tmp_path: Path) -> None:
        with pytest.raises(NoteAPIError):
            await insert_attachment(_session(), _ARTICLE_KEY, str(tmp_path / "missing.txt"))

        assert note_com.calls == []

    async def test_deleted_article_uploads_nothing(self, note_com: _NoteCom, pdf: Path) -> None:
        note_com.article = copy.deepcopy(_ARTICLE)
        note_com.article["data"]["status"] = "deleted"

        with pytest.raises(NoteAPIError) as exc_info:
            await insert_attachment(_session(), _ARTICLE_KEY, str(pdf))

        assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
        assert note_com.calls == [_GET_ARTICLE]

    async def test_other_type_is_an_error_and_saves_nothing(self, note_com: _NoteCom, pdf: Path) -> None:
        """note-slide is the other type named in the editor's JavaScript; its response is not recorded."""
        body = copy.deepcopy(_UPLOAD)
        body["data"]["type"] = "note-slide"
        note_com.upload = httpx2.Response(200, json=body)

        with pytest.raises(NoteAPIError, match="note-slide") as exc_info:
            await insert_attachment(_session(), _ARTICLE_KEY, str(pdf))

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert exc_info.value.details["article_key"] == _ARTICLE_KEY
        assert note_com.calls == [_GET_ARTICLE, _POST_UPLOAD]

    @pytest.mark.parametrize("status", [200, 400, 422, 429])
    async def test_daily_limit_message_of_note_com_reaches_the_user(
        self, note_com: _NoteCom, pdf: Path, status: int
    ) -> None:
        """The text is the one in the editor's JavaScript.

        The response at the limit is not recorded: the shape here is that of
        note.com's other errors, with several possible statuses.
        """
        message = "１日にアップロードできるのは１０回までです。"
        note_com.upload = httpx2.Response(status, json={"error": {"code": "invalid", "message": message}})

        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = _session()
            result = await tool_error(_TOOL(str(pdf), _ARTICLE_KEY))

        assert result.startswith("エラー [")
        assert message in result
        assert note_com.calls == [_GET_ARTICLE, _POST_UPLOAD]


def _save_timeout() -> httpx2.Response:
    raise httpx2.ReadTimeout("timed out")


@pytest.mark.asyncio
class TestSaveFailureAfterUpload:
    """The upload has used one of the day's uploads, so the error tells how to use the file."""

    @pytest.mark.parametrize(
        ("save", "cause"),
        [
            (lambda: httpx2.Response(500, text="x"), "Server error"),
            (lambda: httpx2.Response(200, json={"error": {"message": "保存できません"}}), "保存できません"),
            (_save_timeout, "ReadTimeout"),
        ],
        ids=["http-500", "note-error", "timeout"],
    )
    async def test_error_has_the_key_and_the_line_to_put_back(
        self, note_com: _NoteCom, pdf: Path, save: Callable[[], httpx2.Response], cause: str
    ) -> None:
        note_com.save = save

        with pytest.raises(NoteAPIError) as exc_info:
            await insert_attachment(_session(), _ARTICLE_KEY, str(pdf))

        error = exc_info.value
        assert error.code == ErrorCode.API_ERROR
        assert cause in error.message
        assert _ARTICLE_KEY in error.message
        assert _LINE in error.message.split("\n")
        assert error.details["article_key"] == _ARTICLE_KEY
        # Neither the upload nor the save is tried again
        assert note_com.calls == [_GET_ARTICLE, _POST_UPLOAD, _POST_SAVE]


def _figure(content: str, attributes: str = _ATTRIBUTES) -> str:
    return f"<figure {attributes}>{content}</figure>"


class TestHtmlToMarkdown:
    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            # html_for_embed, in note_draft.body
            (_figure(_WIDGET, f'name="f0" id="f0" {_ATTRIBUTES}'), _LINE),
            # data.body, as recorded on the dev account (2026-12-02): note.com drops the div tags and classes
            (
                _figure(
                    f'   <a href="{_URL}" rel="nofollow noopener">    <strong>check.pdf</strong> 2.14 KB  '
                    "ファイルダウンロードについて      \n\nダウンロード\n   </a>   "
                ),
                _LINE,
            ),
            # The short form, as html_to_markdown writes it and as data.body returns it
            (_LINE, _LINE),
            (_figure(f'<a href="{_URL}" rel="nofollow noopener">check.pdf</a>'), _LINE),
            (_figure(f'<a rel="nofollow" href="{_URL}">check.pdf</a>'), _LINE),
            # Without a link
            (_figure(""), _figure("")),
            (_figure("", f'name="f0" id="f0" {_ATTRIBUTES} contenteditable="false"'), _figure("")),
            # Other orders of the attributes
            (
                _figure(_WIDGET, f'embedded-content-key="{_KEY}" id="f0" embedded-service="attachment" name="f0"'),
                _LINE,
            ),
        ],
        ids=["widget", "data-body", "short", "short-rel", "short-rel-first", "empty", "empty-attributes", "order"],
    )
    def test_attachment_is_one_line(self, html: str, expected: str) -> None:
        assert html_to_markdown(html) == expected

    @pytest.mark.parametrize(
        "name",
        [
            "a&lt;b&gt;.txt",
            "a &amp; b.txt",
            "a&amp;lt;b.txt",
            "a\"b'c.txt",
            "*a* _b_ `c` ~~d~~ [e](f).txt",
            "** [TOC] ^7203.txt",
            "確認 用.zip",
            "a__b__c.txt",
            "\\a.txt",
            "﷐﷐0﷐﷐.txt",
        ],
    )
    @pytest.mark.parametrize("form", ["widget", "short"])
    def test_file_name_with_symbols_is_kept(self, name: str, form: str) -> None:
        content = _WIDGET.replace("check.pdf", name) if form == "widget" else f'<a href="{_URL}">{name}</a>'
        expected = _figure(f'<a href="{_URL}">{name}</a>')

        markdown = html_to_markdown(_figure(content))

        assert markdown == expected
        assert markdown_to_html(markdown) == expected

    def test_quotes_written_as_references_are_kept(self) -> None:
        markdown = html_to_markdown(_figure(f'<a href="{_URL}">a&quot;b&#39;c.txt</a>'))

        assert markdown == _figure(f'<a href="{_URL}">a"b\'c.txt</a>')

    @pytest.mark.parametrize("service", ["note-slide", "youtube"])
    def test_other_services_without_a_url_stay_html(self, service: str) -> None:
        """They vanished from the Markdown before (Issue #475)."""
        attributes = f'embedded-service="{service}" embedded-content-key="{_KEY}"'

        assert html_to_markdown(f"<p>a</p>{_figure('', attributes)}") == f"a\n\n<figure {attributes}></figure>"


_NEIGHBOURS = {
    "paragraph": "<p>a</p>",
    "line-break": "<p>a<br>b</p>",
    "bullet": "<ul><li><p>a</p></li></ul>",
    "ordered": "<ol><li><p>a</p></li></ol>",
    "nested": "<ul><li><p>a</p><ol><li><p>b</p></li></ol></li></ul>",
    "quote": "<figure><blockquote><p>a</p></blockquote><figcaption>c</figcaption></figure>",
    "heading": "<h2>a</h2>",
    "aligned": '<p style="text-align: center">a</p>',
    "code": '<pre class="codeBlock"><code>a\n</code></pre>',
    "image": (
        '<figure><img src="https://assets.st-note.com/x.png" alt="" width="620" height="457" '
        'contenteditable="false" draggable="false"><figcaption></figcaption></figure>'
    ),
    "attachment": _LINE,
}


def _without_ids(html: str) -> str:
    return re.sub(r'\s(?:name|id)="[^"]*"', "", html)


class TestRoundTrip:
    """The Markdown of note_get_article, saved again, keeps the attachment."""

    @pytest.mark.parametrize("after", _NEIGHBOURS)
    @pytest.mark.parametrize("before", _NEIGHBOURS)
    def test_attachment_between_blocks(self, before: str, after: str) -> None:
        html = _NEIGHBOURS[before] + _figure(_WIDGET) + _NEIGHBOURS[after]

        saved = markdown_to_html(html_to_markdown(html))

        assert _without_ids(saved) == _NEIGHBOURS[before] + _LINE + _NEIGHBOURS[after]

    @pytest.mark.parametrize(
        "html",
        [
            f"<ul><li><p>a</p>{_LINE}</li><li><p>b</p></li></ul>",
            f"<ol><li>{_LINE}</li><li><p>b</p></li></ol>",
            f"<figure><blockquote><p>a</p>{_LINE}</blockquote><figcaption></figcaption></figure>",
        ],
        ids=["item", "item-start", "quote"],
    )
    def test_attachment_inside_a_block(self, html: str) -> None:
        assert _without_ids(markdown_to_html(html_to_markdown(html))) == html


@pytest.mark.asyncio
class TestEmbedsLeaveAttachmentsAlone:
    """An attachment has no data-src, so it is neither registered as an embed nor checked before publishing."""

    @pytest.mark.parametrize("content", [_WIDGET, f'<a href="{_URL}">check.pdf</a>', ""])
    async def test_attachment_is_not_an_embed(self, note_com: _NoteCom, content: str) -> None:
        html = f"<p>a</p>{_figure(content)}<p>b</p>"

        resolution = await resolve_embed_keys(_session(), html, _ARTICLE_KEY)

        assert EMBED_FIGURE_PATTERN.search(html) is None
        assert find_unregistered_embed_urls(html, set()) == []
        assert (resolution.html, resolution.failed_urls) == (html, [])
        assert note_com.calls == []
