# ブラウザ自動化

note-mcpはPlaywrightを使用したブラウザ自動化により、note.comのWeb UIを操作します。

## 概要

ログインとプレビュー表示だけ、Chromiumブラウザを自動操作します。下書きの作成・更新、画像の挿入、公開などの記事の操作はAPIだけで行い、ブラウザを使いません。

### ブラウザ自動化が必要な機能

| 機能 | 理由 |
|------|------|
| ログイン | 認証Cookieの取得 |
| プレビュー表示 | 記事のブラウザ表示 |

## Playwrightセットアップ

### インストール

```bash
# パッケージインストール後、Chromiumをインストール
uv sync
uv run playwright install chromium
```

依存ブラウザがインストールされていない場合、ブラウザ操作で以下のエラーが発生します：

```
Executable doesn't exist at /path/to/chromium
```

### システム依存関係（Linux）

Linuxでは追加のシステムライブラリが必要な場合があります：

```bash
# 依存ライブラリを自動インストール
uv run playwright install-deps chromium
```

## 表示モード

ブラウザウィンドウを表示するか（headed）表示しないか（headless）は、操作によって決まります。

| 操作 | 表示モード |
|------|-----------|
| ログイン | 常に headed。ユーザーが手動でログイン情報を入力するため、環境変数にかかわらずブラウザウィンドウを表示する |
| プレビュー表示 | 環境変数 `NOTE_MCP_TEST_HEADLESS` に従う。未設定または `false` 以外なら headless、`false` なら headed |

ブラウザは操作の間で使い回すため、すでにブラウザが開いているときは、そのブラウザの表示モードのままになります。ログインはそのとき開いているブラウザを閉じてから、headed で開き直し、終わると成功・失敗にかかわらず閉じます。そのため、ログインの後のプレビュー表示は `NOTE_MCP_TEST_HEADLESS` に従った表示モードでブラウザを開き直します。

ブラウザウィンドウを表示してプレビューを確かめるときは、MCPサーバーを起動する前に設定します：

```bash
export NOTE_MCP_TEST_HEADLESS=false
```

## ブラウザ管理

### シングルトンパターン

BrowserManagerはシングルトンとして実装されており、複数の操作間でブラウザインスタンスを再利用します。

- **ページ再利用**: 同じページを複数の操作で使用
- **終了時のクリーンアップ**: MCPサーバーが止まるとき（クライアントが stdio を閉じたとき、HTTP サーバーの停止、SIGTERM、Ctrl-C（SIGINT））に、ブラウザと Playwright を閉じる
- **スレッドセーフ**: asyncio.Lockで同時アクセスを制御

SIGTERM または SIGINT を受けたときは、ブラウザを閉じてから同じ信号で終わります（終了コードは SIGTERM で 143、SIGINT で 130）。stdio で起動したサーバーも、クライアントが stdin を閉じるのを待たずに閉じて終わります。閉じる処理が止まったときは、同じ信号をもう一度送ると、閉じ終わるのを待たずに終わります。ただし `--http` で起動したときは、HTTP サーバーが止まったあとの 2 回目の信号が効かないため、SIGKILL で終わらせます。信号で閉じるのは `python -m note_mcp` で起動したときだけで、`fastmcp run` で起動したときと Windows では、この扱いをしません（Windows では、ほかのプロセスからの終了を捕まえられません）。

SIGKILL で終わったときは閉じません。

ブラウザと Playwright を閉じる処理が失敗したときは、例外を送出します。ブラウザを閉じる処理が失敗しても Playwright の停止まで試み、どちらの場合も次のプレビュー表示では新しいブラウザを開きます。サーバーが例外で止まったときやログインが失敗したときは、元の例外を送出し、閉じる処理の失敗はその例外の注記（`__notes__`）とログに残します。

`show_preview` をライブラリとして直接呼ぶときは、使い終わったら `await BrowserManager.get_instance().close()` でブラウザを閉じます。プロセスの終了時に自動で閉じる仕組みはありません。

### リソース管理

ブラウザは以下の階層で管理されます：

```
Playwright
└── Browser (Chromium)
    └── BrowserContext
        └── Page
```

各レベルで適切なリソース解放が行われます。

## 操作別の動作

### ログイン

1. note.comのログインページを開く
2. ユーザーがログイン情報を入力（手動）
3. 認証Cookie取得を待機（最大5分）
4. Cookieをセキュアストレージに保存
5. ブラウザを閉じる（ログインに失敗したときも閉じる）

### プレビュー表示

1. 記事のプレビューURLを生成
2. ブラウザでプレビューページを開く
3. ユーザーが確認（ブラウザは開いたまま）

## トラブルシューティング

### ブラウザが起動しない

```bash
# Chromiumを再インストール
uv run playwright install chromium

# 依存ライブラリを確認（Linux）
uv run playwright install-deps chromium
```

### タイムアウトエラー

ネットワーク遅延や重いページの場合、タイムアウトが発生することがあります。

- 安定したネットワーク環境で再試行
- ページの読み込み完了を待機

### セッション切れ

ブラウザ操作中にセッションが切れた場合：

1. `note_login`で再ログイン
2. 操作を再試行

### Headlessモードでの問題

プレビュー表示がheadlessモードで期待どおりに動かないときは、headedモードに切り替えて画面を確かめます：

```bash
export NOTE_MCP_TEST_HEADLESS=false
```

## Docker環境

Docker環境ではOSのセキュアストレージを使えないため、ファイルベースのセッション管理を使います。プレビュー表示は既定でheadlessモードで動くので、表示モードの設定は要りません：

```yaml
# docker-compose.yml
services:
  note-mcp:
    environment:
      - USE_FILE_SESSION=1
      # セッションファイルの保存先（ボリュームの取り付け位置）。未設定なら ~/.note-mcp
      - NOTE_MCP_DATA_DIR=/app/data
    volumes:
      - note-mcp-data:/app/data

volumes:
  note-mcp-data:
```

リポジトリの `docker-compose.yml` の `mcp-server` サービスは `USE_FILE_SESSION` を設定しておらず、セッション用のボリュームも付けていません。ファイルにセッションを保存するときは、上の例のように設定を足します。以前の `mcp-server` が付けていたボリューム（`note-mcp_note-mcp-data`）は compose から外しても残ります。要らなければ `docker volume rm note-mcp_note-mcp-data` で消せます。

詳細は[開発ガイド](../development/contributing.md)を参照してください。
