"""Markdown file parser for note.com article creation.

Parses Markdown files with YAML frontmatter support,
extracts titles from headings, and detects local images.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import yaml
from markdown_it.rules_inline import StateInline, image
from markdown_it.token import Token

from note_mcp.utils.inline_markdown import escape_all
from note_mcp.utils.markdown_to_html import _create_markdown_parser
from note_mcp.utils.whitespace import DROPPED_CLASS, trim_end


@dataclass
class LocalImage:
    """Represents a local image found in Markdown content.

    Attributes:
        markdown_path: The path as Markdown reads it (e.g., ./images/test.png):
            without angle brackets, backslash escapes undone, percent-encoding kept
        absolute_path: The resolved absolute path to the image file
        alt_text: The alt text for the image (empty string if not provided)
    """

    markdown_path: str
    absolute_path: Path
    alt_text: str = ""


@dataclass
class ParsedArticle:
    """Represents a parsed Markdown article.

    Attributes:
        title: The article title (from frontmatter or heading)
        body: The article body content (Markdown)
        tags: List of tags for the article
        local_images: List of local images detected in the content
        source_path: Path to the source Markdown file
        eyecatch: Path to the eyecatch (header) image, if specified
    """

    title: str
    body: str
    tags: list[str] = field(default_factory=list)
    local_images: list[LocalImage] = field(default_factory=list)
    source_path: Path | None = None
    eyecatch: Path | None = None


# Pattern to match YAML frontmatter (must start at beginning of file), up to the
# next line of three hyphens
FRONTMATTER_PATTERN = re.compile(r"\A---\n((?:.*\n)*?)---[ \t]*(?:\n|\Z)")

# Optional Markdown image title (caption) in any CommonMark form:
# ![alt](./a.png "caption"), ![alt](./a.png 'caption'), ![alt](./a.png (caption))
_IMAGE_TITLE = r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?"""

# What follows the label of an image that Markdown does not read as one, because
# its path has spaces (e.g. "スクリーンショット 2026-01-01.png") or an unbalanced
# parenthesis: (path) or (path "title"), the path with balanced parentheses first.
# The uploaded URL replacing it has none, so such images still render after upload.
_LOOSE_DESTINATION_PATTERNS = tuple(
    re.compile(r"\(\s*(?P<path>" + path + r"+?)" + _IMAGE_TITLE + r"\s*\)")
    for path in (r"(?:[^()\n]|\([^()\n]*\))", r"[^)\n]")
)

# Patterns that indicate a URL (not a local file)
URL_PREFIXES = ("http://", "https://", "data:")

# Patterns to match H1 and H2 title headings, in this order
_TITLE_PATTERNS = (re.compile(r"#[^\S\n]+(.+)"), re.compile(r"##[^\S\n]+(.+)"))
# Blocks whose lines are kept as they are, so none of them is a heading
_VERBATIM_TOKEN_TYPES = {"fence", "code_block", "html_block"}
_IMAGE_META_KEY = "note_mcp_image"


@dataclass(frozen=True)
class _Image:
    """An image of the Markdown, and how to give it another URL.

    The text from start to end is replaced by prefix + URL + suffix.
    """

    path: str
    alt: str
    start: int
    end: int
    prefix: str = ""
    suffix: str = ""


def _read_image(state: StateInline, silent: bool) -> bool:
    """markdown-it-py's image rule, which also reads the loose destinations and records the image in its token."""
    start = state.pos
    if not state.src.startswith("![", start):
        return False
    label_end = state.md.helpers.parseLinkLabel(state, start + 1, False)
    if label_end < 0:
        return False
    alt = state.src[start + 2 : label_end]
    after_label = label_end + 1

    if image(state, silent):
        if not silent:
            token = state.tokens[-1]
            # A "(" after the label is never read as the start of a reference
            if state.src.startswith("(", after_label):
                destination_start = after_label + 1
                while state.src[destination_start] in " \t\n":
                    destination_start += 1
                destination = state.md.helpers.parseLinkDestination(state.src, destination_start, state.posMax)
                # Not ok for "![a]()"
                end = destination.pos if destination.ok else destination_start
                found = _Image(destination.str, alt, destination_start, end)
            else:
                title = f' "{escape_all(str(token.attrs["title"]))}"' if "title" in token.attrs else ""
                found = _Image(str(token.attrs["src"]), alt, after_label, state.pos, "(", f"{title})")
            token.meta = {_IMAGE_META_KEY: found}
        return True

    for pattern in _LOOSE_DESTINATION_PATTERNS:
        if match := pattern.match(state.src, after_label, state.posMax):
            if not silent:
                token = state.push("image", "img", 0)
                token.meta = {_IMAGE_META_KEY: _Image(match["path"], alt, *match.span("path"))}
            state.pos = match.end()
            return True
    return False


