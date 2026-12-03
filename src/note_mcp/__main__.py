"""Entry point for note-mcp MCP server.

Run with: uv run python -m note_mcp
Or via fastmcp: uv run fastmcp run src/note_mcp/server.py:mcp

Investigator mode (stdio):
    uv run python -m note_mcp --investigator
    Or set INVESTIGATOR_MODE=1 environment variable

HTTP transport (also with --investigator):
    uv run python -m note_mcp --http --port 9000
    Listens on 127.0.0.1 unless --host is given. There is no authentication,
    so anyone who can reach the port can use the tools. The Host and Origin
    headers are always checked (Issue #309); `fastmcp run` does not do this
    by default.

Run through main(), SIGTERM and SIGINT (Ctrl-C) close the browser and the
capture session before the process ends by the same signal (Issue #363, #369);
`fastmcp run` does not do this.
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

DEFAULT_HTTP_HOST = "127.0.0.1"


async def _close_on_signal(
    close_steps: Callable[[], list[CloseStep]], *, task_status: TaskStatus[None] = anyio.TASK_STATUS_IGNORED
) -> None:
    """Wait for SIGTERM or SIGINT, run the close steps, then end the process by that signal.

    Not cancelling the server instead: with stdio, the cancellation waits for
    the thread reading stdin, so the lifespan's close would not run until the
    client closes stdin (asyncio's own SIGINT handling takes this path). Under
    HTTP, uvicorn re-raises SIGTERM with the default handler after it stops,
    which ends the process before the lifespan's close.

    Args:
        close_steps: Returns the steps to run, the same ones the lifespan runs.
        task_status: Reports when the signal handlers are installed.
    """
    with anyio.open_signal_receiver(signal.SIGTERM, signal.SIGINT) as signals:
        task_status.started()
        received = await anext(signals)
    # Not left to the receiver's exit: it restores signal.default_int_handler
    # for SIGINT, whose KeyboardInterrupt waits for the thread reading stdin.
    # With the default action, a second signal ends the process even when a
    # close step hangs (not under HTTP once uvicorn has restored its handler, below)
    signal.signal(received, signal.SIG_DFL)
    try:
        await close_all(close_steps())
    except Exception:
        # Not raised: the process ends by the signal below either way, and
        # raising would wait for the server, which may not stop while stdin is open
        logger.exception("Closing the resources on %s failed", received.name)
    # Set again: under HTTP, uvicorn handles the signal during serve() and, when
    # serve() returns, restores the handler it found (asyncio's no-op handler),
    # which would ignore the signal raised below and let the process exit with 0
    signal.signal(received, signal.SIG_DFL)
    signal.raise_signal(received)


async def _serve(run_server: Callable[[], Awaitable[None]], close_steps: Callable[[], list[CloseStep]]) -> None:
    """Run the server, closing the resources if SIGTERM or SIGINT arrives first.

    Args:
        run_server: Runs the server until it stops.
        close_steps: The steps the server's lifespan runs when it stops.
    """
    if sys.platform == "win32":
        # Not handled on Windows: another process ends this one with
        # TerminateProcess, which no handler can catch, and asyncio's loop
        # there installs no signal handlers, so Ctrl-C keeps asyncio's handling
        await run_server()
        return
    async with anyio.create_task_group() as tg:
        await tg.start(_close_on_signal, close_steps)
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
        help="Use HTTP transport instead of stdio",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=DEFAULT_HTTP_HOST,
        help=(
            "Host to bind HTTP server (default: %(default)s). "
            "There is no authentication: with a non-loopback address, any machine that can reach the port "
            "can create, edit and publish articles and delete drafts with the saved session, "
            "and read files this server's user can read (note_insert_attachment and note_create_from_file take "
            "paths on this machine; investigator mode adds tools that open pages and write files), "
            "and the Host check does not prevent it"
        ),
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
        # when the server is restarted while a client stays connected.
        # Application-level session state (CaptureSessionManager) is
        # independent of HTTP transport session management.
        # host_origin_protection is not "auto", which skips the Host check when
        # listening on a non-loopback address, where DNS rebinding works too.
        run_server = partial(
            mcp.run_async,
            transport="http",
            host=args.host,
            port=args.port,
            stateless_http=True,
            host_origin_protection=True,
        )
    else:
        run_server = mcp.run_async
    anyio.run(_serve, run_server, exit_close_steps)


if __name__ == "__main__":
    main()
