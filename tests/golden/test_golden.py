"""Golden tests: each conversion rule keeps producing its recorded output (FR-019, SC-008)."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from tests.golden.golden import CONVERSIONS, GoldenCase, cases, convert_markdown, run

# Boundary inputs behind the 2026-11-30 fixes (spec SC-008): they must stay covered
_REQUIRED_CASES = {
    "markdown_to_html": {"loose_list", "image_caption", "image_path_with_space", "list_item_code_block"},
    "html_to_markdown": {"list_then_embed"},
    "local_images": {"caption_and_space"},
}

_ALL_CASES = [
    pytest.param(conversion, case, id=f"{conversion}/{case.name}")
    for conversion in CONVERSIONS
    for case in cases(conversion)
]


@pytest.mark.parametrize(("conversion", "case"), _ALL_CASES)
def test_output_matches_recorded(conversion: str, case: GoldenCase) -> None:
    assert case.expected_path.exists(), (
        f"{case.expected_path} がありません。"
        f"`uv run python -m tests.golden.golden record {conversion}` で記録し、中身を確認してください"
    )
    assert run(conversion, case) == case.expected_path.read_text(encoding="utf-8")


def _without_ids(html: str) -> str:
    """The HTML without element IDs and placeholder embed keys, which differ on each conversion."""
    return re.sub(r'\s(?:name|id|embedded-content-key)="[^"]*"', "", html)


def _saved(html: str) -> str:
    """The HTML as note_draft.body keeps it."""
    return html


def _displayed(html: str) -> str:
    """The differences of data.body: no IDs on <code>, no self-closing tags, no editing attributes on images."""
    html = re.sub(r"<code\s[^>]*>", "<code>", html)
    return re.sub(r'\s(?:contenteditable|draggable)="false"(?=[^<]*><figcaption)', "", html).replace(" />", ">")


@pytest.mark.parametrize("stored", [_saved, _displayed])
@pytest.mark.parametrize("case", [pytest.param(case, id=case.name) for case in cases("markdown_to_html")])
def test_html_comes_back(case: GoldenCase, stored: Callable[[str], str]) -> None:
    """An article got as Markdown and saved again has the same HTML (Issue #467)."""
    html = case.expected_path.read_text(encoding="utf-8")

    saved_again = _without_ids(convert_markdown(html_to_markdown(stored(html))))

    assert saved_again == _without_ids(html)


@pytest.mark.parametrize("conversion", list(CONVERSIONS))
def test_every_conversion_has_cases(conversion: str) -> None:
    assert cases(conversion)


@pytest.mark.parametrize(("conversion", "names"), list(_REQUIRED_CASES.items()))
def test_boundary_inputs_are_covered(conversion: str, names: set[str]) -> None:
    assert names <= {case.name for case in cases(conversion)}
