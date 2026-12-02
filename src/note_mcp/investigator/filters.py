"""mitmproxy filter expressions shared by the capture, analyze and export (Issue #394, #401)."""

from __future__ import annotations

import re


def _quoted_literal_regex(text: str) -> str:
    """Quote a literal regex for mitmproxy's filter grammar.

    An unquoted word cannot hold ( ) ~ ' " or whitespace. Inside quotes,
    mitmproxy's parser (pyparsing's QuotedString) drops a backslash before any
    character, so every backslash of the escaped regex is doubled and " is
    escaped.
    """
    return re.escape(text).replace("\\", "\\\\").replace('"', '\\"')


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
    return f'~d "{_quoted_literal_regex(domain)}"'


def method_filter_expression(method: str) -> str:
    """Return the mitmproxy filter expression matching an HTTP method as is.

    mitmproxy's `~m` searches the method with a regex, ignoring case unless
    MITMPROXY_CASE_SENSITIVE_FILTERS is "1". Escaping the method makes it match
    that text as is (e.g. `GET|POST` is not an alternation). The value is uppercased
    before escaping so it matches the usual spelling of methods in captures.

    Args:
        method: The HTTP method (e.g., "GET", "post").

    Returns:
        The filter expression, e.g. `~m "GET"`.
    """
    return f'~m "{_quoted_literal_regex(method.upper())}"'
