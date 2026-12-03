"""Embed URL detection and HTML generation for note.com.

This module provides functions for detecting embed URLs (YouTube, Twitter, note.com,
GitHub Gist, GitHub Repository, noteマネー, Zenn.dev, Google Slides, SpeakerDeck, Qiita,
connpass, CodePen, Docswell, Vimeo, Niconico, SoundCloud, Spotify, Apple Podcasts, Bluesky,
and any other site as a card) and generating the required HTML structure for note.com embeds.

This is the single source of truth for embed URL patterns (DRY principle).

Issue #116: Server-registered embed keys are required for proper iframe rendering.
Random keys generated locally will not work - note.com frontend only renders embeds
with keys registered via the embed_by_external_api endpoint.

Issue #195: GitHub Gist embed support added. Gist URLs use the same
/v2/embed_by_external_api endpoint as YouTube and Twitter.

Issue #222: Zenn.dev article embed support added. Zenn URLs use
'external-article' service type via the same /v2/embed_by_external_api endpoint.

Issue #226: GitHub Repository embed support added. Repository URLs use
'githubRepository' service type via the same /v2/embed_by_external_api endpoint.

Issue #223: SpeakerDeck presentation embed support added. SpeakerDeck URLs use
'speakerdeck' service type via the same /v2/embed_by_external_api endpoint.

Issue #244: Qiita article embed support added. Qiita URLs use 'external-article'
service type (same as Zenn.dev) via the same /v2/embed_by_external_api endpoint.

Issue #254: connpass event embed support added. connpass URLs use 'external-article'
service type (same as Zenn.dev and Qiita) via the same /v2/embed_by_external_api endpoint.

Issue #262: any other http(s) URL is embedded with the 'external-article' service type,
as note.com's editor does.

Issue #218: CodePen, Docswell, Vimeo, Niconico, SoundCloud, Spotify, Apple Podcasts and
Bluesky URLs are embedded with their own service types, in the forms whose registration
was confirmed. Other forms of their URLs stay 'external-article'.
"""

from __future__ import annotations

import html
import logging
import re
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from note_mcp.api.client import NoteAPIClient
from note_mcp.api.responses import ExternalEmbedResponse, NoteEmbedResponse, parse_response
from note_mcp.models import NoteAPIError

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from note_mcp.models import Session

# Embed URL patterns (single source of truth - DRY principle)
# YouTube: youtube.com/watch?v=xxx or youtu.be/xxx
YOUTUBE_PATTERN = re.compile(r"^https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/)[\w-]+$")

# Twitter/X: twitter.com/user/status/xxx or x.com/user/status/xxx
TWITTER_PATTERN = re.compile(r"^https?://(?:www\.)?(?:twitter\.com|x\.com)/\w+/status/\d+$")

# note.com: note.com/user/n/xxx
NOTE_PATTERN = re.compile(r"^https?://note\.com/\w+/n/\w+$")

# GitHub Gist: gist.github.com/user/gist_id (with optional trailing slash and file fragment)
GIST_PATTERN = re.compile(r"^https?://gist\.github\.com/[\w-]+/[\w]+/?(?:#[\w-]+)?$")

# noteマネー (stock chart): money.note.com/companies|us-companies|indices|investments/xxx
# Supports Japanese stocks, US stocks, indices, and investment trusts
MONEY_PATTERN = re.compile(r"^https?://money\.note\.com/(companies|us-companies|indices|investments)/[\w-]+/?$")

# Zenn.dev: zenn.dev/username/articles/article-slug
# Example: https://zenn.dev/zenn/articles/markdown-guide (Issue #222)
ZENN_PATTERN = re.compile(r"^https?://zenn\.dev/[\w-]+/articles/[\w-]+$")

# Qiita: qiita.com/username/items/item_id
# Example: https://qiita.com/driller/items/31c1ff4d0bf5813f624f (Issue #244)
QIITA_PATTERN = re.compile(r"^https?://qiita\.com/[\w-]+/items/[\w]+$")

# connpass: {group}.connpass.com/event/{event_id}/
# Example: https://fin-py.connpass.com/event/381982/ (Issue #254)
# Note: connpass uses subdomain format for group names
# Note: www subdomain is excluded (connpass canonical URLs use group subdomain)
CONNPASS_PATTERN = re.compile(r"^https?://(?!www\.)([\w-]+)\.connpass\.com/event/\d+/?$")

