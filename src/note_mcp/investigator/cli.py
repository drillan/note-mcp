"""CLI interface for HTTP traffic investigation.

Provides commands for capturing and analyzing HTTP traffic
to investigate note.com API behavior.
"""

from __future__ import annotations

import asyncio
import base64
import io
import re
import signal
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from note_mcp.investigator.filters import domain_filter_expression
from note_mcp.investigator.flow_file import read_flows
from note_mcp.utils.private_file import replace_with_private_file

if TYPE_CHECKING:
    from mitmproxy.flow import Flow
    from mitmproxy.http import Message

# mitmproxy's flow_detail that prints headers and whole bodies; 3 would cut bodies after content_view_lines_cutoff lines
FULL_FLOW_DETAIL = 4
# The lowest flow_detail that prints the whole URL; 1 cuts it to the terminal's width
FULL_URL_FLOW_DETAIL = 2
# Shells report a process ended by a signal as this number plus the signal's
SIGNAL_EXIT_CODE_BASE = 128

app = typer.Typer(
    name="investigator",
    help="note.com API investigation tool - capture and analyze HTTP traffic",
)


async def _run_until_sigterm(capture: Coroutine[None, None, None]) -> bool:
    """Run the capture, and cancel it on SIGTERM so that it closes the browser and mitmdump.

    Args:
        capture: The capture to run.

    Returns:
        Whether SIGTERM ended the capture.
    """
    if sys.platform == "win32":
        # asyncio's loop there handles no signals, and TerminateProcess cannot be caught
        await capture
        return False

    loop = asyncio.get_running_loop()
    task = asyncio.ensure_future(capture)
    received = False

    def cancel() -> None:
        nonlocal received
        received = True
        # A second SIGTERM ends the process, even when the close hangs
        loop.remove_signal_handler(signal.SIGTERM)
        task.cancel()

    loop.add_signal_handler(signal.SIGTERM, cancel)
    try:
        await task
    except asyncio.CancelledError:
        if not received:
            raise
    finally:
        loop.remove_signal_handler(signal.SIGTERM)
    return received


@app.command()
def capture(
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Output file for captured traffic (.flow format)",
        ),
    ] = Path("traffic.flow"),
    url: Annotated[
        str,
        typer.Option(
            "--url",
            "-u",
            help="Initial URL to navigate to",
        ),
    ] = "https://note.com",
    port: Annotated[
        int,
        typer.Option(
            "--port",
            "-p",
            help="Proxy server port",
        ),
    ] = 8080,
    domain: Annotated[
        str | None,
        typer.Option(
            "--domain",
            "-d",
            help="Filter traffic by domain (e.g., 'api.note.com')",
        ),
    ] = None,
    no_session: Annotated[
        bool,
        typer.Option(
            "--no-session",
            help="Don't restore saved session (require fresh login)",
        ),
    ] = False,
) -> None:
    """Start interactive traffic capture session.

    Opens a browser with proxy configured to capture all HTTP traffic.
    By default, restores saved session cookies from note_login.
    Perform your investigation in the browser, then close it to save the capture.

    Example:
        uv run python -m note_mcp.investigator capture --domain api.note.com
    """
    from note_mcp.investigator.core import run_capture_session

    typer.echo("🔍 Starting traffic capture...")
    typer.echo(f"   Output: {output}")
    typer.echo(f"   Proxy port: {port}")
    if domain:
        typer.echo(f"   Domain filter: {domain}")
    typer.echo(f"   Session restore: {'disabled' if no_session else 'enabled'}")
    typer.echo()
    typer.echo("📋 Instructions:")
    typer.echo("   1. Browser will open with proxy configured")
    if not no_session:
        typer.echo("   2. If logged in, session will be restored automatically")
    typer.echo("   3. If auto-navigation fails, manually enter the URL")
    typer.echo("   4. Perform the actions you want to investigate")
    typer.echo("   5. Close the browser when done")
    typer.echo()

    try:
        terminated = asyncio.run(
            _run_until_sigterm(
                run_capture_session(
                    output=output,
                    initial_url=url,
                    proxy_port=port,
                    domain_filter=domain,
                    restore_session=not no_session,
                )
            )
        )
    except RuntimeError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1) from e
    except KeyboardInterrupt:
        typer.echo("\n⚠️  Capture interrupted")
        raise typer.Exit(SIGNAL_EXIT_CODE_BASE + signal.SIGINT) from None

    # Outside the try: typer.Exit is a RuntimeError
    if terminated:
        typer.echo("\n⚠️  Capture interrupted")
        raise typer.Exit(SIGNAL_EXIT_CODE_BASE + signal.SIGTERM)
    typer.echo(f"✅ Capture saved to: {output}")
    typer.echo()
    typer.echo("Next steps:")
    typer.echo(f"  uv run python -m note_mcp.investigator analyze {output}")


