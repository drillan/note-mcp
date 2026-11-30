"""Contract tests for Python paths imported directly by known consumers.

note-writing (.claude/skills/note-article/scripts/update_body.py) imports
these five paths. See specs/280-resilient-architecture/contracts/python-api.md.
"""

from __future__ import annotations

import inspect
from pathlib import Path


class TestNoteWritingImports:
    """note-writing が import する 5 つの経路と呼び出しの形が変わらない."""

    def test_update_article_signature(self) -> None:
        from note_mcp.api.articles import update_article

        sig = inspect.signature(update_article)

        assert inspect.iscoroutinefunction(update_article)
        assert list(sig.parameters) == ["session", "article_id", "article_input"]
        assert "Article" in str(sig.return_annotation)

    def test_get_preview_html_signature(self) -> None:
        from note_mcp.api.preview import get_preview_html

        sig = inspect.signature(get_preview_html)

        assert inspect.iscoroutinefunction(get_preview_html)
        assert list(sig.parameters) == ["session", "article_key"]
        assert "str" in str(sig.return_annotation)

    def test_session_manager_load(self) -> None:
        from note_mcp.auth.session import SessionManager

        sig = inspect.signature(SessionManager.load)

        assert list(sig.parameters) == ["self"]
        assert "Session" in str(sig.return_annotation)

    def test_article_input_fields(self) -> None:
        from note_mcp.models import ArticleInput

        article_input = ArticleInput(title="t", body="b", tags=["x"])

        assert (article_input.title, article_input.body, article_input.tags) == ("t", "b", ["x"])

    def test_parse_markdown_file_result(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        path = tmp_path / "a.md"
        path.write_text("---\ntitle: T\ntags: [x]\n---\n本文\n", encoding="utf-8")

        sig = inspect.signature(parse_markdown_file)
        parsed = parse_markdown_file(path)

        assert list(sig.parameters) == ["file_path"]
        assert (parsed.title, parsed.body.strip(), parsed.tags) == ("T", "本文", ["x"])