# GitHub Repository: github.com/owner/repo (with optional trailing slash)
# Example: https://github.com/anthropics/claude-code (Issue #226)
# Note: This pattern must NOT match gist.github.com (handled by GIST_PATTERN)
# Note: This pattern must NOT match subpaths like /issues, /pull, /blob
GITHUB_REPO_PATTERN = re.compile(r"^https?://(?:www\.)?github\.com/[\w-]+/[\w.-]+/?$")

# Google Slides: docs.google.com/presentation/d/{id}/...
# Example: https://docs.google.com/presentation/d/1W543BSd-hHANrJOzCPyNf-r3x0s5s7ljc9xA7a7x960/edit (Issue #224)
# Supports: /edit, /pub, /view, /embed, or no suffix
# Supports: query parameters and fragment identifiers (#slide=id.xxx)
GOOGLE_SLIDES_PATTERN = re.compile(
    r"^https?://docs\.google\.com/presentation/d/[\w-]+(?:/[^?#]*)?(?:\?[^#]*)?(?:#.*)?$"
)

# SpeakerDeck: speakerdeck.com/user/slide-name
# Example: https://speakerdeck.com/tomohisa/introducing-decider-pattern-with-event-sourcing (Issue #223)
SPEAKERDECK_PATTERN = re.compile(r"^https?://speakerdeck\.com/[\w-]+/[\w-]+$")

# Data-driven pattern to service mapping (Issue #235: DRY principle)
# Note: GIST_PATTERN and GITHUB_REPO_PATTERN are mutually exclusive by design
# (GIST_PATTERN matches gist.github.com, GITHUB_REPO_PATTERN matches github.com only).
EMBED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (YOUTUBE_PATTERN, "youtube"),
    (TWITTER_PATTERN, "twitter"),
    (NOTE_PATTERN, "note"),
    (GIST_PATTERN, "gist"),  # gist.github.com (distinct from github.com)
    (GITHUB_REPO_PATTERN, "githubRepository"),
    (GOOGLE_SLIDES_PATTERN, "googlepresentation"),
    (SPEAKERDECK_PATTERN, "speakerdeck"),
    (MONEY_PATTERN, "oembed"),
    (ZENN_PATTERN, "external-article"),
    (QIITA_PATTERN, "external-article"),  # Qiita also uses external-article (Issue #244)
    (CONNPASS_PATTERN, "external-article"),  # connpass.com events (Issue #254)
]

# The end of a URL that may have a query, but no trailing slash or fragment
_OPTIONAL_QUERY = r"(?:\?[^#]*)?$"

