# Contract: 利用側が import する Python の経路

note-writing（`/home/driller/repo/note-writing/.claude/skills/note-article/scripts/update_body.py`）が、次の 5 つを直接 import している（2026-11-30 に確認）。リファクタリングの前後で、この経路と呼び出しの形（引数と返り値の型）を変えない（FR-013）。

| 経路 | 使い方 |
|---|---|
| `note_mcp.api.articles.update_article` | `await update_article(session, article_key, ArticleInput(...))` |
| `note_mcp.api.preview.get_preview_html` | `await get_preview_html(session, article_key)` |
| `note_mcp.auth.session.SessionManager` | `SessionManager().load()` |
| `note_mcp.models.ArticleInput` | `ArticleInput(title=..., body=..., tags=[...])` |
| `note_mcp.utils.file_parser.parse_markdown_file` | `parse_markdown_file(path)` |

## 確かめ方

`tests/contract/` に、5 つの経路を import して呼び出しの形（`inspect.signature`）を確かめるテストを足す（段階 1）。

## 振る舞いが変わる点

`SessionManager().load()` は、セッションファイルが壊れているときに `None` ではなく例外を送出するようになる（FR-009、段階 2）。キーリングを使う場合（`USE_FILE_SESSION` が未設定）の振る舞いは変わらない。note-writing は `USE_FILE_SESSION` を使っていないので影響は無い見込み（未確認。段階 2 で note-writing の `.mcp.json` と環境を確認する）。
