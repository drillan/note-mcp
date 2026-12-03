"""E2E test for note_insert_attachment (Issue #462).

One run uploads one file, which uses one of the account's uploads of the day
(10 for a free account, according to note.com's help), so there is one test only.

Run with NOTE_MCP_E2E_DEV_USER set:
    scripts/run_e2e_dev.sh <dev data dir> -v -k test_insert_attachment
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from note_mcp.api.articles import get_article
from note_mcp.server import note_create_draft, note_get_article, note_insert_attachment, note_update_article
from tests.e2e.helpers import delete_draft_with_retry, extract_article_key, get_article_html
from tests.e2e.helpers.titles import e2e_title

if TYPE_CHECKING:
    from pathlib import Path

    from note_mcp.models import Session

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_auth,
    pytest.mark.asyncio,
]

_FIGURE_PATTERN = re.compile(r'<figure[^>]*\sembedded-service="attachment"[^>]*>')
_KEY_PATTERN = re.compile(r'\sembedded-content-key="([^"]+)"')


def _attachment_keys(html: str) -> list[str]:
    keys: list[str] = []
    for tag in _FIGURE_PATTERN.findall(html):
        match = _KEY_PATTERN.search(tag)
        assert match is not None, tag
        keys.append(match.group(1))
    return keys


async def test_insert_attachment_survives_saving_the_markdown_back(real_session: Session, tmp_path: Path) -> None:
    """The attachment is in the saved body, also after note_get_article's Markdown is saved back."""
    path = tmp_path / "memo.txt"
    path.write_text("memo\n", encoding="utf-8")
    title = e2e_title("Attachment")
    created = await note_create_draft(title=title, body="添付の前の段落")
    article_key = extract_article_key(created)

    try:
        result = await note_insert_attachment(file_path=str(path), article_id=article_key)
        assert result.startswith("ファイルを添付しました。"), result

        keys = _attachment_keys(await get_article_html(article_key))
        assert len(keys) == 1

        shown = await note_get_article(article_key)
        line = re.search(r'^<figure embedded-service="attachment".*</figure>$', shown, re.MULTILINE)
        assert line is not None, shown
        assert keys[0] in line.group()
        assert ">memo.txt</a>" in line.group()

        # The body without the other lines of the tool's output
        body = (await get_article(real_session, article_key)).body
        assert line.group() in body
        updated = await note_update_article(article_id=article_key, title=title, body=body)
        assert updated.startswith("記事を更新しました。"), updated

        assert _attachment_keys(await get_article_html(article_key)) == keys
        assert (await get_article(real_session, article_key)).body == body
    finally:
        await delete_draft_with_retry(real_session, article_key)
