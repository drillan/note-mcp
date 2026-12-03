"""Deeply nested content is converted or refused, never dropped (Issue #475)."""

from __future__ import annotations

import pytest

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html


def _nested_list(depth: int) -> str:
    return "\n".join("  " * level + f"- L{level}E" for level in range(depth))


def _nested_quote(depth: int) -> str:
    return "> " * depth + "text"


class TestMarkdownToHtml:
    @pytest.mark.parametrize("depth", [9, 10, 20, 49])
    def test_every_item_of_nested_lists_is_kept(self, depth: int) -> None:
        html = markdown_to_html(_nested_list(depth))

        assert [level for level in range(depth) if f"L{level}E" not in html] == []

    @pytest.mark.parametrize("depth", [19, 20, 99])
    def test_text_of_nested_quotes_is_kept(self, depth: int) -> None:
        assert "text" in markdown_to_html(_nested_quote(depth))

    @pytest.mark.parametrize("markdown", [_nested_list(50), _nested_list(120), _nested_quote(100), _nested_quote(300)])
    def test_deeper_content_is_an_error(self, markdown: str) -> None:
        with pytest.raises(NoteAPIError, match="入れ子が深すぎる") as error:
            markdown_to_html(markdown)

        assert error.value.code == ErrorCode.CONVERSION_FAILED

    @pytest.mark.parametrize("text", ["[" * 4000 + "text", "![" * 1000 + "text" + "](x)" * 1000])
    def test_nested_brackets_keep_their_text(self, text: str) -> None:
        assert "text" in markdown_to_html(text)

    def test_deepest_lists_come_back(self) -> None:
        markdown = _nested_list(49)

        assert html_to_markdown(markdown_to_html(markdown)) == markdown

    def test_deepest_quotes_come_back(self) -> None:
        markdown = _nested_quote(99)

        assert html_to_markdown(markdown_to_html(markdown)) == markdown


def _formatting(depth: int) -> str:
    pairs = depth // 2
    return "<strong><em>" * pairs + "a" + "</em></strong>" * pairs


class TestHtmlToMarkdown:
    """Formatting nested too deeply ended in a RecursionError."""

    @pytest.mark.parametrize("block", ["<p>{}</p>", "<h2>{}</h2>", "<ul><li><p>{}</p></li></ul>"])
    def test_deep_formatting_is_an_error(self, block: str) -> None:
        with pytest.raises(NoteAPIError, match="入れ子が深すぎる") as error:
            html_to_markdown(block.format(_formatting(1200)))

        assert error.value.code == ErrorCode.CONVERSION_FAILED

    def test_formatting_up_to_the_limit_is_converted(self) -> None:
        assert "a" in html_to_markdown(f"<p>{_formatting(100)}</p>")

    def test_unclosed_tags_count(self) -> None:
        with pytest.raises(NoteAPIError, match="入れ子が深すぎる"):
            html_to_markdown(f"<p>{'<strong>' * 1200}a</p>")
