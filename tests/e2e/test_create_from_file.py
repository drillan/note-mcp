"""E2E tests for note_create_from_file MCP tool.

Tests creating note.com articles from Markdown files.
Covers frontmatter, H1-based titles, local image handling, and error cases.

Each test validates:
1. API response contains expected success message
2. Preview page shows correctly converted HTML

Run with NOTE_MCP_E2E_DEV_USER set:
    scripts/run_e2e_dev.sh <dev data dir> -v -k test_create_from_file
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest
from bs4 import BeautifulSoup
from fastmcp.exceptions import ToolError

from note_mcp.server import note_create_from_file, note_get_article
from tests.e2e.helpers import (
    ImageValidator,
    PreviewValidator,
    delete_draft_with_retry,
    extract_article_key,
    get_article_html,
    preview_page_context,
)
from tests.e2e.helpers.titles import e2e_title
from tests.tool_error import tool_error

if TYPE_CHECKING:
    from note_mcp.models import Session

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_auth,
    pytest.mark.asyncio,
]


# From the table in .claude/rules/test-urls.md
PYTHON_URL = "https://www.python.org/"


class MarkdownFile(NamedTuple):
    """A Markdown file for note_create_from_file and the title written in it."""

    path: Path
    title: str


@pytest.fixture
def md_with_frontmatter(tmp_path: Path) -> MarkdownFile:
    """YAMLフロントマター付きMarkdownファイルを作成。

    タイトルとタグがフロントマターから抽出される。
    """
    title = e2e_title("Frontmatter Title")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - frontmatter
---

This is the body content from frontmatter test.

## Section 1

Some section content.
"""
    )
    md_file = tmp_path / "frontmatter_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_h1_only(tmp_path: Path) -> MarkdownFile:
    """H1タイトルのみのMarkdownファイルを作成。

    タイトルがH1見出しから抽出され、H1は本文から削除される。
    """
    title = e2e_title("H1 Title Only")
    content = (
        f"# {title}\n"
        + """
This is the body content from H1 test.

The H1 heading should be removed from the body.

## Section 1

Some section content.
"""
    )
    md_file = tmp_path / "h1_only_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_toc(tmp_path: Path) -> MarkdownFile:
    """[TOC]プレースホルダー付きMarkdownファイルを作成。

    [TOC]は目次の要素に変換され、下書きはAPIで作成される。
    """
    title = e2e_title("TOC Article")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - toc
---

[TOC]

## Section 1

First section content.

## Section 2

Second section content.

## Section 3

Third section content.
"""
    )
    md_file = tmp_path / "toc_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_local_image(tmp_path: Path, test_image_path: Path) -> MarkdownFile:
    """ローカル画像参照付きMarkdownファイルを作成。

    画像ファイルをコピーし、相対パスで参照するMarkdownを作成。
    """
    # Create images directory and copy test image
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    local_image = images_dir / "test.png"
    local_image.write_bytes(test_image_path.read_bytes())

    title = e2e_title("Article with Image")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - image
---

This article has a local image.

![Test image](./images/test.png)

More content after the image.
"""
    )
    md_file = tmp_path / "image_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_linked_image(tmp_path: Path, test_image_path: Path) -> MarkdownFile:
    """リンクとキャプションの付いたローカル画像を参照するMarkdownファイルを作成。"""
    (tmp_path / "test.png").write_bytes(test_image_path.read_bytes())
    title = e2e_title("Article with Linked Image")
    md_file = tmp_path / "linked_image_test.md"
    md_file.write_text(
        f"# {title}\n\nBefore the image.\n\n"
        f'[![Test image](./test.png "Test caption")]({PYTHON_URL})\n\nAfter the image.\n',
        encoding="utf-8",
    )
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_math(tmp_path: Path) -> MarkdownFile:
    """数式を含むMarkdownファイルを作成。

    文中のインライン数式と、単独の段落に置いた数式の両方を含む。
    note.comが表示するのは $${...}$$ 形式だけなので、どちらもこの形式で書く。
    """
    title = e2e_title("Article with Math")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - math
