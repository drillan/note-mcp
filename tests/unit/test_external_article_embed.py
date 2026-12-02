"""A line holding only a URL becomes an embed, whatever the site is (Issue #262)."""

from __future__ import annotations

import re
import time
from html import escape
from unittest.mock import AsyncMock, patch

import pytest

from note_mcp.api.embeds import fetch_embed_key, generate_embed_html, get_embed_service, resolve_embed_keys
from note_mcp.models import ErrorCode, NoteAPIError, Session
from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_SITE = "https://example.com/"
_PYTHON = "https://www.python.org/"
_YOUTUBE = "https://www.youtube.com/watch?v=NMHcEDcympM"
_X = "https://x.com/patraqushe/status/1326880858007990275"
_NOTE = "https://note.com/drillan/n/n7379c02632c9"
_GIST = "https://gist.github.com/drillan/71aab0a37b413be66bedf6c011d7cd37"
_REPOSITORY = "https://github.com/drillan/note-mcp"
_SLIDES = "https://docs.google.com/presentation/d/1W543BSd-hHANrJOzCPyNf-r3x0s5s7ljc9xA7a7x960/edit"
_SPEAKERDECK = "https://speakerdeck.com/tomohisa/introducing-decider-pattern-with-event-sourcing"
_ARTICLE_KEY = "n1234567890ab"


def _html(markdown: str) -> str:
    """The HTML without the IDs and keys that differ on each call."""
    return re.sub(r'\s(?:name|id|embedded-content-key|contenteditable)="[^"]*"', "", markdown_to_html(markdown))


def _card(url: str, service: str = "external-article") -> str:
    return f'<figure data-src="{escape(url)}" embedded-service="{service}"></figure>'


def _session() -> Session:
    return Session(cookies={"XSRF-TOKEN": "test"}, user_id="1", username="u", created_at=int(time.time()))


class TestService:
    @pytest.mark.parametrize(
        ("url", "service"),
        [
            (_SITE, "external-article"),
            (f"{_PYTHON}?a=1&b=2", "external-article"),
            ("http://example.com/", "external-article"),
            ("http://localhost:3000", "external-article"),
            ("https://note.com/drillan", "external-article"),
            (f"{_YOUTUBE}&t=10s", "youtube"),
            ("https://m.youtube.com/watch?v=NMHcEDcympM", "youtube"),
            ("https://www.youtube.com/live/NMHcEDcympM?si=a", "youtube"),
            ("https://www.youtube.com/shorts/NMHcEDcympM", "youtube"),
            ("https://youtu.be/NMHcEDcympM?t=10", "youtube"),
            (f"{_X}?s=20", "twitter"),
            (f"{_X}/photo/1", "twitter"),
            (_X.replace("x.com", "mobile.x.com"), "twitter"),
            (_X.replace("x.com", "mobile.twitter.com"), "twitter"),
            (f"{_NOTE}?a=1", "note"),
            (f"{_NOTE}#b", "note"),
            (f"{_GIST}?permalink_comment_id=1", "gist"),
            (f"{_SPEAKERDECK}?slide=2", "speakerdeck"),
            (f"{_SLIDES}?a=1&b=2", "googlepresentation"),
            (_REPOSITORY, "githubRepository"),
            (f"{_REPOSITORY}?tab=readme-ov-file#readme", "githubRepository"),
            (f"{_REPOSITORY}/issues/262", "external-article"),
            (f"{_REPOSITORY}/blob/main/README.md", "external-article"),
        ],
    )
    def test_service_of_url(self, url: str, service: str) -> None:
        assert get_embed_service(url) == service

    @pytest.mark.parametrize(
        "text",
        [
            f"{_SITE}を参照",
            f"{_YOUTUBE}を参照",
            f"{_X}を参照",
            f"{_SITE}。",
            f"{_SITE} text",
            f"{_SITE}\n",
            f"{_SITE}<b>c</b>",
            f"{_SITE}`c`",
            f"{_SITE}[a]({_PYTHON})",
            "https://",
            "https://...",
            "ftp://example.com/",
            "mailto:a@example.com",
        ],
    )
    def test_not_a_url(self, text: str) -> None:
        assert get_embed_service(text) is None


