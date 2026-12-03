"""Unit tests for server module functions."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest

from note_mcp.models import (
    Article,
    ArticleListResult,
    ArticleStatus,
    ErrorCode,
    Image,
    ImageType,
    NoteAPIError,
)
from note_mcp.utils.file_parser import LocalImage, ParsedArticle
from tests.api_patch import patch_api_client
from tests.tool_error import tool_error


class TestNoteListArticles:
    """Tests for note_list_articles function."""

    @pytest.mark.asyncio
    async def test_output_includes_article_key(self) -> None:
        """記事一覧の出力にキーが含まれることを確認する.

        Issue #137: note_list_articlesの出力に記事キー（key）を追加する。
        note_get_preview_htmlやnote_show_previewはarticle_keyを必要とするため、
        記事一覧からキーを確認できるようにする。
        """
        mock_session = MagicMock()
        mock_articles = [
            Article(
                id="123456789",
                key="n1234567890ab",
                title="テスト記事1",
                status=ArticleStatus.DRAFT,
                body="",
            ),
            Article(
                id="987654321",
                key="nfedcba098765",
                title="テスト記事2",
                status=ArticleStatus.PUBLISHED,
                body="",
            ),
        ]
        mock_result = ArticleListResult(
            articles=mock_articles,
            total=2,
            page=1,
            has_more=False,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.list_articles", new_callable=AsyncMock) as mock_list,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session
            mock_list.return_value = mock_result

            from note_mcp.server import note_list_articles

            result = await note_list_articles()

            # 出力にキーが含まれることを確認
            assert "キー: n1234567890ab" in result
            assert "キー: nfedcba098765" in result

            # IDも引き続き含まれることを確認
            assert "ID: 123456789" in result
            assert "ID: 987654321" in result


class TestNoteCreateFromFile:
    """Tests for note_create_from_file function."""

    @pytest.mark.asyncio
    async def test_update_article_receives_article_key_not_id(
        self,
        tmp_path: Path,
    ) -> None:
        """update_article should receive article.key, not article.id.

        This is critical because the update_article API requires the key format
        (e.g., 'n1234567890ab'), not the numeric ID. Using the wrong format
        causes 400 errors from the API.
        """
        # Create a test markdown file with a local image
        md_file = tmp_path / "test.md"
        md_file.write_text("# Test\n\n![image](./test.png)")

        # Create a test image file
        test_image = tmp_path / "test.png"
        test_image.write_bytes(b"fake png data")

        # Mock objects
        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",  # Numeric ID
            key="n1234567890ab",  # Key format (different from ID)
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="![image](./test.png)",
            tags=[],
            local_images=[
                LocalImage(
                    markdown_path="./test.png",
                    absolute_path=test_image,
                )
            ],
        )
        mock_upload_result = Image(
            key="uploaded_key",
            url="https://assets.st-note.com/uploaded.png",
            original_path=str(test_image),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as mock_upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as mock_update,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article
            mock_upload.return_value = mock_upload_result

            # Import after patching
            from note_mcp.server import note_create_from_file

            # Execute
            result = await note_create_from_file(str(md_file), upload_images=True)

            # Verify update_article was called with article.key, not article.id
            mock_update.assert_called_once()
            call_args = mock_update.call_args

            # First positional argument is session, second is article_id
            article_id_arg = call_args[0][1]

            # CRITICAL: Must use article.key format, not numeric ID
            assert article_id_arg == "n1234567890ab", (
                f"update_article should receive article.key ('n1234567890ab'), "
                f"not article.id ('123456789'). Got: {article_id_arg}"
            )
            assert article_id_arg != "123456789", "update_article must NOT receive numeric article.id"

            # Verify the result indicates success
            assert "✅" in result
            assert "アップロードした画像: 1件" in result

    @pytest.mark.asyncio
    async def test_no_update_when_no_images_uploaded(
        self,
        tmp_path: Path,
    ) -> None:
        """update_article should not be called when no images are uploaded."""
        # Create a test markdown file without images
        md_file = tmp_path / "test.md"
        md_file.write_text("# Test\n\nNo images here.")

        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="No images here.",
            tags=[],
            local_images=[],  # No local images
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as mock_update,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=True)

            # update_article should NOT be called when no images uploaded
            mock_update.assert_not_called()

            # Verify the result indicates success without image info
            assert "✅" in result
            assert "アップロードした画像" not in result

    @pytest.mark.asyncio
    async def test_eyecatch_image_upload(
        self,
        tmp_path: Path,
    ) -> None:
        """eyecatch画像が指定されている場合、アップロードされる。"""
        # Create a test markdown file with eyecatch
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test\neyecatch: ./header.png\n---\n\nBody")

        # Create a test eyecatch image file
        eyecatch_image = tmp_path / "header.png"
        eyecatch_image.write_bytes(b"fake png data")

        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="Body",
            tags=[],
            local_images=[],
            eyecatch=eyecatch_image,
        )
        mock_eyecatch_result = Image(
            key="eyecatch_key",
            url="https://assets.st-note.com/eyecatch.png",
            original_path=str(eyecatch_image),
            uploaded_at=1234567890,
            image_type=ImageType.EYECATCH,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_eyecatch_image", new_callable=AsyncMock) as mock_upload_eyecatch,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article
            mock_upload_eyecatch.return_value = mock_eyecatch_result

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=True)

            # upload_eyecatch_imageが呼ばれることを確認
            mock_upload_eyecatch.assert_called_once()
            call_args = mock_upload_eyecatch.call_args[0]
            assert call_args[1] == str(eyecatch_image)  # file_path
            assert call_args[2] == "123456789"  # note_id

            # 結果にアイキャッチ成功メッセージが含まれる
            assert "✅" in result
            assert "アイキャッチ画像: アップロード完了" in result

    @pytest.mark.asyncio
    async def test_eyecatch_not_uploaded_when_upload_images_false(
        self,
        tmp_path: Path,
    ) -> None:
        """upload_images=Falseの場合、eyecatch画像もアップロードされない。"""
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test\neyecatch: ./header.png\n---\n\nBody")

        eyecatch_image = tmp_path / "header.png"
        eyecatch_image.write_bytes(b"fake png data")

        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="Body",
            tags=[],
            local_images=[],
            eyecatch=eyecatch_image,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_eyecatch_image", new_callable=AsyncMock) as mock_upload_eyecatch,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=False)

            # upload_eyecatch_imageが呼ばれないことを確認
            mock_upload_eyecatch.assert_not_called()

            # 結果にアイキャッチメッセージが含まれない
            assert "✅" in result
            assert "アイキャッチ画像" not in result

    @pytest.mark.asyncio
    async def test_eyecatch_file_not_found(
        self,
        tmp_path: Path,
    ) -> None:
        """eyecatchファイルが存在しない場合、エラーメッセージが表示される。"""
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test\neyecatch: ./missing.png\n---\n\nBody")

        # eyecatchファイルは作成しない（存在しない）
        missing_eyecatch = tmp_path / "missing.png"

        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="Body",
            tags=[],
            local_images=[],
            eyecatch=missing_eyecatch,  # 存在しないファイル
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_eyecatch_image", new_callable=AsyncMock) as mock_upload_eyecatch,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=True)

            # upload_eyecatch_imageが呼ばれないことを確認
            mock_upload_eyecatch.assert_not_called()

            # 結果にエラーメッセージが含まれる
            assert "✅" in result  # 記事作成自体は成功
            assert "⚠️ アイキャッチ画像アップロード失敗" in result
            assert "ファイルが見つかりません" in result

    @pytest.mark.asyncio
    async def test_eyecatch_api_error_shows_filename(
        self,
        tmp_path: Path,
    ) -> None:
        """eyecatchアップロードでAPIエラーが発生した場合、ファイル名付きエラーが表示される。"""
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test\neyecatch: ./header.png\n---\n\nBody")

        eyecatch_image = tmp_path / "header.png"
        eyecatch_image.write_bytes(b"fake png data")

        mock_session = MagicMock()
        mock_session.is_expired.return_value = False
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_parsed = ParsedArticle(
            title="Test",
            body="Body",
            tags=[],
            local_images=[],
            eyecatch=eyecatch_image,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_eyecatch_image", new_callable=AsyncMock) as mock_upload_eyecatch,
        ):
            mock_session_manager.load.return_value = mock_session
            mock_parse.return_value = mock_parsed
            mock_create.return_value = mock_article
            # APIエラーをシミュレート
            mock_upload_eyecatch.side_effect = NoteAPIError(ErrorCode.API_ERROR, "Server error")

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=True)

            # 記事作成自体は成功
            assert "✅" in result
            # エラーメッセージにファイル名が含まれる
            assert "⚠️ アイキャッチ画像アップロード失敗" in result
            assert "header.png" in result
            assert "Server error" in result


class TestNotePublishArticle:
    """Tests for note_publish_article function."""

    @pytest.mark.asyncio
    async def test_file_path_provides_tags_when_tags_not_specified(
        self,
        tmp_path: Path,
    ) -> None:
        """file_path指定時、タグがファイルから取得されて公開される。"""
        # Create a test markdown file with tags
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test Article\ntags:\n  - Python\n  - MCP\n---\n\nBody content")

        mock_session = MagicMock()
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test Article",
            status=ArticleStatus.PUBLISHED,
            body="Body content",
            url="https://note.com/user/n/n1234567890ab",
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session
            mock_publish.return_value = mock_article

            from note_mcp.server import note_publish_article

            result = await note_publish_article(article_id="123456789", file_path=str(md_file))

            # publish_article should be called with tags from file
            mock_publish.assert_called_once()
            call_kwargs = mock_publish.call_args[1]
            assert call_kwargs["tags"] == ["Python", "MCP"]

            # Result should indicate success
            assert "公開しました" in result
            assert "123456789" in result

    @pytest.mark.asyncio
    async def test_tags_parameter_takes_precedence_over_file_path(
        self,
        tmp_path: Path,
    ) -> None:
        """tagsとfile_path両方指定時、tagsが優先される。"""
        # Create a test markdown file with tags
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test Article\ntags:\n  - FileTag1\n  - FileTag2\n---\n\nBody")

        mock_session = MagicMock()
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test Article",
            status=ArticleStatus.PUBLISHED,
            body="Body",
            url="https://note.com/user/n/n1234567890ab",
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session
            mock_publish.return_value = mock_article

            from note_mcp.server import note_publish_article

            # Specify both tags and file_path
            result = await note_publish_article(
                article_id="123456789",
                tags=["ExplicitTag1", "ExplicitTag2"],
                file_path=str(md_file),
            )

            # publish_article should be called with explicit tags, not file tags
            mock_publish.assert_called_once()
            call_kwargs = mock_publish.call_args[1]
            assert call_kwargs["tags"] == ["ExplicitTag1", "ExplicitTag2"]

            # parse_markdown_file should NOT be called when tags are provided
            mock_parse.assert_not_called()

            assert "公開しました" in result

    @pytest.mark.asyncio
    async def test_file_path_without_tags_publishes_without_tags(
        self,
        tmp_path: Path,
    ) -> None:
        """file_path指定、タグなしの場合、タグなしで公開される。"""
        # Create a test markdown file without tags
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: Test Article\n---\n\nBody without tags")

        mock_session = MagicMock()
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test Article",
            status=ArticleStatus.PUBLISHED,
            body="Body without tags",
            url="https://note.com/user/n/n1234567890ab",
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session
            mock_publish.return_value = mock_article

            from note_mcp.server import note_publish_article

            result = await note_publish_article(article_id="123456789", file_path=str(md_file))

            # publish_article should be called with empty tags list
            mock_publish.assert_called_once()
            call_kwargs = mock_publish.call_args[1]
            assert call_kwargs["tags"] == []

            assert "公開しました" in result

    @pytest.mark.asyncio
    async def test_file_path_not_found_returns_error(
        self,
        tmp_path: Path,
    ) -> None:
        """file_pathが存在しない場合、適切なエラーメッセージを返す。"""
        non_existent_file = tmp_path / "non_existent.md"

        mock_session = MagicMock()

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session

            from note_mcp.server import note_publish_article

            result = await tool_error(note_publish_article(article_id="123456789", file_path=str(non_existent_file)))

            # publish_article should NOT be called
            mock_publish.assert_not_called()

            # Result should contain error message
            assert "ファイルが見つかりません" in result
            assert str(non_existent_file) in result

    @pytest.mark.asyncio
    async def test_file_path_ignored_for_new_article(
        self,
        tmp_path: Path,
    ) -> None:
        """新規作成時（article_idなし）はfile_pathが無視される。"""
        # Create a test markdown file with tags
        md_file = tmp_path / "test.md"
        md_file.write_text("---\ntitle: File Title\ntags:\n  - FileTag\n---\n\nFile Body")

        mock_session = MagicMock()
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="New Title",
            status=ArticleStatus.PUBLISHED,
            body="New Body",
            url="https://note.com/user/n/n1234567890ab",
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
            patch("note_mcp.server.parse_markdown_file") as mock_parse,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session
            mock_publish.return_value = mock_article

            from note_mcp.server import note_publish_article

            # New article creation (no article_id)
            result = await note_publish_article(
                title="New Title",
                body="New Body",
                file_path=str(md_file),
            )

            # parse_markdown_file should NOT be called for new article
            mock_parse.assert_not_called()

            # publish_article should be called with article_input (not article_id)
            mock_publish.assert_called_once()
            call_kwargs = mock_publish.call_args[1]
            assert "article_input" in call_kwargs
            assert "article_id" not in call_kwargs

            assert "公開しました" in result

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("title", "body"),
        [("New", None), (None, "New"), ("New", "New"), ("", None)],
    )
    async def test_article_id_with_title_or_body_is_refused(self, title: str | None, body: str | None) -> None:
        """既存の下書きの公開では title と body を使わないため、一緒に渡すと何も公開しない（Issue #470）。"""
        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
        ):
            mock_session_manager.load.return_value.is_expired.return_value = False

            from note_mcp.server import note_publish_article

            result = await tool_error(note_publish_article(article_id="n1234567890ab", title=title, body=body))

        mock_publish.assert_not_called()
        assert result.startswith("エラー [invalid_input]: ")
        assert "note_update_article" in result

    @pytest.mark.asyncio
    async def test_file_path_with_invalid_markdown_returns_error(
        self,
        tmp_path: Path,
    ) -> None:
        """file_pathのMarkdownが解析できない場合、エラーメッセージを返す。"""
        # Create a markdown file without title (no frontmatter, no heading)
        md_file = tmp_path / "no_title.md"
        md_file.write_text("No frontmatter, no heading\n\nJust body content")

        mock_session = MagicMock()

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.publish_article", new_callable=AsyncMock) as mock_publish,
        ):
            mock_session.is_expired.return_value = False
            mock_session_manager.load.return_value = mock_session

            from note_mcp.server import note_publish_article

            result = await tool_error(note_publish_article(article_id="123456789", file_path=str(md_file)))

            # publish_article should NOT be called
            mock_publish.assert_not_called()

            # Result should contain error message
            assert "ファイル解析エラー" in result


