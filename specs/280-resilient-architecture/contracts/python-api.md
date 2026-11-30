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

`tests/contract/` に、5 つの経路を import して呼び出しの形（`inspect.signature` の引数の名前と順序、返り値の型の名前）を確かめるテストを足す（段階 1）。`Article` に任意の項目を足すことは契約の変更に当たらないので、`Article` の項目までは固定しない。

## 振る舞いが変わる点

| 経路 | 変更 | 段階 | note-writing への影響 |
|---|---|---|---|
| `SessionManager().load()` | 保存済みのセッション（ファイルまたはキーリング）が壊れているとき、`None` ではなく `NoteAPIError`（`ErrorCode.SESSION_CORRUPTED`）を送出する。値が無いときは今までどおり `None` | 2 | 壊れていないかぎり変わらない。壊れていれば、今は「未ログイン」として扱われていたものが、場所を示すエラーになる |
| `update_article` | 返り値の `Article` に任意の項目 `failed_embed_urls: list[str]` が増える。返り値の型は `Article` のまま | 2 | 項目が増えるだけなので、今のコードは動く。埋め込みの失敗を利用者に知らせたい場合は、この項目を読む |
| `update_article` | 記事キーと数字の ID の両方を今どおり受け付ける。数字の ID で埋め込みを含む本文を渡したときの `INVALID_INPUT` は今も起きているが、メッセージを「記事キーが必要」と分かる文言に変える | 4 | note-writing は数字の ID を渡している（`update_body.py:60-64`、2026-11-30 に確認）。埋め込みの無い本文は今どおり動く。埋め込みを含む本文は今も失敗しており、その点は変わらない |

段階 2・4 のマージのあとで、note-writing の担当セッションに変更を知らせる（quickstart.md）。