class TestLine:
    @pytest.mark.parametrize("url", [_SITE, _PYTHON, f"{_SITE}__init__.py", f"{_SITE}*a*", f"{_SITE}a_b_c~~d~~"])
    def test_url_line_is_a_card(self, url: str) -> None:
        assert _html(url) == _card(url)

    def test_lines_next_to_it_are_blocks_of_their_own(self) -> None:
        assert _html(f"x\n{_SITE}\ny") == f"<p>x</p>{_card(_SITE)}<p>y</p>"
        assert _html(f"- a\n{_SITE}") == f"<ul><li><p>a</p></li></ul>{_card(_SITE)}"
        assert _html(f"{_SITE}\n{_PYTHON}") == _card(_SITE) + _card(_PYTHON)

    @pytest.mark.parametrize("line", [f"  {_SITE}", f"{_SITE}  ", f"　{_SITE}"])
    def test_space_around_a_url_alone_in_its_paragraph(self, line: str) -> None:
        """As for the dedicated services."""
        assert _html(f"x\n\n{line}\n\ny") == f"<p>x</p>{_card(_SITE)}<p>y</p>"

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (f"<{_SITE}>", f'<p><a href="{_SITE}">{_SITE}</a></p>'),
            (f"[a]({_SITE})", f'<p><a href="{_SITE}">a</a></p>'),
            (f"見て {_SITE} です", f"<p>見て {_SITE} です</p>"),
            (f"{_SITE}を参照", f"<p>{_SITE}を参照</p>"),
            (f"{_YOUTUBE}を参照", f"<p>{_YOUTUBE}を参照</p>"),
            (f"  {_SITE}\n  {_PYTHON}", f"<p>{_SITE}<br>{_PYTHON}</p>"),
            (f"- {_SITE}", f"<ul><li><p>{_SITE}</p></li></ul>"),
            (f"- {_SITE}\n\n- b", f"<ul><li><p>{_SITE}</p></li><li><p>b</p></li></ul>"),
            (f"- a\n\n  {_SITE}", f"<ul><li><p>a</p><p>{_SITE}</p></li></ul>"),
            (f"- a\n\n  {_YOUTUBE}&t=1", f"<ul><li><p>a</p><p>{_YOUTUBE}&amp;t=1</p></li></ul>"),
            (f"> {_SITE}", f"<figure><blockquote><p>{_SITE}</p></blockquote><figcaption></figcaption></figure>"),
            (f"```\n{_SITE}\n```", f'<pre class="codeBlock"><code>{_SITE}\n</code></pre>'),
            (f"    {_SITE}", f'<pre class="codeBlock"><code>{_SITE}\n</code></pre>'),
            (f"<div>\n{_SITE}\n</div>", f"<div>{_SITE}</div>"),
            (f"<div>\n<p>{_SITE}</p>\n</div>", f"<div><p>{_SITE}</p></div>"),
        ],
    )
    def test_result_is_as_before(self, markdown: str, expected: str) -> None:
        assert _html(markdown) == expected

    def test_url_between_raw_blockquote_tags_stays_text(self) -> None:
        for url in (_SITE, _YOUTUBE):
            html = _html(f"<blockquote>\n\n{url}\n\n</blockquote>")
            assert "embedded-service" not in html
            assert f"<p>{url}</p>" in html

    @pytest.mark.parametrize(
        "markdown", [f"- {_YOUTUBE}\n\n- b", f"- a\n\n  {_YOUTUBE}", f"<div>\n<p>{_YOUTUBE}</p>\n</div>"]
    )
    def test_dedicated_service_in_item_and_html_block_is_as_before(self, markdown: str) -> None:
        assert _card(_YOUTUBE, "youtube") in _html(markdown)


class TestUrlIsEscapedOnce:
    @pytest.mark.parametrize(
        ("written", "url"),
        [
            ("?a=1&b=2&c=3", "?a=1&b=2&c=3"),
            ("?a='x'&b=\"y\"", "?a='x'&b=\"y\""),
            # Markdown reads a character reference as the character, in text and in link URLs
            ("?a=1&amp;b=2", "?a=1&b=2"),
            ("?a=1&amp;amp;b=2", "?a=1&amp;b=2"),
            ("?a=1&copy=2", "?a=1&copy=2"),
        ],
    )
    @pytest.mark.parametrize(("base", "service"), [(_SITE, "external-article"), (_SLIDES, "googlepresentation")])
    @pytest.mark.parametrize("indent", ["", "  "])
    @pytest.mark.asyncio
    async def test_data_src_and_registered_url(
        self, written: str, url: str, base: str, service: str, indent: str
    ) -> None:
        html = markdown_to_html(indent + base + written)

        assert f'data-src="{escape(base + url)}"' in html
        with patch("note_mcp.api.embeds.fetch_embed_key", new_callable=AsyncMock) as fetch:
            fetch.return_value = ("embserver", "")
            await resolve_embed_keys(_session(), html, _ARTICLE_KEY)
        assert [call.args[1] for call in fetch.call_args_list] == [base + url]
        assert f'embedded-service="{service}"' in html


