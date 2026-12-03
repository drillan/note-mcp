"""Conversion of the inline HTML of one block to Markdown that converts back to the same HTML.

Used by html_to_markdown for the content of a paragraph, heading, list item,
quote, citation or image (Issue #449).

Text may hold symbols that Markdown reads as formatting, and formatting may
stand where its Markdown delimiters are not read (``<strong>a </strong>b``).
Whether a symbol is read as formatting depends on the whole block, so the
rules are not copied here: every candidate is read by markdown_to_html's own
parser. The fully escaped form (a backslash before every ASCII punctuation
character, formatting as HTML tags) tells how the block has to be read, and
each part is written plainly where the block is still read that way.
"""

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto
from functools import cache

from markdown_it import MarkdownIt

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.whitespace import DROPPED_CLASS, trim

_TAG_PATTERN = re.compile(r"<(?P<close>/?)(?P<name>[a-zA-Z][a-zA-Z0-9-]*)(?P<attributes>[^>]*)>")
_HREF_PATTERN = re.compile(r'\shref="([^"]*)"', re.IGNORECASE)
_ATTRIBUTE_PATTERN = re.compile(r'\s([a-z-]+)="([^"]*)"', re.IGNORECASE)
_LINE_BREAK_PATTERN = re.compile(rf"{DROPPED_CLASS}*<br(?:\s[^>]*|/)?>{DROPPED_CLASS}*", re.IGNORECASE)
_LINE_BREAK = "<br>"
# A line of one tag and whitespace, the full-width space too, is read as an HTML
# block, so the first space is written as a character reference (Issue #454).
# Control characters have no reference.
_LONE_LINE_BREAK_PATTERN = re.compile(rf"^({_LINE_BREAK})([^\S\x00-\x1f\x7f-\x9f])(\s*)$")
# The tag markdown_to_html writes for each formatting tag, and its delimiter.
# note.com's editor uses <s>; <del> and <strike> also mean strikethrough (Issue #420)
_FORMATTING_TAGS = {"strong": "strong", "em": "em", "s": "s", "del": "s", "strike": "s"}
_DELIMITERS = {"strong": "**", "em": "*", "s": "~~"}
# "***a***" is read as bold inside italic, so italic that is all of a bold
# text needs the other delimiter
_EM_IN_STRONG_DELIMITER = "_"
# The characters a backslash escapes (CommonMark 2.4)
_ASCII_PUNCTUATION = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_DESTINATION_SPECIAL_PATTERN = re.compile(r"[\\<>&]")
_TEXT_PIECE_PATTERN = re.compile(r"[A-Za-z0-9]+|.", re.DOTALL)
_BACKTICKS_PATTERN = re.compile(r"`+")
# A citation that is a link and nothing else
_CITATION_LINK_PATTERN = re.compile(r'<a\s+href="([^"]+)"[^>]*>([^<]+)</a>', re.IGNORECASE)
_CITATION_DASH = "— "
# A quote line starting so, after a line break, is read as the citation
_CITATION_LINE_PATTERN = re.compile(r"—\s")
# markdown_to_html looks for the citation after "<br>" only
_LINE_BREAK_BEFORE_DASH = "<br />"
# Above this number of choices a block is divided and the parts are decided
# first; deciding each symbol by reading the whole block takes time that grows
# with the square of its length
_MAX_CHOICES_AT_ONCE = 32

# Formatting tags nested deeper than this are refused: the conversion calls itself
# for each level, and 600 levels ended in a RecursionError (400 took 3 s, 2026-12-03)
_MAX_FORMATTING_LEVEL = 200

# The size markdown_to_html writes for the image of a figure
NOTE_IMAGE_WIDTH = 620
NOTE_IMAGE_HEIGHT = 457

