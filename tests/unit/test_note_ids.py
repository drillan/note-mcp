"""Tests for article ID handling (api/note_ids.py) and the API layer's structure."""

from __future__ import annotations

import ast
import re
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from note_mcp.api.note_ids import fetch_note_detail, require_article_key, resolve_numeric_id
from note_mcp.models import ArticleStatus, ErrorCode, NoteAPIError, Session
from tests.fixtures import load_note_response

SRC = Path(__file__).parent.parent.parent / "src" / "note_mcp"


def _session() -> Session:
    return Session(
        cookies={"_note_session_v5": "session456"},
        user_id="123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


def _detail_body(**changes: object) -> dict[str, Any]:
    body = load_note_response("note_detail.json")
    body["data"].update(changes)
    return body


def _mock_client(get_response: dict[str, Any]) -> AsyncMock:
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None
    client.get.return_value = get_response
    return client


class TestRequireArticleKey:
    def test_accepts_article_key(self) -> None:
        require_article_key("n65f7c5929080")

    def test_numeric_id_names_the_key_format(self) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            require_article_key("194309928")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "n1234567890ab" in exc_info.value.message
        assert exc_info.value.details["article_id"] == "194309928"

    @pytest.mark.parametrize("article_id", ["", "abc", "N65F7C5929080", "n65f7c59-29080", "n"])
    def test_other_formats_are_rejected(self, article_id: str) -> None:
        with pytest.raises(NoteAPIError) as exc_info:
            require_article_key(article_id)

        assert exc_info.value.code == ErrorCode.INVALID_INPUT


class TestFetchNoteDetail:
    @pytest.mark.asyncio
    async def test_returns_detail_of_the_key(self) -> None:
        client = _mock_client(_detail_body())
        with patch("note_mcp.api.note_ids.NoteAPIClient", return_value=client):
            detail = await fetch_note_detail(_session(), "n65f7c5929080")

        client.get.assert_awaited_once_with("/v3/notes/n65f7c5929080")
        assert detail.key == "n65f7c5929080"
        assert detail.status == ArticleStatus.DRAFT

    @pytest.mark.asyncio
    async def test_deleted_note_is_not_found(self) -> None:
        # Issue #209: note.com returns status "deleted" instead of HTTP 404
        client = _mock_client(_detail_body(status="deleted"))
        with (
            patch("note_mcp.api.note_ids.NoteAPIClient", return_value=client),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await fetch_note_detail(_session(), "n65f7c5929080")

        assert exc_info.value.code == ErrorCode.ARTICLE_NOT_FOUND
        assert exc_info.value.details["article_key"] == "n65f7c5929080"

    @pytest.mark.asyncio
    async def test_missing_field_is_named(self) -> None:
        body = _detail_body()
        del body["data"]["id"]
        with (
            patch("note_mcp.api.note_ids.NoteAPIClient", return_value=_mock_client(body)),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await fetch_note_detail(_session(), "n65f7c5929080")

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert "data.id" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_numeric_id_is_rejected_before_any_request(self) -> None:
        client = _mock_client(_detail_body())
        with (
            patch("note_mcp.api.note_ids.NoteAPIClient", return_value=client),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await fetch_note_detail(_session(), "194309928")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        client.get.assert_not_awaited()


class TestResolveNumericId:
    @pytest.mark.asyncio
    async def test_numeric_id_is_returned_without_request(self) -> None:
        client = _mock_client(_detail_body())
        with patch("note_mcp.api.note_ids.NoteAPIClient", return_value=client):
            assert await resolve_numeric_id(_session(), "194309928") == "194309928"

        client.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_article_key_is_resolved_from_detail(self) -> None:
        body = _detail_body()
        with patch("note_mcp.api.note_ids.NoteAPIClient", return_value=_mock_client(body)):
            assert await resolve_numeric_id(_session(), "n65f7c5929080") == str(body["data"]["id"])

    @pytest.mark.asyncio
    # str.isdigit() is also true for the full-width digits and the superscript (Issue #474)
    @pytest.mark.parametrize("article_id", ["not-an-id", "１２３", "12²"])
    async def test_invalid_format_is_rejected(self, article_id: str) -> None:
        with pytest.raises(NoteAPIError, match="Invalid article ID format") as exc_info:
            await resolve_numeric_id(_session(), article_id)

        assert exc_info.value.code == ErrorCode.INVALID_INPUT


def _api_sources() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py") if "investigator" not in p.parts)


def _string_literals(tree: ast.AST) -> list[str]:
    """String constants and f-strings (formatted parts shown as "{}"), excluding docstrings."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    literals: list[str] = []
    in_fstring: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                in_fstring.add(id(value))
                parts.append(value.value if isinstance(value, ast.Constant) else "{}")
            literals.append("".join(str(part) for part in parts))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and id(node) not in in_fstring
        ):
            literals.append(node.value)
    return literals


# Endpoints that must be called from one place, so a change on note.com is fixed once
_ENDPOINTS = {
    "GET /v3/notes/{key}": r"/v3/notes/\{\}",
    "POST /v1/text_notes/draft_save": r"/v1/text_notes/draft_save\?.*",
    "GET /v2/note_list/contents": r"/v2/note_list/contents",
    "DELETE /v1/notes/n/{key}": r"/v1/notes/n/\{\}",
    "POST /v1/text_notes": r"/v1/text_notes",
    "PUT /v1/text_notes/{id}": r"/v1/text_notes/\{\}",
    "POST /v2/notes/{key}/access_tokens": r"/v2/notes/\{\}/access_tokens",
    "POST /v1/image_upload/note_eyecatch": r"/v1/image_upload/note_eyecatch",
    "POST /v3/images/upload/presigned_post": r"/v3/images/upload/presigned_post",
    "POST /v1/embed": r"/v1/embed",
    "GET /v2/embed_by_external_api": r"/v2/embed_by_external_api",
    "GET /api/v1/current_user": r"https://note\.com/api/v1/current_user",
}


class TestOnePlacePerEndpoint:
    @pytest.mark.parametrize(("endpoint", "pattern"), list(_ENDPOINTS.items()))
    def test_endpoint_path_appears_once(self, endpoint: str, pattern: str) -> None:
        places = [
            str(path.relative_to(SRC))
            for path in _api_sources()
            for literal in _string_literals(ast.parse(path.read_text(encoding="utf-8")))
            if re.fullmatch(pattern, literal)
        ]

        assert len(places) == 1, f"{endpoint}: {places}"


class TestArticleIdChecksInOneModule:
    def test_key_format_checks_only_in_note_ids(self) -> None:
        offenders = []
        for path in _api_sources():
            if path.name == "note_ids.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "isdigit":
                    offenders.append(f"{path.relative_to(SRC)}:{node.lineno}")

        assert offenders == []


class TestNoLazyApiImports:
    def test_api_modules_import_each_other_at_module_level(self) -> None:
        offenders = []
        for path in sorted((SRC / "api").glob("*.py")):
            for func in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for node in ast.walk(func):
                    if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("note_mcp.api"):
                        offenders.append(f"{path.name}:{node.lineno} {node.module}")

        assert offenders == []
