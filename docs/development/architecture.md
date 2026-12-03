# アーキテクチャ

note-mcpの内部アーキテクチャと主要コンポーネントについて説明します。

## 全体構造

```
src/note_mcp/
├── __main__.py        # 起動（stdio・HTTP）とシグナルの処理
├── server.py          # MCPサーバーとツールの定義
├── decorators.py      # セッションの確認と、失敗の ToolError への変換
├── models.py          # データモデル定義
├── api/               # note.com API通信（各モジュールの担当は「api/ の構成」）
│   ├── client.py      # HTTPクライアント
│   ├── responses.py   # 応答のモデルと検証
│   ├── note_ids.py    # 記事キーと数字の ID
│   ├── articles.py    # 記事操作
│   ├── publishing.py  # 公開
│   ├── listing.py     # 記事の一覧
│   ├── deletion.py    # 下書きの削除
│   ├── preview.py     # プレビュー用のトークンと HTML
│   ├── attachments.py # ファイルの添付
│   ├── embeds.py      # 埋め込み
│   └── images.py      # 画像操作
├── auth/              # 認証・セッション管理
│   ├── session.py     # セッションマネージャー
│   ├── browser.py     # ブラウザログイン
│   └── file_session.py # ファイルベースセッション
├── browser/           # ブラウザ操作（ログイン・プレビュー用）
│   ├── config.py      # headless の設定
│   ├── manager.py     # ブラウザライフサイクル管理
│   └── preview.py     # プレビュー表示
├── utils/             # ユーティリティ
│   ├── cjk_emphasis.py # 日本語などの文字の隣の太字・打ち消し線の判定
│   ├── cleanup.py     # 複数のリソースを閉じる（1 つの失敗で残りを開いたままにしない）
│   ├── file_parser.py # Markdownファイル解析（フロントマター・ローカル画像）
│   ├── html_to_markdown.py # HTML→Markdown変換
│   ├── inline_markdown.py # 段落などの中身のHTML→Markdown変換（記号のエスケープ）
│   ├── markdown.py    # 互換用の再公開（新しいコードは markdown_to_html・html_to_markdown を直接 import する）
│   ├── markdown_to_html.py # Markdown→HTML変換
│   ├── private_file.py # 権限 600 のファイルへの置き換え（セッション・キャプチャ・export の JSON）
│   ├── table_of_contents.py # 本文に目次の要素があるかの判定
│   ├── urls.py        # エラーとログに出す URL からクエリとフラグメントを除く
│   └── whitespace.py  # 変換で落としてよい空白の定義（半角の空白・タブ・改行だけ）
└── investigator/      # API調査ツール
    ├── __main__.py    # CLIエントリーポイント
    ├── cli.py         # CLIコマンド定義
    ├── core.py        # キャプチャセッション
    ├── filters.py     # mitmproxy のフィルター式
    ├── flow_file.py   # キャプチャのファイルの読み取り
    └── mcp_tools.py   # MCPツール定義
```

## コンポーネント詳細

### MCPサーバー

FastMCPを使用してMCPプロトコルを実装しています。

```python
from fastmcp import FastMCP

mcp = FastMCP("note-mcp")

@mcp.tool()
async def note_login(timeout: int = 300) -> str:
    """note.comにログインします。"""
    ...
```

ツールの失敗は、文字列で返さずに `fastmcp.exceptions.ToolError` を送出します。fastmcp は、その文言を変えずに `isError: true` の結果にします。セッションが無いか期限切れのときの失敗と `NoteAPIError` は、`decorators.py` の `require_session` と `handle_api_error` が `ToolError` に変換します。一部だけ失敗した結果（登録できなかった埋め込み、アップロードできなかった画像など）は、通常の結果として返します。失敗と通常の結果の区別は `tests/unit/test_tool_errors.py` で確認しています。

### 認証システム

セッション情報はOSのセキュアストレージ（keyring）に保存されます。

