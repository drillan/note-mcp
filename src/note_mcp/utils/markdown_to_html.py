"""Markdown to HTML conversion utility.

Uses markdown-it-py for CommonMark-compliant conversion.
"""

import html as html_entities
import re
import uuid
from collections.abc import Callable

from markdown_it import MarkdownIt
from markdown_it.common.normalize_url import normalizeLink, validateLink
from markdown_it.common.utils import escapeHtml, isStrSpace, unescapeAll
from markdown_it.renderer import RendererHTML
from markdown_it.rules_block import StateBlock, heading, lheading, paragraph
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline import StateInline, backtick
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

from note_mcp.api.embeds import (
    generate_embed_html,
    get_embed_service,
    has_dedicated_pattern,
)
from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.cjk_emphasis import tokenize_emphasis, tokenize_strikethrough
from note_mcp.utils.inline_markdown import NOTE_IMAGE_HEIGHT, NOTE_IMAGE_WIDTH, escape_all
from note_mcp.utils.whitespace import DROPPED_CLASS, trim

# Block notations: a whole source line starting at column 0, matched by the
# markdown-it block rule _block_notation (Issue #330).
_TOC_LINE_PATTERN = re.compile(r"\[TOC\]")
# Text alignment (Issue #40). Order matters: center is checked before right,
# because a centered line also matches the right pattern.
_TEXT_ALIGN_LINE_PATTERNS = (
    (re.compile(r"->(.+)<-"), "center"),
    (re.compile(r"->(.+)"), "right"),
    (re.compile(r"<-(.+)"), "left"),
)
_TOC_TOKEN_TYPE = "table_of_contents"
_TOC_ELEMENT = "<table-of-contents></table-of-contents>\n"
# Key in the markdown-it env telling that the first [TOC] has been emitted
_TOC_SEEN_ENV_KEY = "note_mcp_toc_seen"
# Stock notation (Issue #216), a whole source line starting at column 0,
# matched by the markdown-it block rule _block_embed (Issue #333) and
# embedded as the noteマネー URL:
# Japanese stocks: ^5243 (4-5 digit security code)
_STOCK_JP_LINE_PATTERN = re.compile(r"\^(\d{4,5})")
_STOCK_JP_URL = "https://money.note.com/companies/{}"
# US stocks: $GOOG (uppercase ticker)
_STOCK_US_LINE_PATTERN = re.compile(r"\$([A-Z]+)")
_STOCK_US_URL = "https://money.note.com/us-companies/{}"
# A line starting as a URL; "https\://" is text (html_to_markdown writes it so)
_URL_LINE_START_PATTERN = re.compile(r"https?://")
_EMBED_TOKEN_TYPE = "embed"
_LINKED_IMAGE_TOKEN_TYPE = "linked_image"
# Block rules whose content a block notation line ends, as an hr line does
_BLOCK_NOTATION_TERMINATES = ["paragraph", "reference", "blockquote", "list"]
# The same for a heading line, as markdown-it-py registers its heading rule
_HEADING_TERMINATES = ["paragraph", "reference", "blockquote"]

