# テスト

note-mcpのテスト戦略と実行方法について説明します。

## テストの種類

| 種類 | 場所 | 説明 |
|------|------|------|
| ユニットテスト | `tests/unit/` | 個別モジュールの単体テスト |
| 統合テスト | `tests/integration/` | 複数モジュール間の結合テスト |
| E2Eテスト | `tests/e2e/` | 実環境でのエンドツーエンドテスト |
| ゴールデンテスト | `tests/golden/` | Markdown ↔ HTML 変換とローカル画像の検出の入力と出力の組（詳細: `tests/golden/cases/README.md`） |
| 契約テスト | `tests/contract/` | MCP ツールのスキーマと、外部から直接 import される Python のパス |
| 性能テスト | `tests/performance/` | モックを使った処理時間の測定 |

`tests/e2e/` 以外のテストは、`tests/isolation.py` の遮断の下で走ります。httpx2 で通信しようとしたり、キーリングを読み書きしようとしたり、Playwright を起動しようとしたり（`async_playwright()` の `start()` や `async with`）すると、`RuntimeError` で失敗します。ログインやプレビューのテストでは、`BrowserManager` か `async_playwright` を patch します。セッションファイルについては、`NOTE_MCP_DATA_DIR` を一時ディレクトリに向け、`USE_FILE_SESSION` を外して、開発者のセッションファイルを読まないようにしています（例外は出しません）。テストファイルは遮断のあるディレクトリ（各ディレクトリの `conftest.py` が `tests/isolation.py` を import している）に置きます。`tests/` の直下や新しいディレクトリに置くと、`tests/unit/test_isolation.py` が失敗します。

