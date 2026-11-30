# Data Model: note.com の変化に強い構造へのリファクタリング

**Date**: 2026-11-30
**Spec**: [spec.md](./spec.md) / **Research**: [research.md](./research.md)

## 応答のモデル（契約層）

note.com の JSON API の応答を、エンドポイントごとに Pydantic のモデルで定義する（R1）。下の表の項目は、2026-11-30 時点のコードが**実際に読んでいる**項目から起こした。型と必須・任意の区別は、段階 3 で開発用アカウントの実際の応答を記録し、それに合わせて確定する。表の「必須」は今のコードが無いとエラーにしている項目、「任意」は無くても処理を続けている項目。

すべてのモデルに共通する決まり:

- 未知の項目は無視する（`extra="ignore"`、FR-003）
- 必須の項目には既定値を付けない（FR-002）
- 応答は `{"data": {...}}` の形で包まれている。包みの `data` も必須として扱う
- 検証の前に、`{"error": {"code", "message"}}` の形かどうかを調べる（R2、FR-004）

| エンドポイント | モデル（仮の名前） | 必須 | 任意 | 備考 |
|---|---|---|---|---|
| GET `/v3/notes/{key}` | `NoteDetailResponse` | `id`, `key`, `status` | `name`, `body`, `hashtags[].hashtag.name`, `eyecatch_image_key`, `prev_access_key`, `created_at`, `updated_at`, `publish_at`, `noteUrl`, `noteDraft` | `status` が `deleted` の記事は呼び出し側で `ARTICLE_NOT_FOUND` にする（今の振る舞い） |
| POST `/v1/text_notes` | `CreateNoteResponse` | `id`, `key` | `status` | **新規の下書きでは `status` が空で返る**（FR-005）。空なら下書きとして扱い、警告は出さない |
| POST `/v1/text_notes/draft_save` | `DraftSaveResponse` | `result` | `note_days_count`, `updated_at` | Issue #155: 記事の全項目ではなく、保存の結果だけが返る |
| PUT `/v1/text_notes/{id}` | `PublishUpdateResponse` | — | `result` | `result` が `false` なら失敗（今の振る舞い） |
| POST `/v3/notes` | `NoteDetailResponse` を共用 | `id`, `key`, `status` | 同上 | 新規記事の公開 |
| GET `/v2/note_list/contents` | `NoteListResponse` | `notes`, `totalCount`, `isLastPage` | — | `notes` の各要素は記事の概要（`id`, `key`, `name`, `status` など） |
| DELETE `/v1/notes/n/{key}` | — | — | — | 本文を読まない。HTTP の状態だけを見る |
| POST `/v2/notes/{key}/access_tokens` | `AccessTokenResponse` | `preview_access_token` | — | |
| POST `/v1/image_upload/note_eyecatch` | `EyecatchUploadResponse` | `url` | `key` | 縦横比の誤りは HTTP 200 の `error` で返る（R2） |
| POST `/v3/images/upload/presigned_post` | `PresignedPostResponse` | `action`, `url`, `post` | — | `post` は項目名を決め打ちせず、受け取った順の辞書として保つ（FR-006）。`post` の中で必須とするのは `key`, `policy`, `x-amz-credential`, `x-amz-algorithm`, `x-amz-date`, `x-amz-signature`（今の検査） |
| POST `/v1/embed` | `NoteEmbedResponse` | `embedded_content.key` | `embedded_content.html_for_embed` | note 記事の埋め込み |
| GET `/v2/embed_by_external_api` | `ExternalEmbedResponse` | `key` | `html_for_embed` | YouTube などの外部サービス |
| GET `/api/v1/stats/pv` | `UserStatsResponse` | 段階 3 で実測して決める | — | 今のコードは `user_id` か `id`、`urlname` か `username` のどちらかを読む（`auth/browser.py`）。どちらの名前で返るかを確かめ、1 つに決める |

### 検証の関数

```text
parse_response(model, response, operation) -> model のインスタンス
  1. response が {"error": {...}} なら、note.com のメッセージを含む NoteAPIError を送出する
  2. model で検証する
  3. 検証に失敗したら、operation と、失敗した項目のパス（ValidationError.errors() の loc）を含む NoteAPIError を送出する
```

送出する `NoteAPIError` の `code` は既存の `ErrorCode.API_ERROR` を使う。`details` には、操作名、失敗した項目のパス、応答の全体を入れる。

## 記事 ID（API 層）

| 形 | 例 | 受け付けるエンドポイント |
|---|---|---|
| 記事キー | `n1234567890ab` | `/v3/notes/{key}`、`/v1/notes/n/{key}`、`/v2/notes/{key}/access_tokens` |
| 数字の ID | `194292461` | `/v1/text_notes/draft_save?id=`、`/v1/text_notes/{id}`、画像のアップロード（`note_id`） |

記事 ID まわりの処理は 1 つのモジュール（`src/note_mcp/api/note_ids.py`、仮の名前）にまとめる（FR-016）。

- `require_article_key(article_id)`: 数字の ID なら `INVALID_INPUT` の `NoteAPIError` を送出する。今 4 か所にある同じチェックを置き換える
- `resolve_numeric_id(session, article_id)`: 記事キーを数字の ID に変える。今の `images._resolve_numeric_note_id` を移す。`/v3/notes/{key}` の取得は、記事の取得の関数を使う（FR-015）

## 失敗の扱い（Article 6 の 4 件）

| 箇所 | 今の振る舞い | 変更後 |
|---|---|---|
| `create_draft` の空の `status` | 警告を出し、`draft` に置き換える | `CreateNoteResponse` で `status` を任意とし、空を note.com の仕様として扱う。警告は出さない |
| `resolve_embed_keys` の取得失敗 | 警告を出し、古いキーのまま続ける | 続けるが、失敗した URL の一覧を返り値に含め、ツールの結果に書く。返り値の形は `EmbedResolution(html, failed_urls)`（仮の名前） |
| `_convert_all_lists` の 100 回の上限 | 100 個目で打ち切り、残りを黙って落とす | 上限を外す。1 回変換してもリストが減らなければ、変換層の例外を送出する |
| `FileBasedSessionManager.load` の読み込み失敗 | 警告やエラーのログを出し、`None`（未ログイン）を返す | ファイルが無いときだけ `None`。読めない・壊れているときは、ファイルの場所を含む例外を送出する |

## MCP ツールの振る舞い（MCP 層）

すべてのツールに `require_session` と `handle_api_error`（`src/note_mcp/decorators.py`）を付ける（FR-011、FR-012）。

| 状態 | 返す文言 |
|---|---|
| セッションが無い・期限切れ | `セッションが無効です。note_loginでログインしてください。`（今の `require_session` の文言） |
| `NoteAPIError` | `エラー [{code}]: {message}`（今の `handle_api_error` の文言） |

`note_login`・`note_check_auth`・`note_logout` はセッションの確認そのものが目的なので、`require_session` は付けない。付けるツールと付けないツールの一覧は [contracts/mcp-tools.md](./contracts/mcp-tools.md) にある。
