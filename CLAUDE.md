# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Constitution

このプロジェクトは `.specify/memory/constitution.md` で定義された原則に従います。

**非交渉的原則（例外なし）**:
- **Article 1**: Test-First Imperative - すべての実装はTDDに従う
- **Article 5**: Code Quality Standards - 品質基準の完全遵守
- **Article 6**: Data Accuracy Mandate - 推測・ハードコード禁止
- **Article 7**: DRY Principle - コード重複禁止
- **Article 9**: Python Type Safety Mandate - 包括的な型注釈必須
- **Article 11**: Naming Convention Compliance - 命名規則への準拠（詳細: `.claude/git-conventions.md`）

実装前に必ず constitution を確認してください。

## Development Environment

### Package Management

```bash
# 依存関係のインストール
uv sync

# 開発用依存関係のインストール
uv sync --group dev

# ドキュメント用依存関係のインストール
uv sync --group docs

# すべてのグループをインストール
uv sync --all-groups
```

### Running Tests

```bash
# e2e 以外のすべてのテストを実行（tests/e2e は --run-e2e を付けたときだけ走る）
uv run pytest

# e2e は開発用アカウントでだけ、スクリプトから走らせる（絞り込みは -k、詳細: docs/development/testing.md）
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ>

# 特定のテストファイルを実行
uv run pytest tests/path/to/test_file.py

# 詳細出力付きで実行
uv run pytest -v

# 特定のテストを実行
uv run pytest tests/unit/test_file.py::TestClass::test_function -v
```

### Code Quality

```bash
# Linterの実行（自動修正あり）
uv run ruff check --fix .

# フォーマッターの実行
uv run ruff format .

# 型チェックの実行
uv run mypy .

# ast-grep の規則の検査（note.com の応答を既定値付きの .get で読まない、tests/e2e で skip しない、tests/e2e で下書きの題の前置きを直書きしない、src でルートロガーを設定・使用しない）
uv run ast-grep scan

# コミット前の完全チェック（必須）
uv run ruff check --fix . && uv run ruff format . && uv run mypy . && uv run ast-grep scan
```

設定は `pyproject.toml` に記載されています。

### Type Safety

**Constitution Article 9** に基づき、型安全性は非交渉的要件です。

必須要件:
- すべての関数、メソッド、変数に型アノテーションを付与
- コミット前に `uv run mypy .` を実行
- `Any`型の使用を避け、具体的な型を使用
- 型エラーは無視せず、必ず解決

## MCP Server Development

このプロジェクトはnote.com用のMCPサーバーです。**Constitution Article 3** に従います。

### MCP Protocol Requirements

- MCPツールは明確なスキーマ定義を持つこと
- 入力パラメータはPydanticモデルで検証すること
- エラーレスポンスは適切なMCPエラー形式で返すこと

### Playwright Integration

note.comへのコンテンツ操作は完全にAPI経由で行われます。
Playwright/ブラウザ自動化は**ログイン**と**プレビュー表示**にのみ使用されます。

- ブラウザインスタンスは適切にライフサイクル管理すること
- 作業ウィンドウの再利用を優先すること
- セッション情報はOSのセキュアストレージに保存すること

### Playwright Headless Mode

E2Eテストおよびブラウザ自動化はデフォルトで**headlessモード**（ブラウザウィンドウ非表示）で実行されます。

```bash
# デフォルト: headlessモード（ブラウザウィンドウ非表示）
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ>

# ブラウザウィンドウを表示してデバッグする場合
NOTE_MCP_TEST_HEADLESS=false NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ>
```

環境変数 `NOTE_MCP_TEST_HEADLESS`:
- 未設定 or `true`: headlessモード（デフォルト、CI/CD向け）
- `false`: headedモード（ブラウザウィンドウ表示、デバッグ向け）

### Ruby Notation (ルビ記法)

note.comはルビ（ふりがな）記法をサポートしています。

**記法フォーマット:**
```
｜漢字《かんじ》
```

- `｜` (全角縦線) + 対象テキスト + `《` + ルビテキスト + `》`

**動作メカニズム:**

| 段階 | 処理内容 |
|------|---------|
| 入力 | `｜漢字《かんじ》` |
| `markdown_to_html()` | そのまま保持（変換なし） |
| note.com API | プレーンテキストとして保存 |
| フロントエンド表示 | `<ruby>漢字<rt>かんじ</rt></ruby>` に変換 |

**重要な注意事項:**

| 方法 | 結果 |
|------|------|
| ルビ記法をそのまま送信 | ✅ 正常動作 |
| `<ruby>`タグを直接送信 | ❌ サニタイズされる |

**検証済みの動作（2026-01-13）:**

| 入力パターン | 結果 |
|-------------|------|
| `｜漢字《かんじ》` | ✅ ルビとして表示 |
| `｜日本《にほん》の｜東京《とうきょう》` | ✅ 複数ルビ対応 |
| `**｜重要《じゅうよう》**` | ❌ 太字が適用されない（Issue #169） |
| コードブロック内のルビ記法 | ✅ 保護される（変換されない） |

### Session Management

- 認証状態はセッション管理で適切に維持すること
- セッション期限切れ時は適切なエラーメッセージを返すこと

### Test URLs (実在するURL)

テスト・動作確認時は**必ず以下の実在するURL**を使用すること。架空のURLを生成してはならない。

| サービス | URL |
|---------|-----|
| YouTube | https://www.youtube.com/watch?v=NMHcEDcympM |
| X (Twitter) | https://x.com/patraqushe/status/1326880858007990275 |
| note.com | https://note.com/drillan/n/n7379c02632c9 |
| GitHub Gist | https://gist.github.com/drillan/71aab0a37b413be66bedf6c011d7cd37 |
| GitHub Repository | https://github.com/drillan/note-mcp |

## Available Skills

プロジェクト固有のスキルが `.claude/skills/` に用意されています。

### API Investigation (`api-investigator`)

note.com APIの調査・解析を支援するスキルです。mitmproxyとPlaywrightを使用してHTTPトラフィックをキャプチャ・分析します。

**主な用途:**
- 未ドキュメントのAPIエンドポイント調査
- リクエスト/レスポンスパターンの分析
- 新機能実装前のAPI動作確認

**クイックスタート:**
```bash
# 手元で起動（開発用アカウントのファイルのセッションを指す。詳細: docs/api/investigator.md の「手元で動かす」）
INVESTIGATOR_MODE=1 USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ> APP_DATA_DIR=<キャプチャの保存先> uv run python -m note_mcp

# MCPツール経由で使用
# investigator_start_capture → investigator_navigate → investigator_get_traffic
```

**詳細:** `.claude/skills/api-investigator/SKILL.md` を参照

### Other Skills

- **issue-reporter** - 作業進捗をGitHub issueに自動報告
- **code-quality-gate** - コード品質基準の完全遵守を保証
- **constitution-checker** - プロジェクト憲法への準拠を検証
- **tdd-workflow** - TDDワークフローを強制
- **doc-updater** - コード変更時にドキュメントを自動更新
- **mcp-development** - MCPサーバー開発のベストプラクティス

## Development Principles

開発原則の詳細は **Constitution** を参照してください。以下は主要な原則の概要です：

### Issue Workflow

issue対応時は以下のワークフローに従う。

**標準ワークフロー:**

| Step | 作業内容 | コマンド/操作 |
|------|---------|--------------|
| 1 | issueを作成 | GitHub上で手動作成 |
| 2 | issueを読み込み、ブランチ作成、計画立案 | `/start-issue <issue番号>` |
| 3 | 計画承認後、TDDワークフローに従って実装 | TDD実装 |
| 4 | PR作成 | `/commit-commands:commit-push-pr` |
| 5 | PRレビュー | `/pr-review-toolkit:review-pr` |
| 6 | レビューコメント対応 | `/review-pr-comments` |
| 7 | PRマージ | `/merge-pr <PR番号>` |

**ブランチ・コミット・worktree命名規則:**

@.claude/git-conventions.md

**進捗記録（issue-reporter）:**

ワークフロー実施中、以下のタイミングでissue-reporterスキルに従い対象issueにコメントを投稿する:

| タイミング | 報告タイプ | 例 |
|-----------|-----------|-----|
| 計画立案完了時 | Plan | 実装計画、予想される課題 |
| 重要な知見発見時 | Insight | API仕様の発見、設計変更の決定 |
| 問題・ブロッカー発覚時 | Problem | テスト失敗の原因、実装上の障害 |

詳細: `.claude/skills/issue-reporter/SKILL.md`

### Test-Driven Development (Article 1)

1. ユニットテストを先に作成
2. テストをユーザーに承認してもらう
3. テストが失敗する（Redフェーズ）ことを確認
4. 実装してテストを通す（Greenフェーズ）
5. リファクタリング

### Documentation Integrity (Article 2)

- 実装前に仕様を確認
- 仕様が曖昧な場合は実装を停止し、明確化を要求
- ドキュメント変更時はユーザー承認を取得

### Code Quality (Article 5)

- コミット前に品質ツールを実行
- すべてのエラーを解消してからコミット
- 時間制約を理由とした品質妥協は禁止

