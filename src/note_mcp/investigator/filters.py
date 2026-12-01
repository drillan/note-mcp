"""mitmproxy filter expressions shared by the capture, analyze and export (Issue #394)."""

from __future__ import annotations

import re


def domain_filter_expression(domain: str) -> str:
    """Return the mitmproxy filter expression matching hosts that contain a domain.

    mitmproxy's `~d` searches the host (and the Host header) with a regex,
    ignoring case unless MITMPROXY_CASE_SENSITIVE_FILTERS is "1". Escaping the
    domain makes it match hosts that contain the text as is.

    Args:
        domain: The text the host must contain (e.g., "api.note.com").

    Returns:
        The filter expression, e.g. `~d "api\\\\.note\\\\.com"`.
    """
    # Quoted because an unquoted word cannot hold ( ) ~ ' " or whitespace; inside quotes
    # mitmproxy's parser (pyparsing's QuotedString) drops a backslash before any character,
    # so every backslash of the escaped regex is doubled and " is escaped.
    quoted = re.escape(domain).replace("\\", "\\\\").replace('"', '\\"')
    return f'~d "{quoted}"'