class TestNoteCreateFromFileImageCaption:
    """note_create_from_file uploads captioned local images and keeps the caption (Issue #273)."""

    @pytest.mark.asyncio
    async def test_captioned_local_image_is_uploaded_and_caption_kept(self, tmp_path: Path) -> None:
        """The image is uploaded, its path replaced, and the caption reaches figcaption."""
        from note_mcp.utils.markdown_to_html import markdown_to_html

        md_file = tmp_path / "test.md"
        md_file.write_text('# Test\n\n![説明](./test.png "キャプション")\n', encoding="utf-8")
        test_image = tmp_path / "test.png"
        test_image.write_bytes(b"fake png data")

        uploaded_url = "https://assets.st-note.com/uploaded.png"
        mock_article = Article(
            id="123456789",
            key="n1234567890ab",
            title="Test",
            status=ArticleStatus.DRAFT,
            body="",
        )
        mock_upload_result = Image(
            key="uploaded_key",
            url=uploaded_url,
            original_path=str(test_image),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch("note_mcp.decorators._session_manager") as mock_session_manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as mock_create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as mock_upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as mock_update,
        ):
            mock_session_manager.load.return_value = MagicMock(**{"is_expired.return_value": False})
            mock_create.return_value = mock_article
            mock_upload.return_value = mock_upload_result

            from note_mcp.server import note_create_from_file

            result = await note_create_from_file(str(md_file), upload_images=True)

            # Only the session and the path: the draft's ID is not passed (Issue #384)
            mock_upload.assert_awaited_once_with(mock_session_manager.load.return_value, str(test_image))
            updated_body = mock_update.call_args[0][2].body
            assert f'![説明]({uploaded_url} "キャプション")' in updated_body
            assert "<figcaption>キャプション</figcaption>" in markdown_to_html(updated_body)
            assert "アップロードした画像: 1件" in result


