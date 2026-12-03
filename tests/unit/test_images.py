"""Unit tests for image upload."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import httpx2
import pytest

from note_mcp.api.client import DEFAULT_TIMEOUT
from note_mcp.api.images import (
    ALLOWED_EXTENSIONS,
    CONTENT_TYPE_MAP,
    EYECATCH_UPLOAD_ENDPOINT,
    MAX_FILE_SIZE,
    insert_image_via_api,
    upload_body_image,
    upload_eyecatch_image,
    validate_image_file,
)
from note_mcp.models import ErrorCode, ImageType, NoteAPIError, Session
from note_mcp.utils.markdown_to_html import markdown_to_html
from tests.api_patch import patch_api_client
from tests.fixtures import load_note_response

if TYPE_CHECKING:
    pass


def create_mock_session() -> Session:
    """Create a mock session for testing."""
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


class TestImageType:
    """Tests for ImageType enum."""

    def test_image_type_values(self) -> None:
        """Test ImageType enum values."""
        assert ImageType.EYECATCH.value == "eyecatch"
        assert ImageType.BODY.value == "body"

    def test_eyecatch_upload_endpoint(self) -> None:
        """Eyecatch images use the eyecatch endpoint (body images use the presigned POST)."""
        assert EYECATCH_UPLOAD_ENDPOINT == "/v1/image_upload/note_eyecatch"


class TestValidateImageFile:
    """Tests for validate_image_file function."""

    def test_validate_jpeg_file(self, tmp_path: Path) -> None:
        """Test validation of JPEG file."""
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)  # JPEG magic bytes

        validate_image_file(str(file_path))  # Should not raise

    def test_validate_png_file(self, tmp_path: Path) -> None:
        """Test validation of PNG file."""
        file_path = tmp_path / "test.png"
        file_path.write_bytes(b"\x89PNG" + b"x" * 100)  # PNG magic bytes

        validate_image_file(str(file_path))  # Should not raise

    def test_validate_gif_file(self, tmp_path: Path) -> None:
        """Test validation of GIF file."""
        file_path = tmp_path / "test.gif"
        file_path.write_bytes(b"GIF89a" + b"x" * 100)  # GIF magic bytes

        validate_image_file(str(file_path))  # Should not raise

    @pytest.mark.parametrize("extension", [".webp", ".WEBP"])
    def test_webp_is_rejected_with_conversion_advice(self, tmp_path: Path, extension: str) -> None:
        """A WebP file fails with the advice to convert it, because note.com refuses WebP (Issue #264)."""
        file_path = tmp_path / f"test{extension}"
        file_path.write_bytes(b"RIFF\x00\x00\x00\x00WEBP" + b"x" * 100)  # WebP magic

        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file(str(file_path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert exc_info.value.message == (
            f"Invalid file format: {extension}. note.com does not accept WebP images. "
            "Convert the file to JPEG or PNG. Allowed formats: .gif, .jpeg, .jpg, .png"
        )
        assert exc_info.value.details == {"file_path": str(file_path), "extension": extension}

    def test_other_invalid_extension_lists_allowed_formats(self, tmp_path: Path) -> None:
        """An unsupported format other than WebP gets only the list of allowed formats."""
        file_path = tmp_path / "test.bmp"
        file_path.write_bytes(b"BM")

        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file(str(file_path))

        assert exc_info.value.message == "Invalid file format: .bmp. Allowed formats: .gif, .jpeg, .jpg, .png"

    def test_validate_file_not_found(self) -> None:
        """Test validation raises error for non-existent file."""
        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file("/nonexistent/file.jpg")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "not found" in exc_info.value.message.lower()

    def test_validate_invalid_extension(self, tmp_path: Path) -> None:
        """Test validation raises error for invalid extension."""
        file_path = tmp_path / "test.txt"
        file_path.write_bytes(b"text content")

        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file(str(file_path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "format" in exc_info.value.message.lower()

    def test_validate_file_too_large(self, tmp_path: Path) -> None:
        """Test validation raises error for file exceeding size limit."""
        file_path = tmp_path / "test.jpg"
        # Create file larger than MAX_FILE_SIZE
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * (MAX_FILE_SIZE + 1))

        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file(str(file_path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "size" in exc_info.value.message.lower()

    def test_allowed_extensions_are_the_expected_formats(self) -> None:
        """Only JPEG, PNG and GIF are allowed."""
        assert {".jpg", ".jpeg", ".png", ".gif"} == ALLOWED_EXTENSIONS


class TestUploadEyecatchImage:
    """Tests for upload_eyecatch_image function."""

    @pytest.mark.asyncio
    async def test_upload_eyecatch_image_success(self, tmp_path: Path) -> None:
        """Test successful eyecatch image upload."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_response = {
            "data": {
                "key": "img_123456",
                "url": "https://assets.note.com/images/img_123456.jpg",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            image = await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert image.key == "img_123456"
            assert "note.com" in image.url
            assert image.original_path == str(file_path)
            assert image.image_type == ImageType.EYECATCH

    @pytest.mark.asyncio
    async def test_upload_eyecatch_image_uses_correct_endpoint(self, tmp_path: Path) -> None:
        """Test that eyecatch upload uses the correct endpoint."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_response = {
            "data": {
                "key": "img_123456",
                "url": "https://assets.note.com/images/img_123456.jpg",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            await upload_eyecatch_image(session, str(file_path), note_id="12345")

            # Verify endpoint contains "eyecatch"
            call_args = mock_client.post.call_args
            endpoint = call_args[0][0]
            assert "eyecatch" in endpoint

    @pytest.mark.asyncio
    async def test_upload_eyecatch_image_with_size(self, tmp_path: Path) -> None:
        """Test that upload includes file size."""
        session = create_mock_session()
        content = b"\xff\xd8\xff" + b"x" * 500
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(content)

        mock_response = {
            "data": {
                "key": "img_123456",
                "url": "https://assets.note.com/images/img_123456.jpg",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            image = await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert image.size_bytes == len(content)

    @pytest.mark.asyncio
    async def test_upload_eyecatch_image_validates_file(self, tmp_path: Path) -> None:
        """Test that upload validates file before sending."""
        session = create_mock_session()
        file_path = tmp_path / "test.txt"
        file_path.write_bytes(b"not an image")

        with pytest.raises(NoteAPIError) as exc_info:
            await upload_eyecatch_image(session, str(file_path), note_id="12345")

        assert exc_info.value.code == ErrorCode.INVALID_INPUT


class TestUploadBodyImage:
    """Tests for upload_body_image function.

    Body image upload uses the presigned_post flow:
    1. POST to /v3/images/upload/presigned_post to get S3 presigned URL
    2. Upload file directly to S3 using the presigned URL
    """

    @pytest.mark.asyncio
    async def test_upload_body_image_success(self, tmp_path: Path) -> None:
        """Test successful body image upload using presigned_post flow."""
        session = create_mock_session()
        file_path = tmp_path / "test.png"
        file_path.write_bytes(b"\x89PNG" + b"x" * 100)

        # Mock response from /v3/images/upload/presigned_post
        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": {
                    "key": "img_789012",
                    "acl": "public-read",
                    "Expires": "2024-12-31T23:59:59Z",
                    "policy": "base64policy",
                    "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
                    "x-amz-algorithm": "AWS4-HMAC-SHA256",
                    "x-amz-date": "20241220T000000Z",
                    "x-amz-signature": "signature123",
                },
            }
        }

        # Mock S3 response
        mock_s3_response = AsyncMock()
        mock_s3_response.is_success = True
        mock_s3_response.status_code = 204

        with (
            patch_api_client() as mock_client_class,
            patch("httpx2.AsyncClient") as mock_httpx2_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            mock_http_client = AsyncMock()
            mock_httpx2_class.return_value = mock_http_client
            mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
            mock_http_client.__aexit__ = AsyncMock()
            mock_http_client.post = AsyncMock(return_value=mock_s3_response)

            image = await upload_body_image(session, str(file_path))

            assert image.key == "img_789012"
            assert "note.com" in image.url
            assert image.original_path == str(file_path)
            assert image.image_type == ImageType.BODY

    @pytest.mark.asyncio
    async def test_upload_body_image_uses_presigned_post_endpoint(self, tmp_path: Path) -> None:
        """Test that body upload uses the presigned_post endpoint."""
        session = create_mock_session()
        file_path = tmp_path / "test.png"
        file_path.write_bytes(b"\x89PNG" + b"x" * 100)

        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": {
                    "key": "img_789012",
                    "acl": "public-read",
                    "Expires": "2024-12-31T23:59:59Z",
                    "policy": "base64policy",
                    "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
                    "x-amz-algorithm": "AWS4-HMAC-SHA256",
                    "x-amz-date": "20241220T000000Z",
                    "x-amz-signature": "signature123",
                },
            }
        }

        mock_s3_response = AsyncMock()
        mock_s3_response.is_success = True
        mock_s3_response.status_code = 204

        with (
            patch_api_client() as mock_client_class,
            patch("httpx2.AsyncClient") as mock_httpx2_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            mock_http_client = AsyncMock()
            mock_httpx2_class.return_value = mock_http_client
            mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
            mock_http_client.__aexit__ = AsyncMock()
            mock_http_client.post = AsyncMock(return_value=mock_s3_response)

            await upload_body_image(session, str(file_path))

            # Verify presigned_post endpoint is used
            call_args = mock_client.post.call_args
            endpoint = call_args[0][0]
            assert "presigned_post" in endpoint

    @pytest.mark.asyncio
    async def test_upload_body_image_uploads_to_s3(self, tmp_path: Path) -> None:
        """Test that file is uploaded to S3 using presigned URL."""
        session = create_mock_session()
        file_path = tmp_path / "test.png"
        file_path.write_bytes(b"\x89PNG" + b"x" * 100)

        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": {
                    "key": "img_789012",
                    "acl": "public-read",
                    "Expires": "2024-12-31T23:59:59Z",
                    "policy": "base64policy",
                    "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
                    "x-amz-algorithm": "AWS4-HMAC-SHA256",
                    "x-amz-date": "20241220T000000Z",
                    "x-amz-signature": "signature123",
                },
            }
        }

        mock_s3_response = AsyncMock()
        mock_s3_response.is_success = True
        mock_s3_response.status_code = 204

        with (
            patch_api_client() as mock_client_class,
            patch("httpx2.AsyncClient") as mock_httpx2_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            mock_http_client = AsyncMock()
            mock_httpx2_class.return_value = mock_http_client
            mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
            mock_http_client.__aexit__ = AsyncMock()
            mock_http_client.post = AsyncMock(return_value=mock_s3_response)

            await upload_body_image(session, str(file_path))

            # Verify S3 upload was called with presigned URL
            mock_http_client.post.assert_called_once()
            s3_call_args = mock_http_client.post.call_args
            s3_url = s3_call_args[0][0]
            assert "s3.amazonaws.com" in s3_url
            # Verify files parameter is passed
            assert "files" in s3_call_args[1]

    @pytest.mark.asyncio
    async def test_upload_body_image_api_error(self, tmp_path: Path) -> None:
        """Test that API errors are propagated."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            # Return False to propagate exception (not suppress it)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(
                side_effect=NoteAPIError(
                    code=ErrorCode.API_ERROR,
                    message="Upload failed",
                )
            )

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_body_image(session, str(file_path))

            assert exc_info.value.code == ErrorCode.API_ERROR


class TestImageUploadArticle6Compliance:
    """Tests for Article 6 (Data Accuracy Mandate) compliance in image upload.

    Article 6 requires:
    - No implicit fallback to default values for required fields
    - Missing 'url' should raise NoteAPIError (required field)
    - Missing 'key' is acceptable for eyecatch API (optional field)
    """

    @pytest.mark.asyncio
    async def test_upload_image_succeeds_without_key(self, tmp_path: Path) -> None:
        """Eyecatch upload should succeed when API response is missing 'key'.

        Note: note.com eyecatch API doesn't return 'key' field, only 'url'.
        This is documented API behavior, not a missing field error.
        """
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        # Response without 'key' field (actual eyecatch API behavior)
        mock_response = {
            "data": {
                "url": "https://assets.note.com/images/img_123456.jpg",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            result = await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert result.url == "https://assets.note.com/images/img_123456.jpg"
            assert result.key is None  # eyecatch API doesn't return key

    @pytest.mark.asyncio
    async def test_upload_image_raises_on_missing_url(self, tmp_path: Path) -> None:
        """Eyecatch upload should raise error when API response is missing 'url'."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        # Response missing 'url' field
        mock_response = {
            "data": {
                "key": "img_123456",
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert "url" in exc_info.value.message.lower()

    @pytest.mark.asyncio
    async def test_upload_image_raises_on_empty_data(self, tmp_path: Path) -> None:
        """Eyecatch upload should raise error when API response data is empty."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        # Response with empty data
        mock_response: dict[str, dict[str, str]] = {"data": {}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert exc_info.value.code == ErrorCode.API_ERROR


class TestUploadBodyImageArticle6Compliance:
    """Tests for Article 6 compliance in upload_body_image S3 presigned POST.

    Article 6 requires:
    - No implicit fallback to default values for required S3 fields
    - Missing required S3 fields should raise NoteAPIError
    """

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "missing_field",
        [
            "key",
            "policy",
            "x-amz-credential",
            "x-amz-algorithm",
            "x-amz-date",
            "x-amz-signature",
        ],
    )
    async def test_upload_body_image_raises_on_missing_s3_field(self, tmp_path: Path, missing_field: str) -> None:
        """Upload should raise error when required S3 field is missing."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        # Complete post fields minus the missing field
        complete_post_fields = {
            "key": "img_789012",
            "acl": "public-read",
            "Expires": "2024-12-31T23:59:59Z",
            "policy": "base64policy",
            "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
            "x-amz-algorithm": "AWS4-HMAC-SHA256",
            "x-amz-date": "20241220T000000Z",
            "x-amz-signature": "signature123",
        }
        # Remove the field being tested
        del complete_post_fields[missing_field]

        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": complete_post_fields,
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_body_image(session, str(file_path))

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert missing_field in exc_info.value.message
            assert "S3 field" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_upload_body_image_raises_on_empty_post_fields(self, tmp_path: Path) -> None:
        """Upload should raise error when post fields dict is empty.

        Note: Empty dict is falsy in Python, so it's caught by the earlier
        validation check (not post_fields) before reaching S3 field validation.
        """
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": {},
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_body_image(session, str(file_path))

            assert exc_info.value.code == ErrorCode.API_ERROR
            # PresignedPostResponse names every missing S3 field
            assert "data.post" in exc_info.value.message
            assert "policy" in exc_info.value.message


class TestUploadBodyImageForwardsAllPostFields:
    """S3 presigned POST must receive every field from the presigned response (Issue #267)."""

    @pytest.mark.asyncio
    async def test_upload_body_image_forwards_all_post_fields_in_order_with_file_last(self, tmp_path: Path) -> None:
        """All post fields (including x-amz-security-token) are sent in received order, file last."""
        session = create_mock_session()
        file_path = tmp_path / "test.png"
        file_path.write_bytes(b"\x89PNG" + b"x" * 100)

        post_fields = {
            "key": "img_789012",
            "acl": "public-read",
            "Expires": "2024-12-31T23:59:59Z",
            "policy": "base64policy",
            "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
            "x-amz-algorithm": "AWS4-HMAC-SHA256",
            "x-amz-date": "20241220T000000Z",
            "x-amz-security-token": "session-token-123",
            "x-amz-signature": "signature123",
        }
        presigned_response = {
            "data": {
                "action": "https://s3.amazonaws.com/note-images",
                "url": "https://assets.note.com/images/img_789012.png",
                "post": post_fields,
            }
        }

        mock_s3_response = AsyncMock()
        mock_s3_response.is_success = True
        mock_s3_response.status_code = 204

        with (
            patch_api_client() as mock_client_class,
            patch("httpx2.AsyncClient") as mock_httpx2_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=presigned_response)

            mock_http_client = AsyncMock()
            mock_httpx2_class.return_value = mock_http_client
            mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
            mock_http_client.__aexit__ = AsyncMock()
            mock_http_client.post = AsyncMock(return_value=mock_s3_response)

            await upload_body_image(session, str(file_path))

            sent_files = mock_http_client.post.call_args[1]["files"]
            assert list(sent_files.keys()) == [*post_fields.keys(), "file"]
            for name, value in post_fields.items():
                assert sent_files[name] == (None, value)
            assert sent_files["file"][0] == "test.png"


class TestUploadEyecatchImageApiErrorMessage:
    """Eyecatch upload surfaces note.com's error.message when the response has no url."""

    @pytest.mark.asyncio
    async def test_upload_eyecatch_image_includes_api_error_message(self, tmp_path: Path) -> None:
        """API error.message appears in the raised NoteAPIError message."""
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        api_message = "見出し画像は1280:670の縦横比の画像を設定してください"
        mock_response = {"error": {"code": "invalid", "message": api_message}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            with pytest.raises(NoteAPIError) as exc_info:
                await upload_eyecatch_image(session, str(file_path), note_id="12345")

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert api_message in exc_info.value.message


if TYPE_CHECKING:
    pass


class TestInsertImageViaApi:
    """Tests for insert_image_via_api function (Issue #114 API-only image insertion)."""

    @pytest.mark.asyncio
    async def test_insert_image_via_api_success(self, tmp_path: Path) -> None:
        """Test successful image insertion via API-only (no Playwright)."""
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Test body</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://d2l930y2yx77uc.cloudfront.net/production/uploads/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        mock_updated_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Test body</p><figure>...</figure>",
            status=ArticleStatus.DRAFT,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_update.return_value = mock_updated_article

            # Use key format to bypass numeric ID resolution (tested in Issue #147)
            result = await insert_image_via_api(
                session=session,
                article_id="n12345abcdef",  # Key format
                file_path=str(file_path),
                caption="Test caption",
            )

            assert result["success"] is True
            assert result["article_id"] == "12345"
            assert result["article_key"] == "n12345abcdef"
            assert result["image_url"] == mock_image.url
            assert "fallback_used" not in result

            mock_get.assert_called_once_with(session, "n12345abcdef")
            # The article ID is not passed: the presigned POST takes no note ID (Issue #384)
            mock_upload.assert_called_once_with(session, str(file_path))
            mock_update.assert_called_once()

    @pytest.mark.asyncio
    async def test_insert_image_via_api_upload_fails(self, tmp_path: Path) -> None:
        """Test API insertion fails when image upload fails."""
        from note_mcp.models import Article, ArticleStatus

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Test body</p>",
            status=ArticleStatus.DRAFT,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
        ):
            mock_get.return_value = mock_article
            mock_upload.side_effect = NoteAPIError(
                code=ErrorCode.API_ERROR,
                message="Upload failed",
            )

            with pytest.raises(NoteAPIError) as exc_info:
                # Use key format to bypass numeric ID resolution (tested in Issue #147)
                await insert_image_via_api(
                    session=session,
                    article_id="n12345abcdef",  # Key format
                    file_path=str(file_path),
                )

            assert exc_info.value.code == ErrorCode.API_ERROR

    @pytest.mark.asyncio
    async def test_insert_image_via_api_update_fails(self, tmp_path: Path) -> None:
        """Test API insertion fails when article update fails."""
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Test body</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://d2l930y2yx77uc.cloudfront.net/production/uploads/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_update.side_effect = NoteAPIError(
                code=ErrorCode.API_ERROR,
                message="Save failed",
            )

            with pytest.raises(NoteAPIError) as exc_info:
                # Use key format to bypass numeric ID resolution (tested in Issue #147)
                await insert_image_via_api(
                    session=session,
                    article_id="n12345abcdef",  # Key format
                    file_path=str(file_path),
                )

            assert exc_info.value.code == ErrorCode.API_ERROR

    @pytest.mark.asyncio
    async def test_insert_image_via_api_file_not_found(self) -> None:
        """Test API insertion fails when file not found."""
        session = create_mock_session()

        with pytest.raises(NoteAPIError) as exc_info:
            await insert_image_via_api(
                session=session,
                article_id="12345",
                file_path="/nonexistent/file.jpg",
            )

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "not found" in exc_info.value.message.lower()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status", "code"),
        [
            (400, ErrorCode.API_ERROR),
            (401, ErrorCode.NOT_AUTHENTICATED),
            (404, ErrorCode.ARTICLE_NOT_FOUND),
            (429, ErrorCode.RATE_LIMITED),
            (502, ErrorCode.API_ERROR),
        ],
    )
    async def test_failure_to_read_the_article_is_raised_as_is(
        self, tmp_path: Path, status: int, code: ErrorCode
    ) -> None:
        """Logging in again or waiting is needed, not another article ID (Issue #474)."""
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        with (
            patch.object(httpx2.AsyncClient, "get", AsyncMock(return_value=httpx2.Response(status, text="x"))),
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await insert_image_via_api(create_mock_session(), "n0123456789ab", str(file_path))

        assert exc_info.value.code == code
        assert exc_info.value.details["status_code"] == status
        mock_upload.assert_not_called()


class TestInsertImageSaveFailureAfterUpload:
    """Inserting again would upload the image twice, so the error tells how to use it (Issue #474)."""

    _KEY = "n12345abcdef"
    _URL = "https://assets.st-note.com/img/123.jpg"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("cause", "code", "expected"),
        [
            pytest.param(httpx2.ReadTimeout(""), ErrorCode.API_ERROR, "ReadTimeout", id="timeout"),
            pytest.param(
                NoteAPIError(code=ErrorCode.RATE_LIMITED, message="Too many requests"),
                ErrorCode.RATE_LIMITED,
                "Too many requests",
                id="api error",
            ),
        ],
    )
    async def test_error_has_the_key_and_the_line_to_put_back(
        self, tmp_path: Path, cause: Exception, code: ErrorCode, expected: str
    ) -> None:
        from note_mcp.models import Article, ArticleStatus, Image

        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)
        article = Article(id="12345", key=self._KEY, title="T", body="<p>b</p>", status=ArticleStatus.DRAFT)
        image = Image(
            key="k", url=self._URL, original_path=str(file_path), uploaded_at=1234567890, image_type=ImageType.BODY
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html", AsyncMock(return_value=article)),
            patch("note_mcp.api.images.upload_body_image", AsyncMock(return_value=image)) as mock_upload,
            patch("note_mcp.api.images.update_article_raw_html", AsyncMock(side_effect=cause)) as mock_update,
            pytest.raises(Exception) as exc_info,
        ):
            await insert_image_via_api(create_mock_session(), self._KEY, str(file_path), caption="図 <1>")

        error = exc_info.value
        assert isinstance(error, NoteAPIError)
        assert error.code == code
        assert expected in error.message
        assert error.__cause__ is cause
        assert error.details["article_key"] == self._KEY
        assert "画像はアップロード済みです" in error.message
        assert "保存できていない可能性" in error.message
        assert f"note_get_article(article_id={self._KEY!r})" in error.message
        # Neither the upload nor the save is tried again
        mock_upload.assert_awaited_once()
        mock_update.assert_awaited_once()

        # The last line, saved as Markdown, is the same image with its caption
        line = error.message.split("\n")[-1]
        saved = markdown_to_html(line)
        assert f'src="{self._URL}"' in saved
        assert "<figcaption>図 &lt;1&gt;</figcaption>" in saved


class TestGenerateImageHtml:
    """Tests for generate_image_html function (Issue #114)."""

    def test_generate_basic_html(self) -> None:
        """Test generating basic image HTML without caption."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
        )

        assert "<figure" in result
        assert 'src="https://example.com/image.jpg"' in result
        assert "<figcaption></figcaption>" in result
        assert 'width="620"' in result
        assert 'height="457"' in result
        assert 'contenteditable="false"' in result
        assert 'draggable="false"' in result

    def test_generate_html_with_caption(self) -> None:
        """Test generating image HTML with caption."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
            caption="Test caption",
        )

        assert "<figcaption>Test caption</figcaption>" in result

    def test_generate_html_with_custom_dimensions(self) -> None:
        """Test generating image HTML with custom dimensions."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
            width=800,
            height=600,
        )

        assert 'width="800"' in result
        assert 'height="600"' in result

    def test_html_contains_uuid(self) -> None:
        """Test that generated HTML contains valid UUID in name and id attributes."""
        import re

        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
        )

        # Extract name and id attributes
        uuid_pattern = r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"
        name_match = re.search(rf'name="({uuid_pattern})"', result)
        id_match = re.search(rf'id="({uuid_pattern})"', result)

        assert name_match is not None, "name attribute should contain a UUID"
        assert id_match is not None, "id attribute should contain a UUID"
        assert name_match.group(1) == id_match.group(1), "name and id should match"

    def test_html_matches_note_format(self) -> None:
        """Test that HTML matches note.com expected format."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://cdn.note.com/image.jpg",
            caption="キャプション",
        )

        # Verify structure matches note.com format
        assert result.startswith("<figure")
        assert "<img " in result
        assert result.endswith("</figure>")
        # Check order: figure > img > figcaption > /figure
        img_pos = result.find("<img ")
        figcaption_pos = result.find("<figcaption>")
        assert img_pos < figcaption_pos

    def test_xss_prevention_in_caption(self) -> None:
        """Test that caption is HTML-escaped to prevent XSS attacks."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
            caption="<script>alert('XSS')</script>",
        )

        # Script tags should be escaped
        assert "<script>" not in result
        assert "&lt;script&gt;" in result
        assert "alert(&#x27;XSS&#x27;)" in result

    def test_special_characters_in_caption(self) -> None:
        """Test that special HTML characters in caption are escaped."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url="https://example.com/image.jpg",
            caption='Caption with "quotes" & <brackets>',
        )

        # Special characters should be escaped
        assert "&quot;" in result
        assert "&amp;" in result
        assert "&lt;" in result
        assert "&gt;" in result

    def test_xss_prevention_in_url(self) -> None:
        """Test that URL is HTML-escaped to prevent XSS attacks."""
        from note_mcp.api.articles import generate_image_html

        result = generate_image_html(
            image_url='javascript:alert("XSS")',
            caption="",
        )

        # URL should be escaped
        assert 'javascript:alert("XSS")' not in result
        assert "javascript:alert(&quot;XSS&quot;)" in result


