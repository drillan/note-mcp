"""Unit tests for whitespace other than space, tab and newline (Issue #454).

The full-width space (U+3000) indents a Japanese paragraph, so it is text in
the Markdown and in the HTML alike.
"""

import re
from pathlib import Path

import pytest

from note_mcp.utils.file_parser import parse_markdown_file
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html
from note_mcp.utils.whitespace import trim, trim_end

_FULL_WIDTH_SPACE = "　"
# Full-width space, no-break space, em space
_KEPT = [_FULL_WIDTH_SPACE, " ", " "]
_YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"


def _to_html(markdown: str) -> str:
    """markdown_to_html without element IDs."""
    return re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown))


def _quote(body: str, caption: str = "") -> str:
    return f"<figure><blockquote>{body}</blockquote><figcaption>{caption}</figcaption></figure>"


def _image(alt: str, caption: str) -> str:
    return (
        f'<figure><img src="https://example.com/a.png" alt="{alt}" width="620" height="457" '
        f'contenteditable="false" draggable="false"><figcaption>{caption}</figcaption></figure>'
    )


# (Markdown, HTML), "□" standing for the whitespace
_PAIRS = [
    pytest.param("□a", "<p>□a</p>", id="paragraph-start"),
    pytest.param("a□", "<p>a□</p>", id="paragraph-end"),
    pytest.param("□a□\n□b□", "<p>□a□<br>□b□</p>", id="line-break"),
    pytest.param("□", "<p>□</p>", id="alone"),
    pytest.param("a\n\n□\n\nb", "<p>a</p><p>□</p><p>b</p>", id="paragraph-between"),
    pytest.param("□\n□", "<p>□<br>□</p>", id="lines-alone"),
    pytest.param("## □a□", "<h2>□a□</h2>", id="heading"),
    pytest.param("## □", "<h2>□</h2>", id="heading-alone"),
    pytest.param("## □a□<br>□b□", "<h2>□a□<br>□b□</h2>", id="heading-line-break"),
    pytest.param("- □a□", "<ul><li><p>□a□</p></li></ul>", id="item"),
    pytest.param("- □", "<ul><li><p>□</p></li></ul>", id="item-alone"),
    pytest.param("- □a□\n  □b□", "<ul><li><p>□a□<br>□b□</p></li></ul>", id="item-line-break"),
    pytest.param("1. □a\n\n   □b□", "<ol><li><p>□a</p><p>□b□</p></li></ol>", id="item-paragraphs"),
    pytest.param("- a\n  - □b□", "<ul><li><p>a</p><ul><li><p>□b□</p></li></ul></li></ul>", id="nested-item"),
    pytest.param("- a\n\n□\n\n- b", "<ul><li><p>a</p></li></ul><p>□</p><ul><li><p>b</p></li></ul>", id="between-lists"),
    pytest.param("> □a□\n> □b□", _quote("<p>□a□<br>□b□</p>"), id="quote"),
    pytest.param("> a\n>\n> □\n>\n> b", _quote("<p>a</p><p>□</p><p>b</p>"), id="quote-paragraph"),
    pytest.param("> □", _quote("<p>□</p>"), id="quote-alone"),
    pytest.param("> a\n>\n> > □b□", _quote("<p>a</p><blockquote><p>□b□</p></blockquote>"), id="nested-quote"),
    pytest.param("> a□\n> — □b□", _quote("<p>a□</p>", "□b□"), id="citation"),
    pytest.param("> a\n> — □", _quote("<p>a</p>", "□"), id="citation-alone"),
    pytest.param("> a\n> — □b□ (http://x)", _quote("<p>a</p>", '<a href="http://x">□b□</a>'), id="citation-link"),
    pytest.param("> a\n> — [b](http://x)□", _quote("<p>a</p>", '<a href="http://x">b</a>□'), id="after-citation-link"),
    pytest.param("->□a□<-", '<p style="text-align: center">□a□</p>', id="center"),
    pytest.param("->□a□", '<p style="text-align: right">□a□</p>', id="right"),
    pytest.param("<-□a□", '<p style="text-align: left">□a□</p>', id="left"),
    pytest.param("->□<-", '<p style="text-align: center">□</p>', id="center-alone"),
    pytest.param("->a□<br>□b<-", '<p style="text-align: center">a□<br>□b</p>', id="center-line-break"),
    pytest.param('![□a□](https://example.com/a.png "□b□")', _image("□a□", "□b□"), id="image"),
    pytest.param("```\n□a□\n```", '<pre class="codeBlock"><code>□a□\n</code></pre>', id="code-block"),
    # Text after the whitespace is not at the start of the line, so it needs no backslash
    pytest.param("□- a", "<p>□- a</p>", id="bullet"),
    pytest.param("□1. a", "<p>□1. a</p>", id="ordered"),
    pytest.param("□# a", "<p>□# a</p>", id="hash"),
    pytest.param("□> a", "<p>□&gt; a</p>", id="quote-marker"),
    pytest.param("□---", "<p>□---</p>", id="thematic-break"),
    pytest.param("□[TOC]", "<p>□[TOC]</p>", id="toc"),
    pytest.param("□^7203", "<p>□^7203</p>", id="stock"),
    pytest.param("□->a<-", "<p>□-&gt;a&lt;-</p>", id="alignment"),
]


