"""HTML to Markdown conversion utility.

Converts note.com HTML format (ProseMirror) back to Markdown.
This is the reverse operation of markdown_to_html.
"""

import html
import re
from collections.abc import Callable
from dataclasses import dataclass

from markdown_it.common.utils import unescapeAll

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.inline_markdown import (
    ALIGNED,
    HEADING,
    LIST_ITEM,
    NOTE_IMAGE_WIDTH,
    PARAGRAPH,
    QUOTE,
    THEMATIC_BREAK_PATTERN,
    InlineContext,
    cited_paragraph_to_markdown,
    image_to_markdown,
    inline_to_markdown,
)
from note_mcp.utils.whitespace import DROPPED_CLASS, trim, trim_end

# Pre-compiled regex patterns for basic elements
# Match <pre><code>...</code></pre> with or without class="codeBlock".
# note_draft.body keeps the name and id markdown_to_html gives <code> (Issue #467)
_CODE_BLOCK_PATTERN = re.compile(
    r"<pre[^>]*><code(?:\s[^>]*)?>(.*?)</code></pre>",
    re.DOTALL | re.IGNORECASE,
)
# Match <pre>...</pre> without <code> tag (some note.com formats)
_PRE_ONLY_PATTERN = re.compile(
    r"<pre[^>]*>(?!<code[\s>])(.*?)</pre>",
    re.DOTALL | re.IGNORECASE,
)
_BACKTICKS_PATTERN = re.compile(r"`+")
_MIN_FENCE_LENGTH = 3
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
# The attributes of a tag; a quoted value may hold ">"
_ATTRIBUTES = r'(?:[^>"]|"[^"]*")*'
_ATTRIBUTE_PATTERN = re.compile(r'\s([a-z-]+)="([^"]*)"', re.IGNORECASE)
_IMAGE_TAG_PATTERN = re.compile(rf"<img(?=[\s/>]){_ATTRIBUTES}>", re.IGNORECASE)
# An opening tag has attributes, "" when it has none; a closing tag has None
_FIGURE_TAG_PATTERN = re.compile(
    rf"<figure(?=[\s>])(?P<attributes>{_ATTRIBUTES})>|</figure\s*>",
    re.IGNORECASE,
)
# What the figures of a quote and of an image hold
_FIGCAPTION = rf"(?:<figcaption(?=[\s>]){_ATTRIBUTES}>(?P<caption>.*?)</figcaption>\s*)?"
_FIGCAPTION_TAG_PATTERN = re.compile(rf"<(/?)figcaption(?=[\s>]){_ATTRIBUTES}>", re.IGNORECASE)
_QUOTE_CONTENT_PATTERN = re.compile(
    rf"\s*<blockquote(?=[\s>]){_ATTRIBUTES}>(?P<body>.*)</blockquote>\s*{_FIGCAPTION}", re.DOTALL | re.IGNORECASE
)
_IMAGE_CONTENT_PATTERN = re.compile(
    rf"\s*(?P<link><a(?=[\s>]){_ATTRIBUTES}>)?\s*(?P<image><img(?=[\s/>]){_ATTRIBUTES}>)\s*(?(link)</a>)\s*{_FIGCAPTION}",
    re.DOTALL | re.IGNORECASE,
)
# Elements that hold something other than their text
_MEDIA_PATTERN = re.compile(r"<(?:img|iframe|video|audio|object|embed|svg|canvas)[\s/>]", re.IGNORECASE)
_EMBED_ATTRIBUTES = {"data-src", "embedded-service", "embedded-content-key"}
_LINE_BREAKS_PATTERN = re.compile(rf"{DROPPED_CLASS}*\n{DROPPED_CLASS}*")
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
# The tags that are not part of a line of text, and the placeholders
_BLOCK_SPLIT_PATTERN = re.compile(
    r"(</?(?!(?:a|abbr|b|br|code|del|em|i|img|mark|rp|rt|ruby|s|small|span|strike|strong|sub|sup|u)[\s/>])[a-z]"
    rf"[^>]*>|{_MARK}{{2}}[0-9]+{_MARK}{{2}})",
    re.IGNORECASE,
)
# The elements whose images are converted with their text
_TEXT_ELEMENT_PATTERN = re.compile(r"<(?P<close>/?)(?P<name>p|h[1-6]|li)[\s>]", re.IGNORECASE)
# A newline before a line that is not empty
_LINE_START_PATTERN = re.compile(r"\n(?!\n)")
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
# With the newlines _add_block puts around it
_SEPARATED_PLACEHOLDER_PATTERN = re.compile(rf"\n\n{_PLACEHOLDER_PATTERN.pattern}\n\n")
# A block's placeholder with the indentation and list markers before it, if
# any; the block is indented to sit inside the list item
_PLACEHOLDER_IN_LINE_PATTERN = re.compile(
    rf"(?:^(?P<prefix>[ ]*(?:[-*] |\d+[.)] )*))?{_MARK}{{2}}(?P<index>[0-9]+){_MARK}{{2}}",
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


@dataclass(frozen=True)
class _ItemPiece:
    """The Markdown of a paragraph, block placeholder or nested list of a list item."""

    markdown: str
    is_list: bool = False
    # The block the placeholder stands for, None for a paragraph or list
    block: str | None = None
    # A paragraph markdown_to_html makes a figure in a loose list
    is_lone_image: bool = False

    @property
    def is_figure(self) -> bool:
        """Whether it is an image, embed or attachment, not a code block or quote."""
        return self.block is not None and not self.block.startswith(("```", _QUOTE_PREFIX.strip()))


def _add_block(blocks: list[str], markdown: str) -> str:
    """Keep the Markdown of a code block or figure in blocks, and return its placeholder.

    The Markdown is restored at the very end, after tags are stripped and
    entities decoded, so "<" and ">" in code survive (Issue #295) and a
    figure inside a list item is not escaped as the item's text (Issue #449).
    """
    blocks.append(markdown)
    return f"\n\n{_PLACEHOLDER.format(len(blocks) - 1)}\n\n"


def _code_block_extractor(blocks: list[str], sources: list[str]) -> Callable[[re.Match[str]], str]:
    """A replacement function that keeps a code block's Markdown in blocks and its HTML in sources."""

    def extract(match: re.Match[str]) -> str:
        sources.append(match.group())
        return _add_block(blocks, _convert_code_block(match))

    return extract


def _convert_code_block(match: re.Match[str]) -> str:
    """Convert a code block to a fenced one, its text unchanged (Issue #467).

    The fence is longer than any backticks in the code, so no line closes it.
    """
    code = html.unescape(match.group(1))
    if code and not code.endswith("\n"):
        # The closing fence needs a line of its own
        code += "\n"
    longest = max((len(run) for run in _BACKTICKS_PATTERN.findall(code)), default=0)
    fence = "`" * max(_MIN_FENCE_LENGTH, longest + 1)
    return f"{fence}\n{code}{fence}"


def _escape_image_attributes(match: re.Match[str]) -> str:
    """The <img> tag with "<" and ">" in its attributes as entities.

    data.body may hold them as they are, and the patterns for other tags
    would read them as tags.
    """
    return "<" + match.group()[1:-1].replace("<", "&lt;").replace(">", "&gt;") + ">"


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


def _convert_embed(data_src: str) -> str:
    """The URL line of an embed, or the stock notation of a stock embed."""
    url = html.unescape(data_src)
    if jp := _STOCK_JP_URL_PATTERN.fullmatch(url):
        return f"^{jp.group(1)}"
    if us := _STOCK_US_URL_PATTERN.fullmatch(url):
        return f"${us.group(1)}"
    # markdown_to_html decodes a character reference in the line (Issue #262).
    # Not html.unescape, which also decodes "&copy=" without a semicolon
    return url if unescapeAll(url) == url else url.replace("&", "&amp;")


def _convert_attachment(key: str, content: str) -> str:
    """The figure of an attached file (Issue #462) as one line of HTML, which markdown_to_html keeps as it is.

    Markdown has no notation for an attachment. note.com shows the card for
    the key alone (dev account, 2026-12-02, Issue #462); the link tells the
    reader of the Markdown which file it is.
    """
    link = _ATTACHMENT_LINK_PATTERN.search(content)
    line = ""
    if link is not None:
        # note.com's own HTML has the name in <strong>, followed by the size and other text
        name = _STRONG_PATTERN.search(link["content"])
        text = html.unescape(_TAG_PATTERN.sub("", name.group(1) if name else link["content"]))
        # A blank line would end the HTML block
        text = html.escape(" ".join(trim(text).splitlines()), quote=False)
        line = f'<a href="{link["href"]}">{text}</a>'
    return f'<figure embedded-service="attachment" embedded-content-key="{key}">{line}</figure>'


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
    """Whether an image or anything but tags, spaces, tabs and newlines is in the HTML."""
    return _IMAGE_TAG_PATTERN.search(content) is not None or bool(trim(_TAG_PATTERN.sub("", content)))


def _quote_lines(markdown: str) -> str:
    """Put the quote marker before each line; "" stays empty."""
    if not markdown:
        return ""
    # Spaces at the end of a line are kept: the line may be one of a code block
    return "\n".join(_QUOTE_PREFIX + line if line else trim_end(_QUOTE_PREFIX) for line in markdown.split("\n"))


def _convert_quote(body: str, caption: str, blocks: list[str]) -> str:
    """Convert a quote with its citation, its code blocks and figures taken from blocks."""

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

    return _quote_lines(convert_body(body, trim(caption)))


def _caption_text(caption: str) -> str:
    """The text of an image's caption, for the image's title.

    A title is text only: formatting in the caption is written with its
    Markdown delimiters and stays as text.
    """
    return html.unescape(trim(_TAG_PATTERN.sub("", _convert_inline_elements(caption))))


def _attributes_of(tag: str) -> dict[str, str]:
    """The attributes of a tag, their values as HTML text."""
    return {name.lower(): value for name, value in _ATTRIBUTE_PATTERN.findall(tag)}


def _convert_image(image: dict[str, str], href: str | None, caption: str) -> str:
    """The Markdown of an image's figure, or the figure on one line of HTML when Markdown would enlarge the image.

    note.com shows the image in the width of its attribute, whatever the
    height is (dev account, 2026-12-03, Issue #475), and markdown_to_html
    writes NOTE_IMAGE_WIDTH for every image.

    Args:
        image: The attributes of the <img>, with a src.
        href: The URL of the link around the image as HTML text, None without one.
        caption: The HTML inside the figcaption.
    """
    if "width" in image and image["width"].isdecimal() and int(image["width"]) >= NOTE_IMAGE_WIDTH:
        return image_to_markdown(
            # An image without the attribute and one with an empty one have the same Markdown
            html.unescape(image["alt"]) if "alt" in image else "",
            html.unescape(image["src"]),
            _caption_text(caption),
            link=None if href is None else html.unescape(href),
        )
    kept = " ".join(f'{name}="{image[name]}"' for name in ("src", "alt", "width", "height") if name in image)
    tag = f"<img {kept}>"
    if href is not None:
        tag = f'<a href="{href}" target="_blank" rel="noopener">{tag}</a>'
    # A blank line would end the HTML block
    return _LINE_BREAKS_PATTERN.sub(" ", f"<figure>{tag}<figcaption>{trim(caption)}</figcaption></figure>")


def _convert_figure(figure: dict[str, str], content: str, blocks: list[str]) -> str | None:
    """The Markdown of a figure with these attributes, None when it is not a form that has one."""
    service = figure.get("embedded-service")
    if service == "attachment" and figure.get("embedded-content-key"):
        return _convert_attachment(figure["embedded-content-key"], content)
    # What an embed's figure holds is made by note.com from the URL
    if figure.get("data-src") and (service is not None or not trim(content)):
        return _convert_embed(figure["data-src"])
    if quote := _QUOTE_CONTENT_PATTERN.fullmatch(content):
        return _convert_quote(quote["body"], quote["caption"] or "", blocks)
    if image := _IMAGE_CONTENT_PATTERN.fullmatch(content):
        attributes = _attributes_of(image["image"])
        if attributes.get("src"):
            href = _attributes_of(image["link"]).get("href") if image["link"] else None
            return _convert_image(attributes, href, image["caption"] or "")
    return None


def _figure_line(source: str, code_sources: list[str]) -> str:
    """A figure as one line of HTML, without the generated IDs, which markdown_to_html keeps as it is.

    A blank line would end the HTML block. The newlines of code are written as
    character references, because a space would change the code.
    """

    def restore_code(match: re.Match[str]) -> str:
        return code_sources[int(match.group(1))].replace("\n", "&#10;")

    line = _SEPARATED_PLACEHOLDER_PATTERN.sub(restore_code, source)
    line = _TAG_PATTERN.sub(lambda tag: _UUID_ATTR_PATTERN.sub("", tag.group()), line)
    return _LINE_BREAKS_PATTERN.sub(" ", line)


@dataclass
class _OpenFigure:
    """A figure whose closing tag is still to come, with its content converted so far."""

    start: int
    attributes: str
    content: str = ""


def _convert_figures(html_content: str, blocks: list[str], code_sources: list[str]) -> str:
    """Replace every figure by the placeholder of its Markdown, the inner ones first.

    A figure of text only is replaced by its text. Any other figure without
    Markdown, a slide for example, stays a line of HTML, so that saving the
    article again keeps it (Issue #475).

    Args:
        html_content: HTML with the placeholders of the code blocks
        blocks: The Markdown the placeholders stand for
        code_sources: The HTML of the code blocks, with the indexes of blocks

    Raises:
        NoteAPIError: CONVERSION_FAILED for a figure that is not closed.
    """

    def convert(figure: _OpenFigure, end: int) -> str:
        attributes = _attributes_of(figure.attributes)
        markdown = _convert_figure(attributes, figure.content, blocks)
        if markdown is not None:
            return _add_block(blocks, markdown)
        # An image in a paragraph is converted with the paragraph
        outside = _PARAGRAPH_PATTERN.sub(lambda p: _IMAGE_TAG_PATTERN.sub("", p.group()), figure.content)
        if attributes.keys() & _EMBED_ATTRIBUTES or _MEDIA_PATTERN.search(outside):
            return _add_block(blocks, _figure_line(html_content[figure.start : end], code_sources))
        return _FIGCAPTION_TAG_PATTERN.sub(r"<\1p>", figure.content)

    # The first one stands for the article
    open_figures = [_OpenFigure(0, "")]
    position = 0
    for tag in _FIGURE_TAG_PATTERN.finditer(html_content):
        open_figures[-1].content += html_content[position : tag.start()]
        position = tag.end()
        if tag["attributes"] is not None:
            open_figures.append(_OpenFigure(tag.start(), tag["attributes"]))
        elif len(open_figures) > 1:
            figure = open_figures.pop()
            open_figures[-1].content += convert(figure, tag.end())
    if len(open_figures) > 1:
        start = open_figures[-1].start
        fragment = html_content[start : start + _ERROR_FRAGMENT_LENGTH]
        raise NoteAPIError(
            code=ErrorCode.CONVERSION_FAILED,
            message=f"閉じていない figure を Markdown に変換できません（位置 {start}）: {fragment}",
            details={"position": start, "fragment": fragment},
        )
    return open_figures[0].content + html_content[position:]


def _wrap_outside_images(html_content: str) -> str:
    """Put the text around an image that is in no paragraph, heading or list item in a paragraph.

    Only these are converted with their images; elsewhere the tag was stripped (Issue #475).
    """
    parts: list[str] = []
    is_in_text = False
    list_item_depth = 0
    for part in _BLOCK_SPLIT_PATTERN.split(html_content):
        if element := _TEXT_ELEMENT_PATTERN.match(part):
            is_open = not element["close"]
            if element["name"].lower() == "li":
                list_item_depth += 1 if is_open else -1
            else:
                is_in_text = is_open
        elif not is_in_text and list_item_depth <= 0 and _IMAGE_TAG_PATTERN.search(part):
            part = f"<p>{part}</p>"
        parts.append(part)
    return "".join(parts)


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


def _find_lists(html_content: str) -> list[tuple[str, int, int, bool]]:
    """The lists not inside another list, in document order: content, start, end and whether it is ordered.

    _find_matching_tags counts the depth of one tag name, so it also returns
    an <ol> inside a <ul>; that one belongs to the <ul> (Issue #467).
    """
    found = [(*match, False) for match in _find_matching_tags(html_content, "ul")]
    found += [(*match, True) for match in _find_matching_tags(html_content, "ol")]
    outermost: list[tuple[str, int, int, bool]] = []
    for candidate in sorted(found, key=lambda match: match[1]):
        if not outermost or candidate[1] >= outermost[-1][2]:
            outermost.append(candidate)
    return outermost


def _item_pieces(li_content: str, blocks: list[str]) -> list[_ItemPiece]:
    """The paragraphs, blocks and nested lists of a list item, in document order."""

    def convert_own(content: str) -> list[_ItemPiece]:
        pieces: list[_ItemPiece] = []
        # note.com may store the text without a <p> (<li>text<p></p>, Issue
        # #295), so empty paragraphs are skipped rather than taken as the text
        for piece in _split_pieces(content):
            if placeholder := _PLACEHOLDER_PATTERN.fullmatch(piece):
                pieces.append(_ItemPiece(piece, block=blocks[int(placeholder.group(1))]))
            elif markdown := _to_markdown(piece, LIST_ITEM):
                is_lone_image = _IMAGE_TAG_PATTERN.fullmatch(trim(piece)) is not None
                pieces.append(_ItemPiece(markdown, is_lone_image=is_lone_image))
        return pieces

    pieces: list[_ItemPiece] = []
    # The symbol of the list right before, None after anything else
    previous_symbol: str | None = None
    position = 0
    for nested, start, end, ordered in _find_lists(li_content):
        own = convert_own(li_content[position:start])
        if own:
            previous_symbol = None
        symbol = _choose_list_symbol(ordered, previous_symbol)
        markdown = trim_end(_convert_list(nested, symbol=symbol, blocks=blocks))
        pieces += [*own, _ItemPiece(markdown, is_list=True)]
        if markdown:
            previous_symbol = symbol
        position = end
    return pieces + convert_own(li_content[position:])


def _join_item_pieces(pieces: list[_ItemPiece], is_tight: bool) -> str:
    """The content of a list item; without blank lines where they can be left out, if is_tight."""
    content = ""
    previous: _ItemPiece | None = None
    for piece in pieces:
        if previous is not None and content:
            is_code_or_quote = piece.block is not None and not piece.is_figure
            # An attachment's line of HTML ends at a blank line only
            can_follow = not previous.is_figure and (piece.is_list or (is_tight and is_code_or_quote))
            content += "\n" if can_follow else "\n\n"
        content += piece.markdown
        previous = piece
    return trim_end(content)


def _convert_list(html_content: str, symbol: str, blocks: list[str]) -> str:
    """Convert list to Markdown format with nested list support.

    An item's later lines, paragraphs and nested lists are indented to the
    column of its content, the width of its marker: 2 for "- ", 3 for "1. ",
    4 for "10. ". Indented by 2 for every marker, an ordered item's later
    paragraphs and nested lists left the item (Issue #415).

    markdown_to_html makes a paragraph of an image or embed URL alone a figure
    in a loose list only, so a list with such a figure is written with blank
    lines between its items, and one with a lone image that is no figure
    without blank lines where possible (Issue #467).

    Args:
        html_content: HTML content of list
        symbol: The bullet of an unordered list, or the delimiter after the
            numbers of an ordered one (_choose_list_symbol)
        blocks: The Markdown the placeholders stand for

    Returns:
        Markdown formatted list
    """
    items = [_item_pieces(li_content, blocks) for li_content in _find_matching_li_tags(html_content)]
    is_loose = any(piece.is_figure for pieces in items for piece in pieces)
    is_tight = not is_loose and any(piece.is_lone_image for pieces in items for piece in pieces)

    lines: list[str] = []
    for pieces in items:
        text = _join_item_pieces(pieces, is_tight)
        if not text:
            continue
        marker = f"{len(lines) + 1}{symbol} " if symbol in _ORDERED_DELIMITERS else f"{symbol} "
        # "**" is no block on its own, but "* **" is a thematic break (Issue #331)
        if THEMATIC_BREAK_PATTERN.match(marker + html.unescape(text.partition("\n")[0])):
            text = "\\" + text
        lines.append(marker + _LINE_START_PATTERN.sub("\n" + " " * len(marker), text))

    return ("\n\n" if is_loose else "\n").join(lines) + "\n"


def _find_matching_tag_content(html_content: str, tag_name: str) -> tuple[str, int, int] | None:
    """Find the content of a tag, properly handling nested same-name tags.

    Returns (content, start_pos, end_pos) or None if not found.
    """
    results = _find_matching_tags(html_content, tag_name)
    return results[0] if results else None


def _convert_all_lists(html_content: str, blocks: list[str]) -> str:
    """Convert all lists in the HTML content, properly handling nesting.

    Each pass replaces the first top-level list (with its nested lists).
    There is no cap on the number of lists (Issue #282): a cap silently
    dropped every list after the 100th.

    Args:
        html_content: HTML with the placeholders of converted blocks
        blocks: The Markdown the placeholders stand for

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
        md = _convert_list(content, symbol=symbol, blocks=blocks) + "\n"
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
    code_sources: list[str] = []
    extract_code_block = _code_block_extractor(blocks, code_sources)
    result = _CODE_BLOCK_PATTERN.sub(extract_code_block, result)
    # Also handle <pre> without <code> tag (some note.com formats)
    result = _PRE_ONLY_PATTERN.sub(extract_code_block, result)

    # 画像の属性の "<" と ">" を、ほかのタグのパターンに読まれない形にする
    result = _IMAGE_TAG_PATTERN.sub(_escape_image_attributes, result)

    # 2. TOC要素を[TOC]マーカーに変換
    result = _TOC_ELEMENT_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_ELEMENT_SIMPLE_PATTERN.sub("[TOC]\n\n", result)
    result = _TOC_CUSTOM_ELEMENT_PATTERN.sub("[TOC]\n\n", result)

    # 3. figure要素（添付、埋め込み、image、blockquote。プレースホルダーで保護）
    # 引用の中の画像を引用の変換で落とさないため、内側の figure から変換する
    result = _convert_figures(result, blocks, code_sources)
    result = _wrap_outside_images(result)

    # 4. 見出し
    result = _HEADING_PATTERN.sub(_convert_heading, result)

    # 5. リスト（ネスト対応 - 適切なタグマッチングを使用）
    result = _convert_all_lists(result, blocks)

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
