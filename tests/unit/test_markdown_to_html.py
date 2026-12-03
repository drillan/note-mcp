"""Unit tests for Markdown conversion utility."""

import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html


class TestMarkdownToHtml:
    """Tests for markdown_to_html function."""

    def test_heading_conversion(self) -> None:
        """# becomes h2: note.com drops h1 with its text (Issue #296)."""
        result = markdown_to_html("# Heading 1")
        # note.com format adds name/id attributes
        assert "<h2 " in result  # note.com keeps only h2 and h3 (Issue #296)
        assert "Heading 1" in result

    def test_heading_level_2(self) -> None:
        """Test converting level 2 headings."""
        result = markdown_to_html("## Heading 2")
        assert "<h2 " in result or "<h2>" in result
        assert "Heading 2" in result

    def test_heading_level_3(self) -> None:
        """Test converting level 3 headings (small heading)."""
        result = markdown_to_html("### Heading 3")
        assert "<h3 " in result or "<h3>" in result
        assert "Heading 3" in result

    def test_paragraph_conversion(self) -> None:
        """Test converting paragraphs."""
        result = markdown_to_html("This is a paragraph.")
        # note.com format adds name/id attributes
        assert "<p " in result or "<p>" in result
        assert "This is a paragraph." in result

    def test_bold_conversion(self) -> None:
        """Test converting bold text."""
        result = markdown_to_html("This is **bold** text.")
        assert "<strong>" in result
        assert "bold" in result

    def test_italic_conversion(self) -> None:
        """Test converting italic text."""
        result = markdown_to_html("This is *italic* text.")
        assert "<em>" in result
        assert "italic" in result

    def test_unordered_list_conversion(self) -> None:
        """Test converting unordered lists."""
        markdown = """- Item 1
- Item 2
- Item 3"""
        result = markdown_to_html(markdown)
        assert "<ul " in result or "<ul>" in result
        assert "<li " in result or "<li>" in result
        assert "Item 1" in result

    def test_ordered_list_conversion(self) -> None:
        """Test converting ordered lists."""
        markdown = """1. First
2. Second
3. Third"""
        result = markdown_to_html(markdown)
        assert "<ol " in result or "<ol>" in result
        assert "<li " in result or "<li>" in result
        assert "First" in result

    def test_nested_list_conversion(self) -> None:
        """Test converting nested lists."""
        markdown = """- Item A
  - Sub-item A1
  - Sub-item A2
- Item B"""
        result = markdown_to_html(markdown)
        # Outer ul and nested ul (should appear twice)
        assert result.count("<ul ") == 2
        # li elements without UUID (note.com format)
        assert "<li>" in result
        # Content preserved
        assert "Item A" in result
        assert "Sub-item A1" in result
        assert "Item B" in result

    def test_list_items_wrapped_in_paragraphs(self) -> None:
        """Test that list item content is wrapped in p tags for ProseMirror."""
        markdown = """- Item A
- Item B"""
        result = markdown_to_html(markdown)
        # li elements without UUID, p elements with UUID (note.com format)
        assert "<li>" in result
        assert "<p " in result
        # Verify structure: <li><p ...>text</p></li>
        assert "<li><p " in result  # p directly inside li
        assert "</p></li>" in result  # p closed before li

    def test_code_inline_conversion(self) -> None:
        """Test converting inline code."""
        result = markdown_to_html("Use `code` here.")
        assert "<code " in result or "<code>" in result
        assert "code" in result

    def test_code_block_conversion(self) -> None:
        """Test converting code blocks."""
        markdown = """```python
def hello():
    pass
```"""
        result = markdown_to_html(markdown)
        assert "<code " in result or "<code>" in result or "<pre " in result or "<pre>" in result
        assert "def hello" in result

    def test_link_conversion(self) -> None:
        """Test converting links."""
        result = markdown_to_html("[Example](https://example.com)")
        assert "<a" in result
        assert 'href="https://example.com"' in result
        assert "Example" in result

    def test_image_conversion(self) -> None:
        """Test converting images."""
        result = markdown_to_html("![Alt text](https://example.com/image.png)")
        assert "<img" in result
        assert 'src="https://example.com/image.png"' in result
        assert 'alt="Alt text"' in result

    def test_image_note_figure_format(self) -> None:
        """Test images are converted to note.com figure format."""
        result = markdown_to_html("![Test](https://example.com/test.png)")
        # Must have figure wrapper with name attribute (note.com uses only name, not id)
        assert "<figure" in result
        assert 'name="' in result
        # Must have figcaption
        assert "<figcaption>" in result
        assert "</figcaption></figure>" in result
        # Must have note.com specific img attributes
        assert 'contenteditable="false"' in result
        assert 'draggable="false"' in result
        assert 'width="620"' in result
        assert 'height="457"' in result

    def test_blockquote_conversion(self) -> None:
        """Test converting blockquotes."""
        result = markdown_to_html("> This is a quote")
        # note.com requires blockquotes wrapped in <figure>
        assert "<figure" in result
        assert "<blockquote" in result
        assert "This is a quote" in result

    def test_blockquote_figure_format(self) -> None:
        """Test that blockquotes are wrapped in figure elements for note.com API."""
        result = markdown_to_html("> Quote text")
        # Must have figure wrapper with name and id attributes
        assert "<figure" in result
        assert 'name="' in result
        assert 'id="' in result
        # Must have figcaption
        assert "<figcaption></figcaption></figure>" in result
        # Blockquote must be inside figure
        figure_start = result.find("<figure")
        blockquote_start = result.find("<blockquote")
        figure_end = result.find("</figure>")
        assert figure_start < blockquote_start < figure_end

    def test_blockquote_multiline_uses_br_tags(self) -> None:
        """Test that multiline blockquotes use <br> tags for line breaks.

        note.com's browser editor uses <br> tags for line breaks inside blockquotes.
        Blockquotes are wrapped in <figure> elements to preserve <br> tags via API.
        """
        markdown = """> Line 1
> Line 2
> Line 3"""
        result = markdown_to_html(markdown)
        # Must have figure wrapper
        assert "<figure" in result
        # Must have blockquote
        assert "<blockquote" in result
        # Must have <br> tags between lines (note.com uses <br> without slash)
        assert "<br>" in result
        # Content must be preserved
        assert "Line 1" in result
        assert "Line 2" in result
        assert "Line 3" in result
        # Lines should be separated by <br> tags
        assert "Line 1<br>" in result
        assert "Line 2<br>" in result

    def test_blockquote_multiline_content_order(self) -> None:
        """Test that multiline blockquote preserves line order with <br> tags."""
        markdown = """> First
> Second
> Third"""
        result = markdown_to_html(markdown)
        # Verify order: First then Second then Third
        first_pos = result.find("First")
        second_pos = result.find("Second")
        third_pos = result.find("Third")
        assert first_pos < second_pos < third_pos
        # Verify lines are separated by <br> tags
        assert "First<br>" in result
        assert "Second<br>" in result

    def test_blockquote_multiline_with_formatting(self) -> None:
        """Test multiline blockquote with bold/italic formatting."""
        markdown = """> **Bold** line
> *Italic* line"""
        result = markdown_to_html(markdown)
        assert "<figure" in result
        assert "<blockquote" in result
        assert "<strong>" in result
        assert "<em>" in result
        # Should have <br> tag between lines
        assert "<br>" in result

    def test_blockquote_single_line_single_p(self) -> None:
        """Test that single line blockquote has only one <p> element."""
        result = markdown_to_html("> Single line quote")
        assert "<figure" in result
        assert "<blockquote" in result
        assert "Single line quote" in result
        # Extract blockquote content
        if "<blockquote" in result:
            bq_start = result.find("<blockquote")
            bq_end = result.find("</blockquote>") + len("</blockquote>")
            blockquote_html = result[bq_start:bq_end]
            # Single line should have exactly one <p> element
            assert blockquote_html.count("<p ") == 1

    def test_horizontal_rule_conversion(self) -> None:
        """Test converting horizontal rules."""
        result = markdown_to_html("---")
        assert "<hr" in result

    def test_empty_string(self) -> None:
        """Test converting empty string."""
        result = markdown_to_html("")
        assert result == ""

    def test_whitespace_only(self) -> None:
        """Test converting whitespace only."""
        result = markdown_to_html("   \n\n   ")
        # Should return empty or whitespace only
        assert result.strip() == ""

    def test_large_document(self) -> None:
        """Test converting a large document."""
        markdown = "\n\n".join([f"# Heading {i}\n\nParagraph {i}" for i in range(100)])
        result = markdown_to_html(markdown)
        assert "<h2 " in result  # note.com keeps only h2 and h3 (Issue #296)
        assert "Heading 99" in result

    def test_special_characters(self) -> None:
        """Test handling special characters."""
        result = markdown_to_html("Special chars: < > & \" '")
        assert "<p " in result or "<p>" in result
        # HTML entities should be properly escaped
        assert "&lt;" in result or "<" in result
        assert "&gt;" in result or ">" in result

    def test_multiline_paragraph(self) -> None:
        """Test multiline paragraph."""
        markdown = """This is line 1
This is line 2

This is a new paragraph."""
        result = markdown_to_html(markdown)
        # Should have paragraphs (with note.com UUID attributes)
        assert "<p " in result or "<p>" in result

    def test_code_block_preserves_newlines(self) -> None:
        """Test that code blocks preserve internal newlines.

        note.com requires:
        - <pre class="codeBlock"> format
        - Actual newlines preserved inside code blocks
        """
        markdown = """```python
def hello():
    print("Hello")
    return True
```"""
        result = markdown_to_html(markdown)
        # Code block must be in note.com format (attribute order matters)
        assert 'class="codeBlock"' in result
        assert "<pre " in result
        assert "<code>" in result  # No language class
        # The newlines between code lines must be preserved as actual newlines
        assert "\n" in result
        # Verify the code content is intact
        assert "def hello():" in result
        assert 'print("Hello")' in result or "print(&quot;Hello&quot;)" in result
        # Verify newlines are between code lines
        assert "def hello():\n" in result

    def test_image_with_caption(self) -> None:
        """Test images with caption (title attribute)."""
        result = markdown_to_html('![Alt](https://example.com/img.png "This is caption")')
        assert "<figcaption>This is caption</figcaption>" in result
        # Verify figure structure is intact (note.com requires both name and id)
        assert "<figure" in result
        assert 'name="' in result
        # Verify id attribute is present (note.com requires both name and id)
        assert 'id="' in result.split("<figure")[1].split(">")[0]

    def test_image_without_caption_backward_compatible(self) -> None:
        """Test images without caption still work (backward compatibility)."""
        result = markdown_to_html("![Alt](https://example.com/img.png)")
        assert "<figcaption></figcaption>" in result
        assert "<figure" in result

    def test_image_caption_with_special_characters(self) -> None:
        """Test images with special characters in caption."""
        result = markdown_to_html('![Alt](https://example.com/img.png "図1: 構成図")')
        assert "<figcaption>図1: 構成図</figcaption>" in result

    def test_image_caption_empty_string(self) -> None:
        """Test images with empty caption (title="")."""
        result = markdown_to_html('![Alt](https://example.com/img.png "")')
        assert "<figcaption></figcaption>" in result

    # Citation (出典) tests - Issue #14

    def test_blockquote_without_citation(self) -> None:
        """Test that blockquotes without citation have empty figcaption."""
        result = markdown_to_html("> Just a quote")
        assert "<figcaption></figcaption>" in result

    def test_blockquote_with_citation_text_only(self) -> None:
        """Test blockquote with citation text only (no URL).

        Markdown:
            > 知識は力なり
            > — フランシス・ベーコン

        Expected: figcaption contains citation text.
        """
        markdown = """> 知識は力なり
> — フランシス・ベーコン"""
        result = markdown_to_html(markdown)
        assert "<figcaption>フランシス・ベーコン</figcaption>" in result
        assert "知識は力なり" in result
        # Citation line should NOT appear in blockquote content
        blockquote_content = result.split("<blockquote>")[1].split("</blockquote>")[0]
        assert "— フランシス・ベーコン" not in blockquote_content

    def test_blockquote_with_citation_and_url(self) -> None:
        """Test blockquote with citation text and URL.

        Markdown:
            > 知識は力なり
            > — フランシス・ベーコン (https://example.com)

        Expected: figcaption contains link with citation text.
        """
        markdown = """> 知識は力なり
> — フランシス・ベーコン (https://example.com)"""
        result = markdown_to_html(markdown)
        assert '<figcaption><a href="https://example.com">フランシス・ベーコン</a></figcaption>' in result

    def test_blockquote_multiline_with_citation(self) -> None:
        """Test multiline blockquote with citation on last line."""
        markdown = """> Line 1
> Line 2
> — Source"""
        result = markdown_to_html(markdown)
        assert "Line 1" in result
        assert "Line 2" in result
        assert "<figcaption>Source</figcaption>" in result
        # Citation line should NOT be in blockquote
        blockquote_content = result.split("<blockquote>")[1].split("</blockquote>")[0]
        assert "— Source" not in blockquote_content

    def test_blockquote_em_dash_not_at_start(self) -> None:
        """Test that em-dash not at line start is not treated as citation."""
        result = markdown_to_html("> Text with — em-dash in middle")
        # Should NOT extract as citation
        assert "<figcaption></figcaption>" in result
        assert "em-dash" in result

    def test_blockquote_citation_empty_text(self) -> None:
        """Test blockquote with only em-dash (no citation text)."""
        markdown = """> Quote
> — """
        result = markdown_to_html(markdown)
        # Empty citation should result in empty figcaption
        assert "<figcaption></figcaption>" in result

    # Strikethrough tests - Issue #25

    def test_strikethrough_conversion(self) -> None:
        """Test converting strikethrough text."""
        result = markdown_to_html("This is ~~deleted~~ text.")
        assert "<s>" in result
        assert "deleted" in result
        assert "</s>" in result

    def test_strikethrough_with_bold(self) -> None:
        """Test strikethrough combined with bold."""
        result = markdown_to_html("**~~bold and deleted~~**")
        assert "<strong>" in result
        assert "<s>" in result

    def test_strikethrough_multiple(self) -> None:
        """Test multiple strikethrough in same line."""
        result = markdown_to_html("~~first~~ and ~~second~~")
        assert result.count("<s>") == 2
        assert result.count("</s>") == 2

    # Math notation (数式記法) tests - Issue #36
    # note.com stores KaTeX notation as-is (no HTML conversion)
    # and renders it client-side using KaTeX library
    #
    # note.com math formats:
    # - Inline: $${formula}$$ (double dollar + braces)
    # - Display: $$formula$$ (double dollar, block level)

    def test_math_inline_basic(self) -> None:
        """Test basic inline math preservation: $${formula}$$

        note.com uses KaTeX format stored as-is.
        Example: $${y = x^2}$$ should be preserved in output.
        """
        result = markdown_to_html("$${y = x^2}$$")
        assert "$${y = x^2}$$" in result

    def test_math_inline_complex(self) -> None:
        """Test complex inline math formula preservation."""
        formula = r"$${x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}}$$"
        result = markdown_to_html(formula)
        # The formula should be preserved (backslashes may be escaped)
        assert "\\frac" in result or "frac" in result
        assert "\\sqrt" in result or "sqrt" in result

    def test_math_inline_in_sentence(self) -> None:
        """Test inline math embedded in sentence."""
        markdown = "アインシュタインの公式は$${E = mc^2}$$です。"
        result = markdown_to_html(markdown)
        assert "アインシュタインの公式は" in result
        assert "$${E = mc^2}$$" in result
        assert "です。" in result

    def test_math_display_basic(self) -> None:
        """Test basic display math preservation.

        Display math format: $$formula$$

        Note: Newlines are removed from non-code-block HTML,
        but the $$ delimiters and formula content should be preserved.
        """
        markdown = """$$
x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}
$$"""
        result = markdown_to_html(markdown)
        # Display math delimiters should be preserved
        assert "$$" in result
        # Formula content should be preserved (newlines may be removed)
        assert "\\frac" in result or "frac" in result

    def test_math_display_multiline(self) -> None:
        """Test multiline display math preservation."""
        markdown = """$$
\\begin{align}
a^2 + b^2 &= c^2 \\\\
e^{i\\pi} + 1 &= 0
\\end{align}
$$"""
        result = markdown_to_html(markdown)
        # Content should be preserved
        assert "align" in result
        assert "a^2" in result

    def test_math_in_code_block_not_affected(self) -> None:
        """Test math notation inside code block is preserved literally.

        Code blocks should not trigger any math conversion.
        """
        markdown = """```python
# Math example
formula = "$${y = x^2}$$"
print(formula)
```"""
        result = markdown_to_html(markdown)
        # Code block should preserve content exactly
        assert "codeBlock" in result
        assert "$${y = x^2}$$" in result

    def test_math_inline_with_bold(self) -> None:
        """Test inline math combined with bold formatting."""
        markdown = "**公式**: $${a + b = c}$$"
        result = markdown_to_html(markdown)
        assert "<strong>" in result
        assert "$${a + b = c}$$" in result

    def test_math_inline_with_italic(self) -> None:
        """Test inline math combined with italic formatting."""
        markdown = "*注*: $${x + 1}$$"
        result = markdown_to_html(markdown)
        assert "<em>" in result
        assert "$${x + 1}$$" in result

    def test_math_multiple_inline(self) -> None:
        """Test multiple inline math in same paragraph."""
        markdown = "$${a}$$ + $${b}$$ = $${c}$$"
        result = markdown_to_html(markdown)
        assert "$${a}$$" in result
        assert "$${b}$$" in result
        assert "$${c}$$" in result

    def test_math_greek_letters(self) -> None:
        """Test math with Greek letters."""
        markdown = "$${\\alpha + \\beta = \\gamma}$$"
        result = markdown_to_html(markdown)
        assert "\\alpha" in result or "alpha" in result
        assert "\\beta" in result or "beta" in result
        assert "\\gamma" in result or "gamma" in result

    def test_math_subscript_superscript(self) -> None:
        """Test math with subscript and superscript."""
        markdown = "$${x_1^2 + x_2^2}$$"
        result = markdown_to_html(markdown)
        assert "x_1" in result
        assert "x_2" in result
        assert "^2" in result

    # Text alignment tests - Issue #40

    def test_text_align_center_basic(self) -> None:
        """Test center alignment: ->text<-

        Markdown: ->テキスト<-
        Expected: <p style="text-align: center">テキスト</p>
        """
        result = markdown_to_html("->テキスト<-")
        assert 'style="text-align: center"' in result
        assert "テキスト" in result

    def test_text_align_right_basic(self) -> None:
        """Test right alignment: ->text

        Markdown: ->テキスト
        Expected: <p style="text-align: right">テキスト</p>
        """
        result = markdown_to_html("->テキスト")
        assert 'style="text-align: right"' in result
        assert "テキスト" in result

    def test_text_align_left_basic(self) -> None:
        """Test left alignment: <-text

        Markdown: <-テキスト
        Expected: <p style="text-align: left">テキスト</p>
        """
        result = markdown_to_html("<-テキスト")
        assert 'style="text-align: left"' in result
        assert "テキスト" in result

    def test_text_align_center_with_bold(self) -> None:
        """Test center alignment with bold text."""
        result = markdown_to_html("->**太字**テキスト<-")
        assert 'style="text-align: center"' in result
        assert "<strong>" in result
        assert "太字" in result

    def test_text_align_right_with_italic(self) -> None:
        """Test right alignment with italic text."""
        result = markdown_to_html("->*斜体*テキスト")
        assert 'style="text-align: right"' in result
        assert "<em>" in result
        assert "斜体" in result

    def test_text_align_center_multiline_paragraph(self) -> None:
        """Test that alignment applies to entire paragraph.

        Only the first line with -> marker should be aligned.
        """
        markdown = """->中央寄せ<-

通常のテキスト"""
        result = markdown_to_html(markdown)
        assert 'style="text-align: center"' in result
        assert "中央寄せ" in result
        assert "通常のテキスト" in result

    def test_text_align_not_in_code_block(self) -> None:
        """Test that alignment markers in code blocks are not processed."""
        markdown = """```
->テキスト<-
```"""
        result = markdown_to_html(markdown)
        # Should preserve the markers as-is in code block (HTML-escaped)
        # HTML escapes < and > to &lt; and &gt;
        assert "-&gt;テキスト&lt;-" in result
        assert 'style="text-align' not in result

    def test_text_align_center_with_link(self) -> None:
        """Test center alignment with a link."""
        result = markdown_to_html("->[リンク](https://example.com)<-")
        assert 'style="text-align: center"' in result
        assert 'href="https://example.com"' in result
        assert "リンク" in result

    def test_text_align_right_end_of_document(self) -> None:
        """Test right alignment at end of document (no trailing content)."""
        result = markdown_to_html("->右寄せ")
        assert 'style="text-align: right"' in result
        assert "右寄せ" in result

    def test_text_align_arrow_in_middle_not_processed(self) -> None:
        """Test that arrows in middle of text are not processed as alignment."""
        result = markdown_to_html("これは->矢印<-です")
        # Arrows in middle should not trigger alignment
        assert 'style="text-align' not in result
        assert "->矢印<-" in result or "矢印" in result

    def test_text_align_multiple_paragraphs(self) -> None:
        """Test multiple aligned paragraphs."""
        markdown = """->中央寄せ<-

->右寄せ

<-左寄せ"""
        result = markdown_to_html(markdown)
        assert result.count("text-align: center") == 1
        assert result.count("text-align: right") == 1
        assert result.count("text-align: left") == 1


