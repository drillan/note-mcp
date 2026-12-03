# トラブルシューティング

note-mcpで発生する可能性のある問題と解決方法を説明します。

ツールの失敗は、`isError: true` の結果として返ります。「症状」に書いた文言は、その結果のテキストに入ります。詳細は[MCPツールリファレンス](../api/reference.md)の「エラーレスポンス」にあります。

## 認証関連

### セッションが無効です

**症状**:
```
セッションが無効です。note_loginでログインしてください。
```

**原因**:
- セッション情報が保存されていない
- 保存済みのセッションの有効期限（`expires_at`）が切れている。`note_login` が保存するセッションには有効期限が入らないので、note.com が Cookie を受け付けなくなったときは、この文言ではなく `エラー [not_authenticated]: …` になる

**解決方法**:
```
note_loginを実行してください
```

### 保存済みのセッションが壊れている

**症状**:
```
エラー [session_corrupted]: 保存済みのセッションが壊れています（...）: ...。note_logoutで削除してから、note_loginでログインし直してください。
```

**原因**:
- セッションファイルやキーリングの値が壊れている、または読めない

**解決方法**:
```
note_logoutを実行してから、note_loginを実行してください
```

### ログインがタイムアウトする

**症状**:
```
Error calling tool 'note_login': Login not completed within 300 seconds
```

**原因**:
- 5分以内にログイン操作が完了しなかった

**解決方法**:
```
# タイムアウトを延長してログイン
note_login(timeout=600)
```

### ログイン後にユーザー情報を取得できない

**症状**:
```
エラー [not_authenticated]: ユーザー情報の取得に失敗しました: ユーザーが見つかりません
エラー [api_error]: ユーザー情報の取得に失敗しました（HTTP 500）
```

**原因**:
- `not_authenticated`: ログインの後に読み取った cookie を、note.com がログインしていないものとして扱った。手動ログインの途中と、保存済みのセッションが受け付けられないときは、このエラーにせずログインを待つ
- `api_error`: note.com がエラーを返した
- `api_error`: note.com のユーザー情報の API（`GET /api/v1/current_user`）の応答が変わった（メッセージに「応答が想定と違います」と項目名が出る）

**解決方法**:
```
note_loginをもう一度実行し、ブラウザでログインを最後まで済ませてください
```

それでも同じエラーになり、メッセージに「応答が想定と違います」と出る場合は、note.com 側の変更です。下記「note.com の応答が想定と違う」を参照してください。

## ブラウザ関連

### ブラウザが起動しない

**症状**:
```
Executable doesn't exist at /path/to/chromium
```

**原因**:
- Playwrightのブラウザがインストールされていない

**解決方法**:
```bash
uv run playwright install chromium
```

Linux環境では追加の依存ライブラリが必要な場合があります：

```bash
uv run playwright install-deps chromium
```

### タイムアウトエラー

**症状**:
```
Timeout 30000ms exceeded.
```

**原因**:
- ネットワーク遅延
- ページの読み込みが遅い
- 要素が見つからない

**解決方法**:
- 安定したネットワーク環境で再試行
- 再度同じ操作を実行

### Headlessモードで問題が発生する

**症状**:
- プレビュー表示が期待どおりに動かない

**原因**:
- headlessモードとheadedモードで動作が異なる場合がある。プレビュー表示は既定で headless で動く（ログインは常に headed）

**解決方法**:
```bash
# MCPサーバーを起動する前に設定し、headedモードに切り替える
export NOTE_MCP_TEST_HEADLESS=false
```

## API関連

### 記事の取得に失敗

**症状**:
```
エラー [article_not_found]: Resource not found.
```

**原因**:
- 記事キーが間違っている
- 記事が削除された
- アクセス権限がない

**解決方法**:
```
# 記事一覧で正しいキーを確認
note_list_articles(status="all")
```

### note.com の応答が想定と違う

**症状**:
```
エラー [api_error]: 記事の取得の応答が想定と違います（note.com の仕様が変わった可能性があります）: data.key: Field required
```

**原因**:
- note.com の API の応答の形が変わった。`data.key` の部分が、欠けた・型の違う項目のパス

