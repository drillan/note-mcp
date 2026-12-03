"""Unit tests for file_parser module.

Tests for parsing Markdown files with YAML frontmatter,
extracting titles from H1/H2 headings, and detecting local images.
"""

from __future__ import annotations

from pathlib import Path

import pytest


class TestParsedArticle:
    """Tests for ParsedArticle dataclass."""

    def test_parsed_article_creation(self) -> None:
        """ParsedArticle should store all fields correctly."""
        from note_mcp.utils.file_parser import LocalImage, ParsedArticle

        local_images = [
            LocalImage(
                markdown_path="./images/test.png",
                absolute_path=Path("/path/to/images/test.png"),
                alt_text="Test image",
            )
        ]
        article = ParsedArticle(
            title="Test Title",
            body="Test body content",
            tags=["tag1", "tag2"],
            local_images=local_images,
            source_path=Path("/path/to/file.md"),
        )

        assert article.title == "Test Title"
        assert article.body == "Test body content"
        assert article.tags == ["tag1", "tag2"]
        assert len(article.local_images) == 1
        assert article.local_images[0].markdown_path == "./images/test.png"
        assert article.source_path == Path("/path/to/file.md")

    def test_parsed_article_defaults(self) -> None:
        """ParsedArticle should have sensible defaults."""
        from note_mcp.utils.file_parser import ParsedArticle

        article = ParsedArticle(title="Title", body="Body")

        assert article.tags == []
        assert article.local_images == []
        assert article.source_path is None


class TestLocalImage:
    """Tests for LocalImage dataclass."""

    def test_local_image_creation(self) -> None:
        """LocalImage should store all fields correctly."""
        from note_mcp.utils.file_parser import LocalImage

        image = LocalImage(
            markdown_path="./images/test.png",
            absolute_path=Path("/path/to/images/test.png"),
            alt_text="Test alt text",
        )

        assert image.markdown_path == "./images/test.png"
        assert image.absolute_path == Path("/path/to/images/test.png")
        assert image.alt_text == "Test alt text"

    def test_local_image_default_alt_text(self) -> None:
        """LocalImage should have empty alt_text by default."""
        from note_mcp.utils.file_parser import LocalImage

        image = LocalImage(
            markdown_path="./images/test.png",
            absolute_path=Path("/path/to/images/test.png"),
        )

        assert image.alt_text == ""


class TestParseMarkdownFile:
    """Tests for parse_markdown_file function."""

    def test_parse_with_yaml_frontmatter(self, tmp_path: Path) -> None:
        """Should extract title and tags from YAML frontmatter."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: YAML Title
tags:
  - tag1
  - tag2
---

This is the body content.

More body text here.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "YAML Title"
        assert result.tags == ["tag1", "tag2"]
        assert "This is the body content." in result.body
        assert "More body text here." in result.body
        assert "---" not in result.body  # Frontmatter should be stripped
        assert "title:" not in result.body  # Frontmatter should be stripped

    def test_parse_with_h1_title(self, tmp_path: Path) -> None:
        """Should extract title from first H1 and remove it from body."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Article Title

This is the body content.

## Section 1

Some section content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "Article Title"
        assert "# Article Title" not in result.body  # H1 should be removed
        assert "This is the body content." in result.body
        assert "## Section 1" in result.body  # H2 should remain

    def test_parse_with_h2_title_fallback(self, tmp_path: Path) -> None:
        """Should use first H2 as title if no H1 exists."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """## First Section Title

This is the body content.

### Subsection

Some content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "First Section Title"
        # H2 used for title should be removed from body
        assert "## First Section Title" not in result.body
        assert "This is the body content." in result.body

    def test_parse_with_yaml_and_h1(self, tmp_path: Path) -> None:
        """YAML title takes precedence over H1, and H1 is NOT removed."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: YAML Title
---

# H1 Title

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "YAML Title"
        # H1 should remain in body since title is from YAML
        assert "# H1 Title" in result.body
        assert "Body content." in result.body

    def test_parse_without_title_raises_error(self, tmp_path: Path) -> None:
        """Should raise ValueError if no title can be extracted."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """Just some body content without any title.