class TestStandaloneUrl:
    """一般のURLの処理のテスト（単独行の詳細は test_external_article_embed.py）"""

    def test_standalone_url_becomes_embed(self) -> None:
        """単独行のURLは external-article の埋め込みになる（Issue #262）"""
        result = markdown_to_html("https://example.com/")

        assert 'data-src="https://example.com/" embedded-service="external-article"' in result

    def test_url_in_text_preserved(self) -> None:
        """文中のURLは保持される"""
        markdown = "詳しくは https://example.com/article を参照"
        result = markdown_to_html(markdown)

        assert "data-embed-service" not in result
        assert "https://example.com/article" in result

    def test_markdown_link_converted_to_anchor(self) -> None:
        """Markdownリンク記法は<a>タグに変換される"""
        markdown = "[記事を読む](https://example.com/article)"
        result = markdown_to_html(markdown)

        assert "data-embed-service" not in result
        assert 'href="https://example.com/article"' in result
        assert "記事を読む" in result


class TestEmbedUrlConversion:
    """埋め込みURL変換のテスト（Issue #116）

    YouTube、Twitter、note.comのURLが単独行にある場合、
    自動的にfigure要素（埋め込み）に変換されます。
    """

    def test_youtube_url_becomes_embed(self) -> None:
        """YouTubeのURLは埋め込みに変換される"""
        markdown = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="youtube"' in result
        assert 'data-src="https://www.youtube.com/watch?v=dQw4w9WgXcQ"' in result
        assert "embedded-content-key=" in result

    def test_youtube_short_url_becomes_embed(self) -> None:
        """YouTube短縮URLも埋め込みに変換される"""
        markdown = "https://youtu.be/dQw4w9WgXcQ"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="youtube"' in result
        assert 'data-src="https://youtu.be/dQw4w9WgXcQ"' in result

    def test_twitter_url_becomes_embed(self) -> None:
        """TwitterのURLは埋め込みに変換される"""
        markdown = "https://twitter.com/user/status/1234567890"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="twitter"' in result
        assert 'data-src="https://twitter.com/user/status/1234567890"' in result

    def test_x_url_becomes_embed(self) -> None:
        """X（Twitter）のURLも埋め込みに変換される"""
        markdown = "https://x.com/user/status/1234567890"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="twitter"' in result
        assert 'data-src="https://x.com/user/status/1234567890"' in result

    def test_note_url_becomes_embed(self) -> None:
        """note.comのURLは埋め込みに変換される"""
        markdown = "https://note.com/username/n/n1234567890ab"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="note"' in result
        assert 'data-src="https://note.com/username/n/n1234567890ab"' in result

    def test_gist_url_becomes_embed(self) -> None:
        """GitHub GistのURLは埋め込みに変換される"""
        markdown = "https://gist.github.com/defunkt/2059"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="gist"' in result
        assert 'data-src="https://gist.github.com/defunkt/2059"' in result
        assert "embedded-content-key=" in result

    def test_embed_url_with_surrounding_text(self) -> None:
        """テキストに囲まれた埋め込みURLも変換される"""
        markdown = """テスト文章です。

https://www.youtube.com/watch?v=dQw4w9WgXcQ

テスト続きです。"""
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="youtube"' in result
        # 前後のテキストも保持される
        assert "テスト文章です" in result
        assert "テスト続きです" in result

    def test_multiple_embed_urls(self) -> None:
        """複数の埋め込みURLが変換される"""
        markdown = """https://www.youtube.com/watch?v=video1

https://twitter.com/user/status/123"""
        result = markdown_to_html(markdown)

        assert result.count("<figure") == 2
        assert 'embedded-service="youtube"' in result
        assert 'embedded-service="twitter"' in result

    def test_embed_url_in_list_not_converted(self) -> None:
        """リスト内のURLは埋め込みに変換されない"""
        markdown = "- https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        result = markdown_to_html(markdown)

        # リストアイテム内のURLは変換されない
        assert "<li>" in result
        assert 'embedded-service="youtube"' not in result

    def test_embed_url_as_link_not_converted(self) -> None:
        """リンク内のURLは埋め込みに変換されない"""
        markdown = "[動画を見る](https://www.youtube.com/watch?v=dQw4w9WgXcQ)"
        result = markdown_to_html(markdown)

        assert 'href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"' in result
        assert 'embedded-service="youtube"' not in result


_YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"
_STOCK_PAGE_URL = "https://money.note.com/companies/7203"
_P_WITH_ID = r'<p name="[^"]+" id="[^"]+">'


class TestEmbedUrlInBlockquote:
    """引用の中の URL の行は埋め込みにならず、段落の文字のまま残る（Issue #336）"""

    @pytest.mark.parametrize(
        ("markdown", "url"),
        [
            pytest.param(f"> {_YOUTUBE_URL}\n", _YOUTUBE_URL, id="only-line"),
            pytest.param(f"> {_STOCK_PAGE_URL}\n", _STOCK_PAGE_URL, id="stock-page-url"),
            pytest.param(f"> 前の段落\n>\n> {_YOUTUBE_URL}\n", _YOUTUBE_URL, id="after-paragraph"),
            pytest.param(f"> > {_YOUTUBE_URL}\n", _YOUTUBE_URL, id="nested-blockquote"),
        ],
    )
    def test_url_line_in_blockquote_stays_text(self, markdown: str, url: str) -> None:
        result = markdown_to_html(markdown)

        assert "embedded-service" not in result
        assert "data-src" not in result
        assert "<a" not in result
        assert re.search(_P_WITH_ID + re.escape(url) + "</p>", result)

    def test_same_url_outside_blockquote_still_becomes_embed(self) -> None:
        result = markdown_to_html(f"> {_YOUTUBE_URL}\n\n{_YOUTUBE_URL}\n")

        assert result.count('embedded-service="youtube"') == 1
        quote_end = result.index("</blockquote>")
        assert result.index('embedded-service="youtube"') > quote_end

    def test_round_trip_keeps_url_as_quoted_text(self) -> None:
        markdown = html_to_markdown(markdown_to_html(f"> {_YOUTUBE_URL}\n"))

        assert markdown == f"> {_YOUTUBE_URL}"
        assert "embedded-service" not in markdown_to_html(markdown)


