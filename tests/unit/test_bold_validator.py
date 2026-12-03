"""validate_bold of the two validators the e2e tests use on note.com's preview (Issue #504).

No browser is started: the page is a stand-in that answers tag-name selectors from fixed HTML.
"""

from __future__ import annotations

from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock

import pytest
from bs4 import BeautifulSoup

from tests.e2e.helpers.html_validator import HtmlValidator
from tests.e2e.helpers.validation import PreviewValidator

type _MakeValidator = Callable[[str], HtmlValidator | PreviewValidator]

_TEXT = "太字テキスト"


def _html_validator(html: str) -> HtmlValidator:
    return HtmlValidator(html)


def _preview_validator(html: str) -> PreviewValidator:
    soup = BeautifulSoup(html, "html.parser")

    def locator(tag: str) -> MagicMock:
        def with_text(*, has_text: str) -> MagicMock:
            texts = [element.get_text() for element in soup.find_all(tag) if has_text in element.get_text()]
            found = MagicMock()
            found.count = AsyncMock(return_value=len(texts))
            found.first.inner_text = AsyncMock(side_effect=texts)
            return found

        return MagicMock(filter=with_text)

    page = MagicMock()
    page.locator = locator
    return PreviewValidator(page)


@pytest.mark.parametrize("make_validator", [_html_validator, _preview_validator])
class TestValidateBold:
    async def test_strong_succeeds(self, make_validator: _MakeValidator) -> None:
        result = await make_validator(f"<p>前 <strong>{_TEXT}</strong> 後</p>").validate_bold(_TEXT)

        assert result.success, result.message
        assert result.actual == _TEXT

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(f"<p>前 <b>{_TEXT}</b> 後</p>", id="b"),
            pytest.param(f"<p>前 {_TEXT} 後</p>", id="plain"),
            pytest.param(f"<p><strong>別の太字</strong> <b>{_TEXT}</b></p>", id="strong-with-other-text"),
        ],
    )
    async def test_text_outside_strong_fails(self, make_validator: _MakeValidator, body: str) -> None:
        result = await make_validator(body).validate_bold(_TEXT)

        assert not result.success
        assert result.actual is None
        assert result.expected == f"<strong> containing '{_TEXT}'"