**解決方法**:
- 利用者の操作では直りません。[問題の報告](#問題の報告)の手順で、メッセージ全体を添えて報告してください
- 開発者は、開発用アカウントで応答を記録し直し、`src/note_mcp/api/responses.py` のモデルと `tests/fixtures/note_responses/` を合わせます（[アーキテクチャ](architecture.md)の「応答の検証（契約層）」）

### 画像アップロードに失敗

**症状**:
```
エラー [invalid_input]: File not found: /path/to/image.jpg
```

**原因**:
- ファイルパスが間違っている
- ファイルが存在しない

**解決方法**:
- 絶対パスを使用
- ファイルの存在を確認

**症状**:
```
エラー [invalid_input]: Invalid file format: .bmp. Allowed formats: .gif, .jpeg, .jpg, .png
```

**原因**:
- サポートされていない画像形式

**解決方法**:
- JPEG、PNG、GIF形式に変換

**症状**:
```
エラー [invalid_input]: File size (15000000 bytes) exceeds maximum allowed size (10485760 bytes)
```

**原因**:
- ファイルサイズが10MBを超えている

**解決方法**:
- 画像を圧縮して10MB以下にする

## 環境関連

### keyringエラー

**症状**:
```
Failed to load session from keyring: No recommended backend was available. …
```

**原因**:
- OSのキーリング（Secret Service など）が動いていない環境で起動している

**解決方法**:
```bash
# ファイルベースセッションを使用
export USE_FILE_SESSION=1
```

セッションファイルは `NOTE_MCP_DATA_DIR` のディレクトリ（未設定か空なら `~/.note-mcp`）に保存されます。

### Investigatorモードが有効にならない

**症状**:
- investigator_* ツールが表示されない

**原因**:
- 環境変数が設定されていない

**解決方法**:
```bash
export INVESTIGATOR_MODE=1
```

### Investigatorモードのサーバーが起動しない

**症状**:
```
RuntimeError: investigator はキーリングのセッションを読みません（…）。ファイルのセッションの置き場所を指定してください。未設定: …
```

**原因**:
- `USE_FILE_SESSION=1` と、空でない `NOTE_MCP_DATA_DIR` がそろっていない（Investigatorモードは本番のセッションとの取り違えを防ぐため、キーリングを読まない）

**解決方法**:
```bash
export USE_FILE_SESSION=1
export NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>
```

詳細は[Investigatorツールリファレンス](../api/investigator.md)の「手元で動かす」を参照してください。

### キャプチャを開始できない（APP_DATA_DIR）

**症状**:
```
Error: Failed to start capture session: APP_DATA_DIR が設定されていません。…
```

**原因**:
- キャプチャの保存先を決める環境変数 `APP_DATA_DIR` が設定されていない、または空

**解決方法**:
```bash
export APP_DATA_DIR=/path/to/captures
```

### ポートが使用中

**症状**:
```
Error: Failed to start capture session: Port 8080 is already accepting connections. Stop the process using it or choose another port.
```

**原因**:
- mitmproxyのポートが既に使用されている

**解決方法**:
```
# 別のポートを指定
investigator_start_capture(domain="note.com", port=8081)
```

## ログの確認

note-mcp はログの設定（レベル・出力先）をしません。MCP サーバーとして動かしたときは、Python の既定どおり WARNING 以上だけが標準エラーに出ます。ログをファイルに書く機能はありません。

ライブラリとして呼ぶスクリプトで詳しいログを見たいときは、呼び出し側で `note_mcp` のロガーだけを設定してください：

```python
import logging

handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
note_logger = logging.getLogger("note_mcp")
note_logger.addHandler(handler)
note_logger.setLevel(logging.DEBUG)
```

テストなら `uv run pytest --log-cli-level=DEBUG` でも見られます。

ルートロガーを DEBUG にする（`logging.basicConfig(level=logging.DEBUG)` など）のは避けてください。httpcore2 の DEBUG ログに note.com の応答ヘッダーがそのまま出るため、`Set-Cookie` の値が含まれることがあります。note-mcp 自身のログは、パスワード・cookie の値・メールアドレス・URL のクエリを出しません。

## 問題の報告

解決できない問題がある場合は、GitHubのIssueで報告してください：

1. 発生した問題の説明
2. 再現手順
3. エラーメッセージ（全文）
4. 環境情報（OS、Pythonバージョン）
