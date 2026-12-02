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

HTTP のサーバーには認証がありません。ポートに届く端末なら、どこからでも保存済みのセッションで記事の作成・編集・公開と下書きの削除ができます。

`--host` に `0.0.0.0` や LAN のアドレスを渡すと、LAN のほかの端末からも操作できるようになります。次の Host・Origin の検査では、この操作を防げません。信頼できる端末だけが届くネットワークで使ってください。

## Host・Originの検査

`python -m note_mcp --http` で起動したサーバーは、待ち受けるアドレスにかかわらず、リクエストの `Host` と `Origin` のヘッダーを検査します。ブラウザで開いた外部のサイトが、DNS rebinding で手元のサーバーを操作することを防ぐためです。

| リクエスト | 応答 |
|-----------|------|
| 許可されていない `Host` | 421 |
| 許可されていない `Origin` | 403 |

許可される `Host` は、`127.0.0.1`、`localhost`、`::1` と、接続を受けたサーバー側の IP アドレスです。ポートは比べません。`Origin` の無いリクエストは、`Host` だけを検査します。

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
