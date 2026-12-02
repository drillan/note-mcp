"""Unit tests for HTML to Markdown conversion utility.

Tests for html_to_markdown function that converts note.com HTML format back to Markdown.
"""

import html as html_lib
import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html


class TestHtmlToMarkdown:
    """Tests for html_to_markdown function."""

    # === Basic Conversion Tests ===

    def test_code_block_conversion(self) -> None:
        """Test converting code blocks to fenced markdown."""
        html = """<pre name="abc12345" id="abc12345" class="codeBlock"><code>def hello():
    print("Hello")</code></pre>"""
        result = html_to_markdown(html)
        assert "```" in result
        assert "def hello():" in result
        assert 'print("Hello")' in result

    def test_code_block_preserves_newlines(self) -> None:
        """Test that code blocks preserve internal newlines."""
        html = """<pre class="codeBlock"><code>line1
line2
line3</code></pre>"""
        result = html_to_markdown(html)
        assert "line1" in result
        assert "line2" in result
        assert "line3" in result
        # Verify newlines are preserved
        assert "line1\nline2\nline3" in result or "line1\nline2\nline3" in result.replace("\r\n", "\n")

    def test_heading_conversion(self) -> None:
        """Test converting headings (h1-h6) to markdown."""
        html = '<h1 name="abc" id="abc">Heading 1</h1>'
        result = html_to_markdown(html)
        assert "# Heading 1" in result

        html = '<h2 name="abc" id="abc">Heading 2</h2>'
        result = html_to_markdown(html)
        assert "## Heading 2" in result

        html = '<h3 name="abc" id="abc">Heading 3</h3>'
        result = html_to_markdown(html)
        assert "### Heading 3" in result

    def test_paragraph_conversion(self) -> None:
        """Test converting paragraphs."""
        html = '<p name="abc" id="abc">This is a paragraph.</p>'
        result = html_to_markdown(html)
        assert "This is a paragraph." in result
        assert "<p" not in result

    # === List Tests ===

    def test_unordered_list_conversion(self) -> None:
        """Test converting unordered lists."""
        html = """<ul name="abc" id="abc">
            <li><p name="def">Item 1</p></li>
            <li><p name="ghi">Item 2</p></li>
            <li><p name="jkl">Item 3</p></li>
        </ul>"""
        result = html_to_markdown(html)
        assert "- Item 1" in result
        assert "- Item 2" in result
        assert "- Item 3" in result

    def test_ordered_list_conversion(self) -> None:
        """Test converting ordered lists."""
        html = """<ol name="abc" id="abc">
            <li><p name="def">First</p></li>
            <li><p name="ghi">Second</p></li>
            <li><p name="jkl">Third</p></li>
        </ol>"""
        result = html_to_markdown(html)
        assert "1. First" in result
        assert "2. Second" in result
        assert "3. Third" in result

    def test_nested_list_conversion(self) -> None:
        """Test converting nested lists."""
        html = """<ul name="abc" id="abc">
            <li><p name="def">Item A</p>
                <ul name="nested">
                    <li><p name="sub1">Sub-item A1</p></li>
                    <li><p name="sub2">Sub-item A2</p></li>
                </ul>
            </li>
            <li><p name="ghi">Item B</p></li>
        </ul>"""
        result = html_to_markdown(html)
        assert "- Item A" in result
        assert "Sub-item A1" in result
        assert "Sub-item A2" in result
        assert "- Item B" in result
        # Nested items should be indented
        lines = result.strip().split("\n")
        sub_items = [line for line in lines if "Sub-item" in line]
        for line in sub_items:
            assert line.startswith("  ") or line.startswith("    ")

    # === Blockquote Tests ===

    def test_blockquote_conversion(self) -> None:
        """Test converting simple blockquotes."""
        html = """<figure name="abc" id="abc">
            <blockquote><p name="def">This is a quote</p></blockquote>
            <figcaption></figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert "> This is a quote" in result

    def test_blockquote_with_citation(self) -> None:
        """Test converting blockquotes with citation text."""
        html = """<figure name="abc" id="abc">
            <blockquote><p name="def">知識は力なり</p></blockquote>
            <figcaption>フランシス・ベーコン</figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert "> 知識は力なり" in result
        assert "フランシス・ベーコン" in result
        # Citation should be prefixed with em-dash
        assert "— フランシス・ベーコン" in result or "フランシス・ベーコン" in result

    def test_blockquote_with_citation_url(self) -> None:
        """Test converting blockquotes with citation link."""
        html = """<figure name="abc" id="abc">
            <blockquote><p name="def">引用テキスト</p></blockquote>
            <figcaption><a href="https://example.com">出典名</a></figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert "> 引用テキスト" in result
        assert "出典名" in result
        assert "https://example.com" in result

    def test_blockquote_multiline(self) -> None:
        """Test converting multiline blockquotes with <br> tags."""
        html = """<figure name="abc" id="abc">
            <blockquote><p name="def">Line 1<br>Line 2<br>Line 3</p></blockquote>
            <figcaption></figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert "> Line 1" in result
        assert "> Line 2" in result
        assert "> Line 3" in result

    # === Image Tests ===

    def test_image_conversion(self) -> None:
        """Test converting images."""
        html = """<figure name="abc" id="abc">
            <img src="https://example.com/image.png" alt="Alt text" width="620" height="457">
            <figcaption></figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert "![Alt text](https://example.com/image.png)" in result

    def test_image_with_caption(self) -> None:
        """Test converting images with caption."""
        html = """<figure name="abc" id="abc">
            <img src="https://example.com/image.png" alt="Alt text" width="620" height="457">
            <figcaption>Caption text</figcaption>
        </figure>"""
        result = html_to_markdown(html)
        assert '![Alt text](https://example.com/image.png "Caption text")' in result

    # === Inline Element Tests ===

    def test_link_conversion(self) -> None:
        """Test converting links."""
        html = '<p name="abc"><a href="https://example.com">Example</a></p>'
        result = html_to_markdown(html)
        assert "[Example](https://example.com)" in result

    def test_bold_conversion(self) -> None:
        """Test converting bold text."""
        html = '<p name="abc">This is <strong>bold</strong> text.</p>'
        result = html_to_markdown(html)
        assert "**bold**" in result

    def test_italic_conversion(self) -> None:
        """Test converting italic text."""
        html = '<p name="abc">This is <em>italic</em> text.</p>'
        result = html_to_markdown(html)
        assert "*italic*" in result

    def test_inline_code_conversion(self) -> None:
        """Test converting inline code."""
        html = '<p name="abc">Use <code>code</code> here.</p>'
        result = html_to_markdown(html)
        assert "`code`" in result

    # === Edge Case Tests ===

    def test_uuid_attributes_removed(self) -> None:
        """Test that UUID name/id attributes are removed."""
        html = '<p name="abc12345-6789-abcd-ef01-234567890abc" id="abc12345-6789-abcd-ef01-234567890abc">Text</p>'
        result = html_to_markdown(html)
        assert "abc12345-6789-abcd-ef01-234567890abc" not in result
        assert "Text" in result

    def test_html_entities_decoded(self) -> None:
        """Test that HTML entities are decoded."""
        html = '<p name="abc">&lt;tag&gt; &amp; &quot;quoted&quot;</p>'
        result = html_to_markdown(html)
        assert "<tag>" in result
        assert "&" in result
        assert '"quoted"' in result

    def test_empty_input(self) -> None:
        """Test empty input returns empty string."""
        assert html_to_markdown("") == ""
        assert html_to_markdown("   ") == ""
        assert html_to_markdown("\n\n") == ""

    def test_horizontal_rule_conversion(self) -> None:
        """Test converting horizontal rules."""
        html = '<hr name="abc" id="abc">'
        result = html_to_markdown(html)
        assert "---" in result

    # === Roundtrip Tests ===

    def test_roundtrip_simple(self) -> None:
        """Test that simple markdown survives roundtrip conversion.

        markdown -> html -> markdown should preserve meaning.
        """
        original = "# Heading\n\nThis is a paragraph."
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        assert "# Heading" in result or "Heading" in result
        assert "This is a paragraph" in result

    def test_roundtrip_complex(self) -> None:
        """Test that complex markdown survives roundtrip conversion."""
        original = """# Title

