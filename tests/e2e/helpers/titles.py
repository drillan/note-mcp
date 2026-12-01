"""Titles of the drafts e2e creates.

Every draft e2e creates is titled by e2e_title, so the prefix tells all of
them apart on the dev account (Issue #317). The ast-grep rule
no-literal-e2e-title forbids writing the prefix anywhere else in tests/e2e.
"""

from __future__ import annotations

import time

E2E_TEST_PREFIX = "[E2E-TEST-"


def e2e_title(label: str) -> str:
    """Build the title of a draft created by e2e.

    Args:
        label: What the draft is for, e.g. "Cleanup Test".

    Returns:
        ``[E2E-TEST-{unix seconds}] {label}``.

    Raises:
        ValueError: If label is empty.
    """
    if not label:
        raise ValueError("label must not be empty: name what the e2e draft is for")
    return f"{E2E_TEST_PREFIX}{int(time.time())}] {label}"
