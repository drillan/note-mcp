"""Tests for the domain filter expression api-investigator gives mitmproxy (Issue #394).

The expression is parsed with mitmproxy's own filter parser and matched against
flows built with its test helpers; no mitmdump is started.
"""

from __future__ import annotations

import pytest
from mitmproxy import flowfilter
from mitmproxy.http import HTTPFlow
from mitmproxy.test import tflow

from note_mcp.investigator.filters import domain_filter_expression

# Values with every character mitmproxy's filter grammar treats specially:
# regex metacharacters, the unquoted-word terminators ( ) ~ ' " and whitespace,
# the operators & | !, and the quoted string's escape character \
SPECIAL_DOMAINS = ["api.note.com", "a(b", "a)b", "a b", "a'b", 'a"b', "a~b", "a&b", "a|b", "a!b", "a\\b", "a.b+c*"]


def _flow(host: str) -> HTTPFlow:
    flow = tflow.tflow(resp=True)
    flow.request.host = host
    return flow


class TestDomainFilterExpression:
    """domain_filter_expression matches hosts that contain the given text as is, ignoring case."""

    @pytest.mark.parametrize("domain", SPECIAL_DOMAINS)
    def test_matches_the_host_itself(self, domain: str) -> None:
        assert flowfilter.match(domain_filter_expression(domain), _flow(domain))

    def test_dot_matches_only_a_dot(self) -> None:
        assert not flowfilter.match(domain_filter_expression("api.note.com"), _flow("apixnotexcom"))

    def test_matches_a_host_containing_the_text(self) -> None:
        assert flowfilter.match(domain_filter_expression("note.com"), _flow("api.note.com"))

    def test_ignores_case(self) -> None:
        assert flowfilter.match(domain_filter_expression("note.com"), _flow("API.NOTE.COM"))

    def test_does_not_match_another_host(self) -> None:
        assert not flowfilter.match(domain_filter_expression("note.com"), _flow("example.org"))

    def test_metacharacters_match_only_themselves(self) -> None:
        assert not flowfilter.match(domain_filter_expression("a.b+c*"), _flow("axbbbc"))

    def test_is_a_domain_expression(self) -> None:
        assert domain_filter_expression("api.note.com") == '~d "api\\\\.note\\\\.com"'
