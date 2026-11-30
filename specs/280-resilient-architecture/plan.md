# Implementation Plan: note.com の変化に強い構造へのリファクタリング

**Branch**: `280-resilient-architecture` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/280-resilient-architecture/spec.md`

## Summary

note.com の応答の形を Pydantic のモデルで定義して境界で検証し、変化をその場で「どの操作のどの項目か」が分かるエラーにする。あわせて、MCP ツールのセッション確認とエラー処理を既存のデコレーターに統一し、note.com の各エンドポイントを呼ぶ処理と記事 ID の処理を 1 か所ずつにまとめる。失敗を警告だけで、または黙って続ける 8 か所は、ユーザーと決めた扱いに直す。変換層は入力と出力の組のテストで規則を固定してから整理する。最後に、既定値付きの読み出しと握りつぶしを静的検査で禁じ、開発用アカウントでの e2e を定期実行できるようにする。

作業は 6 つの段階に分け、段階ごとに issue と PR を作る。どの段階のあとも、単体テストと e2e（開発用アカウント、165 件）がすべて通る状態を保つ。

## Technical Context

**Language/Version**: Python 3.13（`requires-python = ">=3.13"`）
**Primary Dependencies**: fastmcp 2.14.1、httpx 0.28.1、pydantic 2.12.5（段階 3 で 2.14.4 に上げる）、markdown-it-py 3.0.0、playwright 1.57.0
**Storage**: セッションはキーリング、または `USE_FILE_SESSION=1` のときファイル（`NOTE_MCP_DATA_DIR`）
**Testing**: pytest 9.0.2、pytest-asyncio。単体（`tests/unit`）、契約（`tests/contract`）、結合（`tests/integration`）、e2e（`tests/e2e`、開発用アカウント）
**Target Platform**: Linux（手元）。MCP サーバーとして stdio で動く
**Project Type**: single（`src/note_mcp`）
**Performance Goals**: 追加の目標は無い。応答の検証で、1 回の操作あたりの所要時間が体感で変わらないこと
**Constraints**: MCP ツールの名前と引数、note-writing が import する 5 つの経路を変えない（FR-013）。`src/note_mcp/investigator` は触らない（FR-024）
**Scale/Scope**: `src/note_mcp` 約 8,400 行（investigator の約 1,200 行を除くと約 7,200 行）、MCP ツール 17 個、note.com のエンドポイント 14 個

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Article | 判定 | 根拠 |
|---|---|---|
| 1. Test-First | ✅ | 各段階で、テストを先に書いてユーザーの承認を得てから、Red を確認して実装する。1 モジュール 1 テストファイルの対応は下記「テストファイルの対応」 |
| 2. Documentation Integrity | ✅ | 仕様は確定済み（要確認 0 件）。docs の変更は下記「段階ごとに更新する docs」に挙げ、各段階の PR で承認を得る |
| 3. MCP Protocol Compliance | ✅ | ツールのスキーマは変えない。エラーの返し方を `handle_api_error` に統一する |
| 4. Simplicity | ✅ | Pydantic とデコレーターは既存のものを直接使う。re-export のための薄いモジュールは作らない（research.md R4） |
| 5. Code Quality | ✅ | 各段階で ruff・mypy を通す。段階 6 で規則を強める |
| 6. Data Accuracy | ✅ | この仕様の主目的。既定値付きの読み出し 26 か所（R9）と、警告だけで、または黙って続ける 8 か所（data-model.md）を直す。残す扱いは FR-005・FR-007・FR-025 として仕様に明記し、ユーザーの承認を得た（下記「Complexity Tracking」） |
| 7. DRY | ✅ | 記事 ID のチェック（4 重複）、記事取得（2 重複）、エンドポイントの複数の呼び出し箇所を 1 か所にまとめる |
| 8. Refactoring Policy | ✅ | 既存の関数を直接直す。V2 などは作らない。影響範囲（R3、R4）とテストの状況（e2e 165 件通過）は確認済み。docs の更新は各段階に含める |
| 9. Type Safety | ✅ | 応答のモデルで `dict[str, Any]` を減らす。mypy strict を保つ |
| 10. Docstrings | ✅ | 新しい公開関数とモデルに Google 形式の docstring を書く |
| 11. Naming | ✅ | 仕様のブランチ `280-resilient-architecture` は、speckit のスクリプト（`.specify/scripts/bash/common.sh:75`）が `^[0-9]{3}-` の形を求めるため、この形にしている。実装の段階ごとのブランチは `.claude/git-conventions.md` に従い、内容に合わせて接頭辞を選ぶ（下記の段階の表） |

違反は無い。Phase 1 の設計後も同じ判定（下記「Post-Design Constitution Check」）。

## Project Structure

### Documentation (this feature)

```text
specs/280-resilient-architecture/
├── spec.md
├── plan.md              # このファイル
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   ├── mcp-tools.md     # MCP ツールの契約
│   └── python-api.md    # note-writing が import する経路
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit.tasks で作る
```

### Source Code (repository root)

変更後の `src/note_mcp` の構成（★ は新しいモジュール）。依存の向きは data-model.md の「依存の向き」に従う。

```text
src/note_mcp/
├── server.py              # MCP 層。デコレーターの付与と順序の統一（段階 1）、埋め込みの失敗の書き足し（段階 2）
├── decorators.py          # 変更なし（docstring の順序に合わせる側）
├── models.py              # ErrorCode.SESSION_CORRUPTED、Article.failed_embed_urls を足す（段階 2）。from_api_response は responses.py の検証に置き換える（段階 3）
├── api/
│   ├── client.py          # _handle_error_response で extract_note_error を使う（段階 3）
│   ├── responses.py       # ★ 応答のモデル、extract_note_error、parse_response（段階 3）
│   ├── note_ids.py        # ★ require_article_key、resolve_numeric_id、fetch_note_detail（段階 4）
│   ├── articles.py        # 記事の取得・作成・更新。update_article はここに残す（FR-013）
│   ├── publishing.py      # ★ publish_article（段階 4）
│   ├── listing.py         # ★ list_articles と、一覧の取得（delete_all_drafts も使う）（段階 4）
│   ├── deletion.py        # ★ delete_draft、delete_all_drafts（段階 4）
│   ├── preview.py         # get_preview_html に加え、get_preview_access_token・build_preview_url を articles.py から移す（段階 4）
│   ├── images.py          # 画像のアップロード。_resolve_numeric_note_id は note_ids.py へ移す（段階 4）
│   └── embeds.py          # 埋め込み。EmbedResolution を返す（段階 2）
├── auth/
│   ├── session.py         # キーリングの壊れた値で例外を送出する（段階 2）
│   ├── file_session.py    # 壊れたファイルで例外を送出する（段階 2）
│   └── browser.py         # ユーザー情報の取得を 1 つの経路にし、応答をモデルで読む（段階 3）
└── utils/
    ├── markdown_to_html.py  # ゴールデンテストのあとで整理（段階 5）
    └── html_to_markdown.py  # リスト変換の上限を外す（段階 2）

