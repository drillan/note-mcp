"""Emphasis next to CJK characters and punctuation (Issue #263, #169).

The expected HTML of the CJK cases is the output of markdown-it-cjk-friendly
3.0.0 recorded in its snapshot
(packages/markdown-it-cjk-friendly/test/__snapshots__/markdownIt.spec.ts.snap,
https://github.com/tats-u/markdown-cjk-friendly, MIT). The English cases are
CommonMark examples whose output must not change.
"""

import re

import pytest

from note_mcp.utils.html_to_markdown import html_to_markdown
from note_mcp.utils.markdown_to_html import markdown_to_html

_ELEMENT_ID = re.compile(r' (?:name|id)="[^"]*"')


def _paragraph(markdown: str) -> str:
    """Inner HTML of the single paragraph markdown_to_html makes, without name/id."""
    html = _ELEMENT_ID.sub("", markdown_to_html(markdown))
    match = re.fullmatch(r"<p>(.*)</p>\n?", html, re.DOTALL)
    assert match is not None, html
    return match.group(1)


class TestStrongAfterCjkPunctuation:
    """Closing ** after CJK punctuation and before a letter closes the emphasis."""

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            # Issue #263
            (
                "ですがあるとき、**「掴んだ」**という感覚がありました。",
                "ですがあるとき、<strong>「掴んだ」</strong>という感覚がありました。",
            ),
            # note.com's editor makes the same <strong> (dev account, 2026-12-02, #263 comment)
            ("A1あ**「掴んだ」**い", "A1あ<strong>「掴んだ」</strong>い"),
            # Issue #169: the ruby notation stays as text inside <strong>
            ("**｜重要《じゅうよう》**な情報", "<strong>｜重要《じゅうよう》</strong>な情報"),
        ],
    )
    def test_issue_examples(self, markdown: str, expected: str) -> None:
        assert _paragraph(markdown) == expected

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            (
                "これは**私のやりたかったこと。**だからするの。",
                "これは<strong>私のやりたかったこと。</strong>だからするの。",
            ),
            (
                "**これは太字になりません。**ご注意ください。",
                "<strong>これは太字になりません。</strong>ご注意ください。",
            ),
            (
                "カッコに注意**（太字にならない）**文が続く場合に要警戒。",
                "カッコに注意<strong>（太字にならない）</strong>文が続く場合に要警戒。",
            ),
            (
                "**[製品ほげ](./product-foo)**と**[製品ふが](./product-bar)**をお試しください",
                '<strong><a href="./product-foo">製品ほげ</a></strong>と'
                '<strong><a href="./product-bar">製品ふが</a></strong>をお試しください',
            ),
            ("税込**¥10,000**で入手できます。", "税込<strong>¥10,000</strong>で入手できます。"),
            ('太郎は**"Hello"**といった', "太郎は<strong>&quot;Hello&quot;</strong>といった"),
            ("Go**「初心者」**を対象とした記事です。", "Go<strong>「初心者」</strong>を対象とした記事です。"),
            (
                ".NET**（.NET Frameworkは不可）**では、",
                ".NET<strong>（.NET Frameworkは不可）</strong>では、",
            ),
            ("𰻞𰻞**(ビャンビャン)**麺", "𰻞𰻞<strong>(ビャンビャン)</strong>麺"),
            # Ideographic variation selector (U+E0100) after the ideograph
            ("葛\U000e0100**(こちらが正式表記)**城市", "葛\U000e0100<strong>(こちらが正式表記)</strong>城市"),
            # Standardized variation selector (U+FE01) after a quotation mark
            ("**“︁Git”︁**Hub", "<strong>“︁Git”︁</strong>Hub"),
            ("**真，**她", "<strong>真，</strong>她"),
            ("a**〰**a", "a<strong>〰</strong>a"),
        ],
    )
    def test_upstream_cases(self, markdown: str, expected: str) -> None:
        assert _paragraph(markdown) == expected

    def test_single_asterisk_becomes_em(self) -> None:
        assert _paragraph("*「掴んだ」*い") == "<em>「掴んだ」</em>い"


class TestUnchanged:
    """Inputs whose output stays as CommonMark makes it."""

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            ("a**b**c", "a<strong>b</strong>c"),
            ('**"a"**b', "**&quot;a&quot;**b"),
            ('a*"foo"*', "a*&quot;foo&quot;*"),
            ("a * foo bar*", "a * foo bar*"),
            ("foo*bar*", "foo<em>bar</em>"),
            ("5*6*78", "5<em>6</em>78"),
            ("foo_bar_", "foo_bar_"),
            ("_foo_bar_baz_", "<em>foo_bar_baz</em>"),
            ("foo-_(bar)_", "foo-<em>(bar)</em>"),
            ("*(*foo*)*", "<em>(<em>foo</em>)</em>"),
            ('**foo "*bar*" foo**', "<strong>foo &quot;<em>bar</em>&quot; foo</strong>"),
            ("__foo, __bar__, baz__", "<strong>foo, <strong>bar</strong>, baz</strong>"),
            ("*foo**bar**baz*", "<em>foo<strong>bar</strong>baz</em>"),
        ],
    )
    def test_english_emphasis(self, markdown: str, expected: str) -> None:
        assert _paragraph(markdown) == expected

    @pytest.mark.parametrize(
        ("markdown", "expected"),
        [
            # The amendment leaves "_" inside a word as CommonMark has it
            ("__「掴んだ」__い", "__「掴んだ」__い"),
            # Strikethrough keeps CommonMark's rule (Issue #263: only * and _)
            ("~~「掴んだ」~~い", "~~「掴んだ」~~い"),
            # An emoji is not a CJK character
            ("**😀**a", "**😀**a"),
            ("`**「a」**い`", "<code>**「a」**い</code>"),
            ("\\**「a」**い", "**「a」**い"),
            ("日本語**強調**です", "日本語<strong>強調</strong>です"),
        ],
    )
    def test_cjk_inputs(self, markdown: str, expected: str) -> None:
        assert _paragraph(markdown) == expected


class TestRoundTrip:
    """The Markdown html_to_markdown makes converts back to the same <strong>."""

    @pytest.mark.parametrize(
        "html",
        [
            "<p>A1あ<strong>「掴んだ」</strong>い</p>",
            "<p><strong>｜重要《じゅうよう》</strong>な情報</p>",
        ],
    )
    def test_strong_round_trip(self, html: str) -> None:
        assert f"<p>{_paragraph(html_to_markdown(html))}</p>" == html
