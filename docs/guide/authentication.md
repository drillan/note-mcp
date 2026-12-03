# 認証

note-mcpはnote.comへの認証をブラウザ経由で行い、セッション情報をOSのセキュアストレージに保存します。

## 認証フロー

### 手動ログイン

`note_login`ツールを使用してログインします：

```
note.comにログインしてください
```

1. Chromiumブラウザが起動し、note.comのログインページが表示されます
2. 手動でログイン情報を入力します（メールアドレス/パスワード、またはソーシャルログイン）
3. ログイン完了後、セッション情報が自動的に保存されます
4. ブラウザは自動的に閉じられます

タイムアウトはデフォルトで300秒（5分）です。

ログインしたかどうかは、ブラウザの cookie を note.com のユーザー情報の API（`GET /api/v1/current_user`）に送って判定します。

- ログインの途中でロゴを押すなどして、ログイン以外の note.com のページへ移っても、ログインしていなければ待ち続けます。ログインのページに戻って続けてください
- 問い合わせるのは、ログイン以外のページへ移ったときと、そのページに留まっている間の30秒ごとです
- 通信の失敗や HTTP 5xx など、「ログインしていない」以外の失敗は、そのままエラーにして終わります

保存済みのセッションがあると、その cookie をブラウザに入れて同じように判定します。

- 受け付けられれば、ログインのページを開かずに、そのアカウントのセッションを保存し直します
- 「ログインしていない」という応答なら、cookie を消してログインのページを開きます。`note_logout` は要りません
- それ以外の失敗は、そのままエラーにします

### 自動ログイン（E2Eテスト用）

`login_with_browser` に認証情報を渡すと、自動ログインを行います：

```python
from note_mcp.auth.browser import login_with_browser
from note_mcp.auth.session import SessionManager

# 認証情報を指定して自動ログイン
session = await login_with_browser(
    credentials=("username", "password")
)

# login_with_browser は保存しないので、必要なら呼び出し側で保存する
SessionManager().save(session)
```

`login_with_browser` はログインしたセッションを返すだけで、保存しません。保存してよいかを確かめてから、呼び出し側が `SessionManager().save(session)` で保存します。`note_login` はログインのあとに保存します。E2E テストは、セッションの持ち主が開発用アカウントのときだけ保存します（[テストガイド](../development/testing.md)）。