# --- Issue #281: MCP ツールのセッション確認とエラー処理の統一 ---

_SESSION_INVALID = "セッションが無効です。note_loginでログインしてください。"

# (ツール名, server モジュールで差し替える API 関数, 呼び出しの引数)
_SESSION_TOOLS_WITH_API: list[tuple[str, str, dict[str, object]]] = [
    ("note_create_draft", "create_draft", {"title": "t", "body": "b"}),
    ("note_get_article", "get_article", {"article_id": "n1234567890ab"}),
    ("note_update_article", "update_article", {"article_id": "n1234567890ab", "title": "t", "body": "b"}),
    ("note_upload_eyecatch", "upload_eyecatch_image", {"file_path": "/tmp/x.png", "note_id": "1"}),
    ("note_upload_body_image", "upload_body_image", {"file_path": "/tmp/x.png"}),
    ("note_insert_body_image", "insert_image_via_api", {"file_path": "/tmp/x.png", "article_id": "1"}),
    ("note_insert_attachment", "insert_attachment", {"file_path": "/tmp/x.pdf", "article_id": "n1234567890ab"}),
    ("note_show_preview", "show_preview", {"article_key": "n1234567890ab"}),
    ("note_get_preview_html", "get_preview_html", {"article_key": "n1234567890ab"}),
    ("note_publish_article", "publish_article", {"article_id": "n1234567890ab"}),
    ("note_list_articles", "list_articles", {}),
    ("note_delete_draft", "delete_draft", {"article_key": "n1234567890ab"}),
    ("note_delete_all_drafts", "delete_all_drafts", {}),
]

