# Contract: MCP ツール

リファクタリングの前後で、17 個のツールの**名前と引数**は変えない（FR-013）。`tests/contract/test_mcp_tools.py` がこの契約を確かめている。変わるのは、セッション切れとエラーのときに返す文言だけ（FR-012）。

| ツール | `require_session` | `handle_api_error` | 今の状態 | 変更 |
|---|---|---|---|---|
| `note_login` | 付けない | 付けない | 対象外 | 変更なし。ログインそのものなのでセッション確認は不要。失敗は `LoginError` で、`NoteAPIError` ではない |
| `note_check_auth` | 付けない | 付けない | 対象外 | 変更なし。セッションの状態を報告することが目的で、API を呼ばない |
| `note_logout` | 付けない | 付けない | 対象外 | 変更なし。API を呼ばない |
| `note_set_username` | 付ける | 付けない | 手書き | API を呼ばない。期限切れのセッションでも設定できていたが、`require_session` で拒否されるようになる |
| `note_create_draft` | 付ける | 付ける | 手書き | |
| `note_get_article` | 付ける | 付ける | 手書き | |
| `note_update_article` | 付ける | 付ける | 手書き | |
| `note_upload_eyecatch` | 付ける | 付ける | 適用済み | 変更なし |
| `note_upload_body_image` | 付ける | 付ける | 適用済み | 変更なし |
| `note_insert_body_image` | 付ける | 付ける | 手書き | |
| `note_show_preview` | 付ける | 付ける | 適用済み | 変更なし |
| `note_get_preview_html` | 付ける | 付ける | 適用済み | 変更なし |
| `note_publish_article` | 付ける | 付ける | 手書き | |
| `note_list_articles` | 付ける | 付ける | 手書き | |
| `note_create_from_file` | 付ける | 付ける | 手書き | 画像ごとのアップロード失敗は、今と同じく結果の一覧に書いて続ける（1 枚の失敗で記事の作成を止めない）。記事の作成自体の失敗は `handle_api_error` に任せる |
| `note_delete_draft` | 付ける | 付ける | 手書き | |
| `note_delete_all_drafts` | 付ける | 付ける | 手書き | |

## 文言

| 状態 | 文言 |
|---|---|
| セッションが無い・期限切れ | `セッションが無効です。note_loginでログインしてください。` |
| `NoteAPIError` | `エラー [{code}]: {message}` |
| 埋め込みのキー取得の一部失敗（FR-007） | 成功の文言のあとに、失敗した URL を 1 行ずつ書く（文言は段階 2 のテストで決める） |

## 確認済みの利用側

note-writing は、ツールの文言に依存していない（2026-11-30 に確認、research.md R4）。
