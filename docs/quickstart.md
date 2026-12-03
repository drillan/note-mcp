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

この例は、多くのクライアントに共通です。設定ファイルの場所と、この例との違いは、下の「MCPクライアント別の設定ファイル」の表に示します。

### インストール方法別の設定

例の `/path/to/your-project` を、次のディレクトリに置き換えます。

| インストール方法 | `--directory` に指定するディレクトリ |
|-----------------|-------------------------------------|
| パッケージ（`uv pip install git+...`） | note-mcpを使用するプロジェクトのディレクトリ（インストール先の `.venv` があるディレクトリ） |
| 開発用（`git clone` + `uv sync`） | クローンしたリポジトリのディレクトリ |

### MCPクライアント別の設定ファイル

| クライアント | 設定ファイル | 共通の例との違い |
|-------------|-------------|-----------------|
| Claude Code | `~/.claude.json`（グローバル）または `.mcp.json`（プロジェクト） | なし |
| Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) | なし |
| | `%APPDATA%\Claude\claude_desktop_config.json` (Windows) | |
| | `~/.config/Claude/claude_desktop_config.json` (Linux) | |
| VS Code (Copilot) | `~/.copilot/mcp-config.json` または `.mcp.json` | `type` と `tools` を足す（下の例） |
| VS Code (Cline) | Cline の画面から開く設定ファイル | なし |
| Grok Build（旧 Cursor） | `~/.cursor/mcp.json`（全体）または `.cursor/mcp.json`（プロジェクト） | `"type": "stdio"` を足す |
| Devin Desktop（旧 Windsurf） | `~/.config/devin/mcp_config.json`（ユーザー。Windows では `%APPDATA%\devin\mcp_config.json`）または `.devin/mcp_config.json`（プロジェクト） | なし |
| Codex CLI | `~/.codex/config.toml`（ユーザー）または `.codex/config.toml`（信頼済みのプロジェクト） | TOML で書く（下の例） |
| Gemini CLI | `~/.gemini/settings.json`（ユーザー）または `.gemini/settings.json`（プロジェクト） | なし |
| Antigravity CLI | `~/.gemini/config/mcp_config.json`（全体）または `.agents/mcp_config.json`（ワークスペース） | `timeoutSeconds` を足す（下の例） |

- Claude Desktop の設定ファイルは、設定の「Developer」にある「Edit Config」で開きます。
- Cline の設定ファイルは、MCP Servers のアイコンから「Configure」タブの「Configure MCP Servers」を選んで開きます。
- Cursor は 2026 年 11 月に Grok Build へ名前が変わりました。設定ファイルの場所には `.cursor` が残っています。
- Windsurf は 2026 年 6 月に Devin Desktop へ名前が変わりました。
- Gemini CLI は、Gemini Code Assist Standard・Enterprise などの利用者向けです。無料の個人利用と Google AI Pro・Ultra での提供は、2026 年 6 月 18 日に Antigravity CLI へ移りました。詳細は [Gemini CLI の README](https://github.com/google-gemini/gemini-cli#readme)を参照してください。

### VS Code (Copilot)

`~/.copilot/mcp-config.json`（環境変数 `COPILOT_HOME` を設定しているときは `$COPILOT_HOME/mcp-config.json`）またはワークスペース直下の `.mcp.json` に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "/path/to/your-project", "run", "python", "-m", "note_mcp"],
      "tools": ["*"]
    }
  }
}
```

`.vscode/mcp.json`（キーは `servers`）は、非推奨になった Local harness 用の形式です。詳細は [VS Code の公式文書](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)を参照してください。

### Codex CLI

`~/.codex/config.toml` または、信頼済みのプロジェクトの `.codex/config.toml` に追加：

```toml
[mcp_servers.note-mcp]
command = "uv"
args = ["--directory", "/path/to/your-project", "run", "python", "-m", "note_mcp"]
tool_timeout_sec = 360
```

`tool_timeout_sec` は、ツールの実行時間の上限（秒）です。Codex の既定値は 60 秒ですが、`note_login` は手動のログインを最長 300 秒（既定値）待つため、それより長くしています。詳細は [Codex の公式文書](https://learn.chatgpt.com/docs/extend/mcp)を参照してください。

### Antigravity CLI

`~/.gemini/config/mcp_config.json` またはワークスペースの `.agents/mcp_config.json` に追加：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/your-project", "run", "python", "-m", "note_mcp"],
      "timeoutSeconds": 360
    }
  }
}
```

`timeoutSeconds` は、サーバーへの接続とツールの実行の両方に適用される上限（秒）です。既定値は接続が 300 秒、ツールの実行が 180 秒です。Codex CLI の例と同じ理由で、`note_login` が待つ時間より長くしています。詳細は [Antigravity の公式文書](https://antigravity.google/docs/mcp)を、Gemini CLI からの移行は[移行の案内](https://antigravity.google/docs/cli/gcli-migration)を参照してください。

## 最初のログイン

note-mcpを使用するには、まずnote.comにログインする必要があります。

```
note.comにログインしてください
```

ブラウザが起動し、note.comのログインページが表示されます。手動でログインを完了すると、セッション情報がOSのセキュアストレージに保存されます。

認証状態は、以下のように依頼すると確認できます：

```
認証状態を確認してください
```

詳細は[認証ガイド](guide/authentication.md)を参照してください。

## 最初の記事を作成

ログイン後、以下のように依頼すると記事の下書きを作成できます：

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

下書きが作成されると、記事IDと記事キーが表示されます。

## 次のステップ

- [認証ガイド](guide/authentication.md) - 認証フローの詳細
- [記事操作ガイド](guide/articles.md) - 記事の作成・編集・公開
- [画像ガイド](guide/images.md) - 画像のアップロード
- [APIリファレンス](api/reference.md) - 全MCPツールの詳細