_SESSION_TOOL_NAMES = [name for name, _, _ in _SESSION_TOOLS_WITH_API] + [
    "note_set_username",
    "note_create_from_file",
]


def _tool_fn(name: str) -> Callable[..., Awaitable[str]]:
    import note_mcp.server as server

    fn: Callable[..., Awaitable[str]] = getattr(server, name)
    return fn


def _session_tool_kwargs(name: str, tmp_path: Path) -> dict[str, object]:
    if name == "note_set_username":
        return {"username": "valid_name"}
    if name == "note_create_from_file":
        md = tmp_path / "a.md"
        md.write_text("# タイトル\n\n本文\n", encoding="utf-8")
        return {"file_path": str(md)}
    return next(kwargs for n, _, kwargs in _SESSION_TOOLS_WITH_API if n == name)


def _valid_session() -> MagicMock:
    session = MagicMock()
    session.is_expired.return_value = False
    return session


class TestUniformSessionHandling:
    """セッションを使う 15 ツールが、同じ仕組みでセッションを確認する."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _SESSION_TOOL_NAMES)
    async def test_no_session_returns_common_message(self, name: str, tmp_path: Path) -> None:
        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = None
            result = await tool_error(_tool_fn(name)(**_session_tool_kwargs(name, tmp_path)))

        assert result == _SESSION_INVALID

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _SESSION_TOOL_NAMES)
    async def test_expired_session_returns_common_message(self, name: str, tmp_path: Path) -> None:
        expired = MagicMock()
        expired.is_expired.return_value = True
        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.return_value = expired
            result = await tool_error(_tool_fn(name)(**_session_tool_kwargs(name, tmp_path)))

        assert result == _SESSION_INVALID

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _SESSION_TOOL_NAMES)
    async def test_corrupted_session_is_formatted(self, name: str, tmp_path: Path) -> None:
        """load() の SESSION_CORRUPTED を handle_api_error が捕まえる（デコレーターの順序）."""
        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="壊れています: /x/session.json")
        with patch("note_mcp.decorators._session_manager") as manager:
            manager.load.side_effect = error
            result = await tool_error(_tool_fn(name)(**_session_tool_kwargs(name, tmp_path)))

        assert result == "エラー [session_corrupted]: 壊れています: /x/session.json"


class TestUniformApiErrorHandling:
    """API 層の NoteAPIError を、すべてのツールが同じ形式で返す."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("name", "api_name", "kwargs"), _SESSION_TOOLS_WITH_API)
    async def test_api_error_is_formatted(self, name: str, api_name: str, kwargs: dict[str, object]) -> None:
        error = NoteAPIError(code=ErrorCode.API_ERROR, message="note.com のエラー")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch(f"note_mcp.server.{api_name}", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.side_effect = error
            result = await tool_error(_tool_fn(name)(**kwargs))

        assert result == "エラー [api_error]: note.com のエラー"

    @pytest.mark.asyncio
    async def test_create_from_file_draft_error_is_formatted(self, tmp_path: Path) -> None:
        error = NoteAPIError(code=ErrorCode.API_ERROR, message="note.com のエラー")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.side_effect = error
            result = await tool_error(
                _tool_fn("note_create_from_file")(**_session_tool_kwargs("note_create_from_file", tmp_path))
            )

        assert result == "エラー [api_error]: note.com のエラー"


class TestNoteLoginSavesSession:
    """note_login saves the session that login_with_browser returns (Issue #311)."""

    @pytest.mark.asyncio
    async def test_saves_logged_in_session(self) -> None:
        session = _valid_session()
        session.username = "logged_in_user"
        with (
            patch("note_mcp.server.login_with_browser", new_callable=AsyncMock) as login,
            patch("note_mcp.server._session_manager") as manager,
        ):
            login.return_value = session
            result = await _tool_fn("note_login")()

        manager.save.assert_called_once_with(session)
        assert result == "ログインに成功しました。ユーザー名: logged_in_user"

    @pytest.mark.asyncio
    async def test_does_not_save_when_login_fails(self) -> None:
        error = NoteAPIError(code=ErrorCode.API_ERROR, message="ログインに失敗しました")
        with (
            patch("note_mcp.server.login_with_browser", new_callable=AsyncMock) as login,
            patch("note_mcp.server._session_manager") as manager,
        ):
            login.side_effect = error
            result = await tool_error(_tool_fn("note_login")())

        assert result == "エラー [api_error]: ログインに失敗しました"
        manager.save.assert_not_called()


class TestSessionlessToolsErrorHandling:
    """note_login・note_check_auth・note_logout も NoteAPIError を共通の形式で返す."""

    @pytest.mark.asyncio
    async def test_login_corrupted_session(self) -> None:
        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="壊れています")
        with patch("note_mcp.server.login_with_browser", new_callable=AsyncMock) as login:
            login.side_effect = error
            result = await tool_error(_tool_fn("note_login")())

        assert result == "エラー [session_corrupted]: 壊れています"

    @pytest.mark.asyncio
    async def test_check_auth_corrupted_session(self) -> None:
        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="壊れています")
        with patch("note_mcp.server._session_manager") as manager:
            manager.has_session.return_value = True
            manager.load.side_effect = error
            result = await tool_error(_tool_fn("note_check_auth")())

        assert result == "エラー [session_corrupted]: 壊れています"

    @pytest.mark.asyncio
    async def test_logout_error(self) -> None:
        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="消せません")
        with patch("note_mcp.server._session_manager") as manager:
            manager.clear.side_effect = error
            result = await tool_error(_tool_fn("note_logout")())

        assert result == "エラー [session_corrupted]: 消せません"