class TestAppendImageToBody:
    """Tests for append_image_to_body function (Issue #114)."""

    def test_append_to_empty_body(self) -> None:
        """Test appending image to empty body."""
        from note_mcp.api.articles import append_image_to_body

        image_html = '<figure name="uuid" id="uuid"><img src="test.jpg"></figure>'
        result = append_image_to_body("", image_html)

        assert result == image_html

    def test_append_to_existing_body(self) -> None:
        """Test appending image to body with existing content."""
        from note_mcp.api.articles import append_image_to_body

        existing_body = "<p>Existing content</p>"
        image_html = '<figure name="uuid" id="uuid"><img src="test.jpg"></figure>'
        result = append_image_to_body(existing_body, image_html)

        assert result == existing_body + image_html
        assert result.startswith("<p>Existing content</p>")
        assert result.endswith("</figure>")

    def test_multiple_appends(self) -> None:
        """Test appending multiple images sequentially."""
        from note_mcp.api.articles import append_image_to_body

        body = "<p>Start</p>"
        image1 = '<figure id="1"><img src="img1.jpg"></figure>'
        image2 = '<figure id="2"><img src="img2.jpg"></figure>'

        body = append_image_to_body(body, image1)
        body = append_image_to_body(body, image2)

        assert "<p>Start</p>" in body
        assert 'src="img1.jpg"' in body
        assert 'src="img2.jpg"' in body
        assert body.index("img1.jpg") < body.index("img2.jpg")


