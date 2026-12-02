"""Emphasis delimiters that open and close next to CJK characters (Issue #263, #169).

Ported from markdown-it-cjk-friendly 3.0.0
(packages/markdown-it-cjk-friendly/src/index.ts,
https://github.com/tats-u/markdown-cjk-friendly, MIT License,
Copyright (c) 2024 Tatsunori Uchino), which implements the "CommonMark
CJK-friendly Amendments" (specification.md in the same repository).

CommonMark does not let "**" close when it follows punctuation and precedes a
letter, so "**「掴んだ」**という" keeps its asterisks; the amendments let a
delimiter run open or close when a CJK character is next to it. Inputs with no
CJK character next to a delimiter run are judged as CommonMark judges them.

markdown-it-py creates StateInline itself and has no hook to replace it, as
markdown-it's ``md.inline.State`` is replaced upstream, so ``scan_delims``
takes the state and the emphasis and strikethrough rules call it after
markdown-it-py's own (Issue #420: upstream's override applies to "~~" too).
"""

from collections.abc import Callable

import regex
from markdown_it.common.utils import isMdAsciiPunct, isPunctChar, isWhiteSpace
from markdown_it.rules_inline import emphasis, strikethrough
from markdown_it.rules_inline.state_inline import Scanned, StateInline

# No CJK character is below this code point (Scripts.txt, as upstream's fast path)
_FIRST_CJK_CANDIDATE = 0x1100
# Non-emoji general-use variation selectors: U+FE00..U+FE0E (U+FE0F selects emoji)
_GENERAL_USE_VS = range(0xFE00, 0xFE0E + 1)
# Ideographic variation selectors: the Variation Selectors Supplement block
_IDEOGRAPHIC_VS = range(0xE0100, 0xE01EF + 1)
# U+FE01 selects the fullwidth form of these quotation marks (StandardizedVariants.txt)
_FULLWIDTH_QUOTE_VS = "︁"
_QUOTATION_MARKS = frozenset("‘’“”")
# The beginning and the end of the line count as whitespace (CommonMark 6.2)
_LINE_EDGE = " "

_FULLWIDTH_OR_HALFWIDTH = regex.compile(r"[\p{East_Asian_Width=Fullwidth}\p{East_Asian_Width=Halfwidth}]")
_WIDE = regex.compile(r"\p{East_Asian_Width=Wide}")
_AMBIGUOUS = regex.compile(r"\p{East_Asian_Width=Ambiguous}")
_NEUTRAL = regex.compile(r"\p{East_Asian_Width=Neutral}")
_EMOJI_PRESENTATION = regex.compile(r"\p{Emoji_Presentation}")
_HANGUL = regex.compile(r"\p{Script=Hangul}")
_SPACE_SEPARATOR = regex.compile(r"\p{Zs}")


def _is_cjk_base(char: str) -> bool | None:
    """Whether char is a CJK character; None for East Asian Width A, which depends on its neighbour."""
    if ord(char) < _FIRST_CJK_CANDIDATE:
        return False
    if _FULLWIDTH_OR_HALFWIDTH.match(char):
        return True
    if _WIDE.match(char):
        return _EMOJI_PRESENTATION.match(char) is None
    if _AMBIGUOUS.match(char):
        return None
    if _NEUTRAL.match(char):
        return _HANGUL.match(char) is not None
    # Narrow
    return False


def _is_previous_cjk(char: str) -> bool:
    """Whether the character before a delimiter run is CJK (an ideographic VS counts)."""
    base = _is_cjk_base(char)
    if base is None:
        return ord(char) in _IDEOGRAPHIC_VS
    return base


def _is_two_previous_cjk(char: str, selector: str) -> bool:
    """Whether char followed by a general-use VS before a delimiter run is CJK."""
    base = _is_cjk_base(char)
    if base is None:
        return selector == _FULLWIDTH_QUOTE_VS and char in _QUOTATION_MARKS
    return base


def _is_next_cjk(char: str) -> bool:
    """Whether the character after a delimiter run is CJK."""
    return _is_cjk_base(char) is True


def _is_punctuation(char: str) -> bool:
    return isMdAsciiPunct(ord(char)) or isPunctChar(char)


def scan_delims(state: StateInline, start: int, can_split_word: bool) -> Scanned:
    """Scan the run of markers at start and tell whether it can open or close.

    The counterpart of ``StateInline.scanDelims`` under the CJK-friendly
    amendments; like it, it serves any marker (``*``, ``_``, ``~``), and
    can_split_word is true for the markers allowed inside a word.
    """
    src = state.src
    marker = src[start]

    last_char = src[start - 1] if start > 0 else _LINE_EDGE
    last_main_char = last_char
    two_previous_char: str | None = None
    if ord(last_char) in _GENERAL_USE_VS:
        two_previous_char = src[start - 2] if start > 1 else _LINE_EDGE
        if not _SPACE_SEPARATOR.match(two_previous_char):
            last_main_char = two_previous_char

    pos = start
    while pos < state.posMax and src[pos] == marker:
        pos += 1
    count = pos - start

    next_char = src[pos] if pos < state.posMax else _LINE_EDGE

    is_last_whitespace = isWhiteSpace(ord(last_main_char))
    is_next_whitespace = isWhiteSpace(ord(next_char))
    if is_last_whitespace or is_next_whitespace:
        return Scanned(can_open=not is_next_whitespace, can_close=not is_last_whitespace, length=count)

    is_last_punctuation = _is_punctuation(last_main_char)
    is_next_punctuation = _is_punctuation(next_char)

    # With no whitespace next to the run, these are can_open and can_close for "_"
    can_open = is_last_punctuation
    can_close = is_next_punctuation

    if can_split_word:
        is_either_cjk = _is_next_cjk(next_char) or (
            _is_two_previous_cjk(two_previous_char, last_char)
            if two_previous_char is not None
            else _is_previous_cjk(last_char)
        )
        can_open = can_open or is_either_cjk or not is_next_punctuation
        can_close = can_close or is_either_cjk or not is_last_punctuation

    return Scanned(can_open=can_open, can_close=can_close, length=count)


def _rejudge_delimiters(
    state: StateInline, silent: bool, tokenize: Callable[[StateInline, bool], bool], can_split_word: bool
) -> bool:
    """Run tokenize and replace the open/close flags of the delimiters it pushed with scan_delims'.

    The rules push their delimiters all with the flags of one scan of the run
    at the start position, so only those flags are replaced.
    """
    start = state.pos
    first_new = len(state.delimiters)
    if not tokenize(state, silent):
        return False
    scanned = scan_delims(state, start, can_split_word)
    for delimiter in state.delimiters[first_new:]:
        delimiter.open = scanned.can_open
        delimiter.close = scanned.can_close
    return True


def tokenize_emphasis(state: StateInline, silent: bool) -> bool:
    """markdown-it-py's emphasis rule with its delimiters judged by scan_delims."""
    return _rejudge_delimiters(state, silent, emphasis.tokenize, can_split_word=state.src[state.pos] == "*")


def tokenize_strikethrough(state: StateInline, silent: bool) -> bool:
    """markdown-it-py's strikethrough rule with its delimiters judged by scan_delims (Issue #420).

    The rule scans "~" as a marker allowed inside a word, as markdown-it does,
    so upstream judges "~~" like "*".
    """
    return _rejudge_delimiters(state, silent, strikethrough.tokenize, can_split_word=True)
