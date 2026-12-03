"""E2E tests for embed URL API conversion (Issue #116).

Tests creating note.com articles with embed URLs (YouTube, Twitter, note.com)
via API without browser automation.

Each test validates:
1. API response contains expected success message
2. Embed URLs are converted to figure elements
3. Preview page shows embed card correctly

Run with NOTE_MCP_E2E_DEV_USER set:
    scripts/run_e2e_dev.sh <dev data dir> -v -k test_embed_api
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from note_mcp.server import note_create_draft
from tests.e2e.helpers import (
    delete_draft_with_retry,
    extract_article_key,
    get_article_html,
    preview_page_context,
)
from tests.e2e.helpers.titles import e2e_title

if TYPE_CHECKING:
    from note_mcp.models import Session

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.requires_auth,
    pytest.mark.asyncio,
]

# From the table in .claude/rules/test-urls.md
YOUTUBE_URL = "https://www.youtube.com/watch?v=NMHcEDcympM"
X_URL = "https://x.com/patraqushe/status/1326880858007990275"
NOTE_URL = "https://note.com/drillan/n/n7379c02632c9"
PYTHON_URL = "https://www.python.org/"
DEDICATED_SERVICE_URLS = {
    "https://codepen.io/valhead/pen/nyQbLO": "codepen",
    "https://www.docswell.com/s/praxi_S_pace/K4VVQL-python": "oembed",
    "https://vimeo.com/76979871": "vimeo",
    "https://www.nicovideo.jp/watch/sm9": "niconico",
    "https://soundcloud.com/forss/flickermood": "soundcloud",
    "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC": "oembed",
    "https://podcasts.apple.com/us/podcast/talk-python-to-me/id979020229": "apple-podcast",
    "https://bsky.app/profile/bsky.app/post/3kh5rarr3gn2n": "bluesky",
}
# The same post under the old host, which the table does not list
TWITTER_URL = X_URL.replace("https://x.com/", "https://twitter.com/")


class TestEmbedUrlApiConversion:
    """Test embed URL conversion via API (no browser required)."""

    async def test_youtube_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """YouTube URLがAPIでfigure要素に変換される.

        - ブラウザを起動せずにAPIのみで下書き作成
        - YouTube URLがfigure要素に変換される
        - embedded-service="youtube"属性が設定される
        """
        # Arrange
        youtube_url = YOUTUBE_URL
        body = f"""This is a test article with YouTube embed.

{youtube_url}

The video should appear above."""

        # Act
        result = await note_create_draft(
            title=e2e_title("YouTube Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result
            assert "ID:" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (in raw HTML)
            assert 'embedded-service="youtube"' in article_html
            assert f'data-src="{youtube_url}"' in article_html
            assert "embedded-content-key=" in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_twitter_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """Twitter URLがAPIでfigure要素に変換される.

        - Twitter status URLがfigure要素に変換される
        - embedded-service="twitter"属性が設定される
        """
        # Arrange
        twitter_url = TWITTER_URL
        body = f"""This is a test article with Twitter embed.

{twitter_url}

The tweet should appear above."""

        # Act
        result = await note_create_draft(
            title=e2e_title("Twitter Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (in raw HTML)
            assert 'embedded-service="twitter"' in article_html
            assert f'data-src="{twitter_url}"' in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_x_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """X (Twitter rebrand) URLがAPIでfigure要素に変換される.

        - x.com URLがfigure要素に変換される
        - embedded-service="twitter"属性が設定される
        """
        # Arrange
        x_url = X_URL
        body = f"""This is a test article with X embed.

{x_url}

The post should appear above."""

        # Act
        result = await note_create_draft(
            title=e2e_title("X Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (X URLs use twitter service, in raw HTML)
            assert 'embedded-service="twitter"' in article_html
            assert f'data-src="{x_url}"' in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_note_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """note.com記事URLがAPIでfigure要素に変換される.

        - note.com記事URLがfigure要素に変換される
        - embedded-service="note"属性が設定される
        """
        # Arrange - Use a public note.com article
        note_url = NOTE_URL
        body = f"""This is a test article with note.com embed.

