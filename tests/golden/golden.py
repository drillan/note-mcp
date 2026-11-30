"""Loading and recording of golden cases (input/expected-output pairs).

Each conversion has a directory under tests/golden/cases/ holding
"<case>.<input suffix>" and "<case>.<expected suffix>". The expected file is
the output recorded from the implementation and checked by eye; a test fails
when an input has no expected file, so a new case cannot pass unreviewed.

To record the expected file of a new case (then read it before committing):

    uv run python -m tests.golden.golden record markdown_to_html
"""

from __future__ import annotations

import json
import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from unittest.mock import patch

from note_mcp.utils.file_parser import _detect_local_images, replace_local_image_path
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

CASES_DIR = Path(__file__).parent / "cases"
# Element IDs and placeholder embed keys come from uuid.uuid4(); numbering
# them makes the output reproducible. The number is in the first group too,
# because embed keys use the first 13 hex digits.
_UUID_TEMPLATE = "{0:08x}-0000-4000-8000-{0:012x}"
# Stands in for the uploaded image URL in local_images cases
_UPLOADED_TEMPLATE = "uploaded-{}.png"


@contextmanager
def deterministic_uuids() -> Iterator[None]:
    """Make uuid.uuid4() return 1, 2, 3... (element IDs and embed keys) instead of random values."""
    numbers = count(1)
    with patch("uuid.uuid4", side_effect=lambda: uuid.UUID(_UUID_TEMPLATE.format(next(numbers)))):
        yield


def convert_markdown(markdown: str) -> str:
    with deterministic_uuids():
        return markdown_to_html(markdown)


def detect_and_replace_local_images(markdown: str) -> str:
    """Detected local images and the body after replacing each path, as JSON."""
    images = _detect_local_images(markdown, Path("/article"))
    body = markdown
    for number, image in enumerate(images, start=1):
        body = replace_local_image_path(body, image.markdown_path, _UPLOADED_TEMPLATE.format(number))
    result = {
        "images": [{"alt": image.alt_text, "path": image.markdown_path} for image in images],
        "replaced_body": body,
    }
    return json.dumps(result, ensure_ascii=False, indent=2) + "\n"


@dataclass(frozen=True)
class Conversion:
    input_suffix: str
    expected_suffix: str
    convert: Callable[[str], str]


CONVERSIONS: dict[str, Conversion] = {
    "markdown_to_html": Conversion(".md", ".html", convert_markdown),
    "html_to_markdown": Conversion(".html", ".md", html_to_markdown),
    "local_images": Conversion(".md", ".json", detect_and_replace_local_images),
}


@dataclass(frozen=True)
class GoldenCase:
    name: str
    input_path: Path
    expected_path: Path


def cases(conversion: str) -> list[GoldenCase]:
    """All cases of a conversion, sorted by name."""
    spec = CONVERSIONS[conversion]
    directory = CASES_DIR / conversion
    return [
        GoldenCase(path.stem, path, path.with_suffix(spec.expected_suffix))
        for path in sorted(directory.glob(f"*{spec.input_suffix}"))
    ]


def run(conversion: str, case: GoldenCase) -> str:
    return CONVERSIONS[conversion].convert(case.input_path.read_text(encoding="utf-8"))


def record(conversion: str) -> list[Path]:
    """Write the expected file of every case that has none. Existing files are kept."""
    written = []
    for case in cases(conversion):
        if case.expected_path.exists():
            continue
        case.expected_path.write_text(run(conversion, case), encoding="utf-8")
        written.append(case.expected_path)
    return written


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "record" or sys.argv[2] not in CONVERSIONS:
        raise SystemExit(f"usage: python -m tests.golden.golden record {{{','.join(CONVERSIONS)}}}")
    for path in record(sys.argv[2]):
        print(path)
