# 変更履歴

note-mcp の利用者に影響する変更を記録します。書き方とバージョンの上げ方は[開発ガイド](docs/development/contributing.md)にあります。

- 各項目の末尾の番号は、GitHub の issue の番号です。
- 「互換性のない変更」には、ツールの呼び出し、起動の方法、設定、記事の本文、Python のコードのどれかを直す必要が出るかもしれない変更を書きます。
- 「Investigator」は、note.com の API を調べるための、通信の記録とブラウザ操作の機能です。

## [0.2.0] - 未リリース

2026-11-30 の #271（画像のアップロードの修正）以降の変更です。それより前の変更は記録していません。

### 互換性のない変更

#### MCP のツール

- `note_create_draft` と `note_update_article` は、空でない `tags` を渡すとエラー（`invalid_input`）を返します。note.com が下書きにタグを保存しないためで、タグは `note_publish_article` の `tags` で付けてください。(#324)
- `note_create_from_file` は、フロントマターのタグを下書きに送りません。公開するときに `note_publish_article` へ `article_id` と `file_path` を渡すと付きます。(#324)
- `note_upload_body_image` の引数 `note_id` をなくしました。渡すとエラーになります。(#384)
- `note_publish_article` は、note.com に登録されていない埋め込みが本文にあると公開せず、その URL と記事キーをエラーで返します。(#322, #457)
- `note_publish_article` は、`article_id` と `title`・`body` のどちらかを一緒に渡すと、何も公開せずにエラー（`invalid_input`）を返します。以前は `title` と `body` を無視して、保存済みの内容を公開していました。(#470)
- `note_publish_article` は、名前のないタグ（空文字、空白だけ、`#` だけ）があると、何も送信せずにエラー（`invalid_input`）を返します。以前は `#` というタグを送っていました。(#474)
- `note_insert_body_image` は、記事の取得の失敗を元のエラー（`not_authenticated`、`rate_limited`、`article_not_found` など）のまま返します。以前はすべて `invalid_input` でした。(#474)
- `note_update_article` に数字の記事 ID を渡した場合、本文に URL だけの行があるとエラーになります。記事キー（`n` で始まる ID）を渡してください。(#262)
- `NoteAPIError` による失敗を、どのツールも `エラー [コード]: 説明` の形で返します。「記事作成に失敗しました: …」などのツールごとの文言はなくなりました。(#281)
- セッションがないときと期限切れのときの文言を、セッションを使うツールで「セッションが無効です。note_loginでログインしてください。」にそろえました。`note_set_username` と `note_create_from_file` は、期限切れのセッションでは動かなくなりました。(#281)
- 保存済みのセッションが壊れていると、未ログインとして扱わずにエラー（`session_corrupted`）を返します。`note_logout` で削除してから `note_login` を実行してください。(#282)
- `note_create_draft` と `note_update_article` の結果にタグを表示しなくなり、`note_insert_body_image` の結果から「（フォールバック使用）」の表示をなくしました。(#321, #324, #325)
- `note_list_articles` は、`page` が 1 未満のときと、`limit` が 1 から 10 の範囲外のときに、エラー（`invalid_input`）を返します。(#465)
- `note_list_articles` の `page` は、`status` で絞り込んだ記事を `limit` 件ずつに分けたページの番号になりました。以前は note.com の一覧のページの番号でした。一覧を最後のページまで読めないときはエラーを返します。(#465)
- `note_get_article` は、Markdown に変換できない `<figure>`（スライドや、URL の無い埋め込みなど）が記事にあるとエラーを返します。以前は黙って落とし、保存し直すと記事から消えていました。(#475)
- `note_create_from_file` と、`file_path` を渡した `note_publish_article` は、先頭のフロントマターが YAML として読めないか「キー: 値」の形でないとエラーを返します。以前はフロントマターを捨てて続けていました。(#475)

#### 記事の本文（Markdown）

- リストは 50 階層、引用は 100 階層以上の入れ子があると、何も送らずにエラーにします。以前は、リストの 10 階層目や引用の 20 階層目から先が黙って消えていました。(#475)
- 引用の出典は、最後の段落の最後の行が `— ` で始まるときだけ、その行になります。途中の行は本文の文字のままです。(#475)
- 文字揃えの記法の中に URL だけを書いた行は、埋め込みではなく、文字揃えの付いた URL の文字になります。(#475)
- SoundCloud の検索（`/search/…`）の URL は、`soundcloud` では登録できないため記事カードになります。(#475)
- `note_get_article` は、幅が 620 未満か、幅の指定がない画像を、1 行の HTML の `<figure>` で返します。保存し直しても画像が拡大されないようにするためです。(#475)

- URL だけの行は、専用の埋め込みがない URL でも記事カードになります。文字のリンクにするときは `<URL>` と書いてください。(#262)
- CodePen、Docswell、Vimeo、ニコニコ動画、SoundCloud、Spotify、Apple Podcasts、Bluesky の URL だけの行は、専用の埋め込みになります。既存の記事の記事カードも、本文を取得して保存し直すと専用の埋め込みに変わります。(#218)
- 段落の中の改行は、保存した記事でも改行（`<br>`）になります。以前は前後の行がつながっていました。(#335)
- 引用の中の URL だけの行は、埋め込みにせず文字のまま残します。引用の中の埋め込みは、note.com の表示で消えていました。(#336)
- 段落やリストの直後に空行なしで書いた `[TOC]`、文字揃え、株価、埋め込みの URL の行は、前の文につながらず、独立した行として働きます。(#330, #333)

#### 起動と設定

- `python -m note_mcp --http` の `--host` の既定値を `0.0.0.0` から `127.0.0.1` に変えました。ほかの端末から接続するには `--host` を指定してください。(#309)
- `python -m note_mcp --http` は、許可していない `Host` のリクエストに 421、許可していない `Origin` のリクエストに 403 を返します。ホスト名で接続するときは `FASTMCP_HTTP_ALLOWED_HOSTS` に指定してください。(#309)
- `USE_FILE_SESSION=1` のセッションの保存先は、`NOTE_MCP_DATA_DIR`、未設定なら `~/.note-mcp` です。書き込める `/app/data` があっても使いません。(#354)
- 依存を fastmcp 4、httpx2（httpx の置き換え）、markdown-it-py 4 などに更新し、直接の依存の下限をすべて上げました。新しく `regex` を使います。(#300, #313, #263)

#### Investigator

- Investigator モードの起動には、`USE_FILE_SESSION=1` と空でない `NOTE_MCP_DATA_DIR` が必要です。CLI の `capture` も、`--no-session` を付けないときは同じです。(#405)
- MCP のツールでキャプチャを始めるには、保存先の `APP_DATA_DIR` が必要です。未設定なら `/app/data` に保存せず、エラーになります。(#342)
- CLI の `analyze` の `--method` は、大文字と小文字を区別しない完全一致になりました。`GET|POST` のような正規表現は使えません。(#401)
- CLI の `analyze` の `--pattern` は、一致した行だけでなく、一致した通信の表示全体を出します。件数も、出力の行数ではなく通信の数です。(#401)
- `--domain` は、`capture`・`analyze`・`export` のどれでも、ドメインの文字列を含むホストに一致します（大文字と小文字は区別しません）。正規表現としては読みません。(#394)
- `investigator_get_traffic`、`investigator_analyze`、`investigator_export` は、記録を読めないときに空の結果ではなくエラーを返します。`Error: 例外の型: …` の形で返していた想定外の失敗は、MCP のツールエラーになります。(#357, #360, #444)
- CLI の `capture` の `-o` は、先頭の `+` と `~`、`%` をファイル名の文字として扱います。`+` による追記はできません。`export` の `-o` に `/dev/stdout` は指定できません。(#440)
- CLI の `export` の JSON の形を変えました。`headers` は `[名前, 値]` の配列になり、同じ名前のヘッダーも 1 つずつ入ります。`body` の読み方を示す `body_encoding`（`text`・`base64`・`null`）を加え、文字列として読めない本文は base64 で書きます。(#477)
- `investigator_start_capture` は、キャプチャ中に別の `domain` か `port` を渡すと、またはブラウザか mitmdump が終わっていると、エラーを返します。`investigator_stop_capture` で止めてから開始してください。(#477)
- `investigator_get_traffic`、`investigator_analyze`、`investigator_export` は、mitmdump がキャプチャの途中で終了していると、途中までの一覧ではなくエラーを返します。`investigator_export` に `/dev/stdout` は指定できません。(#477)
- CLI の `capture` の終了コードは、Ctrl-C で 130（以前は 0）、mitmdump が途中で終了していたときは 1 になりました。最初のタブではなく、すべてのタブを閉じると終わります。(#477)
- キャプチャのブラウザは、Chromium のサンドボックスを有効にして起動します。サンドボックスが使えず起動しない環境では、`NOTE_MCP_INVESTIGATOR_NO_SANDBOX=1` を設定してください。(#477)
- `note_mcp.investigator` から、使われていなかった `CapturedRequest` をなくしました。(#477)

#### Python のコードから使う場合

- `from note_mcp import mcp` はできなくなりました。`from note_mcp.server import mcp` を使ってください。(#416)
- `note_mcp.utils` から関数 `markdown_to_html` と `html_to_markdown` を読み込めなくなりました。`from note_mcp.utils.markdown_to_html import markdown_to_html` のように、サブモジュールから読み込んでください。(#451)
- `note_mcp.api.articles` の関数を分けました。`list_articles` は `api.listing`、`publish_article` は `api.publishing`、`delete_draft` と `delete_all_drafts` は `api.deletion`、`get_preview_access_token` と `build_preview_url` は `api.preview` にあります。(#284)
- `list_articles` は、`page` が 1 未満のとき、`limit` が 1 から 10 の範囲外のとき、一覧を最後のページまで読めないときに `NoteAPIError` を送出します。戻り値の `total` と `has_more` は、`status` で絞り込んだ後の値です。(#465)
- `login_with_browser` はセッションを保存しません。戻り値を `SessionManager().save(session)` で保存してください。(#311)
- `upload_body_image` の引数は `(session, file_path)` になり、`update_article_raw_html` の引数 `tags` はなくなりました。(#384, #324)
- `create_draft` と `update_article` は、`ArticleInput.tags` を送りません。(#324)
- `resolve_embed_keys` は、HTML の文字列ではなく `EmbedResolution`（`html` と `failed_urls`）を返します。(#282)
- `get_current_user` は、辞書ではなく `CurrentUser` を返します。`insert_image_via_api` の戻り値には `fallback_used` がありません。(#283, #325)
- `SessionManager` の `load` は、壊れたセッションで `None` を返さず `NoteAPIError` を送出します。`clear` と `has_session` は、キーリングの失敗で `KeyringError` を送出します。(#282)
- `FileBasedSessionManager.clear` は値を返しません。(#282)
- 通信の例外は `httpx` ではなく `httpx2` の例外になります。`note_mcp.server` のツールの関数は `.fn` を付けずに直接呼びます。(#300)
- `ArticleStatus`、`ErrorCode`、`ImageType` は `StrEnum` になり、`str()` の結果が `ArticleStatus.DRAFT` から `draft` の形に変わりました。(#286)

### 追加

- 記事の末尾にファイルを添付する `note_insert_attachment` を追加しました。`note_get_article` の本文にも添付が 1 行で入り、その行を残して保存すると添付も残ります。(#462)
- リンク付きの画像 `[![代替テキスト](画像 "キャプション")](リンク先)` を保存・取得できるようにしました。(#460)
- 下書きの作成・更新の結果に、登録できなかった埋め込みの URL と対処を表示します。(#282, #262, #457)
- Investigator に、キーを押す `investigator_press_key` と、1 文字ずつ入力する `investigator_type_keys` を追加しました。(#412)

### 変更

- MCP の `initialize` の応答の `serverInfo.version` が、fastmcp ではなく note-mcp のバージョンになりました。`note_mcp.__version__` も `pyproject.toml` の値と一致します。(#464)
- WebP の画像は、note.com が受け付けないため、送信する前にエラーにします。JPEG か PNG に変換してください。(#264)
- 下書きを作った後の工程が失敗すると、残った下書きの記事キーと失敗した工程をエラーで返します。作成の応答がタイムアウトや HTTP 5xx などで得られず、記事キーが分からないときは、下書きができている可能性と確認方法を知らせます。(#316, #338, #340, #410)
- note.com の応答が想定と違うときは、操作の名前と項目を示すエラーにします。note.com が返したエラーの説明も表示します。(#283)
- 削除済みの記事の更新・公開と画像のアップロードは `article_not_found`、形式の誤った記事キーは送信前に `invalid_input` のエラーになります。(#284)
- 見出しの `#` は大見出し（h2）、`####` から `######` は小見出し（h3）として保存します。以前は note.com で見出しの文字ごと消えていました。(#296)
- `note_get_article` の本文では、記法として読まれる記号に `\` を付けます。保存し直しても同じ記事になるようにするためです。(#415, #449)
- `note_delete_draft` は、公開済みの記事だけでなく、下書き以外の記事をすべて拒否します。(#465)
- ログインが終わると、成功しても失敗してもブラウザを閉じます。(#343)
- Investigator の CLI の `analyze` は URL を省略せずに表示し、`--body` でヘッダーと本文も表示します。(#394, #401)

### 修正

#### 記事の操作

- `note_delete_all_drafts` を `confirm=true` で実行すると、下書きだけでなく公開中の記事まで削除する問題を直しました。対象は下書きだけです。過去に `confirm=true` で実行したことがある場合は、公開した記事が残っているか確認してください。(#465)
- `note_list_articles` で `status` を指定しても、ほかの状態の記事が混ざる問題を直しました。ページを進めても表示されない記事がある問題も直し、件数と続きの有無は絞り込んだ後の値になりました。(#465)
- `note_delete_all_drafts` の確認の表示に、未公開の変更のタイトルではなく古いタイトルが出る問題を直しました。(#465)
- 下書きの保存と削除で、note.com の応答の `result` が `true` でなくても成功と返す問題を直しました。エラーを返します。(#470)
- `note_publish_article` が、公開のリクエストを送った後のタイムアウトや HTTP 5xx でも「未公開」と伝えるか、公開の状態を伝えない問題を直しました。公開されたか分からないことと確認の方法を返します。公開した後の読み直しに失敗したときは、既存の下書きでも、公開が済んでいることを伝えます。(#470)
- `note_publish_article` の失敗の案内どおりに公開し直すと、指定したタグが付かない問題を直しました。案内する呼び出しに `tags` が入ります。(#470)
- `note_insert_body_image` で、画像のアップロード後に本文の保存が失敗すると、アップロード済みの画像の URL が分からなくなる問題を直しました。記事キーと、本文に足す 1 行をエラーで返します。(#474)
- 本文の画像の S3 へのアップロードとプレビューの HTML の取得が、5 秒の待ち時間で失敗する問題を直しました。ほかの API のリクエストと同じ 30 秒まで待ちます。(#474)
- 下書きの作成の応答が JSON のオブジェクトでないときも、下書きができている可能性と確認方法を知らせます。(#474)
- note.com のエラーに説明がなくコードだけのときも、エラーとして扱い、コードを表示します。作成と公開で、失敗の応答を「分からない」と案内しません。(#474)
- 全角数字や `²` を含む記事 ID と、プレビューのツールに渡した誤った形式の記事キーは、送信前に `invalid_input` のエラーになります。(#474)
- 本文の画像のアップロードが S3 の 403 で失敗する問題を直しました。(#267)
- キャプション付きのローカル画像を、`note_create_from_file` でアップロードできるようにしました。(#273)
- `note_publish_article` に `title` と `body` を渡す新規記事の公開が 404 で失敗する問題を直しました。下書きを作ってから公開します。(#322)
- 公開済みの記事に未公開の変更があるとき、公開で古いタイトルに戻る問題を直しました。記事の取得・一覧・画像の挿入も、未公開の変更を使います。(#261, #318, #319)
- `note_get_article` がタグを返さない問題を直しました。(#321)
- `note_delete_all_drafts` は、下書きと公開済みの記事が混ざった記事の一覧を最後のページまで読み、読み切れないときは何も削除せずにエラーを返します。通信の失敗で中断したときは、削除した下書きと残りの件数を返します。(#307, #374)
- `note_login` が空の `user_id` を保存することがある問題を直しました。(#283)
- note.com が受け付けなくなったセッションが保存されていると、`note_login` がログインのページを開かずに失敗する問題を直しました。手動ログインの途中でログイン以外のページへ移っても、ログインするまで待ち続けます。ログインしていないという応答のエラーのコードは、`api_error` から `not_authenticated` に変わりました。(#469)
- `python -m note_mcp` で起動したサーバーで、`note_create_draft` が `'module' object is not callable` で失敗する問題を直しました。(#451)

#### Markdown から記事への変換

- `**` と `*` と `~~` が、日本語の文字とかっこなどの記号に挟まれると書式にならない問題を直しました（例: `**「強調」**です`）。ルビを囲んだ太字も働きます。(#263, #420, #169)
- 項目の間に空行があるリスト、入れ子のリスト、コードブロックで始まる項目で、余分な空の段落ができる問題を直しました。(#272, #296)
- 入れ子の引用の HTML が崩れる問題を直しました。(#409)
- 引用の出典と同じ文字の行が、引用のほかの場所からも消える問題と、出典の URL の `_` や `*` が書式として読まれる問題を直しました。(#475)
- 生の HTML のタグの途中に改行があると、属性がタグの名前につながる問題を直しました。(#475)
- 同じ仮のキーを持つ埋め込みが 2 つ以上あると、登録したキーが別の埋め込みに付く問題を直しました。(#475)

#### ファイルからの作成（`note_create_from_file`）

- コードブロックの中の `# コメント` などの行が、タイトルになって本文から消える問題を直しました。(#475)
- コードの中の `![]()` までアップロードして置き換える問題を直しました。(#475)
- `a(1).png`、`<my file.png>`、`my%20file.png`、参照形式の画像が見つからない問題を直しました。(#475)
- BOM 付きの UTF-8 のファイルで、フロントマターが本文として扱われる問題を直しました。(#475)

#### 記事から Markdown への変換（`note_get_article`）

- 埋め込み、株価、目次、文字揃え、コードの `<` と `>`、リストの項目が失われる問題を直しました。(#295)
- 埋め込みなどがリストの直後にあると、保存し直したときにリストの項目に取り込まれる問題を直しました。隣り合う同じ種類のリストも、1 つにつながりません。(#328, #331)
- 101 個目以降のリストが失われる問題を直しました。(#282)
- リストの項目の太字・リンクなどの書式が失われる問題を直しました。(#422)
- 番号付きリストの続きの行、引用の段落の区切り、文字揃えの段落の改行が失われるか崩れる問題を直しました。(#415)
- 連続した改行、見出しの中の改行、入れ子の引用、属性の付いた書式のタグが失われる問題を直しました。(#450)
- `<del>` と `<strike>` の取り消し線が失われる問題を直しました。(#420)
- 言語名のないコードブロックに `<code …>` の文字が入る問題と、コードの 1 行目の字下げや ```` ``` ```` の行が失われる問題を直しました。(#467)
- 種類の違うリストを 3 階層以上入れ子にすると、項目が重複し、本文が失われる問題を直しました。入れ子のリストの後の段落も、元の位置に残ります。(#467)
- 並べた画像と、文の途中・見出し・リストの項目・引用・文字揃えの段落の画像が失われる問題を直しました。リンク付きの画像も同じです。(#467)
- `alt` や `<figcaption>` の無い画像、中が空でない埋め込み、`<figcaption>` の無い引用が失われる問題を直しました。(#475)
- 書式のタグが数百階層の入れ子になっていると `RecursionError` になる問題を直しました。200 階層を超えると、理由の分かるエラーになります。(#475)
- 段落の字下げなどに使う全角スペースが失われる問題を直しました。Markdown から記事への変換と `note_create_from_file` でも同じです。(#454)

#### サーバーの終了

- サーバーの終了時に、ブラウザと Investigator のキャプチャを閉じるようにしました。`python -m note_mcp` で起動したサーバーは、SIGTERM と SIGINT（Ctrl-C）でも閉じてから終了します（Windows を除く）。(#351, #363, #364, #369)

#### Investigator

- `python -m note_mcp --investigator` だけでは Investigator モードにならない問題を直しました。(#416)
- キャプチャと `analyze` で、ドメインなどの絞り込みが効かない問題を直しました。(#301)
- `investigator_get_traffic` で、長い URL が途中で切れる問題、1 つの通信が 2 件になる問題、エラーの文中の数字が `status` になる問題を直しました。(#440, #444)
- CLI の `analyze` と `export` は、読めない記録のファイルをエラーの説明で知らせます。(#401, #440, #447)
- キャプチャの開始や停止に失敗した後、次の開始が成功したように見える問題を直しました。起動できなかった mitmdump の終了コードとエラー出力も表示します。(#355, #358)
- 停止が時間切れになると、mitmdump がポートを使ったまま残る問題を直しました。CLI の `capture` は、SIGTERM でもブラウザと mitmdump を終了させ、終了コード 143 で終わります（Windows を除く）。(#477)
- キャプチャの開始と停止の間、MCP サーバーのほかの処理が止まる問題を直しました。(#477)
- CLI の `export` が、読めない文字コードの本文が 1 件でもあると何も書かずに止まる問題を直しました。(#477)

### セキュリティ

- HTTP サーバーは、既定で `127.0.0.1` だけで待ち受け、`Host` と `Origin` を検査します。外部のサイトが DNS rebinding で手元のサーバーを操作することを防ぐためです。`fastmcp run` での起動には適用されません。HTTP サーバーに認証はありません。(#309)
- `note_login` が、全ライブラリの DEBUG ログを標準エラー出力と `/tmp/note_mcp_login.log` に書く設定をやめました。古いファイルには cookie が含まれている可能性があるので、残っていれば削除してください。(#344)
- セッションのファイル `session.json` を、umask にかかわらず権限 600 で保存します。以前のファイルの権限は、次にセッションを保存するまで変わりません。`session.json` がシンボリックリンクのときは、通常のファイルに置き換わります。(#429)
- `note_logout` は、キーリングの操作が失敗したときに、成功と表示せずエラーにします。キーリングが「削除できない」と答えたときは、これまでどおりセッションがないものとして扱います。(#282)
- Investigator のプロキシは `127.0.0.1` だけで待ち受けます。以前は LAN のほかの端末からも使える設定でした。(#405)
- Investigator は、キーリングに保存したセッションを読みません。(#405)
- Investigator のキャプチャのファイルと、CLI の `export` が書く JSON を、権限 600 で作ります。以前に作ったファイルの権限は変わりません。(#440)
- `investigator_export` が書く JSON も、権限 600 で作ります。(#477)
- Investigator の JSON（`traffic.json` と `*.traffic.json`）を `.gitignore` に加えました。cookie を含む JSON がコミットされることを防ぐためです。`.gitignore` は追跡済みのファイルには効かないので、別の名前で書き出したファイルをコミットしていないか確認してください。(#477)

### 削除

- Docker の構成（`Dockerfile`、`docker-compose.yml` など）を削除しました。Investigator は手元の PC で直接動かします。(#403)
- `note_mcp.utils.logging`（`setup_logging`、`get_logger`、`CookieMaskingFilter`）を削除しました。(#348)
- 次の関数と定数を削除しました: `models.from_api_response`、`auth.browser.get_user_from_browser`、`utils.markdown_to_html` の `has_embed_url` と `protected_content_transformer`、`api.images.IMAGE_UPLOAD_ENDPOINTS`、`api.articles.DELETE_ALL_DRAFTS_MAX_PAGES`（`api.listing.NOTE_LIST_MAX_PAGES` に置き換え）、`api.client` の `RATE_LIMIT_REQUESTS` と `RATE_LIMIT_WINDOW`（リクエストの数を実際には制限していませんでした）。(#283, #325, #333, #284, #465, #474)