class TestZennEmbedUrlConversion:
    """Zenn.dev記事埋め込みURL変換のテスト (Issue #222)."""

    def test_zenn_url_becomes_embed(self) -> None:
        """Zenn.devの記事URLは埋め込みに変換される."""
        markdown = "https://zenn.dev/zenn/articles/markdown-guide"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="external-article"' in result
        assert 'data-src="https://zenn.dev/zenn/articles/markdown-guide"' in result
        assert "embedded-content-key=" in result

    def test_zenn_url_with_surrounding_text(self) -> None:
        """テキストに囲まれたZenn URLも変換される."""
        markdown = """テスト文章です。

https://zenn.dev/zenn/articles/markdown-guide

テスト続きです。"""
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="external-article"' in result
        # 前後のテキストも保持される
        assert "テスト文章です" in result
        assert "テスト続きです" in result


class TestStockNotationConversion:
    """Tests for stock notation conversion (^5243, $GOOG)."""

    def test_jp_stock_notation_converted_to_url(self) -> None:
        """日本株記法 (^5243) がURLに変換される."""
        result = markdown_to_html("^5243")
        # Should be converted to money.note.com URL and embedded
        assert 'embedded-service="oembed"' in result
        assert 'data-src="https://money.note.com/companies/5243"' in result

    def test_jp_stock_notation_5_digits(self) -> None:
        """5桁の日本株記法も変換される."""
        result = markdown_to_html("^12345")
        assert 'embedded-service="oembed"' in result
        assert 'data-src="https://money.note.com/companies/12345"' in result

    def test_us_stock_notation_converted_to_url(self) -> None:
        """米国株記法 ($GOOG) がURLに変換される."""
        result = markdown_to_html("$GOOG")
        assert 'embedded-service="oembed"' in result
        assert 'data-src="https://money.note.com/us-companies/GOOG"' in result

    def test_us_stock_notation_various_tickers(self) -> None:
        """様々な米国株ティッカーが変換される."""
        result_aapl = markdown_to_html("$AAPL")
        assert 'data-src="https://money.note.com/us-companies/AAPL"' in result_aapl

        result_msft = markdown_to_html("$MSFT")
        assert 'data-src="https://money.note.com/us-companies/MSFT"' in result_msft

    def test_jp_stock_notation_in_code_block_not_converted(self) -> None:
        """コードブロック内の日本株記法は変換されない."""
        markdown = """```
^5243
```"""
        result = markdown_to_html(markdown)
        # Should remain as code, not embedded
        assert 'embedded-service="oembed"' not in result
        assert "^5243" in result

    def test_us_stock_notation_in_code_block_not_converted(self) -> None:
        """コードブロック内の米国株記法は変換されない."""
        markdown = """```
$GOOG
```"""
        result = markdown_to_html(markdown)
        # Should remain as code, not embedded
        assert 'embedded-service="oembed"' not in result
        assert "$GOOG" in result

    def test_jp_stock_notation_inline_code_not_converted(self) -> None:
        """インラインコード内の日本株記法は変換されない."""
        result = markdown_to_html("Use `^5243` for note stock")
        # Should remain as inline code
        assert 'embedded-service="oembed"' not in result
        assert "^5243" in result

    def test_us_stock_notation_inline_code_not_converted(self) -> None:
        """インラインコード内の米国株記法は変換されない."""
        result = markdown_to_html("Use `$GOOG` for Google stock")
        # Should remain as inline code
        assert 'embedded-service="oembed"' not in result
        assert "$GOOG" in result

    def test_jp_stock_in_text_not_converted(self) -> None:
        """文中の日本株記法は変換されない（単独行のみ対応）."""
        result = markdown_to_html("Stock code is ^5243 for note")
        # Should not be converted - only standalone lines are supported
        assert 'embedded-service="oembed"' not in result

    def test_us_stock_in_text_not_converted(self) -> None:
        """文中の米国株記法は変換されない（単独行のみ対応）."""
        result = markdown_to_html("Google stock is $GOOG today")
        # Should not be converted - only standalone lines are supported
        assert 'embedded-service="oembed"' not in result

    def test_multiple_stock_notations_converted(self) -> None:
        """複数の株価記法がそれぞれ変換される."""
        markdown = """# 注目銘柄

^5243

Some text here

$GOOG
"""
        result = markdown_to_html(markdown)
        # Both should be converted
        assert result.count('embedded-service="oembed"') == 2
        assert 'data-src="https://money.note.com/companies/5243"' in result
        assert 'data-src="https://money.note.com/us-companies/GOOG"' in result

    def test_jp_stock_notation_invalid_length_not_converted(self) -> None:
        """3桁以下の日本株記法は変換されない."""
        result = markdown_to_html("^123")
        # 3 digits - should not match (4-5 digits required)
        assert 'embedded-service="oembed"' not in result

    def test_us_stock_notation_lowercase_not_converted(self) -> None:
        """小文字の米国株記法は変換されない."""
        result = markdown_to_html("$goog")
        # Lowercase - should not match (uppercase required)
        assert 'embedded-service="oembed"' not in result


