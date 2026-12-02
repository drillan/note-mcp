# note-mcp ドキュメント

note.com記事管理用MCPサーバーのドキュメントです。

## 概要

note-mcpは、AIアシスタント（Claude Code、Claude Desktop等）からnote.comの記事を直接作成・編集・公開するためのMCPサーバーです。

### 主な機能

- 記事の作成・更新・公開
- 画像のアップロード・挿入
- セキュアな認証管理
- 数式・目次記法のサポート
- API調査ツール（Investigatorモード）

## ドキュメント

```{toctree}
:caption: 'ガイド'
:maxdepth: 2

quickstart
guide/authentication
guide/articles
guide/images
guide/attachments
guide/browser
guide/http
```

```{toctree}
:caption: 'APIリファレンス'
:maxdepth: 2

api/reference
api/investigator
```

```{toctree}
:caption: '機能詳細'
:maxdepth: 2

features/math
features/toc
features/embed
features/link
features/text-align
```

```{toctree}
:caption: '開発者向け'
:maxdepth: 2

development/architecture
development/testing
development/troubleshooting
development/contributing
```

## クイックスタート

### インストール

```bash
# GitHubからインストール
uv pip install git+https://github.com/drillan/note-mcp.git

# Playwrightブラウザのインストール
playwright install chromium
```

### MCPクライアントの設定

MCPクライアントの設定ファイルに追加します。`cwd` には note-mcp をインストールしたプロジェクトのディレクトリ（開発用インストールではクローンしたリポジトリ）を指定します：

```json
{
  "mcpServers": {
    "note-mcp": {
      "command": "uv",
      "args": ["run", "python", "-m", "note_mcp"],
      "cwd": "/path/to/your-project"
    }
  }
}
```

クライアントごとの設定ファイルの場所は[クイックスタートガイド](quickstart.md)の「MCPクライアント別の設定ファイル」を参照してください。

### 最初の記事を作成

```
1. note_login でログイン
2. note_create_draft でタイトルと本文を指定して下書き作成
3. note_publish_article で公開
```

詳細は[クイックスタートガイド](quickstart.md)を参照してください。

## リンク

- [GitHub リポジトリ](https://github.com/drillan/note-mcp)
- [note.com](https://note.com/)