# Further URLs that note.com's editor embeds with a dedicated service: those of
# the services above (Issue #262) and those of further services (Issue #218).
# The former are from the regular expressions in the editor's JavaScript
# (2026-12-02), with http and www. also allowed where EMBED_PATTERNS allows
# them. Kept apart from EMBED_PATTERNS, which alone apply in list items and
# HTML blocks (has_dedicated_pattern).
_FURTHER_EMBED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"https?://(?:(?:www\.|m\.)?youtube\.com/(?:watch\?v=|live/|shorts/)|youtu\.be/)[\w-]+(?:[?&].*)?$",
        ),
        "youtube",
    ),
    (re.compile(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/\w+/status/\d+"), "twitter"),
    (re.compile(r"https?://note\.com/\w+/n/\w+[?#]"), "note"),
    (re.compile(r"https?://gist\.github\.com/[\w-]+/."), "gist"),
    # The top page only, unlike the editor's: registering a blob page as
    # githubRepository failed with 400 (dev account, 2026-12-02)
    (re.compile(r"https?://(?:www\.)?github\.com/[\w-]+/[\w.-]+/?[?#]"), "githubRepository"),
    (re.compile(r"https?://docs\.google\.com/presentation/d/."), "googlepresentation"),
    (re.compile(r"https?://speakerdeck\.com/[\w-]+/."), "speakerdeck"),
    # Services of Issue #218. Not the editor's regular expressions, which take
    # more pages than were tried: a page that is a card now could then fail to
    # register. Only the forms that were registered (dev account, 2026-12-02).
    (
        re.compile(
            r"https://codepen\.io/(?:[\w-]+/(?:pen|full|details)|team/[\w-]+/pen)/\w+" + _OPTIONAL_QUERY,
        ),
        "codepen",
    ),
    # Without www. the registration failed with 500
    (re.compile(r"https://www\.docswell\.com/s/[\w-]+/[\w-]+" + _OPTIONAL_QUERY), "oembed"),
    (re.compile(r"https://(?:vimeo\.com|player\.vimeo\.com/video)/\d+" + _OPTIONAL_QUERY), "vimeo"),
    (re.compile(r"https://www\.nicovideo\.jp/watch/\w+" + _OPTIONAL_QUERY), "niconico"),
    # Not /{user}, which cannot be told from pages such as /discover, and not
    # /pages/contact (500) and /search/sounds?q=a (404), which can be registered as
    # cards. /charts/top failed both ways, so it is left here (dev account, 2026-12-03)
    (
        re.compile(r"https://soundcloud\.com/(?!(?:pages|search)/)[\w-]+/(?!sets(?:\?|$))[\w-]+" + _OPTIONAL_QUERY),
        "soundcloud",
    ),
    # A query was not tried here
    (re.compile(r"https://soundcloud\.com/[\w-]+/sets/[\w-]+$"), "soundcloud"),
    # The editor asks check_type first, which answers Oembed, not its own "spotify"
    (
        re.compile(r"https://open\.spotify\.com/(?:track|album|playlist|artist|episode)/\w+" + _OPTIONAL_QUERY),
        "oembed",
    ),
    (
        re.compile(r"https://podcasts\.apple\.com/[a-z]{2}/podcast/(?:[^/?#]+/)?id\d+" + _OPTIONAL_QUERY),
        "apple-podcast",
    ),
    (re.compile(r"https://bsky\.app/profile/(?:did:plc:\w+|[\w.-]+)(?:/post/\w+)?$"), "bluesky"),
]

# What is taken as a URL: ASCII only, so that a sentence written right after a
# URL ("https://example.com/を参照") is not read as part of it; a URL with other
# characters has to be percent-encoded. No "<", ">", backtick, backslash or
# "](", which are not used in URLs and are Markdown or HTML after a URL.
_URL_PATTERN = re.compile(r"https?://[A-Za-z0-9](?:(?!\]\()[!-;=?-\[\]^_a-~])*")

_EXTERNAL_ARTICLE = "external-article"


def _is_url(text: str) -> bool:
    return _URL_PATTERN.fullmatch(text) is not None


def has_dedicated_pattern(url: str) -> bool:
    """Whether the URL is one of EMBED_PATTERNS.

    Only these become embeds in a list item's later paragraph and in an HTML
    block, as they did before Issue #262.
    """
    return _is_url(url) and any(pattern.match(url) for pattern, _ in EMBED_PATTERNS)


def get_embed_service(url: str) -> str | None:
    """Get embed service type from URL.

    Uses data-driven pattern matching (Issue #235: DRY principle). A URL of no
    dedicated service is an 'external-article', as in note.com's editor
    (Issue #262).

    Args:
        url: The URL to check.

    Returns:
        Service type ('youtube', 'twitter', 'note', 'gist', 'githubRepository',
        'googlepresentation', 'speakerdeck', 'oembed', 'codepen', 'vimeo',
        'niconico', 'soundcloud', 'apple-podcast', 'bluesky', 'external-article') or
        None if the text is not an http(s) URL.
    """
    if not _is_url(url):
        return None
    for pattern, service in [*EMBED_PATTERNS, *_FURTHER_EMBED_PATTERNS]:
        if pattern.match(url):
            return service
    return _EXTERNAL_ARTICLE


def _url_to_register(url: str, service: str) -> str:
    """The URL for data-src and the registration: a note.com article's without query and fragment.

    note.com's editor registers it so (Issue #262).
    """
    return re.split(r"[?#]", url, maxsplit=1)[0] if service == "note" else url


def is_embed_url(url: str) -> bool:
    """Check if URL is a supported embed URL.

    Args:
        url: The URL to check.

    Returns:
        True if the URL is a supported embed URL, False otherwise.
    """
    return get_embed_service(url) is not None


def _build_embed_figure_html(
    url: str,
    embed_key: str,
    service: str,
) -> str:
    """Build the HTML figure element for an embed.

    Internal helper to generate the figure HTML structure.
    This is the single source of truth for embed figure HTML format (DRY).

    Args:
        url: Original URL, one get_embed_service returns a service for.
        embed_key: Embed key (random for placeholder, server-registered for final).
        service: Service type, one of those get_embed_service returns.

    Returns:
        HTML figure element string.
    """
    element_id = str(uuid.uuid4())
    escaped_url = html.escape(url, quote=True)

    return (
        f'<figure name="{element_id}" id="{element_id}" '
        f'data-src="{escaped_url}" '
        f'embedded-service="{service}" '
        f'embedded-content-key="{embed_key}" '
        f'contenteditable="false"></figure>'
    )


def generate_embed_html(
    url: str,
    service: str | None = None,
    embed_key: str | None = None,
) -> str:
    """Generate embed HTML for note.com.

    Creates a figure element with the required attributes for note.com
    to render the embed (iframe is rendered client-side by note.com frontend).

    Args:
        url: Original URL, one get_embed_service returns a service for.
        service: Service type, one of those get_embed_service returns.
                 If None, auto-detected from URL.
        embed_key: Server-registered embed key. If None, generates a random
                   placeholder key (for markdown-to-html conversion, replaced later via API).

    Returns:
        HTML figure element string.

    Raises:
        ValueError: If URL is not a supported embed URL.
    """
    if service is None:
        service = get_embed_service(url)

    if service is None:
        raise ValueError(f"Unsupported embed URL: {url}")

    if embed_key is None:
        embed_key = f"emb{uuid.uuid4().hex[:13]}"

    return _build_embed_figure_html(_url_to_register(url, service), embed_key, service)


async def _fetch_note_embed_key(
    session: Session,
    url: str,
    article_key: str,
) -> tuple[str, str]:
    """Fetch embed key for note.com article via /v1/embed endpoint.

    This internal function handles note.com article embeds which require
    a different API endpoint than external services (YouTube, Twitter).

    Issue #121: note.com articles must use POST /v1/embed instead of
    GET /v2/embed_by_external_api which returns 500 error.

    Args:
        session: Authenticated session with valid cookies.
        url: note.com article URL (e.g., https://note.com/user/n/xxx).
        article_key: Article key where embed will be inserted
                     (e.g., "n1234567890ab").

    Returns:
        Tuple of (embed_key, html_for_embed):
        - embed_key: Server-registered key (e.g., "emb0076d44f4f7f")
        - html_for_embed: HTML snippet for rendering the embed

    Raises:
        NoteAPIError: If API request fails or returns empty response.
    """
    payload = {
        "url": url,
        "embeddable_key": article_key,
        "embeddable_type": "Note",
    }

    async with NoteAPIClient(session) as client:
        response = await client.post("/v1/embed", json=payload)

    content = parse_response(NoteEmbedResponse, response, f"埋め込みキーの取得（note: {url}）").data.embedded_content
    return content.key, content.html_for_embed


async def fetch_embed_key(
    session: Session,
    url: str,
    article_key: str,
) -> tuple[str, str]:
    """Fetch server-registered embed key from note.com API.

    This function calls the appropriate API endpoint to register
    the embed URL with note.com's server and obtain a valid embed key.

    The server-registered key is required for note.com's frontend to
    render the iframe. Random keys generated locally will not work.

    Issue #121: Different endpoints are used for different services:
    - note.com articles: POST /v1/embed
    - Other services (YouTube/Twitter/Gist/etc.): GET /v2/embed_by_external_api

    Args:
        session: Authenticated session with valid cookies.
        url: Embed URL, one get_embed_service returns a service for.
        article_key: Article key where the embed will be inserted
                     (e.g., "n1234567890ab").

    Returns:
        Tuple of (embed_key, html_for_embed):
        - embed_key: Server-registered key (e.g., "emb0076d44f4f7f")
        - html_for_embed: HTML snippet for rendering the embed

    Raises:
        ValueError: If URL is not a supported embed URL.
        NoteAPIError: If API request fails or returns empty response.
    """
    service = get_embed_service(url)
    if service is None:
        raise ValueError(f"Unsupported embed URL: {url}")

    # Issue #121: note.com articles use a different API endpoint
    if service == "note":
        return await _fetch_note_embed_key(session, _url_to_register(url, service), article_key)

    # External services: use /v2/embed_by_external_api endpoint
    params = {
        "url": url,
        "service": service,
        "embeddable_key": article_key,
        "embeddable_type": "Note",
    }

    async with NoteAPIClient(session) as client:
        response = await client.get("/v2/embed_by_external_api", params=params)

    content = parse_response(ExternalEmbedResponse, response, f"埋め込みキーの取得（{service}: {url}）").data
    return content.key, content.html_for_embed


def generate_embed_html_with_key(
    url: str,
    embed_key: str,
    service: str | None = None,
) -> str:
    """Generate embed HTML with a server-registered key.

    .. deprecated::
        Use ``generate_embed_html(url, service, embed_key)`` instead.

    Args:
        url: Original URL, one get_embed_service returns a service for.
        embed_key: Server-registered embed key from fetch_embed_key().
        service: Service type, one of those get_embed_service returns.
                 If None, auto-detected from URL.

    Returns:
        HTML figure element string with server-registered key.

    Raises:
        ValueError: If URL is not a supported embed URL.
    """
    import warnings

    warnings.warn(
        "generate_embed_html_with_key is deprecated. Use generate_embed_html(url, service=..., embed_key=...) instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return generate_embed_html(url, service, embed_key)


# Pattern to find embed figure elements with their keys and URLs
# Uses non-greedy matching to handle any attribute order
EMBED_FIGURE_PATTERN = re.compile(
    r"<figure\s+"
    r"(?=(?:[^>]*?data-src=\"([^\"]+)\"))"  # Lookahead for data-src
    r"(?=(?:[^>]*?embedded-content-key=\"([^\"]+)\"))"  # Lookahead for embedded-content-key
    r"[^>]*>",
    re.IGNORECASE,
)
_EMBEDDED_SERVICE_PATTERN = re.compile(r'\sembedded-service="([^"]*)"', re.IGNORECASE)

# What to do about an embed that is not registered, in the tools' results and in
# the errors of publishing. No cause is given: why registering sometimes
# succeeds the next time is not known (Issue #457)
FAILED_EMBED_ADVICE = (
    "同じ本文で note_update_article をもう一度実行すると、登録できることがあります。"
    "登録できないときは、本文の URL を直してください。"
    "埋め込みではなくリンクにするときは、<URL> と書きます。"
)


def find_unregistered_embed_urls(html_body: str, registered_keys: set[str]) -> list[str]:
    """Return the URLs of the embeds in html_body whose key is not in registered_keys.

    Only figures with both data-src and a key are embeds here. Attachments and
    slides of note.com's editor have a key but no data-src, and whether
    note.com lists their keys is not known, so they are not checked (Issue #457).

    Args:
        html_body: HTML body of the article
        registered_keys: Keys in the article's embedded_contents

    Returns:
        URLs in body order
    """
    return [
        html.unescape(match.group(1))
        for match in EMBED_FIGURE_PATTERN.finditer(html_body)
        if match.group(2) not in registered_keys
    ]


@dataclass(frozen=True)
class EmbedResolution:
    """Result of resolving embed keys in an article body.

    Attributes:
        html: HTML body with resolved keys. Embeds that failed keep their
            placeholder keys.
        failed_urls: URLs of embeds whose server key could not be fetched,
            in body order. The caller must report them to the user (FR-007).
    """

    html: str
    failed_urls: list[str]


async def resolve_embed_keys(
    session: Session,
    html_body: str,
    article_key: str,
) -> EmbedResolution:
    """Replace random embed keys with server-registered keys.

    Finds all <figure> elements with embedded-content-key attribute and
    replaces their keys with server-registered keys obtained via API.

    This function should be called after markdown_to_html() conversion
    and before saving the article body to note.com.

    Issue #121: an API error for one embed does not stop the others.
    Issue #282: the URLs that failed are returned so the caller can report
    them; they are not only logged.

    Args:
        session: Authenticated session with valid cookies.
        html_body: HTML body containing figure elements with random embed keys.
        article_key: Article key where embeds will be inserted
                     (e.g., "n1234567890ab").

    Returns:
        EmbedResolution with the updated HTML and the URLs that failed.
    """
    # Find all embed figures in the HTML
    matches = list(EMBED_FIGURE_PATTERN.finditer(html_body))

    # The HTML between the keys. Keys are replaced by position: figures copied as
    # raw HTML may have the same one (Issue #475)
    parts: list[str] = []
    position = 0
    failed_urls: list[str] = []

    # Process each embed figure
    for match in matches:
        data_src = match.group(1)

        # Unescape the URL (it was escaped when generating HTML)
        url = html.unescape(data_src)

        # Skip if URL is not a supported embed URL
        service = get_embed_service(url)
        if service is None:
            continue

        # A figure written as raw HTML for a service not supported here: a key
        # registered as external-article would not fit it (Issue #262)
        written_service = _EMBEDDED_SERVICE_PATTERN.search(match.group(0))
        if service == _EXTERNAL_ARTICLE and written_service and written_service.group(1) != service:
            continue

        # Fetch server-registered key with error handling (Issue #121)
        try:
            server_key, _ = await fetch_embed_key(session, url, article_key)
            parts += [html_body[position : match.start(2)], server_key]
            position = match.end(2)
        except NoteAPIError as e:
            # Keep the placeholder key and report the URL; other embeds still resolve.
            logger.warning("Embed key fetch failed for %s: %s", url, e.message)
            failed_urls.append(url)

    parts.append(html_body[position:])
    return EmbedResolution(html="".join(parts), failed_urls=failed_urls)
