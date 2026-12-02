"""HTML to Markdown conversion utility.

Converts note.com HTML format (ProseMirror) back to Markdown.
This is the reverse operation of markdown_to_html.
"""

import html
import re
from collections.abc import Callable

from note_mcp.models import ErrorCode, NoteAPIError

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
_BR_PATTERN = re.compile(r"<br\s*/?>", re.IGNORECASE)
_FIGCAPTION_LINK_PATTERN = re.compile(
    r'<a\s+href="([^"]+)"[^>]*>([^<]+)</a>',
    re.IGNORECASE,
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
# Boundaries of the paragraphs inside a list item
_PARAGRAPH_SPLIT_PATTERN = re.compile(r"</?p\b[^>]*>", re.IGNORECASE)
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
_STRONG_PATTERN = re.compile(r"<strong>(.*?)</strong>", re.DOTALL | re.IGNORECASE)
_EM_PATTERN = re.compile(r"<em>(.*?)</em>", re.DOTALL | re.IGNORECASE)
_INLINE_CODE_PATTERN = re.compile(r"<code>(.*?)</code>", re.DOTALL | re.IGNORECASE)
# note.com's editor uses <s>; <del> and <strike> also mean strikethrough (Issue #420)
_STRIKETHROUGH_PATTERN = re.compile(r"<(s|del|strike)>(.*?)</\1>", re.DOTALL | re.IGNORECASE)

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
# A code block placeholder at the start of a line, optionally after a list
# marker; the code block is indented to sit inside the list item
_CODE_PLACEHOLDER_LINE_PATTERN = re.compile(
    r"^(?P<prefix>[ ]*(?:[-*] |\d+[.)] )?)__CODE_BLOCK_(?P<index>\d+)__$",
    re.MULTILINE,
)
# Markers of a list: the usual one, and the one for a list right after a list
# with the usual one. CommonMark continues a list over a blank line unless its
# bullet or its number's delimiter changes (Issue #331).
_BULLETS = ("-", "*")
_ORDERED_DELIMITERS = (".", ")")
_THEMATIC_BREAK_PATTERN = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
# Starts of a Markdown line that CommonMark reads as a block; a line of text
# starting so gets a backslash before its first character (Issue #415)
_BLOCK_START_PATTERNS = (
    re.compile(r"[-+*](?:[ \t]|$)"),  # bullet list item
    re.compile(r">"),  # blockquote
    re.compile(r"#{1,6}(?:[ \t]|$)"),  # ATX heading
    _THEMATIC_BREAK_PATTERN,
    re.compile(r"(?:=+|-+)[ \t]*$"),  # setext heading underline
    re.compile(r"`{3,}|~{3,}"),  # code fence
    re.compile(r"<[/!?a-zA-Z]"),  # HTML block (not "<-", the left alignment notation)
    re.compile(r"\[[^\]]+\]:"),  # link reference definition
)
# An ordered list marker; escaped by a backslash before its delimiter
_ORDERED_MARKER_PATTERN = re.compile(r"\d{1,9}[.)](?:[ \t]|$)")
_URL_PREFIXES = ("http://", "https://")
# Where the backslash goes in a line that may still start with tags: before
# the delimiter of an ordered marker, or before the colon of a URL ("\h" is
# not an escape, so a URL cannot get it before its first character)
_ORDERED_ESCAPE_POINT = re.compile(r"(?:<[^>]*>)*\d{1,9}(?=[.)])")
_URL_ESCAPE_POINT = re.compile(r"(?:<[^>]*>)*https?(?=:)")
# Joins the lines of an aligned paragraph: the notation is one line, so the
# <br> stays HTML. An entity, because tags are stripped before entities are
# decoded (Issue #415).
_ALIGNED_LINE_BREAK = "&lt;br&gt;"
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
    code = code.rstrip()
    if code.endswith("```"):
        code = code[:-3]

    return code.strip()


def _create_code_block_extractor(code_blocks: list[str]) -> Callable[[re.Match[str]], str]:
    """Create a code block extractor closure with local storage.

    Args:
        code_blocks: List to store extracted code blocks (mutated in place)

    Returns:
        A function that extracts code blocks and returns placeholders
    """

    def extract_code_block(match: re.Match[str]) -> str:
        """Extract code block and replace with placeholder."""
        code = match.group(1)
        code = html.unescape(code)
        # Remove any remaining fence markers (``` at start/end)
        code = _strip_fence_markers(code)
        code_blocks.append(f"```\n{code}\n```")
        # Restored at the very end, after tags are stripped and entities
        # decoded, so "<" and ">" in code survive (Issue #295)
        return f"__CODE_BLOCK_{len(code_blocks) - 1}__\n\n"

    return extract_code_block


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
    # markdown_to_html reads the notation's content as inline only, so its
    # lines need no escaping
    content = _ALIGNED_LINE_BREAK.join(_split_line_breaks(match.group(3)))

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
        return f"^{jp.group(1)}\n\n"
    if us := _STOCK_US_URL_PATTERN.fullmatch(url):
        return f"${us.group(1)}\n\n"
    return f"{url}\n\n"


def _restore_code_blocks(markdown: str, code_blocks: list[str]) -> str:
    """Put code blocks back in place of their placeholders.

    A code block that starts a list item is indented under the item's marker,
    so the fence stays inside the item.
    """

    def restore(match: re.Match[str]) -> str:
        prefix = match.group("prefix")
        block = code_blocks[int(match.group("index"))]
        indent = " " * len(prefix)
        return prefix + block.replace("\n", "\n" + indent)

    return _CODE_PLACEHOLDER_LINE_PATTERN.sub(restore, markdown)


def _convert_heading(match: re.Match[str]) -> str:
    """Convert heading to Markdown format."""
    level = int(match.group(1)[1])  # h1 -> 1, h2 -> 2, etc.
    text = match.group(2).strip()
    return f"{'#' * level} {text}\n\n"


def _insert_backslash(line: str, escape_point: re.Pattern[str]) -> str:
    """Put a backslash at the end of escape_point's match at the start of line.

    Raises:
        NoteAPIError: CONVERSION_FAILED if escape_point does not match, which
            means the line's markup hides the character to escape.
    """
    match = escape_point.match(line)
    if match is None:
        raise NoteAPIError(
            code=ErrorCode.CONVERSION_FAILED,
            message=f"行の先頭の記号をエスケープする位置が見つかりません: {line[:_ERROR_FRAGMENT_LENGTH]}",
            details={"line": line[:_ERROR_FRAGMENT_LENGTH]},
        )
    return line[: match.end()] + "\\" + line[match.end() :]


def _escape_block_start(line: str, at_column_zero: bool) -> str:
    """Escape a line of text whose Markdown would be read as a block (Issue #415).

    The line may still hold inline tags and entities; it is judged by the text
    it becomes in the Markdown. A backslash before an ASCII punctuation
    character is dropped by markdown_to_html, so the HTML keeps the text.

    CommonMark's block markers are escaped wherever the line is. The line
    notations of markdown_to_html ([TOC], alignment, stock notation, embed
    URLs) are escaped only when at_column_zero: in a list item or quote they
    are not read as notations, and a backslash there would only make the
    Markdown harder to read and edit.
    """
    # Not imported at module level: markdown_to_html imports note_mcp.api,
    # whose articles module imports this module, so a module-level import
    # fails when this module is imported first
    from note_mcp.utils.markdown_to_html import is_notation_line

    text = html.unescape(_TAG_PATTERN.sub("", _convert_inline_elements(line)))
    if _ORDERED_MARKER_PATTERN.match(text):
        return _insert_backslash(line, _ORDERED_ESCAPE_POINT)
    is_notation = at_column_zero and is_notation_line(text)
    if is_notation and text.startswith(_URL_PREFIXES):
        return _insert_backslash(line, _URL_ESCAPE_POINT)
    if is_notation or any(pattern.match(text) for pattern in _BLOCK_START_PATTERNS):
        return "\\" + line
    return line


def _split_line_breaks(content: str, strip_tags: bool = False) -> list[str]:
    """The lines between <br>, each stripped (after removing its tags when strip_tags), empty ones dropped."""
    lines = [(_TAG_PATTERN.sub("", line) if strip_tags else line).strip() for line in _BR_PATTERN.split(content)]
    return [line for line in lines if line]


def _line_breaks_to_newlines(content: str, continuation_indent: str, strip_tags: bool = False) -> str:
    """Turn each <br> into a line break, the Markdown markdown_to_html turns back into <br> (Issue #335).

    continuation_indent goes before every line after the first, so a list
    item's or quote's lines stay inside it; an empty one means the lines
    start at column 0, a top-level paragraph. Every line is escaped by
    _escape_block_start, the first one too.
    """
    lines = _split_line_breaks(content, strip_tags)
    at_column_zero = not continuation_indent
    return ("\n" + continuation_indent).join(_escape_block_start(line, at_column_zero) for line in lines)


def _convert_paragraph(match: re.Match[str]) -> str:
    """Convert paragraph to Markdown format."""
    content = _line_breaks_to_newlines(match.group(1), continuation_indent="")
    return f"{content}\n\n"


def _convert_blockquote_figure(match: re.Match[str]) -> str:
    """Convert blockquote figure to Markdown format."""
    figcaption = match.group(2).strip()

    # An empty quote line separates the paragraphs (Issue #409)
    paragraphs = [
        _line_breaks_to_newlines(piece, _QUOTE_PREFIX) for piece in _PARAGRAPH_SPLIT_PATTERN.split(match.group(1))
    ]
    body = ("\n" + _QUOTE_PREFIX.rstrip() + "\n" + _QUOTE_PREFIX).join(piece for piece in paragraphs if piece)
    quote_lines = [_QUOTE_PREFIX + body] if body else []

    # Add citation if present
    if figcaption:
        # Check for link in figcaption
        link_match = _FIGCAPTION_LINK_PATTERN.search(figcaption)
        if link_match:
            url = link_match.group(1)
            text = link_match.group(2)
            quote_lines.append(f"{_QUOTE_PREFIX}— {text} ({url})")
        else:
            quote_lines.append(f"{_QUOTE_PREFIX}— {figcaption}")

    return "\n".join(quote_lines) + "\n\n"


def _convert_image_figure(match: re.Match[str], alt_first: bool = False) -> str:
    """Convert image figure to Markdown format."""
    if alt_first:
        alt = match.group(1)
        src = match.group(2)
        caption = match.group(3).strip()
    else:
        src = match.group(1)
        alt = match.group(2)
        caption = match.group(3).strip()

    if caption:
        return f'![{alt}]({src} "{caption}")\n\n'
    return f"![{alt}]({src})\n\n"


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
        # Inline elements are converted before the item's other tags are
        # stripped; stripped first, they lost their Markdown and a link its
        # URL (Issue #422). Converted before splitting at <br>, so an element
        # spanning a <br> is converted as in a paragraph.
        pieces = [
            _line_breaks_to_newlines(_convert_inline_elements(piece), content_indent, strip_tags=True)
            for piece in _PARAGRAPH_SPLIT_PATTERN.split(own_content)
        ]
        text = ("\n\n" + content_indent).join(piece for piece in pieces if piece)
        # "**" is no block on its own, but "* **" is a thematic break (Issue #331)
        if _THEMATIC_BREAK_PATTERN.match(marker + html.unescape(text.partition("\n")[0])):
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
            nested_md = _convert_list(inner, symbol=nested_symbol, indent=content_indent).rstrip()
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
        is_adjacent = not _convert_outside_lists(result[previous_end:start]).strip()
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
    text = match.group(2).strip()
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

    # インライン要素（リンク、太字、斜体、インラインコード）
    result = _convert_inline_elements(result)

    # テキスト配置を持つ段落（通常の段落変換より先に処理）
    result = _TEXT_ALIGN_P_PATTERN.sub(_convert_text_align_paragraph, result)

    # 段落（他の要素処理後に適用）
    result = _PARAGRAPH_PATTERN.sub(_convert_paragraph, result)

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
    if not html_content or not html_content.strip():
        return ""

    # Use local storage for code blocks (thread-safe)
    code_blocks: list[str] = []
    extract_code_block = _create_code_block_extractor(code_blocks)

    result = html_content

    # 1. コードブロック（プレースホルダーで保護）
    result = _CODE_BLOCK_PATTERN.sub(extract_code_block, result)
    # Also handle <pre> without <code> tag (some note.com formats)
    result = _PRE_ONLY_PATTERN.sub(extract_code_block, result)

    # 2. TOC要素を[TOC]マーカーに変換
    result = _TOC_ELEMENT_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_ELEMENT_SIMPLE_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_CUSTOM_ELEMENT_PATTERN.sub("[TOC]\n\n", result)

    # 3. figure要素（埋め込み、blockquote、image）
    result = _EMBED_FIGURE_PATTERN.sub(_convert_embed_figure, result)
    result = _BLOCKQUOTE_FIGURE_PATTERN.sub(_convert_blockquote_figure, result)
    result = _IMAGE_FIGURE_PATTERN.sub(lambda m: _convert_image_figure(m, alt_first=False), result)
    result = _IMAGE_FIGURE_PATTERN_ALT.sub(lambda m: _convert_image_figure(m, alt_first=True), result)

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
    result = re.sub(r"\n{3,}", "\n\n", result).strip()

    # プレースホルダー復元（コードブロック）
    return _restore_code_blocks(result, code_blocks)