class TestGetArticleRawHtml:
    """Tests for get_article_raw_html function (Issue #114)."""

    @pytest.mark.asyncio
    async def test_get_article_returns_html_body(self) -> None:
        """Test that get_article_raw_html returns HTML body without conversion."""
        from note_mcp.api.articles import get_article_raw_html

        session = create_mock_session()

        mock_response = {
            "data": {
                "id": "12345",
                "key": "n12345abcdef",
                "name": "Test Article",
                "body": "<p>HTML content</p><figure><img src='test.jpg'></figure>",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)

            # Issue #154: API requires key format, not numeric ID
            result = await get_article_raw_html(session, "n12345abcdef")

            assert result.id == "12345"
            assert result.key == "n12345abcdef"
            # Body should be raw HTML, not converted to Markdown
            assert "<p>HTML content</p>" in result.body
            assert "<figure>" in result.body

    @pytest.mark.asyncio
    async def test_get_article_with_key_format(self) -> None:
        """Test get_article_raw_html with key format article ID."""
        from note_mcp.api.articles import get_article_raw_html

        session = create_mock_session()

        mock_response = {
            "data": {
                "id": "12345",
                "key": "n12345abcdef",
                "name": "Test Article",
                "body": "<p>Content</p>",
                "status": "draft",
                "hashtag_notes": [],
            }
        }

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)

            result = await get_article_raw_html(session, "n12345abcdef")

            mock_client.get.assert_called_once_with("/v3/notes/n12345abcdef")
            assert result.id == "12345"


