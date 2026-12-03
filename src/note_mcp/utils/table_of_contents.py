"""Detection of note.com's table of contents in an article body."""

from __future__ import annotations

from html.parser import HTMLParser

_ELEMENT = "table-of-contents"


class _TableOfContentsFinder(HTMLParser):
    """Tells whether the HTML fed to it has a table of contents element.

    Not a regular expression like the one in html_to_markdown: that one also
    matches the text of a comment or of an attribute value.
    """

    def __init__(self) -> None:
        super().__init__()
        self.found = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == _ELEMENT:
            self.found = True


def has_table_of_contents(html_body: str) -> bool:
    """Tell whether an article body has a table of contents.

    note.com shows the table of contents only when "index" is true in the
    request that saves or publishes the body (Issue #486).

    Args:
        html_body: HTML body sent to note.com

    Returns:
        True if the body has a <table-of-contents> element. The same text in
        code, where it is escaped, is not an element.
    """
    finder = _TableOfContentsFinder()
    finder.feed(html_body)
    finder.close()
    return finder.found
