"""Code blocks, nested lists and images in a text survive html_to_markdown and markdown_to_html (Issue #467)."""

from __future__ import annotations

import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_IMAGE = "https://assets.st-note.com/img/1700000000000-abcdefghij.png"
_LINK = "https://www.python.org/"
_VIDEO = "https://www.youtube.com/watch?v=NMHcEDcympM"
_IMG = f'<img src="{_IMAGE}" alt="a" />'
_LINKED_IMG = f'<a href="{_LINK}">{_IMG}</a>'
_IMG_WITH_SYMBOLS = f'<img src="{_IMAGE}" alt="*b* ] &lt;p&gt; &quot;" title="c &quot;" />'
_ID_PATTERN = re.compile(r'\s(?:name|id|embedded-content-key)="[^"]*"')


def _without_ids(html: str) -> str:
    return _ID_PATTERN.sub("", html)


def _round_trip(html: str) -> str:
    return _without_ids(markdown_to_html(html_to_markdown(html)))


def _code(text: str) -> str:
    """A code block; text is HTML text."""
    return f'<pre class="codeBlock"><code>{text}</code></pre>'


def _quote(content: str, citation: str = "") -> str:
    return f"<figure><blockquote>{content}</blockquote><figcaption>{citation}</figcaption></figure>"


def _image_figure(alt: str = "a") -> str:
    return (
        f'<figure><img src="{_IMAGE}" alt="{alt}" width="620" height="457" contenteditable="false" draggable="false">'
        "<figcaption></figcaption></figure>"
    )


class TestCodeBlock:
    @pytest.mark.parametrize("markdown", ["```\nx = 1\n```", "    x = 1", "```python\nx = 1\n```"])
    def test_code_with_the_attributes_markdown_to_html_writes(self, markdown: str) -> None:
        """note_draft.body keeps name and id of <code>."""
        html = markdown_to_html(markdown)

        assert html_to_markdown(html) == "```\nx = 1\n```"

    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            ("<pre><code>    def f():\n        pass\n</code></pre>", "```\n    def f():\n        pass\n```"),
            ("<pre>\tx\n</pre>", "```\n\tx\n```"),
            # No newline at the end: the fence needs one
            ("<pre><code>x</code></pre>", "```\nx\n```"),
            ("<pre><code>```python\nx\n```\n</code></pre>", "````\n```python\nx\n```\n````"),
            ("<pre><code>a `````` b\n</code></pre>", "```````\na `````` b\n```````"),
            ("<pre><code>a `b` c\n</code></pre>", "```\na `b` c\n```"),
        ],
    )
    def test_markdown(self, html: str, expected: str) -> None:
        assert html_to_markdown(html) == expected

    @pytest.mark.parametrize(
        "code",
        [
            "    def f():\n        pass\n",
            "\tx\n",
            "\n\nx\n\n\n",
            "\n",
            "",
            "x  \n   \ny\t\n",
            "```python\nx\n```\n",
            "a\n```\nb\n```\nc\n",
            "````\n```\n",
            "~~~\nx\n~~~\n",
            "　x　\n",
            "&lt;code name=&quot;1&quot;&gt;x&lt;/code&gt;\n&amp;lt;\n",
        ],
    )
    @pytest.mark.parametrize("wrap", ["{}", "<ul><li>{}</li></ul>", "<ol><li><p>b</p>{}</li></ol>", "quote"])
    def test_code_comes_back(self, code: str, wrap: str) -> None:
        html = _quote(_code(code)) if wrap == "quote" else wrap.replace("{}", _code(code))

        assert _round_trip(html) == html