class TestNoteArticle:
    @pytest.mark.parametrize("suffix", ["?a=1&b=2", "#b", "?a=1#b"])
    def test_data_src_has_no_query_and_fragment(self, suffix: str) -> None:
        assert _html(_NOTE + suffix) == _card(_NOTE, "note")
        assert f'data-src="{_NOTE}"' in generate_embed_html(_NOTE + suffix)

    @pytest.mark.asyncio
    async def test_registered_without_query(self) -> None:
        with patch("note_mcp.api.embeds._fetch_note_embed_key", new_callable=AsyncMock) as fetch:
            fetch.return_value = ("embserver", "")
            await fetch_embed_key(_session(), f"{_NOTE}?a=1", _ARTICLE_KEY)

        assert fetch.call_args.args[1] == _NOTE


class TestResolve:
    @pytest.mark.asyncio
    async def test_same_url_twice(self) -> None:
        html = markdown_to_html(f"{_SITE}\n\n{_SITE}")
        with patch("note_mcp.api.embeds.fetch_embed_key", new_callable=AsyncMock) as fetch:
            fetch.side_effect = [("embserver1", ""), ("embserver2", "")]
            resolution = await resolve_embed_keys(_session(), html, _ARTICLE_KEY)

        assert re.findall(r'embedded-content-key="([^"]+)"', resolution.html) == ["embserver1", "embserver2"]
        assert resolution.failed_urls == []

    @pytest.mark.asyncio
    async def test_failed_url_is_reported_and_not_made_a_link(self) -> None:
        html = markdown_to_html(_SITE)
        with patch("note_mcp.api.embeds.fetch_embed_key", new_callable=AsyncMock) as fetch:
            fetch.side_effect = NoteAPIError(code=ErrorCode.API_ERROR, message="400")
            resolution = await resolve_embed_keys(_session(), html, _ARTICLE_KEY)

        assert resolution.html == html
        assert resolution.failed_urls == [_SITE]

    @pytest.mark.asyncio
    async def test_figure_of_a_service_not_supported_here_keeps_its_key(self) -> None:
        """Written as raw HTML; a key registered as external-article would not fit it."""
        html = f'<figure data-src="{_SITE}" embedded-service="codepen" embedded-content-key="emb1"></figure>'
        with patch("note_mcp.api.embeds.fetch_embed_key", new_callable=AsyncMock) as fetch:
            resolution = await resolve_embed_keys(_session(), html, _ARTICLE_KEY)

        fetch.assert_not_called()
        assert resolution.html == html


class TestRoundTrip:
    @pytest.mark.parametrize(
        "url", [_SITE, f"{_SITE}?a=1&b=2", f"{_SITE}?a=1&amp;b=2", f"{_SITE}__init__.py", f"{_SITE}?a=\"b\"&c='d'"]
    )
    def test_card(self, url: str) -> None:
        assert _html(html_to_markdown(_card(url))) == _card(url)

    def test_link_made_by_the_editor_after_a_failed_registration(self) -> None:
        html = f'<p><a href="{_SITE}">{_SITE}</a></p>'

        assert _html(html_to_markdown(html)) == html

    @pytest.mark.parametrize(
        "line",
        [
            _SITE,
            f"{_SITE}?a=1&amp;b=2",
            f"{_SITE}?a=1&amp;amp;b=2",
            f"{_SITE}__init__.py",
            f"{_SITE}*b*",
            f"{_SITE}<strong>b</strong>",
            f"{_SITE}を参照",
        ],
    )
    @pytest.mark.parametrize("template", ["<p>a<br>{}</p>", "<p>{}<br>a</p>", "<p>a<br>{}<br>b</p>"])
    def test_url_line_of_a_paragraph_stays_in_it(self, template: str, line: str) -> None:
        html = template.format(line)

        assert _html(html_to_markdown(html)) == html

    def test_url_after_line_break_is_escaped_at_the_colon_only(self) -> None:
        assert html_to_markdown(f"<p>a<br>{_SITE}</p>") == "a\nhttps\\://example.com/"

    def test_paragraph_of_only_the_url_text_becomes_a_card(self) -> None:
        markdown = html_to_markdown(f"<p>{_SITE}</p>")

        assert markdown == "https\\://example.com/"
        assert _html(markdown) == _card(_SITE)
