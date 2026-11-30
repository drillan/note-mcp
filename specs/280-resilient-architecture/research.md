# Research: note.com の変化に強い構造へのリファクタリング

**Date**: 2026-11-30
**Spec**: [spec.md](./spec.md)

調べた事実は、2026-11-30 時点のリポジトリ（main `3b3aeac`）と開発用アカウントでの実測による。

## R1. 応答の形の定義に使う道具

- **Decision**: Pydantic v2 の `BaseModel` を使う。応答のモデルは `model_config = ConfigDict(extra="ignore")` で未知の項目を無視し、必須の項目は既定値なしで宣言する。検証の失敗（`ValidationError`）は、1 つの関数で `NoteAPIError` に変換する。メッセージには操作名と `ValidationError.errors()` の `loc`（欠けた・形の違う項目のパス）を含める
- **Rationale**: Pydantic は既に依存にあり（v2.12.5）、`Session`・`Article` などのモデルで使っている。Article 4（フレームワークの機能を直接使う）に合う。`extra="ignore"` で FR-003、既定値なしの必須項目で FR-002 を満たせる
- **Alternatives considered**:
  - 手書きの検証（今の `from_api_response` の形）: 項目ごとに `if not data.get(...)` を書くことになり、30 か所の既定値付き読み出しの原因そのもの
  - `TypedDict` と mypy: 実行時に検証しないので、note.com の変化を捕まえられない
- **Version**: pydantic 2.12.5 → 2.14.4 は同じメジャーバージョン内の更新。段階 3 で上げる。破壊的変更は段階 3 の着手時にリリースノートで確認する（未確認）

## R2. note.com がエラーを HTTP 200 で返す場合

- **Decision**: 応答を検証する関数で、最初に `{"error": {"code", "message"}}` の形を調べ、当てはまれば note.com のメッセージを含む `NoteAPIError` を送出する。そのあとで応答のモデルの検証に進む
- **Rationale**: 2026-11-30 に、アイキャッチのアップロード（`/v1/image_upload/note_eyecatch`）が HTTP 200 で `{"error": {"code": "invalid", "message": "見出し画像は1280:670の縦横比の画像を設定してください"}}` を返すことを確認した。HTTP の状態だけを見る今の `NoteAPIClient._handle_error_response` では捕まらない。#271 でこのエンドポイントだけ個別に対応したが、ほかのエンドポイントでも同じ形が返る可能性がある（未確認）
- **Alternatives considered**: `NoteAPIClient._request` で全応答を調べる案。正常な応答の中に `error` という項目を持つエンドポイントが無いかを確認できていないので、応答のモデルごとに判断できる検証関数の側に置く

## R3. note.com のエンドポイントと呼び出し箇所

`src/note_mcp`（investigator を除く）が呼ぶエンドポイントは 13 個。複数の箇所から呼んでいるものが 4 個ある（FR-015 の対象）。

| エンドポイント | メソッド | 呼び出し箇所 | 箇所数 |
|---|---|---|---|
| `/v3/notes/{key}` | GET | `articles.py:230`（`get_article_raw_html`）、`:690`（`get_article_via_api`）、`:865`（`publish_article`）、`:1057`（`delete_draft`）、`images.py:54`（`_resolve_numeric_note_id`） | 5 |
| `/v1/text_notes/draft_save` | POST | `articles.py:292`（`update_article_raw_html`）、`:554`（`create_draft`）、`:641`（`update_article`） | 3 |
| `/v2/note_list/contents` | GET | `articles.py:788`（`list_articles`）、`:1149`（`delete_all_drafts`） | 2 |
| `/v1/notes/n/{key}` | DELETE | `articles.py:1092`（`delete_draft`）、`:1224`（`delete_all_drafts`） | 2 |
| `/v1/text_notes` | POST | `articles.py:539`（`create_draft`） | 1 |
| `/v1/text_notes/{id}` | PUT | `articles.py:899`（`publish_article`） | 1 |
| `/v3/notes` | POST | `articles.py:929`（`publish_article`） | 1 |
| `/v2/notes/{key}/access_tokens` | POST | `articles.py:965`（`get_preview_access_token`） | 1 |
| `/v1/image_upload/note_eyecatch` | POST | `images.py:182`（`_upload_image_internal`） | 1 |
| `/v3/images/upload/presigned_post` | POST | `images.py:272`（`upload_body_image`） | 1 |
| `/v1/embed` | POST | `embeds.py:295`（`_fetch_note_embed_key`） | 1 |
| `/v2/embed_by_external_api` | GET | `embeds.py:357`（`fetch_embed_key`） | 1 |
| `/api/v1/stats/pv` | GET | `auth/browser.py:195`（ログイン後のユーザー情報取得） | 1 |

ほかに、S3（presigned POST の `action` の URL）とプレビューのページ（HTML）を `httpx` で直接取得している。これらは note.com の JSON API ではないので、応答のモデルの対象外とする（S3 は HTTP の状態、プレビューは HTML の取得だけを見る）。

