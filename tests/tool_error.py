"""Reading the message of a tool that fails, for tests that call the tool functions directly."""

from __future__ import annotations

from collections.abc import Awaitable

import pytest
from fastmcp.exceptions import ToolError


async def tool_error(call: Awaitable[str]) -> str:
    """Return the message of the ToolError that a tool call raises.

    A client gets that message as it is, in a result with isError true
    (tests/unit/test_tool_errors.py).

    Args:
        call: The tool call, such as note_get_article("n1234567890ab")

    Returns:
        The whole message. The test fails if the call returns or raises anything else.
    """
    with pytest.raises(ToolError) as exc_info:
        await call
    return str(exc_info.value)