環境変数 `NOTE_USERNAME` と `NOTE_PASSWORD` を読むのは E2E テストだけで、`login_with_browser` と `note_login` は読みません。設定するのは開発用アカウントの認証情報に限ります。開発用アカウントのセッションの作り方と、認証情報の扱いは[テストガイド](../development/testing.md#dev-account-session)を参照してください。

**注意**: 自動ログイン中にreCAPTCHAや二段階認証（2FA）が検出された場合、`LoginError`例外が発生します。この場合は手動でログインし、セッションを保存してください。

(loginerror-exception)=

#### LoginError例外

自動ログイン時に以下の状況で`LoginError`例外が発生します：

| エラーコード | 説明 | 対処法 |
|-------------|------|--------|
| `RECAPTCHA_DETECTED` | reCAPTCHAが検出された | 手動でログインしセッションを保存 |
| `TWO_FACTOR_REQUIRED` | 二段階認証が要求された | 手動でログインしセッションを保存 |
| `INVALID_CREDENTIALS` | 認証情報が無効 | ユーザー名とパスワードを確認 |
| `LOGIN_TIMEOUT` | ログインがタイムアウト | 認証情報を確認するか、手動でログイン |
| `FORM_NOT_FOUND` | ログインフォームが見つからない | ページの読み込み状態を確認 |

```python
from note_mcp.models import LoginError

try:
    session = await login_with_browser(credentials=("user", "pass"))
except LoginError as e:
    print(f"ログイン失敗: {e.code}")
    print(f"対処法: {e.resolution}")
```

### 認証状態の確認

`note_check_auth`ツールで現在の認証状態を確認できます：

```
認証状態を確認してください
```

レスポンス例：
- 認証済み: `認証済みです。ユーザー名: your_username`
- 未認証: `未認証です。note_loginを使用してログインしてください。`
- 保存済みのセッションをnote.comが受け付けない: `保存済みのセッションは、note.comに受け付けられませんでした。note_loginで再ログインしてください。`

保存済みのセッションがあれば、note.comに問い合わせて確認します。接続の失敗などで確認できないときは、認証済みとも未認証とも答えず、`エラー [api_error]` を返します。

### ログアウト

`note_logout`ツールでセッションを削除できます：

```
ログアウトしてください
```

保存されているセッション情報がすべて削除されます。キーリングでは、削除した後にセッションが残っていないことを確認します。残っているときや確認できないときは「ログアウトしました。」と返さず、エラーにします。

## セッション管理

### セキュアストレージ

セッション情報は各OSのネイティブセキュアストレージに暗号化して保存されます：

| OS | 保存先 |
|----|--------|
| macOS | Keychain |
| Windows | Credential Manager |
| Linux | Secret Service（GNOME Keyring など） |

### 保存される情報

- 認証Cookie（`_note_session_v5`など）
- ユーザーID
- ユーザー名
- セッション作成日時

### Linuxでの設定

Linuxではkeyring backendが必要です：

```bash
# Ubuntu/Debian
sudo apt install gnome-keyring
```

### ファイルベースのセッション

keyringの代わりにファイルにセッションを保存するときは、次を設定します。開発用アカウントのe2e（`scripts/run_e2e_dev.sh`）とInvestigatorモードはこの方法を使い、キーリング（本番のセッションがあることがある）を読みません。keyringが利用できない環境でも使えます。

```bash
export USE_FILE_SESSION=1
```

セッションファイル `session.json` は、環境変数 `NOTE_MCP_DATA_DIR` のディレクトリに保存されます。`NOTE_MCP_DATA_DIR` が未設定か空なら `~/.note-mcp/session.json` です。

```bash
export NOTE_MCP_DATA_DIR=/path/to/data
```

`session.json` は、ログイン用の cookie を暗号化せずに含みます。保存するときの権限は次のとおりです。

- `session.json` は umask にかかわらず 600（自分だけが読み書きできる）になる。644 などの権限で存在するファイルも、次に保存したときに 600 になる
- 保存時に新しく作るデータディレクトリは 700 になる。すでにあるディレクトリと、途中に作る親ディレクトリの権限は変えない
- 権限を設定できなければ例外を送出し、保存しない。前の `session.json` はそのまま残る
- 読み込み時には権限を検査しない。以前に 644 で保存されたファイルは、保存し直すか `chmod 600` を実行するまで 644 のまま残る

保存では、同じディレクトリの一時ファイル（`session.json.` で始まる名前、権限 600）に書いてから `session.json` と置き換えます。`session.json` がシンボリックリンクなら、リンクが通常のファイルに置き換わり、リンク先は変わりません。保存中にプロセスが強制終了されると、一時ファイルが残ることがあります。このファイルにも cookie が入っているので、残っていたら削除してください。

600 と 700 の権限が効くのは POSIX（Linux、macOS）だけです。権限の設定を受け付けても反映しないファイルシステムでは例外にならず、権限が広いまま保存されます。Windows では `session.json` 自体の権限を制限しないので、自分だけが読めるディレクトリを `NOTE_MCP_DATA_DIR` に指定してください（Python の文書によると、新しく作るディレクトリは Windows でも現在のユーザーと管理者だけに制限されます。動作は未確認です）。

### Investigatorモード

Investigatorモードはキーリングのセッションを読みません。`USE_FILE_SESSION=1` と空でない `NOTE_MCP_DATA_DIR`（開発用のデータディレクトリ）がそろっていなければ、MCP サーバーは起動しません。CLI の `capture` も、`--no-session` を付けない限り何も起動せずに終わります。詳細は[Investigatorツールリファレンス](../api/investigator.md)の「手元で動かす」を参照してください。

## ユーザー名の設定

ユーザー名はログイン時に自動で取得します。取得に失敗するとログイン自体が失敗し、セッションは保存されません。保存済みのセッションのユーザー名は、手動で書き換えられます：

```
ユーザー名を your_username に設定してください
```

ユーザー名はnote.comのプロフィールURLから確認できます：
`https://note.com/your_username` → `your_username`

## トラブルシューティング

### 認証が失敗する

1. **タイムアウト**: ログインに5分以上かかった場合、再度実行してください
2. **ブラウザが起動しない**: Playwrightのインストールを確認してください
   ```bash
   uv run playwright install chromium
   ```
3. **Keyringエラー**: Linuxの場合、上記のkeyring backendをインストールしてください

### セッションが保存されない

1. Keyringのバックエンドを確認：
   ```python
   import keyring
   print(keyring.get_keyring())
   ```
2. バックエンドが`keyrings.alt.file.PlaintextKeyring`の場合、セキュアなバックエンドをインストールしてください

### 毎回ログインが必要

セッションの有効期限が切れている可能性があります。定期的に`note_login`で再認証してください。note.com が受け付けなくなったセッションが保存されていても、`note_login`だけでログインし直せます。

### 保存済みのセッションが壊れている

保存済みのセッション（キーリングの値、またはセッションファイル）が壊れていると、未ログインとしては扱わず、どのツールも次のエラーを返します。`note_login` も同じエラーで止まります：

```
エラー [session_corrupted]: 保存済みのセッションが壊れています（/home/user/.note-mcp/session.json）: ...。note_logoutで削除してから、note_loginでログインし直してください。
```

括弧の中は、ファイルのパスか、キーリングのサービス名（`キーリング: note-mcp`）です。`note_logout` は壊れたセッションも中身を読まずに削除できるので、`note_logout` のあとで `note_login` を実行してください。

## セキュリティ

- **OS暗号化**: 各OSのネイティブ暗号化機能を使用
- **ユーザー分離**: ログインユーザーのみがアクセス可能
- **自動管理**: `note_login`で保存、`note_logout`で削除
- **パスワード非保存**: パスワードはブラウザに直接入力され、保存されません