This is a **bold** and *italic* paragraph.

- Item 1
- Item 2

```
code block
```

> Quote text"""
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        # Key elements should be preserved
        assert "Title" in result
        assert "bold" in result
        assert "italic" in result
        assert "Item 1" in result
        assert "code block" in result
        assert "Quote" in result

    # === Real note.com HTML Pattern Tests ===

    def test_code_block_without_codeblock_class(self) -> None:
        """Test code block without class='codeBlock' (actual note.com format)."""
        html = """<pre name="abc"><code>
def hello():
    print("Hello")
```</code></pre>"""
        result = html_to_markdown(html)
        assert "```" in result
        assert "def hello():" in result
        assert 'print("Hello")' in result
        # Fence markers inside code should be removed
        lines = result.strip().split("\n")
        # Should have opening ```, code lines, closing ```
        assert lines[0] == "```"
        assert lines[-1] == "```"
        # No extra ``` in the middle
        middle_lines = lines[1:-1]
        assert not any(line.strip() == "```" for line in middle_lines)

    def test_code_block_with_remaining_fence_markers(self) -> None:
        """Test that remaining fence markers are properly cleaned."""
        html = """<pre><code>```python
x = 1
y = 2
```</code></pre>"""
        result = html_to_markdown(html)
        # Should have clean code block
        assert "x = 1" in result
        assert "y = 2" in result
        # Count fence markers - should be exactly 2 (opening and closing)
        fence_count = result.count("```")
        assert fence_count == 2, f"Expected 2 fence markers, got {fence_count}"

    def test_code_block_pre_without_code_tag(self) -> None:
        """Test <pre> without <code> tag (some note.com ProseMirror formats)."""
        html = """<pre>def hello():
    print("Hello")
</pre>"""
        result = html_to_markdown(html)
        # Should have fence markers
        assert "```" in result
        assert "def hello():" in result
        assert 'print("Hello")' in result
        # Count fence markers - should be exactly 2 (opening and closing)
        fence_count = result.count("```")
        assert fence_count == 2, f"Expected 2 fence markers, got {fence_count}"

    # Strikethrough tests - Issue #25

    def test_strikethrough_conversion(self) -> None:
        """Test converting strikethrough HTML to markdown."""
        html = '<p name="abc">This is <s>deleted</s> text.</p>'
        result = html_to_markdown(html)
        assert "~~deleted~~" in result

    def test_roundtrip_strikethrough(self) -> None:
        """Test strikethrough survives roundtrip conversion."""
        original = "This is ~~deleted~~ text."
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        assert "~~deleted~~" in result

    # TOC conversion tests - Issue #39

    def test_toc_element_to_markdown(self) -> None:
        """Test converting TOC HTML element back to [TOC] marker."""
        html = '<div class="p-TableOfContents">...</div>'
        result = html_to_markdown(html)
        assert "[TOC]" in result

    def test_toc_element_with_full_classname(self) -> None:
        """Test TOC element with note.com-style class names."""
        html = '<div class="p-editorTableOfContents__wrapper TableOfContents">...</div>'
        result = html_to_markdown(html)
        assert "[TOC]" in result

    def test_toc_element_preserves_surrounding_content(self) -> None:
        """Test TOC conversion preserves other content."""
        html = '<h1>Title</h1><div class="TableOfContents">...</div><h2>Section</h2>'
        result = html_to_markdown(html)
        assert "[TOC]" in result
        assert "# Title" in result
        assert "## Section" in result

    def test_toc_with_section_tag(self) -> None:
        """Test TOC element using section tag."""
        html = '<section class="TableOfContents">...</section>'
        result = html_to_markdown(html)
        assert "[TOC]" in result

    def test_toc_with_nav_tag(self) -> None:
        """Test TOC element using nav tag."""
        html = '<nav class="TableOfContents">...</nav>'
        result = html_to_markdown(html)
        assert "[TOC]" in result

    # Text alignment tests - Issue #40

    def test_text_align_center_to_markdown(self) -> None:
        """Test converting center-aligned HTML to markdown."""
        html = '<p name="abc" id="abc" style="text-align: center">中央寄せ</p>'
        result = html_to_markdown(html)
        assert "->中央寄せ<-" in result

    def test_text_align_right_to_markdown(self) -> None:
        """Test converting right-aligned HTML to markdown."""
        html = '<p name="abc" id="abc" style="text-align: right">右寄せ</p>'
        result = html_to_markdown(html)
        assert "->右寄せ" in result
        # Should NOT have closing marker
        assert "右寄せ<-" not in result

    def test_text_align_left_to_markdown(self) -> None:
        """Test converting left-aligned HTML to markdown."""
        html = '<p name="abc" id="abc" style="text-align: left">左寄せ</p>'
        result = html_to_markdown(html)
        assert "<-左寄せ" in result

    def test_text_align_with_bold_to_markdown(self) -> None:
        """Test converting aligned text with bold formatting."""
        html = '<p name="abc" id="abc" style="text-align: center"><strong>太字</strong>テキスト</p>'
        result = html_to_markdown(html)
        assert "->**太字**テキスト<-" in result

    def test_text_align_with_link_to_markdown(self) -> None:
        """Test converting aligned text with a link."""
        html = '<p name="abc" id="abc" style="text-align: center"><a href="https://example.com">リンク</a></p>'
        result = html_to_markdown(html)
        assert "->[リンク](https://example.com)<-" in result

    def test_roundtrip_text_align_center(self) -> None:
        """Test center alignment survives roundtrip conversion."""
        original = "->中央寄せテキスト<-"
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        assert "->中央寄せテキスト<-" in result

    def test_roundtrip_text_align_right(self) -> None:
        """Test right alignment survives roundtrip conversion."""
        original = "->右寄せテキスト"
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        # Note: right alignment doesn't have closing marker
        assert "->右寄せテキスト" in result
        assert "右寄せテキスト<-" not in result

    def test_roundtrip_text_align_left(self) -> None:
        """Test left alignment survives roundtrip conversion."""
        original = "<-左寄せテキスト"
        html = markdown_to_html(original)
        result = html_to_markdown(html)
        assert "<-左寄せテキスト" in result

    def test_text_align_default_not_converted(self) -> None:
        """Test that paragraphs without explicit alignment don't get markers."""
        html = '<p name="abc" id="abc">通常のテキスト</p>'
        result = html_to_markdown(html)
        assert "->" not in result
        assert "<-" not in result
        assert "通常のテキスト" in result