No headings here.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        with pytest.raises(ValueError, match="タイトルが見つかりません"):
            parse_markdown_file(md_file)

    def test_parse_nonexistent_file_raises_error(self) -> None:
        """Should raise FileNotFoundError for non-existent file."""
        from note_mcp.utils.file_parser import parse_markdown_file

        with pytest.raises(FileNotFoundError):
            parse_markdown_file(Path("/nonexistent/file.md"))

    def test_parse_with_string_path(self, tmp_path: Path) -> None:
        """Should accept string path as well as Path object."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(str(md_file))

        assert result.title == "Title"
        assert result.source_path == md_file


class TestLocalImageDetection:
    """Tests for detecting local images in Markdown content."""

    def test_detect_relative_image(self, tmp_path: Path) -> None:
        """Should detect relative image paths."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![Alt text](./images/test.png)

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 1
        assert result.local_images[0].markdown_path == "./images/test.png"
        assert result.local_images[0].alt_text == "Alt text"
        assert result.local_images[0].absolute_path == tmp_path / "images" / "test.png"

    def test_detect_multiple_images(self, tmp_path: Path) -> None:
        """Should detect multiple local images."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![First image](./images/first.png)

Some text here.

![Second image](../shared/second.jpg)
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 2
        assert result.local_images[0].markdown_path == "./images/first.png"
        assert result.local_images[1].markdown_path == "../shared/second.jpg"

    def test_ignore_url_images(self, tmp_path: Path) -> None:
        """Should ignore images with http/https URLs."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![Online image](https://example.com/image.png)

