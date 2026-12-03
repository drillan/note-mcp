"""What export writes: whole headers and bodies, in private files git ignores (Issue #477).

The capture files are written from mitmproxy's test helpers.
"""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mitmproxy.http import Headers, HTTPFlow
from mitmproxy.test import tflow
from typer.testing import CliRunner

from note_mcp.investigator.cli import app
from note_mcp.investigator.core import CaptureSession
from tests.mitmdump import save_flows

REPOSITORY = Path(__file__).parents[2]
# Not text in any encoding the headers name: the start of a PNG file
PNG = b"\x89PNG\r\n\x1a\n\x00\xff"


def _flow(content_type: str | None, body: bytes | None, *, content_encoding: str | None = None) -> HTTPFlow:
    flow = tflow.tflow(resp=True)
    assert flow.response is not None
    fields = [(b"content-type", content_type.encode())] if content_type is not None else []
    if content_encoding is not None:
        fields.append((b"content-encoding", content_encoding.encode()))
    flow.response.headers = Headers(fields)
    flow.response.raw_content = body
    return flow


def _export(tmp_path: Path, *flows: HTTPFlow) -> list[dict[str, Any]]:
    capture, output = tmp_path / "c.flow", tmp_path / "out.json"
    save_flows(capture, flows)

    result = CliRunner().invoke(app, ["export", str(capture), "--output", str(output)])

    assert result.exit_code == 0, (result.output, result.exception)
    exported: list[dict[str, Any]] = json.loads(output.read_text(encoding="utf-8"))
    return exported


class TestBody:
    """A body is text when it can be read as text, and its recorded bytes in base64 otherwise."""

    @pytest.mark.parametrize(
        ("content_type", "content_encoding", "body", "text"),
        [
            ("application/json; charset=utf-8", None, '{"a":"あ"}'.encode(), '{"a":"あ"}'),
            ("text/plain; charset=Shift_JIS", None, "あ".encode("shift_jis"), "あ"),
            ('text/plain; charset="utf-8"', None, "あ".encode(), "あ"),
            # Without a charset
            ("application/x-www-form-urlencoded", None, "あ".encode(), "あ"),
            (None, None, b"a", "a"),
            ("application/json", "gzip", gzip.compress(b"{}"), "{}"),
            ("text/plain", None, b"", ""),
        ],
    )
    def test_text(
        self, tmp_path: Path, content_type: str | None, content_encoding: str | None, body: bytes, text: str
    ) -> None:
        [entry] = _export(tmp_path, _flow(content_type, body, content_encoding=content_encoding))

        assert entry["response"]["body"] == text
        assert entry["response"]["body_encoding"] == "text"

    @pytest.mark.parametrize(
        ("content_type", "content_encoding", "body"),
        [
            ("image/png", None, PNG),
            (None, None, PNG),
            ("application/json; charset=utf-8", None, b'\xff\xfe{"a"'),
            ("text/plain; charset=unknown", None, PNG),
            # A codec that is not a text encoding, and one that decodes to a lone surrogate
            ("text/plain; charset=hex", None, b"ff"),
            ("text/plain; charset=unicode_escape", None, rb"\udcff"),
            # Recorded bytes, not decompressed ones
            ("image/png", "gzip", gzip.compress(PNG)),
            ("application/json", "gzip", b"not gzip"),
        ],
    )
    def test_other_bytes(
        self, tmp_path: Path, content_type: str | None, content_encoding: str | None, body: bytes
    ) -> None:
        [entry, after] = _export(
            tmp_path, _flow(content_type, body, content_encoding=content_encoding), _flow("text/plain", b"next")
        )

        assert entry["response"]["body_encoding"] == "base64"
        assert base64.b64decode(entry["response"]["body"], validate=True) == body
        assert after["response"]["body"] == "next"

    def test_a_body_that_was_not_recorded(self, tmp_path: Path) -> None:
        [entry] = _export(tmp_path, _flow("text/plain", None))

        assert entry["response"]["body"] is None
        assert entry["response"]["body_encoding"] is None

    def test_request_body(self, tmp_path: Path) -> None:
        flow = _flow("text/plain", b"")
        flow.request.raw_content = PNG

        [entry] = _export(tmp_path, flow)

        assert entry["request"]["body_encoding"] == "base64"
        assert base64.b64decode(entry["request"]["body"]) == PNG


