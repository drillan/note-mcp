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

ruff で表せない規則を `rules/` に置き、ast-grep で検査します。今は、note.com の応答を読むモジュール（`src/note_mcp/api/`、`src/note_mcp/auth/browser.py`、`src/note_mcp/models.py`）で、既定値付きの `.get(キー, 既定値)` を禁じています（`rules/no-default-get.yml`）。応答は `api/responses.py` のモデルで検証してから読みます。また、`tests/e2e/` で skip（`pytest.skip`・`pytest.importorskip`・`pytest.mark.skip`・`pytest.mark.skipif`）を禁じています（`rules/no-skip-in-e2e.yml`）。e2e の失敗は skip ではなくエラーにします。`tests/e2e/` では、`[E2E-TEST` を含む文字列も禁じています（`rules/no-literal-e2e-title.yml`）。e2e の下書きの題は `tests/e2e/helpers/titles.py` の `e2e_title` だけで作り、プレフィックスで e2e の下書きをすべて見分けられるようにします。さらに、`src/` で `logging.basicConfig` と、`logging.warning` などのモジュール関数の呼び出しを禁じています（`rules/no-root-logging.yml`）。どちらもプロセス全体のルートロガーを変えるためで、ログはモジュールの `logging.getLogger(__name__)` に出します。

```bash
# 規則の検査
uv run ast-grep scan

# 規則そのもののテスト（rule-tests/）
uv run ast-grep test
```

ruff では `BLE`（広すぎる except）・`TRY`（例外の扱い）・`RET`（return の書き方）も有効にしています。`# noqa` で抑制するときは、理由をコメントに書いてください。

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
```

E2Eテストは `uv run pytest` では走りません。開発用アカウントで `scripts/run_e2e_dev.sh` から走らせます（詳細: [テスト](testing.md)）。

## Investigatorモード

Investigatorモードは手元の PC で直接動かします。起動の手順は[Investigatorツールリファレンス](../api/investigator.md)の「手元で動かす」を参照してください。

### 環境変数

| 変数 | 説明 |
|------|------|
| `INVESTIGATOR_MODE=1` | Investigatorモード有効化 |
| `APP_DATA_DIR` | Investigator のキャプチャの保存先（未設定ならキャプチャの開始がエラーになる） |
| `USE_FILE_SESSION=1` | ファイルベースセッション（Investigatorモードでは必須） |
| `NOTE_MCP_DATA_DIR` | セッションファイルの保存先。開発用のデータディレクトリを指す（Investigatorモードでは空にできない。それ以外で未設定か空なら `~/.note-mcp`） |
| `NOTE_MCP_INVESTIGATOR_NO_SANDBOX=1` | Investigator のブラウザを Chromium のサンドボックスなしで起動（サンドボックスが使えない環境でだけ設定） |
| `NOTE_MCP_TEST_HEADLESS=false` | プレビュー表示でブラウザウィンドウを表示（未設定なら headless。ログインは常にウィンドウを表示） |

## プロジェクト構造

```
note-mcp/
├── src/note_mcp/      # ソースコード
├── tests/             # テストコード
├── docs/              # ドキュメント
├── scripts/           # 開発用スクリプト（scripts/run_e2e_dev.sh、scripts/merge-pr.sh など）
├── CHANGELOG.md       # 利用者に影響する変更の履歴
├── pyproject.toml     # プロジェクト設定（バージョンもここだけに書く）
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
- 利用者に影響する変更なら `CHANGELOG.md` に 1 行追加（[バージョンと変更履歴](#version-and-changelog)）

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

### 6. マージ（メンテナー）

```bash
scripts/merge-pr.sh <PR番号>
```

CI の完了を待ち、成功したら squash マージします。その後、手元の `main` を更新し、PR の worktree とブランチ（手元とリモート）を削除します。次のときはマージせずに止まります。

- CI が失敗したか、PR にチェックがない
- PR が下書き、フォークからの PR、`main` 以外へのマージのどれか
- PR の head が、手元のブランチか、スクリプトが最初に読んだコミットと違う
- メインのチェックアウトか PR の worktree に、未コミットの変更がある
- メインのチェックアウトのブランチが `main` でない

git の管理外のファイル（`.gitignore` に当たるもの）は、worktree と一緒に消えます。マージの後の片付けに失敗すると、そこで止まり、0 以外の終了コードで終わります。

## Claude Code での開発

issue の着手からマージまでの手順は `CLAUDE.md` の「Issue Workflow」にあります。手順が使うコマンドとスキルは次のとおりです。

| 名前 | 提供元 |
|------|--------|
| `/start-issue`、`/merge-pr`、`issue-reporter`、`refactor-scan` | このリポジトリの `.claude/skills/` |
| `/ship`、`/code-review` | Claude Code の標準機能 |
| `superpowers:` で始まるスキル | プラグイン [superpowers](https://github.com/obra/superpowers) |

superpowers は、Claude Code の公式マーケットプレイスから導入します。

```bash
claude plugin install superpowers@claude-plugins-official
```

`/ship` は PR を作り、レビューの指摘や CI の失敗に対応し続けますが、マージはしません。重複コードを調べる `refactor-scan` には `similarity-py`（`cargo install similarity-py`）も必要です。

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

(version-and-changelog)=
## バージョンと変更履歴

### バージョンを書く場所

バージョンは `pyproject.toml` の `version` だけに書きます。`note_mcp.__version__` はインストール済みパッケージの情報から読み、MCP の `initialize` の応答（`serverInfo.version`）も同じ値を返します。

開発用のインストールでは、`pyproject.toml` の値を変えても、`uv sync` を実行するまで `__version__` は古い値のままです。値を変えたら `uv sync` を実行し、更新された `uv.lock` も一緒にコミットしてください。値の一致は `tests/integration/test_version.py` で確認しています。

### バージョンの上げ方

1.0 までは、前のリリースからの変更に応じて次のように上げます。

| 変更の内容 | 上げる数字 | 例 |
|-----------|-----------|-----|
| 互換性のない変更か、機能の追加を含む | 2 つ目 | `0.2.0` → `0.3.0` |
| 修正だけ | 3 つ目 | `0.2.0` → `0.2.1` |

リリースの前に、`.claude/skills/visual-check/SKILL.md` の手順で、開発用アカウントの下書きのプレビューを目視します。

### CHANGELOG の書き方

利用者に影響する PR では、同じ PR で `CHANGELOG.md` の「未リリース」の節に 1 行足します。「未リリース」の節がなければ、次のバージョンの番号で `## [0.3.0] - 未リリース` のように作ります。テストや内部の整理だけの変更は書きません。

| 分類 | 書く変更 |
|------|---------|
| 互換性のない変更 | ツールの引数と出力、CLI の引数、環境変数、公開関数の引数と戻り値など、利用者が使い方を直す必要が出るかもしれない変更 |
| 追加 | 新しい機能 |
| 変更 | 既存の機能の、使い方を直さなくてよい変更 |
| 修正 | 不具合の修正 |
| セキュリティ | 認証情報や通信の保護に関わる変更 |
| 削除 | なくした機能 |

- 日本語で、1 項目を 1〜2 文で書く
- 利用者から見た変化を書き、必要なら対処も添える
- 末尾に issue の番号を `(#464)` の形で付ける
- リリース前に取り消した変更は、項目ごと消す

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
uv run make -C docs html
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