# Note: <li> and <blockquote> are excluded because note.com doesn't add name/id to these tags
_TAG_PATTERN = re.compile(
    r"<(p|h[1-6]|ul|ol|code|hr|div|span|table-of-contents)(\s[^>]*)?>",
    re.IGNORECASE,
)
_PRE_PATTERN = re.compile(r"<pre([^>]*)>(.*?)</pre>", re.DOTALL | re.IGNORECASE)
_IMG_IN_P_PATTERN = re.compile(
    r'<p>\s*<img\s+src="([^"]+)"\s+alt="([^"]*)"(?:\s+title="([^"]*)")?\s*/?\s*>\s*</p>',
    re.IGNORECASE,
)
_LANGUAGE_CLASS_PATTERN = re.compile(r'<code[^>]*class="language-[^"]*"[^>]*>')
# Pattern to match the inline content at the start of a list item: text and
# inline tags up to the first block tag (nested list, code block, ...) or </li>.
# Items already starting with <p> are skipped, ignoring leading whitespace:
# markdown-it emits loose list items as "<li>\n<p>..." (Issue #272). Stopping
# at block tags keeps a nested list and a leading code block outside the <p>,
# which note.com otherwise stores broken (Issue #296).
_LI_CONTENT_PATTERN = re.compile(
    rf"(<li[^>]*>)(?!{DROPPED_CLASS}*<p[\s>])"
    r"((?:[^<]|<(?!/?(?:ul|ol|li|p|pre|blockquote|figure|div|table|hr|h[1-6])\b))*)",
    re.IGNORECASE,
)
# note.com keeps only h2 and h3 and drops other headings with their text
# (dev account, 2026-12-01). Each level maps to the nearest kept one (Issue #296).
_HEADING_TAG_PATTERN = re.compile(r"<(/?)h([1-6])\b", re.IGNORECASE)
_NOTE_HEADING_LEVEL = {"1": "2", "2": "2", "3": "3", "4": "3", "5": "3", "6": "3"}
# Pattern to match blockquote elements and their content
_BLOCKQUOTE_PATTERN = re.compile(
    r"(<blockquote[^>]*>)(.*?)(</blockquote>)",
    re.DOTALL | re.IGNORECASE,
)
# The last paragraph of a quote, also when it ends a list or quote inside the quote
_LAST_PARAGRAPH_PATTERN = re.compile(
    r"<p(?:\s[^>]*)?>(?P<content>(?:(?!</?p[\s>]).)*)</p>(?:\s*</[a-z]+>)*\s*\Z", re.DOTALL | re.IGNORECASE
)
# A line break inside a paragraph, as note.com's editor sends it for Enter and
# Shift+Enter alike (Issue #335). No newline after it: the citation pattern
# looks for "<br>— " before newlines are removed.
_LINE_BREAK = "<br>"
# The break between two lines of the Markdown source, until the citation is
# extracted: a citation may hold a "<br>" of its own (Issue #475)
_SOURCE_LINE_BREAK = "<br source-line>"
# The citation's text in the last line of a quote: an em-dash and whitespace,
# after a line break. Any whitespace may follow the dash, the full-width space
# too, but only as much as needed: the rest is the citation's text (Issue #454).
_CITATION_PATTERN = re.compile(r"(?:<br source-line>|<br>)—\s+?(?P<text>.+)\Z", re.DOTALL | re.IGNORECASE)
# The same in the Markdown source, where the line break is a newline
_CITATION_SOURCE_PATTERN = re.compile(r"(?:\n|<br>)—\s+?(?P<text>[^\n]+)\Z", re.IGNORECASE)
# Pattern to extract URL from citation: "Text (URL)"
# The whitespace before the parenthesis is the separator. When it is space or
# tab, a full-width space before it is part of the text; the one after the
# parenthesis follows the link (Issue #454).
_CITATION_URL_PATTERN = re.compile(rf"^(.+?)(?:{DROPPED_CLASS}+|(?:(?!{DROPPED_CLASS})\s)+)\((\S+)\)(\s*)$")

# A newline between two characters of text
_NEWLINE_IN_TEXT_PATTERN = re.compile(r"(?<=[^>\s])\n(?=[^<\s])")
_FIGURE_TAG_PATTERN = re.compile(r"<(/?)figure[\s>]", re.IGNORECASE)
# A tag, whose quoted attribute values may hold ">"
_WHOLE_TAG_PATTERN = re.compile(r"""</?[a-zA-Z](?:[^>"']|"[^"]*"|'[^']*')*>""")

# The level at which nested content is refused; a list adds two levels, a quote
# one. markdown-it drops the content at its own limit (20 in the commonmark
# preset) without a word (Issue #475). 100 is the limit of its "default" preset:
# with 400, "[" repeated 1000 times raised RecursionError (measured, 2026-12-03).
_MAX_NESTING_LEVEL = 100
# markdown-it's own limit, which applies before any rule is called
_PARSER_MAX_NESTING = _MAX_NESTING_LEVEL + 2
# Characters of the refused line shown in the error
_ERROR_FRAGMENT_LENGTH = 50


def html_transformer(
    pattern: re.Pattern[str],
    transformer: Callable[[re.Match[str]], str],
) -> Callable[[str], str]:
    """Create an HTML transformation function.

    This Higher-Order Function reduces code duplication for pattern-based
    HTML transformations that follow the pattern:
        result = pattern.sub(transform_func, html)

    Args:
        pattern: Compiled regex pattern to match.
        transformer: Function that takes a Match object and returns replacement string.

    Returns:
        Function that applies the transformation to HTML content.

    Example:
        >>> pattern = re.compile(r"<em>(.*?)</em>")
        >>> strong_transformer = html_transformer(pattern, lambda m: f"<strong>{m.group(1)}</strong>")
        >>> strong_transformer("<em>text</em>")
        '<strong>text</strong>'
    """

    def transform(html: str) -> str:
        return pattern.sub(transformer, html)

    return transform


# Pattern to match standalone embed URLs in HTML paragraphs
# Matches: <p name="..." id="...">https://youtube.com/watch?v=xxx</p>
# Uses negative lookbehind to exclude paragraphs inside list items
_STANDALONE_EMBED_URL_IN_HTML_PATTERN = re.compile(
    r'(?<!<li>)<p\s+name="[^"]+"\s+id="[^"]+">(\s*)(https?://[^\s<]+)(\s*)</p>',
    re.IGNORECASE,
)
# Splits HTML at blockquote tags, keeping the tags, to tell the depth of each part
_BLOCKQUOTE_TAG_SPLIT_PATTERN = re.compile(r"(</?blockquote\b[^>]*>)", re.IGNORECASE)


