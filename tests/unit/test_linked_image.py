"""An image that is a link is kept in both conversions (Issue #460)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from note_mcp.utils.file_parser import parse_markdown_file, replace_local_image_path
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_IMAGE = "https://assets.st-note.com/img/1700000000000-abcdefghij.png"
_LINK = "https://www.python.org/"
_IMAGE_SIZE = 'width="620" height="457" contenteditable="false" draggable="false"'


def _html(markdown: str) -> str:
    """The HTML without the IDs that differ on each call."""
    return re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown))


def _figure(alt: str = "a", caption: str = "", href: str = _LINK, src: str = _IMAGE) -> str:
    """The form note.com's editor writes; the arguments are HTML text."""
    return (
        f'<figure><a href="{href}" target="_blank" rel="noopener"><img src="{src}" alt="{alt}" {_IMAGE_SIZE}></a>'
        f"<figcaption>{caption}</figcaption></figure>"
    )


class TestMarkdownToHtml:
    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (f"[![a]({_IMAGE})]({_LINK})", _figure()),
            (f'[![a]({_IMAGE} "CAP")]({_LINK})', _figure(caption="CAP")),
            (f"[![]({_IMAGE})]({_LINK})", _figure(alt="")),
            (f"[![**a** b]({_IMAGE})]({_LINK})", _figure(alt="a b")),
            (f"[![a]({_IMAGE})]({_LINK}?a=1&b=2)", _figure(href=f"{_LINK}?a=1&amp;b=2")),
            (f"""[![a "b"]({_IMAGE} 'C "D" <E>')]({_LINK})""", _figure("a &quot;b&quot;", "C &quot;D&quot; &lt;E&gt;")),
            (f"[![a]({_IMAGE})][x]\n\n[x]: {_LINK}", _figure()),
            (f"　[![a]({_IMAGE})]({_LINK})　", _figure()),
        ],
    )
    def test_paragraph_of_a_linked_image_is_the_figure_of_the_editor(self, markdown: str, expected: str) -> None:
        assert _html(markdown) == expected

    def test_title_of_the_link_is_dropped(self) -> None:
        assert _html(f'[![a]({_IMAGE} "CAP")]({_LINK} "x")') == _figure(caption="CAP")

    def test_figure_has_the_same_name_and_id(self) -> None:
        match = re.match(r'<figure name="([^"]+)" id="([^"]+)">', markdown_to_html(f"[![a]({_IMAGE})]({_LINK})"))

        assert match is not None
        assert match.group(1) == match.group(2)

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (f"b [![a]({_IMAGE})]({_LINK})", f'<p>b <a href="{_LINK}"><img src="{_IMAGE}" alt="a" /></a></p>'),
            (f"[![a]({_IMAGE}) b]({_LINK})", f'<p><a href="{_LINK}"><img src="{_IMAGE}" alt="a" /> b</a></p>'),
            (
                f"- [![a]({_IMAGE})]({_LINK})",
                f'<ul><li><p><a href="{_LINK}"><img src="{_IMAGE}" alt="a" /></a></p></li></ul>',
            ),
            (
                f"> [![a]({_IMAGE})]({_LINK})",
                f'<figure><blockquote><p><a href="{_LINK}"><img src="{_IMAGE}" alt="a" /></a></p></blockquote>'
                "<figcaption></figcaption></figure>",
            ),
            (
                f"->[![a]({_IMAGE})]({_LINK})<-",
                f'<p style="text-align: center"><a href="{_LINK}"><img src="{_IMAGE}" alt="a" /></a></p>',
            ),
        ],
    )
    def test_linked_image_elsewhere_stays_inline(self, markdown: str, expected: str) -> None:
        assert _html(markdown) == expected