class TestUpdateArticleRawHtml:
    """Tests for update_article_raw_html function (Issue #114)."""

    @pytest.mark.asyncio
    async def test_update_article_with_html_body(self) -> None:
        """Test that update_article_raw_html saves HTML body without conversion."""
        from note_mcp.api.articles import update_article_raw_html

        session = create_mock_session()

        html_body = "<p>Updated content</p><figure><img src='new.jpg'></figure>"

        # Issue #155: draft_save API returns {result, note_days_count, updated_at}, not article data
        mock_response = {
            "data": {
                "result": True,
                "note_days_count": 1,
                "updated_at": "2026-01-13T00:00:00Z",
            }
        }

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_resolve.return_value = "12345"

            result = await update_article_raw_html(
                session=session,
                article_id="12345",
                title="Updated Title",
                html_body=html_body,
            )

            # Verify API was called with raw HTML body
            call_args = mock_client.post.call_args
            payload = call_args.kwargs.get("json") or call_args[1].get("json")
            assert payload["body"] == html_body
            assert payload["name"] == "Updated Title"
            # Article is constructed from input since draft_save doesn't return full article data
            assert result.id == "12345"
            assert result.key == ""  # Numeric ID doesn't have key format
            assert result.title == "Updated Title"
            assert result.body == html_body

    @pytest.mark.asyncio
    async def test_update_article_empty_response_raises_error(self) -> None:
        """Test that empty API response raises NoteAPIError."""
        from note_mcp.api.articles import update_article_raw_html

        session = create_mock_session()

        # Empty data in response
        mock_response: dict[str, dict[str, str]] = {"data": {}}

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_resolve.return_value = "12345"

            with pytest.raises(NoteAPIError) as exc_info:
                await update_article_raw_html(
                    session=session,
                    article_id="12345",
                    title="Title",
                    html_body="<p>Content</p>",
                )

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert "data.result" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_update_article_response_missing_result_raises_error(self) -> None:
        """Test that response without result field raises NoteAPIError."""
        from note_mcp.api.articles import update_article_raw_html

        session = create_mock_session()

        # Issue #155: draft_save returns {result, note_days_count, updated_at}
        # Response with data but no "result" field should raise error
        mock_response = {"data": {"note_days_count": 1, "updated_at": "2026-01-13T00:00:00Z"}}

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.articles.resolve_numeric_id") as mock_resolve,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_resolve.return_value = "12345"

            with pytest.raises(NoteAPIError) as exc_info:
                await update_article_raw_html(
                    session=session,
                    article_id="12345",
                    title="Title",
                    html_body="<p>Content</p>",
                )

            assert exc_info.value.code == ErrorCode.API_ERROR
            assert "data.result" in exc_info.value.message