### Data Accuracy (Article 6)

禁止事項:
- マジックナンバーや固定文字列の直接埋め込み
- 環境依存値の埋め込み
- データ取得失敗時の自動デフォルト値割り当て

### DRY Principle (Article 7)

- 実装前に既存コードを検索・確認
- 3回以上の繰り返しパターンは関数化・モジュール化
- 重複検出時は作業を停止し、リファクタリング計画を立案

## Key Development Guidelines

### Code Style

- **命名規則**: クラスはPascalCase、関数/変数はsnake_case、定数はUPPER_SNAKE_CASE
- **型ヒント**: すべての関数・メソッドに型アノテーション（Article 9）
- **Docstrings**: Google-style形式を推奨（Article 10）
- **行の長さ**: ruff設定に従う
- **インポート**: ruffによる自動ソート

### Documentation Standards

- 公開関数、クラス、モジュールには包括的なdocstringを記載
- Google-style形式を採用
- Docstringは型アノテーションと一致させる

## Documentation

詳細なガイドラインは `@.claude/docs.md` を参照。

### File Locations

- すべてのドキュメント: `docs/*.md`
- ドキュメント設定: `docs/conf.py`
- ビルドシステム: `docs/Makefile`

## Technology Stack

- **Runtime**: Python >= 3.13
- **Package Manager**: uv
- **MCP**: fastmcp >= 4.2.6（MCP Python SDK 2 系の上に構築）
- **HTTP Client**: httpx2 >= 2.17.0（httpx は使わない）
- **Testing**: pytest >= 9.2.0, pytest-asyncio >= 1.5.0
- **Linting/Formatting**: ruff >= 0.17.6（BLE・TRY・RET を含む）、ast-grep >= 0.51.3（`rules/`）
- **Type Checking**: mypy >= 2.4.1
- **Documentation**: Sphinx >= 9.2.0, MyST-Parser >= 5.2.0

## Recent Changes

