# Implementation Plan: note.com の変化に強い構造へのリファクタリング

**Branch**: `280-resilient-architecture` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/280-resilient-architecture/spec.md`

## Summary

note.com の応答の形を Pydantic のモデルで定義して境界で検証し、変化をその場で「どの操作のどの項目か」が分かるエラーにする。あわせて、MCP ツールのセッション確認とエラー処理を既存のデコレーターに統一し、note.com の各エンドポイントを呼ぶ処理と記事 ID の処理を 1 か所ずつにまとめる。失敗を警告だけで続ける 4 か所は、ユーザーと決めた扱いに直す。変換層は入力と出力の組のテストで規則を固定してから整理する。最後に、既定値付きの読み出しと握りつぶしを静的検査で禁じ、開発用アカウントでの e2e を定期実行できるようにする。

作業は 6 つの段階に分け、段階ごとに issue と PR を作る。どの段階のあとも、単体テストと e2e（開発用アカウント、165 件）がすべて通る状態を保つ。

## Technical Context

**Language/Version**: Python 3.13（`requires-python = ">=3.13"`）
**Primary Dependencies**: fastmcp 2.14.1、httpx 0.28.1、pydantic 2.12.5（段階 3 で 2.14.4 に上げる）、markdown-it-py 3.0.0、playwright 1.57.0
**Storage**: セッションはキーリング、または `USE_FILE_SESSION=1` のときファイル（`NOTE_MCP_DATA_DIR`）
**Testing**: pytest 9.0.2、pytest-asyncio。単体（`tests/unit`）、契約（`tests/contract`）、e2e（`tests/e2e`、開発用アカウント）
**Target Platform**: Linux（手元）。MCP サーバーとして stdio で動く
**Project Type**: single（`src/note_mcp`）
**Performance Goals**: 追加の目標は無い。応答の検証で、1 回の操作あたりの所要時間が体感で変わらないこと
**Constraints**: MCP ツールの名前と引数、note-writing が import する 5 つの経路を変えない（FR-013）。`src/note_mcp/investigator` は触らない（FR-024）
**Scale/Scope**: `src/note_mcp` 約 8,400 行（investigator の約 1,200 行を除くと約 7,200 行）、MCP ツール 17 個、note.com のエンドポイント 13 個

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Article | 判定 | 根拠 |
|---|---|---|
| 1. Test-First | ✅ | 各段階で、テストを先に書いてユーザーの承認を得てから、Red を確認して実装する。新しいモジュールには 1 対 1 のテストファイルを作る（`responses.py` ← `test_responses.py` など） |
| 2. Documentation Integrity | ✅ | 仕様は確定済み（要確認 0 件）。docs の変更（`docs/development/testing.md`、`docs/development/architecture.md`）は各段階の PR で承認を得る |
| 3. MCP Protocol Compliance | ✅ | ツールのスキーマは変えない。エラーの返し方を `handle_api_error` に統一する |
| 4. Simplicity | ✅ | Pydantic とデコレーターは既存のものを直接使う。re-export のための薄いモジュールは作らない（research.md R4） |
| 5. Code Quality | ✅ | 各段階で ruff・mypy を通す。段階 6 で規則を強める |
| 6. Data Accuracy | ✅ | この仕様の主目的。既定値付きの読み出し 30 か所と、警告だけで続ける 4 か所を直す |
| 7. DRY | ✅ | 記事 ID のチェック（4 重複）、記事取得（2 重複）、エンドポイントの複数の呼び出し箇所を 1 か所にまとめる |
| 8. Refactoring Policy | ✅ | 既存の関数を直接直す。V2 などは作らない。影響範囲（R3、R4）とテストの状況（e2e 165 件通過）は確認済み。docs の更新は各段階に含める |
| 9. Type Safety | ✅ | 応答のモデルで `dict[str, Any]` を減らす。mypy strict を保つ |
| 10. Docstrings | ✅ | 新しい公開関数とモデルに Google 形式の docstring を書く |
| 11. Naming | ✅ | 段階ごとの issue のブランチは `refactor/<issue>-<description>` の形にする |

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

変更後の `src/note_mcp/api` の構成（★ は新しいモジュール）。

```text
src/note_mcp/
├── server.py              # MCP 層。全ツールにデコレーターを付ける（段階 1）
├── decorators.py          # 既存。変更なし
├── models.py              # 利用者向けのモデル（Article、ArticleInput など）。from_api_response は responses.py の検証に置き換える（段階 3）
├── api/
│   ├── client.py          # HTTP の層。変更は最小限
│   ├── responses.py       # ★ 応答のモデルと parse_response（段階 3）
│   ├── note_ids.py        # ★ require_article_key、resolve_numeric_id（段階 4）
│   ├── articles.py        # 記事の取得・作成・更新。update_article はここに残す（FR-013）
│   ├── publishing.py      # ★ publish_article（段階 4）
│   ├── listing.py         # ★ list_articles と、一覧の取得（delete_all_drafts も使う）（段階 4）
│   ├── deletion.py        # ★ delete_draft、delete_all_drafts（段階 4）
│   ├── preview.py         # get_preview_html に加え、get_preview_access_token・build_preview_url を articles.py から移す（段階 4）
│   ├── images.py          # 画像のアップロード
│   └── embeds.py          # 埋め込み。キー取得の失敗を返り値で知らせる（段階 2）
├── auth/
│   ├── session.py
│   ├── file_session.py    # 読み込み失敗で例外を送出する（段階 2）
│   └── browser.py         # /api/v1/stats/pv の応答をモデルで読む（段階 3）
└── utils/
    ├── markdown_to_html.py  # ゴールデンテストのあとで整理（段階 5）
    └── html_to_markdown.py  # リスト変換の上限を外す（段階 2）

