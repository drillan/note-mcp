---
name: api-investigator
description: note.com APIの調査を支援します。mitmproxyとPlaywrightを使用してHTTPトラフィックをキャプチャ・分析し、API動作を解明します。
allowed-tools: Read Edit Write Glob Grep Bash
---

# API Investigator スキル

このスキルは、note.com APIの動作を調査するための`investigator`モジュールの利用方法を提供します。

## 起動条件

以下の状況で起動します：

1. **API動作の調査時**: note.com APIのリクエスト/レスポンス形式を確認する際
2. **新機能の実装前調査**: 未知のAPIエンドポイントの動作を理解する必要がある際
3. **バグ調査時**: API通信に関連する問題を診断する際
4. **ProseMirrorエディタ調査時**: note.comのエディタDOM構造やイベントを調査する際
5. **認証フロー調査時**: ログイン・セッション管理の動作を確認する際

## 前提条件

このリポジトリを clone した環境から使います。`typer` と `mitmproxy` は依存の dev グループにあるので、note-mcp をパッケージとしてインストールしただけでは動きません。

### 必要なソフトウェア

- mitmproxy（mitmdumpコマンド）
- Playwright

### インストール

```bash
# 開発依存関係のインストール（mitmproxy含む）
uv sync --group dev

# Playwrightブラウザのインストール
uv run playwright install chromium
```

## 使用方法

### 1. トラフィックキャプチャ

セッションを復元するキャプチャ（`--no-session` なし）と investigator モードの MCP サーバーは、開発用アカウントのファイルのセッションを指す 2 つの環境変数を求めます。キーリング（本番のアカウントのセッションがあることがある）は読みません。

```bash
export USE_FILE_SESSION=1
export NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>  # e2e と同じディレクトリを使える
```

足りなければ、プロキシもブラウザも起動せずに、足りない変数と設定の例を出して終了コード 1 で終わります。ディレクトリやセッションのファイルが無いときは、ログインしていない状態で始まります。プロキシ（mitmdump）は `127.0.0.1` だけで待ち受けます。

```bash
# 基本的なキャプチャ（セッション自動復元）
uv run python -m note_mcp.investigator capture

# ドメインフィルタ付きキャプチャ
uv run python -m note_mcp.investigator capture --domain note.com

# 出力ファイル指定
uv run python -m note_mcp.investigator capture -o my_capture.flow

# セッション復元なし（新規ログイン必要）
uv run python -m note_mcp.investigator capture --no-session

# カスタムポート
uv run python -m note_mcp.investigator capture --port 8888
```

### 2. キャプチャ分析

```bash
# 基本的な分析
uv run python -m note_mcp.investigator analyze traffic.flow

# パターンで検索
uv run python -m note_mcp.investigator analyze traffic.flow --pattern citation

# ドメインとメソッドでフィルタ
uv run python -m note_mcp.investigator analyze traffic.flow --domain note.com --method POST
```

### 3. JSONエクスポート

```bash
# JSON形式でエクスポート
uv run python -m note_mcp.investigator export traffic.flow -o api_calls.traffic.json

# ドメインフィルタ付きエクスポート
uv run python -m note_mcp.investigator export traffic.flow --domain note.com
```

JSON には cookie が入ります。リポジトリの中に書き出すときは、git の対象外になる `traffic.json`（既定）か `<名前>.traffic.json` の名前にしてください。

## セッション管理

### 自動セッション復元

`NOTE_MCP_DATA_DIR` のセッションのファイル（`session.json`）があれば、そのセッションのCookieが自動的にブラウザに注入されます。

```
captureコマンド実行
    ↓
USE_FILE_SESSION=1 と NOTE_MCP_DATA_DIR を確認（無ければエラーで終了）
    ↓
NOTE_MCP_DATA_DIR/session.json からCookie読み込み
    ↓
PlaywrightブラウザにCookie注入
    ↓
ログイン状態でキャプチャ開始
```

### セッションがない場合

1. ブラウザが開く
2. note.comに手動でログイン
3. 調査操作を実行
4. ブラウザを閉じてキャプチャ終了

## 調査ワークフロー例

### 例1: 引用（blockquote）出典APIの調査（実績あり）