class TestGoogleSlidesEmbedUrlConversion:
    """Google Slidesプレゼンテーション埋め込みURL変換のテスト (Issue #224)."""

    def test_google_slides_url_becomes_embed(self) -> None:
        """Google SlidesのURLは埋め込みに変換される."""
        markdown = "https://docs.google.com/presentation/d/1W543BSd_0cL-Y3p7eRn-JWvr2_Dfo7wZGKJp6RbP4Qw/edit"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="googlepresentation"' in result
        assert (
            'data-src="https://docs.google.com/presentation/d/1W543BSd_0cL-Y3p7eRn-JWvr2_Dfo7wZGKJp6RbP4Qw/edit"'
            in result
        )
        assert "embedded-content-key=" in result

    def test_google_slides_pub_url_becomes_embed(self) -> None:
        """Google Slidesの/pub URLも埋め込みに変換される."""
        markdown = "https://docs.google.com/presentation/d/1W543BSd_0cL-Y3p7eRn-JWvr2_Dfo7wZGKJp6RbP4Qw/pub"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="googlepresentation"' in result

    def test_google_slides_url_with_surrounding_text(self) -> None:
        """テキストに囲まれたGoogle Slides URLも変換される."""
        markdown = """テスト文章です。

https://docs.google.com/presentation/d/1W543BSd_0cL-Y3p7eRn-JWvr2_Dfo7wZGKJp6RbP4Qw/edit

テスト続きです。"""
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="googlepresentation"' in result
        # 前後のテキストも保持される
        assert "テスト文章です" in result
        assert "テスト続きです" in result


