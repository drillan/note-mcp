# クイックスタート

このガイドでは、note-mcpのインストールから最初の記事作成までを説明します。

## インストール

### パッケージのインストール

```bash
# GitHubからインストール
uv pip install git+https://github.com/drillan/note-mcp.git

# Playwrightブラウザのインストール
uv run playwright install chromium
```

### 開発用インストール

```bash
# リポジトリをクローン
git clone https://github.com/drillan/note-mcp.git
cd note-mcp

# 依存関係のインストール
uv sync

# Playwrightブラウザのインストール
uv run playwright install chromium
```

## 設定

MCPクライアントの設定ファイルに以下を追加します。`--directory` に渡すディレクトリはインストール方法によって異なります。絶対パスで指定してください。

### インストール方法別の設定

#### パッケージインストールの場合

`uv pip install git+...` でインストールした場合、`--directory` には **note-mcpを使用するプロジェクトのディレクトリ**（インストール先の `.venv` があるディレクトリ）を指定します：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/your-project", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

#### 開発用インストールの場合

`git clone` + `uv sync` でインストールした場合、`--directory` には **クローンしたリポジトリのディレクトリ** を指定します：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

### MCPクライアント別の設定ファイル

| クライアント | 設定ファイル |
|-------------|-------------|
| Claude Code | `~/.claude.json` または `.mcp.json` |
| Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) |
| | `%APPDATA%\Claude\claude_desktop_config.json` (Windows) |
| | `~/.config/Claude/claude_desktop_config.json` (Linux) |
| VS Code (Copilot) | `~/.copilot/mcp-config.json` または `.mcp.json` |
| VS Code (Cline) | Cline の画面から開く設定ファイル |
| Grok Build（旧 Cursor） | `~/.cursor/mcp.json` または `.cursor/mcp.json` |
| Devin Desktop（旧 Windsurf） | `~/.config/devin/mcp_config.json` または `.devin/mcp_config.json` |

### Claude Code

グローバル設定（`~/.claude.json`）またはプロジェクト設定（`.mcp.json`）に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

### Claude Desktop

設定の「Developer」にある「Edit Config」で `claude_desktop_config.json` を開き、追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

### VS Code (Copilot)

`~/.copilot/mcp-config.json`（環境変数 `COPILOT_HOME` を設定しているときは `$COPILOT_HOME/mcp-config.json`）またはワークスペース直下の `.mcp.json` に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"],
      "tools": ["*"]
    }
  }
}
```

`.vscode/mcp.json`（キーは `servers`）は、非推奨になった Local harness 用の形式です。詳細は [VS Code の公式文書](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)を参照してください。

### VS Code (Cline)

Cline の MCP Servers のアイコンから「Configure」タブの「Configure MCP Servers」を選び、開いた設定ファイルに追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

### Grok Build（旧 Cursor）

Cursor は 2026 年 11 月に Grok Build へ名前が変わりました。設定ファイルの場所には `.cursor` が残っています。`~/.cursor/mcp.json`（全体）または `.cursor/mcp.json`（プロジェクト）に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

### Devin Desktop（旧 Windsurf）

Windsurf は 2026 年 6 月に Devin Desktop へ名前が変わりました。`~/.config/devin/mcp_config.json`（ユーザー。Windows では `%APPDATA%\devin\mcp_config.json`）または `.devin/mcp_config.json`（プロジェクト）に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/note-mcp", "run", "python", "-m", "note_mcp"]
    }
  }
}
```

## 最初のログイン

note-mcpを使用するには、まずnote.comにログインする必要があります。

```
note.comにログインしてください
```

ブラウザが起動し、note.comのログインページが表示されます。手動でログインを完了すると、セッション情報がOSのセキュアストレージに保存されます。

認証状態は以下のコマンドで確認できます：

```
認証状態を確認してください
```

詳細は[認証ガイド](guide/authentication.md)を参照してください。

## 最初の記事を作成

ログイン後、以下のようにして記事を作成できます：

```
以下の内容でnote.comに下書きを作成してください:

タイトル: AIと記事を書く
本文:
# はじめに
AIアシスタントと一緒に記事を書いてみましょう。

## Markdownの活用
note-mcpはMarkdown形式をサポートしています。
- リスト
- **太字**
- ~~取り消し線~~

すべて自動的にnote.com形式に変換されます。
```

記事が作成されると、記事IDと記事キーが表示されます。

## 次のステップ

- [認証ガイド](guide/authentication.md) - 認証フローの詳細
- [記事操作ガイド](guide/articles.md) - 記事の作成・編集・公開
- [画像ガイド](guide/images.md) - 画像のアップロード
- [APIリファレンス](api/reference.md) - 全MCPツールの詳細
