"""Every draft e2e creates is titled from one prefix (Issue #317)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from tests.e2e.helpers.titles import E2E_TEST_PREFIX, e2e_title

FIXED_TIME = 1700000000.75


class TestE2eTitle:
    def test_title_is_prefix_seconds_and_label(self) -> None:
        with patch("tests.e2e.helpers.titles.time.time", return_value=FIXED_TIME):
            assert e2e_title("Cleanup Test") == "[E2E-TEST-1700000000] Cleanup Test"

    def test_title_starts_with_prefix(self) -> None:
        assert e2e_title("Draft Fixture").startswith(E2E_TEST_PREFIX)

    def test_empty_label_raises(self) -> None:
        with pytest.raises(ValueError, match="label"):
            e2e_title("")