```bash
# Step 1: note.comへのトラフィックをキャプチャ
uv run python -m note_mcp.investigator capture -d note.com -o citation.flow

# ブラウザで:
# 1. 新規記事作成画面（/notes/new）を開く
# 2. 引用ブロックを追加
# 3. 出典を入力
# 4. 下書き保存
# 5. ブラウザを閉じる

# Step 2: draft_save APIを分析
uv run python -m note_mcp.investigator analyze citation.flow --pattern draft_save

# Step 3: 詳細をJSONでエクスポート
uv run python -m note_mcp.investigator export citation.flow -o citation.traffic.json

# Step 4: Pythonで詳細確認
uv run python -c "
import json
with open('citation.traffic.json') as f:
    data = json.load(f)
for item in data:
    req = item['request']
    if 'draft_save' in req['url'] and req['method'] == 'POST':
        print(json.dumps(json.loads(req['body']), indent=2, ensure_ascii=False))
"
```

#### 調査結果例（2024-12-30実施）

引用の出典はAPIで以下のHTML構造として送信されることが判明：

```html
<figure name="UUID" id="UUID">
  <blockquote>
    <p name="UUID" id="UUID">引用テキスト<br>改行も可能</p>
  </blockquote>
  <figcaption>出典URL（例: example.com）</figcaption>
</figure>
```

- `<figure>` で全体をラップ
- `<blockquote><p>` 内に引用テキスト
- `<figcaption>` に出典情報
- 改行は `<br>` タグ

### 例2: 画像アップロードAPIの調査

```bash
# アップロード関連のトラフィックをキャプチャ
uv run python -m note_mcp.investigator capture -d note.com -o upload.flow

# ブラウザで画像をアップロード後、閉じる

# POSTリクエストのみ分析
uv run python -m note_mcp.investigator analyze upload.flow --method POST --pattern upload
```

### 例3: 新規ログインでの調査

```bash
# セッション復元なしでキャプチャ（認証フロー調査）
uv run python -m note_mcp.investigator capture --no-session -o auth.flow

# ブラウザでログイン操作を実行

# 認証関連のリクエストを分析
uv run python -m note_mcp.investigator analyze auth.flow --pattern "login|session|auth"
```

## CLIオプション一覧

### capture コマンド

| オプション | 短縮形 | デフォルト | 説明 |
|-----------|--------|-----------|------|
| `--output` | `-o` | `traffic.flow` | 出力ファイルパス |
| `--url` | `-u` | `https://note.com` | 初期表示URL |
| `--port` | `-p` | `8080` | プロキシポート |
| `--domain` | `-d` | なし | ホスト名に文字列がそのまま含まれるフローだけを保存（mitmdump の `save_stream_filter`、一致の規則は下の analyze を参照） |
| `--no-session` | - | `False` | セッション復元を無効化 |

出力ファイルには cookie が入るので、umask にかかわらず 600 で作ります。同じ名前のファイルは新しいファイルに置き換えます。`--output` は文字どおりのパスとして扱い、mitmdump の `-w` の記法（先頭の `+` の追記、`~`、`%` の日時）は使えません。

キャプチャは、すべてのタブを閉じると終わります。最初のタブを閉じても、ほかのタブが開いていれば続きます。終了コードは次のとおりです。

| 終わり方 | 終了コード |
|---------|-----------|
| すべてのタブを閉じた | 0 |
| mitmdump が途中で終了していた（それまでの通信は出力ファイルに残る） | 1 |
| 起動に失敗した | 1 |
| Ctrl-C（SIGINT） | 130 |
| SIGTERM（Windows を除く） | 143 |

Ctrl-C と SIGTERM でも、ブラウザと mitmdump を終了させてから終わります。終了の処理が止まったら、同じ信号をもう一度送ると終わります（そのときは mitmdump が残ることがあります）。

Chromium はサンドボックスを有効にして起動します。サンドボックスが使えず起動しない環境（一部の WSL2 など）でだけ、`NOTE_MCP_INVESTIGATOR_NO_SANDBOX=1` で無効にします。MCP ツールのキャプチャも同じです。

### analyze コマンド

| オプション | 短縮形 | 説明 |
|-----------|--------|------|
| `--pattern` | `-p` | 表示する文字列が Python の正規表現に一致するフローだけを表示（大文字・小文字は区別しない） |
| `--domain` | `-d` | ホスト名に文字列がそのまま含まれるフローだけを表示 |
| `--method` | `-m` | メソッドが値と同じフローだけを表示（大文字・小文字は区別しない） |
| `--body` | `-b` | リクエスト/レスポンスのヘッダーとボディを、切らずに表示（mitmproxy の `flow_detail=4`） |

