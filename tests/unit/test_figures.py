"""html_to_markdown converts a figure or refuses it, and keeps the size of a small image (Issue #475)."""

from __future__ import annotations

import re

import pytest

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_IMAGE = "https://assets.st-note.com/img/1700000000000-abcdefghij.png"
_LINK = "https://www.python.org/"
_VIDEO = "https://www.youtube.com/watch?v=NMHcEDcympM"
_SIZE = 'width="620" height="457"'
_IMG = f'<img src="{_IMAGE}" alt="a" {_SIZE}>'


def _without_ids(html: str) -> str:
    return re.sub(r'\s(?:name|id|embedded-content-key)="[^"]*"', "", html)


def _between(figure: str) -> str:
    return f"<p>b</p>{figure}<p>c</p>"


class TestForms:
    """Forms that lost the image, embed or quote before."""

    @pytest.mark.parametrize(
        ("figure", "expected"),
        [
            (f'<figure><img src="{_IMAGE}" {_SIZE}><figcaption>d</figcaption></figure>', f'![]({_IMAGE} "d")'),
            (f"<figure>{_IMG}</figure>", f"![a]({_IMAGE})"),
            (f'<figure>{_IMG}<figcaption class="e">d</figcaption></figure>', f'![a]({_IMAGE} "d")'),
            (f'<figure><a href="{_LINK}">{_IMG}</a></figure>', f"[![a]({_IMAGE})]({_LINK})"),
            (
                f'<figure><a href="{_LINK}">{_IMG}</a><figcaption class="e">d</figcaption></figure>',
                f'[![a]({_IMAGE} "d")]({_LINK})',
            ),
            (f'<figure><img {_SIZE} alt="a > d" src="{_IMAGE}"></figure>', f"![a > d]({_IMAGE})"),
            (
                f'<figure data-src="{_VIDEO}" embedded-service="youtube"><iframe src="x"></iframe></figure>',
                _VIDEO,
            ),
            ("<figure><blockquote><p>d</p></blockquote></figure>", "> d"),
            (
                '<figure><blockquote><p>d</p></blockquote><figcaption class="e">f</figcaption></figure>',
                "> d\n> — f",
            ),
            # An image of its own inside a quote without figcaption
            (f"<figure><blockquote><figure>{_IMG}</figure></blockquote></figure>", f"> ![a]({_IMAGE})"),
        ],
    )
    def test_markdown(self, figure: str, expected: str) -> None:
        assert html_to_markdown(_between(figure)) == f"b\n\n{expected}\n\nc"

    def test_figures_side_by_side_stay_apart(self) -> None:
        quote = "<figure><blockquote><p>{}</p></blockquote>{}</figure>"
        html = quote.format("a", "") + quote.format("b", "<figcaption>x</figcaption>") + f"<figure>{_IMG}</figure>"

        assert html_to_markdown(html) == f"> a\n\n> b\n> — x\n\n![a]({_IMAGE})"


class TestKeptAsHtml:
    """A figure without Markdown stays a line of HTML, so saving the article keeps it."""

    @pytest.mark.parametrize(
        "figure",
        [
            '<figure embedded-service="note-slide" embedded-content-key="k"></figure>',
            '<figure embedded-service="note-slide" embedded-content-key="k"><a href="u">a &lt;b&gt;</a></figure>',
            '<figure class="x" data-a="*b*"><video src="v" controls></video></figure>',
            '<figure><iframe src="v"></iframe><figcaption>d</figcaption></figure>',
            "<figure><img alt='a'></figure>",
            f"<figure>{_IMG}{_IMG}</figure>",
            f"<figure><div>{_IMG}</div><figcaption>d <strong>e</strong></figcaption></figure>",
            # What is converted on its own stays HTML inside such a figure
            f"<figure><figure>{_IMG}<figcaption>d</figcaption></figure><video></video></figure>",
            "<figure><figure><p>d</p></figure><video></video></figure>",
            "<figure><blockquote><p>d</p></blockquote><video></video></figure>",
            "<figure><blockquote><p>d</p><blockquote><p>e</p></blockquote></blockquote><video></video></figure>",
            '<figure><pre class="codeBlock"><code>d</code></pre><video></video></figure>',
        ],
    )
    @pytest.mark.parametrize(
        "html",
        [
            "<p>b</p>{}<p>c</p>",
            "{}{}",
            "<ul><li><p>b</p>{}</li><li><p>c</p></li></ul>",
            "<ol><li>{}<ul><li><p>b</p></li></ul></li></ol>",
            "<figure><blockquote><p>b</p>{}<p>c</p></blockquote><figcaption>d</figcaption></figure>",
        ],
    )
    def test_comes_back(self, figure: str, html: str) -> None:
        html = html.replace("{}", figure)

        markdown = html_to_markdown(html)

        assert figure in markdown
        back = markdown_to_html(markdown)
        assert re.sub(r'\s(?:name|id)="[^"]*"', "", back) == html
        assert html_to_markdown(back) == markdown

    def test_one_line_without_generated_ids(self) -> None:
        uuid = "01234567-89ab-cdef-0123-456789abcdef"
        html = f'<figure name="{uuid}" id="{uuid}">\n\n<video\nsrc="v"></video>\n<p id="{uuid}">a\n\nb</p></figure>'

        assert html_to_markdown(html) == '<figure> <video src="v"></video> <p>a b</p></figure>'

    def test_newlines_of_code_are_kept(self) -> None:
        html = '<figure><pre class="codeBlock"><code>a\n\nb\n</code></pre><video></video></figure>'

        markdown = html_to_markdown(html)

        assert "a&#10;&#10;b&#10;" in markdown
        assert "\n" not in markdown
        assert "a&#10;&#10;b&#10;" in markdown_to_html(markdown)

    def test_an_unclosed_figure_is_an_error(self) -> None:
        with pytest.raises(NoteAPIError, match="figure を Markdown に変換できません") as error:
            html_to_markdown("<p>b</p><figure><video></video><p>c</p>")

        assert error.value.code == ErrorCode.CONVERSION_FAILED
        assert "<figure" in str(error.value.details["fragment"])

    def test_a_figure_of_text_keeps_its_text(self) -> None:
        assert html_to_markdown("<figure><p>a</p></figure><p>b</p>") == "a\n\nb"

    def test_a_figure_written_in_code_is_text(self) -> None:
        html = '<pre class="codeBlock"><code>&lt;figure&gt;&lt;video&gt;\n</code></pre>'

        assert html_to_markdown(html) == "```\n<figure><video>\n```"


