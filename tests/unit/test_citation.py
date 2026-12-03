"""The citation of a quote is its last line only, and its URL is read as a link's is (Issue #475)."""

from __future__ import annotations

import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html


def _convert(markdown: str) -> str:
    return re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown))


def _quote(content: str, citation: str = "") -> str:
    return f"<figure><blockquote>{content}</blockquote><figcaption>{citation}</figcaption></figure>"


class TestLastLine:
    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("> a\n> — x", _quote("<p>a</p>", "x")),
            ("> a\n> — x\n>\n> b\n> — x", _quote("<p>a<br>— x</p><p>b</p>", "x")),
            ("> a\n> — x\n>\n> b", _quote("<p>a<br>— x</p><p>b</p>")),
            ("> a\n> — x\n> b", _quote("<p>a<br>— x<br>b</p>")),
            ("> a\n> — x\n> — y", _quote("<p>a<br>— x</p>", "y")),
            ("> a  \n> — x", _quote("<p>a</p>", "x")),
            # The last line of a nested quote is the last line of the quote
            ("> a\n>\n> > b\n> > — x", _quote("<p>a</p><blockquote><p>b</p></blockquote>", "x")),
            ("> > b\n> > — x\n>\n> c", _quote("<blockquote><p>b<br>— x</p></blockquote><p>c</p>")),
            # A break written as a tag: "<br>" starts the citation, as before, unless its line is one
            ("> a<br>— x", _quote("<p>a</p>", "x")),
            ("> a\n> — x<br>— y", _quote("<p>a</p>", "x<br>— y")),
            ("> a<br />— x", _quote("<p>a<br />— x</p>")),
            # HTML written as it is
            ("<blockquote><p>a<br>— x</p></blockquote>", _quote("<p>a</p>", "x")),
            ("<blockquote><p>a<br>— x</p><p>b</p></blockquote>", _quote("<p>a<br>— x</p><p>b</p>")),
        ],
    )
    def test_html(self, markdown: str, expected: str) -> None:
        assert _convert(markdown) == expected

    @pytest.mark.parametrize(
        "html",
        [
            _quote("<p>a<br />— x</p><p>b</p>", "x"),
            _quote("<p>a<br />— x</p>", "y"),
            _quote("<p>a</p>", "x<br>— y"),
            _quote("<p>a</p>", "x<br>y"),
        ],
    )
    def test_comes_back(self, html: str) -> None:
        assert _convert(html_to_markdown(html)) == html

    def test_code_is_unchanged(self) -> None:
        """Text that looks like the conversion's own tag is not taken for it."""
        assert "&lt;br source-line&gt;" in _convert("> `<br source-line>`\n> b")


class TestUrl:
    @pytest.mark.parametrize(
        ("url", "href"),
        [
            ("https://example.com/_a_", "https://example.com/_a_"),
            ("https://example.com/*a*b*", "https://example.com/*a*b*"),
            ("https://example.com/__init__.py", "https://example.com/__init__.py"),
            ("https://example.com/~~a~~", "https://example.com/~~a~~"),
            (r"https://example.com/\_a\_", "https://example.com/_a_"),
            ("https://example.com/?a=1&b=2", "https://example.com/?a=1&amp;b=2"),
            ("https://example.com/?a=1&amp;b=2", "https://example.com/?a=1&amp;b=2"),
            ('https://example.com/"a', "https://example.com/&quot;a"),
        ],
    )
    def test_symbols_in_the_url_are_not_formatting(self, url: str, href: str) -> None:
        assert _convert(f"> a\n> — s ({url})") == _quote("<p>a</p>", f'<a href="{href}">s</a>')

    def test_formatting_of_the_text_is_kept(self) -> None:
        expected = _quote("<p>a</p>", '<a href="https://example.com/_a_"><em>s</em></a>')

        assert _convert("> a\n> — *s* (https://example.com/_a_)") == expected

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "JavaScript:alert(1)", "vbscript:a", "data:text/html,a"])
    @pytest.mark.parametrize("quote", ["> a\n> — s ({})", "<blockquote><p>a<br>— s ({})</p></blockquote>"])
    def test_a_url_no_link_may_have_stays_text(self, url: str, quote: str) -> None:
        assert _convert(quote.format(url)) == _quote("<p>a</p>", f"s ({url})")

    @pytest.mark.parametrize("url", ["https://example.com/_a_", "https://example.com/a*b*?c=1&amp;copy=2"])
    def test_comes_back(self, url: str) -> None:
        html = _quote("<p>a *b</p>", f'<a href="{url}">s</a>')

        assert _convert(html_to_markdown(html)) == html