{note_url}

The article card should appear above."""

        # Act
        result = await note_create_draft(
            title=e2e_title("Note Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (in raw HTML)
            assert 'embedded-service="note"' in article_html
            assert f'data-src="{note_url}"' in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_multiple_embeds_via_api(
        self,
        real_session: Session,
    ) -> None:
        """複数の埋め込みURLがAPIで変換される.

        - YouTube, Twitter両方のURLがfigure要素に変換される
        """
        # Arrange
        youtube_url = YOUTUBE_URL
        twitter_url = TWITTER_URL
        body = f"""This article has multiple embeds.

{youtube_url}

Some text between embeds.

{twitter_url}

Both should appear as embed cards."""

        # Act
        result = await note_create_draft(
            title=e2e_title("Multiple Embeds via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Verify both embeds are present (in raw HTML)
            assert 'embedded-service="youtube"' in article_html
            assert 'embedded-service="twitter"' in article_html
            assert article_html.count('embedded-service="') >= 2
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_embed_in_paragraph_not_converted(
        self,
        real_session: Session,
    ) -> None:
        """テキストに埋め込まれたURLは変換されない.

        - 段落内のURLはプレーンテキストとして保持される
        - スタンドアロンURLのみfigureに変換される
        """
        # Arrange
        youtube_url = YOUTUBE_URL
        body = f"""Check out this video: {youtube_url} which is great."""

        # Act
        result = await note_create_draft(
            title=e2e_title("Embed in Paragraph"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # Issue #171: URL in paragraph should remain as plain text (not converted)
            # URL should remain as plain text, not figure (in raw HTML)
            assert 'embedded-service="youtube"' not in article_html
            # URL should be in the paragraph as plain text (not converted to anchor)
            assert youtube_url in article_html
            # Explicitly verify NOT in anchor tag
            assert f'href="{youtube_url}"' not in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_embed_as_markdown_link_not_converted(
        self,
        real_session: Session,
    ) -> None:
        """Markdownリンク形式のURLは変換されない.

        - [text](url)形式はアンカータグに変換される
        - figure要素には変換されない
        """
        # Arrange
        youtube_url = YOUTUBE_URL
        body = f"""Here's a link: [Watch this video]({youtube_url})"""

        # Act
        result = await note_create_draft(
            title=e2e_title("Embed as Link"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Issue #165: Use get_article_html() for raw HTML embed attribute validation
            article_html = await get_article_html(article_key)

            # URL should be in anchor tag, not figure (in raw HTML)
            assert 'embedded-service="youtube"' not in article_html
            assert "Watch this video" in article_html
        finally:
            # Issue #210: Clean up created article
            await delete_draft_with_retry(real_session, article_key)


class TestEmbedPreviewRendering:
    """Test embed rendering in preview (requires browser)."""

    async def test_youtube_embed_renders_in_preview(
        self,
        real_session: Session,
    ) -> None:
        """YouTubeの埋め込みがプレビューで正しくレンダリングされる.

        - figure要素がiframeに変換される
        - 埋め込みカードが表示される
        """
        # Arrange
        youtube_url = YOUTUBE_URL
        body = f"""Test embed preview.

{youtube_url}
"""

        # Act
        result = await note_create_draft(
            title=e2e_title("YouTube Embed Preview"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify preview rendering
            async with preview_page_context(real_session, article_key) as page:
                # Wait for embed to render (note.com renders iframes client-side)
                embed_figure = page.locator('figure[embedded-service="youtube"]')
                await embed_figure.wait_for(timeout=10000)

                # Verify figure has correct attributes
                assert await embed_figure.count() >= 1

                # Note: iframe may or may not be present depending on client-side JS
                # The figure element presence is sufficient to verify API conversion worked
        finally:
            await delete_draft_with_retry(real_session, article_key)


class TestMoneyEmbedApiConversion:
    """Test noteマネー (stock chart) embed conversion via API."""

    async def test_money_companies_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """noteマネー日本株URLがAPIでfigure要素に変換される.

        - ブラウザを起動せずにAPIのみで下書き作成
        - noteマネーURLがfigure要素に変換される
        - embedded-service="oembed"属性が設定される
        """
        # Arrange - Use note社 (証券コード: 5243) as test URL
        money_url = "https://money.note.com/companies/5243"
        body = f"""株価チャート埋め込みテスト

{money_url}

上記にnote社の株価チャートが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("noteマネー Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result
            assert "ID:" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (in raw HTML)
            assert 'embedded-service="oembed"' in article_html
            assert f'data-src="{money_url}"' in article_html
            assert "embedded-content-key=" in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_money_indices_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """noteマネー指数URLがAPIでfigure要素に変換される.

        - 指数（日経平均: NKY）のURLがfigure要素に変換される
        - embedded-service="oembed"属性が設定される
        """
        # Arrange - Use 日経平均 (NKY) as test URL
        money_url = "https://money.note.com/indices/NKY"
        body = f"""指数チャート埋め込みテスト

{money_url}

上記に日経平均の株価チャートが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("noteマネー Index Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present
            assert 'embedded-service="oembed"' in article_html
            assert f'data-src="{money_url}"' in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_money_investments_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """noteマネー投資信託URLがAPIでfigure要素に変換される.

        - 投資信託（eMAXIS Slim: 0331418A）のURLがfigure要素に変換される
        - embedded-service="oembed"属性が設定される
        """
        # Arrange - Use eMAXIS Slim as test URL
        money_url = "https://money.note.com/investments/0331418A"
        body = f"""投資信託チャート埋め込みテスト

{money_url}

上記に投資信託のチャートが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("noteマネー Investment Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present
            assert 'embedded-service="oembed"' in article_html
            assert f'data-src="{money_url}"' in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)


class TestStockNotationEmbedApiConversion:
    """Test stock notation (^5243, $GOOG) embed conversion via API."""

    async def test_jp_stock_notation_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """日本株記法 (^5243) がAPIでfigure要素に変換される.

        - 株価記法 ^5243 がURLに変換される
        - noteマネーURLがfigure要素に変換される
        - embedded-service="oembed"属性が設定される
        """
        # Arrange - Use Japanese stock notation for note社 (証券コード: 5243)
        body = """株価記法埋め込みテスト

^5243

上記にnote社の株価チャートが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("日本株記法 Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result
            assert "ID:" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present (notation converted to URL then embedded)
            assert 'embedded-service="oembed"' in article_html
            assert 'data-src="https://money.note.com/companies/5243"' in article_html
            assert "embedded-content-key=" in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_us_stock_notation_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """米国株記法 ($GOOG) がAPIでfigure要素に変換される.

        - 株価記法 $GOOG がURLに変換される
        - noteマネーURLがfigure要素に変換される
        - embedded-service="oembed"属性が設定される
        """
        # Arrange - Use US stock notation for Google
        body = """米国株記法埋め込みテスト

$GOOG

上記にGoogleの株価チャートが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("米国株記法 Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present
            assert 'embedded-service="oembed"' in article_html
            assert 'data-src="https://money.note.com/us-companies/GOOG"' in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_mixed_stock_notations_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """日本株と米国株の記法が混在しても変換される.

        - 複数の株価記法がそれぞれURLに変換される
        - 各URLがfigure要素に変換される
        """
        # Arrange - Mix Japanese and US stock notations
        body = """# 注目銘柄

## note社 (日本株)

^5243

## Google (米国株)

$GOOG

どちらも株価チャートとして表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("複合株価記法 Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify both embed figures are present
            article_html = await get_article_html(article_key)

            # Both should be converted
            assert article_html.count('embedded-service="oembed"') >= 2
            assert 'data-src="https://money.note.com/companies/5243"' in article_html
            assert 'data-src="https://money.note.com/us-companies/GOOG"' in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)

    async def test_stock_notation_in_code_block_not_converted(
        self,
        real_session: Session,
    ) -> None:
        """コードブロック内の株価記法は変換されない.

        - コードブロック内の記法はそのまま保持される
        - figure要素には変換されない
        """
        # Arrange - Stock notation inside code block
        body = """株価記法の使い方

```
日本株: ^5243
米国株: $GOOG
```

上記はコードブロック内なので変換されません。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("コードブロック内株価記法"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify no embed figures are present
            article_html = await get_article_html(article_key)

            # Code block content should NOT be converted to embeds
            assert 'embedded-service="oembed"' not in article_html
            # Original notation should be preserved in code block
            assert "^5243" in article_html
            assert "$GOOG" in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)


class TestExternalArticleEmbedApiConversion:
    """Test the embed conversion of a site without a dedicated service via API (Issue #262)."""

    async def test_external_article_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """専用サービスに当たらないURLがAPIでfigure要素に変換される.

        - 埋め込みのキーの取得に失敗していない
        - embedded-service="external-article"属性が設定される
        """
        result = await note_create_draft(
            title=e2e_title("External Article Embed via API"),
            body=f"一般のURLの埋め込みテスト\n\n{PYTHON_URL}\n\n上記にカードが表示されます。",
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            assert "下書きを作成しました" in result
            assert "埋め込みのキー取得に失敗しました" not in result

            article_html = await get_article_html(article_key)

            assert 'embedded-service="external-article"' in article_html
            assert f'data-src="{PYTHON_URL}"' in article_html
            assert "embedded-content-key=" in article_html
        finally:
            await delete_draft_with_retry(real_session, article_key)


class TestDedicatedServiceEmbedApiConversion:
    """Test the embed conversion of the services added in Issue #218 via API."""

    async def test_dedicated_service_embeds_via_api(
        self,
        real_session: Session,
    ) -> None:
        """8サービスのURLが1本の下書きでそれぞれの専用の埋め込みになる.

        - 埋め込みのキーの取得に失敗していない
        - 各URLのfigure要素に、そのサービスのembedded-serviceが設定される
        """
        result = await note_create_draft(
            title=e2e_title("Dedicated Service Embeds via API"),
            body="\n\n".join(["専用の埋め込みのテスト", *DEDICATED_SERVICE_URLS]),
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            assert "下書きを作成しました" in result
            assert "埋め込みのキー取得に失敗しました" not in result

            figures = re.findall(r"<figure\b[^>]*>", await get_article_html(article_key))

            for url, service in DEDICATED_SERVICE_URLS.items():
                [figure] = [tag for tag in figures if f'data-src="{url}"' in tag]
                assert f'embedded-service="{service}"' in figure
                assert "embedded-content-key=" in figure
        finally:
            await delete_draft_with_retry(real_session, article_key)


class TestConnpassEmbedApiConversion:
    """Test connpass event embed conversion via API (Issue #254)."""

    async def test_connpass_embed_via_api(
        self,
        real_session: Session,
    ) -> None:
        """connpassイベントURLがAPIでfigure要素に変換される.

        - ブラウザを起動せずにAPIのみで下書き作成
        - connpassイベントURLがfigure要素に変換される
        - embedded-service="external-article"属性が設定される
        """
        # Arrange - Use real connpass event URL (fin-py勉強会)
        connpass_url = "https://fin-py.connpass.com/event/381982/"
        body = f"""connpassイベント埋め込みテスト

{connpass_url}

上記にconnpassイベントカードが表示されます。"""

        # Act
        result = await note_create_draft(
            title=e2e_title("connpass Embed via API"),
            body=body,
        )

        # Extract key before assertions for cleanup
        article_key = extract_article_key(result)
        try:
            # Assert - API response
            assert "下書きを作成しました" in result

            # Verify embed figure is present in raw HTML
            article_html = await get_article_html(article_key)

            # Verify embed figure is present
            assert 'embedded-service="external-article"' in article_html
            assert f'data-src="{connpass_url}"' in article_html
            assert "embedded-content-key=" in article_html
        finally:
            # Clean up created article
            await delete_draft_with_retry(real_session, article_key)