class TestKeptWhitespace:
    @pytest.mark.parametrize("space", _KEPT)
    @pytest.mark.parametrize(("markdown", "html"), _PAIRS)
    def test_markdown_to_html(self, markdown: str, html: str, space: str) -> None:
        assert _to_html(markdown.replace("□", space)) == html.replace("□", space)

    @pytest.mark.parametrize("space", _KEPT)
    @pytest.mark.parametrize(("markdown", "html"), _PAIRS)
    def test_html_to_markdown(self, markdown: str, html: str, space: str) -> None:
        assert html_to_markdown(html.replace("□", space)) == markdown.replace("□", space)

    def test_entity(self) -> None:
        assert html_to_markdown("<p>&nbsp;a</p><p>&#12288;b</p>") == " a\n\n　b"

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            ("<p><br>□</p>", "<br>&#12288;"),
            ("<p><br>□□</p>", "<br>&#12288;□"),
            ("<ol><li><p>a</p><p><br>□</p></li></ol>", "1. a\n\n   <br>&#12288;"),
            (_quote("<p><br>□</p>", "b"), "> <br>&#12288;\n> — b"),
            ("<p><br>□a</p>", "<br>□a"),
            ("<p>a<br><br>□</p>", "a<br>\n□"),
            ("<h2><br>□</h2>", "## <br>□"),
        ],
    )
    def test_line_break_before_the_space_alone(self, html: str, markdown: str) -> None:
        """A line of one tag and whitespace would be read as an HTML block, which has no <p>."""
        result = html_to_markdown(html.replace("□", "　"))

        assert result == markdown.replace("□", "　")
        assert _to_html(result) == html.replace("□", "　")

    def test_setext_heading(self) -> None:
        assert _to_html("　a　\n　b　\n===") == "<h2>　a　<br>　b　</h2>"

    def test_heading_with_closing_sequence(self) -> None:
        assert _to_html("## 　a　 ##  ") == "<h2>　a　</h2>"

    def test_heading_still_ends_a_paragraph(self) -> None:
        assert _to_html("a\n## b") == "<p>a</p><h2>b</h2>"
        assert _to_html("> a\n## b") == _quote("<p>a</p>") + "<h2>b</h2>"

    def test_text_before_a_paragraph_in_a_list_item(self) -> None:
        assert _to_html("- 　<p>a</p>") == "<ul><li><p>　</p><p>a</p></li></ul>"

    def test_link_outside_a_paragraph(self) -> None:
        assert html_to_markdown('<a href="http://x">　a</a>') == "[　a](http://x)"


class TestReadingIsUnchanged:
    """What is read as a notation, an embed or a citation does not depend on this rule."""

    def test_embed_url_after_the_space(self) -> None:
        for markdown in (f"　{_YOUTUBE_URL}", f"{_YOUTUBE_URL}　"):
            html = _to_html(markdown)
            assert html.startswith(f'<figure data-src="{_YOUTUBE_URL}"')
            assert "　" not in html

    def test_image_after_the_space(self) -> None:
        assert _to_html("　![a](https://example.com/a.png)") == _image("a", "")

    def test_space_as_the_citation_separator(self) -> None:
        assert _to_html("> a\n> —　b") == _quote("<p>a</p>", "b")
        assert _to_html("> a\n> — b　(http://x)") == _quote("<p>a</p>", '<a href="http://x">b</a>')

    def test_space_after_a_citation_link(self) -> None:
        assert _to_html("> a\n> — b (http://x)　") == _quote("<p>a</p>", '<a href="http://x">b</a>　')

    def test_dash_and_space_only_is_no_citation(self) -> None:
        assert _to_html("> a\n> —　") == _quote("<p>a<br>—　</p>")


class TestDroppedWhitespace:
    """Space, tab and newline are dropped as before."""

    @pytest.mark.parametrize("html", ["<p> \ta\n </p>", "<p>a</p> \n", " <p>a</p>"])
    def test_around_a_paragraph(self, html: str) -> None:
        assert html_to_markdown(html) == "a"

    @pytest.mark.parametrize("html", ["<p><br></p>", "<p> </p>", "<p>\t<br>\n</p>"])
    def test_empty_paragraph(self, html: str) -> None:
        assert html_to_markdown(html) == ""
        assert html_to_markdown(f"<p>a</p>{html}<p>b</p>") == "a\n\nb"

    @pytest.mark.parametrize("markdown", ["", " \t\n"])
    def test_empty_markdown(self, markdown: str) -> None:
        assert markdown_to_html(markdown) == ""

    def test_trim(self) -> None:
        assert trim(" \t\r\n　a　 \t\r\n") == "　a　"
        assert trim_end(" a　 \n") == " a　"


class TestFileBody:
    @pytest.mark.parametrize(
        "content",
        [
            pytest.param("---\ntitle: T\n---\n\n□a\n\n□b□\n", id="front-matter"),
            pytest.param("# T\n\n□a\n\n□b□\n", id="h1"),
            pytest.param("## T\n□a\n\n□b□\n", id="h2"),
            pytest.param("# □T□ \n \n□a\n\n□b□\n", id="space-around-title"),
        ],
    )
    def test_indentation_is_kept(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "a.md"
        path.write_text(content.replace("□", "　"), encoding="utf-8")

        article = parse_markdown_file(path)

        assert article.title == "T"
        assert article.body == "　a\n\n　b　"
