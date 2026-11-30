"""API module for note-mcp.

Provides HTTP client and API operations for note.com.
"""

from note_mcp.api.articles import create_draft, update_article
from note_mcp.api.client import NoteAPIClient
from note_mcp.api.deletion import delete_all_drafts, delete_draft
from note_mcp.api.images import upload_body_image, upload_eyecatch_image
from note_mcp.api.listing import list_articles
from note_mcp.api.publishing import publish_article

__all__ = [
    "NoteAPIClient",
    "create_draft",
    "delete_all_drafts",
    "delete_draft",
    "list_articles",
    "publish_article",
    "update_article",
    "upload_body_image",
    "upload_eyecatch_image",
]
