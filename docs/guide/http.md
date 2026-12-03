# HTTPで起動する

MCPサーバーは通常、クライアントが stdio で起動します。`--http` を付けると、HTTP で接続を待ち受けるサーバーとして起動します。

```bash
uv run python -m note_mcp --http
```

既定では `127.0.0.1` のポート 9000 で待ち受け、MCP のエンドポイントは `http://127.0.0.1:9000/mcp` です。

| オプション | 既定値 | 説明 |
|-----------|--------|------|
| `--host` | `127.0.0.1` | 待ち受けるアドレス |
| `--port` | `9000` | 待ち受けるポート |

## 認証が無いことへの注意

HTTP のサーバーには認証がありません。ポートに接続できる端末なら、どこからでも次の操作ができます。

- 保存済みのセッションでの記事の作成・編集・公開と、下書きの削除
- サーバーを動かしている PC のファイルの読み取り。`note_insert_attachment` と `note_create_from_file` はサーバー側のパスを受け取るので、サーバーのユーザーが読めるファイルを下書きに添付したり、本文に取り込んだりできます。`USE_FILE_SESSION=1` のときは、ログイン用の cookie が入った `session.json` も対象です

Investigator モード（note.com の API を調べるための、通信の記録とブラウザ操作の機能）を有効にすると、操作できる範囲がさらに広がります。`investigator_navigate` はサーバー側のブラウザで指定された URL を開き、`investigator_export` は指定されたパスにファイルを書きます。サーバーのユーザーが読めるファイルを `file://` の URL で読み取られることや、既存のファイルを上書きされることがありえます（Chromium が `file://` のファイルを開き、内容を読めることは確認済みです）。

`--host` に `0.0.0.0` や LAN のアドレスを渡すと、LAN のほかの端末からも操作できるようになります。次の Host・Origin の検査では、この操作を防げません。信頼できる端末だけが接続できるネットワークで使ってください。

## Host・Originの検査

`python -m note_mcp --http` で起動したサーバーは、待ち受けるアドレスにかかわらず、リクエストの `Host` と `Origin` のヘッダーを検査します。ブラウザで開いた外部のサイトが、DNS rebinding で手元のサーバーを操作することを防ぐためです。

| リクエスト | 応答 |
|-----------|------|
| 許可されていない `Host` | 421 |
| 許可されていない `Origin` | 403 |

許可される `Host` は、`127.0.0.1`、`localhost`、`::1` と、接続を受けたサーバー側の IP アドレスです。ポートは比較しません。`Origin` の無いリクエストは、`Host` だけを検査します。

### ホスト名でLANから接続する

`mymachine.local` のようなホスト名で接続すると 421 になります。fastmcp の設定 `FASTMCP_HTTP_ALLOWED_HOSTS` に、許可するホスト名を JSON の配列で渡してください。

```bash
FASTMCP_HTTP_ALLOWED_HOSTS='["mymachine.local"]' \
uv run python -m note_mcp --http --host <LAN のアドレス>
```

`"*"` を入れるとすべての `Host` が許可され、検査の意味がなくなります。

## fastmcp runで起動する場合

`fastmcp run` は `python -m note_mcp` の処理を通らないので、既定では `Host` と `Origin` を検査しません。`FASTMCP_HTTP_HOST_ORIGIN_PROTECTION=true` を付けて起動してください。

```bash
FASTMCP_HTTP_HOST_ORIGIN_PROTECTION=true \
uv run fastmcp run src/note_mcp/server.py:mcp --transport http --host 127.0.0.1 --port 9000
```
