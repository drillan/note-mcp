# Tasks: note.com の変化に強い構造へのリファクタリング

**Input**: Design documents from `/specs/280-resilient-architecture/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Constitution Article 1（Test-First）により、すべての段階でテストを先に書く。各段階のテストは、実装の前にユーザーの承認を得る（「承認」のタスク）。承認のあと、テストが失敗すること（Red）を確かめてから実装する。

**Organization**: フェーズは plan.md の段階の順（段階 1〜6）に並べる。spec.md の優先度（US1・US2 が P1）とは順序が違う。US1（契約層）は MCP 層のエラーの形式（US3）が先にそろっている必要があり、US2 の壊れたセッションも US3 のデコレーターの順序に依存するため（plan.md「段階の分け方と順序」）。

| フェーズ | 段階 | ユーザーストーリー | issue・PR のブランチの接頭辞 |
|---|---|---|---|
| 3 | 1 | US3 MCP ツールの振る舞いがそろっている | `refactor/` |
| 4 | 2 | US2 失敗を黙って握りつぶさない | `fix/` |
| 5 | 3 | US1 note.com の応答が変わったら、何が変わったかが分かる | `refactor/` |
| 6 | 4 | US4 直す箇所が 1 か所で済む | `refactor/` |
| 7 | 5 | US5 Markdown 変換の規則が固定され、退行に気付ける | `test/`、整理は `refactor/` |
| 8 | 6 | US6 note.com の変化を早く見つけ、同じ誤りを繰り返さない | `chore/` |

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 別のファイルに触れ、未完了のタスクに依存しないので、並行して進められる
- **[Story]**: 対応するユーザーストーリー（US1〜US6）
- 各フェーズの最後の「確認」のタスクは、[quickstart.md](./quickstart.md) の手順をすべて通すこと（e2e は必ず開発用アカウントで走らせる）

---

## Phase 1: Setup（共通の準備）

**Purpose**: 段階の issue を立て、基準を記録する

- [x] T001 issue #280 の本文の「14 ツール中 10 ツール」を「17 ツール中、セッションを使う 14 ツールのうち 10 ツール」に直し、`specs/280-resilient-architecture/plan.md` の 6 つの段階を子の issue として立てる（`gh issue create`、本文に親 #280 と対応する FR を書く）
- [x] T002 開発用アカウントで e2e の基準を取り直し、件数と所要時間を `specs/280-resilient-architecture/quickstart.md` の「基準」に記録する（`USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=/home/driller/.note-mcp-dev uv run pytest tests/e2e`、走らせる前にセッションのユーザー名が `keen_bee9362` であることを確かめる）

---

## Phase 2: Foundational（全段階の前提）

**Purpose**: どの段階でも使う型を先に足す

**⚠️ CRITICAL**: このフェーズが終わるまで、段階 2 以降に入らない

- [x] T003 `ErrorCode.SESSION_CORRUPTED`（値 `"session_corrupted"`）を足すテストを `tests/unit/test_models.py` に書く（列挙に含まれること、`NoteAPIError` に渡せること）
- [x] T004 承認: T003 のテストをユーザーに示して承認を得る
- [x] T005 `ErrorCode.SESSION_CORRUPTED` を `src/note_mcp/models.py` の `ErrorCode` に足し、T003 を通す

**Checkpoint**: 段階 1 に入れる

---

## Phase 3: User Story 3 - MCP ツールの振る舞いがそろっている (Priority: P2) — 段階 1

**Goal**: セッションを使う 14 ツールと、`note_login`・`note_check_auth`・`note_logout` のエラー処理を、既存のデコレーターに統一する（FR-011〜014、[contracts/mcp-tools.md](./contracts/mcp-tools.md)）

**Independent Test**: セッションを使う 14 ツールを、セッションが無い状態と `NoteAPIError` が起きる状態で呼び、`セッションが無効です。note_loginでログインしてください。` と `エラー [{code}]: {message}` が返ること。ツールの名前と引数、note-writing の 5 つの経路が変わっていないこと

### Tests for User Story 3

- [x] T006 [P] [US3] note-writing が import する 5 つの経路（`note_mcp.api.articles.update_article`、`note_mcp.api.preview.get_preview_html`、`note_mcp.auth.session.SessionManager`、`note_mcp.models.ArticleInput`、`note_mcp.utils.file_parser.parse_markdown_file`）の import と `inspect.signature`（引数の名前と順序、返り値の型の名前）を確かめるテストを `tests/contract/test_python_api.py` に書く（[contracts/python-api.md](./contracts/python-api.md)）
- [x] T007 [P] [US3] 17 ツールについて、`@handle_api_error` が外側・`@require_session` が内側で付いていること（`note_login`・`note_check_auth`・`note_logout` は `handle_api_error` だけ）を確かめるテストを `tests/unit/test_server.py` に書く。確かめ方は、`require_session` が `load()` で `NoteAPIError(SESSION_CORRUPTED)` を送出したときに、ツールが例外ではなく `エラー [session_corrupted]: ...` の文字列を返すこと
- [x] T008 [P] [US3] 手書きの 10 ツール（`note_set_username`、`note_create_draft`、`note_get_article`、`note_update_article`、`note_insert_body_image`、`note_publish_article`、`note_list_articles`、`note_create_from_file`、`note_delete_draft`、`note_delete_all_drafts`）が、セッションが無いときに共通の文言を返し、API 層が `NoteAPIError` を送出したときに `エラー [{code}]: {message}` を返すテストを `tests/unit/test_server.py` に書く
- [x] T009 [US3] 承認: T006〜T008 のテストをユーザーに示して承認を得る。Red を確かめる

### Implementation for User Story 3

- [x] T010 [US3] `src/note_mcp/server.py` の 4 ツール（`note_upload_eyecatch`、`note_upload_body_image`、`note_show_preview`、`note_get_preview_html`）のデコレーターの順序を `@handle_api_error` が外側になるよう入れ替える
- [x] T011 [US3] `src/note_mcp/server.py` の手書きの 10 ツールに `@handle_api_error` と `@require_session` を付け、本体のセッション確認と `try/except NoteAPIError` を消す。`note_create_from_file` の画像ごとの失敗の一覧（`failed_images`、`eyecatch_error`）は残す（FR-025）
- [x] T012 [US3] `src/note_mcp/server.py` の `note_login`・`note_check_auth`・`note_logout` に `@handle_api_error` を付ける
- [x] T013 [US3] `src/note_mcp/server.py` に `_session_manager` が残っていれば、`note_check_auth`・`note_logout` 以外で使われていないことを確かめ、使われなくなった import を消す
- [x] T014 [P] [US3] `docs/api/reference.md` と `docs/development/troubleshooting.md` の、ツールごとの個別のエラー文言（「記事の取得に失敗しました」など）を共通の文言に直す（ユーザーの承認を得る、Article 2）
- [x] T015 [US3] 確認: quickstart.md の 1〜3 を通す。PR を出し、マージのあと note-writing の担当セッションに文言の変更を知らせる

**Checkpoint**: SC-003・SC-007 を満たす

---

## Phase 4: User Story 2 - 失敗を黙って握りつぶさない (Priority: P1) — 段階 2

**Goal**: data-model.md の「失敗の扱い」の 2〜5 と FR-025 を、決めた扱いにする（FR-007〜010、FR-025）

**Independent Test**: 埋め込みの 1 つが失敗したとき結果に URL が書かれること、105 個のリストがすべて変換されること、リストが減らない変換で例外になること、壊れたセッション（ファイル・キーリング）で場所と復旧の手順を示すエラーになること、セッションが無いときは未ログインのままであること、画像の失敗が結果に書かれること

### Tests for User Story 2

- [x] T016 [P] [US2] `resolve_embed_keys` が `EmbedResolution(html, failed_urls)` を返し、キー取得に失敗した URL がすべて `failed_urls` に入るテストを `tests/unit/test_embeds.py` に書く（3 つ中 1 つ失敗、すべて失敗、失敗なし）
- [x] T017 [P] [US2] `create_draft`・`update_article` が `Article.failed_embed_urls` に失敗した URL を設定するテストを `tests/unit/test_articles.py`・`tests/unit/test_update_article.py` に書き、`resolve_embed_keys` が `str` を返すモック（`tests/unit/test_update_article.py:174-197`、`tests/integration/test_article_operations.py` の 4 か所）を `EmbedResolution` に直す
- [x] T018 [P] [US2] `note_create_draft`・`note_update_article`・`note_create_from_file` が、`failed_embed_urls` が空でないときに成功の文言のあとへ URL を 1 行ずつ書くテストを `tests/unit/test_server.py` に書く
- [x] T019 [P] [US2] 最上位のリスト 105 個の HTML がすべて変換されるテストと、`_convert_list` を差し替えて `<ul>`・`<ol>` が減らない状態にしたとき、残ったリストの位置と断片を含む変換層の例外が送出されるテストを `tests/unit/test_html_to_markdown.py` に書く（例外の型の名前はこのタスクで決め、`note_get_article` での出方もテストに含める）
- [x] T020 [P] [US2] `FileBasedSessionManager` について、ファイルが無いと `load()` が `None`、壊れた JSON・読めないファイルでは `NoteAPIError(SESSION_CORRUPTED)` を送出しメッセージにファイルのパスと `note_logout` の案内が入ること、壊れたファイルでも `clear()` で消せることのテストを `tests/unit/test_session.py` に書く
- [x] T021 [P] [US2] キーリングの `SessionManager` について、値が無いと `load()` が `None`・`has_session()` が `False`、壊れた JSON では `NoteAPIError(SESSION_CORRUPTED)` を送出しメッセージにサービス名と案内が入ること、`clear()` の失敗が例外になることのテストを `tests/unit/test_session.py` に書く
- [x] T022 [P] [US2] 壊れたセッションで `login_with_browser` が `NoteAPIError(SESSION_CORRUPTED)` で止まるテストを `tests/unit/test_auth_browser.py` に、`note_check_auth`・`note_login` が `エラー [session_corrupted]: ...` を返すテストを `tests/unit/test_server.py` に書く
- [x] T023 [P] [US2] `note_create_from_file` で本文画像 1 枚のアップロード失敗、ファイルの欠落、アイキャッチの失敗のあとも記事が作られ、結果に失敗した画像と理由が書かれるテストを `tests/unit/test_server.py` に書く（今の振る舞いの固定、FR-025）
- [x] T024 [US2] 承認: T016〜T023 のテストをユーザーに示して承認を得る。Red を確かめる（T023 は今の振る舞いなので Green でよい）

### Implementation for User Story 2

- [x] T025 [US2] `Article` に `failed_embed_urls: list[str]`（既定は空のリスト）を `src/note_mcp/models.py` に足す
- [x] T026 [US2] `src/note_mcp/api/embeds.py` に `EmbedResolution` を定義し、`resolve_embed_keys` がそれを返すように直す。失敗時の警告だけのログは、`failed_urls` への追加に置き換える
- [x] T027 [US2] `src/note_mcp/api/articles.py` の `create_draft`・`update_article` で `EmbedResolution` を受け、`Article.failed_embed_urls` を設定する
- [x] T028 [US2] `src/note_mcp/server.py` の `note_create_draft`・`note_update_article`・`note_create_from_file` で、`failed_embed_urls` を結果に書き足す
- [x] T029 [US2] `src/note_mcp/utils/html_to_markdown.py` の `_convert_all_lists` から `max_iterations` を外し、`<ul>`・`<ol>` の数が減らなければ変換層の例外を送出する
- [x] T030 [US2] `src/note_mcp/auth/file_session.py` の `load` を、ファイルが無いときだけ `None`、それ以外の失敗は `NoteAPIError(SESSION_CORRUPTED)` を送出するように直す。`clear` は中身を読まずに消す
- [x] T031 [US2] `src/note_mcp/auth/session.py` の `load`・`has_session`・`clear` と `:84`・`:169`・`:191` の `except Exception` を、値が無い場合とそれ以外を区別して、それ以外は例外を送出するように直す（research.md R10）
- [x] T032 [US2] `src/note_mcp/server.py` の `note_check_auth` から「セッションの読み込みに失敗しました」の分岐を消す
- [x] T033 [P] [US2] `docs/guide/authentication.md`、`docs/development/troubleshooting.md`、`docs/features/embed.md`、`docs/api/reference.md` に、壊れたセッションのエラーと復旧の手順、埋め込みの失敗の表示を書く（ユーザーの承認を得る）
- [x] T034 [US2] 確認: quickstart.md の 1〜3 を通す。PR を出し、マージのあと note-writing の担当セッションに `SessionManager.load` と `Article.failed_embed_urls` の変更を知らせる

**Checkpoint**: data-model.md の 2〜5 が直り、FR-025 がテストで固定される

---

## Phase 5: User Story 1 - note.com の応答が変わったら、何が変わったかが分かる (Priority: P1) — 段階 3

**Goal**: 14 エンドポイントの応答を Pydantic のモデルで検証し、既定値付きの読み出し 26 か所（research.md R9）を無くす。data-model.md の 1・7・8 を直す（FR-001〜006）

**Independent Test**: 各エンドポイントについて、必須項目を 1 つ欠いた応答で、操作名と項目のパスを含む `NoteAPIError` になること。未知の項目が増えても成功すること。HTTP 200 と 4xx・5xx の `{"error": {...}}` のメッセージが伝わること

### 実測（テストの前に）

- [x] T035 [US1] pydantic 2.12.5 → 2.14.4 のリリースノートで破壊的変更を確かめ、`pyproject.toml` を上げて `uv sync` し、既存のテストがすべて通ることを確かめる（research.md R1）
- [x] T036 [US1] 開発用アカウントで 14 エンドポイントの実際の応答を記録し、`tests/fixtures/note_responses/`（新）に JSON として保存する。秘密情報（Cookie、トークン、presigned の署名）は伏せる。下書きの項目名（`noteDraft`・`note_draft`）と、`/api/v1/stats/pv`・`/api/v2/self` の `id`・`urlname` の項目名をこの記録で確定し、`specs/280-resilient-architecture/data-model.md` の表を更新する。どちらの API も `id` と `urlname` を確実に返さない場合は、ここで止めてユーザーと相談する

### Tests for User Story 1

- [x] T037 [P] [US1] `extract_note_error` のテスト（`error` が dict で `message` が空でない文字列のときだけ取り出す）と、`parse_response` のテスト（エラーの包み、必須項目の欠落、空文字の拒否、未知の項目の無視、`ValidationError` の `loc` と操作名がメッセージに入ること）を `tests/unit/test_responses.py`（新）に書く
- [x] T038 [P] [US1] T036 の記録を使い、data-model.md の表の各モデルについて「記録した応答で検証が通る」「必須項目を 1 つ欠くと操作名と項目名を含むエラーになる」テストを `tests/unit/test_responses.py` に書く。`CreateNoteResponse` は `status` が無い・`null`・空文字で下書き、`draft` 以外で エラー。`PresignedPostResponse` は `post` の順序が保たれ、未知の項目（`x-amz-security-token` など）が残ること。`test_models.py:283-339` の `from_api_response` のテストをここに移す
- [x] T039 [P] [US1] HTTP 4xx・5xx の本文に `{"error": {...}}` があるとき、`NoteAPIError.message` にそのメッセージが入るテストを `tests/unit/test_api_client.py` に書く
- [x] T040 [P] [US1] `delete_all_drafts` が、一覧の要素で `id`・`key` が欠けているとき飛ばさずにエラーで止まるテストを `tests/unit/test_delete_all_drafts.py` に書く
- [x] T041 [P] [US1] `create_draft` で `status` が空でも警告のログが出ないテストを `tests/unit/test_articles.py` に書く
- [x] T042 [P] [US1] ログイン後のユーザー情報の取得が、T036 で決めた 1 つの API だけを呼び、`id`・`urlname` が欠けていればエラーで止まるテストを `tests/unit/test_auth_browser.py` に書く
- [x] T043 [US1] 承認: T037〜T042 のテストをユーザーに示して承認を得る。Red を確かめる

### Implementation for User Story 1

- [x] T044 [US1] `src/note_mcp/api/responses.py`（新）に、`extract_note_error`、`parse_response`、data-model.md の表のモデルを定義する（`extra="ignore"`、必須の文字列は `min_length=1`、`status` は `ArticleStatus`、`id` は `int`）
- [x] T045 [US1] `src/note_mcp/api/client.py` の `_handle_error_response` で `extract_note_error` を使う
- [x] T046 [US1] `src/note_mcp/api/articles.py` の記事の取得・作成・保存・公開・一覧・削除・プレビューの応答を `parse_response` で読み、`.get(キー, 既定値)` の 13 か所（research.md R9）を無くす。`create_draft` の空の `status` の警告を消し、`delete_all_drafts` の要素を飛ばす分岐を消す。エンドポイントのまとまりごとに PR を分けてよい
- [x] T047 [US1] `src/note_mcp/api/images.py`（4 か所）と `src/note_mcp/api/embeds.py`（1 か所）の応答を `parse_response` で読む。#271 で入れたアイキャッチの個別のエラー処理は `parse_response` の手順 1 に置き換える
- [x] T048 [US1] `src/note_mcp/models.py` の `Article.from_api_response` を消し、呼び出し元を `NoteDetailResponse` から `Article` を作る形に直す（`hashtags` の 2 か所を含む）
- [x] T049 [US1] `src/note_mcp/auth/browser.py` のユーザー情報の取得を T036 で決めた 1 つの API にし、応答をモデルで読む。ページの JavaScript とプロフィールのリンクによる方法、`:542` の `except Exception`、使わなくなった API の呼び出しを消す
- [x] T050 [US1] research.md R9 の 26 か所が 0 になったことを `uv run python` の構文木の検査（R9 と同じ数え方）で確かめる
- [x] T051 [P] [US1] `docs/development/architecture.md` に契約層（応答のモデルとエラーの包み）を書く（ユーザーの承認を得る）
- [x] T052 [US1] 確認: quickstart.md の 1〜3 を通す。PR を出す

**Checkpoint**: SC-001・SC-002・SC-005 を満たす

---

## Phase 6: User Story 4 - 直す箇所が 1 か所で済む (Priority: P2) — 段階 4

**Goal**: 各エンドポイントを呼ぶ箇所を 1 つにし、記事 ID の処理を `note_ids.py` にまとめ、`articles.py` を分ける（FR-015〜018）。依存の向きは data-model.md の「依存の向き」に従う

**Independent Test**: research.md R3 の各エンドポイントを呼ぶ箇所が 1 つずつであること。記事 ID の形式チェックが 1 か所であること。`get_article` が `get_article_raw_html` を使っていること

### Tests for User Story 4

- [x] T053 [P] [US4] `require_article_key`、`resolve_numeric_id`、`fetch_note_detail` のテストを `tests/unit/test_note_ids.py`（新）に書く（記事キー・数字の ID・`deleted` の記事・応答の欠落）
- [x] T054 [P] [US4] `update_article` が数字の ID で埋め込みの無い本文を今どおり保存し、埋め込みを含む本文では「記事キーが必要」と分かる `INVALID_INPUT` で止まるテストを `tests/unit/test_update_article.py` に書く
- [x] T055 [P] [US4] `src/note_mcp` の中で、research.md R3 の各エンドポイントのパスの文字列が 1 か所にしか現れないこと、`_is_article_key_format` 相当のチェックが `note_ids.py` にしか無いことを確かめるテストを `tests/unit/test_note_ids.py` に書く
- [x] T056 [US4] 承認: T053〜T055 のテストをユーザーに示して承認を得る。Red を確かめる

### Implementation for User Story 4

- [x] T057 [US4] `src/note_mcp/api/note_ids.py`（新）を作り、`require_article_key`、`resolve_numeric_id`（`images._resolve_numeric_note_id` を移す）、`fetch_note_detail` を置く。4 か所のチェック（`articles.py` の `get_article_raw_html`・`get_article_via_api`・`publish_article`、`images.py` の `insert_image_via_api`）を置き換える
- [x] T058 [US4] `src/note_mcp/api/articles.py` の `get_article_via_api` を `get_article_raw_html` を使う形にし、重複を消す（FR-017）。`update_article` の到達しない警告の分岐を消し、埋め込みと数字の ID のエラーの文言を直す
- [x] T059 [US4] `src/note_mcp/api/articles.py` の `draft_save` を呼ぶ 3 か所（`update_article_raw_html`、`create_draft`、`update_article`）を 1 つの関数にまとめる
- [x] T060 [P] [US4] `publish_article` を `src/note_mcp/api/publishing.py`（新）に移し、テストを `tests/unit/test_publishing.py`（新）に移す
- [x] T061 [P] [US4] `list_articles` と一覧の取得を `src/note_mcp/api/listing.py`（新）に移し、テストを `tests/unit/test_listing.py`（新）に移す
- [x] T062 [US4] `delete_draft`・`delete_all_drafts` を `src/note_mcp/api/deletion.py`（新）に移す。一覧の取得は `listing.py`、記事の取得は `note_ids.fetch_note_detail` を使い、DELETE を 1 か所にまとめる。`tests/unit/test_delete_draft.py` と `tests/unit/test_delete_all_drafts.py` を `tests/unit/test_deletion.py` にまとめる
- [x] T063 [P] [US4] `get_preview_access_token`・`build_preview_url` を `src/note_mcp/api/preview.py` に移し、`tests/unit/test_preview_access.py` を `tests/unit/test_preview_api.py` にまとめる
- [x] T064 [US4] `tests/unit/test_update_article.py` を `tests/unit/test_articles.py` に、`tests/unit/test_insert_image.py` を `tests/unit/test_images.py` にまとめる。`tests/integration/test_article_operations.py` と `tests/conftest.py` の `patch` の対象を移した先に書き換える
- [x] T065 [US4] `src/note_mcp/server.py` の import を新しいモジュールに直す。`note_mcp.api.articles.update_article` と `note_mcp.api.preview.get_preview_html` が残っていることを `tests/contract/test_python_api.py` で確かめる
- [x] T066 [US4] 遅延 import（関数の中の `from note_mcp.api.articles import ...`）が `src/note_mcp/api` に残っていないことを確かめる
- [x] T067 [P] [US4] `docs/development/architecture.md` に `api/` の構成と依存の向きを書く（ユーザーの承認を得る）
- [x] T068 [US4] 確認: quickstart.md の 1〜3 を通す。PR を出し、マージのあと note-writing の担当セッションに `update_article` の文言の変更を知らせる

**Checkpoint**: SC-004 を満たす

---

## Phase 7: User Story 5 - Markdown 変換の規則が固定され、退行に気付ける (Priority: P3) — 段階 5

**Goal**: 変換規則ごとの入力と出力の組をテストにしてから、`markdown_to_html.py` を整理する（FR-019、FR-020）

**Independent Test**: `tests/golden/` のすべての組が一致すること。今日見つかった境界の入力 4 つが含まれること

### Tests for User Story 5

- [x] T069 [P] [US5] Markdown → HTML の組を `tests/golden/cases/markdown_to_html/`（新）に、規則ごとに 1 つ以上置く（見出し、リスト、loose list、引用、画像、キャプション付き画像、スペースを含むパス、埋め込み、数式、ルビ、目次、文字揃え、株価記法、コードブロック、コードブロックで始まるリスト項目）。期待する出力は今の実装の出力を記録し、1 つずつ目で確かめる
- [x] T070 [P] [US5] HTML → Markdown の組を `tests/golden/cases/html_to_markdown/`（新）に置く（リスト、入れ子のリスト、105 個のリスト、見出し、引用、画像、埋め込み、数式、ルビ）
- [x] T071 [US5] 組を読み込んで比べるテストを `tests/golden/test_markdown_to_html_golden.py`・`tests/golden/test_html_to_markdown_golden.py`（新）に書く
- [x] T072 [US5] 承認: T069〜T071 の組とテストをユーザーに示して承認を得る（今の振る舞いの固定なので Green でよい）。この時点で `test/` の PR を出す

### Implementation for User Story 5

- [x] T073 [US5] `src/note_mcp/utils/markdown_to_html.py` の重複（`ai_working/duplication-analysis-2026-11-30.md` で挙げた箇所）を整理する。ゴールデンテストの出力が 1 つも変わらないことを確かめる（結果: 重複分析で `markdown_to_html.py` の組は誤検出と判断済みで、整理する重複が無かったため変更なし）
- [x] T074 [US5] 確認: quickstart.md の 1〜3 を通す。`refactor/` の PR を出す（結果: T073 が変更なしのため `refactor/` の PR は出していない）

**Checkpoint**: SC-008 を満たす

---

## Phase 8: User Story 6 - note.com の変化を早く見つけ、同じ誤りを繰り返さない (Priority: P3) — 段階 6

**Goal**: 既定値付きの読み出しと広すぎる except を静的検査で禁じ、開発用アカウントでの e2e を定期実行できるようにする（FR-021、FR-022）

**Independent Test**: 禁じた書き方を含むコードで ruff・ast-grep が失敗すること。`scripts/run_e2e_dev.sh` が開発用アカウントで e2e を走らせて結果を残し、本番のセッションでは走らないこと

### Tests for User Story 6

- [x] T075 [P] [US6] ast-grep の規則のテスト（`ast-grep test` の形式）を `rules/tests/`（新）に書く。対象のモジュールの `.get(キー, 既定値)` が検出され、`CONTENT_TYPE_MAP.get` などの対象外（research.md R9）が検出されないこと（結果: `ruleDirs: rules` がテストも規則として読むため、テストは ast-grep の慣例どおり `rule-tests/` に置いた）
- [x] T076 [P] [US6] `scripts/run_e2e_dev.sh` が、開発用のデータディレクトリが指定されていないとき、またはセッションのデータディレクトリが開発用でないときに、e2e を走らせずに失敗するテストを `tests/unit/test_run_e2e_dev.py`（新）に書く（`subprocess` で `pytest` を差し替えて呼ぶ）
- [x] T077 [US6] 承認: T075・T076 のテストをユーザーに示して承認を得る。Red を確かめる

### Implementation for User Story 6

- [x] T078 [US6] `pyproject.toml` の ruff を 0.17.6 に上げ、`select` に `BLE`・`TRY`・`RET` を足し、`TRY003` を `ignore` に、`src/note_mcp/investigator` と `tests/` を対象外にする（research.md R5）
- [x] T079 [US6] ruff の残りの違反（research.md R10 の 16 件から段階 2・3 で直った分を除いたもの）を直す。`auth/browser.py:434` は Playwright の `TimeoutError` に絞る。`# noqa` は `browser/manager.py:101`・`:110` だけに残す
- [x] T080 [US6] `ast-grep-cli` 0.51.3 を dev 依存に足し、`sgconfig.yml` と `rules/no-default-get.yml`（新）を作る。対象は `src/note_mcp/api/`、`src/note_mcp/auth/browser.py`、`src/note_mcp/models.py`。`uv run ast-grep scan` が 0 件で通ることを確かめる
- [x] T081 [US6] `.github/workflows/` の品質検査に `uv run ast-grep scan` を足す
- [x] T082 [US6] `scripts/run_e2e_dev.sh`（新）を作る。データディレクトリは引数か環境変数で受け取り（値をスクリプトに埋め込まない）、`USE_FILE_SESSION=1` を付け、走らせる前にセッションのユーザー名を表示し、結果をタイムスタンプ付きのログに残す
- [x] T083 [US6] systemd のユーザータイマーで週 1 回 `scripts/run_e2e_dev.sh` を走らせる手順を `docs/development/testing.md` に書く。タイマーを実際に設定するか（プロジェクトの外への書き込み）をユーザーに確認し、断られたら手順の記載だけにする（結果: タイマーは設定していない。2026-12-01 に、e2e をいつ走らせるかは開発者に任せる方針になり、手順は任意の例として残した）
- [x] T084 [P] [US6] `docs/development/testing.md`、`docs/development/contributing.md`、README に、ast-grep の検査と開発用アカウントでの e2e の手順を書く（ユーザーの承認を得る）
- [x] T085 [US6] 確認: quickstart.md の 1〜3 を、段階 6 のあとの形（`uv run ast-grep scan`、`scripts/run_e2e_dev.sh`）で通す。PR を出す

