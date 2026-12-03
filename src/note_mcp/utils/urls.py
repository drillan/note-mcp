"""Removing the parts of URLs that may carry secrets before they are logged or shown."""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

# A URL inside a message, up to whitespace or a quote around it
_URL_IN_TEXT_PATTERN = re.compile(r"""https?://[^\s"'<>]+""")


def url_without_query(url: str) -> str:
    """Drop the query and fragment, which may carry a secret (an OAuth code, a preview token).

    Args:
        url: The URL

    Returns:
        The URL up to its path
    """
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def without_url_queries(text: str) -> str:
    """Drop the query and fragment of every http(s) URL in a message.

    Args:
        text: A message, such as a Playwright error, that may quote URLs

    Returns:
        The message with each URL cut as by url_without_query
    """
    return _URL_IN_TEXT_PATTERN.sub(lambda match: url_without_query(match.group()), text)