THEMATIC_BREAK_PATTERN = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
# Starts of a Markdown line that CommonMark reads as a block; a line of text
# starting so gets a backslash before its first character (Issue #415)
_BLOCK_START_PATTERNS = (
    re.compile(r"[-+*](?:[ \t]|$)"),  # bullet list item
    re.compile(r">"),  # blockquote
    re.compile(r"#{1,6}(?:[ \t]|$)"),  # ATX heading
    THEMATIC_BREAK_PATTERN,
    re.compile(r"(?:=+|-+)[ \t]*$"),  # setext heading underline
    re.compile(r"`{3,}|~{3,}"),  # code fence
    re.compile(r"<[/!?a-zA-Z]"),  # HTML block (not "<-", the left alignment notation)
    re.compile(r"\[[^\]]+\]:"),  # link reference definition
)
# An ordered list marker; escaped by a backslash before its delimiter
_ORDERED_MARKER_PATTERN = re.compile(r"(\d{1,9})([.)](?:[ \t]|$))")
# "\h" is not an escape, so a URL gets its backslash before the colon
_URL_PREFIX_PATTERN = re.compile(r"(https?)(://)")


@dataclass(frozen=True)
class InlineContext:
    """Where the inline content stands in the Markdown.

    The block is written as prefix + content + suffix, its later lines after
    continuation, to see how the parser reads the content there.

    Attributes:
        prefix: What comes before the content.
        suffix: What comes after the content.
        continuation: What comes before each later line.
        is_single_line: The block is one line, so a line break stays <br>.
        at_column_zero: The lines start at column 0, where markdown_to_html
            reads its line notations.
        in_quote: A line starting with a dash may be read as the citation.
    """

    prefix: str = ""
    suffix: str = ""
    continuation: str = ""
    is_single_line: bool = False
    at_column_zero: bool = False
    in_quote: bool = False


PARAGRAPH = InlineContext(at_column_zero=True)
# A list item's content is read as a quote's is: no line notations
LIST_ITEM = InlineContext(prefix="> ", continuation="> ")
QUOTE = InlineContext(prefix="> ", continuation="> ", in_quote=True)
HEADING = InlineContext(prefix="## ", is_single_line=True)
# A citation with no paragraph of the quote before it
_CITATION_ONLY = InlineContext(prefix="> q\n> ", is_single_line=True)
ALIGNED = {
    "center": InlineContext(prefix="->", suffix="<-", is_single_line=True),
    "right": InlineContext(prefix="->", is_single_line=True),
    "left": InlineContext(prefix="<-", is_single_line=True),
}


class _Kind(Enum):
    """What a choice between a plain and a safe form is about, in the order they are decided."""

    LINE_BREAK = auto()
    ELEMENT = auto()
    SYMBOL = auto()


@dataclass(frozen=True)
class _Part:
    """A piece of the Markdown; choice None means it has one form only."""

    plain: str
    safe: str
    choice: int | None = None
    is_text: bool = False


@dataclass
class _Choice:
    """A choice shared by the parts from first to last (the two delimiters of an element)."""

    kind: _Kind
    first: int
    last: int


@dataclass
class _Element:
    """An inline element; url only for a link or image, alt and title only for an image."""

    tag: str
    url: str = ""
    children: "list[str | _Element]" = field(default_factory=list)
    alt: str = ""
    title: str = ""


@cache
def _parser() -> MarkdownIt:
    # Not imported at module level: markdown_to_html imports note_mcp.api,
    # whose articles module imports html_to_markdown, so a module-level import
    # fails when html_to_markdown is imported first
    from note_mcp.utils.markdown_to_html import _create_markdown_parser

    return _create_markdown_parser()


