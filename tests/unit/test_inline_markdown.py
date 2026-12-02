"""Unit tests for the conversion of one block's inline HTML to Markdown (Issue #449)."""

import re
from html import escape
from unittest.mock import patch

import pytest
from markdown_it import MarkdownIt

from note_mcp.utils import inline_markdown
from note_mcp.utils.inline_markdown import (
    ALIGNED,
    HEADING,
    LIST_ITEM,
    PARAGRAPH,
    QUOTE,
    InlineContext,
    inline_to_markdown,
)
from note_mcp.utils.markdown_to_html import markdown_to_html


def _read_paragraph(markdown: str) -> str:
    """The HTML markdown_to_html makes of a paragraph, without its tag and element IDs."""
    html = re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown))
    return html.removeprefix("<p>").removesuffix("</p>")


class TestEscapingIsMinimal:
    """No backslash of a short block can be left out."""

    @pytest.mark.parametrize(
        "text",
        ["a*b*c", "**x** y", "あ**「掴んだ」**い", "*a* **b** `c` [d](e) <f> &copy;", "*x* **x**", "x**x**!**x**"],
    )
    def test_every_backslash_is_needed(self, text: str) -> None:
        content = escape(text, quote=False)

        markdown = inline_to_markdown(content, PARAGRAPH)

        assert _read_paragraph(markdown) == content
        for match in re.finditer(r"\\", markdown):
            without = markdown[: match.start()] + markdown[match.end() :]
            assert _read_paragraph(without) != content


class TestContext:
    """Where the content stands decides what is escaped."""

    @pytest.mark.parametrize(
        ("context", "markdown"),
        [
            pytest.param(PARAGRAPH, "\\^7203\n— #", id="paragraph"),
            pytest.param(LIST_ITEM, "^7203\n— #", id="list-item"),
            pytest.param(QUOTE, "^7203<br />— #", id="quote"),
            pytest.param(HEADING, "^7203<br>— \\#", id="heading"),
            pytest.param(ALIGNED["center"], "^7203<br>— #", id="aligned"),
        ],
    )
    def test_line_start_and_end(self, context: InlineContext, markdown: str) -> None:
        assert inline_to_markdown("^7203<br>— #", context) == markdown

    def test_empty_content(self) -> None:
        assert inline_to_markdown("", PARAGRAPH) == ""
        assert inline_to_markdown(" <br> ", PARAGRAPH) == ""


class TestLongBlock:
    """A long block is divided, so the amount read by the parser grows about as its length does."""

    _UNIT = "a*b*c snake_case_name 2 * 3 [x](y) 日本語の文です。"

    def test_round_trip(self) -> None:
        content = self._UNIT * 100

        assert _read_paragraph(inline_to_markdown(content, PARAGRAPH)) == content

    def test_text_read_as_text_is_not_escaped(self) -> None:
        markdown = inline_to_markdown(self._UNIT * 20, PARAGRAPH)

        assert markdown.count("snake_case_name 2 * 3") == 20

    def test_amount_read_is_near_linear(self) -> None:
        def characters_read(repeat: int) -> int:
            read = 0
            parse = MarkdownIt.parse
            parse_inline = MarkdownIt.parseInline

            def count_parse(self: MarkdownIt, src: str, env: dict[str, object] | None = None) -> object:
                nonlocal read
                read += len(src)
                return parse(self, src, env)

            def count_inline(self: MarkdownIt, src: str, env: dict[str, object] | None = None) -> object:
                nonlocal read
                read += len(src)
                return parse_inline(self, src, env)

            with patch.object(MarkdownIt, "parse", count_parse), patch.object(MarkdownIt, "parseInline", count_inline):
                inline_markdown.inline_to_markdown(self._UNIT * repeat, PARAGRAPH)
            return read

        # Read as a whole for each symbol, ten times the length would be about a hundred times the amount
        assert characters_read(200) < 30 * characters_read(20)
