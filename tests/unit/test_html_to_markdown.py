"""Unit tests for HTML to Markdown conversion utility.

Tests for html_to_markdown function that converts note.com HTML format back to Markdown.
"""

import re
from html import unescape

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

    @pytest.mark.parametrize(
        ("html", "expected"),
        [
            # Issue #420: <del> and <strike> were dropped, leaving only their text
            ("<p>a<del>「b」</del>c</p>", "a~~「b」~~c"),
            ("<p><del>x</del></p>", "~~x~~"),
            ("<p>a<DEL>b</DEL>c</p>", "a~~b~~c"),
            ("<p>a<strike>「b」</strike>c</p>", "a~~「b」~~c"),
            ("<p><strike>x</strike></p>", "~~x~~"),
            ("<p>a<s>b</s>c</p>", "a~~b~~c"),
        ],
    )
    def test_strikethrough_tags(self, html: str, expected: str) -> None:
        """<s>, <del> and <strike> all become ~~."""
        assert html_to_markdown(html) == expected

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

        # Adjacent lists alternate their marker (Issue #331)
        assert result.split("\n\n") == [f"{'-*'[i % 2]} item{i}" for i in range(105)]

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

        assert markdown == "1. a\n   b"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_empty_editor_paragraph_is_dropped(self) -> None:
        html = f"<p {_attrs(1)}>D1</p><p {_attrs(2)}><br></p><p {_attrs(3)}>D2</p>"

        assert html_to_markdown(html) == "D1\n\nD2"


_YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"

# (text of a line as note.com stores it, the line html_to_markdown writes in a
# top-level paragraph, the line it writes in a list item or quote).
# CommonMark reads its block markers everywhere, so they are escaped in both.
# markdown_to_html reads its line notations only at column 0, not in a list
# item or quote, so there they are left as written for the reader.
_BLOCK_MARKER_LINES = [
    pytest.param("- b", "\\- b", "\\- b", id="bullet-hyphen"),
    pytest.param("+ b", "\\+ b", "\\+ b", id="bullet-plus"),
    pytest.param("* b", "\\* b", "\\* b", id="bullet-asterisk"),
    pytest.param("-", "\\-", "\\-", id="bullet-empty"),
    pytest.param("1. b", "1\\. b", "1\\. b", id="ordered-dot"),
    pytest.param("1) b", "1\\) b", "1\\) b", id="ordered-paren"),
    pytest.param("2026. b", "2026\\. b", "2026\\. b", id="ordered-not-one"),
    pytest.param("&gt; b", "\\> b", "\\> b", id="blockquote"),
    pytest.param("# b", "\\# b", "\\# b", id="atx-heading"),
    pytest.param("### b", "\\### b", "\\### b", id="atx-heading-3"),
    pytest.param("---", "\\---", "\\---", id="thematic-break-hyphen"),
    pytest.param("***", "\\***", "\\***", id="thematic-break-asterisk"),
    pytest.param("_ _ _", "\\_ _ _", "\\_ _ _", id="thematic-break-underscore"),
    pytest.param("===", "\\===", "\\===", id="setext-underline"),
    pytest.param("=", "\\=", "\\=", id="setext-underline-one"),
    pytest.param("```", "\\```", "\\```", id="fence-backtick"),
    pytest.param("~~~", "\\~~~", "\\~~~", id="fence-tilde"),
    pytest.param("&lt;div&gt;", "\\<div>", "\\<div>", id="html-block"),
    pytest.param("&lt;/div&gt;", "\\</div>", "\\</div>", id="html-block-closing-tag"),
    pytest.param("&lt;!-- a --&gt;", "\\<!-- a -->", "\\<!-- a -->", id="html-block-comment"),
    pytest.param("[a]: http://x", "\\[a]: http://x", "\\[a]: http://x", id="link-reference-definition"),
    pytest.param("[TOC]", "\\[TOC]", "[TOC]", id="toc"),
    pytest.param("-&gt;b&lt;-", "\\->b<-", "->b<-", id="align-center"),
    pytest.param("-&gt;b", "\\->b", "->b", id="align-right"),
    pytest.param("&lt;-b", "\\<-b", "<-b", id="align-left"),
    pytest.param("^7203", "\\^7203", "^7203", id="stock-jp"),
    pytest.param("$AAPL", "\\$AAPL", "$AAPL", id="stock-us"),
    pytest.param(_YOUTUBE_URL, _YOUTUBE_URL.replace(":", "\\:", 1), _YOUTUBE_URL, id="embed-url"),
]