def _find_images(body: str) -> list[_Image]:
    """The images markdown_to_html makes of the body once their paths are URLs, with their places in the body.

    Read by its own parser, so an image written in code is text (Issue #475).
    """
    parser = _create_markdown_parser()
    parser.inline.ruler.at("image", _read_image)

    lines = body.split("\n")
    line_starts = [0]
    for line in lines:
        line_starts.append(line_starts[-1] + len(line) + 1)

    def place(inline: Token, offset: int) -> int:
        """The place in the body of a place in the content of a paragraph or heading."""
        if inline.map is None:
            raise ValueError(f"画像の位置が分かりません: {inline.content}")
        before = inline.content[:offset]
        line_number = inline.map[0] + before.count("\n")
        content_start = before.rfind("\n") + 1
        content_line = inline.content[content_start:].partition("\n")[0]
        # The content has no list or quote markers, and its indentation may differ.
        # A marker has no "![", so the first occurrence is the content itself
        indentation = len(content_line) - len(content_line.lstrip(" \t"))
        column = lines[line_number].index(content_line[indentation:])
        return line_starts[line_number] + column + offset - content_start - indentation

    return [
        replace(found, start=place(token, found.start), end=place(token, found.end))
        for token in parser.parse(body)
        for child in token.children or []
        if isinstance(found := child.meta.get(_IMAGE_META_KEY), _Image)
    ]


def parse_markdown_file(file_path: Path | str) -> ParsedArticle:
    """Parse a Markdown file and extract article components.

    The function extracts:
    - Title: From YAML frontmatter, or the first H1, or the first H2 (not in code or HTML blocks)
    - Tags: From YAML frontmatter (optional)
    - Body: The Markdown content (frontmatter stripped, title heading removed)
    - Local images: Paths to local image files (not URLs), as markdown_to_html reads them
    - Eyecatch: Path to eyecatch image from YAML frontmatter (optional)

    Args:
        file_path: Path to the Markdown file (str or Path)

    Returns:
        ParsedArticle with extracted components

    Raises:
        FileNotFoundError: If the file does not exist
        ValueError: If no title can be extracted, or the frontmatter is not a YAML mapping,
            or a tag is not a string
        NoteAPIError: CONVERSION_FAILED if lists or quotes are nested too deeply to convert
    """
    path = Path(file_path) if isinstance(file_path, str) else file_path

    if not path.exists():
        raise FileNotFoundError(f"ファイルが見つかりません: {path}")

    # utf-8-sig drops the byte order mark some editors write, which would hide the frontmatter
    content = path.read_text(encoding="utf-8-sig")

    # Try to extract YAML frontmatter
    frontmatter_data = _extract_frontmatter(content)
    body = _strip_frontmatter(content)

    if _has_frontmatter_title(frontmatter_data):
        title = str(frontmatter_data["title"]).strip()
    else:
        heading = _find_title_heading(body)
        if heading is None:
            raise ValueError(f"タイトルが見つかりません: {path}")
        title, start, end = heading
        # The heading separated the paragraphs around it (Issue #475)
        before = trim_end(body[:start])
        body = f"{before}\n\n{body[end:]}" if before else body[end:]

    # Get tags from frontmatter
    tags = _get_tags(frontmatter_data)

    # Get eyecatch image path from frontmatter
    eyecatch = _get_eyecatch(frontmatter_data, path.parent)

    # Detect local images
    local_images = _detect_local_images(body, path.parent)

    # Not trim: the indentation of the first line may be that of code (Issue #475)
    body = _drop_blank_lines_at_start(trim_end(body))

    return ParsedArticle(
        title=title,
        body=body,
        tags=tags,
        local_images=local_images,
        source_path=path,
        eyecatch=eyecatch,
    )


def _extract_frontmatter(content: str) -> dict[str, Any]:
    """Extract YAML frontmatter from content.

    Args:
        content: The full file content

    Returns:
        Parsed YAML as dict, or empty dict if there is no frontmatter or nothing in it

    Raises:
        ValueError: If the frontmatter is not valid YAML or not a mapping (Issue #475)
    """
    match = FRONTMATTER_PATTERN.match(content)
    if not match:
        return {}

    try:
        data = yaml.safe_load(match.group(1))
    except (yaml.YAMLError, ValueError) as e:
        # ValueError: a date that does not exist
        raise ValueError(f"先頭のフロントマターを YAML として読めません: {e}") from e
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    raise ValueError(
        "先頭のフロントマター（--- の行から次の --- の行まで）が「キー: 値」の形ではありません。"
        "フロントマターではなく区切り線にするときは、先頭の --- を *** と書いてください"
    )