- 2026-12-02: Add investigator tools that press keys and type key by key (Issue #412): the human wants agents to drive note.com's editor through investigator, and the only tool that entered text, `investigator_type`, calls `page.fill`, which pours a whole string into a field and cannot press Enter or Shift+Enter; `CaptureSession` (`investigator/core.py`) gains `press_key(key)` (`page.keyboard.press`, Playwright's key notation, returns `Pressed <key>`) and `type_keys(text)` (`page.keyboard.type`, returns `Typed <len(text)> character(s) key by key`), both acting on the element that has focus and raising `RuntimeError("Session not started")` without a page, as `click` and `type_text` do; the MCP tools `investigator_press_key(key)` and `investigator_type_keys(text)` (`investigator/mcp_tools.py`) return the session's message, `Error: No active capture session. Start one first.` without a session and `Error: <message>` for a `RuntimeError`, like `investigator_click`/`investigator_type`, but catch no Playwright `TimeoutError`, because `Keyboard.press` and `Keyboard.type` take no timeout (their signatures in playwright 1.65 have only `delay`); an unknown key raises `playwright.async_api.Error` (`Unknown key: "..."`, read from the bundled driver), which is not a `RuntimeError` and propagates as a fastmcp tool error (pinned by a unit test through `FastMCP.call_tool`); `investigator_type` is unchanged and its docstring points to `investigator_type_keys` for ProseMirror editors; the CLI gets no such command (the hub's ruling); checked with unit tests that patch the Playwright page (no browser or mitmdump started); that the hub could type into `div.ProseMirror` and `textarea[placeholder="記事タイトル"]` with these Playwright calls is recorded in #335's comments, not checked through these tools, and whether `fill` works on ProseMirror is not checked; `docs/api/investigator.md` and `.claude/skills/api-investigator/SKILL.md` describe the tools
- 2026-12-02: Tell that a draft may exist when its creation gets HTTP 5xx (Issue #410): `create_draft`'s `POST /v1/text_notes` raised a 5xx as is, without #340's pointer to `note_list_articles(status='draft')`, while note.com may have created the draft before failing, as with a timeout (the human's decision on #410: add the pointer to 5xx, not to a 2xx note.com error body nor to 4xx); the 5xx is raised by `NoteAPIClient._handle_error_response` inside `client.post` as `NoteAPIError` with `details["status_code"]`, not by `raise_for_note_error`, which reads only 2xx bodies and is left unchanged (the brief assumed the latter); `_create_note` (`api/articles.py`) now catches that `NoteAPIError` and, when `_is_server_error` sees `status_code` in 500–599 (`httpx2.codes.is_server_error`; read with `in`, no default `.get`), raises it through `with_draft_may_exist` and `_unknown_draft_note(title)`, keeping its code, message (the pointer is appended) and details (`status_code`, `response`) and adding `draft_may_exist`; 4xx, a status of 600 (which the client also calls a server error), a non-JSON 2xx and a `NoteAPIError` without `status_code` are raised as is; no draft is searched for or deleted; checked with unit tests that make the patched `NoteAPIClient.post` raise the `NoteAPIError` the client builds (not through `_handle_error_response` itself); whether note.com creates a draft before answering 5xx is not recorded, and no e2e was run (a 5xx cannot be caused); `docs/api/reference.md` describes this under `note_create_draft`, `note_publish_article` and `note_create_from_file`
- 2026-12-02: Keep a URL inside a blockquote as text (Issue #336): `> <URL>` is not matched by `_block_embed` (the line is not at column 0), so markdown-it made it a paragraph, and `_convert_standalone_embed_urls` (`utils/markdown_to_html.py`), whose regex excluded only a `<p>` right after `<li>`, turned it into an embed `<figure>` inside the blockquote's `<figure><blockquote>`; on the dev account (2026-12-02, issue comments) such a nested embed was kept in `note_draft.body` but removed from `data.body` and the preview, leaving an empty quote, and note.com's editor keeps a URL pasted in a quote as text, sending `<blockquote><p name id>URL</p></blockquote>` with no `<a>` and no embed; `_convert_standalone_embed_urls` now splits the HTML at blockquote tags and replaces only the parts at depth 0, so a URL paragraph inside a blockquote at any depth, also after another paragraph or in a nested quote, stays `<p name id>URL</p>` without `<a>`, as URLs that are not embeds are written outside quotes (no linkify); a noteマネー URL written in a quote now stays text too, like the stock notation (`> ^7203`, `> $AAPL`), which was already text there; embeds outside quotes are unchanged (the existing golden cases did not change); the golden `markdown_to_html/embed_in_blockquote` pins the rule; `html_to_markdown` turns the quoted `<p>URL</p>` back into `> URL`, which converts to the same HTML (unit test, no note.com); the hub saved a draft with this code on the dev account (2026-12-02) and `data.body` of `GET /v3/notes/{key}` kept `<p>URL</p>` inside the quote, where it had been empty before (the draft was deleted; not published); the 165 e2e tests passed on the dev account before the rebase onto #403; left as they were: `html_to_markdown` joins two paragraphs of one quote into one line (`> ab`), and a nested quote (`> >`) gets its `<figure>` wrapped out of order by `markdown_to_html`; `docs/features/embed.md` describes the rule
- 2026-12-02: Remove the Docker setup (Issue #403): the human decided to drop Docker rather than rebuild it; investigator runs on the developer's machine (checked by the hub with the human on the dev session in #336 after #405: the browser opened, mitmdump listened on 127.0.0.1:8080, and a capture was written and read) and the MCP server is not run in Docker either; `Dockerfile`, `docker-compose.yml`, `docker-entrypoint.sh` and `.dockerignore` are removed; the design survey found that the compose `mcp-server` could neither log in nor save a session (its `app` stage had no entrypoint, so no X server; headed Chromium failed with `TargetClosedError`; the keyring raised `NoKeyringError`; checked in a container without network) and that the image resolved Python 3.15.2 and playwright 1.65.3, not `uv.lock`'s, so nothing working is lost; this also resolves the second point of #402 (the Docker `mcp-server` and `docs/guide/browser.md` disagreed on the session store); `USE_FILE_SESSION` and `NOTE_MCP_DATA_DIR` stay, used by the dev account's e2e and investigator, and the docstrings of `auth/session.py` and `auth/file_session.py` say so instead of "Docker/headless"; `APP_DATA_DIR`'s error (`investigator/core.py`) no longer points to `docker-compose.yml` (pinned by `tests/unit/test_capture_session_manager.py`); `TestDockerOnlyWorkflow` (`tests/unit/test_investigator_mcp.py`), which called `pytest.skip` before any check and kept the workflow only as comments, is removed with the `docker` marker in `pyproject.toml`; `README.md` (the Docker section, replaced by a short investigator section), `docs/development/testing.md`, `contributing.md`, `troubleshooting.md`, `architecture.md`, `docs/guide/browser.md`, `authentication.md`, `docs/api/investigator.md`, `.claude/skills/api-investigator/SKILL.md` (the Docker architecture, ports and VNC replaced by the local stdio setup), `.env.example` and the api-investigator quick start above drop Docker and point to "手元で動かす" in `docs/api/investigator.md`; existing Docker volumes on a machine are not touched (`docker volume rm note-mcp_investigator-data note-mcp_chrome-data` removes them); `tests/unit/test_file_session.py` keeps checking that `/app/data` is not chosen (#354)

- 2026-12-02: Keep investigator off the keyring session and the LAN when it runs on the developer's machine (Issue #405): with Docker being removed (#403), investigator runs locally, where `CaptureSession._restore_session` (`SessionManager().load()`) read the keyring unless `USE_FILE_SESSION=1` was set, so a production session there would start the capture logged in to production, and mitmdump listened on every interface (mitmproxy 12.3.1's `listen_host` defaults to `''`; `block_global` refuses only global addresses, so the LAN could use the proxy); the paths reading the session in investigator are the capture's restore and, in an investigator-mode MCP server, `decorators.py` and `server.py`'s module-level `SessionManager` and `login_with_browser`'s (grep; `analyze` and `export` read none); `require_file_session` (`investigator/core.py`) raises `RuntimeError` naming the missing variables with the example `USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>` unless `USE_FILE_SESSION` is `"1"` and `NOTE_MCP_DATA_DIR` is not empty (the variable names are now the constants `USE_FILE_SESSION_ENV` and `DATA_DIR_ENV`, shared with `SessionManager` and `FileBasedSessionManager`); `CaptureSession.start` calls it before the proxy and browser when `restore_session` is true, so the CLI's `capture` without `--no-session` exits 1 with the message and `investigator_start_capture` returns `Error: Failed to start capture session: ...`; the investigator-mode server calls it in `_enable_investigator_mode` (`server.py`) before registering the tools, at import, so `python -m note_mcp --investigator` and `INVESTIGATOR_MODE=1 fastmcp run` stop with the traceback and no `note_*` tool of an investigator server reads the keyring (the hub's ruling, not the human's); whether the directory or the session file exists is not checked: a wrong directory starts logged out; mitmdump gets `--set listen_host=127.0.0.1`, and `PROXY_HOST` is shared by it, the port check and the browser's proxy (which already used 127.0.0.1); `mitmdump --set listen_host=... --options` prints the default, not the value, so `tests/integration/test_mitmdump_filters.py` checks the name against `--options` and reads the address through `ProxyMode.parse(...).listen_host(<listen_host>)`, as mitmproxy's servers do (`proxy/mode_servers.py`, `addons/proxyserver.py`, read, not run); unit tests in `test_capture_session.py`, `test_investigator_cli.py` and `test_investigator_mcp.py` patch the proxy and Playwright; neither investigator nor a mitmdump proxy was run; `docs/api/investigator.md`, `docs/guide/authentication.md` and `.claude/skills/api-investigator/SKILL.md` describe running it locally; their Docker text is left for #403
- 2026-12-02: Match `--domain` the same way everywhere in investigator (Issue #394): the capture (`ProxyManager.start`, `investigator/core.py`) and the CLI's `analyze` put `--domain` unescaped into mitmproxy's `~d`, a case-insensitive regex search of `request.host` and `pretty_host` (read from mitmproxy 12.3.1's `flowfilter.py`), so the `.` of `api.note.com` matched any character, while `export` kept hosts containing the text, case-sensitively, without looking at the Host header; all three now use `domain_filter_expression` (`investigator/filters.py`), which `re.escape`s the domain, doubles every backslash, escapes `"` and quotes it, because an unquoted word cannot hold `( ) ~ ' "` or whitespace and pyparsing's `QuotedString` drops a single backslash (`~d "api\.note\.com"` parses to `api.note.com`; checked with `flowfilter.parse`); `export` matches with `flowfilter.match` on that expression, so it now ignores case and also matches the Host header; `analyze --body` was never read and now sets `flow_detail=4` (request and response headers and bodies, not cut; 3 cuts each body after `content_view_lines_cutoff` lines without a mark, read from `addons/dumper.py`); `analyze` runs `uv run mitmdump` like the capture and `get_traffic`, so `FileNotFoundError` now means uv is missing (`❌ uv not found. Install uv first.`), and a missing mitmdump makes `uv run` exit 2 with `error: Failed to spawn: mitmdump` (checked with a nonexistent command, uv 0.13.7), reported through the non-zero exit path; `tests/unit/test_investigator_filters.py` parses the expression for values with every special character of the filter grammar, `tests/integration/test_mitmdump_filters.py` runs `analyze` on a capture with a host `apixnotexcom` and with bodies (mitmdump only with `--options` and `-r`), and `tests/unit/test_investigator_cli.py` covers `export`; a live capture with `save_stream_filter` was not run; left as they were: `--method` is put into `~m` unescaped, `Found N matching request(s)` counts output lines, not flows, and `--pattern` filters line by line, so with `--body` it drops header and body lines that do not match (now described in `.claude/skills/api-investigator/SKILL.md`); `docs/api/investigator.md` and the skill describe the rule
- 2026-12-02: Drop the unused session volume of the Docker `mcp-server` and list `FORM_NOT_FOUND` in `LoginError` (Issue #395): the `mcp-server` service in `docker-compose.yml` mounted `note-mcp-data:/app/data` "for the session", but it sets no `USE_FILE_SESSION`, `NOTE_MCP_DATA_DIR`, `APP_DATA_DIR` or `INVESTIGATOR_MODE` and runs `python -m note_mcp` without `--investigator`, so `SessionManager` uses the keyring and nothing writes to `/app/data` (`docker-entrypoint.sh` only fixes its permissions) (read from the code and files, Docker not run); the mount and the `note-mcp-data` declaration, used nowhere else, are removed; the service keeps `volumes: []`, because without the key the YAML merge `<<: *base` would give it base's `./src` and `./tests` mounts (checked with `yaml.safe_load`: before, the service's volumes were `['note-mcp-data:/app/data']`, now `[]`); a volume already created stays until `docker volume rm note-mcp_note-mcp-data`, which `docs/guide/browser.md` now says, and its file-session example declares the volume it mounts; the Dockerfile comment on `/app/data` names only `investigator-data`; whether the keyring works inside the `mcp-server` container (the image installs `gnome-keyring`) is not checked; `LoginError`'s docstring (`models.py`) listed `RECAPTCHA_DETECTED`, `TWO_FACTOR_REQUIRED`, `INVALID_CREDENTIALS` and `LOGIN_TIMEOUT`, while `auth/browser.py` also raises `FORM_NOT_FOUND` (the only `LoginError` codes raised in `src`, by grep); it now lists all five, as `docs/guide/authentication.md` does
- 2026-12-02: Say why the login goes on without an XSRF token (Issue #397): `login_with_browser` (`auth/browser.py`) looped over the browser's cookies and read `XSRF-TOKEN` with `cookie.get("name")`/`cookie.get("value")`, with no word on why a missing token is accepted; it now reads the token from the cookies returned by `extract_session_cookies` (checked with `in`, `None` when absent; ruff SIM401 rejects the conditional expression and asks for the default `.get` that `no-default-get` forbids), and a comment gives the reason: on the dev account (2026-12-02) a real login left no `XSRF-TOKEN` cookie and the 165 e2e tests passed with a session without it, while requiring it (#349) made every login fail and was reverted (#392); the cookie's name is the constant `XSRF_COOKIE`, listed in `OPTIONAL_COOKIES`; the behaviour is unchanged (no token: `get_current_user` gets `xsrf_token=None` and sends no header; a token: it is passed), already pinned by `TestLoginXsrfToken` and `TestGetCurrentUserXsrfHeader` in `tests/unit/test_auth_browser.py`, so no test was added and none went red; the ast-grep rule `no-default-get` matches only `.get` with two arguments, so it did not catch the one-argument `cookie.get(...)`; `NoteAPIClient._build_headers` (`api/client.py`) still reads `self.session.cookies.get("XSRF-TOKEN")`, which this change leaves as it was; no login or e2e was run
- 2026-12-02: Revert the XSRF token requirement of #349 (Issue #392): after #349 every `note_login` failed; on the dev account (2026-12-02) the browser login completed and the tool ended with `ログイン後のブラウザに XSRF-TOKEN の cookie がありません`, so a real login leaves no `XSRF-TOKEN` cookie in the browser, which answers what the #349 entry below left unchecked; the dev session saved by a login before #349 has only `_note_session_v5` and `note_gql_auth_token` (names checked, not values), and the 165 e2e tests, including creating, updating and deleting drafts, pass with it, where `NoteAPIClient._build_headers` sends no `X-XSRF-TOKEN`; `login_with_browser` (`auth/browser.py`) again reads the token from the browser's cookies and goes on with `None` when there is none, and `get_current_user` takes `xsrf_token: str | None = None` and sends the header only when the token is truthy, as before #349; `XSRF_COOKIE` and `XSRF_TOKEN_MISSING` are removed; `docs/guide/authentication.md`, `note_login` in `docs/api/reference.md` and `LoginError`'s docstring are back to their text before #349; `tests/unit/test_auth_browser.py` checks that a login without the cookie succeeds and calls `get_current_user` with `xsrf_token=None`, and that `get_current_user` sends no header without a token; the integration tests' cookies are back to those before #349 (no `XSRF-TOKEN`); no login was run
- 2026-12-02: Give mitmdump filter options it knows (Issue #301): `ProxyManager.start` (`investigator/core.py`) passed `--set filter=~d <domain>` and the CLI's `analyze` (`investigator/cli.py`) `--set flow_filter=...`; mitmdump 12.3.1 has neither option, and `mitmdump` sets `--set` options with `defer=True`, which keeps unknown names aside and drops them without an error (`optmanager.py`), so the capture saved every domain and `analyze` showed every flow (checked by reading a capture file written with `mitmproxy.test.tflow` with `mitmdump -n -r`); the capture now sets `save_stream_filter` (the filter of the `-w` file, `addons/save.py`) and `analyze` sets `dumper_filter` (the flows it prints, `addons/dumper.py`); `analyze` joined `~d` and `~m` with a bare `&`, which mitmproxy reads as the host regex `<domain>&`, so with both given nothing would match; they are now joined with ` & `; `analyze` ignored mitmdump's exit code and printed `No matching requests found.` when an invalid filter made it exit 1, and now prints the exit code and stderr and exits 1; that `save_stream_filter` limits a live capture is read from the source, not run (no `-w` capture was made); `tests/integration/test_mitmdump_filters.py` checks every `--set` name against `mitmdump --options` and runs `analyze` on a capture file the test writes (mitmdump only with `--options` and `-r`); `tests/unit/test_investigator_cli.py` and `tests/unit/test_capture_session.py` pin the command lines; `docs/api/investigator.md` and `.claude/skills/api-investigator/SKILL.md` describe the filters
- 2026-12-02: Tell that a draft may exist when its creation fails after sending (Issue #340): `create_draft` (`api/articles.py`) sent `POST /v1/text_notes` through `_execute_post` without a try, so (read from the code, not run) a timeout while waiting for the response escaped as a raw `httpx2` exception, which `handle_api_error` does not catch, and a 2xx response that broke `CreateNote` was reported without its key, while note.com may have created the draft; `_create_note` now sends it and raises `httpx2` errors other than those raised before the request leaves the client (`_NOT_SENT_ERRORS`: `ConnectError`, `ConnectTimeout`, `PoolTimeout`, `UnsupportedProtocol`, `ProxyError`, `LocalProtocolError`, read from httpx2's exception classes) as `NoteAPIError(API_ERROR)` with `details["draft_may_exist"]` and `cause_type`, pointing to `note_list_articles(status='draft')` with the title; a response that breaks the contract is raised with its raw `data.key` through `with_article_key` when that is a non-empty string (read with `in`/`isinstance`, no default `.get`), or with `draft_may_exist` otherwise; the errors raised before sending, HTTP error statuses, a non-JSON body and a 2xx note.com error body are raised as before (the hub's ruling: a received answer is not a lost transfer; whether 5xx and the 2xx error body should also say the draft may exist is left to the human); `with_draft_may_exist` and `with_article_key` share `_api_error_with_note` (`models.py`); `_execute_post`, whose only caller this was, is removed with its tests; no draft is deleted or searched for; whether note.com creates a draft when the request times out is not recorded, and the contract-breaking responses in the unit tests are made from `create_note.json`, not recorded; `docs/api/reference.md` describes this under `note_create_draft`, `note_publish_article` and `note_create_from_file`
- 2026-12-01: Require the XSRF token when logging in (Issue #349): `login_with_browser` (`auth/browser.py`) read `XSRF-TOKEN` from the browser's cookies with `cookie.get("value")` and, when the cookie was missing or empty, went on with `xsrf_token = None` and called `get_current_user` without the `X-XSRF-TOKEN` header, saving a session without the token (read from the code, not run); it now raises `LoginError(code="XSRF_TOKEN_MISSING")` before `get_current_user` when the cookies extracted by `extract_session_cookies` have no `XSRF-TOKEN` or an empty one, so `note_login` saves nothing and the browser is closed as for any failed login; the cookie's name is the constant `XSRF_COOKIE`, still extracted as an optional cookie by `extract_session_cookies` (whose `ValueError` for `_note_session_v5` is unchanged); `get_current_user` takes `xsrf_token: str` without a default and always sends the header; whether note.com requires `X-XSRF-TOKEN` is not recorded, and whether the browser has the cookie after a real login was not checked (no login was run); `Session` has no `xsrf_token` field (the token is `cookies["XSRF-TOKEN"]`), and `NoteAPIClient._build_headers` still sends mutating requests without the header when a loaded session has no `XSRF-TOKEN`, which this change leaves as it was; `docs/guide/authentication.md` and `note_login` in `docs/api/reference.md` describe the error; checked with unit and integration tests that patch the browser page's cookies and `get_current_user`
- 2026-12-01: Choose the session file's directory without `/app/data` (Issue #354): `_get_default_data_dir` (`auth/file_session.py`) picked `NOTE_MCP_DATA_DIR`, then `/app/data` when it existed and was writable, then `~/.note-mcp`, so (read from the code, not run) a writable `/app/data` on a host outside Docker received the session; the `/app/data` branch is removed, so the directory is `NOTE_MCP_DATA_DIR`, or `~/.note-mcp` (the location `docs/guide/authentication.md` documents) when it is unset or empty, as before; the investigator service in `docker-compose.yml`, the only service with `USE_FILE_SESSION=1`, relied on that branch and now sets `NOTE_MCP_DATA_DIR=/app/data`, so the session stays on the `investigator-data` volume (Docker not run); `docker-entrypoint.sh` and the Dockerfile keep `/app/data` as the volume mount point; the `mcp-server` service mounts `note-mcp-data:/app/data` for the session but sets no `USE_FILE_SESSION`, and is left unchanged; `tests/unit/test_file_session.py` checks that a writable `/app/data` (patched, not touched) is not chosen and that an empty `NOTE_MCP_DATA_DIR` means `~/.note-mcp`; `docs/guide/authentication.md`, `browser.md`, `docs/development/contributing.md`, `troubleshooting.md` and `architecture.md` describe this
- 2026-12-01: Match the e2e sections of `docs/development/testing.md` to the tests (Issue #382): the table of `tests/e2e/test_create_from_file.py` listed 6 of its 12 tests, and no section described `tests/e2e/test_embed_api.py` (16 tests) (read from the files with `grep -c "async def test_"` and the test bodies); the table now lists all 12 with their class and what each asserts (most check only the string the tool returns; 4 also open the preview), and a new section `embed-api-tests` lists the 16 embed tests by class with the body they create and the attributes they check in the HTML note.com stores (`get_article_html`; only `TestEmbedPreviewRendering` opens the preview), the supported services with no e2e (GitHub Gist, GitHub Repository, Zenn.dev, Qiita, Google Slides, SpeakerDeck) and how to run them; the lifecycle step "verify" no longer says every test checks the preview page; e2e was not run (docs only)
- 2026-12-01: Drop the unused `note_id` of `upload_body_image` and `note_upload_body_image` (Issue #384): `upload_body_image` (`api/images.py`) took `note_id` but sent it nowhere (the presigned POST sends only `filename`, and the S3 POST only the presigned fields and the file); it now takes `(session, file_path)`, and `insert_image_via_api` and `note_create_from_file` no longer pass the article's ID (`insert_image_via_api` still uses it to save the body); the tool `note_upload_body_image` has only `file_path`, so a client that still passes `note_id` gets a tool error, because fastmcp rejects unknown arguments (`unexpected_keyword_argument`, checked with a small FastMCP tool, not with this tool); note-writing does not call `upload_body_image` (grep); `upload_eyecatch_image` keeps its `note_id`, which it sends; `tests/contract/test_mcp_tools.py` pins the schema, `docs/api/reference.md` and `docs/guide/images.md` drop the parameter and the article ID from the example
- 2026-12-01: Check that the lifecycle draft is listed (Issue #383): `test_article_lifecycle` (`tests/e2e/test_mcp_tools.py`) asserted `test_title in list_result or "E2E-TEST" in list_result`, so any other e2e draft on page 1 made it pass even when the created draft was not listed; it now asserts `test_title in list_result` only, and deletes the draft in `finally`, so a failed check leaves no draft on the dev account; `note_list_articles(status="draft")` reads page 1 only, so the test assumes the new draft is on page 1; note.com's order of the draft list is not recorded (the one recorded list with two drafts, `note_list.json`, is newest first by id, `createdAt` and `noteDraft.updatedAt`, which does not show the rule)
- 2026-12-01: Read an image for upload in one place (Issue #308): `_upload_image_internal` and `upload_body_image` (`api/images.py`) each read the file and chose its Content-Type with `CONTENT_TYPE_MAP.get(suffix, "application/octet-stream")`; `ALLOWED_EXTENSIONS` and `CONTENT_TYPE_MAP` listed the same extensions, so (read from the code) the default was never reached, but an extension added to `ALLOWED_EXTENSIONS` alone would have been sent as `application/octet-stream`; `CONTENT_TYPE_MAP` is now the only list: `validate_image_file` checks it and `ALLOWED_EXTENSIONS` is `set(CONTENT_TYPE_MAP)` (the error message is unchanged); `_read_image_file` validates, reads and looks up the Content-Type with `CONTENT_TYPE_MAP[...]`, without a default; `_upload_image_internal`, called only by `upload_eyecatch_image` with `ImageType.EYECATCH`, is folded into it with its `image_type` argument; both uploads now read the file before any request (`resolve_numeric_id`, presigned POST), so an unreadable file fails without contacting note.com, and `size_bytes` is the number of bytes sent; the public functions keep their arguments and return values; checked with unit tests that patch `NoteAPIClient` and `httpx2.AsyncClient`
- 2026-12-01: Title every e2e draft from one prefix (Issue #317): e2e titled drafts both `[E2E-TEST-{seconds}]` (`draft_article`, `test_cleanup_helpers.py`, the lifecycle test) and `[E2E-TEST] <label>` (`test_embed_api.py`, 16 titles, and the Markdown files of `test_create_from_file.py`, 8 titles), so counting the drafts left on the dev account by `[E2E-TEST-` missed the second form (2 such drafts were found on 2026-12-01); no code counts or deletes drafts by title (each test deletes its own draft by key, and no e2e calls `delete_all_drafts`), so no other draft becomes a deletion target; every title is now built by `e2e_title(label)` (`tests/e2e/helpers/titles.py`, which holds `E2E_TEST_PREFIX`, moved from `tests/e2e/conftest.py`) as `[E2E-TEST-{unix seconds}] {label}`, and an empty label raises `ValueError`; `draft_article` is titled `... Draft Fixture`; the `test_create_from_file.py` fixtures write the title into the front matter or H1 and return it with the path (`MarkdownFile`), and the tests check that title in the result; the ast-grep rule `rules/no-literal-e2e-title.yml` forbids strings containing `[E2E-TEST` in `tests/e2e/` outside `titles.py`; `tests/unit/test_e2e_titles.py` pins the format; `docs/development/testing.md` and `contributing.md` describe this
- 2026-12-01: Match the MCP tool test section of `docs/development/testing.md` to the tests (Issue #377): it said the e2e tests check the behaviour of all 17 MCP tools and listed them, but no e2e test calls `note_login`, `note_get_preview_html`, `note_publish_article` or `note_delete_all_drafts`, and `note_create_from_file` is called only by `tests/e2e/test_create_from_file.py`, not by `tests/e2e/test_mcp_tools.py` (read from the files with grep and the test bodies); the list of 17 is removed, the class table fixed in #305 (now labelled `mcp-tool-test-classes`) is the one that maps classes to tools, and a table lists the five tools `test_mcp_tools.py` does not call with what is known of each: `note_create_from_file` points to its own section, `note_login` needs a browser login, `get_preview_html` behind `note_get_preview_html` is called by the `preview_html` fixture and `tests/e2e/test_markdown_conversion.py`, and for `note_publish_article` and `note_delete_all_drafts` only what calling them does (publishes an article, deletes every draft of the account with `confirm=true`), since no code or doc states why they are left out
- 2026-12-01: Block Playwright in the tests outside e2e (Issue #305): `block_external_access` (`tests/isolation.py`) blocked only httpx2's `send` and the keyring, so (read from the code, not run) a unit or integration test calling `note_login` or `login_with_browser` without a patch would start Chromium through `BrowserManager` and open note.com's login page without failing; it now replaces `PlaywrightContextManager.__aenter__` (`playwright.async_api._context_manager`) and the sync `__enter__` with the blocking function, which raises `RuntimeError` (message now `... real network, keyring or browser ...`) before Playwright starts its driver, whatever name a module imported (`note_mcp.browser.manager` binds `async_playwright` at import, `CaptureSession.start` imports it when called); tests that patch `async_playwright` or `BrowserManager` never reach it; if playwright moves the class, `monkeypatch.setattr` fails every test instead of leaving a gap; `tests/unit/test_isolation.py` checks the replacement and, with the block in place, that `async_playwright()`, `sync_playwright()`, `BrowserManager.get_page` and `CaptureSession.start` (proxy patched) raise, so no browser, driver or mitmdump is started; the `tests/integration/sigterm_server.py` child gets the same block; `docs/development/testing.md` describes the block, lists the classes of `tests/e2e/test_mcp_tools.py` instead of the nonexistent `TestImageOperations`/`TestPreviewOperations` and an order the tests do not need, says e2e does not run in CI (no `workflow_dispatch`, no Secrets), and replaces the section on the native HTML validation tests, removed in 3b46842, with a pointer to `specs/001-e2e-native-html-validation/`
- 2026-12-01: Report a bulk deletion stopped by a failure other than `NoteAPIError` (Issue #374): `delete_all_drafts` (`api/deletion.py`) caught only `NoteAPIError` for each draft, so (read from the code, not run) a timeout or other `httpx2` error left the loop and `note_delete_all_drafts` reported neither the drafts deleted so far nor those left; such a failure now stops the deletion (whether that draft was deleted is unknown, and the next requests are likely to fail the same way) and is raised as `NoteAPIError(API_ERROR)` from the original exception, built by `_interrupted_error`; `handle_api_error` shows only the message, so the message names the cause (`<type>: <message>`), the interrupted draft, the number not deleted (omitted when none), and lists the drafts deleted (title and key) and those that failed with `NoteAPIError` before; `details` has `cause_type`, `total_count`, `interrupted_article_key`, `deleted_article_keys`, `failed_articles` and `remaining_count`; a `NoteAPIError` for one draft is still collected and the deletion goes on; `asyncio.CancelledError` and `KeyboardInterrupt` are not caught; `with_article_key` is not used because it reports one created article; `docs/api/reference.md` shows the output; checked with unit tests that patch `NoteAPIClient`
- 2026-12-01: Read the draft list to its last page in `delete_all_drafts` (Issue #307): the list loop stopped on an empty page or silently after `DELETE_ALL_DRAFTS_MAX_PAGES` (100) pages and never read `isLastPage`, so with more pages the preview count and the deletion covered only part of the drafts while reporting them as all; `_list_all_drafts` (`api/deletion.py`) now ends at the page with `is_last_page` (no extra request for an empty page) and raises `NoteAPIError(API_ERROR)` before anything is deleted, in the preview and the deletion alike, when the last page is not reached within 100 pages (`details`: `max_pages`, `listed_count`) or a page is empty but not marked last (`details`: `page`, `listed_count`); the limit stays 100 to stop a list that never reports its last page; the comment's "1 page = ~10 articles" is removed because the number of drafts per page is not recorded (the recorded list responses fit on one page with `isLastPage: true`); a failed deletion of one draft still moves on and is reported at the end; a non-`NoteAPIError` exception during the deletion escaped without reporting the deleted drafts then (fixed by Issue #374); `docs/api/reference.md` describes the error; checked with unit tests that patch `NoteAPIClient`
- 2026-12-01: Start the server in `docs/index.md` as the other docs do (Issue #370): its MCP client example ran `uv run --from note-mcp note-mcp`, but `pyproject.toml` has no `[project.scripts]`, so no `note-mcp` command exists (read from the files, not run), and the package is not published on PyPI; the example now runs `uv run python -m note_mcp` with `cwd`, as `README.md` and `docs/quickstart.md` do, which goes through `main()` so the SIGTERM/SIGINT close of #363 and #369 applies, and points to the quickstart for each client's config file instead of naming `claude_desktop_config.json`; the install steps use `uv pip install git+https://github.com/drillan/note-mcp.git` and `playwright install chromium` as the quickstart does instead of `uv pip install note-mcp`/`pip install note-mcp`, and the PyPI link is removed
- 2026-12-01: Close the resources on SIGINT (Issue #369): a stdio server given SIGINT (Ctrl-C) did not exit until stdin was closed, and its close did not start, because asyncio's `Runner` handles SIGINT by cancelling the main task and the cancellation waits for the thread reading stdin (run with the close steps replaced by a marker write, no browser or mitmdump: right after the startup log it sometimes exited, since the reader was not yet in `readline`; after an `initialize` answer it never did); `_close_on_sigterm` (`__main__.py`) is renamed `_close_on_signal` and handles SIGTERM and SIGINT the same way, ending the process by the signal received (exit code 130 for SIGINT, 143 for SIGTERM); the receiver's exit is not trusted to reset the handler, because asyncio restores `signal.default_int_handler` for SIGINT, whose KeyboardInterrupt waits for the stdin thread again, so `SIG_DFL` is set explicitly; it is set again right before `signal.raise_signal`, because under `--http` uvicorn swaps in its own handlers during `serve()` and restores asyncio's no-op handler when `serve()` returns, so a close outlasting uvicorn's stop ended the process with exit code 0; this corrects the #363 entry below, whose exit code 143 did not hold under `--http` then (measured with a close that sleeps 1 s), and fixes it; under `--http` a second signal after `serve()` returns is ignored, so a hanging close needs SIGKILL; before this change `--http` exited by SIGINT (exit status -2, also on 33116ed, before #363) but cut the lifespan's close short, because uvicorn re-raised SIGINT into `Runner`'s handler, which cancelled the main task; `uv run` (uv 0.13.7) forwarded SIGINT to the server, both sent to uv alone and to the process group, and exited with 130; `tests/integration/test_main.py` covers SIGTERM and SIGINT over stdio and HTTP, waits for an `initialize` answer before signalling a stdio server, and adds a `slow` close mode to `tests/integration/sigterm_server.py`; `docs/guide/browser.md`, `docs/api/investigator.md` and `docs/development/architecture.md` describe this
- 2026-12-01: Close the resources on SIGTERM (Issue #363): the server ran in `mcp.run()` (`anyio.run`), whose `asyncio.Runner` handles only SIGINT, so SIGTERM ended the process with the default handler and the lifespan's close never ran (run with the close steps replaced by a marker write, no browser or mitmdump: stdio and `--http` both exited 143 without closing); under `--http`, uvicorn handles SIGTERM during `serve()` but re-raises it with the default handler afterwards, before fastmcp's lifespan ends; cancelling the server on SIGTERM would not work for stdio, because the cancellation waits for the thread reading stdin (stdio's SIGINT, which takes that path, did not exit until stdin was closed, Issue #369); `main()` (`__main__.py`) now runs `mcp.run_async` in its own `anyio.run` beside `_close_on_sigterm`, which on SIGTERM leaves its signal receiver (restoring the default handler, so a second SIGTERM ends the process even when a close step hangs), runs the lifespan's steps (`exit_close_steps`, renamed from `_exit_close_steps` in `server.py`) through `close_all`, logs a close failure with `logger.exception` and ends the process with `signal.raise_signal(SIGTERM)` (exit code 143); under `--http` the lifespan's close also runs, and the second call closes nothing because `BrowserManager.close` and `CaptureSessionManager.close` drop the references under a lock (pinned by a test); under `--http` a second SIGTERM may not end the process, because uvicorn restores the handler it found when `serve()` returns; no receiver on Windows (TerminateProcess cannot be caught), and `fastmcp run` does not go through `main()`; `tests/integration/test_main.py` starts `main()` in a child process (`tests/integration/sigterm_server.py`, which blocks the network and keyring through `block_external_access`, now shared with the `tests/isolation.py` fixture) with marker close steps and sends SIGTERM over stdio (stdin left open) and HTTP; `uv run` forwarded SIGTERM to the server (uv 0.13.7); `docs/guide/browser.md`, `docs/api/investigator.md` and `docs/development/architecture.md` describe this, and no longer say that Ctrl-C closes a stdio server
- 2026-12-01: Close after a failure through `utils/cleanup.py` (Issue #366): the pattern "try to close, and on failure add a note to the original exception and log it" was copied in four places; `close_browser_after_failure` and `_stop_after_failure` (`browser/manager.py`) and `CaptureSessionManager._close_after_failed_start` (`investigator/core.py`) are removed, and `login_with_browser`, `BrowserManager._async_cleanup` and `CaptureSessionManager.get_or_create` call `close_all` (login and `get_or_create` pass the original exception as `error`), as `CaptureSession.close` does since #364; `ProxyManager.start` is synchronous, so its stop after a failed start goes through the new `close_noting_failure` (one synchronous close step; `Exception` only, the original exception stays the one raised); the note texts are unchanged (`Closing the browser also failed: ...`, `Stopping Playwright also failed: ...`, `Closing the session after the failed start also failed: ...`, `Stopping mitmdump after the failed start also failed: ...`, pinned in full by the unit tests), while the log message is now `<description> failed` from the `note_mcp.utils.cleanup` logger (still `logger.exception`); `logger.exception` stays inside each `except` block so ruff's BLE001 sees the failure is not swallowed; `docs/api/investigator.md` says that later failures of `investigator_stop_capture` go to the first failure's `__notes__` and the log, not to the tool's message; checked with unit tests (no browser, mitmdump or investigator started)
- 2026-12-01: Close the capture session when the server stops (Issue #364): `CaptureSessionManager` had no shutdown path, and `ProxyManager.start` starts mitmdump with no `start_new_session` or parent-death signal, so (read from the code, not run) when the client closed stdio during a capture mitmdump kept running and held the port, and the next `investigator_start_capture` failed on the port check of #358 (the investigator's browser is expected to be closed by Playwright's driver when its stdin closes, read from the bundled driver, not run); the lifespan is renamed `close_resources_on_exit` (`server.py`) and closes the browser, then the capture session, whatever `INVESTIGATOR_MODE` says (`CaptureSessionManager.close` does nothing without a session); `close_all` (`utils/cleanup.py`) runs every close step even when one fails, raises the first failure with later ones in its `__notes__` and the log, or, given the exception the caller re-raises, attaches every failure to it; `CaptureSession.close` skipped `playwright.stop()` and the proxy stop when closing the browser failed, and the manager then forgot the session, so mitmdump could no longer be stopped; it now drops every reference first and closes through `close_all`; `close_browser_after_failure` is no longer used by the lifespan (login still uses it); the other copies of the close-and-note pattern are Issue #366; `docs/development/architecture.md` and `docs/api/investigator.md` describe this; checked with unit tests that patch `BrowserManager`, `CaptureSessionManager` and the Playwright and proxy objects (no mitmdump or browser started)
- 2026-12-01: Close the browser when the server stops (Issue #351): `BrowserManager` closed the browser from an atexit hook, but `mcp.run()` runs the server in `anyio.run`, which closes its loop and sets no current loop before atexit runs, so `asyncio.get_event_loop()` raised `There is no current event loop` (run on Python 3.13.18 with anyio, no browser) and `_sync_cleanup` called `asyncio.run(_async_cleanup())` on a new loop for Playwright objects bound to the closed one; that close is expected to fail (read from the code, not run) and `_safe_close_browser`/`_safe_stop_playwright` logged every failure at debug level, which no logger shows; the server now passes the lifespan `close_browser_on_exit` (`server.py`) to `FastMCP`, which awaits `BrowserManager.close()` on the server's loop when stdio closes, on Ctrl-C and when the HTTP server stops (not on SIGTERM, Issue #363); the atexit hook, `_sync_cleanup` and the `_safe_*` methods are removed; `close` drops every reference first, stops Playwright even when closing the browser fails, and raises the first failure with the second in its `__notes__`; `close_browser_after_failure` (`browser/manager.py`) closes the browser while an exception is in flight and attaches a close failure to that exception with `add_note` and `logger.exception`, used by the lifespan when the server stops with an exception and by `login_with_browser` when the login fails; after a successful login a close failure is raised and no session is returned, so `note_login` saves nothing; `docs/guide/browser.md`, `docs/development/architecture.md` (whose `BrowserManager` diagram listed a nonexistent `ensure_logged_in()`) and `note_login` in `docs/api/reference.md` describe this; checked with unit tests that patch Playwright and `BrowserManager` (no browser launched); the investigator's capture session has no shutdown path either (Issue #364)
- 2026-12-01: Wait for mitmdump by checking it, and keep no log file (Issue #358): `ProxyManager.start` wrote mitmdump's stderr to `/tmp/mitmproxy_debug.log` and waited a fixed `time.sleep(3.0)` before checking `poll()`, and `CaptureSession.start` then waited up to 5 s more in `_verify_proxy_ready`; mitmdump writes its log and flow output to stdout (`termlog`, `dumper`), which is DEVNULL, and its stderr gets only `Error logged during startup, exiting...` (`ErrorCheck`), option errors and tracebacks (read from mitmproxy 12's source, mitmdump not run), so the file never held why a start failed; stderr now goes to an unnamed `tempfile.TemporaryFile()` (no path left, not PIPE, which blocks when unread, Issue #15), read only when mitmdump exits while starting; `start` raises `RuntimeError` without starting mitmdump when the port already accepts connections (otherwise another process on the port would pass the check), then loops `poll()` → connect → deadline: an exit raises with the exit code and stderr, a connection returns, and no connection within `PROXY_START_TIMEOUT_SEC` (8.0, the old 3 + 5 s) stops mitmdump and raises; `PROXY_START_POLL_INTERVAL_SEC` (0.5) and `PROXY_CONNECT_TIMEOUT_SEC` (1.0) name the old literals, the deadline uses `time.monotonic()`, and `_verify_proxy_ready` is removed; a failed start stops mitmdump and closes the file, and when that stop fails too the start error is still raised, with the stop failure in its `__notes__` and in the log (as #355's `_close_after_failed_start`); `investigator_start_capture` returns these as `Error: Failed to start capture session: ...` (`docs/api/investigator.md`); checked with unit tests that patch `Popen`, the port check, `TemporaryFile` and `time`
- 2026-12-01: Check investigator with BLE/TRY/RET and stop swallowing its failures (Issue #360, #357): `pyproject.toml` no longer excludes `src/note_mcp/investigator/**` from ruff's BLE, TRY and RET (the exclusion only kept #280 out of investigator, spec FR-024), and investigator passes with no `# noqa`; `CaptureSession._restore_session` caught every exception (including `ImportError`) and started the capture logged out, so a keyring failure, a corrupted saved session (SESSION_CORRUPTED) or a failed `add_cookies` now propagates, `start` fails, and #355's path closes the proxy and browser; no saved session, an expired one or one without cookies still starts logged out; `get_traffic` returned `[]` when the capture file was missing, on a timeout and on any exception, and never saw a non-zero exit of `mitmdump -r` (no `check`); it now raises `RuntimeError` for a missing session or file (mitmdump opens its `-w` file when it starts, read from mitmproxy's `addons/save.py`, not run), a non-zero exit (with the exit code and stderr) and a timeout, and lets other exceptions (no `uv`) through, so `investigator_get_traffic`, `investigator_analyze` and `investigator_export` return `Error: <message>`; the tools no longer turn every exception into `Error: <type>: <message>`: anything they do not word propagates and fastmcp returns it as a tool error `Error calling tool '<name>': <message>` (checked by a unit test through `FastMCP.call_tool`), including a failed `investigator_stop_capture`; `except TimeoutError` in `investigator_navigate`/`click`/`type` caught the builtin, which Playwright's `TimeoutError` does not subclass, so the timeout messages now catch `playwright.async_api.TimeoutError`; `wait_for_close` suppressed every exception and now ends only on a Playwright error after the page is closed (`TargetClosedError` is not exported by `playwright.async_api`, so `page.is_closed()` is read); the CLI's automatic navigation keeps the browser open only for a Playwright error; `ProxyManager.start` closes its log file through `_close_log_handle` (the log path and the 3 s wait are Issue #358); `docs/api/investigator.md` shows the outputs of `investigator_get_traffic` and `investigator_analyze` as the code builds them (pinned by `tests/unit/test_capture_session.py` with mitmdump lines in the format the parser documents, not recorded from mitmdump) and describes the new errors
- 2026-12-01: Keep no capture session whose start or close failed (Issue #355): `CaptureSessionManager.get_or_create` assigned `_instance`, `_domain` and `_output_file` before awaiting `CaptureSession.start`, so (read from the code, not run) a failed start left the unstarted session, the next `investigator_start_capture` returned it and reported success, `get_status` said active, and the mitmdump process and browser started so far kept running with the port taken; the session is now assigned only after `start` succeeds, and when `start` raises (including `asyncio.CancelledError`) the session is closed with `CaptureSession.close` and the original exception is raised as is; when that close fails too, the original exception is still raised, with the close failure in its `__notes__` and in the log (not in the tool's message, which shows `str(e)`); `CaptureSessionManager.close` forgets the session even when its close raises and propagates the exception, so `investigator_stop_capture` returns its error and the next start creates a new session; checked with unit tests that patch `CaptureSession` (investigator not run); `docs/api/investigator.md` describes both failures; the swallowed failures in `_restore_session`/`get_traffic` are Issue #357 and the embedded log path and wait in `ProxyManager.start` are Issue #358
- 2026-12-01: Require `APP_DATA_DIR` for investigator captures (Issue #342): `CaptureSessionManager.get_or_create` saved captures under `Path(os.environ.get("APP_DATA_DIR", "/app/data"))`; it now raises `RuntimeError` when `APP_DATA_DIR` is unset or empty, before a `CaptureSession` is created, so `investigator_start_capture` returns `Error: Failed to start capture session: ...` and starts no proxy or browser; `docker-entrypoint.sh` assigned `APP_DATA_DIR="/app/data"` without exporting it, so (read from the files, Docker not run) Python never received it and used the default, and when the directory was not writable it exported `APP_DATA_DIR=/tmp`; the entrypoint now names the mount point `DATA_VOLUME_DIR`, no longer switches to `/tmp`, and logs `APP_DATA_DIR`; the investigator service in `docker-compose.yml` sets `APP_DATA_DIR=/app/data`; `docs/api/investigator.md` and `docs/development/contributing.md` no longer say `cd docker` (`docker-compose.yml` is at the repository root); `.env.example` drops `LOG_LEVEL`, which no code reads; the file session's default directory (`NOTE_MCP_DATA_DIR`, `/app/data`, `~/.note-mcp`) is Issue #354
- 2026-12-01: Remove the unused logging utilities (Issue #348): `utils/logging.py` (`setup_logging`, `get_logger`, `CookieMaskingFilter`) was only re-exported by `utils/__init__.py` and called from nowhere in src, tests or note-writing, so no cookie was ever masked by it; the module and its re-exports are removed, and logging stays configured only by the application entry (#344); `docs/development/architecture.md` drops `logging.py` from the `utils/` tree and lists `file_parser.py`
- 2026-12-01: Close the browser when logging in ends (Issue #343): `login_with_browser` closed the browser only before opening its headed page, so (read from the code, not run) the page, context and browser stayed open until the process exited, a failed login left its window open, and the next `note_show_preview` reused the headed login page whatever `NOTE_MCP_TEST_HEADLESS` said; the login now runs in `_login_in_new_browser` and `login_with_browser` closes the browser in `finally`, whether the login succeeds or fails, and the original exception is raised as is; the cookies the login put in the browser are dropped, which loses nothing because `show_preview` injects `session.cookies` each time; `docs/api/reference.md` and `docs/guide/browser.md` say the browser is closed after a failed login too
- 2026-12-01: Stop configuring logging in `login_with_browser` (Issue #344): every login called `logging.basicConfig(level=DEBUG, handlers=[FileHandler("/tmp/note_mcp_login.log"), StreamHandler()])`; neither the server entry nor fastmcp (which configures only the `fastmcp` logger and stops it from propagating) configures the root logger, so (read from the code, not run) the first `note_login` set the root to DEBUG for the rest of the process and every library's log, including httpcore2's response headers (`Set-Cookie`), went to the file and stderr; the call is removed and `auth/browser.py` uses a module logger like the other modules; no log file is written; the login log no longer contains the automatic login's username (an e-mail address) or URL queries and fragments (`_url_for_log`), while cookie names and the urlname stay; `investigator/core.py` logs through its module logger instead of `logging.warning`/`logging.info`, which call `basicConfig` on a root without handlers; the ast-grep rule `rules/no-root-logging.yml` forbids `logging.basicConfig` and the module-level `logging.debug`/`info`/`warning`/`error`/`exception`/`critical`/`log` in `src/`; `docs/development/troubleshooting.md` no longer mentions `LOG_LEVEL`, which no code reads
- 2026-12-01: Fail e2e instead of skipping it (Issue #306): `real_session` skipped every test when logging in failed, so e2e with no valid session ended with exit code 0 and `scripts/run_e2e_dev.sh` reported success; the session is now taken by `acquire_dev_session` (`tests/e2e/helpers/dev_account.py`), which raises `DevSessionError` for `LoginError`, `PlaywrightError` and `TimeoutError`, so each test using `real_session` errors (exit code 1); the message points to running `scripts/run_e2e_dev.sh` again without `NOTE_USERNAME`/`NOTE_PASSWORD` and logging in to the dev account in the browser, instead of calling `login_with_browser`, which saves nothing since #311; `preview_html` lets `NoteAPIError` through; the unused `env_credentials` fixture is removed; the ast-grep rule `rules/no-skip-in-e2e.yml` forbids `pytest.skip`, `pytest.importorskip`, `pytest.mark.skip` and `pytest.mark.skipif` in `tests/e2e/`
- 2026-12-01: Remove unused code and match the docs to the code (Issue #325): `create_article_response` and `create_article_list_response` (`tests/conftest.py`, response shapes note.com does not send) and `has_embed_url` with `_STANDALONE_URL_PATTERN` (`utils/markdown_to_html.py`, no caller in src) are removed; `insert_image_via_api` no longer returns `fallback_used` (always False since #131), so `note_insert_body_image` has no `（フォールバック使用）`; `docs/api/reference.md` shows the outputs of `note_create_from_file`, `note_list_articles`, `note_insert_body_image`, `note_get_preview_html`, `note_delete_draft` and `note_delete_all_drafts` as the code builds them, and lists `file_path` for `note_publish_article`; `docs/guide/browser.md` covers only login and preview (drafts and image insertion use no browser) and describes `NOTE_MCP_TEST_HEADLESS` (preview is headless unless it is `false`; login is always headed) instead of the nonexistent `NOTE_MCP_HEADLESS`, as do `docs/development/contributing.md` and `troubleshooting.md`; the README tool table lists `note_create_from_file`
- 2026-12-01: Report the draft key when `create_draft` fails after creating the draft (Issue #338): `create_draft` creates the draft with `POST /v1/text_notes` (title only) and then resolves embed keys and saves the body with `draft_save`; a failure in either step escaped as is (`httpx2` timeouts raw, `NoteAPIError` without the key), so `note_create_draft`, `note_create_from_file` and `note_publish_article` (new article) left an empty draft without reporting it; each step is now raised through `with_article_key` with the step, the key, and that the body may not be saved, pointing to `note_update_article` or `note_delete_draft` (not to publishing again); the draft is not deleted; `publish_article` and `note_create_from_file` call `create_draft` outside their own wrapping, so the error is not wrapped twice; a failure of `POST /v1/text_notes` itself (including a response without a valid key) still reports no key
- 2026-12-01: Report the draft key when `note_create_from_file` fails after creating the draft (Issue #316): a body image or eyecatch upload that failed with something other than `NoteAPIError` (`httpx2.ConnectTimeout` in the e2e of #311) escaped raw, and a failed save of the body with the image URLs was reported without the key, so the caller never learned that a draft was left; each of these steps is now raised as `NoteAPIError` with the key in the message and `details["article_key"]`, the failed step, and what the draft holds (local image paths, or the saved body for the eyecatch); the draft is not deleted; a `NoteAPIError` for one body image still moves on to the next image and is listed in the result; `with_article_key` moves from `api/publishing.py` to `models.py` and is shared with `publish_article` (#322); a failure inside `create_draft` after `POST /v1/text_notes` still leaves a draft without reporting its key
- 2026-12-01: Treat stock notation and embed URL lines as blocks (Issue #333): a stock notation (`^7203`, `$AAPL`) or embed URL line right after a list, paragraph or blockquote without a blank line joined the text before it as a continuation line, so no embed was made, and above `===`/`---` it became a heading; stock notation was replaced by a regex before markdown-it that protected only ```` ``` ```` fences, so `^7203` inside a `~~~` fence or an HTML block became a URL; the markdown-it block rule `_block_embed` now matches a line starting at column 0 that is a stock notation or a URL `get_embed_service` knows, ends the block before it like `_block_notation` (#330), and emits the URL-only paragraph that `_convert_standalone_embed_urls` embeds, so existing output is unchanged; the stock notation preprocessing and its code protection are removed; indented lines, lines with trailing spaces and URLs inside list items keep the old behaviour; the golden `markdown_to_html/embed_without_blank_line` pins the rule; this resolves the joining noted at the end of the #330 entry
- 2026-12-01: Treat `[TOC]` and alignment lines as blocks (Issue #330): `markdown_to_html` replaced `[TOC]` and `->text<-`/`->text`/`<-text` with internal markers (`§§TOC§§`, `§§ALIGN_...§§`) by line regexes before markdown-it and turned them into HTML only when a marker was a paragraph of its own, so a notation line right after a list, paragraph or blockquote without a blank line (a lazy continuation line), above `===`/`---`, or inside a `~~~` fence or an HTML block left the marker in the HTML; the markdown-it block rule `_block_notation` now matches the notation lines starting at column 0 of the source (the old scope: not in list items, after `>`, or indented) and ends the paragraph, list or blockquote before them, so no marker exists; code and HTML blocks keep the notations as text; only the first `[TOC]` is kept as before; the golden `markdown_to_html/text_align.html` records `style` after `name`/`id`, and `block_notation_without_blank_line` pins the new rule; whether note.com cares about the attribute order is checked by e2e; stock notation and embed URLs after a list without a blank line still join the item (Issue #333)
- 2026-12-01: End a list with a blank line (Issue #328): `html_to_markdown` put the block after a top-level list (an embed URL, a paragraph, an image, `[TOC]`, an aligned paragraph) on the line after the last item, so `markdown_to_html` read it as part of that item and saving the Markdown from `get_article` back dropped the embed; `_convert_all_lists` now ends each top-level list with a blank line; the golden case `html_to_markdown/list_then_embed` is the body note.com stored for an article published on the dev account (2026-12-01); adjacent bullet lists still merge into one when converted back (Issue #331)
- 2026-12-01: Publish a new article as a created draft (Issue #322): `note_publish_article` with `title` and `body` sent `POST /v3/notes`, which note.com answered with 404 and created nothing; `publish_article` now runs `create_draft` and publishes the draft through the existing-draft path (`_publish_draft`, `PUT /v1/text_notes/{id}`), so tags go with the publish request and embed keys are resolved; a draft with an embed whose key could not be resolved is not published; any failure after the draft is created is raised as `NoteAPIError` with the key in the message and `details["article_key"]` (a `NoteAPIError` keeps its code, others become API_ERROR with `details["cause_type"]`), saying the draft is left unpublished, or, when reading the article back after publishing fails, that it is published; `_normalize_tags` is removed; the `PUT /v1/text_notes/{id}` response is the article with no `result` field (recorded 2026-12-01, `tests/fixtures/note_responses/publish_text_note.json`), so `PublishUpdate` requires `key` and `status` and publishing raises API_ERROR when `status` is not `published` (the old `result is False` check never fired)
- 2026-12-01: Reject tags in the draft tools (Issue #324): note.com saves no tags sent with `POST /v1/text_notes` or `draft_save` (in either `hashtags` format) and still returns success, and a draft published without tags has none (recorded on the dev account); `note_create_draft` and `note_update_article` return INVALID_INPUT for non-empty `tags` before any request and point to `note_publish_article`'s `tags`; the library `create_draft`/`update_article` do not reject `ArticleInput.tags` (note-writing passes front matter tags to `update_article`) but no longer send them, and `update_article_raw_html` has no `tags`; `note_create_from_file` does not send the front matter tags and says they are set by `note_publish_article(article_id=..., file_path=...)`
- 2026-12-01: Read the tags from `hashtag_notes` (Issue #321): `GET /v3/notes/{key}` sends the tags in `hashtag_notes` (names with a leading `#`, removed in `Article.tags`), not `hashtags`, so `get_article` returned no tags; `NoteDetail.hashtag_notes` is required (recorded for drafts, published and deleted articles, `tests/fixtures/note_responses/note_detail_deleted.json`) and a nameless entry fails; `POST /v1/text_notes` and `GET /v2/note_list/contents` return no tags (`create_note_with_tags.json`, `note_list_with_tags.json`), so `CreateNote` and `NoteListItem` read none and `note_create_draft` prints no tags; whether the list sends tags for a published article is not recorded
- 2026-12-01: List the draft title (Issue #319): `NoteListItem.title()` takes `noteDraft.name` first through `_draft_title()`, the rule of `NoteDetail.draft_title()`, so `note_list_articles` and the `note_delete_all_drafts` preview show the title that `get_article` returns and `note_publish_article` publishes
- 2026-12-01: Read the draft edits (Issue #318): `NoteDetail.to_article()` takes `draft_title()` and `draft_body()`, so `get_article` and `note_insert_body_image` read what `note_update_article` saved to `note_draft` on a published article instead of the published title and body, and no longer discard it; right after publishing `note_draft` is null and the article's own values are used (recorded on the dev account, `tests/fixtures/note_responses/note_detail_published*.json`); `NoteDetail.title()` is removed; recorded responses are loaded with `tests.fixtures.load_note_response`
- 2026-12-01: Publish the draft title (Issue #261, reported by PR #265): `publish_article` sends `NoteDetail.draft_title()` (`note_draft.name` first, as `draft_body()`), so a published article with draft edits no longer goes live with the old title; an article without any title raises INVALID_INPUT before the PUT; `get_article` (`to_article()`) still returns the published title and body
- 2026-12-01: Save after the owner check (Issue #311): `login_with_browser` returns the session without saving it; `note_login` saves it through `server._session_manager`, and `real_session` saves it through `login_dev_session` (`tests/e2e/helpers/dev_account.py`) only after `require_dev_session` passes, so logging in with another account no longer overwrites the dev session file
- 2026-12-01: Dependency update (Issue #313): playwright 1.65, pytest 9.2, pytest-asyncio 1.5, sphinx 9; every direct dependency's lower bound in `pyproject.toml` matches the locked version; the Docker base image follows the playwright version because it uses the browsers baked into that image; `asyncio_default_fixture_loop_scope = "fixture-scope"` keeps the loop scope that pytest-asyncio warns about; types-beautifulsoup4 and sphinxcontrib-mermaid are removed (bs4 ships its own types, docs have no diagrams)
- 2026-12-01: e2e opt-in (Issue #304): `tests/e2e` is deselected unless pytest gets `--run-e2e`, which `scripts/run_e2e_dev.sh` passes; the `dev_user` fixture in `tests/e2e/conftest.py` stops e2e (exit 2) outside the dev account's file session
- 2026-12-01: Dependency update (Issue #300): fastmcp 4, httpx2 (replaces httpx), markdown-it-py 4, mypy 2; every test outside `tests/e2e/` runs under `tests/isolation.py`, and `tests/unit/test_isolation.py` fails for a test file placed where no conftest imports it
- 2026-11-30: Resilient architecture (Issue #280, #281-#286): note.com responses are validated by models in `api/responses.py`; each endpoint is called from one place (`api/note_ids.py`, `listing.py`, `deletion.py`, `publishing.py`); all session tools use `require_session`/`handle_api_error`; conversion rules are pinned by `tests/golden/`; ruff BLE/TRY/RET and the ast-grep rule `rules/no-default-get.yml` run in CI; `scripts/run_e2e_dev.sh` runs e2e on the dev account
- 2026-01-13: Removed Playwright-based editor helpers (Issue #131), content operations now API-only
- 2026-01-13: Added Issue Workflow section with branch naming conventions
- 2025-12-31: Added Available Skills section with api-investigator導線
- 2025-12-20: Updated CLAUDE.md based on Constitution v1.0.0
