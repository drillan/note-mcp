# 開発ガイド

note-mcpへのコントリビューション方法を説明します。

## 開発環境のセットアップ

### 前提条件

- Python 3.13以上
- uv（パッケージマネージャー）

### セットアップ手順

```bash
# リポジトリのクローン
git clone https://github.com/drillan/note-mcp.git
cd note-mcp

# 依存関係のインストール
uv sync --all-groups

# Playwrightブラウザのインストール
uv run playwright install chromium
```

## コード品質

### Linter・フォーマッター

ruffを使用してコードスタイルを統一しています。

```bash
# Lintチェック
uv run ruff check .

# 自動修正
uv run ruff check --fix .

# フォーマット
uv run ruff format .
```

### 型チェック

mypyで型チェックを行います。

```bash
uv run mypy .
```

### ast-grep の検査

ruff で表せない規則を `rules/` に置き、ast-grep で検査します。今は、note.com の応答を読むモジュール（`src/note_mcp/api/`、`src/note_mcp/auth/browser.py`、`src/note_mcp/models.py`）で、既定値付きの `.get(キー, 既定値)` を禁じています（`rules/no-default-get.yml`）。応答は `api/responses.py` のモデルで検証してから読みます。また、`tests/e2e/` で skip（`pytest.skip`・`pytest.importorskip`・`pytest.mark.skip`・`pytest.mark.skipif`）を禁じています（`rules/no-skip-in-e2e.yml`）。e2e の失敗は skip ではなくエラーにします。`tests/e2e/` では、`[E2E-TEST` を含む文字列も禁じています（`rules/no-literal-e2e-title.yml`）。e2e の下書きの題は `tests/e2e/helpers/titles.py` の `e2e_title` だけで作り、前置きで e2e の下書きをすべて見分けられるようにします。さらに、`src/` で `logging.basicConfig` と、`logging.warning` などのモジュール関数の呼び出しを禁じています（`rules/no-root-logging.yml`）。どちらもプロセス全体のルートロガーを変えるためで、ログはモジュールの `logging.getLogger(__name__)` に出します。

```bash
# 規則の検査
uv run ast-grep scan

# 規則そのもののテスト（rule-tests/）
uv run ast-grep test
```

ruff では `BLE`（広すぎる except）・`TRY`（例外の扱い）・`RET`（return の書き方）も有効にしています。`# noqa` で黙らせるときは、理由をコメントに書いてください。

### コミット前のチェック

すべてのコードはコミット前に以下のチェックを通過する必要があります：

```bash
uv run ruff check --fix . && uv run ruff format . && uv run mypy . && uv run ast-grep scan
```

## テスト

### テストの実行

```bash
# e2e 以外の全テストを実行（e2e は deselected になる）
uv run pytest

# 詳細出力
uv run pytest -v

# 特定のテストを実行
uv run pytest tests/unit/test_file.py::test_function -v
```

### テストのマーカー

特定のテストにはマーカーが付いています：

```bash
# 認証が必要なテストをスキップ
uv run pytest -m "not requires_auth"

# Dockerが必要なテストをスキップ
uv run pytest -m "not docker"
```

E2Eテストは `uv run pytest` では走りません。開発用アカウントで `scripts/run_e2e_dev.sh` から走らせます（詳細: [テスト](testing.md)）。

## Docker環境

Investigatorモードの開発にはDocker環境を使用します。

### 起動

リポジトリの直下（`docker-compose.yml` がある場所）で実行します。

```bash
docker compose up --build
```

### 環境変数

Docker環境用の環境変数：

| 変数 | 説明 |
|------|------|
| `INVESTIGATOR_MODE=1` | Investigatorモード有効化 |
| `APP_DATA_DIR=/app/data` | Investigator のキャプチャの保存先（未設定ならキャプチャの開始がエラーになる。investigator サービスは `docker-compose.yml` で設定済み） |
| `USE_FILE_SESSION=1` | ファイルベースセッション |
| `NOTE_MCP_DATA_DIR=/app/data` | セッションファイルの保存先（未設定か空なら `~/.note-mcp`。investigator サービスは `docker-compose.yml` で設定済み） |
| `NOTE_MCP_TEST_HEADLESS=false` | プレビュー表示でブラウザウィンドウを表示（未設定なら headless。ログインは常にウィンドウを表示） |

## プロジェクト構造

```
note-mcp/
├── src/note_mcp/      # ソースコード
├── tests/             # テストコード
├── docs/              # ドキュメント
├── docker/            # Docker設定
├── pyproject.toml     # プロジェクト設定
└── uv.lock            # 依存関係ロック
```

## コントリビューションの流れ

### 1. Issueの確認

- 既存のIssueを確認
- 新しいIssueがあれば作成

### 2. ブランチの作成

> 命名規則の詳細は `.claude/git-conventions.md` を参照してください。

```bash
git checkout -b feat/123-your-feature-name
```

### 3. 開発

- コードを変更
- テストを追加
- ドキュメントを更新

### 4. コミット

```bash
# 品質チェック
uv run ruff check --fix . && uv run ruff format . && uv run mypy . && uv run ast-grep scan

# テスト
uv run pytest

# コミット
git commit -m "feat: add your feature"
```

### 5. プルリクエスト

- プルリクエストを作成
- レビューを待つ
- 必要に応じて修正

## コミットメッセージ

Conventional Commits形式を使用します：

| プレフィックス | 用途 |
|--------------|------|
| `feat:` | 新機能 |
| `fix:` | バグ修正 |
| `docs:` | ドキュメント |
| `refactor:` | リファクタリング |
| `test:` | テスト |
| `chore:` | その他 |

例：
```
feat: add table of contents support
fix: handle session expiration
docs: update authentication guide
```

## コードスタイル

### 命名規則

| 種類 | 形式 | 例 |
|------|------|-----|
| クラス | PascalCase | `SessionManager` |
| 関数・変数 | snake_case | `get_article` |
| 定数 | UPPER_SNAKE_CASE | `MAX_FILE_SIZE` |

### 型アノテーション

すべての関数・メソッドに型アノテーションを付けます：

```python
def get_article(article_id: str) -> dict[str, Any]:
    ...
```

### Docstring

Google-style形式を使用します：

```python
def create_draft(title: str, body: str) -> str:
    """下書き記事を作成します。

    Args:
        title: 記事のタイトル
        body: 記事の本文（Markdown形式）

    Returns:
        作成された記事のID

    Raises:
        NoteAPIError: API呼び出しに失敗した場合
    """
    ...
```

## ドキュメント

### ドキュメントのビルド

```bash
cd docs
make html
```

ビルドされたドキュメントは`docs/_build/html/`に出力されます。

### ドキュメント構造

```
docs/
├── index.md           # トップページ
├── quickstart.md      # クイックスタート
├── guide/             # ガイド
├── api/               # APIリファレンス
├── features/          # 機能詳細
└── development/       # 開発者向け
```