**Checkpoint**: SC-009 を満たす

---

## Phase 9: Polish & Cross-Cutting Concerns

- [x] T086 `/speckit.verify` で、実装と spec・plan・tasks の整合を確かめる（結果: SC-001〜SC-009 をコマンドで個別に確認した。`/speckit.verify` は走らせていない）
- [x] T087 `/refactor-scan` をもう一度走らせ、`ai_working/duplication-analysis-2026-11-30.md` の P1・P2 の重複が減ったことを確かめる
- [x] T088 CLAUDE.md の「Recent Changes」に今回の変更を足す（ユーザーの承認を得る）
- [ ] T089 範囲外のライブラリ更新（fastmcp 4.x、markdown-it-py 4.x、mypy 2.x、httpx 0.29、research.md R7）を別の issue にするかをユーザーに確認する
- [x] T090 issue #280 に完了の報告を書いて閉じる

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup（Phase 1）**: 依存なし
- **Foundational（Phase 2）**: Setup のあと。すべての段階の前提
- **US3（Phase 3、段階 1）**: Foundational のあと
- **US2（Phase 4、段階 2）**: US3 のあと（壊れたセッションを `handle_api_error` が返せる順序になっていること）
- **US1（Phase 5、段階 3）**: US3 のあと。US2 と同じファイル（`articles.py`、`embeds.py`）に触れるので、US2 のあとに進める
- **US4（Phase 6、段階 4）**: US1 のあと（`fetch_note_detail` が応答のモデルを使う）
- **US5（Phase 7、段階 5）**: US2 のあと（`html_to_markdown.py` のリスト変換を先に直す）。US1・US4 とは別のファイルなので、並行してよい
- **US6（Phase 8、段階 6）**: US2〜US5 のあと（禁じる書き方が無くなっていること）
- **Polish（Phase 9）**: すべてのあと