```
SessionManager
├── save()             # セッションを保存
├── load()             # セッションを読み込み（無ければ None）
├── clear()            # セッション削除
└── has_session()      # 保存済みのセッションがあるか
```

`USE_FILE_SESSION=1`のときはファイルベースストレージを使用します。開発用アカウントのe2e（`scripts/run_e2e_dev.sh`）とInvestigatorモードが使い、キーリング（本番のセッションがあることがある）を読みません。セッションファイルの保存先は`NOTE_MCP_DATA_DIR`で、未設定か空なら`~/.note-mcp`です（Investigatorモードは空を受け付けません）。

### API通信

httpx2を使用した非同期HTTPクライアントでnote.com APIと通信します。

```python
class NoteAPIClient:
    async def get(self, path, params=None) -> dict[str, Any]
    async def post(self, path, json=None, data=None, files=None) -> dict[str, Any]
    async def put(self, path, json=None) -> dict[str, Any]
    async def delete(self, path) -> dict[str, Any]
```

#### `api/` の構成

1 つのエンドポイントを呼ぶ箇所は 1 つだけです。note.com 側で URL や応答が変わったとき、直す箇所が 1 か所で済みます。

| モジュール | 担当 | 呼ぶエンドポイント |
|---|---|---|
| `client.py` | HTTP の送受信、HTTP エラーの変換 | — |
| `responses.py` | 応答のモデルと検証（下記） | — |
| `note_ids.py` | 記事キーと数字の ID の判定・変換、記事の取得 | GET `/v3/notes/{key}` |
| `articles.py` | 記事の作成・更新・取得 | POST `/v1/text_notes`、POST `/v1/text_notes/draft_save` |
| `publishing.py` | 公開（新しい記事は `articles.py` で下書きを作ってから公開する） | PUT `/v1/text_notes/{id}` |
| `listing.py` | 記事の一覧 | GET `/v2/note_list/contents` |
| `deletion.py` | 下書きの削除 | DELETE `/v1/notes/n/{key}` |
| `preview.py` | プレビュー用のトークンと HTML | POST `/v2/notes/{key}/access_tokens` |
| `images.py` | 画像のアップロードと本文への挿入 | POST `/v1/image_upload/note_eyecatch`、POST `/v3/images/upload/presigned_post` |
| `attachments.py` | ファイルのアップロードと本文への添付 | POST `/v2/attachments/upload` |
| `embeds.py` | 埋め込みのキーの取得 | POST `/v1/embed`、GET `/v2/embed_by_external_api` |

各モジュールは、次のモジュールだけを import します（`api/` のモジュールどうしに循環はありません）。関数の中での import（遅延 import）で循環を避けることはしません。

- `responses.py`: なし（`models` だけ）
- `client.py`: `responses.py`
- `note_ids.py`・`embeds.py`・`listing.py`: `client.py`、`responses.py`
- `preview.py`: `client.py`・`responses.py` に加えて `note_ids.py`
- `articles.py`: `client.py`・`responses.py` に加えて `note_ids.py`、`embeds.py`
  - `utils/markdown_to_html.py` とは互いに import します（`markdown_to_html.py` が `embeds.py` を使うため）。どちらが先に読み込まれても動くように、`articles.py` は関数ではなくモジュールを import します。`utils/__init__.py` では、サブモジュールと同じ名前の関数を公開しません
- `publishing.py`・`images.py`: `client.py`・`responses.py` に加えて `articles.py`、`note_ids.py`
- `attachments.py`: `client.py`・`responses.py` に加えて `articles.py`
- `deletion.py`: `client.py`・`responses.py` に加えて `listing.py`、`note_ids.py`

記事キー（例: `n1234567890ab`）と数字の ID の判定は `note_ids.py` にだけ置きます。GET `/v3/notes/{key}` は記事キーしか受け付けないので、数字の ID を渡すと `INVALID_INPUT` になります。

