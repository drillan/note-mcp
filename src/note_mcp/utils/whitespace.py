"""The whitespace the Markdown and HTML conversions may drop around text (Issue #454).

Space, tab and newline only. str.strip() and the regex class \\s also match
the full-width space (U+3000) that indents a Japanese paragraph, the no-break
space and others, which are part of the text.
"""

_DROPPED = " \t\r\n"
# The same characters as a regex character class
DROPPED_CLASS = f"[{_DROPPED}]"


def trim(text: str) -> str:
    """Drop spaces, tabs and newlines from both ends."""
    return text.strip(_DROPPED)


def trim_end(text: str) -> str:
    """Drop spaces, tabs and newlines from the end."""
    return text.rstrip(_DROPPED)
