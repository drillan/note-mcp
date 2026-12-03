"""Validation helpers for E2E testing.

Provides utilities for validating Markdown-to-HTML conversion
on note.com's preview pages.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup
from playwright.async_api import Error as PlaywrightError

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page

_HEADING_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
# An in-page link at the top of the page, which is no part of the TOC
_SKIP_LINK_TEXT = "メインコンテンツへスキップ"
_TOC_POLL_INTERVAL_MS = 200


def _toc_link_texts(page_html: str) -> list[str]:
    """Return the texts of the in-page links, without the skip link and links inside headings.

    note.com shows the TOC inside the article body, as links to "#" and the
    name of each heading (measured on 2026-12-03). The links are not looked up
    by class name, because class names can change.
    """
    links = BeautifulSoup(page_html, "html.parser").select('a[href^="#"]')
    texts = [" ".join(link.get_text().split()) for link in links if link.find_parent(_HEADING_TAGS) is None]
    return [text for text in texts if text != _SKIP_LINK_TEXT]


@dataclass
class ValidationResult:
    """検証結果を表すデータクラス。

    Attributes:
        success: 検証成功かどうか
        expected: 期待されるHTML要素（セレクタ形式）
        actual: 実際に見つかった要素（テキストまたはNone）
        message: 詳細メッセージ（成功時は確認内容、失敗時はエラー詳細）
    """

    success: bool
    expected: str
    actual: str | None
    message: str


class PreviewValidator:
    """プレビューページのHTML要素を検証するヘルパー。

    note.comのプレビューページでMarkdown変換結果を検証する。
    各メソッドはPlaywrightのLocatorを使用して要素を検索し、
    ValidationResultを返す。

    Attributes:
        page: Playwright Pageインスタンス
    """

    def __init__(self, page: Page) -> None:
        """Initialize validator with a Playwright page.

        Args:
            page: Playwright Page instance to validate
        """
        self.page = page

    async def _validate_element(
        self,
        locator: Locator,
        expected_description: str,
        *,
        truncate_length: int | None = None,
    ) -> ValidationResult:
        """共通のバリデーションロジック。

        Args:
            locator: 検証対象のPlaywright Locator
            expected_description: 期待される要素の説明（エラーメッセージ用）
            truncate_length: 実際のテキストを切り詰める長さ（Noneで切り詰めなし）

        Returns:
            ValidationResult with success=True if element is found
        """
        try:
            count = await locator.count()
            if count > 0:
                actual_text = await locator.first.inner_text()
                display_text = actual_text
                if truncate_length and len(actual_text) > truncate_length:
                    display_text = actual_text[:truncate_length] + "..."
                return ValidationResult(
                    success=True,
                    expected=expected_description,
                    actual=actual_text,
                    message=f"Found: {display_text}",
                )
            else:
                return ValidationResult(
                    success=False,
                    expected=expected_description,
                    actual=None,
                    message=f"No element found matching: {expected_description}",
                )
        except PlaywrightError as e:
            return ValidationResult(
                success=False,
                expected=expected_description,
                actual=None,
                message=f"Playwright error: {e}",
            )

    async def validate_heading(self, level: int, text: str) -> ValidationResult:
        """見出しが正しく変換されているか検証。

        Args:
            level: 見出しレベル（2 or 3）
            text: 見出しテキスト

        Returns:
            ValidationResult with success=True if <h{level}> contains text
        """
        selector = f"h{level}"
        locator = self.page.locator(selector).filter(has_text=text)
        return await self._validate_element(locator, f"<h{level}> containing '{text}'")

    async def validate_strikethrough(self, text: str) -> ValidationResult:
        """打消し線が正しく変換されているか検証。

        Args:
            text: 打消し線で囲まれるテキスト

        Returns:
            ValidationResult with success=True if <s> contains text
        """
        locator = self.page.locator("s").filter(has_text=text)
        return await self._validate_element(locator, f"<s> containing '{text}'")

    async def validate_code_block(self, code: str) -> ValidationResult:
        """コードブロックが正しく変換されているか検証。

        Args:
            code: コード内容

        Returns:
            ValidationResult with success=True if <pre><code> contains code
        """
        # note.comのコードブロック構造: <pre><code>...</code></pre>
        locator = self.page.locator("pre code").filter(has_text=code)
        return await self._validate_element(locator, f"<pre><code> containing '{code}'", truncate_length=50)

    async def validate_alignment(self, text: str, alignment: str) -> ValidationResult:
        """テキスト配置が正しく適用されているか検証。

        Args:
            text: テキスト内容
            alignment: 配置（"center", "right", "left"）

        Returns:
            ValidationResult with success=True if element has correct text-align style
        """
        # text-align: {alignment} スタイルを持つ要素を検索
        selector = f"[style*='text-align: {alignment}']"
        locator = self.page.locator(selector).filter(has_text=text)
        return await self._validate_element(locator, f"Element with text-align: {alignment} containing '{text}'")

    async def validate_toc(self, headings: list[str], timeout_ms: int = 5000) -> ValidationResult:
        """目次（TOC）に見出しが並んでいるか検証。

        表示された目次は、見出しの文字を持つページ内リンクの並びになる
        （2026-12-03に確認、Issue #486）。<table-of-contents> 要素は、目次が
        表示されないときに空のまま残るので、あっても成功にしない。

        Args:
            headings: 目次に並ぶはずの見出しの文字（記事に出る順）
            timeout_ms: 記事本文と目次の、それぞれの出現を待つ上限（ミリ秒）

        Returns:
            ValidationResult with success=True if the TOC links are exactly the headings

        Raises:
            ValueError: If headings is empty, which a page without a TOC would match
        """
        if not headings:
            raise ValueError("headings must not be empty")

        failure = await self._wait_for_article_body(timeout_ms)
        if failure:
            return failure

        expected = f"TOC links {headings}"
        deadline = time.monotonic() + timeout_ms / 1000
        try:
            # 目次は本文より後に描画されることがあるので、並ぶまで読み直す
            while (links := _toc_link_texts(await self.page.content())) != headings:
                if time.monotonic() >= deadline:
                    return ValidationResult(
                        success=False,
                        expected=expected,
                        actual=str(links),
                        message=f"Expected {expected}, found {links}",
                    )
                await self.page.wait_for_timeout(_TOC_POLL_INTERVAL_MS)
        except PlaywrightError as e:
            return ValidationResult(success=False, expected=expected, actual=None, message=f"Playwright error: {e}")
        return ValidationResult(success=True, expected=expected, actual=str(links), message=f"Found {expected}")

    async def validate_math(
        self,
        formula_text: str | None = None,
        timeout_ms: int = 5000,
    ) -> ValidationResult:
        """数式がKaTeXでレンダリングされているか検証。

        note.comはKaTeXを使用して数式をレンダリングする。

        DOM構造（2026-11-30時点。通常のDOMに直接出力される）:
            <span class="katex-root"><span class="katex">...</span></span>

        以前のShadow DOM構造（引き続き検出する）:
            <nwc-formula>
              #shadow-root (open)
                <span class="katex">...</span>
            </nwc-formula>

        Args:
            formula_text: 期待される数式テキスト（部分一致）。
                Noneの場合は数式要素の存在のみ確認。
            timeout_ms: 要素出現待機のタイムアウト（ミリ秒）

        Returns:
            ValidationResult with success=True if KaTeX element exists
        """
        # 記事本文がロードされるのを待機
        failure = await self._wait_for_article_body(timeout_ms)
        if failure:
            return failure

        try:
            # Shadow DOM内のKaTeX要素をJavaScriptで検索
            # nwc-formula要素のshadowRoot内の.katex要素をカウント
            # Shadow DOMがclosedの場合に備え、nwc-formulaのtextContentも収集
            math_info: dict[str, int | list[str] | str | None] = await self.page.evaluate(
                r"""
                () => {
                    try {
                        const formulas = document.querySelectorAll('nwc-formula');
                        let katexCount = 0;
                        const katexTexts = [];
                        const nwcFormulaTexts = [];

                        for (const formula of formulas) {
                            // nwc-formula自体のテキストコンテンツ（LaTeXソース）を収集
                            nwcFormulaTexts.push(formula.textContent || '');

                            if (formula.shadowRoot) {
                                const katexElements = formula.shadowRoot.querySelectorAll('.katex');
                                katexCount += katexElements.length;
                                for (const katex of katexElements) {
                                    katexTexts.push(katex.textContent || '');
                                }
                            }
                        }

                        // 現在のnote.comはKaTeXを通常のDOMに直接出力する:
                        // <span class="katex-root"><span class="katex">...</span></span>
                        for (const katex of document.querySelectorAll('.katex-root .katex')) {
                            katexCount += 1;
                            katexTexts.push(katex.textContent || '');
                        }

                        return {
                            nwcFormulaCount: formulas.length,
                            katexCount: katexCount,
                            katexTexts: katexTexts,
                            nwcFormulaTexts: nwcFormulaTexts,
                            error: null
                        };
                    } catch (e) {
                        return {
                            nwcFormulaCount: 0,
                            katexCount: 0,
                            katexTexts: [],
                            nwcFormulaTexts: [],
                            error: e.message || String(e)
                        };
                    }
                }
                """
            )

            # Check for JavaScript errors
            js_error: str | None = math_info.get("error")  # type: ignore[assignment]
            if js_error:
                return ValidationResult(
                    success=False,
                    expected=".katex element or nwc-formula",
                    actual=None,
                    message=f"JavaScript error during math element detection: {js_error}",
                )

            nwc_formula_count: int = math_info.get("nwcFormulaCount", 0)  # type: ignore[assignment]
            katex_count: int = math_info.get("katexCount", 0)  # type: ignore[assignment]
            katex_texts: list[str] = math_info.get("katexTexts", [])  # type: ignore[assignment]
            nwc_formula_texts: list[str] = math_info.get("nwcFormulaTexts", [])  # type: ignore[assignment]

            if katex_count == 0:
                if nwc_formula_count > 0:
                    # nwc-formula要素が存在すれば数式変換は成功
                    # Shadow DOMはclosed modeの可能性があり、外部からアクセスできない場合がある
                    # 内部のKaTeXレンダリングはnote.comプラットフォームの責任
                    if formula_text:
                        # formula_text検証はnwc-formulaのテキストコンテンツで行う
                        matching_count = sum(1 for text in nwc_formula_texts if formula_text in text)
                        if matching_count > 0:
                            return ValidationResult(
                                success=True,
                                expected=f"nwc-formula containing '{formula_text}'",
                                actual=f"Found {matching_count} matching element(s)",
                                message=f"Found nwc-formula containing '{formula_text}'",
                            )
                        return ValidationResult(
                            success=False,
                            expected=f"nwc-formula containing '{formula_text}'",
                            actual=f"Found {nwc_formula_count} nwc-formula(s): {nwc_formula_texts}",
                            message=f"nwc-formula elements found but none contain '{formula_text}'",
                        )
                    return ValidationResult(
                        success=True,
                        expected="nwc-formula element",
                        actual=f"Found {nwc_formula_count} nwc-formula element(s)",
                        message=f"Math formulas converted to {nwc_formula_count} nwc-formula element(s)",
                    )
                return ValidationResult(
                    success=False,
                    expected="nwc-formula or .katex element"
                    + (f" containing '{formula_text}'" if formula_text else ""),
                    actual=None,
                    message="No math elements found (neither nwc-formula nor KaTeX)",
                )

            if formula_text:
                # 指定テキストを含む数式要素を検索
                matching_count = sum(1 for text in katex_texts if formula_text in text)
                if matching_count > 0:
                    return ValidationResult(
                        success=True,
                        expected=f".katex containing '{formula_text}'",
                        actual=f"Found {matching_count} matching element(s)",
                        message=f"Found KaTeX math containing '{formula_text}'",
                    )
                return ValidationResult(
                    success=False,
                    expected=f".katex containing '{formula_text}'",
                    actual=f"Found {katex_count} .katex element(s), none containing '{formula_text}'",
                    message=f"KaTeX elements found but none contain '{formula_text}'",
                )

            return ValidationResult(
                success=True,
                expected=".katex element",
                actual=f"Found {katex_count} element(s) in {nwc_formula_count} nwc-formula(s)",
                message=f"Found {katex_count} KaTeX-rendered math element(s)",
            )
        except PlaywrightError as e:
            return ValidationResult(
                success=False,
                expected=".katex element",
                actual=None,
                message=f"Playwright error: {e}",
            )

    async def validate_link(self, text: str, url: str) -> ValidationResult:
        """リンクが正しく変換されているか検証。

        Args:
            text: リンクテキスト
            url: 期待されるhref値

        Returns:
            ValidationResult with success=True if <a href="{url}">{text}</a> exists
        """
        # href属性でリンクを検索し、テキストでフィルタ
        locator = self.page.locator(f'a[href="{url}"]').filter(has_text=text)
        return await self._validate_element(locator, f"<a href='{url}'> containing '{text}'")

    async def _wait_for_article_body(self, timeout_ms: int = 5000) -> ValidationResult | None:
        """Wait for article body to be visible.

        Common helper for validation methods that need the article body
        to be loaded before proceeding.

        Args:
            timeout_ms: Element wait timeout in milliseconds

        Returns:
            ValidationResult with failure details if article body not found,
            None if article body is successfully loaded
        """
        article_body = self.page.locator(".note-common-styles__textnote-body, .p-noteBody")
        try:
            await article_body.first.wait_for(state="visible", timeout=timeout_ms)
            return None  # Success - article body is visible
        except PlaywrightError:
            return ValidationResult(
                success=False,
                expected="Article body container",
                actual=None,
                message="Article body not found on preview page",
            )

    async def validate_bold(self, text: str) -> ValidationResult:
        """太字が正しく変換されているか検証。

        Args:
            text: 太字で囲まれるテキスト

        Returns:
            ValidationResult with success=True if <strong> or <b> contains text
        """
        # strongまたはbタグを検索
        strong_locator = self.page.locator("strong").filter(has_text=text)
        strong_count = await strong_locator.count()
        if strong_count > 0:
            return await self._validate_element(strong_locator, f"<strong> containing '{text}'")

        # フォールバック: bタグを検索
        # note.comのHTML出力が変更された場合に検知するため、フォールバック発生を明示
        b_locator = self.page.locator("b").filter(has_text=text)
        result = await self._validate_element(b_locator, f"<b> containing '{text}'")
        if result.success:
            result.message = f"[FALLBACK] Found <b> instead of <strong>: {result.message}"
        return result

    async def validate_horizontal_line(self) -> ValidationResult:
        """水平線が正しく変換されているか検証。

        Note:
            このメソッドは_validate_element()を使用しません。
            理由: <hr>は空要素のためinner_text()が取得できず、
            代わりに要素数をカウントして検証します。

        Returns:
            ValidationResult with success=True if <hr> element exists
        """
        locator = self.page.locator("hr")
        try:
            count = await locator.count()
            if count > 0:
                return ValidationResult(
                    success=True,
                    expected="<hr> element",
                    actual="<hr>",
                    message=f"Found {count} <hr> element(s)",
                )
            else:
                return ValidationResult(
                    success=False,
                    expected="<hr> element",
                    actual=None,
                    message="No <hr> element found",
                )
        except PlaywrightError as e:
            return ValidationResult(
                success=False,
                expected="<hr> element",
                actual=None,
                message=f"Playwright error: {e}",
            )

    async def validate_blockquote(self, text: str) -> ValidationResult:
        """引用ブロックが正しく変換されているか検証。

        Args:
            text: 引用テキスト

        Returns:
            ValidationResult with success=True if <blockquote> contains text
        """
        locator = self.page.locator("blockquote").filter(has_text=text)
        return await self._validate_element(locator, f"<blockquote> containing '{text}'")

    async def _validate_list(
        self,
        items: list[str],
        list_tag: str,
    ) -> ValidationResult:
        """リスト検証の共通ロジック。

        Args:
            items: 期待されるリスト項目
            list_tag: リストのHTMLタグ名（"ul" または "ol"）

        Returns:
            ValidationResult with success=True if <{list_tag}><li> contains all items
        """
        if not items:
            return ValidationResult(
                success=False,
                expected=f"<{list_tag}> with items",
                actual=None,
                message="No items provided for validation",
            )

        try:
            # リスト要素の存在確認
            list_locator = self.page.locator(list_tag)
            list_count = await list_locator.count()
            if list_count == 0:
                return ValidationResult(
                    success=False,
                    expected=f"<{list_tag}> with {len(items)} item(s)",
                    actual=None,
                    message=f"No <{list_tag}> element found",
                )

            # 各項目が<{list_tag}> > <li>内に存在するか確認
            missing_items: list[str] = []
            for item in items:
                li_locator = self.page.locator(f"{list_tag} > li").filter(has_text=item)
                li_count = await li_locator.count()
                if li_count == 0:
                    missing_items.append(item)

            if missing_items:
                return ValidationResult(
                    success=False,
                    expected=f"<{list_tag}> with items: {items}",
                    actual=f"Missing: {missing_items}",
                    message=f"Missing {len(missing_items)} item(s) in <{list_tag}>: {missing_items}",
                )

            return ValidationResult(
                success=True,
                expected=f"<{list_tag}> with {len(items)} item(s)",
                actual=f"Found all {len(items)} item(s)",
                message=f"Found all items in <{list_tag}>: {items}",
            )
        except PlaywrightError as e:
            return ValidationResult(
                success=False,
                expected=f"<{list_tag}> with items: {items}",
                actual=None,
                message=f"Playwright error: {e}",
            )

    async def validate_unordered_list(self, items: list[str]) -> ValidationResult:
        """箇条書きリストが正しく変換されているか検証。

        Args:
            items: 期待されるリスト項目

        Returns:
            ValidationResult with success=True if <ul><li> contains all items
        """
        return await self._validate_list(items, "ul")

    async def validate_ordered_list(self, items: list[str]) -> ValidationResult:
        """番号付きリストが正しく変換されているか検証。

        Args:
            items: 期待されるリスト項目

        Returns:
            ValidationResult with success=True if <ol><li> contains all items
        """
        return await self._validate_list(items, "ol")
