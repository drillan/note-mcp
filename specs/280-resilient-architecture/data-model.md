# Data Model: note.com の変化に強い構造へのリファクタリング

**Date**: 2026-11-30
**Spec**: [spec.md](./spec.md) / **Research**: [research.md](./research.md)

## 応答のモデル（契約層）

note.com の JSON API の応答を、エンドポイントごとに Pydantic のモデルで定義する（R1）。下の表の項目は、2026-11-30 時点のコードが**実際に読んでいる**項目から起こし、同じ日に開発用アカウントで記録した応答（`tests/fixtures/note_responses/`）に合わせて確定した。公開の 2 つ（PUT `/v1/text_notes/{id}`、POST `/v3/notes`）は、開発用アカウントでも記事が公開されるので記録していない。

表の「必須」「任意」は**変更後の契約**を表す。今のコードが既定値で読み進めている項目を必須に上げるものは、備考に「必須に上げる」と書いた。

すべてのモデルに共通する決まり:

- 未知の項目は無視する（`extra="ignore"`、FR-003）
- 必須の項目には既定値を付けない（FR-002）
- 必須の文字列には `min_length=1` を付ける。今のコードは `if not value` で空文字も拒否しているので、Pydantic の既定（空文字を受け入れる）では検証が今より緩くなる
- 記事の状態（`status`）は既存の `ArticleStatus` の列挙で宣言する
- note.com が数値で返す ID（`id`）は `int` で受け、利用者向けのモデルに渡すときに `str` に変える。Pydantic v2 は `int` を `str` に自動で変えないので、`id: str` と宣言すると正常な応答が検証に失敗する
- 応答は `{"data": {...}}` の形で包まれている。包みの `data` も必須として扱う

