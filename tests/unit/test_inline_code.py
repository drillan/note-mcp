"""Inline code is sent as the text it is written as, backticks included, as note.com's editor keeps it (Issue #489)."""

from __future__ import annotations

import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_LINK = "https://www.python.org/"
_VIDEO = "https://www.youtube.com/watch?v=NMHcEDcympM"
_IMAGE = "https://assets.st-note.com/img/1700000000000-abcdefghij.png"
_MARK = chr(0xFDD0)
_ID_PATTERN = re.compile(r'\s(?:name|id|embedded-content-key)="[^"]*"')


def _convert(markdown: str) -> str:
    """The HTML of the Markdown without element IDs."""
    return _ID_PATTERN.sub("", markdown_to_html(markdown))


class TestInlineCodeIsText:
    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            pytest.param("文中の `code` です", "文中の `code` です", id="in-text"),
            pytest.param("`code`", "`code`", id="alone"),
            pytest.param('`<b> & &lt; "q"`', "`&lt;b&gt; &amp; &amp;lt; &quot;q&quot;`", id="html-symbols"),
            pytest.param("`*a* **b** _c_ ~~d~~`", "`*a* **b** _c_ ~~d~~`", id="formatting"),
            pytest.param(f"`[a]({_LINK})`", f"`[a]({_LINK})`", id="link"),
            pytest.param("`a\\*b\\`", "`a\\*b\\`", id="backslash"),
            pytest.param("``a`b``", "``a`b``", id="two-backticks"),
            pytest.param("`` `a` ``", "`` `a` ``", id="padding"),
            pytest.param("``` a``b ```", "``` a``b ```", id="three-backticks"),
            pytest.param("`a``b`", "`a``b`", id="longer-run-inside"),
            # A line break in a code span is a space
            pytest.param("`a\nb`", "`a b`", id="line-break"),
            pytest.param("`$${x}$$` `｜漢字《かんじ》`", "`$${x}$$` `｜漢字《かんじ》`", id="math-and-ruby"),
        ],
    )
    def test_paragraph(self, markdown: str, expected: str) -> None:
        assert _convert(markdown) == f"<p>{expected}</p>"

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            pytest.param("**`a*b`**", "<p><strong>`a*b`</strong></p>", id="bold"),
            pytest.param("日本語**`a`**です", "<p>日本語<strong>`a`</strong>です</p>", id="bold-between-cjk"),
            pytest.param("**「`a`」**い", "<p><strong>「`a`」</strong>い</p>", id="bold-cjk-punctuation"),
            pytest.param("*`a`*", "<p><em>`a`</em></p>", id="italic"),
            pytest.param("~~`a`~~", "<p><s>`a`</s></p>", id="strikethrough"),
            pytest.param(f"[`a]b`]({_LINK})", f'<p><a href="{_LINK}">`a]b`</a></p>', id="link"),
            pytest.param("## `a`", "<h2>`a`</h2>", id="heading"),
            pytest.param("- `a`", "<ul><li><p>`a`</p></li></ul>", id="bullet"),
            pytest.param("1. `a`", "<ol><li><p>`a`</p></li></ol>", id="ordered"),
            pytest.param(
                "> `a`\n> — `b`",
                "<figure><blockquote><p>`a`</p></blockquote><figcaption>`b`</figcaption></figure>",
                id="quote-and-citation",
            ),
            pytest.param("->`a`<-", '<p style="text-align: center">`a`</p>', id="aligned"),
        ],
    )
    def test_inside_other_elements(self, markdown: str, expected: str) -> None:
        assert _convert(markdown) == expected

    @pytest.mark.parametrize(
        "code",
        [f"![a]({_IMAGE})", f"![a]({_IMAGE} )", _VIDEO, _LINK, "[TOC]", "^7203", "$GOOG", "->a<-", "- a", "# a", "> a"],
    )
    @pytest.mark.parametrize("template", ["`{}`", "前\n`{}`", "- `{}`", "> `{}`"])
    def test_notation_in_code_is_not_converted(self, code: str, template: str) -> None:
        html = _convert(template.replace("{}", code))

        assert f"`{code.replace('>', '&gt;').replace('<', '&lt;')}`" in html
        assert not re.search(r"<(?:img|h\d|table-of-contents|a)\b|embedded-service|text-align", html)

    def test_image_alt(self) -> None:
        assert 'alt="a `b`"' in _convert(f"![a `b`]({_IMAGE})")

    def test_citation_dash_in_code_is_no_citation(self) -> None:
        html = _convert("> `a\n> — b`")

        assert html == "<figure><blockquote><p>`a — b`</p></blockquote><figcaption></figcaption></figure>"

    def test_code_written_as_html_is_unchanged(self) -> None:
        assert _convert("a <code>b</code> c") == "<p>a <code>b</code> c</p>"

    def test_code_block_is_unchanged(self) -> None:
        assert _convert("```\na `b`\n```") == '<pre class="codeBlock"><code>a `b`\n</code></pre>'


