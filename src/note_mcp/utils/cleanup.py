"""Closing resources so that a close failure neither hides an earlier error nor leaves others open."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence

logger = logging.getLogger(__name__)

CloseStep = tuple[str, Callable[[], Awaitable[None]]]
"""A description such as "Closing the browser" and the coroutine function that does it."""


def _note_failure(error: BaseException, description: str, failure: Exception) -> None:
    """Attach a close failure to error as a note.

    The caller logs failure with logger.exception in its except block, where ruff's
    BLE001 sees that the caught exception is not swallowed.

    Args:
        error: The exception that is raised instead of failure.
        description: What failed, such as "Closing the browser".
        failure: The close failure.
    """
    error.add_note(f"{description} also failed: {type(failure).__name__}: {failure}")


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
            _note_failure(noted_on, description, close_error)
    if first_failure is not None:
        raise first_failure


def close_noting_failure(description: str, close: Callable[[], None], error: BaseException) -> None:
    """Run a synchronous close after error was raised, keeping error as the exception to raise.

    Args:
        description: What close does, such as "Stopping mitmdump".
        close: The function that closes the resource.
        error: The exception the caller is about to re-raise. A close failure is
            attached to it as a note and logged instead of being raised.
    """
    try:
        close()
    except Exception as close_error:
        # Not raised in place of error: the caller needs why its operation failed
        logger.exception("%s failed", description)
        _note_failure(error, description, close_error)