class TestBlockMarkerIsEscaped:
    """Issue #415: a line whose text starts like a Markdown block stays text in the round trip.

    The line after a <br> (and the first line of a paragraph, list item or
    quote) used to be written as is, so markdown_to_html read it as a list,
    quote, heading, embed and so on.
    """

    @pytest.mark.parametrize(("text", "top_level", "nested"), _BLOCK_MARKER_LINES)
    def test_line_after_br_in_paragraph(self, text: str, top_level: str, nested: str) -> None:
        html = f"<p {_attrs(1)}>a<br>{text}</p>"

        markdown = html_to_markdown(html)

        assert markdown == f"a\n{top_level}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(("text", "top_level", "nested"), _BLOCK_MARKER_LINES)
    def test_first_line_of_paragraph(self, text: str, top_level: str, nested: str) -> None:
        html = f"<p {_attrs(1)}>{text}<br>a</p>"

        markdown = html_to_markdown(html)

        assert markdown == f"{top_level}\na"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(("text", "top_level", "nested"), _BLOCK_MARKER_LINES)
    def test_line_after_br_in_bullet_item(self, text: str, top_level: str, nested: str) -> None:
        html = f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<br>{text}</p></li></ul>"

        markdown = html_to_markdown(html)

        assert markdown == f"- a\n  {nested}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(("text", "top_level", "nested"), _BLOCK_MARKER_LINES)
    def test_first_line_of_ordered_item(self, text: str, top_level: str, nested: str) -> None:
        html = f"<ol {_attrs(1)}><li><p {_attrs(2)}>{text}</p></li></ol>"

        markdown = html_to_markdown(html)

        assert markdown == f"1. {nested}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(("text", "top_level", "nested"), _BLOCK_MARKER_LINES)
    def test_line_after_br_in_blockquote(self, text: str, top_level: str, nested: str) -> None:
        html = _quote_figure(f"<p {_attrs(2)}>a<br>{text}</p>")

        markdown = html_to_markdown(html)

        assert markdown == f"> a\n> {nested}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_editor_list_item_with_hyphen_line(self) -> None:
        # The DOM note.com's editor made for "1. 番号1", Shift+Enter, "- 続き" (#415 comment, 2026-12-02)
        html = (
            f'<ol {_attrs(1)} data-start="1"><li><p {_attrs(2)}>番号1<br>- 続き</p></li>'
            f"<li><p {_attrs(3)}>番号2</p></li></ol>"
        )

        markdown = html_to_markdown(html)

        assert markdown == "1. 番号1\n   \\- 続き\n2. 番号2"
        assert _structure(markdown_to_html(markdown)) == _structure(html.replace(' data-start="1"', ""))

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(f"<p {_attrs(1)}>a<br><strong>- b</strong></p>", "a\n**- b**", id="bold-paragraph"),
            pytest.param(
                f"<figure {_attrs(1)}><blockquote><p {_attrs(2)}>a<br><strong>- b</strong></p></blockquote>"
                "<figcaption></figcaption></figure>",
                "> a\n> **- b**",
                id="bold-blockquote",
            ),
            pytest.param(f"<p {_attrs(1)}>a<br>#b</p>", "a\n#b", id="hash-without-space"),
            pytest.param(f"<p {_attrs(1)}>a<br>-b</p>", "a\n-b", id="hyphen-without-space"),
            pytest.param(f"<p {_attrs(1)}>a<br>1.b</p>", "a\n1.b", id="number-without-space"),
            pytest.param(f"<p {_attrs(1)}>a<br>b - c</p>", "a\nb - c", id="marker-inside-line"),
        ],
    )
    def test_line_not_read_as_block_is_not_escaped(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)


class TestOrderedListContinuationIndent:
    """Issue #415: an ordered item's later lines are indented to the width of its marker.

    Indented by 2, as for "- ", they fell short of the content column of
    "1. " (3) and left the item.
    """

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><p {_attrs(3)}>b</p></li></ol>",
                "1. a\n\n   b",
                id="second-paragraph",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a<br>b</p></li></ol>",
                "1. a\n   b",
                id="line-break",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><ul {_attrs(3)}><li><p {_attrs(4)}>b</p></li></ul></li></ol>",
                "1. a\n   - b",
                id="nested-bullet-list",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><ol {_attrs(3)}><li><p {_attrs(4)}>b</p>"
                f"<p {_attrs(5)}>c</p></li></ol></li></ol>",
                "1. a\n   1. b\n\n      c",
                id="nested-ordered-list",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p><ol {_attrs(3)}><li><p {_attrs(4)}>b</p>"
                f"<p {_attrs(5)}>c</p></li></ol></li></ul>",
                "- a\n  1. b\n\n     c",
                id="ordered-in-bullet",
            ),
            pytest.param(
                f'<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><pre {_attrs(3)} class="codeBlock"><code>x\n</code></pre>'
                "</li></ol>",
                "1. a\n\n   ```\n   x\n   ```",
                id="code-block",
            ),
            pytest.param(
                f"<ol {_attrs(1)}>"
                + "".join(f"<li><p {_attrs(n + 2)}>{n}</p></li>" for n in range(1, 10))
                + f"<li><p {_attrs(20)}>10</p><p {_attrs(21)}>x</p></li></ol>",
                "\n".join(f"{n}. {n}" for n in range(1, 10)) + "\n10. 10\n\n    x",
                id="tenth-item",
            ),
        ],
    )
    def test_round_trip(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)


def _bullet(n: int, content: str) -> str:
    """A one-item bullet list."""
    return f"<ul {_attrs(n)}><li><p {_attrs(n + 1)}>{content}</p></li></ul>"