_BLOCKS = [
    pytest.param("{}", id="paragraph"),
    pytest.param("前 {} 後", id="in-text"),
    pytest.param("**{}**", id="bold"),
    pytest.param("## {}", id="heading"),
    pytest.param("- {}", id="bullet"),
    pytest.param("> {}", id="quote"),
    pytest.param("> q\n> — {}", id="citation"),
    pytest.param("->{}<-", id="aligned"),
]


class TestRoundTrip:
    @pytest.mark.parametrize("block", _BLOCKS)
    @pytest.mark.parametrize(
        "code",
        [
            "`code`",
            "`*a* _b_ [c](d)`",
            "`<b> &lt;`",
            "`a\\*b`",
            "``a`b``",
            "`` `a` ``",
            "`a` と `b`",
            "`^7203`",
            "`$${a_b*c*}$$`",
        ],
    )
    def test_code_comes_back_without_backslashes(self, code: str, block: str) -> None:
        """The text of a code span is written plainly, not as "\\`code\\`", and has the same HTML when saved."""
        markdown = block.replace("{}", code)

        result = html_to_markdown(_convert(markdown))

        assert result == markdown
        assert _convert(result) == _convert(markdown)

    @pytest.mark.parametrize(
        "text",
        [
            "a ` b",
            "`a *b*",
            "`<strong>a</strong>`",
            "`a` *b* `",
            "`a<br>b`",
            "``a`",
            "`a\\`",
            "```",
            "```a```",
            "`&amp;lt;`",
        ],
    )
    @pytest.mark.parametrize("template", ["<p>{}</p>", "<ul><li><p>{}</p></li></ul>", "<h2>{}</h2>"])
    def test_html_with_backticks_comes_back(self, text: str, template: str) -> None:
        html = template.replace("{}", text)

        assert _convert(html_to_markdown(html)) == html


class TestCodeElementSavedBefore:
    """The <code> of an article saved before Issue #489 comes back as a code span, and is text when saved again."""

    @pytest.mark.parametrize("block", _BLOCKS)
    @pytest.mark.parametrize(
        ("code", "markdown"),
        [
            ("x", "`x`"),
            ("a*b* &amp;lt; &lt;b&gt; \\", "`a*b* &lt; <b> \\`"),
            ("a`b", "``a`b``"),
            ("`a`", "`` `a` ``"),
            # Characters html_to_markdown makes its placeholders of
            (f"__BLOCK_0__{_MARK}0{_MARK}", f"`__BLOCK_0__{_MARK}0{_MARK}`"),
        ],
    )
    def test_markdown(self, code: str, markdown: str, block: str) -> None:
        # The HTML around the code is that of a placeholder word in its place
        html = _convert(block.replace("{}", "CODE")).replace("CODE", f"<code>{code}</code>")

        result = html_to_markdown(html)

        assert result == block.replace("{}", markdown)
        assert "<code>" not in _convert(result)
        assert html_to_markdown(_convert(result)) == result