class TestHeaders:
    """Each header line is one entry, in the recorded order."""

    def test_same_name_twice(self, tmp_path: Path) -> None:
        flow = _flow("text/plain", b"")
        assert flow.response is not None
        fields = [(b"Set-Cookie", b"a=1; Expires=Wed, 01 Jan"), (b"X-Other", b"x"), (b"set-cookie", b"b=2")]
        flow.response.headers = Headers(fields)
        flow.request.headers = Headers([(b"accept", b"a"), (b"accept", b"b")])

        [entry] = _export(tmp_path, flow)

        assert entry["response"]["headers"] == [
            ["Set-Cookie", "a=1; Expires=Wed, 01 Jan"],
            ["X-Other", "x"],
            ["set-cookie", "b=2"],
        ]
        assert entry["request"]["headers"] == [["accept", "a"], ["accept", "b"]]

    def test_bytes_that_are_not_utf8_do_not_stop_the_export(self, tmp_path: Path) -> None:
        flow = _flow("text/plain", b"")
        assert flow.response is not None
        flow.response.headers = Headers([(b"x-name", "あ".encode() + b"\xff")])
        flow.request.data.path = b"/\xfe"

        [entry] = _export(tmp_path, flow)

        value = entry["response"]["headers"][0][1]
        assert value.encode("utf-8", "surrogateescape") == "あ".encode() + b"\xff"
        assert entry["request"]["url"].encode("utf-8", "surrogateescape").endswith(b"/\xfe")


@pytest.mark.skipif(os.name != "posix", reason="checks POSIX modes")
@pytest.mark.parametrize("existing", [False, True])
def test_the_tools_json_is_600(tmp_path: Path, existing: bool) -> None:
    session = CaptureSession()
    session.proxy.output_file = tmp_path / "c.flow"
    save_flows(session.proxy.output_file, [tflow.tflow(resp=True)])
    output = tmp_path / "new" / "out.json"
    if existing:
        output.parent.mkdir()
        output.write_text("old", encoding="utf-8")
        output.chmod(0o644)

    message = session.export_traffic(str(output))

    assert message == f"Exported 1 requests to {output}"
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert len(json.loads(output.read_text(encoding="utf-8"))) == 1


def _documented_outputs() -> list[str]:
    """Return the JSON and capture files the documentation's examples write into the current directory."""
    names = {"traffic.json", "traffic.flow"}
    documents = [
        REPOSITORY / ".claude/skills/api-investigator/SKILL.md",
        REPOSITORY / "docs/api/investigator.md",
        REPOSITORY / "src/note_mcp/investigator/cli.py",
    ]
    for document in documents:
        text = document.read_text(encoding="utf-8")
        names.update(re.findall(r"(?:-o |-w |output_path=\"|トラフィックを )(?:\./)?([\w.-]+\.(?:json|flow))", text))
    return sorted(names)


# What the examples wrote before 0.2.0 may still lie in a working copy
@pytest.mark.parametrize(
    "name", [*_documented_outputs(), "api_calls.json", "citation_api.json", "api_investigation.json"]
)
def test_git_ignores_the_files_of_the_examples(name: str) -> None:
    result = subprocess.run(["git", "check-ignore", "--no-index", name], cwd=REPOSITORY, capture_output=True)

    assert result.returncode == 0, name


def test_git_ignores_the_temporary_file_of_an_interrupted_export() -> None:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "traffic.json.ab12cd34"], cwd=REPOSITORY, capture_output=True
    )

    assert result.returncode == 0