def _escape_block_start(line: str, at_column_zero: bool) -> str:
    """Escape a line of text whose Markdown would be read as a block (Issue #415).

    A backslash before an ASCII punctuation character is dropped by
    markdown_to_html, so the HTML keeps the text.

    CommonMark's block markers are escaped wherever the line is. The line
    notations of markdown_to_html ([TOC], alignment, stock notation, embed
    URLs) are escaped only when at_column_zero: in a list item or quote they
    are not read as notations, and a backslash there would only make the
    Markdown harder to read and edit.
    """
    # Not at module level for the same reason as in _parser
    from note_mcp.utils.markdown_to_html import is_notation_line

    if _ORDERED_MARKER_PATTERN.match(line):
        return _ORDERED_MARKER_PATTERN.sub(r"\1\\\2", line, count=1)
    is_notation = at_column_zero and is_notation_line(line)
    if is_notation and _URL_PREFIX_PATTERN.match(line):
        return _URL_PREFIX_PATTERN.sub(r"\1\\\2", line, count=1)
    if is_notation or any(pattern.match(line) for pattern in _BLOCK_START_PATTERNS):
        return "\\" + line
    return line


def _parse_image(attributes: str) -> _Element | None:
    """The image of an <img> tag, None without a src: Markdown has nothing to write for it."""
    values = {name.lower(): html.unescape(value) for name, value in _ATTRIBUTE_PATTERN.findall(attributes)}
    if "src" not in values:
        return None
    # An image without the attribute and one with an empty one have the same Markdown
    return _Element("img", values["src"], alt=values.get("alt", ""), title=values.get("title", ""))


def _parse(content: str) -> "list[str | _Element]":
    """The text and inline elements of an HTML fragment; other tags are dropped, their text kept.

    "<" and ">" in an attribute have to be entities.

    Raises:
        NoteAPIError: CONVERSION_FAILED for elements nested too deeply (Issue #475).
    """
    root = _Element("")
    stack = [root]
    position = 0

    def add_text(text: str) -> None:
        if not text:
            return
        children = stack[-1].children
        if children and isinstance(children[-1], str):
            children[-1] += text
        else:
            children.append(text)

    for match in _TAG_PATTERN.finditer(content):
        add_text(html.unescape(content[position : match.start()]))
        position = match.end()
        name = match.group("name").lower()
        tag = _FORMATTING_TAGS.get(name) or name
        if match.group("close"):
            if any(element.tag == tag for element in stack[1:]):
                while stack.pop().tag != tag:
                    pass
            continue
        if name == "br":
            stack[-1].children.append(_Element("br"))
            continue
        if name == "img":
            if image := _parse_image(match.group("attributes")):
                stack[-1].children.append(image)
            continue
        href = _HREF_PATTERN.search(match.group("attributes"))
        is_link = name == "a" and href is not None
        if is_link or name in _FORMATTING_TAGS or name == "code":
            element = _Element(tag, html.unescape(href.group(1)) if href else "")
            stack[-1].children.append(element)
            stack.append(element)
            # The root of the fragment is in the stack too
            if len(stack) - 1 > _MAX_FORMATTING_LEVEL:
                raise NoteAPIError(
                    code=ErrorCode.CONVERSION_FAILED,
                    message=f"書式のタグの入れ子が深すぎるため変換できません（{_MAX_FORMATTING_LEVEL} 階層まで）",
                    details={"max_formatting_level": _MAX_FORMATTING_LEVEL},
                )
    add_text(html.unescape(content[position:]))
    return root.children


def escape_all(text: str) -> str:
    """Put a backslash before every ASCII punctuation character, so Markdown reads text as it is."""
    return "".join("\\" + char if char in _ASCII_PUNCTUATION else char for char in text)


def _code_span(text: str) -> str:
    """The code span holding text, with a fence longer than any backticks in it."""
    runs = {len(run) for run in _BACKTICKS_PATTERN.findall(text)}
    length = next(n for n in range(1, len(runs) + 2) if n not in runs)
    fence = "`" * length
    # One space on each side is dropped again when the text is read
    is_padded = text.startswith("`") or text.endswith("`") or (text.startswith(" ") and text.endswith(" "))
    padding = " " if is_padded else ""
    return f"{fence}{padding}{text}{padding}{fence}"


