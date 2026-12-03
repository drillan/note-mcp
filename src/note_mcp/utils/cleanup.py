"""Closing resources so that a close failure neither hides an earlier error nor leaves others open."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

import anyio

logger = logging.getLogger(__name__)

# Limit of one close step, since the caller's cancellation no longer ends it. Twice the longest wait
# a step is known to have: stopping mitmdump waits 5 seconds for the process to end (investigator/core.py)
CLOSE_STEP_TIMEOUT_SEC = 10.0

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


async def _run_close_step(description: str, close: Callable[[], Awaitable[None]]) -> None:
    """Run a close step shielded from the cancellation of the caller's scope.

    In a cancelled anyio scope, which is how an MCP request is cancelled, every await raises, so
    an unshielded step would stop at its first one and leave the resource open.

    A step that itself calls close_all is not cut by its own limit while one of its steps runs,
    because that step is shielded too: the limits of the innermost steps apply.

    Raises:
        TimeoutError: If the step does not finish within CLOSE_STEP_TIMEOUT_SEC
    """
    with anyio.move_on_after(CLOSE_STEP_TIMEOUT_SEC, shield=True) as limit:
        await close()
    if limit.cancelled_caught:
        raise TimeoutError(f"{description} did not finish within {CLOSE_STEP_TIMEOUT_SEC} seconds")


async def close_all(steps: Sequence[CloseStep], error: BaseException | None = None) -> None:
    """Run every close step in order, even when an earlier one fails or the caller is cancelled.

    Each step has CLOSE_STEP_TIMEOUT_SEC; one that takes longer is cut and counts as failed.

    The cancellation of an anyio scope does not reach the steps and is kept for the caller's next
    await. One that does reach a step (asyncio's Task.cancel) cuts that step only and is raised
    after the remaining ones.

    Args:
        steps: The close steps, each a description and a coroutine function.
        error: The exception the caller is about to re-raise, if any. Every close
            failure is then attached to it as a note instead of being raised.

    Raises:
        Exception: The first failure, when error is None; later failures are
            attached to it as notes.
        asyncio.CancelledError: If the task was cancelled during a step, with the failures in its
            notes. Not raised when error is itself no Exception, since the caller's raise then
            ends the task as well.
    """
    first_failure: tuple[str, Exception] | None = None
    cancelled: asyncio.CancelledError | None = None
    for description, close in steps:
        try:
            await _run_close_step(description, close)
        except asyncio.CancelledError as step_cancelled:
            # Not raised here: the remaining steps must still run
            logger.warning("%s was cancelled", description)
            if cancelled is None:
                cancelled = step_cancelled
        except Exception as close_error:
            # Not raised here: the remaining steps must still run
            noted_on = error or cancelled or (first_failure[1] if first_failure is not None else None)
            if noted_on is None:
                first_failure = (description, close_error)
                continue
            # Not raised in place of noted_on: it happened first, so the failure is attached to it
            logger.exception("%s failed", description)
            _note_failure(noted_on, description, close_error)
    if cancelled is not None and (error is None or isinstance(error, Exception)):
        if first_failure is not None:
            description, failure = first_failure
            logger.error("%s failed", description, exc_info=failure)
            _note_failure(cancelled, description, failure)
        raise cancelled
    if first_failure is not None:
        raise first_failure[1]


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