@app.command()
def analyze(
    file: Annotated[
        Path,
        typer.Argument(
            help="Traffic capture file to analyze (.flow format)",
        ),
    ],
    pattern: Annotated[
        str | None,
        typer.Option(
            "--pattern",
            "-p",
            help="Show only the flows whose displayed text matches this regex (headers and bodies only with --body)",
        ),
    ] = None,
    domain: Annotated[
        str | None,
        typer.Option(
            "--domain",
            "-d",
            help="Filter by domain",
        ),
    ] = None,
    method: Annotated[
        str | None,
        typer.Option(
            "--method",
            "-m",
            help="Show only the flows with exactly this HTTP method, ignoring case (GET, POST, PUT, etc.)",
        ),
    ] = None,
    show_body: Annotated[
        bool,
        typer.Option(
            "--body",
            "-b",
            help="Show request/response headers and bodies",
        ),
    ] = False,
) -> None:
    """Analyze captured traffic file.

    Reads a .flow file captured by mitmproxy and displays matching requests.

    Example:
        uv run python -m note_mcp.investigator analyze traffic.flow --pattern citation
    """
    if not file.exists():
        typer.echo(f"❌ File not found: {file}", err=True)
        raise typer.Exit(1)

    typer.echo(f"📊 Analyzing: {file}")
    if pattern:
        typer.echo(f"   Pattern: {pattern}")
    if domain:
        typer.echo(f"   Domain: {domain}")
    if method:
        typer.echo(f"   Method: {method}")
    typer.echo()

    regex: re.Pattern[str] | None = None
    if pattern:
        try:
            # MULTILINE: ^ and $ match at each line of a flow's text
            regex = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
        except re.error as e:
            typer.echo(f"❌ Invalid --pattern {pattern!r}: {e}", err=True)
            raise typer.Exit(1) from e

    flows = _read_flows_or_exit(file)
    texts = asyncio.run(_flow_texts(flows, domain=domain, method=method, show_body=show_body))

    if regex is not None:
        texts = [text for text in texts if regex.search(text)]

    if not texts:
        typer.echo("No matching requests found.")
        return

    typer.echo(f"Found {len(texts)} matching request(s):\n")
    for text in texts:
        typer.echo(text, nl=False)


def _read_flows_or_exit(file: Path) -> list[Flow]:
    """Read a capture file, or print why it could not be read and exit.

    Args:
        file: The capture file.

    Returns:
        The flows, in the file's order.

    Raises:
        typer.Exit: With code 1, if mitmproxy is not installed or the file cannot be read.
    """
    try:
        return read_flows(file)
    except ImportError:
        typer.echo("❌ mitmproxy not installed. Run: uv sync --group dev", err=True)
        raise typer.Exit(1) from None
    except RuntimeError as e:
        typer.echo(f"❌ {e}", err=True)
        raise typer.Exit(1) from e


async def _flow_texts(flows: list[Flow], *, domain: str | None, method: str | None, show_body: bool) -> list[str]:
    """Return the text mitmdump's Dumper prints for each flow.

    The Dumper is called in-process, one flow at a time, because the boundaries
    between flows cannot be told from mitmdump's output: a body may contain
    lines that look like a request or response line.

    Args:
        flows: The flows. Without show_body, the headers of the HTTP flows shown are emptied.
        domain: Keep the flows whose host contains this text.
        method: Keep the HTTP flows with exactly this method, ignoring case.
        show_body: Include headers and bodies.

    Returns:
        One text per flow the Dumper prints something for, in the order of flows.
    """
    from mitmproxy import eventsequence, flowfilter, http
    from mitmproxy.addons.dumper import Dumper
    from mitmproxy.master import Master
    from mitmproxy.options import Options

    flow_filter = flowfilter.parse(domain_filter_expression(domain)) if domain else None
    texts: list[str] = []
    buffer = io.StringIO()
    dumper = Dumper(buffer)
    # The Dumper reads its options from mitmproxy's global context, which a Master sets up
    master = Master(Options())
    try:
        master.addons.add(dumper)
        master.options.update(flow_detail=FULL_FLOW_DETAIL if show_body else FULL_URL_FLOW_DETAIL)
        for flow in flows:
            if flow_filter is not None and not flowfilter.match(flow_filter, flow):
                continue
            is_http = isinstance(flow, http.HTTPFlow)
            if method and not (is_http and flow.request.method.upper() == method.upper()):
                continue
            if is_http and not show_body:
                # FULL_URL_FLOW_DETAIL also prints headers; after the filters, only the display reads them
                for message in (flow.request, flow.response):
                    if message is not None:
                        message.headers = http.Headers()
                        message.trailers = None
            for hook in eventsequence.iterate(flow):
                # Not master.load_flow, which logs an exception raised by an addon and goes on
                master.addons.invoke_addon_sync(dumper, hook)
            text = buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
            if text:
                texts.append(text)
    finally:
        await master.done()
    return texts


