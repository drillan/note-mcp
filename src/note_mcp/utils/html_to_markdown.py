"""HTML to Markdown conversion utility.

Converts note.com HTML format (ProseMirror) back to Markdown.
This is the reverse operation of markdown_to_html.
"""

import html
import re
from collections.abc import Callable

from markdown_it.common.utils import unescapeAll

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.inline_markdown import (
    ALIGNED,
    HEADING,
    LIST_ITEM,
    PARAGRAPH,
    QUOTE,
    THEMATIC_BREAK_PATTERN,
    InlineContext,
    cited_paragraph_to_markdown,
    image_to_markdown,
    inline_to_markdown,
)
from note_mcp.utils.whitespace import trim, trim_end

# Pre-compiled regex patterns for basic elements
# Match <pre><code>...</code></pre> with or without class="codeBlock"
_CODE_BLOCK_PATTERN = re.compile(
    r"<pre[^>]*><code>(.*?)</code></pre>",
    re.DOTALL | re.IGNORECASE,
)
# Match <pre>...</pre> without <code> tag (fallback for some note.com formats)
_PRE_ONLY_PATTERN = re.compile(
    r"<pre[^>]*>(?!<code>)(.*?)</pre>",
    re.DOTALL | re.IGNORECASE,
)
_HEADING_PATTERN = re.compile(
    r"<(h[1-6])[^>]*>(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)
_PARAGRAPH_PATTERN = re.compile(
    r"<p[^>]*>(.*?)</p>",
    re.IGNORECASE | re.DOTALL,
)
_HR_PATTERN = re.compile(r"<hr[^>]*/?>", re.IGNORECASE)

# Patterns for complex elements
_BLOCKQUOTE_FIGURE_PATTERN = re.compile(
    r"<figure[^>]*>\s*<blockquote[^>]*>(.*?)</blockquote>\s*"
    r"<figcaption>(.*?)</figcaption>\s*</figure>",
    re.DOTALL | re.IGNORECASE,
)
_IMAGE_FIGURE_PATTERN = re.compile(
    r'<figure[^>]*>\s*<img[^>]*src="([^"]+)"[^>]*alt="([^"]*)"[^>]*>\s*'
    r"<figcaption>(.*?)</figcaption>\s*</figure>",
    re.DOTALL | re.IGNORECASE,
)
# Alternative pattern for img with alt before src
_IMAGE_FIGURE_PATTERN_ALT = re.compile(
    r'<figure[^>]*>\s*<img[^>]*alt="([^"]*)"[^>]*src="([^"]+)"[^>]*>\s*'
    r"<figcaption>(.*?)</figcaption>\s*</figure>",
    re.DOTALL | re.IGNORECASE,
)
# The attributes of a tag; a quoted value may hold ">"
_ATTRIBUTES = r'(?:[^>"]|"[^"]*")*'
# An image that is a link (Issue #460), the attributes in any order
_LINKED_IMAGE = (
    rf'<a(?={_ATTRIBUTES}\shref="(?P<href>[^"]+)"){_ATTRIBUTES}>\s*'
    rf'<img(?={_ATTRIBUTES}\ssrc="(?P<src>[^"]+)")(?=(?:{_ATTRIBUTES}\salt="(?P<alt>[^"]*)")?)'
    rf'(?=(?:{_ATTRIBUTES}\stitle="(?P<title>[^"]*)")?){_ATTRIBUTES}>\s*</a>'
)
_LINKED_IMAGE_FIGURE_PATTERN = re.compile(
    rf"<figure[^>]*>\s*{_LINKED_IMAGE}\s*<figcaption>(?P<caption>.*?)</figcaption>\s*</figure>",
    re.DOTALL | re.IGNORECASE,
)
# What markdown_to_html wrote before, and still writes in a quote
_LINKED_IMAGE_PARAGRAPH_PATTERN = re.compile(rf"<p(?:\s[^>]*)?>\s*{_LINKED_IMAGE}\s*</p>", re.IGNORECASE)
# An attached file (Issue #462), the attributes in any order
_ATTACHMENT_FIGURE_PATTERN = re.compile(
    rf'<figure(?={_ATTRIBUTES}\sembedded-service="attachment")'
    rf'(?={_ATTRIBUTES}\sembedded-content-key="(?P<key>[^"]+)"){_ATTRIBUTES}>(?P<content>.*?)</figure>',
    re.DOTALL | re.IGNORECASE,
)
_ATTACHMENT_LINK_PATTERN = re.compile(
    rf'<a(?={_ATTRIBUTES}\shref="(?P<href>[^"]+)"){_ATTRIBUTES}>(?P<content>.*?)</a>', re.DOTALL | re.IGNORECASE
)
# Two of these on each side enclose the number of a converted block in its
# placeholder. A Unicode noncharacter, because html.unescape never makes one
# from an entity. One in the input itself is written as _ESCAPED_MARK during
# the conversion: two in a row are then always followed by "x", never by a
# number, so no text is read as a placeholder. The escaped form also starts and
# ends with the mark, because the character beside a symbol decides how the
# symbol is read.
_MARK = chr(0xFDD0)
_ESCAPED_MARK = f"{_MARK}x{_MARK}"
_PLACEHOLDER = _MARK * 2 + "{}" + _MARK * 2
# Boundaries of the paragraphs inside a list item or quote, and the
# placeholders of converted blocks between them, which are kept
_PIECE_SPLIT_PATTERN = re.compile(rf"</?p\b[^>]*>|({_MARK}{{2}}[0-9]+{_MARK}{{2}})", re.IGNORECASE)
_UL_PATTERN = re.compile(r"<ul[^>]*>(.*?)</ul>", re.DOTALL | re.IGNORECASE)
_OL_PATTERN = re.compile(r"<ol[^>]*>(.*?)</ol>", re.DOTALL | re.IGNORECASE)
# Matches the opening tag of a list; used to check that list conversion makes progress
_LIST_OPEN_TAG = re.compile(r"<(?:ul|ol)[\s>]", re.IGNORECASE)
# Characters of the remaining list included in a conversion error
_ERROR_FRAGMENT_LENGTH = 200

# Patterns for inline elements
_LINK_PATTERN = re.compile(
    r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)
_STRONG_PATTERN = re.compile(r"<strong(?:\s[^>]*)?>(.*?)</strong>", re.DOTALL | re.IGNORECASE)
_EM_PATTERN = re.compile(r"<em(?:\s[^>]*)?>(.*?)</em>", re.DOTALL | re.IGNORECASE)
_INLINE_CODE_PATTERN = re.compile(r"<code(?:\s[^>]*)?>(.*?)</code>", re.DOTALL | re.IGNORECASE)
# note.com's editor uses <s>; <del> and <strike> also mean strikethrough (Issue #420)
_STRIKETHROUGH_PATTERN = re.compile(r"<(s|del|strike)(?:\s[^>]*)?>(.*?)</\1>", re.DOTALL | re.IGNORECASE)

# TOC element pattern (note.com uses TableOfContents class)
# Match elements with class containing "TableOfContents"
_TOC_ELEMENT_PATTERN = re.compile(
    r'<[^>]*class="[^"]*TableOfContents[^"]*"[^>]*>.*?</(?:div|section|nav)>',
    re.DOTALL | re.IGNORECASE,
)
# Also match self-closing or empty TOC elements
_TOC_ELEMENT_SIMPLE_PATTERN = re.compile(
    r'<[^>]*class="[^"]*TableOfContents[^"]*"[^>]*/?>',
    re.IGNORECASE,
)

# note.com stores the TOC as an empty custom element (Issue #295)
_TOC_CUSTOM_ELEMENT_PATTERN = re.compile(
    r"<table-of-contents[^>]*>\s*</table-of-contents>",
    re.IGNORECASE,
)

# Embeds are stored as empty figures carrying the source URL (Issue #295)
_EMBED_FIGURE_PATTERN = re.compile(
    r'<figure[^>]*\sdata-src="([^"]+)"[^>]*>\s*</figure>',
    re.IGNORECASE,
)
# Stock notation is stored as an embed of these URLs (markdown_to_html._block_embed)
_STOCK_JP_URL_PATTERN = re.compile(r"https://money\.note\.com/companies/(\d{4,5})")
_STOCK_US_URL_PATTERN = re.compile(r"https://money\.note\.com/us-companies/([A-Z]+)")

# Text alignment pattern (Issue #40)
# Match <p ... style="text-align: center/right/left" ...> with possible other style properties
_TEXT_ALIGN_P_PATTERN = re.compile(
    r'<p([^>]*style="[^"]*text-align:\s*(center|right|left)[^"]*"[^>]*)>(.*?)</p>',
    re.DOTALL | re.IGNORECASE,
)

# Cleanup patterns
# Only real tags: a "<" followed by a letter or "/". Text "<" is escaped by
# note.com, and the alignment markers "<-" and "->" must survive (Issue #295).
_TAG_PATTERN = re.compile(r"</?[a-zA-Z][^>]*>")
_PLACEHOLDER_PATTERN = re.compile(rf"{_MARK}{{2}}([0-9]+){_MARK}{{2}}")
# A block's placeholder with the indentation and list marker before it, if
# any; the block is indented to sit inside the list item
_PLACEHOLDER_IN_LINE_PATTERN = re.compile(
    rf"(?:^(?P<prefix>[ ]*(?:[-*] |\d+[.)] )?))?{_MARK}{{2}}(?P<index>[0-9]+){_MARK}{{2}}",
    re.MULTILINE,
)
# Markers of a list: the usual one, and the one for a list right after a list
# with the usual one. CommonMark continues a list over a blank line unless its
# bullet or its number's delimiter changes (Issue #331).
_BULLETS = ("-", "*")
_ORDERED_DELIMITERS = (".", ")")
_QUOTE_PREFIX = "> "
_UUID_ATTR_PATTERN = re.compile(
    r'\s(?:name|id)="[a-f0-9-]{36}"',
    re.IGNORECASE,
)


def _strip_fence_markers(code: str) -> str:
    """Strip fence markers from code block content.

    Handles various formats:
    - ```python\\ncode\\n```
    - ```\\ncode\\n```
    - code with fence markers at boundaries
    """
    # Remove opening fence marker (``` or ```language)
    if code.startswith("```"):
        # Find the end of the first line (after language identifier)
        newline_pos = code.find("\n")
        if newline_pos != -1:
            code = code[newline_pos + 1 :]
        else:
            # No newline, remove just the opening ``` and optional language
            first_word_end = 3  # Skip ```
            while first_word_end < len(code) and code[first_word_end].isalnum():
                first_word_end += 1
            code = code[first_word_end:]

    # Remove closing fence marker (```)
    code = trim_end(code)
    if code.endswith("```"):
        code = code[:-3]

    return trim(code)


def _block_extractor(blocks: list[str], convert: Callable[[re.Match[str]], str]) -> Callable[[re.Match[str]], str]:
    """A replacement function that keeps convert's Markdown in blocks and returns its placeholder.

    The Markdown is restored at the very end, after tags are stripped and
    entities decoded, so "<" and ">" in code survive (Issue #295) and a
    figure inside a list item is not escaped as the item's text (Issue #449).
    """

    def extract(match: re.Match[str]) -> str:
        blocks.append(convert(match))
        return f"\n\n{_PLACEHOLDER.format(len(blocks) - 1)}\n\n"

    return extract


def _convert_code_block(match: re.Match[str]) -> str:
    """Convert a code block to a fenced one."""
    # Remove any remaining fence markers (``` at start/end)
    code = _strip_fence_markers(html.unescape(match.group(1)))
    return f"```\n{code}\n```"


def _split_pieces(content: str) -> list[str]:
    """The paragraphs and block placeholders of a list item or quote, in order."""
    return [piece for piece in _PIECE_SPLIT_PATTERN.split(content) if piece and trim(piece)]


def _to_markdown(content: str, context: InlineContext) -> str:
    """Inline HTML as Markdown with "&", "<" and ">" encoded.

    Tags are stripped from the whole text later, and entities decoded last.
    """
    return html.escape(inline_to_markdown(content, context), quote=False)


def _convert_text_align_paragraph(match: re.Match[str]) -> str:
    """Convert text-aligned paragraph to Markdown format with alignment markers.

    Args:
        match: Regex match with groups (attrs, alignment, content)

    Returns:
        Markdown with alignment markers:
        - center: ->text<-
        - right: ->text
        - left: <-text
    """
    alignment = match.group(2).lower()
    content = _to_markdown(match.group(3), ALIGNED[alignment])
    if not content:
        # An empty paragraph is dropped; "-><-" would be read as the text "<-"
        return "\n\n"

    alignment_formats = {
        "center": f"->{content}<-\n\n",
        "right": f"->{content}\n\n",
        "left": f"<-{content}\n\n",
    }
    return alignment_formats.get(alignment, f"{content}\n\n")


def _convert_embed_figure(match: re.Match[str]) -> str:
    """Convert an embed figure to its URL line, or a stock embed to stock notation."""
    url = html.unescape(match.group(1))
    if jp := _STOCK_JP_URL_PATTERN.fullmatch(url):
        return f"^{jp.group(1)}"
    if us := _STOCK_US_URL_PATTERN.fullmatch(url):
        return f"${us.group(1)}"
    # markdown_to_html decodes a character reference in the line (Issue #262).
    # Not html.unescape, which also decodes "&copy=" without a semicolon
    return url if unescapeAll(url) == url else url.replace("&", "&amp;")


def _convert_attachment_figure(match: re.Match[str]) -> str:
    """Convert the figure of an attached file to one line of HTML, which markdown_to_html keeps as it is.

    Markdown has no notation for an attachment. note.com shows the card for
    the key alone (dev account, 2026-12-02, Issue #462); the link tells the
    reader of the Markdown which file it is.
    """
    link = _ATTACHMENT_LINK_PATTERN.search(match["content"])
    line = ""
    if link is not None:
        # note.com's own HTML has the name in <strong>, followed by the size and other text
        name = _STRONG_PATTERN.search(link["content"])
        text = html.unescape(_TAG_PATTERN.sub("", name.group(1) if name else link["content"]))
        # A blank line would end the HTML block
        text = html.escape(" ".join(trim(text).splitlines()), quote=False)
        line = f'<a href="{link["href"]}">{text}</a>'
    return f'<figure embedded-service="attachment" embedded-content-key="{match["key"]}">{line}</figure>'


def _restore_blocks(markdown: str, blocks: list[str]) -> str:
    """Put blocks back in place of their placeholders.

    A block that starts a list item is indented under the item's marker, so
    it stays inside the item. A block inside a heading or aligned paragraph
    stands in the middle of its line.
    """

    def restore(match: re.Match[str]) -> str:
        prefix = match.group("prefix") or ""
        block = blocks[int(match.group("index"))]
        indent = " " * len(prefix)
        return prefix + block.replace("\n", "\n" + indent)

    return _PLACEHOLDER_IN_LINE_PATTERN.sub(restore, markdown)


def _convert_heading(match: re.Match[str]) -> str:
    """Convert heading to Markdown format."""
    level = int(match.group(1)[1])  # h1 -> 1, h2 -> 2, etc.
    text = _to_markdown(match.group(2), HEADING)
    return f"{'#' * level} {text}\n\n"


def _convert_paragraph(match: re.Match[str]) -> str:
    """Convert paragraph to Markdown format."""
    pieces = [
        piece if _PLACEHOLDER_PATTERN.fullmatch(piece) else _to_markdown(piece, PARAGRAPH)
        for piece in _split_pieces(match.group(1))
    ]
    return "\n\n".join(pieces) + "\n\n"


def _has_content(content: str) -> bool:
    """Whether anything but tags, spaces, tabs and newlines is in the HTML."""
    return bool(trim(_TAG_PATTERN.sub("", content)))


def _quote_lines(markdown: str) -> str:
    """Put the quote marker before each line; "" stays empty."""
    if not markdown:
        return ""
    return "\n".join(trim_end(_QUOTE_PREFIX + line) for line in markdown.split("\n"))


def _blockquote_converter(blocks: list[str]) -> Callable[[re.Match[str]], str]:
    """A function that converts a blockquote figure, its code blocks taken from blocks."""

    def convert_piece(piece: str, figcaption: str) -> str:
        """Convert a paragraph or placeholder, followed by the citation line if figcaption is not empty."""
        if placeholder := _PLACEHOLDER_PATTERN.fullmatch(piece):
            block = blocks[int(placeholder.group(1))]
            return f"{block}\n{cited_paragraph_to_markdown('', figcaption)}" if figcaption else block
        return cited_paragraph_to_markdown(piece, figcaption) if figcaption else inline_to_markdown(piece, QUOTE)

    def convert_body(content: str, figcaption: str) -> str:
        # (HTML, whether it is the inside of a nested quote)
        pieces: list[tuple[str, bool]] = []
        position = 0
        for nested, start, end in _find_matching_tags(content, "blockquote"):
            pieces += [(piece, False) for piece in _split_pieces(content[position:start])]
            pieces.append((nested, True))
            position = end
        pieces += [(piece, False) for piece in _split_pieces(content[position:])]
        # Pieces without content are left out, so the citation follows the last one with content
        pieces = [piece for piece in pieces if _has_content(piece[0])]
        if not pieces:
            return cited_paragraph_to_markdown("", figcaption) if figcaption else ""

        converted: list[str] = []
        for number, (piece, is_nested) in enumerate(pieces, start=1):
            citation = figcaption if number == len(pieces) else ""
            converted.append(
                _quote_lines(convert_body(piece, citation)) if is_nested else convert_piece(piece, citation)
            )
        # An empty quote line separates the paragraphs (Issue #409)
        return "\n\n".join(converted)

    def convert(match: re.Match[str]) -> str:
        return _quote_lines(convert_body(match.group(1), trim(match.group(2))))

    return convert


def _caption_text(caption: str) -> str:
    """The text of an image's caption, for the image's title.

    A title is text only: formatting in the caption is written with its
    Markdown delimiters and stays as text.
    """
    return html.unescape(trim(_TAG_PATTERN.sub("", _convert_inline_elements(caption))))


def _convert_image_figure(match: re.Match[str], alt_first: bool = False) -> str:
    """Convert image figure to Markdown format."""
    if alt_first:
        alt, src, caption = match.groups()
    else:
        src, alt, caption = match.groups()
    return image_to_markdown(html.unescape(alt), html.unescape(src), _caption_text(caption))


def _linked_image_to_markdown(match: re.Match[str], caption: str) -> str:
    """Convert the _LINKED_IMAGE of the match; caption is plain text."""
    return image_to_markdown(
        html.unescape(match["alt"] or ""), html.unescape(match["src"]), caption, link=html.unescape(match["href"])
    )


def _convert_linked_image_figure(match: re.Match[str]) -> str:
    """Convert the figure of a linked image to Markdown format."""
    return _linked_image_to_markdown(match, _caption_text(match["caption"]))


def _convert_linked_image_paragraph(match: re.Match[str]) -> str:
    """Convert a paragraph of a linked image alone, whose caption is the image's title."""
    return _linked_image_to_markdown(match, html.unescape(match["title"] or ""))


def _sub_outside_list_items(pattern: re.Pattern[str], convert: Callable[[re.Match[str]], str], content: str) -> str:
    """pattern.sub on the parts of the HTML outside <li>."""
    parts: list[str] = []
    position = 0
    for _, start, end in _find_matching_tags(content, "li"):
        parts += [pattern.sub(convert, content[position:start]), content[start:end]]
        position = end
    return "".join([*parts, pattern.sub(convert, content[position:])])


def _find_matching_tags(
    html_content: str,
    tag_name: str,
) -> list[tuple[str, int, int]]:
    """Find all top-level matching tag pairs with proper nesting support.

    Args:
        html_content: HTML string to search
        tag_name: Tag name to find (e.g., "li", "ul")

    Returns:
        List of (content, start_pos, end_pos) tuples for each match
    """
    results: list[tuple[str, int, int]] = []
    open_tag = f"<{tag_name}"
    close_tag = f"</{tag_name}>"
    pos = 0

    while pos < len(html_content):
        # Find opening tag
        tag_start = html_content.find(open_tag, pos)
        if tag_start == -1:
            break

        # Find the > that closes the opening tag
        tag_end = html_content.find(">", tag_start)
        if tag_end == -1:
            break

        # Track depth to find matching close tag
        depth = 1
        search_pos = tag_end + 1

        while depth > 0 and search_pos < len(html_content):
            next_open = html_content.find(open_tag, search_pos)
            next_close = html_content.find(close_tag, search_pos)

            if next_close == -1:
                break

            if next_open != -1 and next_open < next_close:
                depth += 1
                search_pos = next_open + len(open_tag)
            else:
                depth -= 1
                if depth == 0:
                    content = html_content[tag_end + 1 : next_close]
                    results.append((content, tag_start, next_close + len(close_tag)))
                search_pos = next_close + len(close_tag)

        pos = search_pos

    return results


def _find_matching_li_tags(html_content: str) -> list[str]:
    """Find all top-level <li> elements, properly handling nested lists."""
    return [content for content, _, _ in _find_matching_tags(html_content, "li")]


def _choose_list_symbol(ordered: bool, previous: str | None) -> str:
    """The bullet or number delimiter of a list, changed when the list right before it has the usual one.

    previous is the symbol of the list right before it in the Markdown, None
    when something else comes before it.
    """
    usual, other = _ORDERED_DELIMITERS if ordered else _BULLETS
    return other if previous == usual else usual


def _convert_list(html_content: str, symbol: str, indent: str = "") -> str:
    """Convert list to Markdown format with nested list support.

    An item's later lines, paragraphs and nested lists are indented to the
    column of its content, the width of its marker: 2 for "- ", 3 for "1. ",
    4 for "10. ". Indented by 2 for every marker, an ordered item's later
    paragraphs and nested lists left the item (Issue #415).

    Args:
        html_content: HTML content of list
        symbol: The bullet of an unordered list, or the delimiter after the
            numbers of an ordered one (_choose_list_symbol)
        indent: The indentation of the list's markers, the content column of
            the item holding it ("" at top level)

    Returns:
        Markdown formatted list
    """
    lines: list[str] = []
    ordered = symbol in _ORDERED_DELIMITERS
    counter = 1

    # Use proper tag matching instead of regex
    li_contents = _find_matching_li_tags(html_content)

    for li_content in li_contents:
        nested_lists = sorted(
            [(start, end, False) for _, start, end in _find_matching_tags(li_content, "ul")]
            + [(start, end, True) for _, start, end in _find_matching_tags(li_content, "ol")]
        )
        # The item's own content is everything outside its nested lists. note.com
        # may store it without a <p> (<li>text<p></p>, Issue #295), so empty
        # paragraphs are skipped rather than taken as the item's text.
        own_content = li_content
        for start, end, _ in reversed(nested_lists):
            own_content = own_content[:start] + own_content[end:]
        marker = f"{counter}{symbol} " if ordered else f"{symbol} "
        content_indent = indent + " " * len(marker)
        pieces = [
            piece if _PLACEHOLDER_PATTERN.fullmatch(piece) else _to_markdown(piece, LIST_ITEM)
            for piece in _split_pieces(own_content)
        ]
        text = ("\n\n" + content_indent).join(piece.replace("\n", "\n" + content_indent) for piece in pieces if piece)
        # "**" is no block on its own, but "* **" is a thematic break (Issue #331)
        if THEMATIC_BREAK_PATTERN.match(marker + html.unescape(text.partition("\n")[0])):
            text = "\\" + text

        # Add list item
        if text:  # Only add if there's text content
            lines.append(f"{indent}{marker}{text}")
            if ordered:
                counter += 1

        # Process nested lists in document order. The item's own content is
        # already written, so they are all adjacent in the Markdown.
        previous_symbol: str | None = None
        for start, end, nested_ordered in nested_lists:
            nested_html = li_content[start:end]
            inner = nested_html[nested_html.index(">") + 1 : nested_html.rindex("<")]
            nested_symbol = _choose_list_symbol(nested_ordered, previous_symbol)
            nested_md = trim_end(_convert_list(inner, symbol=nested_symbol, indent=content_indent))
            lines.append(nested_md)
            if nested_md:
                previous_symbol = nested_symbol

    return "\n".join(lines) + "\n"


def _find_matching_tag_content(html_content: str, tag_name: str) -> tuple[str, int, int] | None:
    """Find the content of a tag, properly handling nested same-name tags.

    Returns (content, start_pos, end_pos) or None if not found.
    """
    results = _find_matching_tags(html_content, tag_name)
    return results[0] if results else None


def _convert_all_lists(html_content: str) -> str:
    """Convert all lists in the HTML content, properly handling nesting.

    Each pass replaces the first top-level list (with its nested lists).
    There is no cap on the number of lists (Issue #282): a cap silently
    dropped every list after the 100th.

    Raises:
        NoteAPIError: CONVERSION_FAILED if a pass does not reduce the number
            of lists, with the position and fragment of the remaining list.
    """
    result = html_content
    # The last list with any item, and where its Markdown ends in result
    previous_symbol: str | None = None
    previous_end = 0

    while True:
        lists_before = len(_LIST_OPEN_TAG.findall(result))
        # Try to find a ul or ol
        ul_match = _find_matching_tag_content(result, "ul")
        ol_match = _find_matching_tag_content(result, "ol")

        # Find which one comes first
        if ul_match is None and ol_match is None:
            break

        if ul_match is not None and (ol_match is None or ul_match[1] < ol_match[1]):
            (content, start, end), ordered = ul_match, False
        elif ol_match is not None:
            (content, start, end), ordered = ol_match, True
        # The blank line ends the list; without it the next block is read as
        # a lazy continuation of the last item (Issue #328)
        # Converted rather than compared with "": an empty paragraph between two
        # lists is dropped later, which makes them adjacent (Issue #331)
        is_adjacent = not trim(_convert_outside_lists(result[previous_end:start]))
        symbol = _choose_list_symbol(ordered, previous_symbol if is_adjacent else None)
        md = _convert_list(content, symbol=symbol) + "\n"
        result = result[:start] + md + result[end:]
        if md.strip():
            previous_symbol = symbol
            previous_end = start + len(md)

        if len(_LIST_OPEN_TAG.findall(result)) >= lists_before:
            remaining = _LIST_OPEN_TAG.search(result)
            position = remaining.start() if remaining else -1
            fragment = result[position : position + _ERROR_FRAGMENT_LENGTH]
            raise NoteAPIError(
                code=ErrorCode.CONVERSION_FAILED,
                message=f"リストの変換が進みません（位置 {position}）: {fragment}",
                details={"position": position, "fragment": fragment},
            )

    return result


def _convert_link(match: re.Match[str]) -> str:
    """Convert link to Markdown format."""
    url = match.group(1)
    text = trim(match.group(2))
    return f"[{text}]({url})"


def _convert_inline_elements(text: str) -> str:
    """Convert inline elements to Markdown format."""
    result = text

    # Links
    result = _LINK_PATTERN.sub(_convert_link, result)

    # Bold
    result = _STRONG_PATTERN.sub(r"**\1**", result)

    # Italic
    result = _EM_PATTERN.sub(r"*\1*", result)

    # Strikethrough
    result = _STRIKETHROUGH_PATTERN.sub(r"~~\2~~", result)

    # Inline code (must be after code block extraction to avoid false matches)
    return _INLINE_CODE_PATTERN.sub(r"`\1`", result)


def _convert_outside_lists(html_content: str) -> str:
    """Convert what is left once the lists are converted, and strip the remaining tags.

    Entities are left encoded, so a tag written as text (&lt;tag&gt;) is kept.
    """
    # 水平線
    result = _HR_PATTERN.sub("\n---\n\n", html_content)

    # テキスト配置を持つ段落（通常の段落変換より先に処理）
    result = _TEXT_ALIGN_P_PATTERN.sub(_convert_text_align_paragraph, result)

    # 段落（中のインライン要素もここで変換する）
    result = _PARAGRAPH_PATTERN.sub(_convert_paragraph, result)

    # 段落の外に残ったインライン要素（リンク、太字、斜体、インラインコード）
    result = _convert_inline_elements(result)

    # UUID属性削除（残存する場合のクリーンアップ）
    result = _UUID_ATTR_PATTERN.sub("", result)

    # 残存するHTMLタグを削除
    return _TAG_PATTERN.sub("", result)


def html_to_markdown(html_content: str) -> str:
    """Convert note.com HTML to Markdown.

    Args:
        html_content: HTML string from note.com editor (ProseMirror format)

    Returns:
        Markdown formatted text
    """
    if not trim(html_content):
        return ""

    # Markdown of the code blocks and figures (local, so thread-safe)
    blocks: list[str] = []

    # 入力にある目印の文字を、プレースホルダーと読まれない形にする（最後に戻す）
    result = html_content.replace(_MARK, _ESCAPED_MARK)

    # 1. コードブロック（プレースホルダーで保護）
    result = _CODE_BLOCK_PATTERN.sub(_block_extractor(blocks, _convert_code_block), result)
    # Also handle <pre> without <code> tag (some note.com formats)
    result = _PRE_ONLY_PATTERN.sub(_block_extractor(blocks, _convert_code_block), result)

    # 2. TOC要素を[TOC]マーカーに変換
    result = _TOC_ELEMENT_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_ELEMENT_SIMPLE_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_CUSTOM_ELEMENT_PATTERN.sub("[TOC]\n\n", result)

    # 3. figure要素（添付、埋め込み、image、blockquote。プレースホルダーで保護）
    # 引用の中の画像を引用の変換で落とさないため、blockquote は最後
    result = _ATTACHMENT_FIGURE_PATTERN.sub(_block_extractor(blocks, _convert_attachment_figure), result)
    result = _EMBED_FIGURE_PATTERN.sub(_block_extractor(blocks, _convert_embed_figure), result)
    result = _IMAGE_FIGURE_PATTERN.sub(_block_extractor(blocks, _convert_image_figure), result)
    result = _IMAGE_FIGURE_PATTERN_ALT.sub(
        _block_extractor(blocks, lambda m: _convert_image_figure(m, alt_first=True)), result
    )
    result = _LINKED_IMAGE_FIGURE_PATTERN.sub(_block_extractor(blocks, _convert_linked_image_figure), result)
    result = _sub_outside_list_items(
        _LINKED_IMAGE_PARAGRAPH_PATTERN, _block_extractor(blocks, _convert_linked_image_paragraph), result
    )
    result = _BLOCKQUOTE_FIGURE_PATTERN.sub(_block_extractor(blocks, _blockquote_converter(blocks)), result)

    # 4. 見出し
    result = _HEADING_PATTERN.sub(_convert_heading, result)

    # 5. リスト（ネスト対応 - 適切なタグマッチングを使用）
    result = _convert_all_lists(result)

    # 6. 水平線・インライン要素・段落（残ったHTMLタグはここで削除）
    result = _convert_outside_lists(result)

    # === 最終処理 ===

    # HTMLエンティティデコード（タグの削除より後に行い、ユーザーコンテンツ内の &lt;tag&gt; を保護する）
    result = html.unescape(result)

    # 連続する空行を正規化（コードブロックの中の空行は保つため、復元より前に行う）
    result = trim(re.sub(r"\n{3,}", "\n\n", result))

    # プレースホルダー復元（コードブロックとfigure）
    result = _restore_blocks(result, blocks)
    return result.replace(_ESCAPED_MARK, _MARK)