class TestImageOutsideParagraph:
    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            (f"<div>{_IMG}</div><p>b</p>", f"![a]({_IMAGE})\n\nb"),
            (f"<p>b</p>{_IMG}<p>c</p>", f"b\n\n![a]({_IMAGE})\n\nc"),
            (f'<div><a href="{_LINK}">{_IMG}</a></div>', f"[![a]({_IMAGE})]({_LINK})"),
            (f"<div>b <strong>c</strong> {_IMG} d*e*</div>", f"b **c** ![a]({_IMAGE}) d\\*e*"),
            (f"<ul><li><div>{_IMG}</div></li></ul>", f"- ![a]({_IMAGE})"),
            (f"<blockquote><div>{_IMG}</div></blockquote>", f"![a]({_IMAGE})"),
            (
                f"<figure><blockquote><div>{_IMG}</div></blockquote><figcaption></figcaption></figure>",
                f"> ![a]({_IMAGE})",
            ),
            (f"<figure><p>b {_IMG}</p></figure>", f"b ![a]({_IMAGE})"),
        ],
    )
    def test_is_kept(self, html: str, expected: str) -> None:
        assert html_to_markdown(html) == expected


_SMALL = 'width="300" height="900"'


class TestImageSize:
    """note.com shows an image in the width of its attribute (dev account, 2026-12-03).

    markdown_to_html writes 620, so an image with another width stays a line of HTML.
    """

    @pytest.mark.parametrize("width", ["620", "621", "1280"])
    def test_wide_image_is_markdown(self, width: str) -> None:
        html = f'<figure><img src="{_IMAGE}" alt="a" width="{width}" height="50"><figcaption></figcaption></figure>'

        assert html_to_markdown(html) == f"![a]({_IMAGE})"

    @pytest.mark.parametrize("size", [_SMALL, 'width="619"', 'height="900"', 'width="50%"', ""])
    @pytest.mark.parametrize("caption", ["", "d", f'<strong>d</strong> &lt;e&gt; <a href="{_LINK}">f</a>'])
    @pytest.mark.parametrize("is_linked", [False, True])
    def test_other_image_comes_back(self, size: str, caption: str, is_linked: bool) -> None:
        image = f'<img src="{_IMAGE}?a=1&amp;b=2" alt="&lt;a&gt; *b*"{" " if size else ""}{size}>'
        if is_linked:
            image = f'<a href="{_LINK}" target="_blank" rel="noopener">{image}</a>'
        figure = f"<figure>{image}<figcaption>{caption}</figcaption></figure>"

        markdown = html_to_markdown(_between(figure))

        assert markdown == f"b\n\n{figure}\n\nc"
        assert _without_ids(markdown_to_html(markdown)) == _between(figure)

    def test_only_what_the_figure_needs_is_written(self) -> None:
        html = (
            f'<figure name="1" id="1"><img name="2" {_SMALL} alt="a" src="{_IMAGE}" contenteditable="false" '
            'draggable="false"><figcaption>d\n\ne</figcaption></figure>'
        )

        assert html_to_markdown(html) == (
            f'<figure><img src="{_IMAGE}" alt="a" {_SMALL}><figcaption>d e</figcaption></figure>'
        )

    @pytest.mark.parametrize(
        "html",
        [
            "<ul><li><p>b</p>{}</li><li><p>c</p></li></ul>",
            "<ol><li>{}<ul><li><p>b</p></li></ul></li></ol><p>c</p>",
            "<figure><blockquote><p>b</p>{}<p>c</p></blockquote><figcaption>d</figcaption></figure>",
            "<h2>b</h2>{}{}<ul><li><p>c</p></li></ul>",
        ],
    )
    def test_between_other_blocks_comes_back(self, html: str) -> None:
        figure = f'<figure><img src="{_IMAGE}" alt="a" {_SMALL}><figcaption>e</figcaption></figure>'
        html = html.replace("{}", figure)

        assert _without_ids(markdown_to_html(html_to_markdown(html))) == html