def _body_text(message: Message) -> str | None:
    """Return a message's decompressed body as text, if it can be read as text.

    Not mitmproxy's get_text: without a charset it reads any bytes, images too, as Latin-1.

    Args:
        message: A message whose body was recorded.

    Returns:
        The text in the charset of the content-type header, or in UTF-8 without
        one; None if the body cannot be decompressed or decoded.
    """
    from mitmproxy.net.http.headers import parse_content_type

    charset = "utf-8"
    content_type = parse_content_type(message.headers["content-type"]) if "content-type" in message.headers else None
    if content_type is not None:
        for name, value in content_type[2].items():
            if name.lower() == "charset":
                charset = value.strip("\"'")
    try:
        content: bytes | None = message.content
        if content is None:
            return None
        text = content.decode(charset)
        # Some charsets decode to lone surrogates, which UTF-8 cannot hold
        text.encode("utf-8")
    except (LookupError, ValueError):
        # Not lost: the caller writes the recorded bytes instead
        return None
    return text


def _message_data(message: Message) -> dict[str, object]:
    """Return the headers and body of a request or response as export writes them.

    Args:
        message: The request or response.

    Returns:
        headers (a [name, value] list per header line), body and body_encoding:
        "text", "base64" for the recorded bytes (before decompression) of a body
        that cannot be read as text, or None when no body was recorded.
    """
    body: str | None = None
    body_encoding: str | None = None
    if message.raw_content is not None:
        body = _body_text(message)
        body_encoding = "text"
        if body is None:
            body = base64.b64encode(message.raw_content).decode("ascii")
            body_encoding = "base64"
    return {
        "headers": [[name, value] for name, value in message.headers.items(multi=True)],
        "body": body,
        "body_encoding": body_encoding,
    }


@app.command()
def export(
    file: Annotated[
        Path,
        typer.Argument(
            help="Traffic capture file to export (.flow format)",
        ),
    ],
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Output file (JSON format)",
        ),
    ] = Path("traffic.json"),
    domain: Annotated[
        str | None,
        typer.Option(
            "--domain",
            "-d",
            help="Filter by domain",
        ),
    ] = None,
) -> None:
    """Export captured traffic to JSON format.

    Converts mitmproxy .flow format to readable JSON for further analysis.
    A body that is not text is written in base64, with body_encoding "base64".

    Example:
        uv run python -m note_mcp.investigator export traffic.flow -o citation.traffic.json
    """
    if not file.exists():
        typer.echo(f"❌ File not found: {file}", err=True)
        raise typer.Exit(1)

    typer.echo(f"📤 Exporting: {file} -> {output}")

    flows = _read_flows_or_exit(file)

    import json

    from mitmproxy import flowfilter
    from mitmproxy.http import HTTPFlow

    flows_data: list[dict[str, object]] = []
    # The same expression as the capture and analyze, so --domain keeps the same flows everywhere
    flow_filter = flowfilter.parse(domain_filter_expression(domain)) if domain else None

    for flow in flows:
        if not isinstance(flow, HTTPFlow):
            continue

        # Apply domain filter
        if flow_filter is not None and not flowfilter.match(flow_filter, flow):
            continue

        flow_data: dict[str, object] = {
            "request": {
                "method": flow.request.method,
                "url": flow.request.url,
                **_message_data(flow.request),
            },
        }

        if flow.response:
            flow_data["response"] = {
                "status_code": flow.response.status_code,
                **_message_data(flow.response),
            }

        flows_data.append(flow_data)

    # mitmproxy reads a byte of a URL or header that is not UTF-8 as a lone surrogate, which UTF-8 cannot hold;
    # backslashreplace writes it as \udcXX, which is JSON's own escape for it
    text = json.dumps(flows_data, indent=2, ensure_ascii=False).encode("utf-8", "backslashreplace").decode("utf-8")
    # Headers hold login cookies, so only the owner may read the file
    with replace_with_private_file(output) as out:
        out.write(text)

    typer.echo(f"✅ Exported {len(flows_data)} request(s) to: {output}")


def main() -> None:
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    main()