class _Block:
    """The parts of one block and the choices between their forms."""

    def __init__(self, context: InlineContext) -> None:
        self._context = context
        self._parts: list[_Part] = []
        self._choices: list[_Choice] = []
        self._is_in_citation = False

    def _add(self, plain: str, safe: str, choice: int | None = None, is_text: bool = False) -> None:
        self._parts.append(_Part(plain, safe, choice, is_text))
        if choice is not None:
            self._choices[choice].last = len(self._parts) - 1

    def _new_choice(self, kind: _Kind) -> int:
        self._choices.append(_Choice(kind, len(self._parts), len(self._parts)))
        return len(self._choices) - 1

    def add_fixed(self, markdown: str) -> None:
        """Add Markdown with one form only."""
        self._add(markdown, markdown)

    def add_text(self, text: str) -> None:
        """Add text, each ASCII punctuation character of it plain or escaped."""
        for piece in _TEXT_PIECE_PATTERN.findall(text):
            if piece in _ASCII_PUNCTUATION:
                self._add(piece, "\\" + piece, self._new_choice(_Kind.SYMBOL), is_text=True)
            else:
                self._add(piece, piece, is_text=True)

    def add_destination(self, url: str) -> None:
        """Add the URL of a link or image, as it is or in angle brackets."""
        safe = "<" + _DESTINATION_SPECIAL_PATTERN.sub(r"\\\g<0>", url) + ">"
        self._add(url, safe, self._new_choice(_Kind.ELEMENT))

    def add_image(self, alt: str, url: str, title: str) -> None:
        """Add an image; the arguments are plain text."""
        self.add_fixed("![")
        self.add_text(alt)
        self.add_fixed("](")
        self.add_destination(url)
        if title:
            self.add_fixed(' "')
            self.add_text(title)
            self.add_fixed('"')
        self.add_fixed(")")

    def add_citation(self, figcaption: str) -> None:
        """Add the citation line, after what the block already holds.

        A citation that is a link is written as the "text (URL)"
        markdown_to_html turns into the link. It reads the URL as text, so
        its symbols are escaped like the text's.
        """
        self._is_in_citation = True
        if self._parts:
            self.add_fixed("\n")
        self.add_fixed(_CITATION_DASH)
        if link := _CITATION_LINK_PATTERN.fullmatch(figcaption):
            self.add_text(f"{html.unescape(link.group(2))} ({html.unescape(link.group(1))})")
        else:
            self.add_nodes(_parse(_normalize_line_breaks(figcaption)))

    def add_nodes(self, nodes: "list[str | _Element]", parent: _Element | None = None) -> None:
        """Add text and elements in order."""
        for index, node in enumerate(nodes):
            if isinstance(node, str):
                self.add_text(node)
            elif node.tag == "br":
                following = nodes[index + 1] if index + 1 < len(nodes) else None
                self._add_line_break(following)
            else:
                self._add_element(node, parent)

    def _add_line_break(self, following: "str | _Element | None") -> None:
        is_dash_line = isinstance(following, str) and _CITATION_LINE_PATTERN.match(following) is not None
        if self._is_in_citation or self._context.is_single_line:
            self.add_fixed(_LINE_BREAK)
        elif self._context.in_quote and is_dash_line:
            self.add_fixed(_LINE_BREAK_BEFORE_DASH)
        else:
            self._add("\n", _LINE_BREAK, self._new_choice(_Kind.LINE_BREAK))

    def _add_element(self, element: _Element, parent: _Element | None) -> None:
        tag = element.tag
        if tag == "img":
            self.add_image(element.alt, element.url, element.title)
            return
        if tag == "a":
            self.add_fixed("[")
            self.add_nodes(element.children, element)
            self.add_fixed("](")
            self.add_destination(element.url)
            self.add_fixed(")")
            return
        if tag == "code":
            if len(element.children) == 1 and isinstance(element.children[0], str):
                # markdown_to_html writes a code span as text, so the safe form is that text (Issue #489)
                code_span = _code_span(element.children[0])
                self._add(code_span, escape_all(code_span), self._new_choice(_Kind.ELEMENT))
                return
            self.add_fixed("<code>")
            self.add_nodes(element.children, element)
            self.add_fixed("</code>")
            return
        if not element.children:
            self.add_fixed(f"<{tag}></{tag}>")
            return
        is_all_of_strong = tag == "em" and parent is not None and parent.tag == "strong" and len(parent.children) == 1
        delimiter = _EM_IN_STRONG_DELIMITER if is_all_of_strong else _DELIMITERS[tag]
        choice = self._new_choice(_Kind.ELEMENT)
        self._add(delimiter, f"<{tag}>", choice)
        self.add_nodes(element.children, element)
        self._add(delimiter, f"</{tag}>", choice)

    def _write(self, plain: set[int], start: int, end: int) -> str:
        """The Markdown of the parts from start to end, the choices in plain written plainly."""
        return "".join(part.plain if part.choice in plain else part.safe for part in self._parts[start:end])

    def _write_block(self, plain: set[int]) -> str:
        """The Markdown of the whole block, its lines escaped by _escape_block_start."""
        if self._context.is_single_line:
            return self._write(plain, 0, len(self._parts))
        lines: list[str] = [""]
        # Whether the line starts with a tag that stands for formatting, not for text
        starts_with_tag = [False]
        for part in self._parts:
            written = part.plain if part.choice in plain else part.safe
            if written == "\n" and not part.is_text:
                lines.append("")
                starts_with_tag.append(False)
                continue
            if not lines[-1]:
                starts_with_tag[-1] = written.startswith("<") and not part.is_text
            lines[-1] += written
        # Later lines continue the paragraph, which such an HTML block cannot interrupt
        lines[0] = _LONE_LINE_BREAK_PATTERN.sub(lambda m: f"{m[1]}&#{ord(m[2])};{m[3]}", lines[0])
        return "\n".join(
            line if is_tag else _escape_block_start(line, self._context.at_column_zero)
            for line, is_tag in zip(lines, starts_with_tag, strict=True)
        )

    def _render_block(self, markdown: str) -> str:
        context = self._context
        lines = markdown.replace("\n", "\n" + context.continuation)
        return str(_parser().render(context.prefix + lines + context.suffix))

    def to_markdown(self) -> str:
        """The Markdown of the block, read by the parser as its fully escaped form is."""
        plain = self._choose(0, len(self._parts), self._write_block, self._render_block)
        if len(self._choices) <= _MAX_CHOICES_AT_ONCE:
            self._add_unneeded(plain)
        return self._write_block(plain)

    def _add_unneeded(self, plain: set[int]) -> None:
        """Add the choices that a choice decided after them made plain too, until none is left.

        Not for a long block, for the reason of _MAX_CHOICES_AT_ONCE; there
        about 3 of 100 backslashes could be left out (random text, 2026-12-02).
        """
        expected = self._render_block(self._write_block(set()))
        is_changed = True
        while is_changed:
            is_changed = False
            for choice in set(range(len(self._choices))) - plain:
                if self._render_block(self._write_block(plain | {choice})) == expected:
                    plain.add(choice)
                    is_changed = True

    def _choose(self, start: int, end: int, write: Callable[[set[int]], str], read: Callable[[str], str]) -> set[int]:
        """The choices between start and end that can be plain without changing how the parts are read.

        A form is accepted only after the parser has read it, so the accepted
        set is right whatever the order is; the order only decides which of
        two symbols stays plain. The later one does: "a\\*b*c".
        """
        inside = {n for n, choice in enumerate(self._choices) if start <= choice.first and choice.last < end}
        if not inside:
            return inside
        expected = read(write(set()))
        if read(write(inside)) == expected:
            return inside

        candidates = inside
        middle = self._find_division(start, end, inside)
        if middle is not None:
            # A part of the block is read without its surroundings here, so
            # what it accepts is only a candidate for the whole
            decided = self._choose_part(start, middle) | self._choose_part(middle, end)
            crossing = {n for n in inside if self._choices[n].first < middle <= self._choices[n].last}
            candidates = decided | crossing

        accepted: set[int] = set()

        def accept(group: list[int], is_rejected: bool = False) -> bool:
            """Accept what can be of group, and tell whether it was all of it."""
            if not group:
                return True
            if not is_rejected and read(write(accepted.union(group))) == expected:
                accepted.update(group)
                return True
            if len(group) > 1:
                half = len(group) // 2
                # With the later half accepted, the earlier half is the rest of
                # the rejected group, so it need not be read again
                is_later_accepted = accept(group[half:])
                accept(group[:half], is_rejected=is_later_accepted)
            return False

        for kind in _Kind:
            accept(sorted(n for n in candidates if self._choices[n].kind is kind))
        return accepted

    def _choose_part(self, start: int, end: int) -> set[int]:
        return self._choose(
            start, end, lambda plain: self._write(plain, start, end), lambda text: str(_parser().renderInline(text))
        )

    def _find_division(self, start: int, end: int, inside: set[int]) -> int | None:
        """Where to divide a long block, None to decide it at once.

        Not next to a symbol or inside an ASCII word when there is another
        place: "_" in snake_case is read by the letters around it.
        """
        if len(inside) <= _MAX_CHOICES_AT_ONCE:
            return None
        center = (start + end) // 2
        # A quiet place near an end would not shorten the block
        quarter = (end - start) // 4
        central = range(start + quarter, end - quarter)
        quiet = [place for place in central if self._is_quiet(place - 1) and self._is_quiet(place)]
        return min(quiet or central, key=lambda place: abs(place - center))

    def _is_quiet(self, index: int) -> bool:
        part = self._parts[index]
        return part.is_text and part.choice is None


