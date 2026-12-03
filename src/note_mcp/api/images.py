"""Image upload operations for note.com API.

Provides functionality for uploading images to note.com.
Supports both eyecatch (header) images and body (inline) images.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, NamedTuple

from note_mcp.api.articles import (
    append_image_to_body,
    generate_image_html,
    get_article_raw_html,
    unsaved_upload_note,
    update_article_raw_html,
)
from note_mcp.api.client import DEFAULT_TIMEOUT, NoteAPIClient
from note_mcp.api.note_ids import require_article_key, resolve_numeric_id
from note_mcp.api.responses import (
    EyecatchUploadResponse,
    PresignedPostResponse,
    parse_response,
)
from note_mcp.models import ErrorCode, Image, ImageType, NoteAPIError, Session, with_article_key

logger = logging.getLogger(__name__)


# Content-Type of each allowed image extension. The only list of allowed
# extensions: a separate list could allow an extension with no Content-Type.
CONTENT_TYPE_MAP: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
}

# Not in CONTENT_TYPE_MAP because note.com refuses WebP for body images and
# eyecatches alike (Issue #264). Named only to advise converting the file.
WEBP_EXTENSION = ".webp"

# Allowed image file extensions, for messages and callers
ALLOWED_EXTENSIONS: set[str] = set(CONTENT_TYPE_MAP)

# Maximum file size in bytes (10MB)
MAX_FILE_SIZE: int = 10 * 1024 * 1024

# Eyecatch upload endpoint. Body images go through the presigned POST instead
# (upload_body_image), which does not replace the eyecatch.
EYECATCH_UPLOAD_ENDPOINT = "/v1/image_upload/note_eyecatch"


def validate_image_file(file_path: str) -> None:
    """Validate image file before upload.

    Args:
        file_path: Path to the image file

    Raises:
        NoteAPIError: If file is invalid (not found, wrong format, too large)
    """
    path = Path(file_path)

    # Check file exists
    if not path.exists():
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"File not found: {file_path}",
            details={"file_path": file_path},
        )

    # Check file extension
    extension = path.suffix.lower()
    if extension not in CONTENT_TYPE_MAP:
        advice = (
            "note.com does not accept WebP images. Convert the file to JPEG or PNG. "
            if extension == WEBP_EXTENSION
            else ""
        )
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(
                f"Invalid file format: {path.suffix}. {advice}Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            ),
            details={"file_path": file_path, "extension": path.suffix},
        )

    # Check file size
    file_size = path.stat().st_size
    if file_size > MAX_FILE_SIZE:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=(f"File size ({file_size} bytes) exceeds maximum allowed size ({MAX_FILE_SIZE} bytes)"),
            details={"file_path": file_path, "size": file_size, "max_size": MAX_FILE_SIZE},
        )


class _ImageFile(NamedTuple):
    """An image file read for upload."""

    name: str
    content: bytes
    content_type: str


def _read_image_file(file_path: str) -> _ImageFile:
    """Validate an image file and read it with the Content-Type of its extension.

    Args:
        file_path: Path to the image file

    Returns:
        The file name, its bytes and its Content-Type

    Raises:
        NoteAPIError: If the file is invalid (see validate_image_file)
        OSError: If the file cannot be read
    """
    validate_image_file(file_path)
    path = Path(file_path)
    # validate_image_file accepts only the keys of CONTENT_TYPE_MAP
    return _ImageFile(
        name=path.name,
        content=path.read_bytes(),
        content_type=CONTENT_TYPE_MAP[path.suffix.lower()],
    )


async def upload_eyecatch_image(
    session: Session,
    file_path: str,
    note_id: str,
) -> Image:
    """Upload an eyecatch (header) image to note.com.

    Validates and reads the file before any request.
    Uses multipart/form-data for the upload.

    Args:
        session: Authenticated session
        file_path: Path to the image file
        note_id: The note ID to associate the image with (numeric or key format)

    Returns:
        Image object with upload result

    Raises:
        NoteAPIError: If validation fails or API request fails
        OSError: If the file cannot be read
    """
    image_file = _read_image_file(file_path)

    # Resolve note ID to numeric format (API requirement)
    numeric_note_id = await resolve_numeric_id(session, note_id)

    files = {"file": (image_file.name, image_file.content, image_file.content_type)}
    # note_id is required by the API (must be numeric)
    data = {"note_id": numeric_note_id}

    async with NoteAPIClient(session) as client:
        response = await client.post(EYECATCH_UPLOAD_ENDPOINT, files=files, data=data)

    # The eyecatch endpoint returns only 'url'; note.com errors such as a wrong
    # aspect ratio come back with HTTP 200 and are raised by parse_response (#271)
    uploaded = parse_response(EyecatchUploadResponse, response, "アイキャッチ画像のアップロード").data

    return Image(
        key=uploaded.key,
        url=uploaded.url,
        original_path=file_path,
        size_bytes=len(image_file.content),
        uploaded_at=int(time.time()),
        image_type=ImageType.EYECATCH,
    )


async def upload_body_image(
    session: Session,
    file_path: str,
) -> Image:
    """Upload a body (inline) image to note.com.

    Uses the presigned_post flow to upload directly to S3.
    This does NOT update the eyecatch image (unlike the eyecatch endpoint).
    The returned URL can be embedded in article body using Markdown syntax:
    ![alt text](returned_url)

    Args:
        session: Authenticated session
        file_path: Path to the image file

    Returns:
        Image object with upload result

    Raises:
        NoteAPIError: If validation fails or API request fails
        OSError: If the file cannot be read
    """
    import httpx2

    image_file = _read_image_file(file_path)

    # Step 1: Get presigned POST URL from note.com
    async with NoteAPIClient(session) as client:
        response = await client.post(
            "/v3/images/upload/presigned_post",
            data={"filename": image_file.name},
        )

    # PresignedPostResponse checks the required S3 fields and keeps every field in order
    presigned = parse_response(PresignedPostResponse, response, "画像のアップロード先の取得").data
    s3_url = presigned.action
    image_url = presigned.url
    post_fields = presigned.post

    # Step 2: Upload file directly to S3
    # Forward every presigned field as received: the signed policy may require
    # fields beyond the fixed set (e.g. x-amz-security-token for STS credentials).
    # A hardcoded field list caused 403 when such a field was omitted (Issue #267).
    files_data: dict[str, tuple[None, str] | tuple[str, bytes, str]] = {
        field_name: (None, field_value) for field_name, field_value in post_fields.items()
    }

    # Add file last (S3 requirement)
    files_data["file"] = (image_file.name, image_file.content, image_file.content_type)

    async with httpx2.AsyncClient(timeout=httpx2.Timeout(DEFAULT_TIMEOUT)) as http_client:
        s3_response = await http_client.post(s3_url, files=files_data)

        if not s3_response.is_success:
            raise NoteAPIError(
                code=ErrorCode.API_ERROR,
                message=f"Failed to upload image to S3: {s3_response.status_code}",
                details={"status": s3_response.status_code, "response": s3_response.text},
            )

    # key is one of REQUIRED_PRESIGNED_FIELDS, checked by PresignedPostResponse
    return Image(
        key=post_fields["key"],
        url=image_url,
        original_path=file_path,
        size_bytes=len(image_file.content),
        uploaded_at=int(time.time()),
        image_type=ImageType.BODY,
    )


async def insert_image_via_api(
    session: Session,
    article_id: str,
    file_path: str,
    caption: str | None = None,
) -> dict[str, Any]:
    """Insert an image into an article via API.

    Fully API-based implementation without Playwright dependency.
    This is faster and more reliable than browser-based insertion.

    Flow:
    1. Validate image file
    2. Get article with raw HTML body
    3. Upload image to S3 via API
    4. Generate figure HTML
    5. Append to existing body
    6. Update article via draft_save API

    Args:
        session: Authenticated session
        article_id: Article key (e.g., "n1234567890ab").
            Note: Key format is required due to note.com API limitations.
            The /v3/notes/ endpoint does not support numeric IDs.
            Use the article key returned from create_draft() or list_articles().
        file_path: Path to the image file to insert
        caption: Optional caption for the image

    Returns:
        Dictionary with the following keys:
        - success: Always True on success (raises on failure)
        - article_id: Numeric article ID
        - article_key: Article key (e.g., "n1234567890ab")
        - file_path: Path to the uploaded file
        - image_url: URL of the uploaded image on note.com CDN
        - caption: Caption text (if provided)

    Raises:
        NoteAPIError: INVALID_INPUT for an invalid file or article_id, before
            any request; the errors of reading the article and uploading, with
            the body unchanged. A failure to save the body after the upload is
            raised with the article key in details["article_key"], and the line
            that puts the image in the body in the message. Nothing is tried again.
        httpx2.HTTPError: If reading the article or uploading fails in transfer
        OSError: If the file cannot be read
    """
    # Step 1: Validate file (existence, extension, and size)
    validate_image_file(file_path)

    # Step 2: Validate article_id format before any request
    # Issue #147: /v3/notes/ endpoint does not support numeric IDs
    require_article_key(article_id)

    # Step 3: Get article with raw HTML body
    article = await get_article_raw_html(session, article_id)

    article_key = article.key
    numeric_id = article.id
    logger.debug(f"Article validated: key={article_key}, numeric_id={numeric_id}")

    # Step 3: Upload image via API
    image = await upload_body_image(session, file_path)
    logger.info(f"Image uploaded via API: {image.url[:50]}...")

    # Step 4: Generate image HTML in note.com format
    image_html = generate_image_html(
        image_url=image.url,
        caption=caption or "",
    )
    logger.debug(f"Generated image HTML: {image_html[:100]}...")

    # Step 5: Append image to existing body
    new_body_html = append_image_to_body(article.body or "", image_html)
    logger.debug(f"New body length: {len(new_body_html)} chars")

    # Step 6: Update article via API (draft_save)
    try:
        await update_article_raw_html(
            session=session,
            article_id=numeric_id,
            title=article.title,
            html_body=new_body_html,
        )
    except Exception as e:
        # Any failure must tell how to use the uploaded image
        note = unsaved_upload_note(
            article_key,
            image_html,
            uploaded="画像",
            added="画像",
            again="挿入し直すと、画像が 2 つ入る可能性があります",
        )
        raise with_article_key(e, article_key, note) from e
    logger.info("Article updated via API")

    return {
        "success": True,
        "article_id": numeric_id,
        "article_key": article_key,
        "file_path": file_path,
        "image_url": image.url,
        "caption": caption,
    }