`tests/e2e/` のテストは、pytest に `--run-e2e` を付けたときだけ走ります。付けなければ、`uv run pytest` でも、`uv run pytest tests/e2e/test_mcp_tools.py` のようにパスを指定しても、deselected になります。`--run-e2e` は `scripts/run_e2e_dev.sh` が付けるので、e2e はこのスクリプトから走らせます（[開発用アカウントでの実行](#開発用アカウントでの実行)）。`tests/e2e/helpers/` の単体テスト（`test_retry.py`・`test_html_validator.py`・`test_image_utils.py`）と `tests/e2e/test_headless_config.py` も `tests/e2e/` の下にあるので、素の `uv run pytest` では走りません。

## テストの実行

### 基本的な実行

```bash
# e2e 以外のすべてのテストを実行（e2e は deselected になる）
uv run pytest

# 詳細出力で実行
uv run pytest -v

# 特定のテストを実行
uv run pytest tests/unit/test_toc_markdown.py::TestTocLineDetection::test_toc_at_start -v
```

### マーカーによるフィルタリング

```bash
# 認証が必要なテストをスキップ
uv run pytest -m "not requires_auth"
```

## ゴールデンテスト

変換の規則ごとに、入力と記録した出力の組を `tests/golden/cases/` に置いています。変換処理を整理するときは、出力が 1 つも変わらないことをこのテストで確認します。

```bash
uv run pytest tests/golden
# 入力だけを置いた新しいケースの、期待する出力を記録する（記録後に中身を確認する）
uv run python -m tests.golden.golden record markdown_to_html
```

記録した出力には、今の変換の欠陥（内容が欠けるもの）も含まれます。一覧は `tests/golden/cases/README.md` にあります。

## E2Eテスト

E2Eテストは実際のnote.com環境で記事操作とMarkdown変換を検証します。

### セットアップ

(dev-account-session)=

#### 開発用アカウントのセッションの作成

`scripts/run_e2e_dev.sh` は、開発用のデータディレクトリにセッションのファイル（`session.json`）が無いと、pytest を始めずに終了コード 2 で止まります。最初のセッションは、開発用の MCP サーバーの `note_login` で作ります。

1. 開発用のデータディレクトリを作る。場所は絶対パスで決める（`NOTE_MCP_DATA_DIR` の `~` は展開されない）。`session.json` は暗号化されない cookie を含むので、リポジトリの外に置き、自分だけが読めるようにする

   ```bash
   mkdir -p -m 700 <開発用のデータディレクトリ>
   ```

   `session.json` は保存時に 600 になるが、すでにあるディレクトリの権限は変わらない。既存のディレクトリを使うなら、`chmod 700` で自分だけが使えるようにする（権限が効くのは POSIX だけ。詳細は[認証](../guide/authentication.md)の「ファイルベースのセッション」）

2. MCP クライアントに、開発用のサーバーを普段のサーバーとは別の名前で登録する（Claude Code なら `.mcp.json`）。登録したら、クライアントを起動し直すか、サーバーに接続し直す

   ```json
   {
     "mcpServers": {
       "note-mcp-dev": {
         "command": "uv",
         "args": ["--directory", "<リポジトリのパス>", "run", "python", "-m", "note_mcp"],
         "env": {
           "USE_FILE_SESSION": "1",
           "NOTE_MCP_DATA_DIR": "<開発用のデータディレクトリ>"
         }
       }
     }
   }
   ```

   同じ 2 つの変数を設定した [Investigator モードのサーバー](../api/investigator.md)があれば、それを使ってもかまいません。

3. `note-mcp-dev` の `note_login` を呼び、開いたブラウザで開発用アカウントにログインする（300 秒以内）。**`USE_FILE_SESSION=1` の無い普段のサーバーで呼ぶと、キーリングのセッションが開発用アカウントのもので上書きされる**ので、サーバーの名前を確かめてから呼ぶ
4. `note-mcp-dev` の `note_check_auth` を呼び、`認証済みです。ユーザー名: <開発用アカウントのユーザー名>` が返ることと、データディレクトリに `session.json` ができたことを確かめる
5. e2e を走らせる。最初は、記事を作らずに note.com の記事一覧を読むテスト 2 件で確かめられる

   ```bash
   NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -k test_list_articles
   ```

**別のアカウントでログインした場合**: `note_login` は、ログインしたアカウントが開発用かを確かめずに保存します。手順 4 のユーザー名が違っていたら、ほかのツールを使わずに `note-mcp-dev` の `note_logout` で `session.json` を削除し、手順 3 からやり直します。

- `note_logout` を挟まずに `note_login` を呼ぶと、保存済みの cookie がブラウザに入り、別のアカウントのままログイン済みと判定されることがある
- `note_set_username` でユーザー名を合わせない。書き換わるのは保存された名前だけで、cookie は別のアカウントのまま残り、持ち主の確認が通ってしまう
- 削除せずに `scripts/run_e2e_dev.sh` を走らせても、ユーザー名が `NOTE_MCP_E2E_DEV_USER` と違うので終了コード 2 で止まる

**セッションが note.com 側で無効になった場合**も、`note_logout` のあとに手順 3 と 4 を行います。保存するセッションには有効期限が入らない（`expires_at` が `None`）ため、e2e は無効になったことを事前に検出できず、note.com へのリクエストが失敗して初めて分かります。`note_check_auth` は note.com に問い合わせるので、走らせる前に確認できます。

#### 自動ログインの認証情報（任意）

上の手順でセッションを作れば、`NOTE_USERNAME` と `NOTE_PASSWORD` は要りません。使うのは `real_session` の自動ログイン（[セッションの取得](#セッションの取得)）で、`note_login` は読みません。

設定する場合は、**開発用アカウントの認証情報に限ります**。持ち主の確認はログインのあとに行うため、本番アカウントのものを書くと、保存はされなくても、本番アカウントへのログインが実際に行われます。

```bash
# .env（開発用アカウントのものだけを書く）
NOTE_USERNAME=<開発用アカウントのログイン名>
NOTE_PASSWORD=<開発用アカウントのパスワード>
```

> **重要**: `.env`ファイルはgitにコミットしないでください。`.gitignore`で除外されています。

スクリプトもテストも `.env` を自分では読みません。次の dotenvx などで、環境変数として渡します。

#### dotenvxの使用

[dotenvx](https://dotenvx.com/)を使用すると、環境変数を暗号化して安全に管理できます：

```bash
# dotenvxのインストール
npm install -g @dotenvx/dotenvx

# .envを暗号化
dotenvx encrypt

# テスト実行時に復号化
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> dotenvx run -- scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v
```

### セッションの取得

E2Eテストの`real_session`フィクスチャは以下の優先順位でセッションを取得します：

1. **保存済みセッション**: 有効期限内のセッションがあれば使用
2. **自動ログイン**: 環境変数（`NOTE_USERNAME`, `NOTE_PASSWORD`）が両方あれば自動ログイン
3. **手動ログイン**: どちらかが無ければ手動ログイン待機（300秒タイムアウト）

2 と 3 でログインしたセッションは、持ち主が `NOTE_MCP_E2E_DEV_USER` のアカウントのときだけ保存します。別のアカウントでログインした場合は、保存せずに終了コード 2 で止まり、保存済みのセッションは書き換わりません。

`scripts/run_e2e_dev.sh` から走らせたときは、ふつう 1 で決まり、2 と 3 には進みません。スクリプトはセッションのファイルが無いと pytest の前に止まり、保存されたセッションは有効期限を持たず、期限切れと判定されないからです。

持ち主の確認は、次の 3 か所で行います。

| 場所 | 時点 | 違うとき |
|------|------|----------|
| `scripts/run_e2e_dev.sh` | pytest の前（保存済みのセッション） | 終了コード 2 |
| fixture `dev_user` | 最初の e2e テストの前（保存済みのセッション） | 終了コード 2 |
| `login_dev_session` | 2 と 3 のログインの後、保存の前 | 保存せずに終了コード 2 |

`NOTE_USERNAME` と `NOTE_PASSWORD` がどのアカウントのものかは、ログインの前には確かめません。

CI では e2e を走らせないので、`NOTE_USERNAME` と `NOTE_PASSWORD` も、セッションも CI に置きません（[CI環境](#ci環境)）。

#### ログインに失敗したときの動作

2 と 3 のログインが失敗すると（自動ログイン中の reCAPTCHA・2FA などの `LoginError`、ブラウザの `PlaywrightError`、タイムアウト）、`real_session` は `DevSessionError` を送出します。`real_session` を使うテストはどれもエラーになり、pytest と `scripts/run_e2e_dev.sh` は終了コード 1 で終わります。ログインを試すのは 1 回だけです（session スコープの fixture のため）。

```
DevSessionError: 開発用アカウント（<ユーザー名>）のセッションを取れませんでした: RECAPTCHA_DETECTED: reCAPTCHAが検出されました。…
```

この場合は、エラーメッセージの案内どおり、[開発用アカウントのセッションの作成](#dev-account-session)の手順でセッションを作り直してください（保存済みのセッションがあれば `note_logout` が先）。セッションのファイルが無いまま `scripts/run_e2e_dev.sh` を走らせ直しても、スクリプトはブラウザを開く前に終了コード 2 で止まります。`login_with_browser` を直接呼んでもセッションは保存されません。`LoginError` のエラーコードは[認証ガイド](../guide/authentication.md#loginerror-exception)にあります。

プレビュー HTML の取得（`preview_html` fixture）が `NoteAPIError` で失敗したときも、そのテストはエラーになります。

e2e では skip を使いません。skip は終了コードを 0 のままにするため、全件 skip でも `scripts/run_e2e_dev.sh` が成功で終わり、note.com の変化に気づけなくなるからです。`tests/e2e/` で `pytest.skip`・`pytest.importorskip`・`pytest.mark.skip`・`pytest.mark.skipif` を書くと、ast-grep の規則 `rules/no-skip-in-e2e.yml` が `uv run ast-grep scan` を失敗させます。

### E2Eテストの実行

e2e は `scripts/run_e2e_dev.sh` から走らせます（次の節）。データディレクトリの後ろに書いた引数は、そのまま pytest に渡ります。スクリプトは pytest に `tests/e2e` を必ず渡すので、パスを足しても絞り込めません。絞り込みは `-k` で行います。以下の例では、`NOTE_MCP_E2E_DEV_USER` を export 済みとします。

```bash
# すべてのE2Eテストを実行
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v

# 特定のファイルのテストを実行
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k test_markdown_conversion

# 失敗時に詳細情報を表示
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v --tb=short
```

`-k` で選ばれる項目は、収集だけをする `--collect-only` で事前に確認できます。収集ではテストも fixture も実行されないので、note.com には届きません。

```bash
uv run pytest tests/e2e --run-e2e --collect-only -q -k test_markdown_conversion
```

### 開発用アカウントでの実行

e2e は開発用アカウントで、開発者が手動で走らせます。いつ・どのくらいの頻度で走らせるかは、開発者が決めます（変換や API まわりを変えたとき、note.com の変化が疑われるときなど）。本番のセッション（キーリング）は CI にも、自動の実行にも置きません。

`scripts/run_e2e_dev.sh` は、開発用のデータディレクトリにあるファイルのセッションで e2e を走らせます。セッションのユーザーが `NOTE_MCP_E2E_DEV_USER` と違うとき、データディレクトリかユーザー名が指定されていないときは、走らせずに終了コード 2 で止まります。

```bash
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ>
```

出力は `<データディレクトリ>/e2e-logs/e2e-<日時>.log` にも残ります。終了コードは pytest のものです。e2e が 1 件も選ばれなかったときは、pytest の終了コード 5 が返ります。

スクリプトを通さずに走らせた場合にも、本番のアカウントに届かないよう、次の保護があります。

- `--run-e2e` を付けずに走らせると、e2e は deselected になる
- `--run-e2e` を付けて `tests/e2e/` 以外のテストも同じ実行に含めると、pytest は使い方の誤り（終了コード 4）で止まる。ほかのテストの conftest が import する `tests/isolation.py` が、`USE_FILE_SESSION` と `NOTE_MCP_DATA_DIR` を書き換えるため
- `tests/e2e/conftest.py` の fixture `dev_user` が、最初のテストの前に `USE_FILE_SESSION=1` と `NOTE_MCP_E2E_DEV_USER` を求め、保存済みのセッションの持ち主を照合する。ブラウザでログインした場合は、ログイン後のセッションも照合する。条件を満たさなければ、終了コード 2 で全体を止める

これらの保護はどれも conftest.py にあります。pytest に `--noconftest` を付けると conftest.py が読まれず、保護はすべて外れます。`--run-e2e` が無くても e2e が収集され、保存済みのセッションの持ち主も確認されません。

### テスト記事のライフサイクル

E2Eテストは以下のパターンで記事を管理します：

1. **作成**: テスト開始時に、タイトルが`[E2E-TEST-{timestamp}] <ラベル>`の下書きを作成
2. **検証**: ツールが返す文字列、note.com に保存された本文の HTML（`tests/e2e/helpers/article_helpers.py` の `get_article_html`）、プレビューの HTML のどれかで確かめる（どれを見るかはテストによって異なる）
3. **削除**: テスト終了後に自動クリーンアップ（ベストエフォート）

e2e が作る下書きのタイトルは、すべて `tests/e2e/helpers/titles.py` の `e2e_title(label)` で作ります（Markdown ファイルの front matter や H1 に書くタイトルも同じ）。そのため、タイトルが `[E2E-TEST-`（`E2E_TEST_PREFIX`）で始まる下書きが、e2e の作った下書きのすべてです。`tests/e2e/` で `[E2E-TEST` を含む文字列を直接書くと、ast-grep の規則 `rules/no-literal-e2e-title.yml` が `uv run ast-grep scan` を失敗させます。

### Markdown変換テスト

Markdown変換テストは以下の要素を検証します：

| 要素 | 入力例 | 検証内容 |
|------|--------|----------|
| 見出しH2 | `## 見出し` | `<h2>`要素として変換される |
| 見出しH3 | `### 見出し` | `<h3>`要素として変換される |
| 打消し線 | `~~text~~` | `<s>`要素として変換される |
| 太字 | `**text**` | `<strong>`要素として変換される |
| コードブロック | ` ```code``` ` | `<pre><code>`要素として変換される |
| 中央配置 | `->text<-` | `text-align: center`スタイルが適用される |
| 右配置 | `->text` | `text-align: right`スタイルが適用される |
| 目次 | `[TOC]` | プレビューの目次に、記事の見出しへのリンクが並ぶ |
| 引用 | `> text` | `<blockquote>`要素として変換される |
| 箇条書き | `- text` | `<ul><li>`要素として変換される |
| 番号付き | `1. text` | `<ol><li>`要素として変換される |
| 区切り線 | `---` | `<hr>`要素として変換される |
| リンク | `[text](URL)` | `<a href="URL">`要素として変換される |

### ネイティブHTML検証テスト

エディタに Markdown を入力して note.com 自身が作る HTML を検証するテスト（ネイティブHTML検証）は、commit 3b46842 で削除され、今はありません。仕様は `specs/001-e2e-native-html-validation/` に残っています。

## ネットワークエラー時のリトライ

E2Eテストは外部サービス（note.com）に依存するため、一時的なネットワークエラーでテストが失敗することがあります。`with_retry`ヘルパー関数を使用すると、一時的なエラーから自動的に回復できます。

### 基本的な使い方

```python
from tests.e2e.helpers import with_retry

# API呼び出しをリトライ対象にする
article = await with_retry(lambda: create_draft(session, input))

# タイムアウトエラーが発生しても最大3回まで自動リトライ
result = await with_retry(lambda: update_article(session, article_id, data))
```

### パラメータ

| パラメータ | 型 | デフォルト | 説明 |
|-----------|-----|-----------|------|
| `func` | `Callable[[], Awaitable[T]]` | (必須) | リトライ対象の非同期関数 |
| `max_attempts` | `int` | `3` | 最大試行回数 |
| `backoff_base` | `float` | `1.0` | バックオフ基準時間（秒） |
| `retryable_exceptions` | `tuple[type[Exception], ...]` | `RETRYABLE_EXCEPTIONS` | リトライ対象の例外 |

### 指数バックオフ

リトライ間隔は指数バックオフで増加します（`max_attempts=3`の場合、最大2回のリトライ）：

- 1回目の試行: 失敗 → 1秒待機してリトライ
- 2回目の試行: 失敗 → 2秒待機してリトライ
- 3回目の試行: 失敗 → 例外を送出

これにより、一時的な障害からの回復時間を確保しつつ、永続的な障害に対しては迅速に失敗します。

### リトライ対象の例外

以下の例外は一時的なネットワークエラーとしてリトライされます：

| 例外 | 説明 |
|------|------|
| `TimeoutError` | 一時的なタイムアウト |
| `asyncio.TimeoutError` | 非同期タイムアウト |
| `httpx2.TimeoutException` | HTTPタイムアウト |
| `httpx2.NetworkError` | ネットワーク接続エラー |
| `PlaywrightError`（タイムアウト系） | ブラウザ操作のタイムアウト |
| `NoteAPIError`（`rate_limited`） | note.com のリクエスト数の制限（HTTP 429） |
| `NoteAPIError`（HTTP 403 で、応答の本文に `Access denied` がある） | 一時的なアクセス拒否 |

### いつ使うべきか

**使うべき場面**：
- API呼び出し（`create_draft`, `update_article`など）
- 画像のアップロード
- プレビューページの取得

**使わなくてよい場面**：
- ローカルファイル操作
- Markdown変換（純粋な変換処理）
- テストのセットアップ/クリーンアップ

### ログ出力

リトライが発生すると、ログに記録されます：

```
Attempt 1/3 failed: TimeoutError: timed out. Retrying in 1.0s...
Attempt 2/3 failed: TimeoutError: timed out. Retrying in 2.0s...
```

これにより、実行のログでフレイキーテストの原因を追跡できます。

## MCPツールテスト

MCPツールテスト（`tests/e2e/test_mcp_tools.py`）は、MCP ツールの関数を直接呼び、開発用アカウントの note.com で動かす E2E テストです。どのクラスがどのツールを呼ぶかは[テストクラス](#mcp-tool-test-classes)の表にあります。

### 対象外のツール

note-mcp の 18 個の MCP ツールのうち、次のツールは `test_mcp_tools.py` では呼びません。

| ツール | e2e での扱い |
|---|---|
| `note_insert_attachment` | `tests/e2e/test_attachments.py` が呼ぶ（[添付テスト](#attachment-tests)） |
| `note_create_from_file` | `tests/e2e/test_create_from_file.py` が呼ぶ（[ファイルベース記事作成テスト](#file-based-article-tests)） |
| `note_login` | e2e では呼ばない。ブラウザでのログインが要る |
| `note_get_preview_html` | e2e では呼ばない。中で使う `get_preview_html`（`note_mcp.api.preview`）は fixture `preview_html` と `tests/e2e/test_markdown_conversion.py` が呼ぶ |
| `note_publish_article` | e2e では呼ばない。呼ぶと記事が公開される |
| `note_delete_all_drafts` | e2e では呼ばない。`confirm=true` で呼ぶと、アカウントのすべての下書きが削除される |

### MCPツールテストの実行

```bash
# すべてのMCPツールテストを実行
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k test_mcp_tools

# 認証フローテストのみ
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_mcp_tools and TestAuthenticationFlow'

# 記事CRUDテストのみ
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_mcp_tools and TestArticleCRUD'

# 画像操作とプレビューのテストのみ
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_mcp_tools and TestImageAndPreview'
```

(mcp-tool-test-classes)=

### テストクラス

`tests/e2e/test_mcp_tools.py` のテストは 3 つのクラスに分かれています。各テストは fixture でセッション（`real_session`）、下書き（`draft_article`）、テスト用画像（`test_image_path`）を受け取るので、実行の順序には依存しません。

| クラス | 対象のツール |
|---|---|
| `TestAuthenticationFlow` | `note_check_auth`・`note_set_username`・`note_logout`（`note_login` はブラウザでのログインが要るので含まない） |
| `TestArticleCRUD` | `note_list_articles`・`note_get_article`・`note_update_article`、`test_article_lifecycle` で `note_create_draft`・`note_delete_draft` |
| `TestImageAndPreview` | `note_upload_eyecatch`・`note_upload_body_image`・`note_insert_body_image`・`note_show_preview` |

### テストデータ

テストで使用するサンプルデータ：

```python
# tests/e2e/conftest.py で定義
@pytest.fixture
def test_image_path() -> Path:
    return _asset_path("test_image.png")  # 100x100 PNG画像
```

### 技術詳細

#### MCPツール関数の呼び出し

fastmcp 4 の`@mcp.tool()`デコレータは、元の関数をそのまま返します。テストではMCPツール関数を直接呼び出します：

```python
result = await note_check_auth()
```

失敗するとツールは `ToolError` を送出します。失敗を確かめるテストは、`tests/tool_error.py` の `tool_error` で文言を受け取ります（送出しなければテストが失敗します）：

```python
message = await tool_error(note_set_username("invalid@user!name"))
```

登録されたツールの情報（スキーマなど）は、サーバーから取得します：

```python
tools = await mcp.list_tools()
```

詳細は`tests/e2e/test_mcp_tools.py`のdocstringを参照してください。

(file-based-article-tests)=

## ファイルベース記事作成テスト

`note_create_from_file` MCP ツールを呼ぶ E2E テストです（13 件）。Markdown ファイルから下書きを作り、ツールが返す文字列を確かめます。目次・数式・画像を含む 4 件は、プレビューページの表示も確かめます。作った下書きは、各テストが記事キーで削除します。

### テストファイル

| ファイル | 説明 |
|---------|------|
| `tests/e2e/test_create_from_file.py` | ファイルベース記事作成テスト |
| `tests/e2e/helpers/validation.py` | プレビュー検証ヘルパー |
| `tests/e2e/helpers/image_utils.py` | 画像検証ヘルパー |

### テストケース

| クラス | テストケース | 検証内容 |
|---|---|---|
| `TestCreateFromFile` | `test_create_from_frontmatter_file` | YAML フロントマターの `title` をタイトルにして下書きを作る。返す文字列にタイトル・記事 ID・記事キーがある |
| | `test_create_from_h1_only_file` | H1 をタイトルにして下書きを作る。返す文字列にタイトルと記事 ID があり、note.com に保存された本文の HTML にタイトルが無く、残りの本文がある |
| | `test_create_from_toc_file` | `[TOC]` を含むファイル。プレビューの目次に 3 つの見出しが並ぶ |
| | `test_create_from_math_file` | `$${...}$$` の数式を含むファイル。プレビューに KaTeX の要素があり、`E = mc` を含む数式がある |
| | `test_create_with_local_image_upload` | ローカル画像 1 枚を `upload_images=True` でアップロード。返す文字列に `アップロードした画像: 1件` があり、プレビューに画像が 1 枚以上あって、`src` が `assets.st-note.com` を含む |
| | `test_create_with_linked_image` | リンクとキャプションの付いたローカル画像 1 枚を `upload_images=True` で。note.com に保存された本文の HTML が `figure > a > img` の形で、リンク先・キャプションと `assets.st-note.com` の `src` があり、`note_get_article` の Markdown に画像とリンク先が残る |
| | `test_create_without_image_upload` | 同じファイルを `upload_images=False` で。返す文字列に `アップロードした画像` が無い |
| | `test_create_from_toc_and_image_file` | `[TOC]` と画像 1 枚を含むファイル。目次と画像の両方を、上の 2 つのテストと同じように確かめる |
| | `test_create_with_eyecatch_image` | フロントマターの `eyecatch` にローカル画像。返す文字列に `アイキャッチ画像: アップロード完了` がある |
| `TestCreateFromFileErrors` | `test_file_not_found` | 存在しないパス。`ToolError` の文言が `ファイルが見つかりません: <パス>` と一致する |
| | `test_file_without_title` | フロントマターにも H1 にもタイトルが無いファイル。`ToolError` の文言が `ファイル解析エラー: タイトルが見つかりません: <パス>` と一致する |
| | `test_missing_local_image` | 存在しない画像を参照し、`upload_images=True` で。下書きは作られ、返す文字列に `画像アップロード失敗: 1件` と、その画像の `ファイルが見つかりません` がある |
| `TestCreateFromFileNotAuthenticated` | `test_not_authenticated` | セッションを消した状態で呼ぶ。`ToolError` の文言が `セッションが無効です。note_loginでログインしてください。` と一致する。終わると元のセッションを保存し直す |

### プレビュー検証

`PreviewValidator`クラスを使用して、プレビューページのHTML要素を検証します：

```python
from tests.e2e.helpers import PreviewValidator, open_preview_for_article_key

# プレビューページを開く
preview_page = await open_preview_for_article_key(page, article_key)
validator = PreviewValidator(preview_page)

# TOC検証（目次に並ぶはずの見出しを、記事に出る順に渡す）
toc_result = await validator.validate_toc(["Section 1", "Section 2", "Section 3"])
assert toc_result.success, f"TOC validation failed: {toc_result.message}"

# 数式検証（KaTeXレンダリング）
math_result = await validator.validate_math()
assert math_result.success, f"Math validation failed: {math_result.message}"

# 特定の数式テキストを検証
inline_result = await validator.validate_math("E = mc")
assert inline_result.success, f"Inline math validation failed: {inline_result.message}"
```

### 数式検証（KaTeX）

note.comはKaTeXを使用して数式をレンダリングします。`validate_math()`メソッドは`.katex`クラス要素（無ければ`nwc-formula`要素）の存在を確認します：

| パラメータ | 型 | デフォルト | 説明 |
|-----------|-----|-----------|------|
| `formula_text` | `str \| None` | `None` | 期待される数式テキスト（部分一致）|
| `timeout_ms` | `int` | `5000` | 要素出現待機のタイムアウト |

```python
# 数式要素の存在のみ確認
result = await validator.validate_math()

# 特定の数式テキストを含む要素を確認
result = await validator.validate_math("\\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}")
```

### 画像検証

`ImageValidator`クラスを使用して、プレビューページの画像表示を検証します：

```python
from tests.e2e.helpers import ImageValidator

image_validator = ImageValidator(preview_page)

# 画像の存在確認（期待する件数を指定）
result = await image_validator.validate_image_exists(expected_count=1)
assert result.success, f"Image validation failed: {result.message}"
```

### テストの実行

```bash
# すべてのファイルベース記事作成テストを実行
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k test_create_from_file

# 数式テストのみ
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_create_from_file and TestCreateFromFile and test_create_from_math_file'

# TOC + 画像の組み合わせテスト
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_create_from_file and TestCreateFromFile and test_create_from_toc_and_image_file'
```

### トラブルシューティング

#### 認証エラー

**症状**:
```
セッションが無効です
```

**解決方法**:
- [開発用アカウントのセッションの作成](#dev-account-session)の手順で、`note_logout` のあとに `note_login` でセッションを作り直す

#### テスト記事が残る

**症状**:
- テスト後に`[E2E-TEST-...]`プレフィックスの下書きが残っている

**解決方法**:
- テストが中断された場合、手動でダッシュボードから削除
- 正常終了時は自動削除されるが、ネットワークエラー等でスキップされる場合がある

#### プレビュー検証の失敗

**症状**:
```
No element found matching: <h2> containing '見出し'
```

**解決方法**:
- note.comのエディタ仕様変更の可能性
- プレビューURLをログで確認し、ブラウザで目視確認
- セレクタが最新のDOM構造と一致しているか確認

(embed-api-tests)=

## 埋め込みテスト

`tests/e2e/test_embed_api.py` は、埋め込みにする URL や株価記法を本文に入れて `note_create_draft` で下書きを作り、note.com に保存された本文の HTML（`tests/e2e/helpers/article_helpers.py` の `get_article_html`）に埋め込みの `figure` 要素の属性があるかを確かめる E2E テストです（18 件）。プレビューを開くのは `TestEmbedPreviewRendering` の 1 件だけです。作った下書きは、各テストが記事キーで削除します。

### テストケース

| クラス | テストケース | 本文に入れるもの | 検証内容 |
|---|---|---|---|
| `TestEmbedUrlApiConversion` | `test_youtube_embed_via_api` | 単独の行の YouTube の URL | `embedded-service="youtube"`・`data-src="<URL>"`・`embedded-content-key=` がある |
| | `test_twitter_embed_via_api` | twitter.com の投稿の URL | `embedded-service="twitter"`・`data-src` がある |
| | `test_x_embed_via_api` | x.com の投稿の URL | `embedded-service="twitter"`・`data-src` がある |
| | `test_note_embed_via_api` | note.com の記事の URL | `embedded-service="note"`・`data-src` がある |
| | `test_multiple_embeds_via_api` | YouTube と twitter.com の URL を別の行に | youtube と twitter の両方があり、`embedded-service="` が 2 つ以上ある |
| | `test_embed_in_paragraph_not_converted` | 文中の YouTube の URL | youtube の埋め込みが無く、URL が文字のまま残り、`href="<URL>"` が無い |
| | `test_embed_as_markdown_link_not_converted` | `[テキスト](<YouTube の URL>)` | youtube の埋め込みが無く、リンクのテキストが残る |
| `TestEmbedPreviewRendering` | `test_youtube_embed_renders_in_preview` | 単独の行の YouTube の URL | プレビューに `figure[embedded-service="youtube"]` が 10 秒以内に現れる（ブラウザを使う） |
| `TestMoneyEmbedApiConversion` | `test_money_companies_embed_via_api` | `https://money.note.com/companies/5243` | `embedded-service="oembed"`・`data-src`・`embedded-content-key=` がある |
| | `test_money_indices_embed_via_api` | `https://money.note.com/indices/NKY` | `embedded-service="oembed"`・`data-src` がある |
| | `test_money_investments_embed_via_api` | `https://money.note.com/investments/0331418A` | `embedded-service="oembed"`・`data-src` がある |
| `TestStockNotationEmbedApiConversion` | `test_jp_stock_notation_embed_via_api` | `^5243` | `embedded-service="oembed"`・`data-src="https://money.note.com/companies/5243"`・`embedded-content-key=` がある |
| | `test_us_stock_notation_embed_via_api` | `$GOOG` | `embedded-service="oembed"`・`data-src="https://money.note.com/us-companies/GOOG"` がある |
| | `test_mixed_stock_notations_embed_via_api` | 見出しの下に `^5243` と `$GOOG` | `embedded-service="oembed"` が 2 つ以上あり、両方の `data-src` がある |
| | `test_stock_notation_in_code_block_not_converted` | コードブロックの中の `^5243` と `$GOOG` | `embedded-service="oembed"` が無く、`^5243`・`$GOOG` が残る |
| `TestExternalArticleEmbedApiConversion` | `test_external_article_embed_via_api` | `https://www.python.org/` | 結果にキー取得の失敗が無く、`embedded-service="external-article"`・`data-src`・`embedded-content-key=` がある |
| `TestDedicatedServiceEmbedApiConversion` | `test_dedicated_service_embeds_via_api` | CodePen・Docswell・Vimeo・ニコニコ動画・SoundCloud・Spotify・Apple Podcasts・Bluesky の URL を 1 つずつ | 結果にキー取得の失敗が無く、各 URL の `figure` が 1 つずつあり、そのサービスの `embedded-service` と `embedded-content-key=` がある |
| `TestConnpassEmbedApiConversion` | `test_connpass_embed_via_api` | connpass のイベントの URL | `embedded-service="external-article"`・`data-src`・`embedded-content-key=` がある |

[埋め込み機能](../features/embed.md)の対応サービスのうち、GitHub Gist・GitHub Repository・Zenn.dev・Qiita・Google Slides・SpeakerDeck の e2e はありません。

### テストの実行

```bash
# すべての埋め込みテストを実行
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k test_embed_api

# 株価記法のテストのみ
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k 'test_embed_api and TestStockNotationEmbedApiConversion'
```

(attachment-tests)=

## 添付テスト

`tests/e2e/test_attachments.py` は、小さいテキストファイルを `note_insert_attachment` で下書きに添付し、`note_get_article` の Markdown を `note_update_article` で保存し直しても添付の `figure` とそのキーが残ることを確かめる E2E テストです（1 件）。作った下書きは記事キーで削除します。

1 回の実行で、ファイルのアップロードの回数を 1 回分使います。note.com のヘルプによると、無料会員がアップロードできるのは 1 日 10 回までです。e2e をすべて走らせたときも 1 回分使うので、同じ日に何度も走らせるときは、`-k 'not test_insert_attachment'` で外せます。

```bash
scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v -k test_insert_attachment
```

## カバレッジ

```bash
# カバレッジレポート生成（pytest-cov は依存に無いので、--with で一時的に加える）
uv run --with pytest-cov pytest --cov=src/note_mcp --cov-report=html

# レポートを表示
open htmlcov/index.html
```

## CI環境

GitHub Actionsでは以下の構成でテストが実行されます：

- ユニットテスト（`tests/unit/`）・統合テスト（`tests/integration/`、`requires_auth` を除く）・契約テスト（`tests/contract/`）・ゴールデンテスト（`tests/golden/`）: main・`001-*` ブランチへの push と、main への pull request のたび
- 性能テスト（`tests/performance/`）: CI では走らない
- E2Eテスト: CI では走らない。開発用アカウントで、開発者が `scripts/run_e2e_dev.sh` から走らせる（[開発用アカウントでの実行](#開発用アカウントでの実行)）
