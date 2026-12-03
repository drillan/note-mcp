# Investigatorツールリファレンス

note-mcpのInvestigatorモードが提供する13のMCPツールのリファレンスです。

## 概要

InvestigatorツールはAIエージェントによるnote.com APIの調査を支援します。mitmproxyとPlaywrightを使用してHTTPトラフィックをキャプチャ・分析します。

### 必要な環境

Investigator は、このリポジトリを clone した環境から使う機能です。`typer` と `mitmproxy` は依存の dev グループにあるので、note-mcp をパッケージとしてインストールしただけでは動きません。

```bash
uv sync --group dev
uv run playwright install chromium
```

mitmdump を起動するときは、note-mcp を動かしている Python と同じ環境に入っているコマンドを直接使います（`uv run` は通しません）。無ければ `mitmproxy is not installed. Run: uv sync --group dev` のエラーになります。

### 有効化

Investigatorモードを有効にするには、環境変数を設定します：

```bash
export INVESTIGATOR_MODE=1
export APP_DATA_DIR=/path/to/captures  # キャプチャの保存先（必須）
export USE_FILE_SESSION=1              # セッションをファイルから読む（必須）
export NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>  # セッションのファイルの置き場所（必須）
```

`INVESTIGATOR_MODE=1` の代わりに `uv run python -m note_mcp --investigator` で起動しても、同じく investigator モードになります。

`APP_DATA_DIR` はキャプチャのファイル（`capture_<UNIX 時刻>.flow`）を保存するディレクトリです。無ければ `investigator_start_capture` が作ります。未設定または空のときは、キャプチャを開始せずにエラーを返します。

### 手元で動かす

investigator はキーリングのセッションを読みません。手元のキーリングには本番のアカウントのセッションがあることがあり、それを読むと本番のアカウントでログインした状態でキャプチャが始まるためです。`USE_FILE_SESSION=1` と、空でない `NOTE_MCP_DATA_DIR` で、開発用アカウントのセッションのファイル（`<NOTE_MCP_DATA_DIR>/session.json`）を指してください。e2e と同じ開発用のデータディレクトリ（[開発用アカウントでの実行](../development/testing.md)）を使えます。

```bash
INVESTIGATOR_MODE=1 \
USE_FILE_SESSION=1 \
NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ> \
APP_DATA_DIR=<キャプチャの保存先> \
uv run python -m note_mcp
```

- `USE_FILE_SESSION=1` と空でない `NOTE_MCP_DATA_DIR` がそろっていなければ、investigator モードの MCP サーバー（`--investigator` または `INVESTIGATOR_MODE=1`）は起動しません。`RuntimeError` が送出され、メッセージに足りない変数と設定の例が入ります。こうしておくと、`note_login` を含む `note_*` のツールも、ファイルのセッションだけを読み書きします
- `NOTE_MCP_DATA_DIR` のディレクトリやセッションのファイルがあるかは確認しません。セッションが見つからなければ、ログインしていない状態でキャプチャが始まります
- プロキシ（mitmdump）は `127.0.0.1` だけで待ち受けます（`--set listen_host=127.0.0.1`）。ブラウザも `127.0.0.1` のプロキシを使うので、同じ LAN のほかの端末からはプロキシを使えません

`--http` を付けて起動するときの待ち受けるアドレスと注意は、[HTTPで起動する](../guide/http.md)を参照してください。

CLI の `capture`（`uv run python -m note_mcp.investigator capture`）も、`--no-session` を付けない限り同じ 2 つの変数を求めます。足りなければ、プロキシもブラウザも起動せずに `❌ Error: ...` を出して終了コード 1 で終わります。

### Chromium のサンドボックス

キャプチャのブラウザは、Chromium のサンドボックスを有効にして起動します。任意の URL を開けるので、悪意のあるページから手元の PC を守るためです。WSL2 などでサンドボックスが使えず、ブラウザが起動しないときだけ、次の環境変数で無効にしてください。`1` 以外の値では無効になりません。MCP サーバーと CLI の `capture` の両方に効きます。

```bash
export NOTE_MCP_INVESTIGATOR_NO_SANDBOX=1
```

### 用途

- 未ドキュメントのAPIエンドポイント調査
- リクエスト/レスポンスパターンの分析
- 新機能実装前のAPI動作確認

---

## セッション管理ツール

### investigator_start_capture

キャプチャセッションを開始します。

```
note.comドメインのトラフィックキャプチャを開始してください
```

**パラメータ**