def _convert_standalone_embed_urls(html: str) -> str:
    """Convert the embed URLs left in paragraphs of list items and HTML blocks to figure elements.

    The URLs of top-level paragraphs are embeds already (_embed_paragraphs).
    Of the paragraphs left, only URLs of EMBED_PATTERNS are converted, as
    before Issue #262; any other URL there stays text.

    Paragraphs inside a blockquote, at any depth, are left as text (Issue #336).
    A lookbehind like the one for <li> is not enough there, because other
    paragraphs may come between <blockquote> and the URL paragraph.

    This function should be called after markdown conversion and UUID addition,
    but before code block processing.

    Args:
        html: HTML content with paragraphs containing potential embed URLs.

    Returns:
        HTML with embed URLs converted to figure elements.
    """

    def replace_embed_url(match: re.Match[str]) -> str:
        # The HTML text of the URL; generate_embed_html escapes it again
        url = html_entities.unescape(match.group(2))
        return generate_embed_html(url) if has_dedicated_pattern(url) else match.group(0)

    # Not embedded inside a blockquote: note.com's editor keeps a URL pasted
    # in a quote as text, and an embed sent inside a quote is saved in the
    # draft but removed from the displayed body (dev account, 2026-12-02).
    parts: list[str] = []
    depth = 0
    for part in _BLOCKQUOTE_TAG_SPLIT_PATTERN.split(html):
        if _BLOCKQUOTE_TAG_SPLIT_PATTERN.fullmatch(part):
            depth += -1 if part.startswith("</") else 1
            parts.append(part)
        elif depth == 0:
            parts.append(_STANDALONE_EMBED_URL_IN_HTML_PATTERN.sub(replace_embed_url, part))
        else:
            parts.append(part)
    return "".join(parts)


def _generate_uuid() -> str:
    """Generate a UUID for note.com element IDs."""
    return str(uuid.uuid4())


def _is_link_url(url: str) -> bool:
    """Whether a citation's URL may be a link: the check of Markdown links, and no tag in it."""
    return "<" not in url and validateLink(normalizeLink(url))


def _extract_citation(blockquote_content: str) -> tuple[str, str]:
    """Extract citation from blockquote content.

    Only the last line of the quote is a citation, when it starts with em-dash
    (—) followed by space and another line of the paragraph comes before it.
    Supports optional URL in parentheses: "— Source (https://example.com)"

    Args:
        blockquote_content: HTML content inside <blockquote> tags

    Returns:
        Tuple of (modified_content, figcaption_html):
        - modified_content: blockquote content with citation line removed
        - figcaption_html: HTML for figcaption element content (may be empty)

    Examples:
        >>> _extract_citation("<p>Quote<br>— Source</p>")
        ('<p>Quote</p>', 'Source')
        >>> _extract_citation("<p>Quote<br>— Source (https://example.com)</p>")
        ('<p>Quote</p>', '<a href="https://example.com">Source</a>')
    """
    paragraph = _LAST_PARAGRAPH_PATTERN.search(blockquote_content)
    if not paragraph:
        return blockquote_content, ""

    content = paragraph["content"]
    last_line = max(content.rfind(_SOURCE_LINE_BREAK), 0)
    match = _CITATION_PATTERN.search(content, last_line)
    if not match:
        return blockquote_content, ""

    citation_text = trim(match["text"])
    if not citation_text:
        return blockquote_content, ""

    # Cut by position: the same line may stand elsewhere in the quote (Issue #475)
    offset = paragraph.start("content")
    modified_content = blockquote_content[: offset + match.start()] + blockquote_content[paragraph.end("content") :]

    # Check for URL pattern: "Text (URL)"
    url_match = _CITATION_URL_PATTERN.match(citation_text)
    if url_match and _is_link_url(html_entities.unescape(url_match.group(2))):
        text = trim(url_match.group(1))
        url = url_match.group(2)
        figcaption_html = f'<a href="{url}">{text}</a>{url_match.group(3)}'
    else:
        figcaption_html = citation_text

    return modified_content, figcaption_html


def _wrap_li_content_in_p(html: str) -> str:
    """Wrap list item content in paragraph tags.

    ProseMirror (used by note.com) expects list items to contain
    block content like paragraphs, not just inline text.

    Converts: <li>Item text</li>
    To: <li><p>Item text</p></li>

    Args:
        html: HTML string with list items

    Returns:
        HTML with list item content wrapped in <p> tags
    """

    def wrap_content(match: re.Match[str]) -> str:
        li_open = match.group(1)  # <li ...>
        content = match.group(2)  # inline content before any block tag

        # An item starting with a block (e.g. a code block) gets no paragraph
        if not trim(content):
            return match.group(0)

        return f"{li_open}<p>{trim(content)}</p>"

    return _LI_CONTENT_PATTERN.sub(wrap_content, html)


