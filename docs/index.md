# note-mcp ドキュメント

note.com記事管理用MCPサーバーのドキュメントです。

## 概要

note-mcpは、AIアシスタント（Claude Code、Claude Desktop、Antigravity CLI等）からnote.comの記事を直接作成・編集・公開するためのMCPサーバーです。

### 主な機能

- 記事の作成・取得・更新・公開・一覧取得
- 下書きの削除
- 画像のアップロード・挿入
- ファイルの添付
- プレビューの表示・HTMLの取得
- セキュアな認証管理
- 数式・目次・埋め込み・テキスト配置の記法のサポート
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
uv run playwright install chromium
```

### MCPクライアントの設定

MCPクライアントの設定ファイルに以下を追加します。`--directory` には note-mcp をインストールしたプロジェクトのディレクトリ（開発用インストールではクローンしたリポジトリ）を絶対パスで指定します：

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

開発用インストールの手順、クライアントごとの設定ファイルの場所と書き方の違いは、[クイックスタートガイド](quickstart.md)を参照してください。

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