class TestInsertImageIntoDraftEdits:
    """Which content insert_image_via_api adds the image to (Issue #318)."""

    @pytest.mark.asyncio
    async def test_image_is_appended_to_draft_edits(self, tmp_path: Path) -> None:
        """A published article with draft edits keeps them when an image is inserted.

        The response was recorded from the dev account on 2026-12-01 (see
        tests/unit/test_responses.py). On that article the image insertion
        replaced note_draft with the published title and the published body
        plus the image.
        """
        from note_mcp.models import Image, ImageType

        response = load_note_response("note_detail_published_draft_edits.json")
        draft = response["data"]["note_draft"]
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)
        image = Image(
            key="image_key_123",
            url="https://cdn.note.com/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.upload_body_image", AsyncMock(return_value=image)),
            patch("note_mcp.api.images.generate_image_html", return_value="<figure>image</figure>"),
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=response)
            mock_client.post = AsyncMock(return_value={"data": {"result": True}})

            await insert_image_via_api(create_mock_session(), response["data"]["key"], str(file_path))

        payload = mock_client.post.call_args.kwargs["json"]
        assert payload["name"] == draft["name"]
        assert payload["body"] == draft["body"] + "<figure>image</figure>"


class TestInsertImageViaApiOnly:
    """Tests for new API-only insert_image_via_api function (Issue #114)."""

    @pytest.mark.asyncio
    async def test_api_only_insertion_success(self, tmp_path: Path) -> None:
        """Test successful API-only image insertion without Playwright."""
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Existing content</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://cdn.note.com/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        mock_updated_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Existing content</p><figure><img src='...'></figure>",
            status=ArticleStatus.DRAFT,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.generate_image_html") as mock_gen,
            patch("note_mcp.api.images.append_image_to_body") as mock_append,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_gen.return_value = "<figure><img src='test'></figure>"
            mock_append.return_value = "<p>Existing content</p><figure><img src='test'></figure>"
            mock_update.return_value = mock_updated_article

            # Use key format to bypass numeric ID resolution (tested in Issue #147)
            result = await insert_image_via_api(
                session=session,
                article_id="n12345abcdef",  # Key format
                file_path=str(file_path),
                caption="Test caption",
            )

            assert result["success"] is True
            assert result["article_id"] == "12345"
            assert result["article_key"] == "n12345abcdef"
            assert result["image_url"] == mock_image.url
            assert "fallback_used" not in result

            # Verify API-only flow was used
            mock_get.assert_called_once()
            mock_upload.assert_called_once()
            mock_gen.assert_called_once()
            mock_append.assert_called_once()
            mock_update.assert_called_once()

    @pytest.mark.asyncio
    async def test_api_only_no_playwright_dependency(self, tmp_path: Path) -> None:
        """Verify no Playwright/browser calls are made in API-only mode."""
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Content</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://cdn.note.com/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_update.return_value = mock_article

            # Use key format to bypass numeric ID resolution (tested in Issue #147)
            result = await insert_image_via_api(
                session=session,
                article_id="n12345abcdef",  # Key format
                file_path=str(file_path),
            )

            # API-only mode: no Playwright, no fallback
            assert result["success"] is True
            assert "fallback_used" not in result

            # All API functions should be called
            mock_get.assert_called_once()
            mock_upload.assert_called_once()
            mock_update.assert_called_once()

    @pytest.mark.asyncio
    async def test_api_only_with_caption(self, tmp_path: Path) -> None:
        """Test API-only insertion passes caption to generate_image_html."""
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Content</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://cdn.note.com/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.generate_image_html") as mock_gen,
            patch("note_mcp.api.images.append_image_to_body") as mock_append,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_gen.return_value = "<figure><img><figcaption>My Caption</figcaption></figure>"
            mock_append.return_value = "<p>Content</p><figure>...</figure>"
            mock_update.return_value = mock_article

            # Use key format to bypass numeric ID resolution (tested in Issue #147)
            await insert_image_via_api(
                session=session,
                article_id="n12345abcdef",  # Key format
                file_path=str(file_path),
                caption="My Caption",
            )

            # Verify caption was passed to generate_image_html
            mock_gen.assert_called_once()
            call_kwargs = mock_gen.call_args.kwargs
            assert call_kwargs.get("caption") == "My Caption"