次のエンドポイントは、調べたときに使えませんでした。

| エンドポイント | 用途 | 結果 |
|---|---|---|
| GET `/api/v1/stats/pv` | ユーザー情報の取得 | HTTP 400（`filter is missing`、2026-11-30） |
| GET `/api/v2/self` | ユーザー情報の取得 | HTTP 404（2026-11-30） |
| DELETE `/api/v3/notes/{id}` | 記事の削除 | HTTP 404（測定の記録なし） |
| DELETE `/api/v1/text_notes/{id}` | 記事の削除 | HTTP 405（測定の記録なし） |

「測定の記録なし」の 2 件は、2026-01-13 に作った調査メモの記載です。測定の日時と方法は残っていません。

ユーザー情報は、GET `/api/v1/current_user` から取得します。`/api/v2/current_user` も使えますが、メールアドレスも返すので使いません。

#### 応答の検証（契約層）

note.com の応答は、読む前に `api/responses.py` のモデルで検証します。note.com 側で応答の形が変わると、どこを直せばよいかが分かるエラーで止まります。

- エンドポイントごとに Pydantic のモデルがあります（`NoteDetailResponse`、`NoteListResponse`、`PresignedPostResponse` など）。モデルの項目は、開発用アカウントで記録した応答（`tests/fixtures/note_responses/`）に合わせています
- 必須の項目には既定値を付けません。欠けていれば、`parse_response` が操作名と項目のパス（例: `data.notes.1.key`）を含む `NoteAPIError` を送出します
- 未知の項目は無視します。note.com が項目を足しても壊れません
- note.com のエラー（`{"error": {"message": ...}}` または `{"error": "..."}`）は、HTTP 200 で返っても、4xx・5xx の本文に入っていても、そのメッセージをエラーに含めます
- `{"data": {"error": "..."}}` のメッセージは、`NoteAPIClient` が受けた 4xx・5xx の本文に入っているときだけエラーに含めます（添付のアップロードの上限で、HTTP 500 と一緒に返りました）。成功の応答では、`data.error` が結果の項目かもしれないので、エラーとして扱いません
- 応答を `dict` のまま `.get(キー, 既定値)` で読む書き方はしません。既定値で読み進めると、note.com の変化に気付けないためです

新しいエンドポイントを使うときは、開発用アカウントで応答を記録して fixture に加え、モデルとそのテスト（`tests/unit/test_responses.py`）を先に書きます。

### ブラウザ操作

Playwrightを使用したブラウザ操作は、**ログイン**、**プレビュー表示**、**Investigatorモード**に限定されています。
コンテンツ操作（記事作成・更新・画像挿入等）はすべてAPI経由で行われます。

```
BrowserManager (Singleton)
├── get_instance()     # シングルトンの取得
├── get_page()         # ページ取得（なければブラウザを起動）
└── close()            # ブラウザを閉じ、Playwright を停止（失敗は例外）

close_resources_on_exit (server.py の lifespan)
└── サーバーの停止時に BrowserManager.close() と CaptureSessionManager.close() を await

_close_on_signal (__main__.py)
└── SIGTERM か SIGINT を受けたら、lifespan と同じ exit_close_steps() を close_all で実行し、同じシグナルで終わる
```

シングルトンパターンにより、複数の操作間でブラウザインスタンスを再利用します。
ブラウザと、API 調査用のツールのキャプチャのセッション（mitmdump とそのブラウザ）は、MCP サーバーの lifespan の終わりで閉じます。Playwright のオブジェクトはサーバーのイベントループに属し、atexit の時点ではそのループが閉じているため、atexit では閉じません。キャプチャのセッションについては、investigator モードかどうかに関係なく `CaptureSessionManager.close()` を呼び、セッションが無ければ何もしません。