## R4. 利用側（note-writing）が依存しているもの

- **Decision**: note-writing が import している 5 つの経路を、リファクタリングの前後で変えない。仕様の FR-013 に、MCP ツールの名前と引数に加えてこの 5 つを足す
  - `note_mcp.api.articles.update_article`
  - `note_mcp.api.preview.get_preview_html`
  - `note_mcp.auth.session.SessionManager`
  - `note_mcp.models.ArticleInput`
  - `note_mcp.utils.file_parser.parse_markdown_file`
- **Rationale**: `/home/driller/repo/note-writing/.claude/skills/note-article/scripts/update_body.py` がこれらを直接 import している（2026-11-30 に確認）。`articles.py` を分けたときに `update_article` を移すと、note-writing のスクリプトが壊れる。MCP ツールの文言（「記事作成に失敗しました」など）に依存している箇所は、note-writing の中に見つからなかった（FR-014 の確認済み）
- **Alternatives considered**: 分けた先から `articles.py` に再び公開し直す（re-export）。Article 4 の「不必要なラッパー」に近く、どこが本体かが分かりにくくなる。`update_article` は記事の操作の中心なので、`articles.py` に残すのが自然

## R5. 失敗を検出する品質検査

- **Decision**:
  - ruff の規則に `BLE`（広すぎる except）、`TRY`（例外の扱い）、`RET`（return の書き方）を足す。ruff は 0.14.10 → 0.17.6 に上げる（dev 依存）
  - ast-grep（`ast-grep-cli` 0.51.3、2026-11-16 公開）を dev 依存に足し、`sgconfig.yml` と規則のファイルで「`src/note_mcp/api` の中で、既定値付きの `.get(キー, 既定値)` を使う書き方」を検出する。CI と、コミット前の検査に入れる
- **Rationale**: ユーザーのグローバルな決まり（静的検査で表現できる規則は linter・ast-grep に書く）に合う。ruff には「既定値付きの `.get`」を禁じる規則が無いので、ast-grep で補う
- **Alternatives considered**: ruff の `PL`・`S` も足す案。今回の目的（失敗の握りつぶしと既定値の禁止）から外れる指摘が増えるので、今回は入れない
- **Note**: 規則を有効にするのは、該当箇所を直し終えた段階 6。先に有効にすると、途中の段階で品質検査が通らなくなる

## R6. 定期的な e2e の実行

- **Decision**: 開発用アカウントで e2e を走らせるスクリプト `scripts/run_e2e_dev.sh` を足す。セッションが開発用アカウント（`note-mcp-dev` のデータディレクトリ）であることを確かめてから走らせ、本番のキーリングのセッションでは走らないようにする。結果はタイムスタンプ付きのログに残す。週 1 回の実行は、手元の systemd のユーザータイマーで行う手順を `docs/development/testing.md` に書く
- **Rationale**: e2e は下書きを作って消すので、本番アカウントで走ると記事に触れる。2026-11-30 の e2e 実行でも、環境変数を付け忘れると本番のキーリングが使われることを確認した（`tests/e2e/conftest.py:128` の `SessionManager()`）。CI に本番のセッションを置かない（FR-022）
- **Alternatives considered**:
  - GitHub Actions のスケジュール実行: 開発用アカウントのセッションでも CI の秘密情報に置く必要があり、Cookie の失効時に人がログインし直す手間がある
  - Claude Code のスケジュール実行（クラウド）: 手元のセッションのファイルに届かない
- **要確認（段階 6 の着手時）**: タイマーの設定はプロジェクトの外（`~/.config/systemd/user/`）への書き込みになるので、設定するかどうかはそのときにユーザーに確認する

## R7. 範囲外としたライブラリの更新

`uv tree --outdated` で、次のメジャーバージョンの更新があることを確認した。今回のリファクタリングとは目的が違い、変更の影響を切り分けにくくなるので、範囲外とする。完了報告で別の issue にするかを確認する。

| ライブラリ | 現在 | 最新 |
|---|---|---|
| fastmcp | 2.14.1 | 4.2.6 |
| markdown-it-py | 3.0.0 | 4.3.0 |
| mypy | 1.19.1 | 2.4.1 |
| httpx | 0.28.1 | 0.29.0 |

pydantic（2.14.4）と ruff（0.17.6）は、それぞれ段階 3 と段階 6 で上げる（R1、R5）。

## R8. リスト変換の上限（FR-008）

- **Decision**: `_convert_all_lists` の `max_iterations = 100` を外し、1 回の変換の前後で HTML の長さが変わらなかった（リストが減らなかった）ときに `NoteAPIError` ではなく変換のエラーを送出する。送出する例外の型は、変換層の例外として段階 2 で決める
- **Rationale**: 2026-11-30 に、最上位のリストを 105 個含む HTML で、項目が 100 個分しか出力されないことを確認した。1 回の変換で最上位のリストが 1 つ置き換わるので、正常な入力ではループは必ず終わる