| 名前 | 型 | 必須 | デフォルト | 説明 |
|------|-----|------|------------|------|
| `domain` | str | はい | - | キャプチャ対象ドメイン（例: note.com）。note.com の API は `https://note.com/api/…` なので、`api.note.com` では記録されない |
| `port` | int | いいえ | 8080 | プロキシポート |

**動作**

1. mitmproxyをバックグラウンドで起動
2. Playwrightブラウザをプロキシ経由で起動
3. `note_login` で保存したセッションがあれば、その Cookie をブラウザに設定（保存済みのセッションが無い・期限切れのときは、ログインしていない状態で開始）
4. 指定ドメインへのHTTPトラフィックをキャプチャ開始。ファイルに保存されるのは、ホスト名（または `Host` ヘッダー）に `domain` の文字列がそのまま含まれるフローだけです。大文字・小文字は区別せず、`.` などの記号は正規表現の記号ではなくその文字として扱います（`note.com` なら `api.note.com` にも一致し、`notexcom` には一致しません）。`domain` は正規表現の記号をエスケープしてから mitmproxy のフィルター式 `~d "<エスケープした domain>"` にして渡します

キャプチャは `$APP_DATA_DIR/capture_<UNIX 時刻>.flow` に保存されます。ログイン中の通信には cookie が入るので、ファイルの権限は umask にかかわらず 600（自分だけが読み書きできる）です。mitmdump を起動する前に 600 の空のファイルを作り、mitmdump はそのファイルに書き込みます。CLI の `capture` の `--output` も同じです。

- 同じ名前のファイルがあれば、新しいファイルに置き換えます。シンボリックリンクなら、リンクが通常のファイルに置き換わり、リンク先は変わりません。mitmdump の起動に失敗しても、前の内容は戻りません
- ファイルを 600 で作れなければ、mitmdump を起動せずに `Could not create the capture file <ファイル>: <理由>` のエラーを返します
- `APP_DATA_DIR` のディレクトリと、以前に保存したキャプチャのファイルの権限は変えません。以前のファイルは `chmod 600` で狭めてください
- 600 の権限が効くのは POSIX（Linux、macOS）だけです

**戻り値**

```
Capture session started for domain: note.com, port: 8080
```

`APP_DATA_DIR` が未設定または空のときは、ブラウザもプロキシも起動せずに次のエラーを返します。

```
Error: Failed to start capture session: APP_DATA_DIR が設定されていません。キャプチャの保存先のディレクトリを APP_DATA_DIR で指定してください
```