SIGTERM と SIGINT は lifespan を通さずに扱います。`main()`（`__main__.py`）は `mcp.run()` の代わりに自前の `anyio.run` でサーバーを動かし、シグナルを受けるタスクを並行して動かします。シグナルを受けたらそのシグナルの処理を `SIG_DFL` にし、lifespan と同じ `exit_close_steps()` を `close_all` で実行してから、`signal.raise_signal` で同じシグナルを送り直して終わります（終了コードは SIGTERM で 143、SIGINT で 130）。閉じる処理の失敗はログに残し、そのままシグナルで終わります。サーバーのキャンセルで lifespan の終わりまで進める形にしないのは、stdio ではキャンセルが stdin を読むスレッドの戻りを待ち、クライアントが stdin を閉じるまで lifespan の終わりに届かないためです。asyncio の `Runner` による SIGINT の扱い（メインタスクのキャンセル）はこの形で、stdio のサーバーは Ctrl-C で終わりませんでした（Issue #369）。HTTP では、uvicorn が停止の後に SIGTERM を送り直し、受けるタスクが無ければ既定の処理で lifespan の終わりの前にプロセスが終わります。

- `SIG_DFL` は、シグナルを受ける `anyio.open_signal_receiver` の後始末に任せずに明示的に入れます。`open_signal_receiver` の `with` を抜けると asyncio は SIGINT の処理を `signal.default_int_handler` に戻し、送り直した SIGINT が KeyboardInterrupt になって、`Runner` の後始末が stdin を読むスレッドを待つためです
- 送り直す直前にも `SIG_DFL` を入れ直します。HTTP では uvicorn が `serve()` の間 SIGTERM・SIGINT を自分の処理に替え、`serve()` が終わると元の処理（asyncio の何もしない処理）に戻します。閉じる処理が uvicorn の停止より長くかかると、入れ直さなければ送り直したシグナルが捨てられ、終了コード 0 で終わります
- 閉じる処理が止まっても 2 回目のシグナルで終わります。ただし HTTP では、uvicorn の `serve()` が終わって元の処理に戻ったあとの 2 回目のシグナルは捨てられるので、効きません
- HTTP では uvicorn もシグナルで停止し、lifespan の終わりとシグナルのタスクの両方が閉じる処理を呼びます。`BrowserManager.close()` と `CaptureSessionManager.close()` はロックの中で参照を捨ててから閉じるので、後から呼ばれた方は何もしません
- Windows ではシグナルを受けるタスクを置きません。ほかのプロセスからの終了は `TerminateProcess` で捕まえられず、asyncio のループもシグナルの処理を入れられないためです
- `fastmcp run src/note_mcp/server.py:mcp` で起動したときは `main()` を通らないので、シグナルでは閉じません

閉じる処理は `utils/cleanup.py` の `close_all` で順に実行します。途中で失敗しても残りを閉じ、最初の失敗を送出し、2 つ目以降はその例外の note に足します。サーバー自体が例外で止まったときは、その例外を送出し、閉じる処理の失敗はすべてその例外の note に足します。

ほかの処理が失敗した後の片付けも同じ形です。ログインに失敗した後にブラウザを閉じるとき（`login_with_browser`）と、キャプチャのセッションの開始に失敗した後に閉じるとき（`CaptureSessionManager.get_or_create`）は、`close_all` に元の例外を渡します。mitmdump の起動に失敗した後に止める処理（`ProxyManager.start`）は同期の処理なので、1 つの片付けを実行する同期の関数 `close_noting_failure` を使います。どちらも元の例外を送出し、片付けの失敗は `<片付けの内容> also failed: <例外の型>: <内容>` の note とログ（`<片付けの内容> failed`）に残します。

### Markdown変換

note.comエディタ（ProseMirror）向けにMarkdownをHTMLに変換します。

```python
from note_mcp.utils.markdown_to_html import markdown_to_html

html = markdown_to_html("# タイトル\n本文")
```

