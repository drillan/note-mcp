"""Tests for the filter expressions api-investigator gives mitmproxy (Issue #394, #401).

The expressions are parsed with mitmproxy's own filter parser and matched against
flows built with its test helpers; no mitmdump is started.
"""

from __future__ import annotations

import pytest
from mitmproxy import flowfilter
from mitmproxy.http import HTTPFlow
from mitmproxy.test import tflow

from note_mcp.investigator.filters import domain_filter_expression, method_filter_expression

# Values with every character mitmproxy's filter grammar treats specially:
# regex metacharacters, the unquoted-word terminators ( ) ~ ' " and whitespace,
# the operators & | !, and the quoted string's escape character \
SPECIAL_TEXTS = ["api.note.com", "a(b", "a)b", "a b", "a'b", 'a"b', "a~b", "a&b", "a|b", "a!b", "a\\b", "a.b+c*"]


def _flow(*, host: str = "example.org", method: str = "GET") -> HTTPFlow:
    flow = tflow.tflow(resp=True)
    flow.request.host = host
    flow.request.method = method
    return flow


class TestDomainFilterExpression:
    """domain_filter_expression matches hosts that contain the given text as is, ignoring case."""

    @pytest.mark.parametrize("domain", SPECIAL_TEXTS)
    def test_matches_the_host_itself(self, domain: str) -> None:
        assert flowfilter.match(domain_filter_expression(domain), _flow(host=domain))

    def test_dot_matches_only_a_dot(self) -> None:
        assert not flowfilter.match(domain_filter_expression("api.note.com"), _flow(host="apixnotexcom"))

    def test_matches_a_host_containing_the_text(self) -> None:
        assert flowfilter.match(domain_filter_expression("note.com"), _flow(host="api.note.com"))

    def test_ignores_case(self) -> None:
        assert flowfilter.match(domain_filter_expression("note.com"), _flow(host="API.NOTE.COM"))

    def test_does_not_match_another_host(self) -> None:
        assert not flowfilter.match(domain_filter_expression("note.com"), _flow(host="example.org"))

    def test_metacharacters_match_only_themselves(self) -> None:
        assert not flowfilter.match(domain_filter_expression("a.b+c*"), _flow(host="axbbbc"))

    def test_is_a_domain_expression(self) -> None:
        assert domain_filter_expression("api.note.com") == '~d "api\\\\.note\\\\.com"'


class TestMethodFilterExpression:
    """method_filter_expression matches the HTTP method as is, ignoring case."""

    @pytest.mark.parametrize("method", SPECIAL_TEXTS)
    def test_matches_the_method_itself(self, method: str) -> None:
        assert flowfilter.match(method_filter_expression(method), _flow(method=method.upper()))

    def test_uppercases_before_escaping(self) -> None:
        assert method_filter_expression("get") == '~m "GET"'
        assert flowfilter.match(method_filter_expression("get"), _flow(method="GET"))

    def test_parens_are_literal(self) -> None:
        assert flowfilter.parse(method_filter_expression("((")) is not None
        assert not flowfilter.match(method_filter_expression("(("), _flow(method="GET"))

    def test_pipe_is_not_alternation(self) -> None:
        assert not flowfilter.match(method_filter_expression("GET|POST"), _flow(method="GET"))
        assert flowfilter.match(method_filter_expression("GET|POST"), _flow(method="GET|POST"))

    def test_is_a_method_expression(self) -> None:
        assert method_filter_expression("((") == '~m "\\\\(\\\\("'