`--domain`・`--method`・`--pattern` を併用すると、すべてに一致するフローだけを表示します。`--domain` は capture・analyze・export で同じ規則です。ホスト名（または `Host` ヘッダー）に文字列がそのまま含まれるフローに一致し、大文字・小文字は区別しません。`.` などの記号はその文字として扱います（`note.com` は `notexcom` に一致しません）。値は正規表現の記号を逃がしてから mitmproxy のフィルター式 `~d "<逃がした値>"` にします。

`--method` は MCP ツールの `investigator_analyze` の `method` と同じ規則です。値は正規表現ではないので、`GET|POST` のように複数のメソッドは指定できません。

`--pattern` はフローごとに照らします。一致したフローは全部の行を表示し、一致しないフローは 1 行も表示しません。照らす対象はそのフローで表示する文字列です。`--body` が無ければリクエストの行と応答の行、あればヘッダーとボディも含みます。`^` と `$` は各行の先頭と末尾に一致します。複数の語のどれかに一致させるには `login|session|auth` と書きます（`\|` は `|` という文字に一致します）。正規表現が不正なときは `❌ Invalid --pattern ...` を表示して終了コード 1 で終わります。

`Found N matching request(s)` の N は、表示したフローの数です。URL は切らずに全部表示し、端末の幅によって結果は変わりません。応答もエラーも記録されていない HTTP のフローは、mitmdump と同じく表示せず、数えません。

analyze は mitmdump を起動せず、mitmproxy の Python API でファイルを読みます（mitmdump の設定ファイル `~/.mitmproxy/config.yaml` は読みません）。ファイルを読めないときや途中で壊れているときは、どの例外でも、フローを表示せずに `❌ Failed reading <ファイル>: <例外の型>: <理由>` を表示して終了コード 1 で終わります。ファイルを全部読み込んでから表示するので、大きなファイルではその分のメモリを使います。mitmproxy が無いときは `❌ mitmproxy not installed. Run: uv sync --group dev` を表示して終了コード 1 で終わります。

### export コマンド

| オプション | 短縮形 | デフォルト | 説明 |
|-----------|--------|-----------|------|
| `--output` | `-o` | `traffic.json` | 出力JSONファイル |
| `--domain` | `-d` | なし | ホスト名に文字列がそのまま含まれるフローだけを書き出す（analyze と同じ規則で、mitmproxy のフィルターで判定） |

JSON は、1 つの HTTP のフローを 1 件とする配列です。

```json
{
  "request": {
    "method": "GET",
    "url": "https://note.com/api/v3/notes/n7379c02632c9",
    "headers": [["accept", "application/json"]],
    "body": "",
    "body_encoding": "text"
  },
  "response": {
    "status_code": 200,
    "headers": [["set-cookie", "a=1"], ["set-cookie", "b=2"]],
    "body": "iVBORw0KGgo=",
    "body_encoding": "base64"
  }
}
```

- `headers` は `[名前, 値]` の配列です。同じ名前のヘッダーも、記録された順に 1 つずつ入ります
- `body_encoding` が `text` なら、`body` は展開（gzip など）して読んだ文字列です。文字コードは `content-type` の `charset`、無ければ UTF-8 です
- `body_encoding` が `base64` なら、`body` は文字列として読めなかった本文（画像など）の、記録されたままのバイト列です。`content-encoding` があるときは展開前のバイト列です
- 本文が記録されていなければ、`body` も `body_encoding` も `null` です
- 応答が無いフローには `response` がありません
- URL とヘッダーに UTF-8 として読めないバイトがあると、そのバイトを `\udcXX` と書きます。Python では `値.encode("utf-8", "surrogateescape")` で元のバイト列に戻ります

JSON はヘッダーを全部含むので、umask にかかわらず 600 で保存します。同じディレクトリの一時ファイル（`<出力ファイル名>.` で始まる名前、権限 600）に書いてから置き換えるので、`/dev/stdout` は指定できません。キャプチャのファイルを読めないときや途中で壊れているときは、analyze と同じく `❌ Failed reading <ファイル>: <例外の型>: <理由>` を表示して終了コード 1 で終わり、JSON は書きません（既にあるファイルも変えません）。

