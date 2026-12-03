"""Starting and stopping the proxy leaves the event loop free (Issue #477).

ProxyManager's methods are replaced by blocking functions; nothing is started.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from unittest.mock import patch

import anyio
import pytest

from note_mcp.investigator.core import CaptureSession

# Long enough for a free event loop to answer, short enough to fail a blocked one
BLOCK_SEC = 1.0


class Blocking:
    """A blocking call that ends when released, or after BLOCK_SEC."""

    def __init__(self, error: Exception | None = None) -> None:
        self.entered = threading.Event()
        self.released = threading.Event()
        self.was_released = False
        self.finished = False
        self._error = error

    def __call__(self, *_: object) -> None:
        self.entered.set()
        self.was_released = self.released.wait(BLOCK_SEC)
        self.finished = True
        if self._error is not None:
            raise self._error

    async def release_once_entered(self) -> None:
        while not self.entered.is_set():
            await asyncio.sleep(0)
        self.released.set()


@pytest.mark.asyncio
async def test_other_tasks_run_while_the_proxy_starts(tmp_path: Path) -> None:
    session = CaptureSession()
    blocking = Blocking(RuntimeError("enough"))

    with patch.object(session.proxy, "start", blocking):
        results = await asyncio.gather(
            session.start(tmp_path / "c.flow", restore_session=False),
            blocking.release_once_entered(),
            return_exceptions=True,
        )

    assert str(results[0]) == "enough"
    assert blocking.was_released


@pytest.mark.asyncio
async def test_other_tasks_run_while_the_proxy_stops() -> None:
    session = CaptureSession()
    blocking = Blocking()

    with patch.object(session.proxy, "stop", blocking):
        await asyncio.gather(session.close(), blocking.release_once_entered())

    assert blocking.was_released


@pytest.mark.asyncio
async def test_a_cancelled_start_waits_for_the_proxy_start_to_end(tmp_path: Path) -> None:
    # Otherwise the close that follows could run before mitmdump is started, and miss it
    session = CaptureSession()
    failure = RuntimeError("port in use")
    blocking = Blocking(failure)

    with patch.object(session.proxy, "start", blocking):
        task = asyncio.create_task(session.start(tmp_path / "c.flow", restore_session=False))
        while not blocking.entered.is_set():
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        blocking.released.set()
        with pytest.raises(asyncio.CancelledError) as raised:
            await task

    assert blocking.finished
    assert raised.value.__cause__ is failure


@pytest.mark.asyncio
async def test_a_cancel_scope_waits_for_the_proxy_stop_to_end() -> None:
    session = CaptureSession()
    blocking = Blocking()

    with patch.object(session.proxy, "stop", blocking), anyio.CancelScope() as scope:
        async with anyio.create_task_group() as group:
            group.start_soon(session.close)
            while not blocking.entered.is_set():
                await anyio.sleep(0)
            scope.cancel()

    assert blocking.finished
