"""Reading capture files, shared by get_traffic and the CLI's analyze and export (Issue #447)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mitmproxy.flow import Flow


def read_flows(file: Path) -> list[Flow]:
    """Read every flow of a capture file with mitmproxy's FlowReader.

    Args:
        file: The capture file.

    Returns:
        The flows, in the file's order.

    Raises:
        ImportError: If mitmproxy is not installed.
        RuntimeError: If the file cannot be opened or read to its end. The message
            is `Failed reading <file>: <exception type>: <reason>`.
    """
    # Not at the top of the module: mitmproxy is in the dev group, and server.py always imports this module
    from mitmproxy import io as mio

    try:
        with file.open("rb") as f:
            # A list, not a generator: the caller's own exceptions stay outside this try
            return list(mio.FlowReader(f).stream())
    except Exception as e:
        # Not only FlowReadException and OSError: for some broken flows FlowReader lets
        # KeyError, AssertionError or AttributeError through
        raise RuntimeError(f"Failed reading {file}: {type(e).__name__}: {e}") from e
