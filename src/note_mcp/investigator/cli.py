"""CLI interface for HTTP traffic investigation.

Provides commands for capturing and analyzing HTTP traffic
to investigate note.com API behavior.
"""

from __future__ import annotations

import asyncio
import io
import re
from pathlib import Path
from typing import Annotated

import typer

from note_mcp.investigator.filters import domain_filter_expression
from note_mcp.utils.private_file import replace_with_private_file

# mitmproxy's flow_detail that prints headers and whole bodies; 3 would cut bodies after content_view_lines_cutoff lines
FULL_FLOW_DETAIL = 4
# The lowest flow_detail that prints the whole URL; 1 cuts it to the terminal's width
FULL_URL_FLOW_DETAIL = 2

app = typer.Typer(
    name="investigator",
    help="note.com API investigation tool - capture and analyze HTTP traffic",
)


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
        asyncio.run(
            run_capture_session(
                output=output,
                initial_url=url,
                proxy_port=port,
                domain_filter=domain,
                restore_session=not no_session,
            )
        )
        typer.echo(f"✅ Capture saved to: {output}")
        typer.echo()
        typer.echo("Next steps:")
        typer.echo(f"  uv run python -m note_mcp.investigator analyze {output}")

    except RuntimeError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1) from e
    except KeyboardInterrupt:
        typer.echo("\n⚠️  Capture interrupted")
        raise typer.Exit(0) from None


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

    try:
        from mitmproxy.exceptions import FlowReadException
    except ImportError:
        typer.echo("❌ mitmproxy not installed. Run: uv sync --group dev", err=True)
        raise typer.Exit(1) from None

    try:
        texts = asyncio.run(_flow_texts(file, domain=domain, method=method, show_body=show_body))
    except (OSError, FlowReadException) as e:
        raise _read_failure_exit(file, e) from e

    if regex is not None:
        texts = [text for text in texts if regex.search(text)]

    if not texts:
        typer.echo("No matching requests found.")
        return

    typer.echo(f"Found {len(texts)} matching request(s):\n")
    for text in texts:
        typer.echo(text, nl=False)


def _read_failure_exit(file: Path, error: Exception) -> typer.Exit:
    """Print why a capture file could not be read and return the exit to raise.

    Args:
        file: The capture file.
        error: The failure.

    Returns:
        The exit with code 1.
    """
    typer.echo(f"❌ Failed reading {file}: {error}", err=True)
    return typer.Exit(1)


async def _flow_texts(file: Path, *, domain: str | None, method: str | None, show_body: bool) -> list[str]:
    """Return the text mitmdump's Dumper prints for each flow of a capture file.

    The Dumper is called in-process, one flow at a time, because the boundaries
    between flows cannot be told from mitmdump's output: a body may contain
    lines that look like a request or response line.

    Args:
        file: The capture file.
        domain: Keep the flows whose host contains this text.
        method: Keep the HTTP flows with exactly this method, ignoring case.
        show_body: Include headers and bodies.

    Returns:
        One text per flow the Dumper prints something for, in the file's order.

    Raises:
        OSError: If the file cannot be opened or read.
        mitmproxy.exceptions.FlowReadException: If the file is not a valid capture.
    """
    from mitmproxy import eventsequence, flowfilter, http
    from mitmproxy import io as mio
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
        with file.open("rb") as f:
            for flow in mio.FlowReader(f).stream():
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

    Example:
        uv run python -m note_mcp.investigator export traffic.flow -o api_calls.json
    """
    if not file.exists():
        typer.echo(f"❌ File not found: {file}", err=True)
        raise typer.Exit(1)

    typer.echo(f"📤 Exporting: {file} -> {output}")

    # Use mitmproxy Python API to read flows
    try:
        from mitmproxy import flowfilter
        from mitmproxy import io as mio
        from mitmproxy.exceptions import FlowReadException
        from mitmproxy.http import HTTPFlow
    except ImportError:
        typer.echo("❌ mitmproxy not installed. Run: uv sync --group dev", err=True)
        raise typer.Exit(1) from None

    import json

    flows_data: list[dict[str, object]] = []
    # The same expression as the capture and analyze, so --domain keeps the same flows everywhere
    flow_filter = flowfilter.parse(domain_filter_expression(domain)) if domain else None

    try:
        with file.open("rb") as f:
            flows = list(mio.FlowReader(f).stream())
    except (OSError, FlowReadException) as e:
        raise _read_failure_exit(file, e) from e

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
                "headers": dict(flow.request.headers),
                "body": flow.request.get_text(strict=False),
            },
        }

        if flow.response:
            flow_data["response"] = {
                "status_code": flow.response.status_code,
                "headers": dict(flow.response.headers),
                "body": flow.response.get_text(strict=False),
            }

        flows_data.append(flow_data)

    # Headers hold login cookies, so only the owner may read the file
    with replace_with_private_file(output) as out:
        json.dump(flows_data, out, indent=2, ensure_ascii=False)

    typer.echo(f"✅ Exported {len(flows_data)} request(s) to: {output}")


def main() -> None:
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    main()