def _normalize_line_breaks(content: str) -> str:
    """Trim each line; "" when there is nothing but line breaks.

    note.com's editor writes an empty paragraph as <p><br></p>, which has no
    Markdown. Any other line break is kept (Issue #450).
    """
    lines = [trim(line) for line in _LINE_BREAK_PATTERN.split(content)]
    return _LINE_BREAK.join(lines) if any(lines) else ""


def inline_to_markdown(content: str, context: InlineContext) -> str:
    """Convert the inline HTML of one block to Markdown.

    Args:
        content: The HTML inside the block's tag.
        context: Where the content stands in the Markdown.

    Returns:
        The Markdown, entities decoded and without the context's prefix,
        suffix and continuation; "" for a block without content.
    """
    block = _Block(context)
    block.add_nodes(_parse(_normalize_line_breaks(content)))
    return block.to_markdown()


def cited_paragraph_to_markdown(content: str, figcaption: str) -> str:
    """Convert the last paragraph of a quote together with the citation line after it.

    They are one paragraph in the Markdown, so a symbol of one could pair
    with a symbol of the other if they were converted apart.

    Args:
        content: The HTML inside the paragraph's tag, "" when the quote does
            not end with a paragraph.
        figcaption: The HTML inside the quote's figcaption.
    """
    nodes = _parse(_normalize_line_breaks(content))
    block = _Block(QUOTE if nodes else _CITATION_ONLY)
    block.add_nodes(nodes)
    block.add_citation(figcaption)
    return block.to_markdown()


def image_to_markdown(alt: str, url: str, caption: str, link: str | None = None) -> str:
    """Convert an image to Markdown, inside a link when link is its URL; the arguments are plain text."""
    block = _Block(InlineContext(is_single_line=True))
    if link is not None:
        block.add_fixed("[")
    block.add_image(alt, url, caption)
    if link is not None:
        block.add_fixed("](")
        block.add_destination(link)
        block.add_fixed(")")
    return block.to_markdown()