class TestInsertImageIdResolution:
    """Tests for insert_image_via_api ID validation logic (Issue #147).

    The insert_image_via_api function:
    - Rejects numeric IDs with a clear error message
    - Requires article key format (e.g., 'n1234567890ab')
    - Works directly with key format IDs

    Note: This behavior changed from the initial plan because the /v3/notes/
    endpoint does not support numeric IDs and draft_save does not return
    the article key in its response.
    """

    @pytest.mark.asyncio
    async def test_insert_image_with_numeric_id_raises_error(self, tmp_path: Path) -> None:
        """Numeric IDs should be rejected with a clear error message.

        This is the fix for Issue #147: numeric IDs are not supported
        because /v3/notes/ API returns 400 error for numeric IDs.
        """
        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        with pytest.raises(NoteAPIError) as exc_info:
            await insert_image_via_api(
                session=session,
                article_id="12345",  # Numeric ID should be rejected
                file_path=str(file_path),
            )

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
        assert "Numeric article ID" in exc_info.value.message
        assert "n1234567890ab" in exc_info.value.message  # Suggests key format

    @pytest.mark.asyncio
    async def test_insert_image_with_key_format_direct(self, tmp_path: Path) -> None:
        """Key format ID should be used directly without draft_save resolution.

        When article_id is already in key format (starts with 'n'),
        no draft_save call is needed for key resolution.
        """
        from note_mcp.models import Article, ArticleStatus, Image, ImageType

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        mock_article = Article(
            id="12345",
            key="n12345abcdef",
            title="Test Article",
            body="<p>Content</p>",
            status=ArticleStatus.DRAFT,
        )

        mock_image = Image(
            key="image_key_123",
            url="https://cdn.note.com/images/123.jpg",
            original_path=str(file_path),
            uploaded_at=1234567890,
            image_type=ImageType.BODY,
        )

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
            patch("note_mcp.api.images.upload_body_image") as mock_upload,
            patch("note_mcp.api.images.update_article_raw_html") as mock_update,
        ):
            mock_get.return_value = mock_article
            mock_upload.return_value = mock_image
            mock_update.return_value = mock_article

            result = await insert_image_via_api(
                session=session,
                article_id="n12345abcdef",  # Key format
                file_path=str(file_path),
            )

            assert result["success"] is True
            assert result["article_key"] == "n12345abcdef"

            # Verify NoteAPIClient was NOT used for draft_save (key resolution)
            # The only NoteAPIClient usage should be in upload_body_image
            mock_client_class.assert_not_called()

            # Verify get_article_raw_html was called with key format directly
            mock_get.assert_called_once_with(session, "n12345abcdef")

    @pytest.mark.asyncio
    async def test_insert_image_invalid_numeric_id_error(self, tmp_path: Path) -> None:
        """Invalid numeric ID should raise appropriate error.

        When both get_article_raw_html and draft_save fail, an error should be raised
        with a clear message.
        """
        from unittest.mock import MagicMock

        session = create_mock_session()
        file_path = tmp_path / "test.jpg"
        file_path.write_bytes(b"\xff\xd8\xff" + b"x" * 100)

        # Mock draft_save response without key (invalid article)
        mock_draft_save_response: dict[str, dict[str, str]] = {"data": {}}

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.get_article_raw_html") as mock_get,
        ):
            # First get_article_raw_html fails
            mock_get.side_effect = NoteAPIError(code=ErrorCode.API_ERROR, message="Article not found")

            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_draft_save_response)
            mock_client_class.return_value = mock_client

            with pytest.raises(NoteAPIError) as exc_info:
                await insert_image_via_api(
                    session=session,
                    article_id="99999999",  # Invalid numeric ID
                    file_path=str(file_path),
                )

            assert exc_info.value.code == ErrorCode.INVALID_INPUT
            assert "99999999" in exc_info.value.message