def _ordered(n: int, content: str) -> str:
    """A one-item ordered list."""
    return f"<ol {_attrs(n)}><li><p {_attrs(n + 1)}>{content}</p></li></ol>"


class TestAdjacentLists:
    """Issue #331: adjacent lists of one type alternate their marker, so they stay separate lists.

    CommonMark continues a list over a blank line while its marker stays the same.
    """

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                _bullet(1, "a") + _bullet(3, "b") + _bullet(5, "c"),
                "- a\n\n* b\n\n- c",
                id="bullet",
            ),
            pytest.param(
                _ordered(1, "a") + _ordered(3, "b") + _ordered(5, "c"),
                "1. a\n\n1) b\n\n1. c",
                id="ordered",
            ),
            pytest.param(
                # The editor's DOM (2026-12-02, #331 comment)
                '<ol data-start="1"><li><p>c</p></li></ol>'
                '<ol data-start="1" class="orderedList"><li><p>d</p></li></ol>',
                "1. c\n\n1) d",
                id="ordered-editor-dom",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p>{_bullet(3, 'b')}{_bullet(5, 'c')}"
                f"{_ordered(7, 'd')}{_ordered(9, 'e')}</li></ul>",
                "- a\n  - b\n  * c\n  1. d\n  1) e",
                id="nested",
            ),
            pytest.param(
                _ordered(1, "a") + f"<ol {_attrs(3)}><li><p {_attrs(4)}>b<br>c</p><p {_attrs(5)}>d</p>"
                f"{_ordered(6, 'e')}</li><li><p {_attrs(8)}>f</p></li></ol>",
                "1. a\n\n1) b\n   c\n\n   d\n   1. e\n2) f",
                id="item-content-of-second-ordered",
            ),
            pytest.param(
                _bullet(1, "a")
                + f'<ul {_attrs(3)}><li><pre {_attrs(4)} class="codeBlock"><code>x\ny\n</code></pre></li></ul>',
                "- a\n\n* ```\n  x\n  y\n  ```",
                id="code-block-in-second-bullet",
            ),
            pytest.param(
                _ordered(1, "a")
                + f'<ol {_attrs(3)}><li><pre {_attrs(4)} class="codeBlock"><code>x\ny\n</code></pre></li></ol>',
                "1. a\n\n1) ```\n   x\n   y\n   ```",
                id="code-block-in-second-ordered",
            ),
        ],
    )
    def test_round_trip(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(
        "dropped",
        [
            pytest.param("\n", id="whitespace"),
            pytest.param("<p><br></p>", id="empty-editor-paragraph"),
            pytest.param("<ul></ul>", id="empty-list"),
        ],
    )
    def test_lists_separated_only_by_dropped_content(self, dropped: str) -> None:
        # Nothing of it is in the Markdown, so the lists are adjacent there
        assert html_to_markdown(_ordered(1, "a") + dropped + _ordered(3, "b")) == "1. a\n\n1) b"

    def test_nested_empty_list_between_lists(self) -> None:
        html = f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p>{_ordered(3, 'b')}<ul></ul>{_ordered(5, 'c')}</li></ul>"

        assert html_to_markdown(html) == "- a\n  1. b\n\n  1) c"

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                _ordered(1, "a") + f"<p {_attrs(3)}>p</p>" + _ordered(4, "b"), "1. a\n\np\n\n1. b", id="paragraph"
            ),
            pytest.param(_bullet(1, "a") + "<hr>" + _bullet(3, "b"), "- a\n\n---\n\n- b", id="horizontal-rule"),
            pytest.param(
                _bullet(1, "a") + f'<pre {_attrs(3)} class="codeBlock"><code>x\n</code></pre>' + _bullet(4, "b"),
                "- a\n\n```\nx\n```\n\n- b",
                id="code-block",
            ),
            pytest.param(
                _bullet(1, "a") + _ordered(3, "b") + _bullet(5, "c") + _ordered(7, "d"),
                "- a\n\n1. b\n\n- c\n\n1. d",
                id="other-list-type",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p>{_bullet(3, 'b')}</li>"
                f"<li><p {_attrs(5)}>c</p>{_bullet(6, 'd')}</li></ul>",
                "- a\n  - b\n- c\n  - d",
                id="nested-in-different-items",
            ),
        ],
    )
    def test_lists_not_adjacent_keep_their_marker(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown

    @pytest.mark.parametrize(
        ("content", "item_markdown"),
        [
            pytest.param("<strong>a</strong>", "**a**", id="bold"),
            pytest.param("<em>a</em>", "*a*", id="italic"),
            pytest.param("あ<strong>「掴んだ」</strong>い", "あ**「掴んだ」**い", id="cjk-emphasis"),
            pytest.param("<strong>「掴んだ」</strong>い", "**「掴んだ」**い", id="cjk-emphasis-at-start"),
            pytest.param("* a", "\\* a", id="text-bullet"),
            pytest.param("***", "\\***", id="text-thematic-break"),
            # "* **" is a thematic break together with the marker, "- **" is not
            pytest.param("**", "\\**", id="text-two-asterisks"),
            pytest.param("**<br>b", "\\**\n  b", id="text-two-asterisks-first-line"),
        ],
    )
    def test_asterisk_marker_before_asterisks(self, content: str, item_markdown: str) -> None:
        html = _bullet(1, "a") + _bullet(3, content)

        markdown = html_to_markdown(html)

        assert markdown == f"- a\n\n* {item_markdown}"
        assert _structure(markdown_to_html(markdown)) == _structure(html)


_GITHUB_URL = "https://github.com/drillan/note-mcp"


class TestInlineElementsInListItem:
    """Issue #422: bold, italic, links, strikethrough and inline code in a list item keep their Markdown.

    The item's tags used to be stripped before inline elements were
    converted, so only their text was left and a link lost its URL.
    _structure drops href, so the Markdown is checked for the URL.
    """

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}><strong>a</strong> b<br><em>c</em></p></li></ul>",
                "- **a** b\n  *c*",
                id="bold-italic-br",
            ),
            pytest.param(
                f'<ol {_attrs(1)}><li><p {_attrs(2)}><a href="{_GITHUB_URL}">x</a>'
                " と <s>y</s> と <code>z</code></p></li></ol>",
                f"1. [x]({_GITHUB_URL}) と ~~y~~ と `z`",
                id="ordered-link-strike-code",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a</p>"
                f"<ol {_attrs(3)}><li><p {_attrs(4)}><strong>b</strong> と <em>c</em></p></li></ol></li></ul>",
                "- a\n  1. **b** と *c*",
                id="nested",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}>a</p><p {_attrs(3)}><em>b</em> と <code>c</code></p></li></ol>",
                "1. a\n\n   *b* と `c`",
                id="second-paragraph",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}><strong>a</strong></p>"
                f'<pre {_attrs(3)} class="codeBlock"><code>code\n</code></pre></li></ul>',
                "- **a**\n\n  ```\n  code\n  ```",
                id="with-code-block",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}><strong>｜重要《じゅうよう》</strong>な情報</p></li></ul>",
                "- **｜重要《じゅうよう》**な情報",
                id="ruby-in-bold",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>あ<strong>「掴んだ」</strong>い</p></li>"
                f"<li><p {_attrs(3)}>あ<s>「掴んだ」</s>い</p></li></ul>",
                "- あ**「掴んだ」**い\n- あ~~「掴んだ」~~い",
                id="cjk-emphasis",
            ),
        ],
    )
    def test_round_trip(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<br><strong>- b</strong></p></li></ul>",
                "- a\n  **- b**",
                id="bold-hyphen-after-br",
            ),
            pytest.param(
                f"<ul {_attrs(1)}><li><p {_attrs(2)}><strong>1. a</strong></p></li></ul>",
                "- **1. a**",
                id="bold-ordered-marker",
            ),
            pytest.param(
                f"<ol {_attrs(1)}><li><p {_attrs(2)}><code>&gt; a</code></p></li></ol>",
                "1. `> a`",
                id="code-quote-marker",
            ),
        ],
    )
    def test_marker_inside_inline_element_is_not_escaped(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_marker_after_inline_element_is_escaped(self) -> None:
        # The line still starts with a block marker once its tags are gone
        html = f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<br>- <strong>b</strong></p></li></ul>"

        markdown = html_to_markdown(html)

        assert markdown == "- a\n  \\- **b**"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    @pytest.mark.parametrize("tag", ["del", "strike"])
    def test_other_strikethrough_tags_become_tildes(self, tag: str) -> None:
        html = f"<ul {_attrs(1)}><li><p {_attrs(2)}>a<{tag}>b</{tag}>c</p></li></ul>"

        assert html_to_markdown(html) == "- a~~b~~c"


class TestAlignedLineBreak:
    """Issue #415: <br> inside an aligned paragraph is kept as HTML, since the notation is one line."""

    @pytest.mark.parametrize(
        ("alignment", "markdown"),
        [
            ("center", "->a<br>- b<-"),
            ("right", "->a<br>- b"),
            ("left", "<-a<br>- b"),
        ],
    )
    def test_round_trip(self, alignment: str, markdown: str) -> None:
        html = f'<p style="text-align: {alignment}" {_attrs(1)}>a<br>- b</p>'

        assert html_to_markdown(html) == markdown
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_empty_lines_are_kept(self) -> None:
        # Issue #450: they used to be dropped
        html = f'<p style="text-align: center" {_attrs(1)}><br>a<br><br>b<br></p>'

        markdown = html_to_markdown(html)

        assert markdown == "-><br>a<br><br>b<br><-"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_empty_paragraph_is_dropped(self) -> None:
        # "-><-" came back as a paragraph holding the text "<-"
        assert html_to_markdown('<p>a</p><p style="text-align: center"><br></p><p>b</p>') == "a\n\nb"


def _quote_figure(paragraphs: str, caption: str = "") -> str:
    return f"<figure {_attrs(1)}><blockquote>{paragraphs}</blockquote><figcaption>{caption}</figcaption></figure>"


class TestBlockquoteParagraphs:
    """Issue #409: the paragraphs of a quote are separated by an empty quote line."""

    def test_two_paragraphs(self) -> None:
        html = _quote_figure(f"<p {_attrs(2)}>a</p><p {_attrs(3)}>b</p>")

        markdown = html_to_markdown(html)

        assert markdown == "> a\n>\n> b"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_paragraphs_with_line_breaks_and_citation(self) -> None:
        html = _quote_figure(f"<p {_attrs(2)}>a<br>b</p><p {_attrs(3)}>c</p>", "出典")

        markdown = html_to_markdown(html)

        assert markdown == "> a\n> b\n>\n> c\n> — 出典"
        assert _structure(markdown_to_html(markdown)) == _structure(html)

    def test_empty_paragraph_is_dropped(self) -> None:
        html = _quote_figure(f"<p {_attrs(2)}>a</p><p {_attrs(3)}><br></p><p {_attrs(4)}>b</p>")

        assert html_to_markdown(html) == "> a\n>\n> b"


def _image_figure(alt: str, caption: str, src: str = "https://example.com/a.png") -> str:
    return (
        f'<figure {_attrs(1)}><img src="{src}" alt="{alt}" width="620" height="457" '
        f'contenteditable="false" draggable="false"><figcaption>{caption}</figcaption></figure>'
    )


def _with_href(html: str) -> str:
    """The HTML without element IDs, href kept (_structure drops it)."""
    return re.sub(r'\s(?:name|id)="[^"]*"', "", html)


# (text as note.com stores it, its Markdown inside a line)
_TEXT_SYMBOLS = [
    pytest.param("a*b*c", "a\\*b*c", id="emphasis"),
    pytest.param("x **a** y", "x \\*\\*a** y", id="strong"),
    pytest.param("x _a_ y", "x \\_a_ y", id="underscore"),
    pytest.param("x ~~a~~ y", "x \\~~a~~ y", id="strikethrough"),
    pytest.param("x `a` y", "x \\`a` y", id="code"),
    pytest.param("a\\*b", "a\\\\*b", id="backslash"),
    pytest.param("x [a](http://x) y", "x \\[a](http://x) y", id="link"),
    pytest.param("x ![a](http://x) y", "x !\\[a](http://x) y", id="image"),
    pytest.param("a &lt;b&gt; c", "a \\<b> c", id="tag"),
    pytest.param("a &lt;http://x&gt; c", "a \\<http://x> c", id="autolink"),
    pytest.param("x &amp;lt; y", "x \\&lt; y", id="entity-lt"),
    pytest.param("x &amp;copy; y", "x \\&copy; y", id="entity-copy"),
    pytest.param("x $${a_b*c*}$$ y", "x $${a_b\\*c*}$$ y", id="math"),
    pytest.param("あ**「掴んだ」**い", "あ\\**「掴んだ」**い", id="cjk-strong"),
    pytest.param("あ~~「掴んだ」~~い", "あ\\~~「掴んだ」~~い", id="cjk-strikethrough"),
]
# Text whose Markdown is read as text, so nothing is escaped
_PLAIN_TEXTS = [
    "snake_case_name",
    "2 * 3 * 4",
    "C:\\dir\\x",
    "1 &lt; 2 &gt; 0",
    "｜漢字《かんじ》",
    "$${x}$$",
    "$${\\sum_{n=1}^{\\infty} \\frac{1}{n^2}}$$",
    "a*b",
    "a [b] (c) ! &amp; #d",
    "AT&amp;T",
    "__「掴んだ」__い",
]


class TestTextSymbolsAreEscaped:
    """Issue #449: symbols written as text stay text in the round trip, escaped only where needed."""

    @pytest.mark.parametrize(("text", "markdown"), _TEXT_SYMBOLS)
    @pytest.mark.parametrize(
        ("html_template", "markdown_template"),
        [
            pytest.param("<p>{}</p>", "{}", id="paragraph"),
            pytest.param("<p>前<br>{}</p>", "前\n{}", id="after-br"),
            pytest.param("<h2>{}</h2>", "## {}", id="heading"),
            pytest.param("<ul><li><p>{}</p></li></ul>", "- {}", id="bullet"),
            pytest.param("<ol><li><p>{}</p></li></ol>", "1. {}", id="ordered"),
            pytest.param(_quote_figure("<p>{}</p>"), "> {}", id="quote"),
            pytest.param(_quote_figure("<p>q</p>", "{}"), "> q\n> — {}", id="citation"),
            pytest.param('<p style="text-align: center">{}</p>', "->{}<-", id="aligned"),
        ],
    )
    def test_round_trip(self, text: str, markdown: str, html_template: str, markdown_template: str) -> None:
        html = html_template.replace("{}", text)

        result = html_to_markdown(html)

        assert result == markdown_template.replace("{}", markdown)
        assert _structure(markdown_to_html(result)) == _structure(html)

    @pytest.mark.parametrize(("text", "markdown"), _TEXT_SYMBOLS)
    @pytest.mark.parametrize("tag", ["strong", "em", "s"])
    def test_inside_formatting(self, tag: str, text: str, markdown: str) -> None:
        # The delimiters around the text may need more of its symbols escaped
        # than outside, so only the HTML is compared
        html = f"<p>あ<{tag}>{text}</{tag}>い</p>"

        assert _structure(markdown_to_html(html_to_markdown(html))) == _structure(html)

    @pytest.mark.parametrize("text", _PLAIN_TEXTS)
    @pytest.mark.parametrize("template", ["<p>{}</p>", "<h2>{}</h2>", "<ul><li><p>{}</p></li></ul>"])
    def test_text_read_as_text_is_not_escaped(self, text: str, template: str) -> None:
        html = template.replace("{}", text)

        result = html_to_markdown(html)

        assert "\\" not in result.replace(unescape(text), "")
        assert unescape(text) in result
        assert _structure(markdown_to_html(result)) == _structure(html)

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param("<p><code>a`b</code></p>", "``a`b``", id="backtick-in-code"),
            pytest.param("<p><code>`a`</code></p>", "`` `a` ``", id="code-in-backticks"),
            pytest.param("<p><code>a*b* &amp;lt; &lt;b&gt; \\</code></p>", "`a*b* &lt; <b> \\`", id="symbols-in-code"),
            pytest.param('<p><a href="https://note.com">a]b</a></p>', "[a\\]b](https://note.com)", id="link-text"),
            pytest.param(
                '<p><a href="https://example.com/a_b_c?x=*y*&amp;z=1">a</a></p>',
                "[a](https://example.com/a_b_c?x=*y*&z=1)",
                id="link-url-plain",
            ),
            pytest.param(
                '<p><a href="https://example.com/a)b">a</a></p>',
                "[a](<https://example.com/a)b>)",
                id="link-url-paren",
            ),
            pytest.param("<h2>a #</h2>", "## a \\#", id="heading-closing-sequence"),
            pytest.param('<p style="text-align: right">a&lt;-</p>', "->a<\\-", id="aligned-right-arrow"),
            pytest.param("<p>a<br>* b*c*</p>", "a\n\\* b\\*c*", id="line-start-and-inline"),
        ],
    )
    def test_elements_round_trip(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        assert _with_href(markdown_to_html(result)) == _with_href(html)

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            # "**" next to a space or punctuation cannot open or close
            pytest.param("<p><strong>a </strong>b</p>", "<strong>a </strong>b", id="space-before-close"),
            pytest.param("<p><strong>a*</strong>b</p>", "<strong>a*</strong>b", id="asterisk-before-close"),
            pytest.param('<p><strong>"a"</strong>b</p>', '<strong>"a"</strong>b', id="quotation-mark"),
            pytest.param("<p><strong>a</strong><strong>b</strong></p>", "<strong>a</strong>**b**", id="adjacent"),
            pytest.param("<p><strong><em>a</em></strong></p>", "**_a_**", id="italic-in-bold"),
            pytest.param("<p><em><strong>a</strong></em></p>", "***a***", id="bold-in-italic"),
            pytest.param("<p><code><strong>a</strong></code></p>", "<code>**a**</code>", id="bold-in-code"),
        ],
    )
    def test_element_without_working_delimiters_is_html(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html).replace('"a"', "&quot;a&quot;")

    @pytest.mark.parametrize(
        ("alt", "caption", "markdown"),
        [
            pytest.param("a*b*", "", "![a\\*b*](https://example.com/a.png)", id="alt-emphasis"),
            pytest.param("a]b", "", "![a\\]b](https://example.com/a.png)", id="alt-bracket"),
            pytest.param("a", "a*b*", '![a](https://example.com/a.png "a*b*")', id="caption-emphasis"),
            pytest.param(
                "a", "a&quot;b&amp;lt;", '![a](https://example.com/a.png "a\\"b\\&lt;")', id="caption-quotation-entity"
            ),
            pytest.param("&lt;b&gt;", "&lt;b&gt;", '![<b>](https://example.com/a.png "<b>")', id="tag"),
        ],
    )
    def test_image_round_trips(self, alt: str, caption: str, markdown: str) -> None:
        html = _image_figure(alt, caption)

        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html)

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(_quote_figure("<p>a<br>— b</p>"), "> a<br />— b", id="dash-line"),
            pytest.param(_quote_figure("<p>a<br>— b</p>", "出典"), "> a<br />— b\n> — 出典", id="with-citation"),
            pytest.param(_quote_figure("<p>— a</p>"), "> — a", id="first-line-is-no-citation"),
            pytest.param(_quote_figure("<p>a<br>—b</p>"), "> a\n> —b", id="dash-without-space"),
            pytest.param("<p>a<br>— b</p>", "a\n— b", id="outside-quote"),
        ],
    )
    def test_dash_line_in_quote_is_no_citation(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html)

    def test_citation_link_with_symbols(self) -> None:
        html = _quote_figure("<p>q</p>", '<a href="https://example.com/*a*?b=1&amp;c=2">x*y*</a>')

        result = html_to_markdown(html)

        assert result == "> q\n> — x\\*y* (https://example.com/\\*a*?b=1&c=2)"
        assert _with_href(markdown_to_html(result)) == _with_href(html)

    @pytest.mark.parametrize(
        ("body", "caption", "markdown"),
        [
            pytest.param("<p>a *b</p>", "c* d", "> a \\*b\n> — c* d", id="emphasis"),
            pytest.param("<p>a `b</p>", "c` d", "> a \\`b\n> — c` d", id="code"),
            pytest.param("<p>a `b</p>", "<code>c</code>", "> a \\`b\n> — `c`", id="code-element"),
            pytest.param("<p>x</p><p>a *b<br></p>", "c* d", "> x\n>\n> a \\*b<br>\n> — c* d", id="last-paragraph"),
            pytest.param(
                "<p>x</p><blockquote><p>a *b</p></blockquote>", "c*", "> x\n>\n> > a \\*b\n> > — c*", id="nested"
            ),
            pytest.param(
                "<p>a *b</p>",
                '<a href="https://example.com">c* d</a>',
                "> a \\*b\n> — c* d (https://example.com)",
                id="link",
            ),
            pytest.param("<p>a</p>", "b<br>c", "> a\n> — b<br>c", id="line-break-in-citation"),
        ],
    )
    def test_symbols_of_quote_and_citation_do_not_pair(self, body: str, caption: str, markdown: str) -> None:
        # The citation line belongs to the quote's last paragraph in the Markdown
        html = _quote_figure(body, caption)

        result = html_to_markdown(html)

        assert result == markdown
        assert _with_href(markdown_to_html(result)) == _with_href(html)

    def test_code_block_is_unchanged(self) -> None:
        html = '<pre class="codeBlock"><code>a*b*c &amp;lt; \\* [a](b) `x`\n</code></pre>'

        assert html_to_markdown(html) == "```\na*b*c &lt; \\* [a](b) `x`\n```"

    def test_code_block_in_quote_is_kept(self) -> None:
        html = _quote_figure('<p>a</p><pre class="codeBlock"><code>x*y*z\n</code></pre>')

        assert html_to_markdown(html) == "> a\n>\n> ```\n> x*y*z\n> ```"

    def test_quote_in_list_item_is_kept(self) -> None:
        html = f"<ul><li><p>a</p>{_quote_figure('<p>b*c*<br>d</p>')}</li></ul>"

        assert html_to_markdown(html) == "- a\n\n  > b\\*c*\n  > d"

    def test_image_in_list_item_is_not_escaped(self) -> None:
        html = f"<ul><li><p>a</p>{_image_figure('b*c*', '')}</li></ul>"

        assert html_to_markdown(html) == "- a\n\n  ![b\\*c*](https://example.com/a.png)"


