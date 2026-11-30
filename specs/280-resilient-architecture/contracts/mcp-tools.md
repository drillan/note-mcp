# Contract: MCP ツール

リファクタリングの前後で、17 個のツールの**名前と引数**は変えない（FR-013）。`tests/contract/test_mcp_tools.py` がこの契約を確かめている。変わるのは、セッション切れとエラーのときに返す文言と、埋め込みの失敗の書き足し（FR-007）だけ（FR-012）。

| ツール | `require_session` | `handle_api_error` | 今の状態 | 変更 |
|---|---|---|---|---|
| `note_login` | 付けない | 付ける | 手書き | ログインそのものなのでセッション確認は不要。冒頭で保存済みのセッションを読むので、壊れたセッション（`SESSION_CORRUPTED`）を共通の形式で返すために `handle_api_error` を付ける。`LoginError` などログインの失敗は今のまま |
| `note_check_auth` | 付けない | 付ける | 手書き | セッションの状態を報告することが目的。壊れたセッションの場所を共通の形式で返すために `handle_api_error` を付ける。今の「セッションの読み込みに失敗しました」の分岐は無くなる |
| `note_logout` | 付けない | 付ける | 手書き | API を呼ばない。壊れたセッションも消せなければならない（中身を読まずに消す）。消せなかったときの例外を共通の形式で返す |
| `note_set_username` | 付ける | 付けない | 手書き | API を呼ばない。期限切れのセッションでも設定できていたが、`require_session` で拒否されるようになる |
| `note_create_draft` | 付ける | 付ける | 手書き | |
| `note_get_article` | 付ける | 付ける | 手書き | |
| `note_update_article` | 付ける | 付ける | 手書き | |
| `note_upload_eyecatch` | 付ける | 付ける | 適用済み | デコレーターの順序を直す |
| `note_upload_body_image` | 付ける | 付ける | 適用済み | デコレーターの順序を直す |
| `note_insert_body_image` | 付ける | 付ける | 手書き | |
| `note_show_preview` | 付ける | 付ける | 適用済み | デコレーターの順序を直す |
| `note_get_preview_html` | 付ける | 付ける | 適用済み | デコレーターの順序を直す |
| `note_publish_article` | 付ける | 付ける | 手書き | |
| `note_list_articles` | 付ける | 付ける | 手書き | |
| `note_create_from_file` | 付ける | 付ける | 手書き | 画像ごとのアップロード失敗は、今と同じく結果の一覧に書いて続ける（FR-025）。記事の作成自体の失敗は `handle_api_error` に任せる |
| `note_delete_draft` | 付ける | 付ける | 手書き | |
| `note_delete_all_drafts` | 付ける | 付ける | 手書き | |

## デコレーターの順序

`@handle_api_error` を外側、`@require_session` を内側に付ける。

```python
@mcp.tool()
@handle_api_error
@require_session
async def note_get_article(session: Session, article_id: str) -> str: ...
```

`require_session` の中の `load()` が送出する `SESSION_CORRUPTED` を `handle_api_error` で捕まえるため。今の 4 ツール（`note_upload_eyecatch`、`note_upload_body_image`、`note_show_preview`、`note_get_preview_html`）は逆の順序なので、段階 1 で直す。

## 文言

| 状態 | 文言 |
|---|---|
| セッションが無い・期限切れ | `セッションが無効です。note_loginでログインしてください。` |
| `NoteAPIError`（壊れたセッション `session_corrupted` を含む） | `エラー [{code}]: {message}` |
| 埋め込みのキー取得の一部失敗（FR-007） | 成功の文言のあとに、`Article.failed_embed_urls` の URL を 1 行ずつ書く（文言は段階 2 のテストで決める）。対象は `note_create_draft`、`note_update_article`、`note_create_from_file` |
| 画像のアップロードの一部失敗（FR-025） | 今の文言のまま |

## 確認済みの利用側

note-writing は、ツールの文言に依存していない（2026-11-30 に確認、research.md R4）。
