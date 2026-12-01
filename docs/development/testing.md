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

`tests/e2e/` 以外のテストは、`tests/isolation.py` の遮断の下で走ります。httpx2 で通信しようとしたり、キーリングを読み書きしようとしたりすると、`RuntimeError` で失敗します。セッションファイルについては、`NOTE_MCP_DATA_DIR` を一時ディレクトリに向け、`USE_FILE_SESSION` を外して、開発者のセッションファイルを読まないようにしています（例外は出しません）。テストファイルは遮断のあるディレクトリ（各ディレクトリの `conftest.py` が `tests/isolation.py` を import している）に置きます。`tests/` の直下や新しいディレクトリに置くと、`tests/unit/test_isolation.py` が失敗します。

`tests/e2e/` のテストは、pytest に `--run-e2e` を付けたときだけ走ります。付けなければ、`uv run pytest` でも、`uv run pytest tests/e2e/test_mcp_tools.py` のようにパスを指定しても、deselected になります。`--run-e2e` は `scripts/run_e2e_dev.sh` が付けるので、e2e はこのスクリプトから走らせます（[開発用アカウントでの実行](#開発用アカウントでの実行)）。`tests/e2e/helpers/` の単体テスト（`test_retry.py`・`test_html_validator.py`・`test_image_utils.py`）と `tests/e2e/test_headless_config.py` も `tests/e2e/` の下にあるので、素の `uv run pytest` では走りません。

## テストの実行

### 基本的な実行

```bash
# e2e 以外のすべてのテストを実行（e2e は deselected になる）
uv run pytest

# 詳細出力で実行
uv run pytest -v

# 特定のテストを実行
uv run pytest tests/unit/test_markdown.py::test_heading -v
```

### マーカーによるフィルタリング

```bash
# 認証が必要なテストをスキップ
uv run pytest -m "not requires_auth"

# Dockerが必要なテストをスキップ
uv run pytest -m "not docker"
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

#### 1. 環境変数の設定

プロジェクトルートに`.env`ファイルを作成し、認証情報を設定します：

```bash
# .env
NOTE_USERNAME=your_username
NOTE_PASSWORD=your_password
```

> **重要**: `.env`ファイルはgitにコミットしないでください。`.gitignore`で除外されています。

#### 2. dotenvxの使用（推奨）

[dotenvx](https://dotenvx.com/)を使用すると、環境変数を暗号化して安全に管理できます：

```bash
# dotenvxのインストール
npm install -g @dotenvx/dotenvx

# .envを暗号化
dotenvx encrypt

# テスト実行時に復号化
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> dotenvx run -- scripts/run_e2e_dev.sh <開発用のデータディレクトリ> -v
```

### 自動ログイン動作

E2Eテストの`real_session`フィクスチャは以下の優先順位でセッションを取得します：

1. **保存済みセッション**: 有効期限内のセッションがあれば使用
2. **自動ログイン**: 環境変数（`NOTE_USERNAME`, `NOTE_PASSWORD`）があれば自動ログイン
3. **手動ログイン**: どちらもない場合は手動ログイン待機（300秒タイムアウト）

2 と 3 でログインしたセッションは、持ち主が `NOTE_MCP_E2E_DEV_USER` のアカウントのときだけ保存します。別のアカウントでログインした場合は、保存せずに終了コード 2 で止まり、保存済みのセッションは書き換わりません。

CI/CD環境では環境変数を設定することで、完全自動でE2Eテストを実行できます。

#### ログインに失敗したときの動作

2 と 3 のログインが失敗すると（自動ログイン中の reCAPTCHA・2FA などの `LoginError`、ブラウザの `PlaywrightError`、タイムアウト）、`real_session` は `DevSessionError` を送出します。`real_session` を使うテストはどれもエラーになり、pytest と `scripts/run_e2e_dev.sh` は終了コード 1 で終わります。ログインを試すのは 1 回だけです（session スコープの fixture のため）。

```
DevSessionError: 開発用アカウント（<ユーザー名>）のセッションを取れませんでした: RECAPTCHA_DETECTED: reCAPTCHAが検出されました。…
```

この場合は、`NOTE_USERNAME` と `NOTE_PASSWORD` を外して `scripts/run_e2e_dev.sh` を走らせ直し、開いたブラウザで開発用アカウントにログインしてください（300 秒以内）。持ち主を確かめてから、データディレクトリにセッションを保存します。`login_with_browser` を直接呼んでもセッションは保存されません。`LoginError` のエラーコードは[認証ガイド](../guide/authentication.md#loginerror-exception)にあります。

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

スクリプトを通さずに走らせた場合にも、本番のアカウントに届かないよう、次の守りがあります。

- `--run-e2e` を付けずに走らせると、e2e は deselected になる
- `--run-e2e` を付けて `tests/e2e/` 以外のテストも同じ実行に含めると、pytest は使い方の誤り（終了コード 4）で止まる。ほかのテストの conftest が import する `tests/isolation.py` が、`USE_FILE_SESSION` と `NOTE_MCP_DATA_DIR` を書き換えるため
- `tests/e2e/conftest.py` の fixture `dev_user` が、最初のテストの前に `USE_FILE_SESSION=1` と `NOTE_MCP_E2E_DEV_USER` を求め、保存済みのセッションの持ち主を比べる。ブラウザでログインした場合は、ログイン後のセッションも比べる。条件を満たさなければ、終了コード 2 で全体を止める

これらの守りはどれも conftest.py にあります。pytest に `--noconftest` を付けると conftest.py が読まれず、守りはすべて外れます。`--run-e2e` が無くても e2e が集められ、保存済みのセッションの持ち主も確かめません。

### テスト記事のライフサイクル

E2Eテストは以下のパターンで記事を管理します：

1. **作成**: テスト開始時に`[E2E-TEST-{timestamp}]`プレフィックス付きで下書き作成
2. **検証**: プレビューページのHTML要素でMarkdown変換を検証
3. **削除**: テスト終了後に自動クリーンアップ（ベストエフォート）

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
| 目次 | `[TOC]` | 目次HTMLとして変換される |
| 引用 | `> text` | `<blockquote>`要素として変換される |
| 箇条書き | `- text` | `<ul><li>`要素として変換される |
| 番号付き | `1. text` | `<ol><li>`要素として変換される |

### ネイティブHTML検証テスト

通常のMarkdown変換テストに加えて、ネイティブHTML検証テストを提供しています。

#### 背景：トートロジー問題

従来のE2Eテストには「トートロジー」問題がありました：

- `update_article()` が内部で `markdown_to_html()` を使用してHTMLを生成
- 生成されたHTMLがそのままプレビューページに表示される
- つまり「自己生成HTMLを自己検証している」状態

これではnote.comプラットフォームが実際に生成するHTMLを検証できません。

#### ネイティブ検証アプローチ

ネイティブHTML検証テストは、この問題を解決します：

1. **エディタに直接入力**: キーボード操作でMarkdown記法をエディタに入力
2. **ProseMirror変換**: スペースをトリガーにProseMirrorがMarkdownを変換
3. **保存とプレビュー**: 変換結果を保存し、プレビューページを開く
4. **ネイティブHTML検証**: note.comが生成したHTMLを検証

これにより、実際のユーザー体験を反映したテストが可能になります。

#### テストケース一覧

| テストケース | 優先度 | 入力 | 期待結果 |
|-------------|--------|------|----------|
| H2見出し | P1 | `## text` + スペース | `<h2>text</h2>` |
| H3見出し | P1 | `### text` + スペース | `<h3>text</h3>` |
| 打消し線 | P1 | `~~text~~` + スペース | `<s>text</s>` |
| 太字 | P1 | `**text**` + スペース | `<strong>text</strong>` |
| コードブロック | P2 | ` ``` ` | `<pre><code>` |
| 中央揃え | P2 | `->text<-` | `text-align: center` |
| 右揃え | P2 | `->text` | `text-align: right` |
| 目次 | P2 | `[TOC]` | 目次HTML |
| 引用 | P2 | `> text` | `<blockquote>` |
| 箇条書き | P2 | `- text` | `<ul><li>` |
| 番号付き | P2 | `1. text` | `<ol><li>` |

## ネットワークエラー時のリトライ

E2Eテストは外部サービス（note.com）に依存するため、一時的なネットワークエラーでテストが失敗することがあります。`with_retry`ヘルパー関数を使用することで、一時的なエラーから自動的に回復できます。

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
- 3回目の試行: 失敗 → 例外を発生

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

### いつ使うべきか

**使うべき場面**：
- API呼び出し（`create_draft`, `update_article`など）
- ブラウザでの画像アップロード
- プレビューページの取得

**使わなくてよい場面**：
- ローカルファイル操作
- Markdown変換（純粋な変換処理）
- テストのセットアップ/クリーンアップ

### ログ出力

リトライが発生すると、ログに記録されます：

```
WARNING - Attempt 1 failed: TimeoutError. Retrying in 1.0s...
WARNING - Attempt 2 failed: TimeoutError. Retrying in 2.0s...
```

これにより、CI/CDログでフレイキーテストの原因を追跡できます。

## MCPツールテスト

MCPツールテストは、note-mcpが提供する17個のMCPツールの動作を検証するE2Eテストです。

### 対象ツール

| カテゴリ | ツール | 説明 |
|----------|--------|------|
| 認証フロー | `note_login` | ブラウザでnote.comにログイン |
| | `note_check_auth` | 認証状態を確認 |
| | `note_logout` | セッションをクリア |
| | `note_set_username` | ユーザー名を設定 |
| 記事CRUD | `note_create_draft` | 下書き記事を作成 |
| | `note_get_article` | 記事の内容を取得 |
| | `note_update_article` | 記事を更新 |
| | `note_publish_article` | 記事を公開 |
| | `note_list_articles` | 記事一覧を取得 |
| | `note_create_from_file` | ファイルから記事を作成 |
| | `note_delete_draft` | 下書きを削除 |
| | `note_delete_all_drafts` | 全下書きを削除 |
| 画像操作 | `note_upload_eyecatch` | アイキャッチ画像をアップロード |
| | `note_upload_body_image` | 本文用画像をアップロード |
| | `note_insert_body_image` | 画像を記事に挿入 |
| プレビュー | `note_show_preview` | 記事のプレビューを表示 |
| | `note_get_preview_html` | プレビューHTMLを取得 |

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

### テストの依存関係

MCPツールテストは以下の順序で実行する必要があります：

1. **認証フロー** (`TestAuthenticationFlow`)
   - 他のすべてのテストの前提条件
   - `note_login` → `note_check_auth` → `note_logout` の順で検証

2. **記事CRUD** (`TestArticleCRUD`)
   - 認証済み状態が必要
   - `note_create_draft` → `note_get_article` → `note_update_article` → `note_list_articles`

3. **画像操作** (`TestImageOperations`)
   - 認証済み状態と下書き記事が必要
   - テスト用画像ファイルが必要

4. **プレビュー** (`TestPreviewOperations`)
   - 認証済み状態と下書き記事が必要

### テストデータ

テストで使用するサンプルデータ：

```python
# tests/e2e/conftest.py で定義
test_image_path = Path(__file__).parent / "assets" / "test_image.png"  # 100x100 PNG画像
```

### 技術詳細

#### MCPツール関数の呼び出し

fastmcp 4 の`@mcp.tool()`デコレータは、元の関数をそのまま返します。テストではMCPツール関数を直接呼び出します：

```python
result = await note_check_auth()
```

登録されたツールの情報（スキーマなど）は、サーバーから取得します：

```python
tools = await mcp.list_tools()
```

詳細は`tests/e2e/test_mcp_tools.py`のdocstringを参照してください。

(file-based-article-tests)=

## ファイルベース記事作成テスト

`note_create_from_file` MCPツールの動作を検証するE2Eテストです。Markdownファイルから記事を作成し、プレビューページで実際の表示を確認します。

### テストファイル

| ファイル | 説明 |
|---------|------|
| `tests/e2e/test_create_from_file.py` | ファイルベース記事作成テスト |
| `tests/e2e/helpers/validation.py` | プレビュー検証ヘルパー |
| `tests/e2e/helpers/image_utils.py` | 画像検証ヘルパー |

### テストケース

| テストケース | 検証内容 |
|-------------|----------|
| `test_create_from_frontmatter_file` | YAMLフロントマター付きファイルから記事作成 |
| `test_create_from_h1_only_file` | H1のみのファイルからタイトル抽出して記事作成 |
| `test_create_from_toc_file` | [TOC]マーカー付きファイルから目次生成 |
| `test_create_from_math_file` | 数式付きファイルからKaTeXレンダリング検証 |
| `test_create_with_local_image_upload` | ローカル画像をアップロードしてプレビュー検証 |
| `test_create_from_toc_and_image_file` | TOC + 画像の組み合わせ検証 |

### プレビュー検証

`PreviewValidator`クラスを使用して、プレビューページのHTML要素を検証します：

```python
from tests.e2e.helpers import PreviewValidator, open_preview_for_article_key

# プレビューページを開く
preview_page = await open_preview_for_article_key(page, article_key)
validator = PreviewValidator(preview_page)

# TOC検証
toc_result = await validator.validate_toc()
assert toc_result.success, f"TOC validation failed: {toc_result.message}"

# 数式検証（KaTeXレンダリング）
math_result = await validator.validate_math()
assert math_result.success, f"Math validation failed: {math_result.message}"

# 特定の数式テキストを検証
inline_result = await validator.validate_math("E = mc")
assert inline_result.success, f"Inline math validation failed: {inline_result.message}"
```

### 数式検証（KaTeX）

note.comはKaTeXを使用して数式をレンダリングします。`validate_math()`メソッドは`.katex`クラス要素の存在を確認します：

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
- 環境変数が正しく設定されているか確認
- dotenvxを使用している場合は`dotenvx run --`を付けて実行

#### テスト記事が残る

**症状**:
- テスト後に`[E2E-TEST-...]`プレフィックスの下書きが残っている

**解決方法**:
- テストが中断された場合、手動でダッシュボードから削除
- 正常終了時は自動削除されるが、ネットワークエラー等でスキップされる場合がある

#### プレビュー検証の失敗

**症状**:
```
Expected element not found: h2#heading-text
```

**解決方法**:
- note.comのエディタ仕様変更の可能性
- プレビューURLをログで確認し、ブラウザで目視確認
- セレクタが最新のDOM構造と一致しているか確認

## Docker環境でのテスト

テスト用のサービス（`test`・`test-headed`・`test-vnc`・`test-x11`）は `uv run pytest -v` を走らせます。pytest に `--run-e2e` を付けないので、`tests/e2e/` のテストは選択から外れ（deselected）、E2Eテストは走りません。E2Eテストは[開発用アカウントでの実行](#開発用アカウントでの実行)のとおり、`scripts/run_e2e_dev.sh` から走らせます。

### Headlessモード

```bash
docker compose run --rm test
```

### Headedモード（Xvfb使用）

```bash
docker compose run --rm test-headed
```

### VNC経由での視覚確認

```bash
# VNC環境起動
docker compose up -d test-vnc

# VNCクライアントでアクセス
vncviewer localhost:5900
```

> **Note**: `test-vnc`サービスはVNCポート(5900)のみ公開しています。
> noVNC (http://localhost:6080) を使用する場合は`dev`サービスを利用してください。

詳細は[README.md](https://github.com/drillan/note-mcp#docker)を参照してください。

## カバレッジ

```bash
# カバレッジレポート生成
uv run pytest --cov=src/note_mcp --cov-report=html

# レポートを表示
open htmlcov/index.html
```

## CI環境

GitHub Actionsでは以下の構成でテストが実行されます：

- ユニットテスト（`tests/unit/`）・統合テスト（`tests/integration/`、`requires_auth` を除く）・契約テスト（`tests/contract/`）・ゴールデンテスト（`tests/golden/`）: main・`001-*` ブランチへの push と、main への pull request のたび
- 性能テスト（`tests/performance/`）: CI では走らない
- E2Eテスト: 手動トリガーまたはリリース前

> **Note**: E2EテストはCI環境で実行するには認証情報のSecrets設定が必要です。