_CODE = '<pre class="codeBlock"><code>{}\n</code></pre>'
# The character the placeholders are made of
_MARK = chr(0xFDD0)


class TestTextIsNeverReadAsPlaceholder:
    """Issue #449: no text of the article is taken for the placeholder of a code block or figure."""

    @pytest.mark.parametrize(
        "text",
        [
            "__BLOCK_0__",
            "a __BLOCK_0__ b",
            "__CODE_BLOCK_0__",
            f"{_MARK}0{_MARK}",
            f"a{_MARK}b",
            f"{_MARK}x0{_MARK}x",
            f"{_MARK}{_MARK}xx",
            f"{_MARK}x{_MARK}",
            f"{_MARK}{_MARK}0{_MARK}{_MARK}",
            # The character beside a symbol decides whether it is emphasis
            f"{_MARK}*__a__*",
            f"*__a__*{_MARK}",
        ],
    )
    @pytest.mark.parametrize(
        "template",
        [
            "<p>{}</p>",
            "<h2>{}</h2>",
            "<ul><li><p>{}</p></li></ul>",
            "<ol><li><p>a</p><p>{}</p></li></ol>",
            '<p style="text-align: center">{}</p>',
            "<p>a<br><strong>{}</strong></p>",
            "<p><code>{}</code></p>",
            '<p><a href="https://example.com">{}</a></p>',
            _CODE,
            _quote_figure("<p>{}</p>"),
            _quote_figure("<p>q</p>", "{}"),
            _quote_figure("<p>q</p>", '<a href="https://example.com">{}</a>'),
            _image_figure("{}", "{}"),
        ],
    )
    def test_round_trip_beside_a_code_block(self, text: str, template: str) -> None:
        html = _CODE.replace("{}", "x") + template.replace("{}", text)

        assert _with_href(markdown_to_html(html_to_markdown(html))) == _with_href(html)

    @pytest.mark.parametrize("text", ["__BLOCK_0__", f"{_MARK}0{_MARK}"])
    def test_url_is_kept(self, text: str) -> None:
        url = f"https://example.com/{text}"
        html = _CODE.replace("{}", "x") + f'<p><a href="{url}">a</a></p>' + _image_figure("a", "", src=url)

        assert html_to_markdown(html) == f"```\nx\n```\n\n[a]({url})\n\n![a]({url})"

    @pytest.mark.parametrize("entity", ["&#xFDD0;0&#xFDD0;", "&#64976;0&#64976;"])
    def test_entity_cannot_make_a_placeholder(self, entity: str) -> None:
        # html.unescape drops references to noncharacters
        assert html_to_markdown(_CODE.replace("{}", "x") + f"<p>a</p>{entity}") == "```\nx\n```\n\na\n\n0"