def _strip_frontmatter(content: str) -> str:
    """Remove YAML frontmatter from content.

    Args:
        content: The full file content

    Returns:
        Content with frontmatter removed
    """
    match = FRONTMATTER_PATTERN.match(content)
    if match:
        return content[match.end() :]
    return content


def _has_frontmatter_title(frontmatter: dict[str, Any]) -> bool:
    """Check if frontmatter has a non-empty title.

    Args:
        frontmatter: Parsed YAML frontmatter

    Returns:
        True if frontmatter has a non-empty title
    """
    title = frontmatter.get("title", "")
    return bool(title and str(title).strip())


def _find_title_heading(body: str) -> tuple[str, int, int] | None:
    """Find the first H1, or the first H2 when there is none, outside code and HTML blocks.

    Args:
        body: The body content (frontmatter stripped)

    Returns:
        The title and the start and end of what is removed from the body: the
        heading's line and the blank lines after it. None if there is no such heading.
    """
    verbatim_lines = {
        number
        for token in _create_markdown_parser().parse(body)
        if token.type in _VERBATIM_TOKEN_TYPES and token.map is not None
        for number in range(*token.map)
    }
    for pattern in _TITLE_PATTERNS:
        start = 0
        for number, line in enumerate(body.split("\n")):
            match = None if number in verbatim_lines else pattern.fullmatch(line)
            if match is not None and (title := match.group(1).strip()):
                rest = _drop_blank_lines_at_start(body[start + len(line) :])
                return title, start, len(body) - len(rest)
            start += len(line) + 1
    return None


def _drop_blank_lines_at_start(text: str) -> str:
    return re.sub(rf"\A{DROPPED_CLASS}*\n", "", text)


def _get_tags(frontmatter: dict[str, Any]) -> list[str]:
    """Extract tags from frontmatter.

    Handles both list and single string formats.

    Args:
        frontmatter: Parsed YAML frontmatter

    Returns:
        List of tags (empty list if none)

    Raises:
        ValueError: If a tag is not a string: YAML has already changed what was
            written, 1.10 to 1.1 and yes to True for example (Issue #475)
    """
    if "tags" not in frontmatter or frontmatter["tags"] is None:
        return []

    value = frontmatter["tags"]
    tags = value if isinstance(value, list) else [value]
    for tag in tags:
        if tag is not None and not isinstance(tag, str):
            raise ValueError(
                f"フロントマターの tags に文字列でない値があります: {tag!r}。"
                'タグは引用符で囲んで書いてください（例: tags: ["2026", "Python"]）'
            )
    return [tag.strip() for tag in tags if tag and tag.strip()]


def _get_eyecatch(frontmatter: dict[str, Any], base_dir: Path) -> Path | None:
    """Extract eyecatch image path from frontmatter.

    Args:
        frontmatter: Parsed YAML frontmatter
        base_dir: Base directory for resolving relative paths

    Returns:
        Resolved absolute path to eyecatch image, or None if not specified
    """
    eyecatch = frontmatter.get("eyecatch", "")

    if not eyecatch or not str(eyecatch).strip():
        return None

    eyecatch_str = str(eyecatch).strip()
    return (base_dir / eyecatch_str).resolve()


def _detect_local_images(body: str, base_dir: Path) -> list[LocalImage]:
    """Detect local image references in Markdown content.

    Finds all image references that are local files (not URLs).

    Args:
        body: The Markdown body content
        base_dir: Base directory for resolving relative paths

    Returns:
        List of LocalImage objects
    """
    return [
        LocalImage(
            markdown_path=found.path,
            absolute_path=_resolve_image_path(found.path, base_dir),
            alt_text=found.alt,
        )
        for found in _find_images(body)
        if found.path and not found.path.startswith(URL_PREFIXES)
    ]


def _resolve_image_path(image_path: str, base_dir: Path) -> Path:
    """The file an image's path stands for.

    The path is a URL in Markdown, so "%20" is a space. A file whose name is
    written as it is, percent signs included, comes first: such names were
    always read so.
    """
    as_written = (base_dir / image_path).resolve()
    if as_written.exists():
        return as_written
    # surrogateescape: a file name need not be valid UTF-8
    return (base_dir / unquote(image_path, errors="surrogateescape")).resolve()


def replace_local_image_path(body: str, markdown_path: str, url: str) -> str:
    """Replace a local image path in Markdown images, keeping any title (caption).

    The same text in code is left as it is (Issue #475).

    Args:
        body: The Markdown body content
        markdown_path: The image path as Markdown reads it (LocalImage.markdown_path)
        url: The URL to put in place of the path

    Returns:
        Markdown body with the image path replaced
    """
    parts: list[str] = []
    position = 0
    for found in _find_images(body):
        if found.path == markdown_path:
            parts += [body[position : found.start], found.prefix, url, found.suffix]
            position = found.end
    return "".join([*parts, body[position:]])