tests/
├── unit/                  # 新しいモジュールごとに test_<module>.py を足す
├── contract/              # note-writing の 5 つの経路の契約テストを足す（段階 1）
├── golden/                # ★ 変換規則の入力と出力の組（段階 5）
└── e2e/

scripts/run_e2e_dev.sh     # ★ 開発用アカウントでの e2e（段階 6）
sgconfig.yml、rules/       # ★ ast-grep の規則（段階 6）
```

**Structure Decision**: 単一プロジェクトのまま、`api/` の中を責務ごとに分ける。利用者向けのモデル（`models.py`）と note.com の応答のモデル（`api/responses.py`）を分け、応答の形の変化が利用者向けのモデルに直接波及しないようにする。

## 段階の分け方と順序

| 段階 | 内容 | 対応する要件 | 依存 | 危険度 |
|---|---|---|---|---|
| 1 | MCP 層の統一: 残り 10 ツールにデコレーターを付ける。note-writing の 5 つの経路の契約テストを足す | US3、FR-011〜014、SC-003、SC-007 | なし | 低 |
| 2 | 失敗の扱い（3 件）: セッションファイル、リスト変換の上限、埋め込みキーの取得失敗の通知 | US2、FR-007〜010、SC-005 | なし | 中（`SessionManager.load` の振る舞いが変わる） |
| 3 | 契約層: `responses.py` と `parse_response`。13 エンドポイントの応答をモデルで読み、既定値付きの読み出しを無くす。create_draft の空の status（FR-005）もここで扱う | US1、FR-001〜006、SC-001、SC-002 | 段階 1（エラーの文言がそろっていること） | 高（全エンドポイントに触れる） |
| 4 | API 層の分割: `note_ids.py`、`publishing.py`、`listing.py`、`deletion.py`。各エンドポイントを呼ぶ箇所を 1 つにする | US4、FR-015〜018、SC-004 | 段階 3 | 中 |
| 5 | 変換層: ゴールデンテストを先に足し、それから `markdown_to_html.py` を整理する | US5、FR-019〜020、SC-008 | なし（段階 2 のリスト変換と同じファイルに触れるので、段階 2 のあと） | 中 |
| 6 | 再発防止: ruff の規則（BLE・TRY・RET）、ast-grep の規則、`scripts/run_e2e_dev.sh`、定期実行の手順 | US6、FR-021〜022、SC-009 | 段階 3〜5（禁じる書き方が無くなっていること） | 低 |

段階 1・2・5 は互いに独立しているが、同じファイル（`server.py` など）に触れるため、順に進める。段階 3 は大きいので、エンドポイントのまとまり（記事、一覧・削除、画像、埋め込み、認証）ごとに PR を分けてよい。

各段階の進め方:

1. 段階の issue を立てる（親は #280）
2. テストを書き、ユーザーの承認を得る（Article 1）
3. Red を確認して実装する
4. [quickstart.md](./quickstart.md) の確認をすべて通す
5. PR を出す。Python の経路や文言に関わる段階では、マージのあとで note-writing に知らせる

## Post-Design Constitution Check

Phase 1 の設計（data-model.md、contracts/）を反映しても、上の判定は変わらない。

- Article 4: 新しいモジュールは 5 つ（`responses.py`、`note_ids.py`、`publishing.py`、`listing.py`、`deletion.py`）。いずれも既存のコードを移して責務を分けるためのもので、ラッパーではない
- Article 8: `models.from_api_response` は `responses.py` の検証で置き換え、残さない（並存させない）

## Complexity Tracking

違反は無いので記載しない。

## 要確認（段階の着手時）

- 段階 3: pydantic 2.12.5 → 2.14.4 の破壊的変更の有無（R1）
- 段階 3: `/api/v1/stats/pv` が `user_id`・`id`、`urlname`・`username` のどちらの名前で返すか（data-model.md）
- 段階 6: systemd のユーザータイマーの設定はプロジェクトの外への書き込みになるので、設定するかをユーザーに確認する（R6）
- 範囲外のライブラリ更新（fastmcp 4.x など）を別の issue にするか（R7）