### Within Each Phase

- テストを書く → 承認 → Red を確かめる → 実装 → 確認（quickstart.md）→ PR
- モデル・型 → それを使う関数 → MCP 層 → docs

### Parallel Opportunities

- 各フェーズの [P] のテストは、別のファイルなので並行して書ける
- US5（段階 5）は、US1・US4 と並行して進められる（触れるファイルが重ならない）
- US4 の T060・T061・T063 は、別のモジュールへの移動なので並行してよい（T062 は T061 に依存）

---

## Parallel Example: User Story 2

```bash
# テストを並行して書く（別のファイル）
Task: "T016 EmbedResolution のテストを tests/unit/test_embeds.py に書く"
Task: "T019 リスト変換のテストを tests/unit/test_html_to_markdown.py に書く"
Task: "T020 FileBasedSessionManager のテストを tests/unit/test_session.py に書く"
Task: "T022 login_with_browser のテストを tests/unit/test_auth_browser.py に書く"
```

---

## Implementation Strategy

### 最初の区切り（段階 1）

1. Phase 1・2 を終える
2. Phase 3（US3）を終え、PR をマージする
3. **止まって確かめる**: 17 ツールのエラーの形式がそろい、契約テストが通ること

US3 は危険度が低く、後の段階（US2 の壊れたセッション、US1 のエラーの包み）がこの形式に乗るので、最初の区切りにする。spec.md の優先度で P1 の US1・US2 は、その次に進める。

### 段階ごとの積み上げ

1. 段階 1（US3）→ e2e が通る → マージ
2. 段階 2（US2）→ e2e が通る → マージ → note-writing に知らせる
3. 段階 3（US1）→ e2e が通る → マージ（エンドポイントのまとまりごとに分けてよい）
4. 段階 4（US4）→ e2e が通る → マージ → note-writing に知らせる
5. 段階 5（US5）→ 段階 3・4 と並行してよい
6. 段階 6（US6）→ 定期実行の開始

---

## Notes

- 各段階のテストは、実装の前にユーザーの承認を得る（Article 1）
- docs の変更は、各段階の PR でユーザーの承認を得る（Article 2）
- e2e は必ず開発用アカウントで走らせる。環境変数を付け忘れると本番のキーリングのセッション（本番アカウント）が使われる
- コミットの前に `uv run ruff check --fix . && uv run ruff format . && uv run mypy .` を通す
- `src/note_mcp/investigator` は変更しない（FR-024）