class TestListConversionCompleteness:
    """リストの数による上限を設けず、進まないときは例外で止める（Issue #282、FR-008）."""

    def test_more_than_100_top_level_lists_are_all_converted(self) -> None:
        html = "".join(f"<ul><li>item{i}</li></ul>" for i in range(105))

        result = html_to_markdown(html)

        for i in range(105):
            assert f"- item{i}" in result
        assert "<ul" not in result

    def test_no_progress_raises_with_location(self) -> None:
        from unittest.mock import patch

        from note_mcp.models import ErrorCode, NoteAPIError

        html = "<p>before</p><ul><li>stuck</li></ul>"

        # A converter that leaves the list in place simulates a conversion that makes no progress.
        with (
            patch(
                "note_mcp.utils.html_to_markdown._convert_list", side_effect=lambda content, **_: f"<ul>{content}</ul>"
            ),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            html_to_markdown(html)

        assert exc_info.value.code is ErrorCode.CONVERSION_FAILED
        assert "<ul><li>stuck</li></ul>" in exc_info.value.message
        assert "位置" in exc_info.value.message


def _attrs(n: int) -> str:
    """name/id attributes as note.com stores them."""
    return f'name="00000000-0000-4000-8000-{n:012d}" id="00000000-0000-4000-8000-{n:012d}"'


def _embed_figure(n: int, url: str, service: str) -> str:
    return (
        f'<figure {_attrs(n)} data-src="{url}" embedded-service="{service}" '
        f'embedded-content-key="emb0123456789ab" contenteditable="false"></figure>'
    )


class TestNoteStoredContentIsKept:
    """Issue #295: HTML stored by note.com converts to Markdown without losing content."""

    @pytest.mark.parametrize(
        ("url", "service"),
        [
            ("https://www.youtube.com/watch?v=NMHcEDcympM", "youtube"),
            ("https://x.com/patraqushe/status/1326880858007990275", "twitter"),
            ("https://note.com/drillan/n/n7379c02632c9", "note"),
            ("https://gist.github.com/drillan/71aab0a37b413be66bedf6c011d7cd37", "gist"),
        ],
    )
    def test_embed_becomes_url_line(self, url: str, service: str) -> None:
        html = f"<p {_attrs(1)}>前</p>{_embed_figure(2, url, service)}<p {_attrs(3)}>後</p>"

        assert html_to_markdown(html) == f"前\n\n{url}\n\n後"

    def test_embed_url_with_query_is_unescaped(self) -> None:
        html = _embed_figure(1, "https://www.youtube.com/watch?v=NMHcEDcympM&amp;t=10", "youtube")

        assert html_to_markdown(html) == "https://www.youtube.com/watch?v=NMHcEDcympM&t=10"

    def test_stock_embeds_become_stock_notation(self) -> None:
        html = _embed_figure(1, "https://money.note.com/companies/7203", "oembed") + _embed_figure(
            2, "https://money.note.com/us-companies/AAPL", "oembed"
        )

        assert html_to_markdown(html) == "^7203\n\n$AAPL"

    def test_table_of_contents_element_becomes_toc_marker(self) -> None:
        html = f"<table-of-contents {_attrs(1)}></table-of-contents><h2 {_attrs(2)}>はじめに</h2>"

        assert html_to_markdown(html) == "[TOC]\n\n## はじめに"

    def test_angle_brackets_in_code_block_are_kept(self) -> None:
        html = (
            f'<pre {_attrs(1)} class="codeBlock"><code>print("&lt;hello&gt;")\nif a &lt; b &amp;&amp; c &gt; d:\n'
            "</code></pre>"
        )

        assert html_to_markdown(html) == '```\nprint("<hello>")\nif a < b && c > d:\n```'

    def test_consecutive_aligned_paragraphs_stay_separate(self) -> None:
        html = (
            f'<p style="text-align: center" {_attrs(1)}>中央寄せ</p>'
            f'<p style="text-align: right" {_attrs(2)}>右寄せ</p>'
            f'<p style="text-align: left" {_attrs(3)}>左寄せ</p>'
        )

        assert html_to_markdown(html) == "->中央寄せ<-\n\n->右寄せ\n\n<-左寄せ"

    def test_list_item_without_paragraph_is_kept(self) -> None:
        # Stored by note.com for a nested list sent before Issue #296
        html = (
            f"<ul {_attrs(1)}><li><p {_attrs(2)}>みかん</p><ul {_attrs(3)}>"
            f"<li>温州みかん<p></p></li><li><p {_attrs(4)}>伊予柑</p></li></ul></li></ul>"
        )

        assert html_to_markdown(html) == "- みかん\n  - 温州みかん\n  - 伊予柑"

    @pytest.mark.parametrize(
        "item",
        [
            # Stored by note.com for <li><p><pre>...</pre></p></li> (before Issue #296)
            f'<li><p {_attrs(2)}></p><pre {_attrs(3)} class="codeBlock"><code>code first\n</code></pre><p></p></li>',
            # Sent after Issue #296
            f'<li><pre {_attrs(3)} class="codeBlock"><code>code first\n</code></pre></li>',
        ],
    )
    def test_list_item_starting_with_code_block_is_kept(self, item: str) -> None:
        html = f"<ul {_attrs(1)}><li><p {_attrs(4)}>前</p></li>{item}<li><p {_attrs(5)}>後</p></li></ul>"

        assert html_to_markdown(html) == "- 前\n- ```\n  code first\n  ```\n- 後"


# Attributes that carry content; element IDs and sizes differ between note.com and markdown_to_html
_CONTENT_ATTRIBUTES = ("data-src", "src", "alt", "style")
_TAG_WITH_ATTRIBUTES = re.compile(r"<(/?[a-zA-Z][a-zA-Z0-9-]*)([^>]*?)\s*/?>")
_ATTRIBUTE = re.compile(r'([a-zA-Z-]+)="([^"]*)"')


def _structure(html: str) -> str:
    """The HTML with only the attributes that carry content."""

    def keep_content_attributes(match: re.Match[str]) -> str:
        kept = "".join(
            f' {name}="{value}"' for name, value in _ATTRIBUTE.findall(match.group(2)) if name in _CONTENT_ATTRIBUTES
        )
        return f"<{match.group(1)}{kept}>"

    return _TAG_WITH_ATTRIBUTES.sub(keep_content_attributes, html)


_LIST = f"<ul {_attrs(1)}><li><p {_attrs(2)}>項目 1</p></li><li><p {_attrs(3)}>項目 2</p></li></ul>"
_LIST_MARKDOWN = "- 項目 1\n- 項目 2"


class TestBlockAfterListIsKept:
    """Issue #328: a blank line separates a list from the next block, so the block survives a round trip."""

    @pytest.mark.parametrize(
        ("block", "block_markdown"),
        [
            pytest.param(
                _embed_figure(4, "https://www.youtube.com/watch?v=NMHcEDcympM", "youtube"),
                "https://www.youtube.com/watch?v=NMHcEDcympM",
                id="embed",
            ),
            pytest.param(_embed_figure(4, "https://money.note.com/companies/7203", "oembed"), "^7203", id="stock"),
            pytest.param(f"<p {_attrs(4)}>段落</p>", "段落", id="paragraph"),
            pytest.param(
                f'<figure {_attrs(4)}><img src="https://example.com/a.png" alt="画像" width="620" height="457" '
                'contenteditable="false" draggable="false"><figcaption></figcaption></figure>',
                "![画像](https://example.com/a.png)",
                id="image",
            ),
            pytest.param(f"<table-of-contents {_attrs(4)}></table-of-contents>", "[TOC]", id="toc"),
            pytest.param(f'<p style="text-align: center" {_attrs(4)}>中央</p>', "->中央<-", id="text_align"),
            pytest.param(f"<h2 {_attrs(4)}>見出し</h2>", "## 見出し", id="heading"),
            pytest.param(
                f"<figure {_attrs(4)}><blockquote><p {_attrs(5)}>引用</p></blockquote>"
                "<figcaption></figcaption></figure>",
                "> 引用",
                id="blockquote",
            ),
            pytest.param(
                f'<pre {_attrs(4)} class="codeBlock"><code>x = 1\n</code></pre>', "```\nx = 1\n```", id="code_block"
            ),
            pytest.param(
                f"<ol {_attrs(4)}><li><p {_attrs(5)}>一</p></li><li><p {_attrs(6)}>二</p></li></ol>",
                "1. 一\n2. 二",
                id="ordered_list",
            ),
        ],
    )
    def test_block_after_list_round_trips(self, block: str, block_markdown: str) -> None:
        html = _LIST + block

        markdown = html_to_markdown(html)

        assert markdown == f"{_LIST_MARKDOWN}\n\n{block_markdown}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_paragraph_after_nested_list_round_trips(self) -> None:
        html = (
            f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p><ul {_attrs(3)}><li><p {_attrs(4)}>b</p></li></ul></li></ul>"
            f"<p {_attrs(5)}>段落</p>"
        )

        markdown = html_to_markdown(html)

        assert markdown == "- a\n  - b\n\n段落"
        assert _structure(markdown_to_html(markdown)) == _structure(html)


class TestLineBreakIsKept:
    """Issue #335: <br> inside a paragraph or list item comes back as a line break.

    markdown_to_html turns a line break inside a paragraph into <br>, as
    note.com's editor sends it, so the Markdown must keep the break to
    convert back to the same HTML.
    """

    def test_paragraph_br_becomes_line_break(self) -> None:
        # The body note.com's editor sent (Issue #335, dev account, 2026-12-02)
        html = f"<p {_attrs(1)}>1行目<br>2行目</p><p {_attrs(2)}>A行<br>B行</p>"

        markdown = html_to_markdown(html)

        assert markdown == "1行目\n2行目\n\nA行\nB行"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_list_item_br_becomes_indented_line_break(self) -> None:
        html = (
            f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<br>b</p>"
            f"<ul {_attrs(3)}><li><p {_attrs(4)}>c<br>d</p></li></ul></li></ul>"
        )

        markdown = html_to_markdown(html)

        assert markdown == "- a\n  b\n  - c\n    d"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_ordered_list_item_br_round_trips(self) -> None:
        html = f"<ol {_attrs(1)}><li><p {_attrs(2)}>a<br>b</p></li></ol>"

        markdown = html_to_markdown(html)

        # Indent matches the width of "1. " so a second paragraph stays in the item (#415)
        assert markdown == "1. a\n   b"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_empty_editor_paragraph_is_dropped(self) -> None:
        html = f"<p {_attrs(1)}>D1</p><p {_attrs(2)}><br></p><p {_attrs(3)}>D2</p>"

        assert html_to_markdown(html) == "D1\n\nD2"


class TestBrContinuationRoundTrip:
    """Issue #415: lines after <br> that look like Markdown blocks stay text."""

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<br>- b</p></li></ul>",
                "- a\n  \\- b",
                id="ul-dash",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a<br>- b</p></li></ol>",
                "1. a\n   \\- b",
                id="ol-dash",
            ),
            pytest.param(
                f"<p {_attrs(1)}>a<br>- b</p>",
                "a\n\\- b",
                id="paragraph-dash",
            ),
            pytest.param(
                f"<p {_attrs(1)}>a<br>1. b</p>",
                "a\n1\\. b",
                id="paragraph-ordered",
            ),
            pytest.param(
                f"<p {_attrs(1)}>a<br>> b</p>",
                "a\n\\> b",
                id="paragraph-blockquote",
            ),
            pytest.param(
                f"<p {_attrs(1)}>a<br># b</p>",
                "a\n\\# b",
                id="paragraph-heading",
            ),
            pytest.param(
                f"<p {_attrs(1)}>a<br>^7203</p>",
                "a\n\\^7203",
                id="paragraph-stock",
            ),
        ],
    )
    def test_line_after_br_that_looks_like_a_block_stays_text(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        # markdown_to_html escapes ">" as "&gt;" in text; the characters match after unescape
        assert html_lib.unescape(_structure(markdown_to_html(result))) == html_lib.unescape(_structure(html))


class TestOrderedListSecondParagraphRoundTrip:
    """Issue #415: a second paragraph in an ordered item stays inside the item."""

    def test_second_paragraph_uses_marker_width_indent(self) -> None:
        html = f"<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><p {_attrs(3)}>b</p></li></ol>"

        markdown = html_to_markdown(html)

        assert markdown == "1. a\n\n   b"
        assert _structure(markdown_to_html(markdown)) == _structure(html)


class TestAlignedParagraphBrRoundTrip:
    """Issue #415: <br> inside an aligned paragraph survives the round trip."""

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                f'<p style="text-align: center" {_attrs(1)}>a<br>b</p>',
                "->a<br>b<-",
                id="center",
            ),
            pytest.param(
                f'<p style="text-align: right" {_attrs(1)}>a<br>b</p>',
                "->a<br>b",
                id="right",
            ),
            pytest.param(
                f'<p style="text-align: left" {_attrs(1)}>a<br>b</p>',
                "<-a<br>b",
                id="left",
            ),
        ],
    )
    def test_aligned_paragraph_keeps_br(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html)