class TestSpeakerDeckEmbedUrlConversion:
    """SpeakerDeck埋め込みURL変換のテスト (Issue #223)."""

    def test_speakerdeck_url_becomes_embed(self) -> None:
        """SpeakerDeckのURLは埋め込みに変換される."""
        markdown = "https://speakerdeck.com/tomohisa/introducing-decider-pattern-with-event-sourcing"
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="speakerdeck"' in result
        assert 'data-src="https://speakerdeck.com/tomohisa/introducing-decider-pattern-with-event-sourcing"' in result
        assert "embedded-content-key=" in result

    def test_speakerdeck_url_with_surrounding_text(self) -> None:
        """テキストに囲まれたSpeakerDeck URLも変換される."""
        markdown = """テスト文章です。

https://speakerdeck.com/tomohisa/introducing-decider-pattern-with-event-sourcing

テスト続きです。"""
        result = markdown_to_html(markdown)

        assert "<figure" in result
        assert 'embedded-service="speakerdeck"' in result
        # 前後のテキストも保持される
        assert "テスト文章です" in result
        assert "テスト続きです" in result


class TestLooseListParagraphs:
    """Loose list items (separated by blank lines) keep a single paragraph layer (Issue #272)."""

    def test_loose_list_items_have_single_paragraph(self) -> None:
        """Each loose list item contains exactly one <p>, not a nested <p><p>."""
        result = markdown_to_html("- a\n- b\n\n- c\n- d\n")

        items = re.findall(r"<li[^>]*>(.*?)</li>", result, re.DOTALL)
        assert len(items) == 4
        for item in items:
            assert len(re.findall(r"<p[\s>]", item)) == 1

    def test_tight_list_items_still_wrapped_in_paragraph(self) -> None:
        """Tight list items keep being wrapped in a single <p>."""
        result = markdown_to_html("- a\n- b\n")

        items = re.findall(r"<li[^>]*>(.*?)</li>", result, re.DOTALL)
        assert len(items) == 2
        for item in items:
            assert len(re.findall(r"<p[\s>]", item)) == 1

    def test_list_item_starting_with_code_block_is_not_wrapped(self) -> None:
        """An item starting with <pre> gets no <p>: note.com stores <p><pre> broken (Issue #296)."""
        result = markdown_to_html("- ```\n  code\n  ```\n- b\n")

        items = re.findall(r"<li[^>]*>(.*?)</li>", result, re.DOTALL)
        assert len(items) == 2
        assert items[0].startswith("<pre")
        assert re.match(r"<p[\s>]", items[1])


def _strip_ids(html: str) -> str:
    return re.sub(r'\s(?:name|id)="[0-9a-f-]{36}"', "", html)


class TestNoteCompatibleHtml:
    """Issue #296: HTML that note.com stores without breaking or dropping content."""

    def test_nested_list_wraps_each_item_text_before_the_nested_list(self) -> None:
        html = _strip_ids(markdown_to_html("- みかん\n  - 温州みかん\n  - 伊予柑\n- ぶどう\n"))

        assert html == (
            "<ul><li><p>みかん</p><ul><li><p>温州みかん</p></li><li><p>伊予柑</p></li></ul></li>"
            "<li><p>ぶどう</p></li></ul>"
        )

    def test_nested_ordered_list(self) -> None:
        html = _strip_ids(markdown_to_html("1. 親\n   1. 子\n"))

        assert html == "<ol><li><p>親</p><ol><li><p>子</p></li></ol></li></ol>"

    def test_list_item_starting_with_code_block_is_not_wrapped_in_paragraph(self) -> None:
        html = _strip_ids(markdown_to_html("- 前\n- ```\n  code first\n  ```\n- 後\n"))

        assert '<li><pre class="codeBlock"><code>code first\n</code></pre></li>' in html
        assert "<p><pre" not in html

    @pytest.mark.parametrize(
        ("markdown", "tag"),
        [
            ("# 見出し", "h2"),
            ("## 見出し", "h2"),
            ("### 見出し", "h3"),
            ("#### 見出し", "h3"),
            ("##### 見出し", "h3"),
            ("###### 見出し", "h3"),
        ],
    )
    def test_headings_use_only_levels_note_keeps(self, markdown: str, tag: str) -> None:
        # note.com stores only h2 and h3 and drops other headings with their text
        assert _strip_ids(markdown_to_html(markdown)) == f"<{tag}>見出し</{tag}>"

    def test_heading_tags_in_code_are_not_changed(self) -> None:
        html = markdown_to_html("```\n<h1>title</h1>\n```\n")

        assert "&lt;h1&gt;title&lt;/h1&gt;" in html


_TOC = "<table-of-contents></table-of-contents>"


def _aligned(alignment: str, text: str) -> str:
    return f'<p style="text-align: {alignment}">{text}</p>'


def _quoted(paragraph: str) -> str:
    return f"<figure><blockquote><p>{paragraph}</p></blockquote><figcaption></figcaption></figure>"


