"""URLs of the services added in Issue #218 become their dedicated embeds, only in the forms that were registered."""

from __future__ import annotations

import re
from html import escape

import pytest

from note_mcp.api.embeds import get_embed_service
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_CODEPEN = "https://codepen.io/valhead/pen/nyQbLO"
_DOCSWELL = "https://www.docswell.com/s/praxi_S_pace/K4VVQL-python"
_VIMEO = "https://vimeo.com/76979871"
_NICONICO = "https://www.nicovideo.jp/watch/sm9"
_SOUNDCLOUD = "https://soundcloud.com/forss/flickermood"
_SPOTIFY = "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"
_APPLE_PODCASTS = "https://podcasts.apple.com/us/podcast/talk-python-to-me/id979020229"
_BLUESKY = "https://bsky.app/profile/bsky.app/post/3kh5rarr3gn2n"
# The DID of bsky.app
_BLUESKY_DID = "did:plc:z72i7hdynmk6r22z27h6tvur"

_SERVICES = [
    (_CODEPEN, "codepen"),
    (_DOCSWELL, "oembed"),
    (_VIMEO, "vimeo"),
    (_NICONICO, "niconico"),
    (_SOUNDCLOUD, "soundcloud"),
    (_SPOTIFY, "oembed"),
    (_APPLE_PODCASTS, "apple-podcast"),
    (_BLUESKY, "bluesky"),
]
_URLS = [url for url, _ in _SERVICES]

_FURTHER_FORMS = [
    (f"{_CODEPEN}?editors=1100", "codepen"),
    (_CODEPEN.replace("/pen/", "/full/"), "codepen"),
    (_CODEPEN.replace("/pen/", "/details/"), "codepen"),
    ("https://codepen.io/team/css-tricks/pen/ZGYZBx", "codepen"),
    (f"{_DOCSWELL}?a=1&b=2", "oembed"),
    (f"{_VIMEO}?share=copy", "vimeo"),
    ("https://player.vimeo.com/video/76979871", "vimeo"),
    (f"{_NICONICO}?from=10", "niconico"),
    (f"{_SOUNDCLOUD}?si=1", "soundcloud"),
    ("https://soundcloud.com/forss/tracks", "soundcloud"),
    ("https://soundcloud.com/freeambientmusic/sets/ambient-music", "soundcloud"),
    (f"{_SPOTIFY}?si=a", "oembed"),
    ("https://open.spotify.com/album/0bIumJekzhCF39qE59Q5ld", "oembed"),
    ("https://open.spotify.com/playlist/3r9Atus504uqFgTs4VgG50", "oembed"),
    ("https://open.spotify.com/artist/2wOqMjp9TyABvtHdOSOTUS", "oembed"),
    ("https://open.spotify.com/episode/2KusHSqtXBjREVnj0Ql97M", "oembed"),
    (f"{_APPLE_PODCASTS}?i=1", "apple-podcast"),
    ("https://podcasts.apple.com/us/podcast/id979020229", "apple-podcast"),
    ("https://bsky.app/profile/bsky.app", "bluesky"),
    (f"https://bsky.app/profile/{_BLUESKY_DID}", "bluesky"),
    (_BLUESKY.replace("profile/bsky.app", f"profile/{_BLUESKY_DID}"), "bluesky"),
]


def _html(markdown: str) -> str:
    """The HTML without the IDs and keys that differ on each call."""
    return re.sub(r'\s(?:name|id|embedded-content-key|contenteditable)="[^"]*"', "", markdown_to_html(markdown))


def _figure(url: str, service: str) -> str:
    return f'<figure data-src="{escape(url)}" embedded-service="{service}"></figure>'


class TestDedicatedForm:
    @pytest.mark.parametrize(("url", "service"), [*_SERVICES, *_FURTHER_FORMS])
    def test_url_line_is_the_dedicated_embed(self, url: str, service: str) -> None:
        assert _html(url) == _figure(url, service)

    @pytest.mark.parametrize(("url", "service"), [*_SERVICES, *_FURTHER_FORMS])
    def test_round_trip(self, url: str, service: str) -> None:
        html = _figure(url, service)

        assert _html(html_to_markdown(html)) == html

    @pytest.mark.parametrize(("url", "service"), _SERVICES)
    def test_saving_an_existing_card_again_makes_it_the_dedicated_embed(self, url: str, service: str) -> None:
        assert _html(html_to_markdown(_figure(url, "external-article"))) == _figure(url, service)


class TestStaysCard:
    """Forms that failed, were not tried, or cannot be told from other pages."""

    @pytest.mark.parametrize("url", _URLS)
    def test_http_trailing_slash_and_fragment(self, url: str) -> None:
        for form in (url.replace("https://", "http://"), f"{url}/", f"{url}/?a=1", f"{url}#a", f"{url}?a=1#b"):
            assert get_embed_service(form) == "external-article", form

    @pytest.mark.parametrize(
        "url",
        [
            "https://codepen.io/valhead",
            "https://codepen.io/team/css-tricks/full/ZGYZBx",
            "https://docswell.com/s/kyoto-kaira/ZN7JMV-2026-04-30-210720",
            "https://www.docswell.com/tag/python",
            "https://vimeo.com/",
            # Not only digits; made from the URL above, not a page that exists
            f"{_VIMEO}a",
            _NICONICO.replace("www.", ""),
            "https://soundcloud.com/forss",
            "https://soundcloud.com/freeambientmusic/sets",
            "https://soundcloud.com/freeambientmusic/sets?si=1",
            "https://soundcloud.com/freeambientmusic/sets/ambient-music?si=1",
            "https://soundcloud.com/pages/contact",
            "https://soundcloud.com/pages/contact?si=1",
            # 404 as soundcloud, registered as a card (dev account, 2026-12-03, Issue #475)
            "https://soundcloud.com/search/sounds?q=a",
            "https://m.soundcloud.com/spitbox/sets/ambient",
            "https://open.spotify.com/",
            _APPLE_PODCASTS.replace("/us/", "/"),
            "https://bsky.app/",
            f"{_BLUESKY}?a=1",
            "https://bsky.app/profile/bsky.app?a=1",
        ],
    )
    def test_other_form(self, url: str) -> None:
        assert get_embed_service(url) == "external-article"


class TestInsideOtherBlocks:
    """The URLs stay text there, as before: only EMBED_PATTERNS apply in list items and HTML blocks."""

    @pytest.mark.parametrize("url", _URLS)
    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("- {}", "<ul><li><p>{}</p></li></ul>"),
            ("- {}\n\n- b", "<ul><li><p>{}</p></li><li><p>b</p></li></ul>"),
            ("- a\n\n  {}", "<ul><li><p>a</p><p>{}</p></li></ul>"),
            ("> {}", "<figure><blockquote><p>{}</p></blockquote><figcaption></figcaption></figure>"),
            ("<div>\n<p>{}</p>\n</div>", "<div><p>{}</p></div>"),
        ],
    )
    def test_stays_text(self, url: str, markdown: str, expected: str) -> None:
        assert _html(markdown.format(url)) == expected.format(url)