def _map_headings_to_note_levels(html: str) -> str:
    """Change h1 to h2 and h4-h6 to h3, the heading levels note.com keeps."""
    return _HEADING_TAG_PATTERN.sub(lambda m: f"<{m.group(1)}h{_NOTE_HEADING_LEVEL[m.group(2)]}", html)


def _wrap_in_figure(blockquote_content: str) -> str:
    """Transform blockquote to note.com figure format.

    Args:
        blockquote_content: HTML between the outermost <blockquote> tags,
            nested quotes included.

    Returns:
        Blockquote wrapped in figure element with citation extracted.
    """
    element_id = _generate_uuid()

    # Extract citation if present
    modified_content, figcaption_html = _extract_citation(blockquote_content)

    return (
        f'<figure name="{element_id}" id="{element_id}">'
        f"<blockquote>{modified_content}</blockquote>"
        f"<figcaption>{figcaption_html}</figcaption></figure>"
    )


def _convert_blockquotes_to_note_format(html: str) -> str:
    """Convert blockquotes to note.com figure format.

    note.com expects blockquotes to be wrapped in <figure> elements:
    <figure name="UUID" id="UUID">
      <blockquote><p name="UUID" id="UUID">content</p></blockquote>
      <figcaption>citation</figcaption>
    </figure>

    Citation is extracted from lines starting with em-dash (—):
    - "— Source" becomes <figcaption>Source</figcaption>
    - "— Source (URL)" becomes <figcaption><a href="URL">Source</a></figcaption>

    This format is required for the API to preserve <br> tags inside blockquotes.

    Only the outermost quote is wrapped; a nested quote stays a bare
    <blockquote> inside it (Issue #409). note.com displays a nested quote as
    one quote either way, and an inner <figure> leaves its <figcaption>
    inside the outer <blockquote> (dev account, 2026-12-02). The depth is
    tracked tag by tag, because a non-greedy pattern pairs the outer
    <blockquote> with the inner </blockquote>.

    A quote inside a <figure> written as HTML is not wrapped, or the figure
    would get another one each time the article is saved again (Issue #475).

    Args:
        html: HTML string with blockquotes

    Returns:
        HTML with blockquotes wrapped in figure elements
    """
    parts: list[str] = []
    # Parts inside the current outermost quote, its opening tag first
    quote_parts: list[str] = []
    depth = 0
    figure_depth = 0
    for part in _BLOCKQUOTE_TAG_SPLIT_PATTERN.split(html):
        is_tag = _BLOCKQUOTE_TAG_SPLIT_PATTERN.fullmatch(part) is not None
        if is_tag and part.startswith("</") and depth > 0:
            depth -= 1
            if depth == 0:
                if figure_depth > 0:
                    parts += [*quote_parts, part]
                else:
                    parts.append(_wrap_in_figure("".join(quote_parts[1:])))
                quote_parts = []
                continue
        elif is_tag and not part.startswith("</"):
            depth += 1
        elif depth == 0:
            for closing in _FIGURE_TAG_PATTERN.findall(part):
                figure_depth = max(figure_depth - 1, 0) if closing else figure_depth + 1
        (quote_parts if depth > 0 else parts).append(part)
    # A quote left open (only possible from raw HTML in the Markdown) is kept as written
    return "".join(parts + quote_parts)


def _add_uuid_to_elements(html: str) -> str:
    """Add name attribute (UUID) to HTML elements.

    note.com requires elements to have unique name attributes.
    Note: <pre> tags are handled separately by _convert_code_blocks_to_note_format.
    Note: <li> tags are excluded because note.com doesn't add name to <li> tags.

    Args:
        html: HTML string

    Returns:
        HTML with name attributes added to elements
    """

    def add_uuid(match: re.Match[str]) -> str:
        tag_name = match.group(1)
        attrs = match.group(2) or ""

        # Skip if already has name attribute
        if 'name="' in attrs:
            return match.group(0)

        element_id = _generate_uuid()
        # note.com requires both 'name' and 'id' attributes for proper content handling
        return f'<{tag_name} name="{element_id}" id="{element_id}"{attrs}>'

    return _TAG_PATTERN.sub(add_uuid, html)


