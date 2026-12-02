"""Patch NoteAPIClient in every API module at once.

One operation can use the client from several modules (deleting a draft
fetches it in note_ids and deletes it in deletion), so tests replace the
client everywhere with the same mock class.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from unittest.mock import MagicMock, patch

_MODULES_USING_CLIENT = (
    "note_mcp.api.articles",
    "note_mcp.api.attachments",
    "note_mcp.api.deletion",
    "note_mcp.api.embeds",
    "note_mcp.api.images",
    "note_mcp.api.listing",
    "note_mcp.api.note_ids",
    "note_mcp.api.preview",
    "note_mcp.api.publishing",
)


@contextmanager
def patch_api_client() -> Iterator[MagicMock]:
    """Replace NoteAPIClient in all API modules with one MagicMock class."""
    mock_class = MagicMock()
    with ExitStack() as stack:
        for module in _MODULES_USING_CLIENT:
            stack.enter_context(patch(f"{module}.NoteAPIClient", mock_class))
        yield mock_class
