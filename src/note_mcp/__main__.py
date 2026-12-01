"""Entry point for note-mcp MCP server.

Run with: uv run python -m note_mcp
Or via fastmcp: uv run fastmcp run note_mcp.server:mcp

Investigator mode (stdio):
    uv run python -m note_mcp --investigator
    Or set INVESTIGATOR_MODE=1 environment variable

Investigator mode (HTTP for remote access):
    uv run python -m note_mcp --investigator --http --port 9000
    This exposes MCP tools via HTTP transport for Claude Code on host.

Run through main(), SIGTERM closes the browser and the capture session before
the process ends by SIGTERM (Issue #363); `fastmcp run` does not do this.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
from collections.abc import Awaitable, Callable
from functools import partial

import anyio
from anyio.abc import TaskStatus

from note_mcp.utils.cleanup import CloseStep, close_all

logger = logging.getLogger(__name__)


async def _close_on_sigterm(
    close_steps: Callable[[], list[CloseStep]], *, task_status: TaskStatus[None] = anyio.TASK_STATUS_IGNORED
) -> None:
    """Wait for SIGTERM, run the close steps, then end the process by SIGTERM.

    Not cancelling the server instead: with stdio, the cancellation waits for
    the thread reading stdin, so the lifespan's close would not run until the
    client closes stdin. Under HTTP, uvicorn re-raises SIGTERM with the default
    handler after it stops, which ends the process before the lifespan's close.

    Args:
        close_steps: Returns the steps to run, the same ones the lifespan runs.
        task_status: Reports when the SIGTERM handler is installed.
    """
    with anyio.open_signal_receiver(signal.SIGTERM) as signals:
        task_status.started()
        async for _ in signals:
            break
    # Leaving the receiver restores the default handler, so a second SIGTERM
    # ends the process even when a close step hangs
    try:
        await close_all(close_steps())
    except Exception:
        # Not raised: the process ends by SIGTERM below either way, and raising
        # would wait for the server, which may not stop while stdin is open
        logger.exception("Closing the resources on SIGTERM failed")
    signal.raise_signal(signal.SIGTERM)


async def _serve(run_server: Callable[[], Awaitable[None]], close_steps: Callable[[], list[CloseStep]]) -> None:
    """Run the server, closing the resources if SIGTERM arrives first.

    Args:
        run_server: Runs the server until it stops.
        close_steps: The steps the server's lifespan runs when it stops.
    """
    if sys.platform == "win32":
        # Not handled on Windows: another process ends this one with
        # TerminateProcess, which no handler can catch
        await run_server()
        return
    async with anyio.create_task_group() as tg:
        await tg.start(_close_on_sigterm, close_steps)
        await run_server()
        tg.cancel_scope.cancel()


def main() -> None:
    """Run the MCP server."""
    parser = argparse.ArgumentParser(description="note-mcp MCP server")
    parser.add_argument(
        "--investigator",
        action="store_true",
        help="Enable investigator mode for API investigation",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="Use HTTP transport instead of stdio (for remote access)",
    )
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Host to bind HTTP server (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=9000,
        help="Port for HTTP transport (default: 9000)",
    )
    args = parser.parse_args()

    if args.investigator:
        os.environ["INVESTIGATOR_MODE"] = "1"

    # Import server after setting environment variable
    from note_mcp.server import exit_close_steps, mcp

    run_server: Callable[[], Awaitable[None]]
    if args.http:
        # stateless_http=True to avoid session ID management issues
        # when the server is restarted (e.g., container restart).
        # Application-level session state (CaptureSessionManager) is
        # independent of HTTP transport session management.
        run_server = partial(mcp.run_async, transport="http", host=args.host, port=args.port, stateless_http=True)
    else:
        run_server = mcp.run_async
    anyio.run(_serve, run_server, exit_close_steps)


if __name__ == "__main__":
    main()