tests/
├── unit/                  # 下記「テストファイルの対応」
├── contract/              # note-writing の 5 つの経路の契約テストを足す（段階 1）
├── golden/                # ★ 変換規則の入力と出力の組（段階 5）
└── e2e/

scripts/run_e2e_dev.sh     # ★ 開発用アカウントでの e2e（段階 6）
sgconfig.yml、rules/       # ★ ast-grep の規則（段階 6）
```

**Structure Decision**: 単一プロジェクトのまま、`api/` の中を責務ごとに分ける。利用者向けのモデル（`models.py`）と note.com の応答のモデル（`api/responses.py`）を分け、応答の形の変化が利用者向けのモデルに直接波及しないようにする。

### テストファイルの対応

1 モジュール 1 テストファイルにそろえる。段階 4 で関数を移すときは、テストも移し、`patch` の対象（今 `note_mcp.api.articles.*` を文字列で参照している行が、主に `patch` の対象として単体と結合で計 109 行ある）を移した先に書き換える。

| モジュール | テストファイル | 中身 | 段階 |
|---|---|---|---|
| `api/responses.py` | `test_responses.py`（新） | 応答のモデルとエラーの包み。`test_models.py:283-339` の `from_api_response` のテストを移す | 3 |
| `api/note_ids.py` | `test_note_ids.py`（新） | 記事 ID のチェック、数字の ID の解決、記事詳細の取得 | 4 |
| `api/publishing.py` | `test_publishing.py`（新） | `test_articles.py` の公開のテストを移す | 4 |
| `api/listing.py` | `test_listing.py`（新） | `test_articles.py` の一覧のテストを移す | 4 |
| `api/deletion.py` | `test_deletion.py`（新） | `test_delete_draft.py` と `test_delete_all_drafts.py` をまとめる | 4 |
| `api/preview.py` | `test_preview_api.py`（既存） | `test_preview_access.py` をまとめる | 4 |
| `api/articles.py` | `test_articles.py`（既存） | `test_update_article.py` をまとめる | 4 |
| `api/images.py` | `test_images.py`（既存） | `test_insert_image.py` をまとめる（`insert_image_via_api` は `images.py` にある） | 4 |
| `utils/markdown_to_html.py`・`utils/html_to_markdown.py` | `tests/golden/test_markdown_to_html_golden.py`・`test_html_to_markdown_golden.py`（新） | 入力と出力の組。組のデータは `tests/golden/cases/` に置く | 5 |

`tests/integration/test_article_operations.py`（`patch` 36 か所）は、段階 4 で `patch` の対象だけを書き換える。

### 段階ごとに更新する docs

| 段階 | docs | 内容 |
|---|---|---|
| 1 | `docs/api/reference.md`、`docs/development/troubleshooting.md` | セッション切れ・エラーの共通の文言（個別の文言「記事の取得に失敗しました」などを消す） |
| 2 | `docs/guide/authentication.md`、`docs/development/troubleshooting.md`、`docs/features/embed.md`、`docs/api/reference.md` | 壊れたセッションのエラーと復旧の手順、埋め込みの失敗の表示 |
| 3 | `docs/development/architecture.md` | 契約層（応答のモデル） |
| 4 | `docs/development/architecture.md` | `api/` の構成と依存の向き |
| 6 | `docs/development/testing.md`、`docs/development/contributing.md`、README | ast-grep の検査、開発用アカウントでの e2e と定期実行の手順 |

## 段階の分け方と順序

| 段階 | ブランチの接頭辞 | 内容 | 対応する要件 | 依存 | 危険度 |
|---|---|---|---|---|---|
| 1 | `refactor/` | MCP 層の統一: 残り 10 ツールにデコレーターを付け、今の 4 ツールの順序を直す（`@handle_api_error` が外側）。note-writing の 5 つの経路の契約テストを足す | US3、FR-011〜014、SC-003、SC-007 | なし | 低 |
| 2 | `fix/` | 失敗の扱い: data-model.md の 2〜5（埋め込みの失敗の通知、リスト変換の上限、壊れたセッション（ファイル・キーリング・ログイン・`note_check_auth`・`note_logout`））。`note_create_from_file` の画像の扱いを FR-025 としてテストで固定 | US2、FR-007〜010、FR-025 | 段階 1（`SESSION_CORRUPTED` を `handle_api_error` が返せる順序になっていること） | 中（`SessionManager.load` の振る舞いが変わる） |
| 3 | `refactor/` | 契約層: `responses.py`、`extract_note_error`、`parse_response`。14 エンドポイントの応答をモデルで読み、既定値付きの読み出し 26 か所を無くす。data-model.md の 1・7・8（create_draft の空の status、一覧の要素の省略、ユーザー情報の取得の経路） | US1、FR-001〜006、SC-001、SC-002、SC-005（ここで完了） | 段階 1 | 高（全エンドポイントに触れる） |
| 4 | `refactor/` | API 層の分割: `note_ids.py`、`publishing.py`、`listing.py`、`deletion.py`。各エンドポイントを呼ぶ箇所を 1 つにする。data-model.md の 6（`update_article` の死んだ分岐）。テストファイルの移動と `patch` の書き換え | US4、FR-015〜018、SC-004 | 段階 3 | 中 |
| 5 | `test/`、整理は `refactor/` | 変換層: ゴールデンテストを先に足し（両方向）、それから `markdown_to_html.py` を整理する | US5、FR-019〜020、SC-008 | 段階 2（`html_to_markdown.py` のリスト変換を先に直す） | 中 |
| 6 | `chore/` | 再発防止: ruff の規則（BLE・TRY・RET、`TRY003` は無効、investigator と tests は対象外）、残りの違反 16 件の修正（R10）、ast-grep の規則（R5 の範囲）、`scripts/run_e2e_dev.sh`、定期実行の手順 | US6、FR-021〜022、SC-009 | 段階 2〜5 | 低〜中 |

段階 1・2・5 は互いに独立している部分もあるが、同じファイル（`server.py` など）に触れるため、順に進める。段階 3 は大きいので、エンドポイントのまとまり（記事、一覧・削除、画像、埋め込み、認証）ごとに PR を分けてよい。

各段階の進め方:

1. 段階の issue を立てる（親は #280）
2. テストを書き、ユーザーの承認を得る（Article 1）
3. Red を確認して実装する
4. [quickstart.md](./quickstart.md) の確認をすべて通す
5. PR を出す。Python の経路・振る舞いや文言に関わる段階（1、2、4）では、マージのあとで note-writing に知らせる

## Post-Design Constitution Check

Phase 1 の設計（data-model.md、contracts/）を反映しても、上の判定は変わらない。

- Article 4: 新しいモジュールは 5 つ（`responses.py`、`note_ids.py`、`publishing.py`、`listing.py`、`deletion.py`）。いずれも既存のコードを移して責務を分けるためのもので、ラッパーではない
- Article 6: `Article.failed_embed_urls` の既定値（空のリスト）は「失敗が無かった」ことの表現で、`create_draft`・`update_article` が必ず設定する。失敗を隠す既定値ではない
- Article 8: `models.from_api_response` は `responses.py` の検証で置き換え、残さない（並存させない）

## Complexity Tracking

違反は無い。失敗のあとも処理を続ける扱いを 3 つ残すが、いずれも仕様に要件として書き、失敗を必ず利用者に知らせる。

| 扱い | 要件 | 承認 |
|---|---|---|
| 新規の下書きの空の `status` を下書きとして扱う | FR-005 | 2026-11-30 にユーザーと決定 |
| 埋め込みのキー取得の失敗のあとも記事の作成・更新を続け、失敗した URL を結果に書く | FR-007 | 2026-11-30 にユーザーと決定 |
| ファイルからの記事作成で画像の失敗のあとも続け、失敗した画像と理由を結果に書く | FR-025 | 2026-11-30 にユーザーと決定（計画のレビュー後） |

## 要確認（段階の着手時）

- 段階 3: pydantic 2.12.5 → 2.14.4 の破壊的変更の有無（R1）
- 段階 3: 下書きの項目名（`noteDraft` か `note_draft`）、ユーザー情報の API（`/api/v1/stats/pv`・`/api/v2/self`）の項目名を実測する（data-model.md）。どちらの API も `id` と `urlname` を確実に返さない場合は、ユーザーと相談する
- 段階 6: systemd のユーザータイマーの設定はプロジェクトの外への書き込みになるので、設定するかをユーザーに確認する（R6）
- 範囲外のライブラリ更新（fastmcp 4.x など）を別の issue にするか（R7）
