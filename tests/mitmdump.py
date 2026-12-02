"""Helpers for tests that check the mitmdump command lines api-investigator builds (Issue #301).

mitmdump defers `--set` names it does not know and drops them without an error,
so a misspelled option name only shows up by comparing it with the installed
mitmproxy's option list.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from unittest.mock import MagicMock, patch

from mitmproxy import io as mitmproxy_io
from mitmproxy.flow import Flow
from mitmproxy.test import tflow
from typer.testing import CliRunner, Result

from note_mcp.investigator.cli import app
from note_mcp.investigator.core import ProxyManager

# mitmdump installed next to the interpreter running the tests (the project's virtual environment)
MITMDUMP = Path(sys.executable).parent / "mitmdump"
MITMDUMP_OPTIONS_TIMEOUT_SEC = 60
SET_FLAG = "--set"
PROXY_PORT = 8080
_CORE = "note_mcp.investigator.core"
# (host, method) of the flows write_flows puts in a capture file; "apixnotexcom" matches
# "api.note.com" only when "." is read as any character (Issue #394)
FLOWS: tuple[tuple[str, str], ...] = (
    ("note.com", "GET"),
    ("note.com", "POST"),
    ("example.org", "POST"),
    ("api.note.com", "GET"),
    ("apixnotexcom", "GET"),
)
# Bodies write_flows gives each flow's request and response, formatted with the flow's path
REQUEST_BODY_FORMAT = "request-body{path}"
RESPONSE_BODY_FORMAT = "response-body{path}"
# `mitmdump --options` prints each option as "name: value" at the start of a line
_OPTION_LINE = re.compile(r"^([a-z_]+):", re.MULTILINE)


def set_option_names(cmd: list[str]) -> list[str]:
    """Return the option names given with `--set name=value` in a command line.

    Args:
        cmd: The command line.

    Returns:
        The names, in order.

    Raises:
        ValueError: If `--set` is the last element or its value has no `=`.
    """
    names: list[str] = []
    for index, element in enumerate(cmd):
        if element != SET_FLAG:
            continue
        if index + 1 == len(cmd):
            msg = f"{SET_FLAG} has no value in {cmd}"
            raise ValueError(msg)
        name, separator, _ = cmd[index + 1].partition("=")
        if not separator:
            msg = f"{SET_FLAG} value {cmd[index + 1]!r} has no '='"
            raise ValueError(msg)
        names.append(name)
    return names


def mitmdump_option_names() -> set[str]:
    """Return the option names the installed mitmdump knows.

    Runs `mitmdump --options`, which prints the options and exits without
    starting a proxy.

    Returns:
        The option names.

    Raises:
        subprocess.CalledProcessError: If mitmdump exits with a non-zero code.
        ValueError: If the output lists no option.
    """
    result = subprocess.run(
        [str(MITMDUMP), "--options"],
        capture_output=True,
        text=True,
        check=True,
        timeout=MITMDUMP_OPTIONS_TIMEOUT_SEC,
    )
    names = set(_OPTION_LINE.findall(result.stdout))
    if not names:
        msg = f"mitmdump --options listed no option: {result.stdout!r}"
        raise ValueError(msg)
    return names


def proxy_start_command(domain_filter: str | None, output: Path) -> list[str]:
    """Return the command line ProxyManager.start passes to Popen.

    Popen, the port check and the stderr file are patched, so no mitmdump is
    started and no port is opened. The empty capture file is created.

    Args:
        domain_filter: The domain filter given to ProxyManager.start.
        output: The capture file given to ProxyManager.start.

    Returns:
        The command line.
    """
    process = MagicMock()
    process.poll.return_value = None
    with (
        patch(f"{_CORE}.tempfile.TemporaryFile", return_value=MagicMock()),
        patch(f"{_CORE}.subprocess.Popen", return_value=process) as popen,
        patch(f"{_CORE}._port_accepts_connections", side_effect=[False, True]),
    ):
        ProxyManager(port=PROXY_PORT).start(output, domain_filter)
    cmd: list[str] = popen.call_args.args[0]
    return cmd


def run_analyze(args: list[str]) -> Result:
    """Run the CLI's analyze command in-process.

    Args:
        args: Arguments after `analyze`.

    Returns:
        The CliRunner result.
    """
    return CliRunner().invoke(app, ["analyze", *args])


def save_flows(path: Path, flows: Iterable[Flow]) -> None:
    """Write flows to a capture file in mitmproxy's format.

    Args:
        path: The capture file to write.
        flows: The flows, in the order they are written.
    """
    with path.open("wb") as file:
        writer = mitmproxy_io.FlowWriter(file)
        for flow in flows:
            writer.add(flow)


def rename_last_key(path: Path, key: str) -> None:
    """Break the last flow of a capture file that has a key, by changing the key's last letter to "X".

    For some keys mitmproxy's FlowReader then raises neither FlowReadException nor
    OSError: KeyError for "request", AssertionError for "backup".

    Args:
        path: The capture file to change.
        key: The key, as written in the flow's state.

    Raises:
        ValueError: If the file does not have the key.
    """
    before, separator, after = path.read_bytes().rpartition(f"{len(key)}:{key};".encode())
    if not separator:
        msg = f"{path} has no key {key!r}"
        raise ValueError(msg)
    path.write_bytes(before + f"{len(key)}:{key[:-1]}X;".encode() + after)


def write_flows(path: Path) -> None:
    """Write one HTTP flow with a response per entry of FLOWS to a capture file.

    The flows are built with mitmproxy's test helpers; no traffic is recorded.
    Each request path is "/<host>-<method>", and the bodies are
    REQUEST_BODY_FORMAT and RESPONSE_BODY_FORMAT with that path.

    Args:
        path: The capture file to write.

    Raises:
        RuntimeError: If mitmproxy's test helper builds a flow without a response.
    """
    flows: list[Flow] = []
    for host, method in FLOWS:
        flow = tflow.tflow(resp=True)
        if flow.response is None:
            msg = "tflow.tflow(resp=True) built a flow without a response"
            raise RuntimeError(msg)
        flow_path = f"/{host}-{method}"
        flow.request.host = host
        flow.request.method = method
        flow.request.path = flow_path
        flow.request.text = REQUEST_BODY_FORMAT.format(path=flow_path)
        flow.response.text = RESPONSE_BODY_FORMAT.format(path=flow_path)
        flows.append(flow)
    save_flows(path, flows)