# --- Issue #282: 埋め込みと画像の失敗を結果に書く ---

_FAILED_EMBED_HEADER = "⚠️ 埋め込みのキー取得に失敗しました（埋め込みが表示されない可能性があります）:"


def _article_with_failed_embeds(urls: list[str]) -> Article:
    return Article(
        id="123",
        key="n1234567890ab",
        title="t",
        status=ArticleStatus.DRAFT,
        body="",
        failed_embed_urls=urls,
    )


class TestFailedEmbedReporting:
    """埋め込みのキー取得の失敗を、ツールの結果に 1 行ずつ書く（FR-007）."""

    URLS = ["https://www.youtube.com/watch?v=a", "https://x.com/u/status/1"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("name", "api_name", "kwargs"),
        [
            ("note_create_draft", "create_draft", {"title": "t", "body": "b"}),
            ("note_update_article", "update_article", {"article_id": "n1234567890ab", "title": "t", "body": "b"}),
        ],
    )
    async def test_failed_urls_listed(self, name: str, api_name: str, kwargs: dict[str, object]) -> None:
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch(f"note_mcp.server.{api_name}", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.return_value = _article_with_failed_embeds(self.URLS)
            result = await _tool_fn(name)(**kwargs)

        lines = result.split("\n")
        assert _FAILED_EMBED_HEADER in lines
        for url in self.URLS:
            assert f"  - {url}" in lines
        # Issue #262: how to make it a link, since it is not made one automatically
        assert "<URL>" in lines[-1]
        assert "リンク" in lines[-1]
        assert "note_update_article" in lines[-1]
        # Issue #457: registering can succeed the next time
        assert "もう一度実行" in lines[-1]

    @pytest.mark.asyncio
    async def test_no_failed_urls_no_section(self) -> None:
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.return_value = _article_with_failed_embeds([])
            result = await _tool_fn("note_create_draft")(title="t", body="b")

        assert _FAILED_EMBED_HEADER not in result

    @pytest.mark.asyncio
    async def test_create_from_file_reports_failed_embeds(self, tmp_path: Path) -> None:
        md = tmp_path / "a.md"
        md.write_text("# タイトル\n\nhttps://www.youtube.com/watch?v=a\n", encoding="utf-8")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.return_value = _article_with_failed_embeds(self.URLS)
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        lines = result.split("\n")
        assert any(_FAILED_EMBED_HEADER in line for line in lines)
        for url in self.URLS:
            assert any(line.strip() == f"- {url}" for line in lines)
        assert any("もう一度実行" in line for line in lines)

    @pytest.mark.asyncio
    async def test_create_from_file_reports_failed_embeds_from_image_update(self, tmp_path: Path) -> None:
        """画像の差し替えで update_article を呼んだときの失敗も書く."""
        (tmp_path / "img.png").write_bytes(b"\x89PNG")
        md = tmp_path / "a.md"
        md.write_text("# タイトル\n\n![](./img.png)\n", encoding="utf-8")
        uploaded = Image(
            key="k", url="https://assets.st-note.com/x.png", original_path="p", uploaded_at=1, image_type=ImageType.BODY
        )
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = uploaded
            update.return_value = _article_with_failed_embeds(self.URLS[:1])
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        assert any(line.strip() == f"- {self.URLS[0]}" for line in result.split("\n"))


class TestCreateFromFileImageFailures:
    """画像の失敗のあとも記事を作り、失敗を結果に書く（FR-025、今の振る舞いの固定）."""

    @pytest.mark.asyncio
    async def test_body_image_upload_failure_is_listed(self, tmp_path: Path) -> None:
        (tmp_path / "ok.png").write_bytes(b"\x89PNG")
        (tmp_path / "ng.png").write_bytes(b"\x89PNG")
        md = tmp_path / "a.md"
        md.write_text("# タイトル\n\n![](./ok.png)\n\n![](./ng.png)\n\n![](./missing.png)\n", encoding="utf-8")
        uploaded = Image(
            key="k",
            url="https://assets.st-note.com/ok.png",
            original_path="p",
            uploaded_at=1,
            image_type=ImageType.BODY,
        )
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.side_effect = [uploaded, NoteAPIError(code=ErrorCode.UPLOAD_FAILED, message="S3 403")]
            update.return_value = _article_with_failed_embeds([])
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        assert "✅ 下書きを作成しました" in result
        assert "アップロードした画像: 1件" in result
        assert "⚠️ 画像アップロード失敗: 2件" in result
        assert "./ng.png: S3 403" in result
        assert "./missing.png: ファイルが見つかりません" in result

    @pytest.mark.asyncio
    async def test_webp_images_are_listed_without_upload(self, tmp_path: Path) -> None:
        """WebP の本文画像とアイキャッチは送らず、下書きを作ったうえで変換の案内を結果に書く（Issue #264）."""
        (tmp_path / "body.webp").write_bytes(b"RIFF")
        (tmp_path / "cover.webp").write_bytes(b"RIFF")
        md = tmp_path / "a.md"
        md.write_text("---\ntitle: タイトル\neyecatch: ./cover.webp\n---\n\n![](./body.webp)\n", encoding="utf-8")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
            patch("note_mcp.api.images.resolve_numeric_id", new_callable=AsyncMock) as resolve,
            patch("note_mcp.api.images.NoteAPIClient") as client_class,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        advice = (
            "Invalid file format: .webp. note.com does not accept WebP images. "
            "Convert the file to JPEG or PNG. Allowed formats: .gif, .jpeg, .jpg, .png"
        )
        lines = result.split("\n")
        assert lines[0] == "✅ 下書きを作成しました"
        assert "   ⚠️ 画像アップロード失敗: 1件" in lines
        assert f"      - ./body.webp: {advice}" in lines
        assert f"   ⚠️ アイキャッチ画像アップロード失敗: cover.webp: {advice}" in lines
        update.assert_not_called()
        resolve.assert_not_called()
        client_class.assert_not_called()


_KEY = "n1234567890ab"
_UPLOADED_BODY_IMAGE = Image(
    key="k",
    url="https://assets.st-note.com/ok.png",
    original_path="p",
    uploaded_at=1,
    image_type=ImageType.BODY,
)


class TestCreateFromFileFailureAfterDraft:
    """下書きを作った後の失敗は、記事キーと下書きが残っていることを伝える（Issue #316）."""

    @staticmethod
    def _write_article(tmp_path: Path, *, eyecatch: bool = False) -> Path:
        (tmp_path / "ok.png").write_bytes(b"\x89PNG")
        (tmp_path / "next.png").write_bytes(b"\x89PNG")
        front_matter = "---\ntitle: タイトル\neyecatch: ./ok.png\n---\n" if eyecatch else "# タイトル\n"
        md = tmp_path / "a.md"
        md.write_text(f"{front_matter}\n![](./ok.png)\n\n![](./next.png)\n", encoding="utf-8")
        return md

    @pytest.mark.asyncio
    async def test_body_image_connect_timeout_reports_the_draft(self, tmp_path: Path) -> None:
        md = self._write_article(tmp_path)
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.side_effect = [_UPLOADED_BODY_IMAGE, httpx2.ConnectTimeout("timed out")]
            result = await tool_error(_tool_fn("note_create_from_file")(file_path=str(md)))

        assert result.startswith("エラー [api_error]: ConnectTimeout: timed out")
        assert "本文の画像（./next.png）のアップロードに失敗しました" in result
        assert f"下書き（{_KEY}）は作成済み" in result
        assert "ローカルのパスのまま" in result
        assert f"note_delete_draft(article_key={_KEY!r})" in result
        update.assert_not_called()

    @pytest.mark.asyncio
    async def test_body_save_api_error_keeps_code_and_reports_the_draft(self, tmp_path: Path) -> None:
        md = self._write_article(tmp_path)
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = _UPLOADED_BODY_IMAGE
            update.side_effect = NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests")
            result = await tool_error(_tool_fn("note_create_from_file")(file_path=str(md)))

        assert result.startswith("エラー [rate_limited]: Too many requests")
        assert "画像の URL を入れた本文の保存に失敗しました" in result
        assert f"下書き（{_KEY}）は作成済み" in result
        assert "ローカルのパスのまま" in result

    @pytest.mark.asyncio
    async def test_body_save_connect_timeout_reports_the_draft(self, tmp_path: Path) -> None:
        md = self._write_article(tmp_path)
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = _UPLOADED_BODY_IMAGE
            update.side_effect = httpx2.ConnectTimeout("timed out")
            result = await tool_error(_tool_fn("note_create_from_file")(file_path=str(md)))

        assert result.startswith("エラー [api_error]: ConnectTimeout: timed out")
        assert "画像の URL を入れた本文の保存に失敗しました" in result
        assert f"下書き（{_KEY}）は作成済み" in result

    @pytest.mark.asyncio
    async def test_eyecatch_connect_timeout_reports_the_saved_body(self, tmp_path: Path) -> None:
        md = self._write_article(tmp_path, eyecatch=True)
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
            patch("note_mcp.server.upload_eyecatch_image", new_callable=AsyncMock) as eyecatch,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = _UPLOADED_BODY_IMAGE
            update.return_value = _article_with_failed_embeds([])
            eyecatch.side_effect = httpx2.ConnectTimeout("timed out")
            result = await tool_error(_tool_fn("note_create_from_file")(file_path=str(md)))

        assert result.startswith("エラー [api_error]: ConnectTimeout: timed out")
        assert "アイキャッチ画像（ok.png）のアップロードに失敗しました" in result
        assert f"下書き（{_KEY}）は作成済み" in result
        assert "本文は保存済み" in result
        assert "note_upload_eyecatch(note_id='123')" in result
        assert f"note_delete_draft(article_key={_KEY!r})" in result


# --- Issue #324: 下書きのツールはタグを受け付けない ---

_DRAFT_TOOLS_WITH_TAGS: list[tuple[str, str, dict[str, object]]] = [
    ("note_create_draft", "create_draft", {"title": "t", "body": "b"}),
    ("note_update_article", "update_article", {"article_id": "n1234567890ab", "title": "t", "body": "b"}),
]


class TestDraftToolsRejectTags:
    """note.com は下書きにタグを保存しないので、下書きのツールはタグを拒む（Issue #324）."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("name", "api_name", "kwargs"), _DRAFT_TOOLS_WITH_TAGS)
    async def test_tags_are_rejected_before_saving(self, name: str, api_name: str, kwargs: dict[str, object]) -> None:
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch(f"note_mcp.server.{api_name}", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            result = await tool_error(_tool_fn(name)(**kwargs, tags=["a"]))

        api.assert_not_called()
        assert result.startswith("エラー [invalid_input]: ")
        assert "note_publish_article" in result

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("name", "api_name", "kwargs"), _DRAFT_TOOLS_WITH_TAGS)
    @pytest.mark.parametrize("tags", [None, []])
    async def test_no_tags_saves(
        self, name: str, api_name: str, kwargs: dict[str, object], tags: list[str] | None
    ) -> None:
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch(f"note_mcp.server.{api_name}", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.return_value = _article_with_failed_embeds([])
            result = await _tool_fn(name)(**kwargs, tags=tags)

        api.assert_called_once()
        assert not result.startswith("エラー")

    @pytest.mark.asyncio
    async def test_update_result_has_no_tags(self) -> None:
        saved = _article_with_failed_embeds([]).model_copy(update={"tags": ["a"]})
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as api,
        ):
            manager.load.return_value = _valid_session()
            api.return_value = saved
            result = await _tool_fn("note_update_article")(article_id="n1234567890ab", title="t", body="b")

        assert "タグ" not in result


class TestCreateFromFileTags:
    """フロントマターのタグは下書きに送らず、公開のときに付くと伝える（Issue #324）."""

    @pytest.mark.asyncio
    async def test_front_matter_tags_are_not_sent_and_reported(self, tmp_path: Path) -> None:
        (tmp_path / "img.png").write_bytes(b"\x89PNG")
        md = tmp_path / "a.md"
        md.write_text("---\ntitle: T\ntags:\n  - Python\n  - MCP\n---\n\n![](./img.png)\n", encoding="utf-8")
        uploaded = Image(
            key="k", url="https://assets.st-note.com/x.png", original_path="p", uploaded_at=1, image_type=ImageType.BODY
        )
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = uploaded
            update.return_value = _article_with_failed_embeds([])
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        assert create.call_args[0][1].tags == []
        assert update.call_args[0][2].tags == []
        tag_lines = [line for line in result.split("\n") if "Python, MCP" in line]
        assert len(tag_lines) == 1
        assert "note_publish_article" in tag_lines[0]
        assert "file_path" in tag_lines[0]

    @pytest.mark.asyncio
    async def test_no_front_matter_tags_no_tag_line(self, tmp_path: Path) -> None:
        md = tmp_path / "a.md"
        md.write_text("---\ntitle: T\n---\n\n本文\n", encoding="utf-8")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            result = await _tool_fn("note_create_from_file")(file_path=str(md))

        assert "タグ" not in result


class TestCreateFromFileReading:
    """What the file parser refuses creates no draft, and images in code are not uploaded (Issue #475)."""

    @pytest.mark.asyncio
    async def test_invalid_front_matter_creates_no_draft(self, tmp_path: Path) -> None:
        md = tmp_path / "a.md"
        md.write_text("---\ntitle: a: b\n---\n\n# T\n\n本文\n", encoding="utf-8")
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
        ):
            manager.load.return_value = _valid_session()
            result = await tool_error(_tool_fn("note_create_from_file")(file_path=str(md)))

        assert result.startswith("ファイル解析エラー: 先頭のフロントマターを YAML として読めません")
        create.assert_not_called()

    @pytest.mark.asyncio
    async def test_only_the_image_outside_code_is_uploaded_and_replaced(self, tmp_path: Path) -> None:
        (tmp_path / "a(1).png").write_bytes(b"\x89PNG")
        md = tmp_path / "a.md"
        md.write_text("# T\n\n`![](b.png)` `![](a(1).png)`\n\n![](a(1).png)\n", encoding="utf-8")
        uploaded = Image(
            key="k", url="https://assets.st-note.com/x.png", original_path="p", uploaded_at=1, image_type=ImageType.BODY
        )
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch("note_mcp.server.create_draft", new_callable=AsyncMock) as create,
            patch("note_mcp.server.upload_body_image", new_callable=AsyncMock) as upload,
            patch("note_mcp.server.update_article", new_callable=AsyncMock) as update,
        ):
            manager.load.return_value = _valid_session()
            create.return_value = _article_with_failed_embeds([])
            upload.return_value = uploaded
            update.return_value = _article_with_failed_embeds([])
            await _tool_fn("note_create_from_file")(file_path=str(md))

        upload.assert_awaited_once()
        assert upload.call_args[0][1] == str(tmp_path / "a(1).png")
        expected = "`![](b.png)` `![](a(1).png)`\n\n![](https://assets.st-note.com/x.png)"
        assert update.call_args[0][2].body.strip() == expected