class TestBlockNotationWithoutBlankLine:
    """Issue #330: a [TOC] or alignment line at the start of a line is a block of its own.

    Without a blank line before or after it, the line used to join the
    paragraph, list item, blockquote or heading next to it, and the internal
    markers (§§TOC§§, §§ALIGN_...§§) were left in the HTML.
    """

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("- 項目 1\n- 項目 2\n[TOC]\n", f"<ul><li><p>項目 1</p></li><li><p>項目 2</p></li></ul>{_TOC}"),
            ("1. 項目\n[TOC]\n", f"<ol><li><p>項目</p></li></ol>{_TOC}"),
            ("段落\n[TOC]\n", f"<p>段落</p>{_TOC}"),
            ("[TOC]\n続き\n", f"{_TOC}<p>続き</p>"),
            ("前\n[TOC]\n後\n", f"<p>前</p>{_TOC}<p>後</p>"),
            ("[TOC]\n===\n", f"{_TOC}<p>===</p>"),
            ("> 引用\n[TOC]\n", f"{_quoted('引用')}{_TOC}"),
            ("- a\n[TOC]\n\n[TOC]\n", f"<ul><li><p>a</p></li></ul>{_TOC}"),
        ],
    )
    def test_toc_line_ends_the_block_before_it(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (
                "- 項目 1\n- 項目 2\n->中央<-\n",
                f"<ul><li><p>項目 1</p></li><li><p>項目 2</p></li></ul>{_aligned('center', '中央')}",
            ),
            ("- 項目 1\n->右\n", f"<ul><li><p>項目 1</p></li></ul>{_aligned('right', '右')}"),
            ("- 項目 1\n<-左\n", f"<ul><li><p>項目 1</p></li></ul>{_aligned('left', '左')}"),
            ("段落\n->中央<-\n", f"<p>段落</p>{_aligned('center', '中央')}"),
            ("->中央<-\n続き\n", f"{_aligned('center', '中央')}<p>続き</p>"),
            ("->a<-\n->b<-\n", f"{_aligned('center', 'a')}{_aligned('center', 'b')}"),
            ("->a<-\n===\n", f"{_aligned('center', 'a')}<p>===</p>"),
            ("> 引用\n->中央<-\n", f"{_quoted('引用')}{_aligned('center', '中央')}"),
        ],
    )
    def test_alignment_line_is_a_paragraph_of_its_own(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("~~~\n[TOC]\n->中央<-\n~~~\n", '<pre class="codeBlock"><code>[TOC]\n-&gt;中央&lt;-\n</code></pre>'),
            ("<div>\n[TOC]\n->中央<-\n</div>\n", "<div>[TOC] ->中央<-</div>"),
            ("<!--\n[TOC]\n-->\n", "<!-- [TOC] -->"),
        ],
    )
    def test_notation_in_code_and_html_blocks_is_kept_as_text(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected

    @pytest.mark.parametrize(
        "text",
        ["§§TOC§§", "§§ALIGN_CENTER§§中央§§/ALIGN§§"],
    )
    def test_text_that_looks_like_an_internal_marker_is_kept_as_text(self, text: str) -> None:
        assert _strip_ids(markdown_to_html(f"{text}\n")) == f"<p>{text}</p>"

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("- 項目\n\n  [TOC]\n", "<ul><li><p>項目</p><p>[TOC]</p></li></ul>"),
            ("- 項目\n  [TOC]\n", "<ul><li><p>項目<br>[TOC]</p></li></ul>"),
            ("- ->中央<-\n", "<ul><li><p>-&gt;中央&lt;-</p></li></ul>"),
            ("> ->中央<-\n", _quoted("-&gt;中央&lt;-")),
            ("> [TOC]\n", _quoted("[TOC]")),
            ("[TOC] \n", "<p>[TOC]</p>"),
            (" [TOC]\n", "<p>[TOC]</p>"),
            ("    [TOC]\n", '<pre class="codeBlock"><code>[TOC]\n</code></pre>'),
        ],
    )
    def test_notation_not_at_the_start_of_a_line_is_not_converted(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected


_YOUTUBE = "https://www.youtube.com/watch?v=NMHcEDcympM"
_X = "https://x.com/patraqushe/status/1326880858007990275"
_NOTE = "https://note.com/drillan/n/n7379c02632c9"
_GIST = "https://gist.github.com/drillan/71aab0a37b413be66bedf6c011d7cd37"
_JP_STOCK_URL = "https://money.note.com/companies/7203"
_US_STOCK_URL = "https://money.note.com/us-companies/AAPL"


def _strip_ids_and_keys(html: str) -> str:
    return re.sub(r'\sembedded-content-key="[^"]+"', "", _strip_ids(html))


def _embedded(url: str, service: str) -> str:
    return f'<figure data-src="{url}" embedded-service="{service}" contenteditable="false"></figure>'


class TestEmbedLineWithoutBlankLine:
    """Issue #333: a stock notation or embed URL line at the start of a line is an embed of its own.

    Without a blank line before or after it, the line used to join the
    paragraph, list item, blockquote or heading next to it, so no embed was
    made. Stock notation inside a ~~~ fence or an HTML block was replaced too.
    """

    @pytest.mark.parametrize(
        ("line", "embed"),
        [
            ("^7203", _embedded(_JP_STOCK_URL, "oembed")),
            ("$AAPL", _embedded(_US_STOCK_URL, "oembed")),
            (_YOUTUBE, _embedded(_YOUTUBE, "youtube")),
            (_X, _embedded(_X, "twitter")),
            (_NOTE, _embedded(_NOTE, "note")),
            (_GIST, _embedded(_GIST, "gist")),
        ],
    )
    @pytest.mark.parametrize(
        ("before", "before_html"),
        [
            ("- 項目", "<ul><li><p>項目</p></li></ul>"),
            ("1. 項目", "<ol><li><p>項目</p></li></ol>"),
            ("段落", "<p>段落</p>"),
            ("> 引用", _quoted("引用")),
            ("| a | b |\n|---|---|\n| 1 | 2 |", "<p>| a | b |<br>|---|---|<br>| 1 | 2 |</p>"),
        ],
    )
    def test_line_ends_the_block_before_it(self, before: str, before_html: str, line: str, embed: str) -> None:
        assert _strip_ids_and_keys(markdown_to_html(f"{before}\n{line}\n")) == f"{before_html}{embed}"

    @pytest.mark.parametrize(
        ("line", "embed"),
        [
            ("^7203", _embedded(_JP_STOCK_URL, "oembed")),
            (_YOUTUBE, _embedded(_YOUTUBE, "youtube")),
        ],
    )
    @pytest.mark.parametrize(
        ("after", "after_html"),
        [
            ("段落", "<p>段落</p>"),
            ("===", "<p>===</p>"),
            ("---", "<hr />"),
        ],
    )
    def test_line_is_not_continued_by_the_next_line(self, line: str, embed: str, after: str, after_html: str) -> None:
        assert _strip_ids_and_keys(markdown_to_html(f"{line}\n{after}\n")) == f"{embed}{after_html}"

    def test_line_between_paragraph_lines(self) -> None:
        html = _strip_ids_and_keys(markdown_to_html(f"前\n{_YOUTUBE}\n後\n"))

        assert html == f"<p>前</p>{_embedded(_YOUTUBE, 'youtube')}<p>後</p>"

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("~~~\n^7203\n$AAPL\n~~~\n", '<pre class="codeBlock"><code>^7203\n$AAPL\n</code></pre>'),
            ("```\n^7203\n$AAPL\n```\n", '<pre class="codeBlock"><code>^7203\n$AAPL\n</code></pre>'),
            ("    ^7203\n", '<pre class="codeBlock"><code>^7203\n</code></pre>'),
            ("<div>\n^7203\n$AAPL\n</div>\n", "<div>^7203 $AAPL</div>"),
            ("<!--\n^7203\n-->\n", "<!-- ^7203 -->"),
            (f"~~~\n{_YOUTUBE}\n~~~\n", f'<pre class="codeBlock"><code>{_YOUTUBE}\n</code></pre>'),
        ],
    )
    def test_line_in_code_and_html_blocks_is_kept_as_text(self, markdown: str, expected: str) -> None:
        assert _strip_ids_and_keys(markdown_to_html(markdown)) == expected

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (f"見て {_YOUTUBE} です\n", f"<p>見て {_YOUTUBE} です</p>"),
            (
                "段落\n<https://example.com/>\n",
                '<p>段落<br><a href="https://example.com/">https://example.com/</a></p>',
            ),
            (f"段落\n  {_YOUTUBE}\n", f"<p>段落<br>{_YOUTUBE}</p>"),
            ("- 項目\n  ^7203\n", "<ul><li><p>項目<br>^7203</p></li></ul>"),
            (f"- {_YOUTUBE}\n", f"<ul><li><p>{_YOUTUBE}</p></li></ul>"),
            ("> ^7203\n", _quoted("^7203")),
            (f"段落\n{_YOUTUBE}  \n", f"<p>段落<br>{_YOUTUBE}</p>"),
            ("^7203 \n", "<p>^7203</p>"),
            ("段落\n^123\n", "<p>段落<br>^123</p>"),
            ("段落\n$aapl\n", "<p>段落<br>$aapl</p>"),
        ],
    )
    def test_line_out_of_scope_is_not_converted(self, markdown: str, expected: str) -> None:
        assert _strip_ids_and_keys(markdown_to_html(markdown)) == expected