---

This article demonstrates math formulas.

## Inline Math

The famous equation $${E = mc^2}$$ shows mass-energy equivalence.

## Standalone Math

The quadratic formula:

$${x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}}$$

More content after math.
"""
    )
    md_file = tmp_path / "math_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_eyecatch(tmp_path: Path, eyecatch_image_path: Path) -> MarkdownFile:
    """アイキャッチ画像を指定したMarkdownファイルを作成。

    YAMLフロントマターのeyecatchフィールドでローカル画像を指定。
    """
    # Create images directory and copy test image
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    eyecatch_image = images_dir / "eyecatch.png"
    eyecatch_image.write_bytes(eyecatch_image_path.read_bytes())

    title = e2e_title("Article with Eyecatch")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - eyecatch
eyecatch: ./images/eyecatch.png
---

This article has an eyecatch image set via frontmatter.

## Section 1

Some content here.
"""
    )
    md_file = tmp_path / "eyecatch_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


@pytest.fixture
def md_with_toc_and_image(tmp_path: Path, test_image_path: Path) -> MarkdownFile:
    """[TOC]と画像を含むMarkdownファイルを作成。

    目次生成と画像アップロードの組み合わせをテスト。
    """
    # Create images directory and copy test image
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    local_image = images_dir / "test.png"
    local_image.write_bytes(test_image_path.read_bytes())

    title = e2e_title("TOC with Image")
    content = (
        f'---\ntitle: "{title}"\n'
        + """tags:
  - e2e-test
  - toc
  - image
---

[TOC]

## Section 1

First section content.

![Test image](./images/test.png)

## Section 2

Second section content.

## Section 3

Third section content.
"""
    )
    md_file = tmp_path / "toc_image_test.md"
    md_file.write_text(content, encoding="utf-8")
    return MarkdownFile(md_file, title)