`USE_FILE_SESSION=1` と空でない `NOTE_MCP_DATA_DIR` がそろっていないときも、ブラウザもプロキシも起動せずにエラーを返します（[手元で動かす](#手元で動かす)。通常は MCP サーバーの起動の時点で止まります）。

```
Error: Failed to start capture session: investigator はキーリングのセッションを読みません（本番のアカウントのセッションとの取り違えを防ぐため）。ファイルのセッションの置き場所を指定してください。未設定: USE_FILE_SESSION。例: USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>
```

プロキシやブラウザの起動、保存済みのセッションの復元が途中で失敗したときは、それまでに起動したプロキシとブラウザを終了してからエラーを返します。復元の失敗には、セッションのファイルを読めない、保存済みのセッションが壊れている、ブラウザに Cookie を設定できない、があります。失敗したセッションは残らないので、次の `investigator_start_capture` で新しく開始できます。エラーの形は例外の種類で変わり、`RuntimeError`（プロキシがポートで接続を受け付けない、など）は `Error: Failed to start capture session: <内容>`、それ以外は `Error calling tool 'investigator_start_capture': <内容>` です（[エラーレスポンス](#エラーレスポンス)）。Playwright が 30 秒以内に起動しないときは後者の形（`Playwright did not start within 30.0 seconds`）です。Playwright の起動中に呼び出しが取り消されたときは、起動を待ってから閉じ、取り消しを伝えます。保存済みのセッションが壊れているときは、`note_logout` で削除してから `note_login` でログインし直してください（`note_login` だけでは同じエラーで止まります）。

既にキャプチャのセッションがあるときは、次のようになります。

- 同じ `domain` と `port` で動いていれば、そのセッションをそのまま使い、上と同じ文言を返します
- `domain` か `port` が違えば、セッションを変えずにエラーを返します
- mitmdump が途中で終了している、ブラウザが閉じている、ツールが操作するタブ（最初のタブ）が閉じている、のどれかなら、その理由をエラーで返します

```
Error: Failed to start capture session: A capture session is already running for domain: note.com, port: 8080. Call investigator_stop_capture before starting another one.
Error: Failed to start capture session: The existing capture session is not running: The browser is closed. Call investigator_stop_capture, then start again.
```

どちらのエラーでも、`investigator_stop_capture` で止めてから開始し直してください。

プロキシ（mitmdump）は、起動してからポートで接続を受け付けるまで最大 8 秒待ちます。起動できなかったときは、次のどれかを返します。

```
Error: Failed to start capture session: Port 8080 is already accepting connections. Stop the process using it or choose another port.
Error: Failed to start capture session: mitmdump exited with exit code <終了コード> while starting on port 8080: <mitmdump の stderr>
Error: Failed to start capture session: mitmdump did not accept connections on port 8080 within 8.0 seconds
```

1 つ目は、起動する前にポートで別のプロセスが接続を受け付けていたときで、mitmdump は起動しません。2 つ目は、mitmdump が起動の途中で終了したときです。mitmdump はログ（ポートを使えなかった理由など）を stdout に出し、stdout は捨てているので、stderr には `Error logged during startup, exiting...` の 1 行だけが入ることがあります。stderr はパスの無い一時ファイルに書き、ファイルとして残しません。

---

### investigator_stop_capture

キャプチャセッションを停止します。

```
キャプチャセッションを停止してください
```

**パラメータ**

なし

**動作**

1. ブラウザを閉じる
2. プロキシを停止（SIGTERM から 5 秒以内に終わらなければ SIGKILL で止める）
3. セッションを終了

記録はキャプチャ中にプロキシが `$APP_DATA_DIR/capture_<UNIX 時刻>.flow` へ書き込んでおり、停止後もこのファイルは残ります。停止するとセッションが無くなるので、`investigator_get_traffic`・`investigator_analyze`・`investigator_export` などは `Error: No active capture session. Start one first.` を返します。トラフィックの取得や書き出しは停止する前に行ってください。

**戻り値**

```
Capture session stopped
```

ブラウザやプロキシの終了に失敗したときは、ツールのエラー `Error calling tool 'investigator_stop_capture': <内容>` になります。どれかの終了に失敗しても残りは終了させ、最初の失敗を返します（2 つ目以降の失敗は、最初の失敗の例外の注記（`__notes__`）とログに残し、ツールのエラーの内容には出しません）。このときもセッションは終了したものとして扱うので、次の `investigator_start_capture` で新しく開始できます。

**MCP サーバーの停止時**

キャプチャ中に MCP サーバーが止まると（クライアントが stdio を閉じたとき、HTTP サーバーの停止、SIGTERM、Ctrl-C（SIGINT））、`investigator_stop_capture` と同じようにブラウザを閉じ、プロキシを停止します。`.flow` ファイルは残ります。SIGTERM・SIGINT のときは閉じてから同じシグナルで終わり（終了コードは SIGTERM で 143、SIGINT で 130）、閉じる処理が止まったら 2 回目の同じシグナルで終わります。ただし `--http` で起動したときは、HTTP サーバーが止まったあとの 2 回目のシグナルが効かないため、SIGKILL で終わらせます。SIGKILL で終わったときは閉じません。

---

### investigator_get_status

現在のキャプチャセッション状態を取得します。

```
キャプチャセッションの状態を確認してください
```

**パラメータ**

なし

**戻り値**

```json
{
  "active": true,
  "domain": "note.com",
  "output_file": "/path/to/captures/capture_1796215476.flow",
  "proxy_running": true
}
```

`output_file` はキャプチャのファイル、`proxy_running` は mitmdump が動いているかです。`active` はセッションがあるかを表し、ブラウザや mitmdump が終わっていても、`investigator_stop_capture` で止めるまでは `true` です。セッションが無いときは `{"active": false}` の形だけを返します。

---

## ブラウザ操作ツール

### investigator_navigate

指定URLに移動します。

```
https://note.com に移動してください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `url` | str | はい | 移動先URL |

**動作**

ブラウザを指定URLに移動させます。トラフィックは自動的にキャプチャされます。

**戻り値**

```
Navigated to https://note.com, title: note｜つくる、つながる、とどける。
```

---

### investigator_click

セレクタで指定した要素をクリックします。

```
button.login-btn をクリックしてください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `selector` | str | はい | CSSセレクタ |

**動作**

CSSセレクタを使用してページ上の要素を特定し、クリックします。クリックにより発生するHTTPリクエストはキャプチャされます。

**戻り値**

```
Clicked button.login-btn
```

---

### investigator_type

指定要素にテキストを入力します。

```
input[name="email"] に test@example.com を入力してください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `selector` | str | はい | CSSセレクタ |
| `text` | str | はい | 入力テキスト |

**動作**

Playwright の `fill` で、入力欄にテキスト全体を一度に入力します。タイトルの `textarea` などに使えます。キーごとの入力が要る要素（本文の `div.ProseMirror` など）には `investigator_type_keys` を使います。`fill` が ProseMirror のエディタに効くかは未確認です。

**戻り値**

```
Typed text into input[name="email"]
```

---

### investigator_press_key

今フォーカスがある要素でキーを押します。

```
Shift+Enter を押してください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `key` | str | はい | キー。Playwright の `keyboard.press` の書き方（例: `Enter`、`Shift+Enter`、`Backspace`） |

**動作**

Playwright の `page.keyboard.press(key)` でキーを押します。押す先は今フォーカスがある要素なので、先に `investigator_click` で要素を選びます。押したことで発生する HTTP リクエストはキャプチャされます。Playwright が知らないキーを渡すと、Playwright のエラーがそのままツールのエラーになります（`Error calling tool 'investigator_press_key': ... Unknown key: "..."`）。

**戻り値**

```
Pressed Shift+Enter
```

---

### investigator_type_keys

今フォーカスがある要素へ、テキストをキーで 1 文字ずつ入力します。

```
本文に「テスト記事」と打ち込んでください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `text` | str | はい | 入力テキスト |

**動作**

Playwright の `page.keyboard.type(text)` で、1 文字ずつキーの入力として送ります。ProseMirror のエディタ（note.com の本文の `div.ProseMirror`）のように、キーごとの入力が要る要素に使います。先に `investigator_click` で要素にフォーカスを移します。改行は `investigator_press_key` で `Enter` や `Shift+Enter` を押し分けます。

**戻り値**

戻り値の数は `text` の文字数（Python の `len`）です。

```
Typed 5 character(s) key by key
```

---

### investigator_screenshot

現在のページのスクリーンショットを取得します。

```
現在のページのスクリーンショットを取得してください
```

**パラメータ**

なし

**戻り値**

PNG の画像 1 つを、MCP の画像（`ImageContent`、MIME タイプは `image/png`）で返します。撮るのは表示中の範囲だけで、スクロールしないと見えない部分は含みません。

---

### investigator_get_page_content

現在のページのHTMLを取得します。

```
現在のページのHTMLを取得してください
```

**パラメータ**

なし

**戻り値**

ページの完全なHTMLソースを返します。

---

## トラフィック分析ツール

### investigator_get_traffic

キャプチャしたトラフィック一覧を取得します。

```
キャプチャしたトラフィックを表示してください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `pattern` | str | いいえ | URLパターンでフィルタ（正規表現） |

**戻り値**

1 つの HTTP のフロー（リクエストとその応答）を 1 件として、`method`・`url`・`status`（応答のステータスコード）を返します。応答が無くエラーだけが記録されたフローの `status` は 0 です。応答とエラーの両方があるフローも 1 件で、`status` は応答のステータスコードです。

```json
[
  {
    "method": "GET",
    "url": "https://note.com/api/v3/notes/n7379c02632c9",
    "status": 200
  },
  {
    "method": "POST",
    "url": "https://note.com/api/v1/text_notes",
    "status": 201
  },
  {
    "method": "GET",
    "url": "https://note.com/api/v3/notes/n7379c02632c9",
    "status": 200
  }
]
```

`url` は切り詰めずに全体を返し、`pattern` は URL 全体から探します（大文字・小文字を区別します）。対象のメソッドは GET・POST・PUT・DELETE・PATCH です。応答もエラーも記録されていないリクエストは含みません。ファイルは mitmdump を起動せずに mitmproxy の Python API で読むので、端末の幅や mitmdump の設定ファイル `~/.mitmproxy/config.yaml` によって結果は変わりません。

キャプチャの途中でも呼べます。ファイルの末尾のフローが書きかけのときは、途中までの一覧ではなくエラーを返すので、もう一度呼んでください。

キャプチャしたトラフィックが無いときは `[]` を返します。次のどれかのときは、空のリストや途中までの一覧ではなく `Error: <内容>` を返します。

- mitmdump がキャプチャの途中で終了した（`Error: mitmdump exited with exit code <終了コード> during the capture: ...`）。終了するまでの通信は、エラーに書かれたファイルに残っています。CLI の `analyze` と `export` で読めます
- キャプチャのファイルが無い（`Error: Capture file not found: <ファイル>`）
- ファイルを開けない、または途中で壊れている（`Error: Failed reading <ファイル>: <例外の型>: <理由>`）
- URL に UTF-8 として読めないバイトがある（`Error: A URL in <ファイル> is not valid UTF-8: <URL>`）
- mitmproxy がインストールされていない（`Error: mitmproxy is not installed. Run: uv sync --group dev`）

`investigator_analyze`・`investigator_export` も同じエラーを返します。CLI の `analyze`・`export` も、ファイルを開けないときや途中で壊れているときは、`❌ Failed reading <ファイル>: <例外の型>: <理由>` を表示して終了コード 1 で終わります。

---

### investigator_analyze

特定パターンのトラフィックを詳細分析します。

```
/v3/notes パターンのトラフィックを分析してください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `pattern` | str | はい | URLパターン（正規表現） |
| `method` | str | いいえ | HTTPメソッドでフィルタ |

**戻り値**

パターンに一致したリクエストの数と、URL ごとの件数（多い順）を返します。`method` を指定すると `Method filter` の行が加わり、そのメソッドのリクエストだけを数えます。

```
Traffic Analysis for pattern: /api/
  Total requests: 3

Requests by URL:
  [2x] https://note.com/api/v3/notes/n7379c02632c9
  [1x] https://note.com/api/v1/text_notes
```

一致するリクエストが無いときは `No traffic matching pattern: <パターン>` を返します。

---

### investigator_export

キャプチャデータをJSONファイルにエクスポートします。

```
トラフィックを /tmp/capture.json にエクスポートしてください
```

**パラメータ**

| 名前 | 型 | 必須 | 説明 |
|------|-----|------|------|
| `output_path` | str | はい | 出力ファイルパス |

**戻り値**

```
Exported 42 requests to /tmp/capture.json
```

書き出すのは `investigator_get_traffic` と同じ `method`・`url`・`status` です。URL にトークンが入ることがあるので、ファイルは umask にかかわらず 600 で保存します。同じディレクトリの一時ファイルに書いてから置き換えるので、シンボリックリンクは通常のファイルに置き換わり、`/dev/stdout` は指定できません。ヘッダーと本文も書き出すには、CLI の `export` を使います。

リポジトリの中に書き出すときは、git の対象外になる `traffic.json` か `<名前>.traffic.json` の名前にしてください。

---

## 典型的なワークフロー

### APIエンドポイント調査

1. 認証（保存済みのセッションが無い場合）：
   ```
   note_loginでログインしてください
   ```

   `note_login` は別のブラウザを使うので、キャプチャを開始した後に実行しても、開いているキャプチャのブラウザはログインしません。開始した後でログインが必要になったら、`investigator_stop_capture` で止め、`note_login` の後に開始し直してください。

2. セッション開始：
   ```
   note.comのキャプチャを開始してください
   ```

3. 対象ページに移動：
   ```
   https://note.com/your_username/n/n1234567890ab に移動してください
   ```

4. 操作を実行：
   ```
   button.like-btn をクリックしてください
   ```

5. トラフィックを分析：
   ```
   /v3/notes パターンのトラフィックを分析してください
   ```

6. 結果をエクスポート：
   ```
   トラフィックを ./notes.traffic.json にエクスポートしてください
   ```

7. セッション停止：
   ```
   キャプチャを停止してください
   ```

## エラーレスポンス

ツールの失敗は、どれも `isError: true` の結果になります。`Error: ...` の文言も通常の結果ではありません。キャプチャのセッションが無いときの `investigator_get_status`（`active` が `false`）と、一致するリクエストが無いときの `investigator_analyze`・`investigator_get_traffic` は、通常の結果です。fastmcp のクライアントと、ツールの関数を Python から直接呼ぶ場合の扱いは、[MCPツールリファレンス](reference.md)の「エラーレスポンス」と同じです。

セッションが開始されていない場合：

```
Error: No active capture session. Start one first.
```

Playwright の操作がタイムアウトした場合（`investigator_navigate`・`investigator_click`・`investigator_type`。`investigator_press_key`・`investigator_type_keys` が使う `keyboard.press`・`keyboard.type` にはタイムアウトがありません）：

```
Error: Navigation to https://... timed out.
```

ツールが `Error: ...` の文言にしない失敗（Playwright の操作の失敗など）は、fastmcp が文言を組み立てます：

```
Error calling tool 'investigator_navigate': <内容>
```