| エンドポイント | モデル（仮の名前） | 必須 | 任意 | 備考 |
|---|---|---|---|---|
| GET `/v3/notes/{key}` | `NoteDetailResponse` | `id`, `key`, `status` | `name`, `body`, `hashtags[].hashtag.name`, `created_at`, `publish_at`, `note_url`, `note_draft`（`name`, `body`） | `status` が `deleted` の記事は呼び出し側で `ARTICLE_NOT_FOUND` にする（今の振る舞い）。下書きの項目名は、このエンドポイントでは `note_draft`、一覧では `noteDraft`（実測）。コードの 2 通りの書き方は、それぞれのエンドポイントに合っていた。公開の処理は下書きの `body` を優先して使っている（`data.body` はサニタイズ済みのことがあるため）ので、モデルに必ず含める。今のコードが読んでいる `eyecatch_image_key`・`prev_access_key`・`updated_at`・`noteUrl` は実際の応答に無いので読まない。記事の URL は `note_url` にある。`hashtags` も記録した応答には無い（下書きでは返らない）が、今の振る舞いを保つため任意の項目として残す |
| POST `/v1/text_notes` | `CreateNoteResponse` | `id`, `key` | `status` | **新規の下書きでは `status` が空で返る**（FR-005）。型は `ArticleStatus \| Literal[""] \| None`。項目が無い・`null`・空文字を下書きとして扱い、警告は出さない。`draft` 以外の状態が返ったら、仕様外の応答としてエラーにする |
| POST `/v1/text_notes/draft_save` | `DraftSaveResponse` | `result` | `note_days_count`, `updated_at` | Issue #155: 記事の全項目ではなく、保存の結果だけが返る |
| PUT `/v1/text_notes/{id}` | `PublishUpdateResponse` | — | `result` | `result` が `false` なら失敗（今の振る舞い） |
| POST `/v3/notes` | `NoteDetailResponse` を共用 | `id`, `key`, `status` | 同上 | 新規記事の公開 |
| GET `/v2/note_list/contents` | `NoteListResponse` | `notes`, `totalCount`, `isLastPage`、`notes[]` の `id`, `key`, `status` | `notes[]` の `name`, `body`, `noteDraft.name`, `hashtags`, `createdAt`, `publishAt` | 項目名はキャメルケース（実測）。今は 3 つとも既定値で読み進めている（`articles.py:794-796`）。必須に上げる。`notes[]` の要素で `id`・`key` が欠けていれば、`delete_all_drafts` は飛ばさずに全体を止める（FR-010） |
| DELETE `/v1/notes/n/{key}` | — | — | — | 成功の本文は読まない。エラーの包みの確認（下記の手順 1）だけは行う |
| POST `/v2/notes/{key}/access_tokens` | `AccessTokenResponse` | `preview_access_token` | — | |
| POST `/v1/image_upload/note_eyecatch` | `EyecatchUploadResponse` | `url` | `key` | 縦横比の誤りは HTTP 200 の `error` で返る（R2） |
| POST `/v3/images/upload/presigned_post` | `PresignedPostResponse` | `action`, `url`, `post` | — | `post` は `dict[str, str]` で宣言し、項目名を決め打ちせず、受け取った順に保つ（FR-006）。必須の 6 項目（`key`, `policy`, `x-amz-credential`, `x-amz-algorithm`, `x-amz-date`, `x-amz-signature`、今の検査）は validator で確かめる。入れ子のモデルで項目を宣言すると、未知の項目が捨てられて #267 の 403 がまた起きる |
| POST `/v1/embed` | `NoteEmbedResponse` | `embedded_content.key`, `embedded_content.html_for_embed` | — | note 記事の埋め込み。今のコードは両方が無いとエラーにしている（`embeds.py:249`） |
| GET `/v2/embed_by_external_api` | `ExternalEmbedResponse` | `key`, `html_for_embed` | — | YouTube などの外部サービス。同上 |
| GET `/api/v1/current_user` | `CurrentUserResponse` | `id`, `urlname` | — | ログイン後のユーザー情報。`/api/v1/stats/pv` は HTTP 400（`filter is missing`）、`/api/v2/self` は HTTP 404 の HTML で、どちらも使えなかった（2026-11-30 の実測）。`/api/v1/current_user` と `/api/v2/current_user` は両方とも `id` と `urlname` を返す。`/api/v2/current_user` はメールアドレスも返すので、返さない v1 を使う。未ログインでは HTTP 200 で `{"error": {"code": "not_found", ...}}` が返る |

### エラーの包みの確認と検証の関数

note.com が `{"error": {"code", "message"}}` を返すのは、HTTP 200 のとき（R2）とは限らない。HTTP 4xx・5xx の本文に入っていても伝える（FR-004）。

```text
extract_note_error(body) -> str | None
  body が dict で、body["error"] が dict で、body["error"]["message"] が空でない文字列なら、その message を返す。
  それ以外は None。

NoteAPIClient._handle_error_response(response)   # HTTP 4xx・5xx
  extract_note_error の結果があれば、それを NoteAPIError の message に使う。無ければ今の固定の文言。

parse_response(model, body, operation) -> model のインスタンス   # HTTP 2xx
  1. extract_note_error の結果があれば、そのメッセージを含む NoteAPIError を送出する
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
- `update_article` は、記事キーと数字の ID の両方を受け付け続ける。note-writing の `update_body.py` が数字の ID を渡しているため（FR-013）。今は、数字の ID で埋め込みを含む本文を渡すと、内部の `get_article_via_api` のチェックに当たって `INVALID_INPUT` で失敗する（数字の ID から記事キーを得る手段が無いため）。この失敗は残し、メッセージを「埋め込みを含む本文の更新には記事キーが必要」と分かる文言にする。その先にある警告だけの分岐（`articles.py:628-634`）は、到達しない死んだコードなので消す
- `resolve_numeric_id(session, article_key)`: 記事キーを数字の ID に変える。今の `images._resolve_numeric_note_id` を移す

### 依存の向き

循環 import を避けるため、モジュールの依存は次の一方向にする。遅延 import（関数の中での import）で逃げることはしない。

```text
client.py ← responses.py ← note_ids.py ← articles.py ← publishing.py / listing.py / deletion.py / preview.py
                              ↑
                         images.py