変換時に数式記法も処理されます。

#### 目次（TOC）機能

`[TOC]`記法はnote.comのネイティブ目次機能に変換されます。

```
Markdown入力: [TOC]
    ↓
HTML変換: <table-of-contents> 要素
    ↓
API経由で記事に保存・公開（index: true）
```

note.comは、保存と公開のリクエストの `index` が `true` のときだけ目次を表示します。`index` の値は、送る本文に `<table-of-contents>` 要素があるかで決めます。判定は `utils/table_of_contents.py` の `has_table_of_contents` にあり、保存（`api/articles.py`）と公開（`api/publishing.py`）の両方が使います。

詳しくは[目次機能](../features/toc.md)を参照してください。

#### 埋め込み（Embed）機能

URLだけの行は、API経由でnote.comの埋め込みになります。サービスは `api/embeds.py` の `get_embed_service` がURLから決め、専用のサービスに該当しないURLは `external-article`（記事カード）にします。

```
Markdown入力: https://www.youtube.com/watch?v=NMHcEDcympM
    ↓
URL検出: サービスを判定
    ↓
HTML変換: 仮のキーを持つfigure要素を生成
    ↓
キーの取得: note.comにURLを登録し、仮のキーを置き換え
    ↓
API経由で記事に保存
```

詳しくは[埋め込み機能](../features/embed.md)を参照してください。

#### リンク（Link）機能

Markdown記法 `[text](url)` はAPI経由でHTMLリンクに変換されます。

```
Markdown入力: [テキスト](https://www.python.org/)
    ↓
HTML変換: <a href="https://www.python.org/">テキスト</a>
    ↓
API経由で記事に保存
```

### Investigatorモード

`INVESTIGATOR_MODE=1`で有効になるAPI調査機能です。

```
CaptureSessionManager      # キャプチャのセッションを 1 つだけ持つ
├── get_or_create()        # キャプチャ開始（同じ domain と port で動いていれば、そのセッションを返す）
├── get_active_session()   # 今のセッション（無ければ None）
├── get_status()           # セッションの状態
└── close()                # キャプチャ停止

CaptureSession             # mitmdump とブラウザ
├── navigate() など        # ブラウザの操作
├── get_traffic()          # トラフィック取得
├── analyze_traffic()      # パターン分析
└── export_traffic()       # JSON への書き出し
```

mitmproxyでHTTPトラフィックをキャプチャし、Playwrightでブラウザを操作します。

## データフロー

### 記事作成フロー

```
ユーザー入力 (Markdown)
    ↓
markdown_to_html() で変換
    ↓
note.com API
    ↓
note.com サーバー
```

### 認証フロー

```
note_login() 呼び出し
    ↓
Chromiumブラウザ起動
    ↓
ユーザーが手動ログイン
    ↓
認証Cookie取得
    ↓
GET /api/v1/current_user でユーザーの ID と urlname を取得
    ↓
keyring に保存
```

## 依存関係

| パッケージ | 用途 |
|-----------|------|
| fastmcp | MCPプロトコル実装 |
| playwright | ブラウザ自動化 |
| keyring | セキュアストレージ |
| httpx2 | 非同期HTTPクライアント |
| markdown-it-py | Markdown解析 |
| pydantic | データモデル |
| pyyaml | フロントマターの解析 |
| regex | 正規表現（標準の `re` に無い機能） |
| mitmproxy | HTTPトラフィックキャプチャ（dev） |
| typer | Investigator の CLI（dev） |

## 設計方針

### シンプルさ優先

- 最小限の抽象化
- 必要な機能のみ実装
- 明確なエラーメッセージ

### 再利用性

- BrowserManagerのシングルトンパターン
- 共通のMarkdown変換ユーティリティ
- 統一されたセッション管理

### テスタビリティ

- 非同期処理はasync/awaitで統一
- 依存性注入パターンの活用
- モック可能なインターフェース