## MCPツール（AI自律調査用）

AI（Claude Code/Claude Desktop）がMCPツールを直接呼び出してAPI調査を自律実行できます。
MCP サーバー・mitmproxy・ブラウザは、すべて手元の PC で動きます。

```
Claude Code ──stdio──► Investigator MCP Server（uv run python -m note_mcp）
                          ├─► mitmdump（127.0.0.1:8080、キャプチャを $APP_DATA_DIR に保存）
                          └─► Playwright の Chromium（手元のデスクトップにウィンドウを表示。プロキシは 127.0.0.1:8080）
```

### 前提条件

次のコマンドと環境変数で起動します:

```bash
INVESTIGATOR_MODE=1 \
USE_FILE_SESSION=1 \
NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ> \
APP_DATA_DIR=<キャプチャの保存先> \
uv run python -m note_mcp
```

`USE_FILE_SESSION=1` と空でない `NOTE_MCP_DATA_DIR` がそろっていなければ、サーバーは `RuntimeError`（足りない変数と設定の例を含む）で起動しません。そろっていれば、`note_login` を含む `note_*` のツールもファイルのセッションだけを使います。

Claude Code に登録するときは、MCP の設定（例 `.mcp.json`）に stdio のサーバーとして書きます:

```json
{
  "mcpServers": {
    "note-investigator": {
      "command": "uv",
      "args": ["--directory", "<リポジトリのパス>", "run", "python", "-m", "note_mcp"],
      "env": {
        "INVESTIGATOR_MODE": "1",
        "USE_FILE_SESSION": "1",
        "NOTE_MCP_DATA_DIR": "<開発用のデータディレクトリ>",
        "APP_DATA_DIR": "<キャプチャの保存先>"
      }
    }
  }
}
```

ツールの失敗（`Error: ...` の文言を含む）は、`isError: true` の結果になります。セッションが無いときの `investigator_get_status` と、一致するリクエストが無いときの `investigator_analyze`・`investigator_get_traffic` は、通常の結果です。

### キャプチャ制御ツール

#### investigator_start_capture

キャプチャセッションを開始します。

```
investigator_start_capture(domain: str, port: int = 8080) -> str
```

| パラメータ | 型 | デフォルト | 説明 |
|-----------|-----|-----------|------|
| domain | str | - | キャプチャ対象ドメイン（例: "note.com"）。note.com の API は `https://note.com/api/…` なので、`api.note.com` では記録されない |
| port | int | 8080 | プロキシポート |

**戻り値**: セッション開始のメッセージ。同じ domain と port で動いているセッションがあれば、それを使います。domain か port が違うとき、またはブラウザか mitmdump が終わっているときはエラーを返すので、`investigator_stop_capture` で止めてから開始します

#### investigator_stop_capture

キャプチャセッションを停止します。

```
investigator_stop_capture() -> str
```

**戻り値**: セッション終了のメッセージ

#### investigator_get_status

現在のキャプチャセッション状態を取得します。

```
investigator_get_status() -> str
```

**戻り値**: セッション状態（JSON形式。`active`・`domain`・`output_file`・`proxy_running`。セッションが無ければ `active` だけ）

### ブラウザ操作ツール

#### investigator_navigate

指定URLに移動します。