class TestDeleteAllDraftsInterrupted:
    """Issue #374: the tool shows the interrupted deletion's report as an error message."""

    @pytest.mark.asyncio
    async def test_transport_error_report_is_returned(self) -> None:
        drafts = {
            "data": {
                "notes": [
                    {"id": "111", "key": "n1111111111aa", "name": "一つ目", "status": "draft"},
                    {"id": "222", "key": "n2222222222bb", "name": "二つ目", "status": "draft"},
                ],
                "totalCount": 2,
                "isLastPage": True,
            }
        }

        def delete(path: str) -> dict[str, dict[str, bool]]:
            if "n2222222222bb" in path:
                raise httpx2.ReadTimeout("timed out")
            return {"data": {"result": True}}

        client = AsyncMock()
        client.__aenter__.return_value = client
        client.__aexit__.return_value = None
        client.get.return_value = drafts
        client.delete.side_effect = delete
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch_api_client() as client_cls,
        ):
            manager.load.return_value = _valid_session()
            client_cls.return_value = client
            result = await tool_error(_tool_fn("note_delete_all_drafts")(confirm=True))

        assert result == (
            "エラー [api_error]: ReadTimeout: timed out。"
            "下書き2件のうち「二つ目」(n2222222222bb)の削除中に失敗したため中断しました。"
            "この下書きは削除されたか分かりません。\n"
            "\n"
            "削除成功:\n"
            "  - 一つ目 (キー: n1111111111aa)"
        )


class TestCreateDraftTransferFailure:
    """Issue #340: a failed transfer of the creation is returned as an error message."""

    @pytest.mark.asyncio
    async def test_read_timeout_on_creation_is_returned(self) -> None:
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.__aexit__.return_value = None
        client.post.side_effect = [httpx2.ReadTimeout("timed out")]
        with (
            patch("note_mcp.decorators._session_manager") as manager,
            patch_api_client() as client_cls,
        ):
            manager.load.return_value = _valid_session()
            client_cls.return_value = client
            result = await tool_error(_tool_fn("note_create_draft")(title="題", body="本文"))

        assert result == (
            "エラー [api_error]: ReadTimeout: timed out。"
            "下書きが作成されたか分かりません。"
            "note_list_articles(status='draft') で「題」の下書きを確かめ、"
            "あれば note_update_article で本文を保存するか、note_delete_draft で削除してください。"
        )
