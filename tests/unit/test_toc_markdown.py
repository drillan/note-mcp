"""Unit tests for TOC markdown conversion."""

from note_mcp.utils.markdown_to_html import markdown_to_html

_TOC_ELEMENT = "<table-of-contents"


class TestTocLineDetection:
    """Which lines become a table of contents."""

    def test_toc_at_start(self) -> None:
        assert _TOC_ELEMENT in markdown_to_html("[TOC]\n## Heading")

    def test_toc_in_middle(self) -> None:
        assert _TOC_ELEMENT in markdown_to_html("# Title\n\n[TOC]\n\n## Section")

    def test_no_toc(self) -> None:
        assert _TOC_ELEMENT not in markdown_to_html("# Title\n## Section")

    def test_partial_toc_is_text(self) -> None:
        result = markdown_to_html("[TOC and more text")
        assert _TOC_ELEMENT not in result
        assert "[TOC and more text" in result

    def test_toc_with_text_after_on_same_line_is_text(self) -> None:
        result = markdown_to_html("[TOC] some text after")
        assert _TOC_ELEMENT not in result
        assert "[TOC] some text after" in result

    def test_toc_with_text_before_on_same_line_is_text(self) -> None:
        result = markdown_to_html("Some text [TOC]")
        assert _TOC_ELEMENT not in result
        assert "Some text [TOC]" in result


class TestTocConversion:
    """How [TOC] lines are converted."""

    def test_only_first_toc_is_converted_and_the_rest_removed(self) -> None:
        result = markdown_to_html("[TOC]\n## A\n[TOC]\n## B")
        assert result.count(_TOC_ELEMENT) == 1
        assert "[TOC]" not in result

    def test_toc_in_code_block_is_kept(self) -> None:
        result = markdown_to_html("```\n[TOC]\n```\n\n[TOC]")
        assert ">[TOC]\n</code></pre>" in result
        assert result.count(_TOC_ELEMENT) == 1

    def test_toc_in_inline_code_is_kept(self) -> None:
        result = markdown_to_html("Use `[TOC]` marker\n\n[TOC]")
        assert ">Use `[TOC]` marker</p>" in result
        assert result.count(_TOC_ELEMENT) == 1

    def test_toc_at_document_start(self) -> None:
        assert markdown_to_html("[TOC]\n# Title").startswith(_TOC_ELEMENT)

    def test_toc_at_document_end(self) -> None:
        assert markdown_to_html("# Title\n[TOC]").endswith("</table-of-contents>")


class TestMarkdownToHtmlWithToc:
    """Tests for markdown_to_html with TOC support.

    Issue #117: TOC is now converted directly to <table-of-contents> element
    instead of placeholder, enabling API-based article creation without browser.
    """

    def test_toc_converted_to_custom_element(self) -> None:
        """[TOC] is converted to <table-of-contents> custom element."""
        content = "# Title\n\n[TOC]\n\n## Section\nText"
        result = markdown_to_html(content)
        assert "<table-of-contents" in result
        assert "</table-of-contents>" in result
        assert "[TOC]" not in result
        assert "§§TOC§§" not in result
        assert "<h2 " in result  # note.com keeps only h2 and h3 (Issue #296)
        assert "<h2 " in result or "<h2>" in result

    def test_toc_element_has_uuid_attributes(self) -> None:
        """TOC element has name and id attributes with UUID."""
        content = "# Title\n\n[TOC]\n\n## Section"
        result = markdown_to_html(content)
        assert '<table-of-contents name="' in result
        assert 'id="' in result
        # Verify it's a valid UUID format (8-4-4-4-12 hex chars)
        import re

        uuid_pattern = r'name="([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})"'
        assert re.search(uuid_pattern, result) is not None

    def test_toc_with_other_features(self) -> None:
        """[TOC] works alongside other markdown features."""
        content = "# Title\n\n[TOC]\n\n**bold** and *italic*\n\n## Section"
        result = markdown_to_html(content)
        assert "<table-of-contents" in result
        assert "<strong>" in result
        assert "<em>" in result

    def test_empty_content_with_only_toc(self) -> None:
        """Content with only [TOC] is converted to custom element."""
        content = "[TOC]"
        result = markdown_to_html(content)
        assert "<table-of-contents" in result
        assert "</table-of-contents>" in result
        assert "§§TOC§§" not in result