```
investigator_navigate(url: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| url | str | 移動先URL |

**戻り値**: ナビゲーション結果（成功/失敗、ページタイトル）

#### investigator_click

セレクタで指定した要素をクリックします。

```
investigator_click(selector: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| selector | str | CSSセレクタ |

**戻り値**: クリック結果（成功/失敗）

#### investigator_type

指定要素にテキストを入力します。

```
investigator_type(selector: str, text: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| selector | str | CSSセレクタ |
| text | str | 入力テキスト |

**戻り値**: 入力結果（成功/失敗）

Playwright の `fill` で丸ごと流し込みます。題の `textarea` などに使い、キーごとの入力が要る要素（本文の `div.ProseMirror`）には `investigator_type_keys` を使います。

#### investigator_press_key

今フォーカスがある要素でキーを押します（Playwright の `page.keyboard.press`）。

```
investigator_press_key(key: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| key | str | Playwright の書き方のキー（例: `Enter`、`Shift+Enter`、`Backspace`） |

**戻り値**: `Pressed <key>`。Playwright が知らないキーはツールのエラーになります

#### investigator_type_keys

今フォーカスがある要素へ、テキストをキーで 1 文字ずつ入力します（Playwright の `page.keyboard.type`）。

```
investigator_type_keys(text: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| text | str | 入力テキスト |

**戻り値**: `Typed <文字数> character(s) key by key`

#### investigator_screenshot

現在のページの、表示中の範囲のスクリーンショットを取得します。

```
investigator_screenshot() -> Image
```

**戻り値**: PNG の画像 1 つ（MCP の `ImageContent`）。モデルが画像として見られます

#### investigator_get_page_content

現在のページのHTMLを取得します。

```
investigator_get_page_content() -> str
```

**戻り値**: ページのHTMLコンテンツ

### トラフィック分析ツール

#### investigator_get_traffic

キャプチャしたトラフィック一覧を取得します。

```
investigator_get_traffic(pattern: str | None = None) -> str
```

| パラメータ | 型 | デフォルト | 説明 |
|-----------|-----|-----------|------|
| pattern | str | None | URLパターンでフィルタ（正規表現） |

**戻り値**: トラフィック一覧（JSON形式）。1 つの HTTP のフローが 1 件で、`status` は応答のステータスコード（応答が無くエラーだけなら 0）。`url` は切らず、`pattern` は URL 全体から探す（大文字・小文字を区別）。mitmdump は起動せず、mitmproxy の Python API でファイルを読む。キャプチャの途中で末尾のフローが書きかけなら `Error: Failed reading ...` を返すので、もう一度呼ぶ。mitmdump が途中で終了していると、途中までの一覧ではなく `Error: mitmdump exited ...` を返す

#### investigator_analyze

特定パターンのトラフィックを詳細分析します。

```
investigator_analyze(pattern: str, method: str | None = None) -> str
```

| パラメータ | 型 | デフォルト | 説明 |
|-----------|-----|-----------|------|
| pattern | str | - | URLパターン（正規表現） |
| method | str | None | HTTPメソッドでフィルタ |

**戻り値**: 分析結果（リクエスト/レスポンス詳細）

#### investigator_export

キャプチャデータをJSONファイルにエクスポートします。

```
investigator_export(output_path: str) -> str
```

| パラメータ | 型 | 説明 |
|-----------|-----|------|
| output_path | str | 出力ファイルパス |

**戻り値**: エクスポート結果（ファイルパス、レコード数）。ファイルの権限は 600

### AI自律調査ワークフロー例

#### 例1: note.com記事作成APIの調査

```
# 1. キャプチャ開始
→ investigator_start_capture(domain="note.com")

# 2. note.comにアクセス
→ investigator_navigate("https://note.com/")

# 3. ログインボタンをクリック
→ investigator_click("button.login")

# 4. 認証情報を入力（セッション復元される場合は不要）
→ investigator_type("input[name=email]", "...")
→ investigator_type("input[name=password]", "...")
→ investigator_click("button[type=submit]")

# 5. 記事作成画面に移動
→ investigator_navigate("https://note.com/notes/new")

# 6. 記事内容を入力
→ investigator_click("textarea[placeholder=\"記事タイトル\"]")
→ investigator_type("textarea[placeholder=\"記事タイトル\"]", "テスト記事")
→ investigator_click("div.ProseMirror")
→ investigator_type_keys("1行目")
→ investigator_press_key("Shift+Enter")
→ investigator_type_keys("2行目")

# 7. 下書き保存（APIリクエスト発生）
→ investigator_click("button.save-draft")

# 8. draft_save APIを分析
→ investigator_analyze(pattern="draft_save", method="POST")

# 9. 結果をエクスポート
→ investigator_export(output_path="draft_save.traffic.json")

# 10. キャプチャ終了
→ investigator_stop_capture()
```

#### 例2: 画像アップロードAPIの調査

```
# 1. キャプチャ開始
→ investigator_start_capture(domain="note.com")

# 2. 記事編集画面に移動
→ investigator_navigate("https://note.com/notes/new")

# 3. 画像アップロードボタンをクリック
→ investigator_click("button.upload-image")

# 4. POSTリクエストを分析
→ investigator_analyze(pattern="upload", method="POST")

# 5. レスポンス形式を確認
→ investigator_get_traffic(pattern="upload")

# 6. キャプチャ終了
→ investigator_stop_capture()
```

### 技術的な注意事項

#### セッション管理

- キーリングは読まず、ファイルのセッションだけを使う（`USE_FILE_SESSION=1`、`NOTE_MCP_DATA_DIR` に `session.json`）。開発用アカウントのセッションを指す
- `NOTE_MCP_DATA_DIR` にセッションのファイルが無ければ、ログインしていない状態で始まる
- キャプチャは `APP_DATA_DIR` に `capture_<UNIX 時刻>.flow` として、権限 600 で保存。`APP_DATA_DIR` が未設定または空なら `investigator_start_capture` はエラーを返す

#### ネットワーク

- mitmdump は `127.0.0.1` だけで待ち受ける（`--set listen_host=127.0.0.1`）。同じ LAN のほかの機械からはプロキシを使えない

#### HTTPS証明書

- `--ignore-certificate-errors` フラグでHTTPS通信をキャプチャ
- 証明書インストールは不要

#### Issue#15の教訓

- `subprocess.PIPE` → `subprocess.DEVNULL`（バッファブロッキング回避）
- `localhost` → `127.0.0.1`（WSL2互換性）
- mitmdump の stderr は PIPE ではなくパスの無い一時ファイル（`tempfile.TemporaryFile`）に書き、起動の途中で終了したときだけ読んでエラーに入れる（Issue #358）。stdout は DEVNULL のまま

## トラブルシューティング

### mitmproxyが見つからない

```bash
# 開発依存関係をインストール
uv sync --group dev
```

### ブラウザが起動しない

```bash
# Playwrightブラウザをインストール
uv run playwright install chromium
```

サンドボックスが使えない環境（一部の WSL2 など）では、`NOTE_MCP_INVESTIGATOR_NO_SANDBOX=1` を設定します。

### セッションが復元されない

1. `note_login` MCPツールでログインしてから、キャプチャを開始する（`note_login` は別のブラウザを使うので、開いているキャプチャのブラウザはログインしない）。保存済みのセッションが壊れているときは、先に `note_logout` で削除する
2. `note_check_auth` で認証状態を確認
3. それでも復元されない場合は `--no-session` で手動ログイン

### ポートが使用中

起動する前にポートで別のプロセスが接続を受け付けていると、mitmdump を起動せずに `Port 8080 is already accepting connections. ...` のエラーになります。mitmdump が起動の途中で終了したときは、終了コードと mitmdump の stderr がエラーに入ります（mitmdump はポートを使えなかった理由などのログを stdout に出すので、stderr には `Error logged during startup, exiting...` だけが入ることがあります）。起動してから 8 秒以内に接続を受け付けなければ、mitmdump を止めてエラーにします。

```bash
# 別のポートを使用
uv run python -m note_mcp.investigator capture --port 8888
```

### WSL2環境でのネットワーク問題

WSL2では `localhost` の名前解決が不安定な場合があります。
investigatorは内部で `127.0.0.1` を使用するよう修正済みですが、
他のツールと連携する際は `127.0.0.1` を明示的に使用してください。

### プロキシ経由でリクエストがタイムアウトする

過去に `subprocess.PIPE` によるバッファブロッキング問題がありました（Issue #15）。
現在は修正済みですが、同様の問題が発生した場合：

1. mitmproxyを直接起動してcurlでテスト
   ```bash
   uv run mitmdump --mode regular@8080 -w test.flow &
   curl -x http://127.0.0.1:8080 -k https://example.com
   ```
2. これが成功する場合、ProxyManagerのsubprocess処理に問題あり
3. 詳細は [Issue #15](https://github.com/drillan/note-mcp/issues/15) を参照

## 関連Issue

- [#15](https://github.com/drillan/note-mcp/issues/15) - subprocess.PIPEによるプロキシブロッキング問題
- [#14](https://github.com/drillan/note-mcp/issues/14) - 引用（blockquote）の出典入力機能

## 注意事項

- キャプチャデータにはセッション情報が含まれる可能性があるため、共有時は注意
- mitmproxyはHTTPSトラフィックを復号するため、開発・調査目的でのみ使用
- note.comの利用規約に従い、調査目的での使用に留める