def _image_figure(src: str, alt: str, caption: str, href: str | None = None) -> str:
    """The figure note.com expects for an image.

    <figure name="UUID" id="UUID">
      <img src="URL" alt="" width="620" height="457"
           contenteditable="false" draggable="false">
      <figcaption></figcaption>
    </figure>

    With href the image is a link, as note.com's editor writes it (Issue #460).
    The arguments are HTML text.
    """
    element_id = _generate_uuid()
    size = f'width="{NOTE_IMAGE_WIDTH}" height="{NOTE_IMAGE_HEIGHT}"'
    image = f'<img src="{src}" alt="{alt}" {size} contenteditable="false" draggable="false">'
    if href is not None:
        image = f'<a href="{href}" target="_blank" rel="noopener">{image}</a>'
    # note.com requires both 'name' and 'id' attributes for proper content handling
    return f'<figure name="{element_id}" id="{element_id}">{image}<figcaption>{caption}</figcaption></figure>'


def _convert_images_to_note_format(html: str) -> str:
    """Convert standard HTML img tags to note.com figure format (_image_figure).

    Args:
        html: HTML string with standard img tags

    Returns:
        HTML with img tags converted to figure format
    """

    def replace_img(match: re.Match[str]) -> str:
        # titleがなければキャプションは空文字
        return _image_figure(match.group(1), match.group(2), match.group(3) or "")

    return _IMG_IN_P_PATTERN.sub(replace_img, html)


def _convert_code_blocks_to_note_format(html: str) -> str:
    """Convert code blocks to note.com format and handle newlines.

    note.com requires:
    - <pre class="codeBlock"> with name and id attributes
    - <code> without language class
    - Actual newlines preserved inside code blocks
    - Newlines removed from other HTML elements

    Args:
        html: HTML string with code blocks

    Returns:
        HTML with code blocks in note.com format
    """

    def convert_pre_block(match: re.Match[str]) -> str:
        """Convert pre block to note.com format."""
        content = match.group(2)

        # Generate fresh UUIDs for code blocks
        element_id = _generate_uuid()

        # Remove language class from <code> tag
        # markdown-it-py adds class="language-xxx" which note.com doesn't use
        content = _LANGUAGE_CLASS_PATTERN.sub("<code>", content)

        # Build note.com format: <pre name="..." id="..." class="codeBlock">
        # note.com requires both 'name' and 'id' attributes for proper content handling
        return f'<pre name="{element_id}" id="{element_id}" class="codeBlock">{content}</pre>'

    def remove_newlines(text: str) -> str:
        # Inside a tag a newline separates the attributes, and between two
        # characters of text words, so it becomes a space (Issue #475)
        text = _WHOLE_TAG_PATTERN.sub(lambda tag: tag.group().replace("\n", " "), text)
        return _NEWLINE_IN_TEXT_PATTERN.sub(" ", text).replace("\n", "")

    parts: list[str] = []
    position = 0
    for match in _PRE_PATTERN.finditer(html):
        parts += [remove_newlines(html[position : match.start()]), convert_pre_block(match)]
        position = match.end()
    return "".join([*parts, remove_newlines(html[position:])])


def _column_zero_line(state: StateBlock, line_number: int) -> str | None:
    """The source line when its content starts at column 0, else None.

    Column 0 is the scope of the line notations: not indented, not inside a
    list item or after ">".
    """
    pos = state.bMarks[line_number] + state.tShift[line_number]
    if pos > 0 and state.src[pos - 1] != "\n":
        return None
    return state.src[pos : state.eMarks[line_number]]


def _push_paragraph(state: StateBlock, start_line: int, content: str, style: str | None = None) -> None:
    """Push a paragraph of the one source line start_line holding content."""
    state.line = start_line + 1
    paragraph_open = state.push("paragraph_open", "p", 1)
    paragraph_open.map = [start_line, state.line]
    if style is not None:
        paragraph_open.attrSet("style", style)
    inline = state.push("inline", "", 0)
    inline.content = content
    inline.map = [start_line, state.line]
    inline.children = []
    state.push("paragraph_close", "p", -1)