class TestNestedLists:
    @pytest.mark.parametrize(
        "markdown",
        [
            "- a\n  - b\n    1. c\n    2. d\n- e",
            "- a\n  - b\n    1. c\n\n  a paragraph long enough to be cut off\n- e",
            "1. a\n   - b\n     1. c\n        - d\n   - e\n2. f",
            "- a\n  1. b\n     1. c\n     - d\n  - e\n    1. f",
        ],
    )
    def test_lists_of_both_types_in_three_levels(self, markdown: str) -> None:
        html = markdown_to_html(markdown)

        assert html_to_markdown(html) == markdown
        assert _round_trip(html) == _without_ids(html)

    @pytest.mark.parametrize(
        "html",
        [
            # The text after a nested list stays after it
            "<ul><li><p>a</p><ul><li><p>b</p></li></ul><p>c</p></li></ul>",
            f"<ul><li><p>a</p><ol><li><p>b</p></li></ol>{_code('c\n')}<ul><li><p>d</p></li></ul></li></ul>",
            "<ol><li><p>a</p><ol><li><p>b</p></li></ol><p>c</p><ol><li><p>d</p></li></ol></li></ol>",
            # An item that starts with a list
            "<ul><li><ul><li><p>a</p></li></ul></li><li><p>b</p></li></ul>",
            f"<ol><li><ul><li>{_code('a\nb\n')}</li></ul></li></ol>",
            "<ul><li><ul><li><p>--</p></li></ul></li></ul>",
        ],
    )
    def test_order_in_an_item_is_kept(self, html: str) -> None:
        assert _round_trip(html) == html


class TestImageInText:
    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            (f"<p>{_IMG}<br>{_IMG}</p>", f"![a]({_IMAGE})\n![a]({_IMAGE})"),
            (f"<p>b{_IMG}c</p>", f"b![a]({_IMAGE})c"),
            (f"<ul><li><p>b {_IMG}</p></li></ul>", f"- b ![a]({_IMAGE})"),
            (f"<p>b {_LINKED_IMG}</p>", f"b [![a]({_IMAGE})]({_LINK})"),
            (f'<p style="text-align: center">{_IMG}</p>', f"->![a]({_IMAGE})<-"),
            # The forms of data.body: not self-closing, the attributes in any order, raw "<" and ">"
            (
                f'<p>b <img title="x > y" alt="<p>a</p>" width="1" src="{_IMAGE}?a=1&amp;b=2"></p>',
                f'b ![<p>a</p>]({_IMAGE}?a=1&b=2 "x > y")',
            ),
            (f'<p>b <img src="{_IMAGE}"></p>', f"b ![]({_IMAGE})"),
            # As for a linked image, an image alone becomes the figure when saved
            (f"<p>{_IMG}</p>", f"![a]({_IMAGE})"),
        ],
    )
    def test_markdown(self, html: str, expected: str) -> None:
        assert html_to_markdown(html) == expected

    @pytest.mark.parametrize("image", [_IMG, _LINKED_IMG, _IMG_WITH_SYMBOLS])
    @pytest.mark.parametrize(
        "block",
        [
            "<p>{}<br>{}</p>",
            "<p>b*{}*c</p>",
            "<p><strong>b{}</strong></p>",
            "<ul><li><p>{}</p></li><li><p>b {} c</p></li></ul>",
            "<ol><li><p>b<br>{}</p><ul><li><p>{}</p></li></ul></li></ol>",
            '<ul><li><p>{}</p><pre class="codeBlock"><code>b\n</code></pre></li></ul>',
            "<h2>b {}</h2>",
            '<p style="text-align: center">{}</p>',
            '<p style="text-align: right">b<br>{}</p>',
            '<p style="text-align: left">{} b</p>',
            "<figure><blockquote><p>b {}</p><p>{}<br>c</p></blockquote><figcaption></figcaption></figure>",
            # An image with the citation after it is one paragraph
            "<figure><blockquote><p>{}</p></blockquote><figcaption>b</figcaption></figure>",
        ],
    )
    def test_image_comes_back(self, block: str, image: str) -> None:
        html = block.replace("{}", image)

        assert _round_trip(html) == html
        assert _round_trip(html.replace(" />", ">")) == html

    @pytest.mark.parametrize(
        "html",
        [
            _image_figure() + f"<p>b {_IMG}</p>" + _image_figure(),
            _quote(_image_figure() + f"<p>b {_IMG}</p>"),
            # A loose list, the only one where markdown_to_html makes the figure or embed
            f"<ul><li><p>b</p></li><li>{_image_figure()}</li><li><p>c</p></li></ul>",
            f"<ul><li>{_image_figure()}<ul><li><p>b</p></li></ul></li></ul><p>c</p>",
            f'<ul><li><p>b</p></li><li><figure data-src="{_VIDEO}" embedded-service="youtube" '
            'contenteditable="false"></figure></li></ul>',
        ],
    )
    def test_figures_stay_figures(self, html: str) -> None:
        assert _round_trip(html) == html