![Another online](http://example.com/image.jpg)

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 0

    def test_ignore_data_uri_images(self, tmp_path: Path) -> None:
        """Should ignore data URI images."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![Data image](data:image/png;base64,iVBORw0KGgo...)

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 0

    def test_mixed_local_and_url_images(self, tmp_path: Path) -> None:
        """Should only capture local images, ignoring URL images."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![Local image](./images/local.png)

![URL image](https://example.com/remote.png)

![Another local](../other/image.jpg)
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 2
        assert result.local_images[0].markdown_path == "./images/local.png"
        assert result.local_images[1].markdown_path == "../other/image.jpg"

    def test_empty_alt_text(self, tmp_path: Path) -> None:
        """Should handle images with empty alt text."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

![](./images/no-alt.png)
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 1
        assert result.local_images[0].alt_text == ""


class TestYAMLFrontmatterEdgeCases:
    """Tests for edge cases in YAML frontmatter parsing."""

    @pytest.mark.parametrize(
        ("frontmatter", "reason"),
        [
            ("title: [unclosed bracket\ninvalid: yaml: here", "YAML として読めません"),
            ("title: a: b\ntags: [x]", "YAML として読めません"),
            ("important text", "「キー: 値」の形ではありません"),
            ("- a\n- b", "「キー: 値」の形ではありません"),
            ("false", "「キー: 値」の形ではありません"),
        ],
    )
    def test_invalid_frontmatter_is_an_error(self, tmp_path: Path, frontmatter: str, reason: str) -> None:
        """It was dropped with its text, and the article went on without it (Issue #475)."""
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"---\n{frontmatter}\n---\n\n# Title\n\nBody content.\n", encoding="utf-8")

        with pytest.raises(ValueError, match=reason):
            parse_markdown_file(md_file)

    @pytest.mark.parametrize("frontmatter", ["---\n---\n", "---\n\n---\n", "---\n# comment\n---\n", "---\n{}\n---\n"])
    def test_empty_frontmatter_is_dropped(self, tmp_path: Path, frontmatter: str) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"{frontmatter}# Title\n\na\n\n---\n\nb\n", encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert (result.title, result.body) == ("Title", "a\n\n---\n\nb")

    def test_frontmatter_ends_at_a_line_of_three_hyphens(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: |\n  a\n  ---\n  b\ntags: [x]\n--- \nbody\n", encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert (result.title, result.tags, result.body) == ("a\n---\nb", ["x"], "body")

    def test_byte_order_mark_is_dropped(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: T\ntags: [x]\n---\nbody", encoding="utf-8-sig")

        result = parse_markdown_file(md_file)

        assert (result.title, result.tags, result.body) == ("T", ["x"], "body")

    def test_yaml_with_single_tag_as_string(self, tmp_path: Path) -> None:
        """Should handle tags as single string in YAML."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
tags: single-tag
---

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.tags == ["single-tag"]

    def test_yaml_with_empty_title(self, tmp_path: Path) -> None:
        """Should fallback to H1 when YAML title is empty."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: ""
---

# Actual Title

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "Actual Title"

    def test_yaml_without_ending_delimiter(self, tmp_path: Path) -> None:
        """Should handle YAML without ending ---."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Missing End

# Another Title

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        # This should not parse as YAML (no ending ---), so fallback to H1
        result = parse_markdown_file(md_file)

        assert result.title == "Another Title"


class TestBodyNormalization:
    """Tests for body content normalization."""

    def test_strip_leading_trailing_whitespace(self, tmp_path: Path) -> None:
        """Body should not have excessive leading/trailing whitespace."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
---


Body with leading blank lines.


"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        # Body should be stripped
        assert result.body == "Body with leading blank lines."

    def test_preserve_internal_blank_lines(self, tmp_path: Path) -> None:
        """Internal blank lines in body should be preserved."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """# Title

First paragraph.

Second paragraph.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert "First paragraph." in result.body
        assert "Second paragraph." in result.body
        # There should be a blank line between paragraphs
        assert "First paragraph.\n\nSecond paragraph." in result.body


class TestEyecatchParsing:
    """Tests for eyecatch image parsing from YAML frontmatter."""

    def test_parse_with_eyecatch_relative_path(self, tmp_path: Path) -> None:
        """Should extract eyecatch path from YAML frontmatter."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
eyecatch: ./images/header.png
---

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.eyecatch is not None
        assert result.eyecatch == tmp_path / "images" / "header.png"

    def test_parse_with_eyecatch_and_tags(self, tmp_path: Path) -> None:
        """Should extract eyecatch along with title and tags."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Article Title
tags: [Python, MCP]
eyecatch: ./images/eyecatch.jpg
---

This is the body.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.title == "Article Title"
        assert result.tags == ["Python", "MCP"]
        assert result.eyecatch == tmp_path / "images" / "eyecatch.jpg"

    def test_parse_without_eyecatch(self, tmp_path: Path) -> None:
        """Should have None eyecatch when not specified."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
---

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.eyecatch is None

    def test_parse_with_empty_eyecatch(self, tmp_path: Path) -> None:
        """Should have None eyecatch when value is empty string."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
eyecatch: ""
---

Body content.
"""
        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.eyecatch is None

    def test_parse_eyecatch_with_parent_directory(self, tmp_path: Path) -> None:
        """Should resolve eyecatch path with parent directory reference."""
        from note_mcp.utils.file_parser import parse_markdown_file

        content = """---
title: Test Title
eyecatch: ../shared/header.png
---

Body content.
"""
        subdir = tmp_path / "articles"
        subdir.mkdir()
        md_file = subdir / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert result.eyecatch is not None
        assert result.eyecatch == (subdir / ".." / "shared" / "header.png").resolve()

    def test_parsed_article_eyecatch_default(self) -> None:
        """ParsedArticle should have None eyecatch by default."""
        from note_mcp.utils.file_parser import ParsedArticle

        article = ParsedArticle(title="Title", body="Body")

        assert article.eyecatch is None

    def test_parsed_article_with_eyecatch(self) -> None:
        """ParsedArticle should store eyecatch path correctly."""
        from note_mcp.utils.file_parser import ParsedArticle

        eyecatch_path = Path("/path/to/eyecatch.png")
        article = ParsedArticle(
            title="Title",
            body="Body",
            eyecatch=eyecatch_path,
        )

        assert article.eyecatch == eyecatch_path


class TestTags:
    """Tags that are no strings were dropped or changed without a word (Issue #475)."""

    @pytest.mark.parametrize(
        "tags", ["2026", "0", "false", "{a: b}", "{}", "2026-01-01", "[2026]", "[a, yes]", "[[a]]"]
    )
    def test_other_values_are_an_error(self, tmp_path: Path, tags: str) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"---\ntitle: T\ntags: {tags}\n---\nbody", encoding="utf-8")

        with pytest.raises(ValueError, match="引用符で囲んで"):
            parse_markdown_file(md_file)

    @pytest.mark.parametrize(
        ("tags", "expected"),
        [("", []), ("[]", []), ('""', []), ("a", ["a"]), ('"2026"', ["2026"]), ('["2026", a, ""]', ["2026", "a"])],
    )
    def test_strings_are_kept(self, tmp_path: Path, tags: str, expected: list[str]) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"---\ntitle: T\ntags: {tags}\n---\nbody", encoding="utf-8")

        assert parse_markdown_file(md_file).tags == expected


class TestBodyAroundTitle:
    """The body keeps its first indentation and its paragraphs (Issue #475)."""

    @pytest.mark.parametrize(
        ("content", "body"),
        [
            ("---\ntitle: T\n---\n\n    a\n    b\n\nc\n", "    a\n    b\n\nc"),
            ("# T\n\n    a\n\nc\n", "    a\n\nc"),
            ("# T\n \t\n\ta\n", "\ta"),
            ("a\n# T\nb\n", "a\n\nb"),
            ("a\n\n# T\nb\n", "a\n\nb"),
            ("- a\n# T\n\nb\n", "- a\n\nb"),
            ("a\n# T", "a"),
        ],
    )
    def test_body(self, tmp_path: Path, content: str, body: str) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(content, encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert (result.title, result.body) == ("T", body)


class TestTitleOutsideCode:
    """A line in a code block or HTML block is not the title (Issue #475)."""

    @pytest.mark.parametrize(
        "block",
        [
            "```sh\npip x\n# install\n```",
            "~~~\n# install\n~~~",
            "- a\n\n  ```\n  # in the item\n  ```",
            "<!--\n# hidden\n-->",
        ],
    )
    @pytest.mark.parametrize("marker", ["#", "##"])
    def test_code_is_kept(self, tmp_path: Path, block: str, marker: str) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"{block}\n\n{marker} Real\n\nbody\n", encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert (result.title, result.body) == ("Real", f"{block}\n\nbody")

    def test_the_heading_is_removed_not_the_same_line_in_code(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text("```\n# T\n```\n\n# T\n\nbody\n", encoding="utf-8")

        assert parse_markdown_file(md_file).body == "```\n# T\n```\n\nbody"

    def test_only_code_has_no_title(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text("```\n# install\n```\n", encoding="utf-8")

        with pytest.raises(ValueError, match="タイトルが見つかりません"):
            parse_markdown_file(md_file)

    def test_full_width_space_after_the_marker(self, tmp_path: Path) -> None:
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text("#　題\n\nbody\n", encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert (result.title, result.body) == ("題", "body")


_UPLOADED = "https://assets.st-note.com/x.png"


class TestLocalImagesAsTheConversionReadsThem:
    """Local images are the ones markdown_to_html makes images of (Issue #475)."""

    @pytest.mark.parametrize(
        "text",
        [
            "```\n![a](./a.png)\n```",
            "~~~md\n![a](./a.png)\n~~~",
            "    ![a](./a.png)",
            "`![a](./a.png)`",
            "`` ` ![a](./a.png) ``",
            r"\![a](./a.png)",
            r"!\[a](./a.png)",
            "<!-- ![a](./a.png) -->",
            "![a]()",
        ],
    )
    def test_text_is_no_image(self, text: str) -> None:
        from note_mcp.utils.file_parser import _detect_local_images, replace_local_image_path

        body = f"b\n\n{text}\n\n![c](./c.png)"

        assert [image.markdown_path for image in _detect_local_images(body, Path("/d"))] == ["./c.png"]
        assert replace_local_image_path(body, "./a.png", _UPLOADED) == body

    def test_same_path_in_code_is_not_replaced(self) -> None:
        from note_mcp.utils.file_parser import replace_local_image_path

        body = "`![a](./a.png)` ![a](./a.png)\n\n```\n![a](./a.png)\n```"

        expected = f"`![a](./a.png)` ![a]({_UPLOADED})\n\n```\n![a](./a.png)\n```"
        assert replace_local_image_path(body, "./a.png", _UPLOADED) == expected

    @pytest.mark.parametrize(
        ("image", "path", "replaced"),
        [
            ("![a](a(1).png)", "a(1).png", "![a]({})"),
            ('![a](a(1).png "b")', "a(1).png", '![a]({} "b")'),
            ("![a](<my file.png>)", "my file.png", "![a]({})"),
            ("![a](<my file.png> 'b')", "my file.png", "![a]({} 'b')"),
            (r"![a](a\(1.png)", "a(1.png", "![a]({})"),
            ("![a](a&amp;b.png)", "a&b.png", "![a]({})"),
            ("![a](my file (1).png)", "my file (1).png", "![a]({})"),
            ("![a](my file (1).png (b))", "my file (1).png", "![a]({} (b))"),
            ("![a](my (file.png)", "my (file.png", "![a]({})"),
            ("![a [b] c](a.png)", "a.png", "![a [b] c]({})"),
            ("[![a](a.png)](https://www.python.org/)", "a.png", "[![a]({})](https://www.python.org/)"),
            ("![a][r]", "r.png", '![a]({} "t\\"")'),
            ("![r][]", "r.png", '![r]({} "t\\"")'),
            ("![r]", "r.png", '![r]({} "t\\"")'),
        ],
    )
    @pytest.mark.parametrize(
        "context",
        [
            "{}",
            "b\n{} c\nd",
            "## {} ##",
            "{}\n===",
            "->{}<-",
            "- b\n\n  1. c\n     {}\n- d",
            "-\t{}",
            "> b\n> > {}\nlazy {}",
            "**b {}** c  \n{}",
        ],
    )
    def test_path_and_replacement(self, image: str, path: str, replaced: str, context: str) -> None:
        from note_mcp.utils.file_parser import _detect_local_images, replace_local_image_path

        references = '\n\n[r]: r.png "t\\""\n'
        body = context.replace("{}", image) + references

        images = _detect_local_images(body, Path("/d"))

        assert [image.markdown_path for image in images] == [path] * context.count("{}")
        assert {image.absolute_path for image in images} == {Path("/d") / path}
        expected = context.replace("{}", replaced.replace("{}", _UPLOADED)) + references
        assert replace_local_image_path(body, path, _UPLOADED) == expected

    def test_percent_encoded_path(self, tmp_path: Path) -> None:
        """Decoded, unless a file has the name as it is written."""
        from note_mcp.utils.file_parser import _detect_local_images

        (tmp_path / "b%20c.png").touch()

        images = _detect_local_images("![a](my%20file.png) ![b](b%20c.png) ![c](100%.png)", tmp_path)

        assert [image.markdown_path for image in images] == ["my%20file.png", "b%20c.png", "100%.png"]
        assert [image.absolute_path.name for image in images] == ["my file.png", "b%20c.png", "100%.png"]


class TestLocalImageCaption:
    """Local images with a Markdown title (caption) are detected and replaced (Issue #273)."""

    def test_detect_image_with_caption(self, tmp_path: Path) -> None:
        """The caption is not part of the detected path."""
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text('# Title\n\n![説明](./images/a.png "キャプション")\n', encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert len(result.local_images) == 1
        assert result.local_images[0].markdown_path == "./images/a.png"
        assert result.local_images[0].alt_text == "説明"
        assert result.local_images[0].absolute_path == tmp_path / "images" / "a.png"

    def test_replace_local_image_path_keeps_caption(self) -> None:
        """Replacing the path keeps the caption as written."""
        from note_mcp.utils.file_parser import replace_local_image_path

        body = '![説明](./images/a.png "キャプション")\n\n![b](./images/b.png)'

        result = replace_local_image_path(body, "./images/a.png", "https://assets.st-note.com/a.png")

        assert result == '![説明](https://assets.st-note.com/a.png "キャプション")\n\n![b](./images/b.png)'

    def test_replace_local_image_path_without_caption(self) -> None:
        """Images without a caption are replaced as before."""
        from note_mcp.utils.file_parser import replace_local_image_path

        result = replace_local_image_path("![b](./images/b.png)", "./images/b.png", "https://assets.st-note.com/b.png")

        assert result == "![b](https://assets.st-note.com/b.png)"

    @pytest.mark.parametrize(
        ("image_markdown", "expected_path"),
        [
            ("![a](./my image.png)", "./my image.png"),
            ('![a](./my image.png "cap")', "./my image.png"),
            ("![a](./a.png 'cap')", "./a.png"),
            ("![a](./a.png (cap))", "./a.png"),
        ],
    )
    def test_detect_path_with_spaces_and_title_forms(
        self, tmp_path: Path, image_markdown: str, expected_path: str
    ) -> None:
        """Paths with spaces and all CommonMark title forms (\"\", '', ()) are detected."""
        from note_mcp.utils.file_parser import parse_markdown_file

        md_file = tmp_path / "test.md"
        md_file.write_text(f"# Title\n\n{image_markdown}\n", encoding="utf-8")

        result = parse_markdown_file(md_file)

        assert [img.markdown_path for img in result.local_images] == [expected_path]

    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            ("![a](./my image.png)", "![a](https://assets.st-note.com/x.png)"),
            ("![a](./my image.png 'cap')", "![a](https://assets.st-note.com/x.png 'cap')"),
            ("![a](./my image.png (cap))", "![a](https://assets.st-note.com/x.png (cap))"),
        ],
    )
    def test_replace_path_with_spaces_and_title_forms(self, body: str, expected: str) -> None:
        """Replacement handles paths with spaces and keeps any title form."""
        from note_mcp.utils.file_parser import replace_local_image_path

        assert replace_local_image_path(body, "./my image.png", "https://assets.st-note.com/x.png") == expected