class TestCreateFromFile:
    """note_create_from_file MCP tool E2E tests."""

    async def test_create_from_frontmatter_file(
        self,
        real_session: Session,
        md_with_frontmatter: MarkdownFile,
    ) -> None:
        """YAMLフロントマター付きファイルから記事を作成できる。"""
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_frontmatter.path),
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert
            assert "下書きを作成しました" in result
            assert md_with_frontmatter.title in result
            assert "記事ID:" in result
            assert "記事キー:" in result
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_from_h1_only_file(
        self,
        real_session: Session,
        md_with_h1_only: MarkdownFile,
    ) -> None:
        """H1タイトルのみのファイルから記事を作成でき、保存された本文にH1が残らない。"""
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_h1_only.path),
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert
            assert "下書きを作成しました" in result
            assert md_with_h1_only.title in result
            assert "記事ID:" in result

            # The H1 became the title and only the rest is in the saved body (Issue #396)
            article_html = await get_article_html(article_key)
            assert md_with_h1_only.title not in article_html
            assert "This is the body content from H1 test." in article_html
            assert "Section 1" in article_html
            assert "Some section content." in article_html
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_from_toc_file(
        self,
        real_session: Session,
        md_with_toc: MarkdownFile,
    ) -> None:
        """[TOC]付きファイルからAPIで記事を作成できる。

        プレビューページで目次HTMLが正しく生成されることを検証。
        """
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_toc.path),
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert md_with_toc.title in result
            assert "記事ID:" in result

            # Validate preview page
            async with preview_page_context(real_session, article_key) as preview_page:
                validator = PreviewValidator(preview_page)
                toc_result = await validator.validate_toc(["Section 1", "Section 2", "Section 3"])
                assert toc_result.success, f"TOC validation failed: {toc_result.message}"
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_from_math_file(
        self,
        real_session: Session,
        md_with_math: MarkdownFile,
    ) -> None:
        """数式付きファイルから記事を作成し、KaTeXレンダリングを検証。"""
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_math.path),
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert md_with_math.title in result
            assert "記事ID:" in result

            # Validate preview page
            async with preview_page_context(real_session, article_key) as preview_page:
                validator = PreviewValidator(preview_page)

                # Verify math is rendered by KaTeX
                math_result = await validator.validate_math()
                assert math_result.success, f"Math validation failed: {math_result.message}"

                # Verify specific formulas are present
                inline_result = await validator.validate_math("E = mc")
                assert inline_result.success, f"Inline math validation failed: {inline_result.message}"
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_with_local_image_upload(
        self,
        real_session: Session,
        md_with_local_image: MarkdownFile,
    ) -> None:
        """ローカル画像付きファイルから記事を作成し画像をアップロードできる。

        プレビューページで画像が正しく表示されることを検証。
        """
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_local_image.path),
            upload_images=True,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert md_with_local_image.title in result
            assert "アップロードした画像: 1件" in result

            # Validate preview page
            async with preview_page_context(real_session, article_key) as preview_page:
                image_validator = ImageValidator(preview_page)

                # Verify image is displayed on preview page
                image_result = await image_validator.validate_image_exists(expected_count=1)
                assert image_result.success, f"Image validation failed: {image_result.message}"

                # Verify image src is from note.com CDN (not a local path)
                cdn_result = await image_validator.validate_image_src_contains("assets.st-note.com")
                assert cdn_result.success, f"Image CDN validation failed: {cdn_result.message}"
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_with_linked_image(
        self,
        real_session: Session,
        md_with_linked_image: MarkdownFile,
    ) -> None:
        """リンク付きのローカル画像が、保存した本文と取得したMarkdownの両方に残る。"""
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_linked_image.path),
            upload_images=True,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert "アップロードした画像: 1件" in result

            # Assert saved HTML: figure > a > img, and the caption
            soup = BeautifulSoup(await get_article_html(article_key), "html.parser")
            images = soup.select(f'figure > a[href="{PYTHON_URL}"] > img[alt="Test image"]')
            assert len(images) == 1, f"Linked image not found: {soup}"
            image_url = str(images[0]["src"])
            assert image_url.startswith("https://assets.st-note.com/")
            assert [caption.get_text() for caption in soup.select("figure > figcaption")] == ["Test caption"]

            # Assert Markdown: the image, its caption and the link
            article = await note_get_article(article_id=article_key)
            assert f'[![Test image]({image_url} "Test caption")]({PYTHON_URL})' in article
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_without_image_upload(
        self,
        real_session: Session,
        md_with_local_image: MarkdownFile,
    ) -> None:
        """upload_images=Falseで画像アップロードをスキップできる。"""
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_local_image.path),
            upload_images=False,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert
            assert "下書きを作成しました" in result
            assert md_with_local_image.title in result
            # Should NOT contain image upload message
            assert "アップロードした画像" not in result
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_from_toc_and_image_file(
        self,
        real_session: Session,
        md_with_toc_and_image: MarkdownFile,
    ) -> None:
        """[TOC]と画像を含むファイルから記事を作成し、両方を検証。

        目次生成と画像アップロードの組み合わせをテスト。
        プレビューページで両方が正しく表示されることを検証。
        """
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_toc_and_image.path),
            upload_images=True,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert md_with_toc_and_image.title in result
            assert "アップロードした画像: 1件" in result

            # Validate preview page
            async with preview_page_context(real_session, article_key) as preview_page:
                preview_validator = PreviewValidator(preview_page)
                image_validator = ImageValidator(preview_page)

                # Verify TOC is displayed
                toc_result = await preview_validator.validate_toc(["Section 1", "Section 2", "Section 3"])
                assert toc_result.success, f"TOC validation failed: {toc_result.message}"

                # Verify image is displayed
                image_result = await image_validator.validate_image_exists(expected_count=1)
                assert image_result.success, f"Image validation failed: {image_result.message}"

                # Verify image src is from note.com CDN (not a local path)
                cdn_result = await image_validator.validate_image_src_contains("assets.st-note.com")
                assert cdn_result.success, f"Image CDN validation failed: {cdn_result.message}"
        finally:
            await delete_draft_with_retry(real_session, article_key)

    async def test_create_with_eyecatch_image(
        self,
        real_session: Session,
        md_with_eyecatch: MarkdownFile,
    ) -> None:
        """アイキャッチ画像付きファイルから記事を作成しeyecatchをアップロードできる。

        YAMLフロントマターのeyecatchフィールドで指定した画像が
        自動でアップロードされることを検証。
        """
        # Act
        result = await note_create_from_file(
            file_path=str(md_with_eyecatch.path),
            upload_images=True,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert API response
            assert "下書きを作成しました" in result
            assert md_with_eyecatch.title in result
            assert "アイキャッチ画像: アップロード完了" in result
        finally:
            await delete_draft_with_retry(real_session, article_key)


class TestCreateFromFileErrors:
    """note_create_from_file error handling E2E tests."""

    async def test_file_not_found(
        self,
        real_session: Session,
    ) -> None:
        """存在しないファイルはエラーになる。"""
        # Act
        result = await tool_error(
            note_create_from_file(
                file_path="/nonexistent/path/article.md",
            )
        )

        # Assert
        assert result == "ファイルが見つかりません: /nonexistent/path/article.md"

    async def test_file_without_title(
        self,
        real_session: Session,
        tmp_path: Path,
    ) -> None:
        """タイトルなしファイルはエラーになる。"""
        # Arrange: Create file without title
        content = """Just some body content without any title.

No headings here at all.
"""
        md_file = tmp_path / "no_title.md"
        md_file.write_text(content, encoding="utf-8")

        # Not tool_error: the result of a wrongly accepted file is needed to delete its draft
        try:
            result = await note_create_from_file(
                file_path=str(md_file),
            )
        except ToolError as e:
            # Assert
            assert str(e) == f"ファイル解析エラー: タイトルが見つかりません: {md_file}"
        else:
            await delete_draft_with_retry(real_session, extract_article_key(result))
            pytest.fail(f"The file without a title was accepted: {result}")

    async def test_missing_local_image(
        self,
        real_session: Session,
        tmp_path: Path,
    ) -> None:
        """存在しないローカル画像を参照した場合の警告。"""
        # Arrange: Create file referencing non-existent image
        title = e2e_title("Missing Image")
        content = (
            f'---\ntitle: "{title}"\n'
            + """---

![Missing](./images/nonexistent.png)

Body content.
"""
        )
        md_file = tmp_path / "missing_image.md"
        md_file.write_text(content, encoding="utf-8")

        # Act
        result = await note_create_from_file(
            file_path=str(md_file),
            upload_images=True,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert
            assert "下書きを作成しました" in result
            # The count line alone also covers a rejected upload, so the cause is checked too (Issue #433)
            assert (
                "   ⚠️ 画像アップロード失敗: 1件\n      - ./images/nonexistent.png: ファイルが見つかりません"
            ) in result
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)


class TestCreateFromFileNotAuthenticated:
    """Authentication required tests."""

    async def test_not_authenticated(
        self,
        tmp_path: Path,
    ) -> None:
        """未認証状態はログインを求めるエラーになる。"""
        from note_mcp.auth.session import SessionManager

        # Arrange: Clear session
        session_manager = SessionManager()
        original_session = session_manager.load()
        session_manager.clear()

        try:
            # Create a minimal test file
            content = """# Test Title

Body content.
"""
            md_file = tmp_path / "auth_test.md"
            md_file.write_text(content, encoding="utf-8")

            # Act
            result = await tool_error(
                note_create_from_file(
                    file_path=str(md_file),
                )
            )

            # Assert
            assert result == "セッションが無効です。note_loginでログインしてください。"

        finally:
            # Restore original session
            if original_session:
                session_manager.save(original_session)
