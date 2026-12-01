"""Closing several resources so that one failure does not leave the others open."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence

logger = logging.getLogger(__name__)

CloseStep = tuple[str, Callable[[], Awaitable[None]]]
"""A description such as "Closing the browser" and the coroutine function that does it."""


async def close_all(steps: Sequence[CloseStep], error: BaseException | None = None) -> None:
    """Run every close step in order, even when an earlier one fails.

    Args:
        steps: The close steps, each a description and a coroutine function.
        error: The exception the caller is about to re-raise, if any. Every close
            failure is then attached to it as a note instead of being raised.

    Raises:
        Exception: The first failure, when error is None; later failures are
            attached to it as notes.
    """
    first_failure: Exception | None = None
    for description, close in steps:
        try:
            await close()
        except Exception as close_error:
            # Not raised here: the remaining steps must still run
            noted_on = error if error is not None else first_failure
            if noted_on is None:
                first_failure = close_error
                continue
            # Not raised in place of noted_on: it happened first, so the failure is attached to it
            logger.exception("%s failed", description)
            noted_on.add_note(f"{description} also failed: {type(close_error).__name__}: {close_error}")
    if first_failure is not None:
        raise first_failure