```

- `/v3/notes/{key}` を取得して `NoteDetailResponse` で検証する最下層の関数（`fetch_note_detail`、仮の名前）は `note_ids.py` に置く。`resolve_numeric_id`、`articles.get_article_raw_html`、`publishing.publish_article`、`deletion.delete_draft` はこの関数を使う（FR-015）
- 今の `articles.py:16` が `images._resolve_numeric_note_id` を import し、`images.py:385` が関数の中で `articles` を遅延 import している循環は、この形で無くなる

## 失敗の扱い（Article 6）

失敗を警告だけで、または黙って続けている箇所は 8 つある（2026-11-30 の再調査）。

| # | 箇所 | 今の振る舞い | 変更後 | 段階 |
|---|---|---|---|---|
| 1 | `create_draft` の空の `status`（`articles.py:562-568`） | 警告を出し、`draft` に置き換える | `CreateNoteResponse` で空を note.com の仕様として扱う。警告は出さない（FR-005） | 3 |
| 2 | `resolve_embed_keys` の取得失敗（`embeds.py`） | 警告を出し、古いキーのまま続ける | 続けるが、失敗した URL の一覧を返り値に含め、ツールの結果に書く（FR-007）。下記「埋め込みの失敗の伝え方」 | 2 |
| 3 | `_convert_all_lists` の 100 回の上限（`html_to_markdown.py`） | 100 個目で打ち切り、残りを黙って落とす | 上限を外す。1 回の変換の前後で `<ul>`・`<ol>` の数が減らなければ、残ったリストの位置と断片を含む変換層の例外を送出する（FR-008、R8） | 2 |
| 4 | `FileBasedSessionManager.load`（`file_session.py:106-118`） | ログを出し、`None`（未ログイン）を返す | ファイルが無いときだけ `None`。読めない・壊れているときは、下記「壊れたセッション」の例外を送出する（FR-009） | 2 |
| 5 | `SessionManager.load`・`has_session`・`clear` のキーリングの経路（`session.py:203-207`・`:223`・`:239`） | 壊れた JSON を黙って `None`・`False` にする。`clear` は失敗を握りつぶす | 値が無いときだけ `None`・`False`。壊れた JSON は 4 と同じ例外を送出する。`clear` の失敗も例外にする（FR-009） | 2 |
| 6 | `update_article` の埋め込み解決の省略（`articles.py:628-634`） | 記事キーが取れないとき、警告だけで埋め込みを解決せずに保存する分岐がある。ただし数字の ID では手前の `get_article_via_api` が先に失敗するので、実際には到達しない | 分岐を消す。数字の ID で埋め込みを含む本文は、記事キーが必要だと分かる `INVALID_INPUT` で止める。数字の ID で埋め込みの無い本文は今どおり保存する | 4 |
| 7 | `delete_all_drafts` の要素の省略（`articles.py:1166-1176`） | `id`・`key` の欠けた記事を警告を出して飛ばす | `NoteListResponse` の検証で、欠けた項目名を含むエラーで全体を止める（FR-010） | 3 |
| 8 | ログイン後のユーザー情報の取得（`auth/browser.py`） | ページの JavaScript、プロフィールのリンク、API の順に試し、失敗を警告だけで飛ばす（`:542`）。2 つ目の方法では `user_id` にユーザー名を入れている | `/api/v1/current_user` の 1 つの経路にし、ほかの方法は消す。`id`・`urlname` が欠ければエラーで止める（実測で、元の 2 つの API はどちらも使えなかった） | 3 |

定めた扱いとして残すもの（数に含めない）:

| 箇所 | 振る舞い | 根拠 |
|---|---|---|
| `note_create_from_file` の画像の失敗（`server.py:600-603`・`:626`） | 本文画像・アイキャッチのアップロードやファイルの読み込みが失敗しても記事の作成を続け、失敗した画像と理由を結果に書く（今の振る舞い） | FR-025（2026-11-30 にユーザーと決定） |

### 埋め込みの失敗の伝え方

`resolve_embed_keys` の返り値を `EmbedResolution(html, failed_urls)`（仮の名前）にする。呼び出し元は `create_draft`（`articles.py:546`）と `update_article`（`:627`）の 2 か所で、どちらも `Article` を返す。

- `Article` に任意の項目 `failed_embed_urls: list[str]`（既定は空のリスト）を足す。返り値の型は `Article` のままなので、note-writing との契約（FR-013）は保てる
- この既定値は「失敗が無かった」ことの表現で、失敗を隠す既定値ではない。`create_draft`・`update_article` は `EmbedResolution.failed_urls` を必ず設定する
- MCP 層（`note_create_draft`、`note_update_article`、`note_create_from_file`）は、`failed_embed_urls` が空でなければ、成功の文言のあとに 1 行ずつ書く
- `resolve_embed_keys` が `str` を返すモックを使っているテスト（`tests/unit/test_update_article.py:174-197` と `tests/integration/test_article_operations.py` の 4 か所）は段階 2 で直す

### 壊れたセッション

- 例外は、`NoteAPIError` に新しい `ErrorCode.SESSION_CORRUPTED` を足して送出する。`handle_api_error` がそのまま共通の形式で返せるようにするため
- メッセージには、ファイルのパス（ファイルの場合）かキーリングのサービス名（キーリングの場合）と、「`note_logout` で消してから `note_login` してください」を含める
- `note_logout`（`clear`）は、壊れたセッションでも消せなければならない。壊れた中身を読まずに消す
- `login_with_browser`（`auth/browser.py:357`）も冒頭で `load()` を呼ぶので、同じ例外で止まる。利用者は案内に従って `note_logout` してからログインし直す

呼び出し元と、変更後の扱い:

| 呼び出し元 | 扱い |
|---|---|
| `require_session`（`decorators.py:64`） | 例外を捕まえない。外側の `handle_api_error` が共通の形式で返す（下記「デコレーターの順序」） |
| `note_check_auth`（`server.py`） | `handle_api_error` を付け、壊れたセッションの場所を共通の形式で返す |
| `note_set_username` | `require_session` 経由で同じ |
| `note_login` → `login_with_browser` | `handle_api_error` を付ける。`LoginError` などログインの失敗は今のまま |
| note-writing の `SessionManager().load()` | 例外がそのまま出る。note-writing の利用者にも、壊れたセッションが分かる（contracts/python-api.md） |
| e2e（`tests/e2e/conftest.py:129`、`helpers/article_helpers.py:93`、`test_mcp_tools.py:69`） | 例外がそのまま出てテストが失敗する。壊れたセッションで e2e を続けないので、これでよい |

## MCP ツールの振る舞い（MCP 層）

セッションを使う 14 個のツールに `require_session` と `handle_api_error`（`src/note_mcp/decorators.py`）を付ける（FR-011、FR-012）。

### デコレーターの順序

`@handle_api_error` を外側、`@require_session` を内側に付ける（`decorators.py` の docstring のとおり）。こうすると、`require_session` の中の `load()` が送出する `SESSION_CORRUPTED` も `handle_api_error` が捕まえる。今の 4 ツール（`server.py:257-259`・`284-286`・`363-365`・`386-388`）は逆の順序なので、段階 1 で直す。

| 状態 | 返す文言 |
|---|---|
| セッションが無い・期限切れ | `セッションが無効です。note_loginでログインしてください。`（今の `require_session` の文言） |
| `NoteAPIError`（壊れたセッションを含む） | `エラー [{code}]: {message}`（今の `handle_api_error` の文言） |

付けるツールと付けないツールの一覧は [contracts/mcp-tools.md](./contracts/mcp-tools.md) にある。