class TestHtmlToMarkdown:
    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            (_figure(), f"[![a]({_IMAGE})]({_LINK})"),
            (_figure(caption="CAP"), f'[![a]({_IMAGE} "CAP")]({_LINK})'),
            (
                # The order of the attributes does not matter
                f'<figure name="1" id="1"><a rel="nofollow noopener" target="_blank" href="{_LINK}">'
                f'<img width="620" alt="a > b" src="{_IMAGE}"></a><figcaption>CAP</figcaption></figure>',
                f'[![a > b]({_IMAGE} "CAP")]({_LINK})',
            ),
            (
                f'<figure><a href="{_LINK}"><img src="{_IMAGE}" width="620"></a><figcaption></figcaption></figure>',
                f"[![]({_IMAGE})]({_LINK})",
            ),
            # What markdown_to_html wrote before
            (
                f'<p name="1" id="1"><a href="{_LINK}"><img src="{_IMAGE}" alt="a"></a></p>',
                f"[![a]({_IMAGE})]({_LINK})",
            ),
            (
                f'<p><a target="_blank" href="{_LINK}"><img alt="a" title="CAP" src="{_IMAGE}" /></a></p>',
                f'[![a]({_IMAGE} "CAP")]({_LINK})',
            ),
            (
                f'<p style="text-align: center"><a href="{_LINK}"><img src="{_IMAGE}" alt="a"></a></p>',
                f"->[![a]({_IMAGE})]({_LINK})<-",
            ),
        ],
    )
    def test_image_and_link_are_kept(self, html: str, expected: str) -> None:
        assert html_to_markdown(html) == expected

    def test_next_paragraph_is_separate(self) -> None:
        html = f"{_figure(caption='CAP')}<p>b</p>{_figure()}"

        assert html_to_markdown(html) == f'[![a]({_IMAGE} "CAP")]({_LINK})\n\nb\n\n[![a]({_IMAGE})]({_LINK})'

    def test_formatting_in_the_caption_is_written_as_for_other_images(self) -> None:
        caption = f'<strong>b</strong> <a href="{_LINK}">c</a>'
        image = f'<img src="{_IMAGE}" alt="a" {_IMAGE_SIZE}>'
        plain = html_to_markdown(f"<figure>{image}<figcaption>{caption}</figcaption></figure>")

        linked = html_to_markdown(_figure(caption=caption))

        assert linked == f"[{plain}]({_LINK})"

    def test_linked_image_in_a_list_item_is_kept(self) -> None:
        html = f'<ul><li><p><a href="{_LINK}"><img src="{_IMAGE}" alt="a"></a></p></li></ul>'

        assert html_to_markdown(html) == f"- [![a]({_IMAGE})]({_LINK})"


class TestRoundTrip:
    @pytest.mark.parametrize(
        "html",
        [
            _figure(),
            _figure(alt=""),
            _figure(caption="C &quot;D&quot; 'E' (F) \\ &lt;b&gt; &amp;copy; *g*"),
            _figure(alt="a] [b](c) ![d](e) *f* &quot;g&quot; &amp;amp; \\"),
            _figure(href=f"{_LINK}?a=1&amp;b=2&amp;copy=3"),
            _figure(href=f"{_LINK}a(b)c", src="https://example.com/a(b.png?c=1&amp;d=2"),
            _figure(href=f"{_LINK}a)b", src="https://example.com/a)b.png"),
            _figure() + _figure(caption="CAP"),
            f"<p>b</p>{_figure()}<p>c</p>",
            f"<h2>b</h2>{_figure()}<h3>c</h3>",
            f"<ul><li><p>b</p></li></ul>{_figure()}<ul><li><p>c</p></li></ul>",
            f"<ol><li><p>b</p></li></ol>{_figure()}<ol><li><p>c</p></li></ol>",
            "<figure><blockquote><p>b</p></blockquote><figcaption></figcaption></figure>"
            f"{_figure()}"
            "<figure><blockquote><p>c</p></blockquote><figcaption>d</figcaption></figure>",
            # The form a quote keeps
            f'<figure><blockquote><p>b</p><p><a href="{_LINK}"><img src="{_IMAGE}" alt="a" title="CAP" /></a></p>'
            "</blockquote><figcaption>d</figcaption></figure>",
        ],
    )
    def test_markdown_converts_back_to_the_same_html(self, html: str) -> None:
        assert _html(html_to_markdown(html)) == html

    def test_paragraph_saved_before_becomes_the_figure(self) -> None:
        html = f'<p><a href="{_LINK}"><img src="{_IMAGE}" alt="a"></a></p>'

        assert _html(html_to_markdown(html)) == _figure()


class TestLocalImage:
    def test_linked_local_image_is_detected_and_replaced(self, tmp_path: Path) -> None:
        file = tmp_path / "article.md"
        file.write_text(f'# T\n\n[![a](./x.png)]({_LINK})\n\n[![b](./y.png "CAP")]({_LINK})\n', encoding="utf-8")

        article = parse_markdown_file(file)
        body = article.body
        for image in article.local_images:
            body = replace_local_image_path(body, image.markdown_path, _IMAGE)

        assert [(image.markdown_path, image.alt_text) for image in article.local_images] == [
            ("./x.png", "a"),
            ("./y.png", "b"),
        ]
        assert _html(body) == _figure() + _figure(alt="b", caption="CAP")