class TestFigureInsideBlock:
    """Issue #449: a figure inside a heading, aligned paragraph or quote is written there, not its placeholder."""

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param(f"<h2>{_image_figure('a', '')}</h2>", "## ![a](https://example.com/a.png)", id="heading"),
            pytest.param(
                f'<p style="text-align: center">{_image_figure("a", "")}</p>',
                "->![a](https://example.com/a.png)<-",
                id="aligned",
            ),
            pytest.param(
                _quote_figure(f"<p>q</p>{_image_figure('a*b*', '')}"),
                "> q\n>\n> ![a\\*b*](https://example.com/a.png)",
                id="quote",
            ),
        ],
    )
    def test_image(self, html: str, markdown: str) -> None:
        assert html_to_markdown(html) == markdown


class TestStructureIsKept:
    """Issue #450: repeated line breaks, line breaks in headings, nested quotes and tags with attributes are kept."""

    @pytest.mark.parametrize(
        ("html", "markdown"),
        [
            pytest.param("<p>a<br><br>b</p>", "a<br>\nb", id="two"),
            pytest.param("<p>a<br><br><br>b</p>", "a\n<br>\nb", id="three"),
            pytest.param("<p><br>a<br></p>", "<br>a<br>", id="start-and-end"),
            pytest.param("<p><strong>a<br><br>b</strong></p>", "**a<br>\nb**", id="in-bold"),
            pytest.param("<p>a<br><br>- b</p>", "a<br>\n\\- b", id="before-block-marker"),
            pytest.param("<ul><li><p>a<br><br>b</p></li></ul>", "- a<br>\n  b", id="bullet"),
            pytest.param("<ol><li><p>a<br><br>b</p></li></ol>", "1. a<br>\n   b", id="ordered"),
            pytest.param(_quote_figure("<p>a<br><br>b</p>"), "> a<br>\n> b", id="quote"),
            pytest.param(_quote_figure("<p>a<br><br>— b</p>"), "> a\n> <br />— b", id="quote-dash-line"),
            pytest.param("<h2>a<br>b</h2>", "## a<br>b", id="heading"),
            pytest.param("<h3>a<br><br>b</h3>", "### a<br><br>b", id="heading-two"),
        ],
    )
    def test_line_breaks(self, html: str, markdown: str) -> None:
        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html)

    @pytest.mark.parametrize("html", ["<p><br></p>", "<p><br><br></p>", "<p> <br class='x'> </p>"])
    def test_paragraph_of_line_breaks_only_is_dropped(self, html: str) -> None:
        assert html_to_markdown(f"<p>a</p>{html}<p>b</p>") == "a\n\nb"

    @pytest.mark.parametrize(
        ("body", "caption", "markdown"),
        [
            pytest.param("<p>a</p><blockquote><p>b</p></blockquote>", "", "> a\n>\n> > b", id="nested"),
            pytest.param(
                "<p>a</p><blockquote><p>b<br>c</p></blockquote><p>d</p>",
                "",
                "> a\n>\n> > b\n> > c\n>\n> d",
                id="paragraph-after",
            ),
            pytest.param(
                "<p>a</p><blockquote><p>b</p><blockquote><p>c</p></blockquote></blockquote>",
                "",
                "> a\n>\n> > b\n> >\n> > > c",
                id="three-levels",
            ),
            pytest.param(
                "<blockquote><p>a</p></blockquote><blockquote><p>b</p></blockquote>",
                "",
                "> > a\n>\n> > b",
                id="adjacent",
            ),
            pytest.param(
                "<p>a</p><blockquote><p>b</p></blockquote>", "出典", "> a\n>\n> > b\n> > — 出典", id="citation"
            ),
            pytest.param(
                "<p>a</p><blockquote><p>b*c*<br>— d</p></blockquote>", "", "> a\n>\n> > b\\*c*<br />— d", id="dash-line"
            ),
        ],
    )
    def test_nested_quotes(self, body: str, caption: str, markdown: str) -> None:
        html = _quote_figure(body, caption)

        result = html_to_markdown(html)

        assert result == markdown
        assert _structure(markdown_to_html(result)) == _structure(html)

    @pytest.mark.parametrize("tag", ["strong", "em", "s", "del", "strike", "code"])
    @pytest.mark.parametrize(
        "template",
        ["<p>{}</p>", "<h2>{}</h2>", "<ul><li><p>{}</p></li></ul>", _image_figure("a", "{}"), "{}"],
    )
    def test_attributes_do_not_change_the_markdown(self, tag: str, template: str) -> None:
        plain = template.replace("{}", f"あ<{tag}>b</{tag}>う")
        with_attribute = template.replace("{}", f'あ<{tag} class="x">b</{tag}>う')

        assert html_to_markdown(with_attribute) == html_to_markdown(plain)
        assert html_to_markdown(plain) != html_to_markdown(template.replace("{}", "あbう"))