class TestLineBreak:
    """Issue #335: a line break inside a paragraph is <br>, as note.com's editor sends it.

    The editor sends Enter and Shift+Enter inside a paragraph alike as
    <p>1行目<br>2行目</p> (dev account, 2026-12-02). A soft break (two lines
    without a blank line) used to vanish, joining the lines.
    """

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("段落\n次の行\n", "<p>段落<br>次の行</p>"),
            ("first line\nsecond line\n", "<p>first line<br>second line</p>"),
            ("a \nb\n", "<p>a<br>b</p>"),
            ("- a\n  b\n- c\n", "<ul><li><p>a<br>b</p></li><li><p>c</p></li></ul>"),
            ("- a\nb\n", "<ul><li><p>a<br>b</p></li></ul>"),
            ("- a\n  b\n\n- c\n", "<ul><li><p>a<br>b</p></li><li><p>c</p></li></ul>"),
            ("1. a\n   b\n", "<ol><li><p>a<br>b</p></li></ol>"),
            ("- a\n  - b\n    c\n", "<ul><li><p>a</p><ul><li><p>b<br>c</p></li></ul></li></ul>"),
            ("*a\nb*\n", "<p><em>a<br>b</em></p>"),
            ("a\nb\n===\n", "<h2>a<br>b</h2>"),
        ],
    )
    def test_soft_break_is_br(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected

    @pytest.mark.parametrize("markdown", ["a  \nb\n", "a\\\nb\n"])
    def test_hard_break_is_br_without_slash(self, markdown: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == "<p>a<br>b</p>"

    def test_every_paragraph_of_a_blockquote_gets_br(self) -> None:
        result = markdown_to_html("> a\n> b\n>\n> c\n> d\n")

        assert _strip_ids(result) == _quoted("a<br>b</p><p>c<br>d")

    def test_citation_after_line_break_is_still_extracted(self) -> None:
        result = markdown_to_html("> a\n> b\n> — Src\n")

        assert _strip_ids(result) == (
            "<figure><blockquote><p>a<br>b</p></blockquote><figcaption>Src</figcaption></figure>"
        )

    def test_newlines_in_code_block_are_kept(self) -> None:
        result = markdown_to_html("```\na\nb\n```\n")

        assert "<code>a\nb\n</code>" in _strip_ids(result)
        assert "<br>" not in result


class TestNestedBlockquote:
    """Issue #409: only the outermost quote is wrapped in <figure>, and the tags nest.

    The quote pattern paired the outer <blockquote> with the inner
    </blockquote>, so the outer </blockquote> came after </figure>. On the
    dev account (2026-12-02, #409 comment) note.com displays a nested quote as
    one quote either way, and an inner <figure> leaves its <figcaption> inside
    the outer <blockquote>, so the inner quote is not wrapped.
    """

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            pytest.param(
                "> > nested\n",
                "<figure><blockquote><blockquote><p>nested</p></blockquote></blockquote>"
                "<figcaption></figcaption></figure>",
                id="two-levels",
            ),
            pytest.param(
                "> > > deep\n",
                "<figure><blockquote><blockquote><blockquote><p>deep</p></blockquote></blockquote></blockquote>"
                "<figcaption></figcaption></figure>",
                id="three-levels",
            ),
            pytest.param(
                "> a\n>\n> > b\n>\n> c\n",
                "<figure><blockquote><p>a</p><blockquote><p>b</p></blockquote><p>c</p></blockquote>"
                "<figcaption></figcaption></figure>",
                id="between-paragraphs",
            ),
            pytest.param(
                "> a\n> > b\n> — c\n",
                "<figure><blockquote><p>a</p><blockquote><p>b</p></blockquote></blockquote>"
                "<figcaption>c</figcaption></figure>",
                id="citation",
            ),
            pytest.param(
                "> > a\n\n> b\n",
                "<figure><blockquote><blockquote><p>a</p></blockquote></blockquote><figcaption></figcaption></figure>"
                "<figure><blockquote><p>b</p></blockquote><figcaption></figcaption></figure>",
                id="next-quote",
            ),
        ],
    )
    def test_only_outermost_quote_is_wrapped(self, markdown: str, expected: str) -> None:
        assert _strip_ids(markdown_to_html(markdown)) == expected


class TestAlignedUrl:
    """A URL in an aligned line stays text, so its alignment is kept (Issue #475)."""

    @pytest.mark.parametrize("url", ["https://example.com/a", "https://www.youtube.com/watch?v=NMHcEDcympM"])
    @pytest.mark.parametrize(
        ("notation", "alignment"), [("->{}<-", "center"), ("->{}", "right"), ("<-{}", "left")], ids=str
    )
    def test_alignment_is_kept(self, url: str, notation: str, alignment: str) -> None:
        html = re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(notation.format(url)))

        assert html == f'<p style="text-align: {alignment}">{url}</p>'
        assert html_to_markdown(html) == notation.format(url)


class TestNewlineInTag:
    """A newline between a tag's name and attributes separates them (Issue #475)."""

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ('a <span\nclass="x">b</span>', '<p>a <span class="x">b</span></p>'),
            ('<div\nclass="x"\n>\nb\n</div>', '<div class="x" >b</div>'),
            ('<div title="a > b\nc">d</div>', '<div title="a > b c">d</div>'),
            ("<div title='a > b\nc'>d</div>", "<div title='a > b c'>d</div>"),
        ],
    )
    def test_becomes_a_space(self, markdown: str, expected: str) -> None:
        assert re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown)) == expected


class TestNewlineInHtmlBlock:
    """A newline between two characters of text separates words (Issue #475)."""

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("<div>a\nb\nc</div>", "<div>a b c</div>"),
            ("<div>\na\n</div>\n<div>b</div>", "<div>a</div><div>b</div>"),
            ("<div>a\n<p>b</p>\nc</div>", "<div>a<p>b</p>c</div>"),
        ],
    )
    def test_between_text_becomes_a_space(self, markdown: str, expected: str) -> None:
        assert re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html(markdown)) == expected

    def test_code_blocks_stay_next_to_each_other(self) -> None:
        html = re.sub(r'\s(?:name|id)="[^"]*"', "", markdown_to_html("```\na\nb\n```\n\n```\nc\n```"))

        assert html == ('<pre class="codeBlock"><code>a\nb\n</code></pre><pre class="codeBlock"><code>c\n</code></pre>')

    def test_text_like_a_placeholder_is_text(self) -> None:
        html = markdown_to_html("__PRE_BLOCK_0__ \\_\\_PRE_BLOCK_0\\_\\_\n\n```\na\n```")

        assert html.count("<pre") == 1
        assert "__PRE_BLOCK_0__" in html