# Content-Type sent for each allowed extension, checked case-insensitively (Issue #308)
CONTENT_TYPE_CASES: list[tuple[str, str]] = [
    ("a.jpg", "image/jpeg"),
    ("a.jpeg", "image/jpeg"),
    ("a.png", "image/png"),
    ("a.gif", "image/gif"),
    ("a.PNG", "image/png"),
]

PRESIGNED_RESPONSE: dict[str, object] = {
    "data": {
        "action": "https://s3.amazonaws.com/note-images",
        "url": "https://assets.note.com/images/img_789012.png",
        "post": {
            "key": "img_789012",
            "acl": "public-read",
            "Expires": "2024-12-31T23:59:59Z",
            "policy": "base64policy",
            "x-amz-credential": "AKIAIOSFODNN7EXAMPLE",
            "x-amz-algorithm": "AWS4-HMAC-SHA256",
            "x-amz-date": "20241220T000000Z",
            "x-amz-signature": "signature123",
        },
    }
}


class TestUploadedFilePart:
    """Both upload paths send the file name, its bytes and the Content-Type of its extension."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("file_name", "content_type"), CONTENT_TYPE_CASES)
    async def test_eyecatch_sends_file_with_content_type(
        self, tmp_path: Path, file_name: str, content_type: str
    ) -> None:
        """The eyecatch multipart part is (name, bytes, Content-Type of the extension)."""
        content = b"image-bytes"
        file_path = tmp_path / file_name
        file_path.write_bytes(content)
        mock_response = {"data": {"url": "https://assets.note.com/images/img_123456.jpg"}}

        with patch_api_client() as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)

            image = await upload_eyecatch_image(create_mock_session(), str(file_path), note_id="12345")

        sent = mock_client.post.call_args.kwargs
        assert sent["files"] == {"file": (file_name, content, content_type)}
        assert sent["data"] == {"note_id": "12345"}
        assert image.size_bytes == len(content)
        assert image.image_type == ImageType.EYECATCH

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("file_name", "content_type"), CONTENT_TYPE_CASES)
    async def test_body_sends_file_with_content_type(self, tmp_path: Path, file_name: str, content_type: str) -> None:
        """The S3 file part is (name, bytes, Content-Type of the extension)."""
        content = b"image-bytes"
        file_path = tmp_path / file_name
        file_path.write_bytes(content)
        mock_s3_response = AsyncMock()
        mock_s3_response.is_success = True

        with (
            patch_api_client() as mock_client_class,
            patch("httpx2.AsyncClient") as mock_httpx2_class,
        ):
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock()
            mock_client.post = AsyncMock(return_value=PRESIGNED_RESPONSE)

            mock_http_client = AsyncMock()
            mock_httpx2_class.return_value = mock_http_client
            mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
            mock_http_client.__aexit__ = AsyncMock()
            mock_http_client.post = AsyncMock(return_value=mock_s3_response)

            image = await upload_body_image(create_mock_session(), str(file_path))

        assert mock_client.post.call_args.kwargs["data"] == {"filename": file_name}
        assert mock_http_client.post.call_args.kwargs["files"]["file"] == (file_name, content, content_type)
        assert image.size_bytes == len(content)
        assert image.image_type == ImageType.BODY


class TestUploadTimeout:
    """The upload to S3 waits as long as the requests to note.com (Issue #474)."""

    @pytest.mark.asyncio
    async def test_s3_upload_uses_the_timeout_of_the_api_client(self, tmp_path: Path) -> None:
        file_path = tmp_path / "a.png"
        file_path.write_bytes(b"image-bytes")
        timeouts: dict[str, object] = {}

        async def send(_client: httpx2.AsyncClient, request: httpx2.Request, **_kwargs: object) -> httpx2.Response:
            timeouts[request.url.host] = request.extensions["timeout"]
            return httpx2.Response(200, json=PRESIGNED_RESPONSE, request=request)

        with patch.object(httpx2.AsyncClient, "send", send):
            await upload_body_image(create_mock_session(), str(file_path))

        expected = httpx2.Timeout(DEFAULT_TIMEOUT).as_dict()
        assert timeouts == {"note.com": expected, "s3.amazonaws.com": expected}


class TestUploadReadsFileBeforeRequest:
    """A file that cannot be read fails before any request to note.com (Issue #308)."""

    @pytest.mark.asyncio
    async def test_eyecatch_unreadable_file_sends_no_request(self, tmp_path: Path) -> None:
        """A directory named like an image passes validation but fails to read, before resolving the ID."""
        file_path = tmp_path / "dir.png"
        file_path.mkdir()

        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.resolve_numeric_id", new_callable=AsyncMock) as mock_resolve,
            pytest.raises(IsADirectoryError),
        ):
            await upload_eyecatch_image(create_mock_session(), str(file_path), note_id="n1234567890ab")

        mock_resolve.assert_not_called()
        mock_client_class.assert_not_called()

    @pytest.mark.asyncio
    async def test_body_unreadable_file_sends_no_request(self, tmp_path: Path) -> None:
        """A directory named like an image fails to read before the presigned POST."""
        file_path = tmp_path / "dir.png"
        file_path.mkdir()

        with patch_api_client() as mock_client_class, pytest.raises(IsADirectoryError):
            await upload_body_image(create_mock_session(), str(file_path))

        mock_client_class.assert_not_called()