def _block_notation(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it block rule for [TOC] and text alignment lines.

    Matches a line starting at column 0 (_column_zero_line). Registered with
    _BLOCK_NOTATION_TERMINATES, so the line also ends a paragraph, list or
    blockquote right before it instead of joining it as a lazy continuation
    line (Issue #330). Code and HTML blocks never reach it.

    Only the first [TOC] becomes a table of contents; later ones are removed.
    """
    line = _column_zero_line(state, start_line)
    if line is None:
        return False

    if _TOC_LINE_PATTERN.fullmatch(line):
        if silent:
            return True
        state.line = start_line + 1
        if not state.env.get(_TOC_SEEN_ENV_KEY):
            state.env[_TOC_SEEN_ENV_KEY] = True
            token = state.push(_TOC_TOKEN_TYPE, "", 0)
            token.map = [start_line, state.line]
        return True

    for pattern, alignment in _TEXT_ALIGN_LINE_PATTERNS:
        match = pattern.fullmatch(line)
        if match is None:
            continue
        if not silent:
            _push_paragraph(state, start_line, match.group(1), f"text-align: {alignment}")
        return True

    return False


def _embed_url_of_line(line: str) -> str | None:
    """The URL to embed for a stock notation or embed URL line, else None."""
    if match := _STOCK_JP_LINE_PATTERN.fullmatch(line):
        return _STOCK_JP_URL.format(match.group(1))
    if match := _STOCK_US_LINE_PATTERN.fullmatch(line):
        return _STOCK_US_URL.format(match.group(1))
    if _URL_LINE_START_PATTERN.match(line) is None:
        return None
    # Backslash escapes and character references are read as in any Markdown text
    url = unescapeAll(line)
    return url if get_embed_service(url) is not None else None


def is_notation_line(line: str) -> bool:
    """Whether _block_notation or _block_embed reads the line, written at column 0, as a notation.

    html_to_markdown escapes such a line of text so it stays text (Issue #415).
    """
    return (
        _TOC_LINE_PATTERN.fullmatch(line) is not None
        or any(pattern.fullmatch(line) for pattern, _ in _TEXT_ALIGN_LINE_PATTERNS)
        or _embed_url_of_line(line) is not None
    )


def _block_embed(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it block rule for stock notation and embed URL lines.

    Matches a line starting at column 0 (_column_zero_line) that is a stock
    notation (^5243, $GOOG) or a URL get_embed_service knows, and makes it a
    paragraph of the URL alone, which _embed_paragraphs turns into the embed.
    The URL is escaped there, so "__init__" in it is not read as bold.
    Registered with _BLOCK_NOTATION_TERMINATES like _block_notation, so the
    line ends a paragraph, list or blockquote right before it (Issue #333).
    Code and HTML blocks never reach it, so stock notation inside them stays
    text.
    """
    line = _column_zero_line(state, start_line)
    if line is None:
        return False
    url = _embed_url_of_line(line)
    if url is None:
        return False
    if not silent:
        _push_paragraph(state, start_line, escape_all(url))
    return True


def _embed_url_of_paragraph(inline: Token) -> str | None:
    """The URL when the paragraph's content is the text of an embed URL and nothing else, else None."""
    children = inline.children or []
    if any(child.type != "text" for child in children):
        # A link (<URL>), formatting, a line break, ...
        return None
    text = "".join(child.content for child in children).strip()
    return text if get_embed_service(text) is not None else None


def _embed_paragraphs(state: StateCore) -> None:
    """markdown-it core rule replacing a top-level paragraph of a URL alone by an embed token.

    An aligned paragraph keeps its alignment, so its URL stays text (Issue #475).

    Decided on the tokens, not on the HTML, because list items and HTML
    blocks cannot be told apart there (Issue #262). A paragraph between raw
    <blockquote> tags stays text like one in a quote (Issue #336).
    """
    tokens: list[Token] = []
    raw_quote_depth = 0
    position = 0
    while position < len(state.tokens):
        token = state.tokens[position]
        if token.type == "html_block":
            for tag in _BLOCKQUOTE_TAG_SPLIT_PATTERN.findall(token.content):
                raw_quote_depth += -1 if tag.startswith("</") else 1
        if token.type == "paragraph_open" and token.level == 0 and raw_quote_depth == 0 and not token.attrs:
            # paragraph_open, inline, paragraph_close
            url = _embed_url_of_paragraph(state.tokens[position + 1])
            if url is not None:
                tokens.append(Token(_EMBED_TOKEN_TYPE, "figure", 0, attrs={"data-src": url}, map=token.map, block=True))
                position += 3
                continue
        tokens.append(token)
        position += 1
    state.tokens = tokens


def _render_embed(renderer: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType) -> str:
    """Render an embed token as the figure with a placeholder key."""
    return generate_embed_html(str(tokens[idx].attrs["data-src"]))


def _linked_image_of_paragraph(inline: Token) -> list[Token] | None:
    """The link and image tokens when the paragraph is a linked image and nothing else, else None."""
    # Whitespace around an image is dropped, the full-width space too, as in _IMG_IN_P_PATTERN
    children = [child for child in inline.children or [] if child.type != "text" or child.content.strip()]
    if [child.type for child in children] != ["link_open", "image", "link_close"]:
        return None
    return children[:2]


def _linked_image_paragraphs(state: StateCore) -> None:
    """markdown-it core rule replacing a top-level paragraph of a linked image alone (Issue #460).

    An aligned paragraph keeps its alignment, so it is left as it is.
    """
    tokens: list[Token] = []
    position = 0
    while position < len(state.tokens):
        token = state.tokens[position]
        if token.type == "paragraph_open" and token.level == 0 and not token.attrs:
            # paragraph_open, inline, paragraph_close
            linked_image = _linked_image_of_paragraph(state.tokens[position + 1])
            if linked_image is not None:
                tokens.append(
                    Token(_LINKED_IMAGE_TOKEN_TYPE, "figure", 0, children=linked_image, map=token.map, block=True)
                )
                position += 3
                continue
        tokens.append(token)
        position += 1
    state.tokens = tokens


def _render_linked_image(
    renderer: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a linked image token; the link's own title has no place in the figure."""
    link, image = tokens[idx].children or []
    return _image_figure(
        src=escapeHtml(str(image.attrs["src"])),
        alt=escapeHtml(renderer.renderInlineAsText(image.children, options, env)),
        caption=escapeHtml(str(image.attrs["title"])) if "title" in image.attrs else "",
        href=escapeHtml(str(link.attrs["href"])),
    )


def _render_table_of_contents(
    renderer: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render the TOC token as the custom element note.com keeps via API (Issue #117)."""
    return _TOC_ELEMENT


def _render_line_break(
    renderer: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a soft or hard break as the <br> note.com's editor sends (Issue #335).

    Not the "breaks" option: it renders "<br />\\n" under the commonmark
    preset, and turning off xhtmlOut would also change <hr /> and <img />.
    """
    return _LINE_BREAK


def _render_source_line_break(
    renderer: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a soft or hard break so that _extract_citation can tell it from a <br> written as a tag."""
    return _SOURCE_LINE_BREAK


def _escape_citation_urls(state: StateCore) -> None:
    """markdown-it core rule, before the inline content is read: the URL of a citation is no formatting (Issue #475).

    The line is the last one of an outermost quote, where _extract_citation
    makes "text (URL)" a link. A URL in angle brackets is an autolink.
    """
    for position, token in enumerate(state.tokens):
        if token.type != "blockquote_close" or token.level != 0:
            continue
        while state.tokens[position].nesting == -1 and state.tokens[position].type != "paragraph_close":
            position -= 1
        if state.tokens[position].type != "paragraph_close":
            continue
        inline = state.tokens[position - 1]
        # The last source line with the newline before it, if any
        last_line = max(inline.content.rfind("\n"), 0)
        citation = _CITATION_SOURCE_PATTERN.search(inline.content, last_line)
        url_match = _CITATION_URL_PATTERN.match(citation["text"]) if citation else None
        if citation is None or url_match is None or url_match.group(2).startswith("<"):
            continue
        url = unescapeAll(url_match.group(2))
        if _is_link_url(url):
            start, end = (citation.start("text") + offset for offset in url_match.span(2))
            inline.content = inline.content[:start] + escape_all(url) + inline.content[end:]


def _refuse_deep_nesting(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it block rule that matches nothing, and raises for a block nested too deeply (Issue #475).

    Raises:
        NoteAPIError: CONVERSION_FAILED, instead of dropping the block as markdown-it does.
    """
    if state.level >= _MAX_NESTING_LEVEL:
        line = state.getLines(start_line, start_line + 1, 0, False).strip()
        raise NoteAPIError(
            code=ErrorCode.CONVERSION_FAILED,
            message=(
                f"リストや引用の入れ子が深すぎるため変換できません"
                f"（リストだけなら {(_MAX_NESTING_LEVEL - 1) // 2} 階層、"
                f"引用だけなら {_MAX_NESTING_LEVEL - 1} 階層まで）。"
                f"{start_line + 1} 行目: {line[-_ERROR_FRAGMENT_LENGTH:]}"
            ),
            details={"line": start_line + 1, "max_nesting_level": _MAX_NESTING_LEVEL},
        )
    return False


# markdown-it-py's paragraph and heading rules drop every Unicode space around
# the text, while CommonMark drops spaces and tabs only (Issue #454). The rules
# below run them and set the content of the inline token they pushed, the one
# before the closing token, again from the source.


def _paragraph(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it-py's paragraph rule, keeping the full-width space and others around the text."""
    if not paragraph(state, start_line, end_line, silent):
        return False
    state.tokens[-2].content = trim(state.getLines(start_line, state.line, state.blkIndent, False))
    return True


def _setext_heading(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it-py's setext heading rule, keeping the full-width space and others around the text."""
    if not lheading(state, start_line, end_line, silent):
        return False
    # The last line is the underline
    state.tokens[-2].content = trim(state.getLines(start_line, state.line - 1, state.blkIndent, False))
    return True


def _atx_heading(state: StateBlock, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it-py's ATX heading rule, keeping the full-width space and others around the text."""
    if not heading(state, start_line, end_line, silent):
        return False
    if silent:
        # Nothing is pushed
        return True
    start = state.bMarks[start_line] + state.tShift[start_line] + len(state.tokens[-1].markup)
    end = state.skipSpacesBack(state.eMarks[start_line], start)
    # The closing sequence of "#", cut as the rule cuts it
    closing = state.skipCharsStrBack(end, "#", start)
    if closing > start and isStrSpace(state.src[closing - 1]):
        end = closing
    state.tokens[-2].content = trim(state.src[start:end])
    return True


def _code_span_as_text(state: StateInline, silent: bool) -> bool:
    """markdown-it-py's code span rule, pushing the span as text with its backticks (Issue #489).

    note.com's editor has no inline code and keeps the backticks typed, while
    its stylesheet shows <code> as a block of its own.

    Not a render rule: the token no longer has the spaces next to the backticks.
    """
    start = state.pos
    if not backtick(state, silent):
        return False
    # No token is pushed for backticks without a closing run
    if state.tokens and state.tokens[-1].type == "code_inline":
        token = state.tokens[-1]
        token.type, token.tag, token.markup = "text", "", ""
        token.content = state.src[start : state.pos].replace("\n", " ")
    return True


def _create_markdown_parser() -> MarkdownIt:
    """CommonMark parser with note.com's rules.

    Strikethrough, line breaks as <br>, code spans as text, the [TOC] and alignment notations and embed lines.
    """
    md = MarkdownIt(options_update={"maxNesting": _PARSER_MAX_NESTING}).enable("strikethrough")
    md.block.ruler.before("code", "refuse_deep_nesting", _refuse_deep_nesting)
    md.block.ruler.at("paragraph", _paragraph)
    md.block.ruler.at("lheading", _setext_heading)
    md.block.ruler.at("heading", _atx_heading, {"alt": _HEADING_TERMINATES})
    # "**" and "~~" next to CJK characters and punctuation open and close (Issue #263, #169, #420)
    md.inline.ruler.at("emphasis", tokenize_emphasis)
    md.inline.ruler.at("strikethrough", tokenize_strikethrough)
    md.inline.ruler.at("backticks", _code_span_as_text)
    md.add_render_rule("softbreak", _render_line_break)
    md.add_render_rule("hardbreak", _render_line_break)
    # Before lheading, so a notation or embed line followed by "===" is not a setext heading
    md.block.ruler.before("lheading", "block_notation", _block_notation, {"alt": _BLOCK_NOTATION_TERMINATES})
    md.block.ruler.before("lheading", "block_embed", _block_embed, {"alt": _BLOCK_NOTATION_TERMINATES})
    md.add_render_rule(_TOC_TOKEN_TYPE, _render_table_of_contents)
    # After text_join, which joins escaped characters and references into the text.
    # No render rule here: inline_markdown compares what this parser renders, so
    # it must not hold the random key of _render_embed
    md.core.ruler.after("text_join", "embed_paragraphs", _embed_paragraphs)
    return md


def markdown_to_html(content: str) -> str:
    """Convert Markdown content to HTML.

    Uses markdown-it-py for CommonMark-compliant conversion.
    Converts images to note.com's figure format.

    Args:
        content: Markdown formatted text

    Returns:
        HTML formatted text. Returns empty string for empty input.

    Example:
        >>> markdown_to_html("# Hello")
        '<h2>Hello</h2>\\n'
    """
    if not trim(content):
        return ""

    # Markdown conversion, including [TOC] and text alignment (Issue #330)
    # and stock notation and embed URL lines (Issue #333)
    parser = _create_markdown_parser()
    parser.add_render_rule(_EMBED_TOKEN_TYPE, _render_embed)
    # Not in _create_markdown_parser: inline_markdown compares the paragraph as
    # markdown-it renders it, without the figure's random ID
    parser.core.ruler.after("embed_paragraphs", "linked_image_paragraphs", _linked_image_paragraphs)
    parser.add_render_rule(_LINKED_IMAGE_TOKEN_TYPE, _render_linked_image)
    parser.core.ruler.before("inline", "escape_citation_urls", _escape_citation_urls)
    parser.add_render_rule("softbreak", _render_source_line_break)
    parser.add_render_rule("hardbreak", _render_source_line_break)
    result: str = parser.render(content)

    # Convert images to note.com format
    result = _convert_images_to_note_format(result)

    # Wrap list item content in p tags (ProseMirror requirement)
    result = _wrap_li_content_in_p(result)

    # Use only the heading levels note.com keeps
    result = _map_headings_to_note_levels(result)

    # Add UUID to all elements (note.com requirement)
    result = _add_uuid_to_elements(result)

    # Convert blockquotes to note.com figure format
    # This is required for the API to preserve <br> tags inside blockquotes
    result = _convert_blockquotes_to_note_format(result)
    result = result.replace(_SOURCE_LINE_BREAK, _LINE_BREAK)

    # Convert the dedicated services' URLs left in list items and HTML blocks (Issue #116)
    result = _convert_standalone_embed_urls(result)

    # Convert code blocks to note.com format and handle newlines
    return _convert_code_blocks_to_note_format(result)
