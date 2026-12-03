"""PreviewValidator.validate_toc, which the e2e tests use on note.com's preview page (Issue #486).

No browser is started: the page is a stand-in that returns fixed HTML.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.e2e.helpers.validation import PreviewValidator

_SKIP_LINK = '<a href="#main">メインコンテンツへスキップ</a>'
_ARTICLE = '<h2 id="a">見出し1</h2><p>本文</p><h3 id="b">見出し 2</h3>'
_TOC = '<ol><li><a href="#a">見出し1</a></li><li><a href="#b"><span>見出し</span>\n 2</a></li></ol>'
_HEADINGS = ["見出し1", "見出し 2"]


def _validator(*contents: str) -> PreviewValidator:
    """A validator of a page that shows each of the contents in turn, then the last one."""
    remaining = list(contents)

    async def content() -> str:
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    page = MagicMock()
    page.locator.return_value.first.wait_for = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.content = content
    return PreviewValidator(page)


@pytest.mark.asyncio
class TestValidateToc:
    async def test_links_to_every_heading_succeed(self) -> None:
        result = await _validator(_SKIP_LINK + _TOC + _ARTICLE).validate_toc(_HEADINGS, timeout_ms=0)

        assert result.success, result.message

    async def test_toc_shown_later_is_waited_for(self) -> None:
        page = _validator(_SKIP_LINK + _ARTICLE, _SKIP_LINK + _TOC + _ARTICLE)

        result = await page.validate_toc(_HEADINGS, timeout_ms=5000)

        assert result.success, result.message

    @pytest.mark.parametrize(
        "toc",
        [
            pytest.param("", id="none"),
            pytest.param("<table-of-contents></table-of-contents>", id="empty-element"),
            pytest.param('<a href="#a">見出し1</a>', id="heading-missing"),
            pytest.param('<a href="#b">見出し 2</a><a href="#a">見出し1</a>', id="other-order"),
            pytest.param("<p>見出し1</p><p>見出し 2</p>", id="text-without-links"),
        ],
    )
    async def test_toc_without_the_headings_fails(self, toc: str) -> None:
        result = await _validator(_SKIP_LINK + toc + _ARTICLE).validate_toc(_HEADINGS, timeout_ms=0)

        assert not result.success

    async def test_links_inside_the_headings_are_not_the_toc(self) -> None:
        article = '<h2><a href="#a">見出し1</a></h2><h3><a href="#b">見出し 2</a></h3>'

        result = await _validator(_SKIP_LINK + article).validate_toc(_HEADINGS, timeout_ms=0)

        assert not result.success

    async def test_no_expected_heading_is_an_error(self) -> None:
        """An empty list would match a page without a table of contents."""
        with pytest.raises(ValueError, match="headings"):
            await _validator(_SKIP_LINK).validate_toc([], timeout_ms=0)
