"""Attaching a file to an article for readers to download (Issue #462)."""

from __future__ import annotations

import html
import uuid
from pathlib import Path
from typing import NamedTuple

from note_mcp.api.articles import get_article_raw_html, update_article_raw_html
from note_mcp.api.client import NoteAPIClient
from note_mcp.api.responses import AttachmentUpload, AttachmentUploadResponse, parse_response
from note_mcp.models import ErrorCode, NoteAPIError, Session, with_article_key
from note_mcp.utils.html_to_markdown import html_to_markdown

ATTACHMENT_UPLOAD_ENDPOINT = "/v2/attachments/upload"

# 50MB per file, from note.com's help as quoted in Issue #148. note.com's own
# answer to a larger file is not recorded, nor is whether it counts 1MB as
# 1000 * 1000 bytes; the larger reading is used, so no file it takes is refused here.
MAX_ATTACHMENT_SIZE: int = 50 * 1024 * 1024

_OP_UPLOAD = "ファイルのアップロード"
# The type of the three recorded uploads. The editor's JavaScript also names
# "note-slide", which it handles differently.
_ATTACHMENT_TYPE = "attachment"


class InsertedAttachment(NamedTuple):
    """The article and the file as note.com returned them, the file name as plain text."""

    article_id: str
    article_key: str
    filename: str
    size: str


def validate_attachment_file(file_path: str) -> None:
    """Validate a file before it is uploaded as an attachment.

    The extension is not checked: no limit of note.com on it is recorded.

    Args:
        file_path: Path to the file

    Raises:
        NoteAPIError: INVALID_INPUT if there is no such file, or it is empty or too large
    """
    path = Path(file_path)
    if not path.is_file():
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"ファイルが見つかりません: {file_path}",
            details={"file_path": file_path},
        )
    size = path.stat().st_size
    if size == 0:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"空のファイルは添付できません: {file_path}",
            details={"file_path": file_path},
        )
    if size > MAX_ATTACHMENT_SIZE:
        raise NoteAPIError(
            code=ErrorCode.INVALID_INPUT,
            message=f"ファイルが上限（{MAX_ATTACHMENT_SIZE} バイト）を超えています（{size} バイト）: {file_path}",
            details={"file_path": file_path, "size": size, "max_size": MAX_ATTACHMENT_SIZE},
        )


async def _upload(session: Session, article_key: str, file_path: str) -> AttachmentUpload:
    """Send the file with POST /v2/attachments/upload."""
    path = Path(file_path)
    # No Content-Type is given: httpx2 guesses it from the name
    files = {"file": (path.name, path.read_bytes())}
    data = {"file_name": path.name, "note_key": article_key}
    async with NoteAPIClient(session) as client:
        response = await client.post(ATTACHMENT_UPLOAD_ENDPOINT, files=files, data=data)
    uploaded = parse_response(AttachmentUploadResponse, response, _OP_UPLOAD).data
    if uploaded.type != _ATTACHMENT_TYPE:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=(
                f"アップロードしたファイルの種類が {uploaded.type} でした（{_ATTACHMENT_TYPE} だけに対応しています）。"
                f"記事（{article_key}）の本文は変えていません。"
            ),
            details={"article_key": article_key, "type": uploaded.type, "response": response},
        )
    return uploaded


def _attachment_figure(uploaded: AttachmentUpload) -> str:
    """The figure note.com's editor saves for an attachment."""
    element_id = str(uuid.uuid4())
    return (
        f'<figure name="{element_id}" id="{element_id}" embedded-service="{_ATTACHMENT_TYPE}" '
        f'embedded-content-key="{html.escape(uploaded.embedded_content_key)}">{uploaded.html_for_embed}</figure>'
    )


def _unsaved_attachment_note(article_key: str, figure: str) -> str:
    """Tell how to put the uploaded file in the body without uploading it again.

    Whether the body was saved is not claimed: a save that timed out may have succeeded.
    """
    return (
        f"ファイルはアップロード済みですが、記事（{article_key}）の本文に添付を保存できていない可能性があります。"
        f"note_get_article(article_id={article_key!r}) で本文を確認し、次の行が無ければ、"
        "前後に空行を置いて本文に足し、note_update_article で保存してください"
        "（アップロードし直すと、1 日の回数をもう 1 回使います）。\n"
        f"{html_to_markdown(figure)}"
    )


async def insert_attachment(session: Session, article_id: str, file_path: str) -> InsertedAttachment:
    """Upload a file and append it to the end of an article's draft body.

    Neither the upload nor the save is tried again: each upload uses one of
    the day's uploads.

    Args:
        session: Authenticated session
        article_id: Article key (e.g., "n1234567890ab"). Numeric IDs are not
            accepted by GET /v3/notes (Issue #154).
        file_path: Path to the file to attach

    Returns:
        The article's ID and key, and the file's name and size

    Raises:
        NoteAPIError: INVALID_INPUT for an invalid file or article_id, before
            any request; the errors of reading the article and uploading, with
            the body unchanged. A failure to save the body after the upload is
            raised with the article key in details["article_key"], and the line
            that puts the attachment in the body in the message.
        httpx2.HTTPError: If reading the article or uploading fails in transfer
        OSError: If the file cannot be read
    """
    validate_attachment_file(file_path)
    # Checks the format of article_id before the request
    article = await get_article_raw_html(session, article_id)
    uploaded = await _upload(session, article.key, file_path)
    figure = _attachment_figure(uploaded)
    try:
        await update_article_raw_html(session, article.id, article.title, article.body + figure)
    except Exception as e:
        # Any failure must tell how to use the uploaded file
        raise with_article_key(e, article.key, _unsaved_attachment_note(article.key, figure)) from e
    return InsertedAttachment(
        article_id=article.id,
        article_key=article.key,
        # note.com returns HTML text: "a&b <x>" came back as "a&amp;b &lt;x&gt;" (dev account, 2026-12-02)
        filename=html.unescape(uploaded.filename),
        size=uploaded.size,
    )