class TestWebpSendsNoRequest:
    """Every image path rejects a WebP file before any request to note.com (Issue #264)."""

    @pytest.fixture
    def webp_path(self, tmp_path: Path) -> str:
        """Path of a WebP file."""
        file_path = tmp_path / "a.webp"
        file_path.write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        return str(file_path)

    @pytest.mark.asyncio
    async def test_eyecatch(self, webp_path: str) -> None:
        """The eyecatch upload fails before resolving the ID."""
        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.resolve_numeric_id", new_callable=AsyncMock) as mock_resolve,
            pytest.raises(NoteAPIError, match="does not accept WebP"),
        ):
            await upload_eyecatch_image(create_mock_session(), webp_path, note_id="n1234567890ab")

        mock_resolve.assert_not_called()
        mock_client_class.assert_not_called()

    @pytest.mark.asyncio
    async def test_body(self, webp_path: str) -> None:
        """The body upload fails before the presigned POST."""
        with (
            patch_api_client() as mock_client_class,
            pytest.raises(NoteAPIError, match="does not accept WebP"),
        ):
            await upload_body_image(create_mock_session(), webp_path)

        mock_client_class.assert_not_called()

    @pytest.mark.asyncio
    async def test_insert(self, webp_path: str) -> None:
        """The insertion fails before reading the article."""
        with (
            patch_api_client() as mock_client_class,
            patch("note_mcp.api.images.get_article_raw_html", new_callable=AsyncMock) as mock_get,
            pytest.raises(NoteAPIError, match="does not accept WebP"),
        ):
            await insert_image_via_api(create_mock_session(), "n1234567890ab", webp_path)

        mock_get.assert_not_called()
        mock_client_class.assert_not_called()


class TestContentTypeMapDefinesAllowedExtensions:
    """CONTENT_TYPE_MAP is the only list of allowed extensions (Issue #308)."""

    def test_allowed_extensions_are_content_type_map_keys(self) -> None:
        """ALLOWED_EXTENSIONS lists exactly the extensions that have a Content-Type."""
        assert set(CONTENT_TYPE_MAP) == ALLOWED_EXTENSIONS

    def test_extension_without_content_type_is_rejected(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """An extension missing from CONTENT_TYPE_MAP fails validation, so no file is sent without a Content-Type."""
        monkeypatch.delitem(CONTENT_TYPE_MAP, ".gif")
        file_path = tmp_path / "a.gif"
        file_path.write_bytes(b"image-bytes")

        with pytest.raises(NoteAPIError) as exc_info:
            validate_image_file(str(file_path))

        assert exc_info.value.code == ErrorCode.INVALID_INPUT
