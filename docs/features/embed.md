# 埋め込み機能

URLだけの行は、note.comの埋め込みになります。専用の表示があるサービスはその表示に、それ以外のURLは記事カードになります。

## 対応サービス

| サービス | 対応状況 | 備考 |
|----------|----------|------|
| YouTube | ✅ | 動画プレーヤーとして埋め込み |
| Twitter/X | ✅ | ツイートカードとして埋め込み |
| note.com記事 | ✅ | 記事カードとして埋め込み |
| GitHub Gist | ✅ | コードスニペットとして埋め込み |
| GitHub Repository | ✅ | リポジトリカードとして埋め込み |
| noteマネー（株価チャート） | ✅ | 株価チャートとして埋め込み |
| Zenn.dev | ✅ | 記事カードとして埋め込み |
| Qiita | ✅ | 記事カードとして埋め込み |
| connpass | ✅ | イベントカードとして埋め込み |
| Google Slides | ✅ | プレゼンテーションとして埋め込み |
| SpeakerDeck | ✅ | プレゼンテーションとして埋め込み |
| CodePen | ✅ | 専用の埋め込み（`codepen`） |
| Docswell | ✅ | 専用の埋め込み（`oembed`） |
| Vimeo | ✅ | 専用の埋め込み（`vimeo`） |
| ニコニコ動画 | ✅ | 専用の埋め込み（`niconico`） |
| SoundCloud | ✅ | 専用の埋め込み（`soundcloud`） |
| Spotify | ✅ | 専用の埋め込み（`oembed`） |
| Apple Podcasts | ✅ | 専用の埋め込み（`apple-podcast`） |
| Bluesky | ✅ | 専用の埋め込み（`bluesky`） |
| その他の `http://`・`https://` のURL | ✅ | 記事カード（`external-article`）として埋め込み |

どのサービスとして埋め込むかは、GitHubの下位のページと、次の節で挙げるサービスの一部のURLを除いて、note.comのエディタに合わせています。

- YouTubeの `live/`・`shorts/`・`m.youtube.com` のURLや、`&t=10s` などのクエリが付いたURLもYouTubeの埋め込みになります。X・GitHub Gist・Google Slides・SpeakerDeckのクエリ付きのURLも、それぞれのサービスの埋め込みになります
- note.comの記事のURLは、クエリ（`?…`）とフラグメント（`#…`）を除いて埋め込みます
- GitHubは、リポジトリの最上位のページだけがGitHub Repositoryの埋め込みになります。issueやファイルなどの下位のページは記事カードになります

SlideShareやStackBlitzなど、表に無いサービスのURLは記事カードになります。

### CodePenからBlueskyまでの8サービスのURLの形

次の形の `https://` のURLだけが専用の埋め込みになります。

| サービス | URLの形 | クエリ（`?…`） |
|---|---|---|
| CodePen | `https://codepen.io/{ユーザー}/pen/{ID}`（`pen` は `full`・`details` も可）、`https://codepen.io/team/{チーム}/pen/{ID}` | 可 |
| Docswell | `https://www.docswell.com/s/{ユーザー}/{ID}`（`www.` が必要） | 可 |
| Vimeo | `https://vimeo.com/{数字}`、`https://player.vimeo.com/video/{数字}` | 可 |
| ニコニコ動画 | `https://www.nicovideo.jp/watch/{ID}` | 可 |
| SoundCloud（曲など） | `https://soundcloud.com/{ユーザー}/{曲}`（`tracks`・`likes` などのユーザーのページも可、`/pages/…`・`/search/…`・`/{ユーザー}/sets` は不可） | 可 |
| SoundCloud（sets） | `https://soundcloud.com/{ユーザー}/sets/{名前}` | 不可 |
| Spotify | `https://open.spotify.com/{種類}/{ID}`（種類は `track`・`album`・`playlist`・`artist`・`episode`） | 可 |
| Apple Podcasts | `https://podcasts.apple.com/{国}/podcast/{番組名}/id{数字}`（`{番組名}/` は省略可） | 可 |
| Bluesky | `https://bsky.app/profile/{ハンドルまたはdid:plc:…}`、その後に `/post/{ID}` が付いた投稿 | 不可 |

これ以外の形は記事カードになります。末尾に `/` やフラグメント（`#…`）が付いたURL、`http://` のURL、クエリが「不可」の形にクエリを付けたURLも同じです。note.comに専用の種類で登録できると確認した形に絞り、記事カードなら登録できるページの登録が失敗しないようにするためです。

SoundCloudの `/search/sounds?q=a` は、`soundcloud` では登録できず（404）、記事カードでは登録できました。`/charts/top` はどちらでも登録できませんでした（開発用アカウント、2026-12-03）。

登録は開発用アカウントの下書きで確認しました（2026-12-02）。プレビューでは、8サービスそれぞれについて、1つのURLで表示を確認しました。ただし、ブラウザの画面を出さないheadlessのプレビュー（`note_show_preview` の既定）では、codepen.ioが403を返し、CodePenの埋め込みが空になりました。画面を出したChromiumでは表示されました。

:::{note}
以前に記事カードとして保存した記事も、`note_get_article` で取得した本文を `note_update_article` で保存し直すと、上の形のURLのカードが専用の埋め込みに変わります。記事カードのまま残す指定はありません。
:::

## 基本的な使い方

### URLだけの行

URLを単独の行に記述すると、埋め込みに変換されます。

```markdown
# 参考動画

この動画がわかりやすいです。

https://www.youtube.com/watch?v=NMHcEDcympM

動画の解説...
```

行頭から書いた埋め込みのURLの行は、前後に空行が無くても独立した埋め込みになります。直前のリスト・段落・引用の続きにはならず、次の行も新しい段落になります。字下げした行と、行末に空白がある行は、前後に空行を入れてください。空行が無いと、前の行の続きとして文字が連結されます。リスト項目の中（`- ` の後）に書いたURLは埋め込みになりません。ただし、項目の間に空行があるリストと、項目の2つ目以降の段落では、YouTubeなど以前から対応しているURLが埋め込みになります。CodePenからBlueskyまでの8サービスのURLと一般のURLは、どの項目でも文字のままです。

引用の中（`> ` の後）に書いたURLも埋め込みにならず、引用の中にURLの文字のまま残ります（noteマネーのURLも同じです）。note.comのエディタでも、引用の中に貼ったURLは埋め込みにならず、文字のまま残ります。また、引用の中に埋め込みを入れて保存すると、下書きには残りますが、表示では消えます。埋め込みにしたいURLは、引用の外に空行を挟んで書いてください。

```markdown
- 項目
https://www.youtube.com/watch?v=NMHcEDcympM
```

この例は、リストのあとに埋め込みが続く形に変換されます。

コードブロック（ ` ``` `、`~~~`、字下げ）とHTMLブロックの中のURLは埋め込みにならず、そのまま表示されます。

独立した埋め込みになるので、複数行に分けて書いた記法の途中に行頭からURLだけの行があると、記法が途切れます。`[題](` の次の行にURLを書いたリンク、`[a]:` の次の行にURLを書いたリンク参照定義、改行を含むインラインコードや太字が該当します。URLの次の行に `===` や `---` を書いても見出しにはなりません。

### URLとして読む行

行の全体が `http://` か `https://` で始まるASCII文字のURLのときだけ、埋め込みになります。次の行は埋め込みになりません。

- URLの後に文が続く行（`https://www.python.org/を参照`、`https://www.python.org/ を参照`）
- 日本語などASCII以外の文字を含むURLの行。埋め込みにするには、`%E6%97%A5` のようにパーセントエンコードして書いてください
- `<`・`>`・バッククォートや、リンクの記法（`](`）を含む行

行の中の `&amp;` などの文字参照と `\` によるエスケープは、Markdownのほかの文字と同じように元の文字として読みます。`_` や `*` は書式と読まず、URLの文字のまま使います。

### リンクにする書き方

埋め込みではなくリンクにしたいときは、URLを `<` と `>` で囲みます。

```markdown
<https://www.python.org/>
```

文字を付けたいときは、リンクの記法を使います。

```markdown
[Pythonの公式サイト](https://www.python.org/)
```

文中に書いただけのURLと、リスト項目・引用の中の一般のURLは、リンクではなく文字のまま残ります。

## 埋め込みの挿入方法

note.comのエディタで埋め込みを挿入する方法:

1. **直接入力**: URLを貼り付けてEnterキーを押す
2. **メニューから**: 「+」ボタン → 「埋め込み」 → URLを入力

エディタは、登録に失敗したURLをリンクにします（2026-12-02、開発用アカウントで `https://example.com/some-article` を入力して確認）。note-mcpは自動ではリンクにせず、次の節のように失敗を知らせます。

## 埋め込みのキー取得に失敗した場合

埋め込みを表示するには、note.com に URL を登録してキーを受け取る必要があります。このキーの取得に失敗しても、記事の作成・更新は続けます。ただし、失敗した URL は `note_create_draft`・`note_update_article`・`note_create_from_file` の結果に必ず書かれます：

```
下書きを作成しました。ID: 123456789、キー: n1234567890ab
⚠️ 埋め込みのキー取得に失敗しました（埋め込みが表示されない可能性があります）:
  - https://example.com/some-article
同じ本文で note_update_article をもう一度実行すると、登録できることがあります。登録できないときは、本文の URL を直してください。埋め込みではなくリンクにするときは、<URL> と書きます。
```

この URL の埋め込みは表示されない可能性があります。登録していないキーの埋め込みは、プレビューでは中身の無い要素になります（2026-12-02、開発用アカウントで確認）。

登録の失敗は一時的なことがあります。一度 400 で失敗した Qiita の URL が、同じ日に登録できた例があります（2026-12-02、開発用アカウント。原因は不明）。まず同じ本文で `note_update_article` をもう一度実行し、それでも失敗するときは、URL を直すか、`<URL>` と書いてリンクにして更新してください。

### 登録されていない埋め込みがある記事の公開

`note_publish_article` は、登録されていない埋め込みが本文に 1 つでもあると公開しません。既存の下書き、公開済みの記事の未公開の変更、`title` と `body` を渡した新しい記事のどれも同じです。保存した内容は変えず、登録されていない URL と記事キー、直し方をエラーで返します。

```
エラー [api_error]: note.com に登録されていない埋め込みがあるため公開しませんでした: https://example.com/some-article。記事（n1234567890ab）に保存した内容は変えていません。同じ本文で note_update_article をもう一度実行すると、登録できることがあります。登録できないときは、本文の URL を直してください。埋め込みではなくリンクにするときは、<URL> と書きます。直した後に note_publish_article(article_id='n1234567890ab') で公開してください。
```

公開の直前に、本文の埋め込みのキーを、note.com が返す登録済みの埋め込みの一覧と比べて判定します。自動での再登録やリンクへの置き換えはせず、確認を飛ばす指定もありません。`data-src`（URL）とキーの両方を持つ埋め込みだけを確認するので、画像・引用・目次と、エディタで付けたファイルなどは対象外です。

## 株価チャート埋め込み

noteマネー（money.note.com）の株価チャートを埋め込めます。

### URL方式

対応URLを単独の行に記述すると、株価チャートとして埋め込まれます。

| 種類 | URLパターン | 例 |
|------|------------|-----|
| 日本株 | `https://money.note.com/companies/{証券コード}` | https://money.note.com/companies/5243 |
| 米国株 | `https://money.note.com/us-companies/{ティッカー}` | https://money.note.com/us-companies/GOOG |
| 指数 | `https://money.note.com/indices/{指数コード}` | https://money.note.com/indices/NKY |
| 投資信託 | `https://money.note.com/investments/{ファンドコード}` | https://money.note.com/investments/0331418A |

```markdown
# 注目銘柄

note社の株価チャート:

https://money.note.com/companies/5243
```

### 株価記法

note.comエディタと同様の記法も使用できます。記法は単独の行に、行頭から記述する必要があります。

| 記法 | 説明 | 変換先URL |
|------|------|-----------|
| `^{証券コード}` | 日本株（4-5桁） | `https://money.note.com/companies/{証券コード}` |
| `${ティッカー}` | 米国株（大文字） | `https://money.note.com/us-companies/{ティッカー}` |

```markdown
# 注目銘柄

## note社の株価

^5243

## Googleの株価

$GOOG
```

> **注意**: 株価記法は単独の行に、行頭から記述する必要があります。文中、字下げした行、リスト項目・引用の中に記述した場合は変換されません。コードブロック（ ` ``` `、`~~~`、字下げ、インラインコード）とHTMLブロックの中の記法も変換されません。URLと同じく、前後に空行が無くても独立した埋め込みになります。

## 制限事項

- note.comに登録できないURLは埋め込みになりません（[埋め込みのキー取得に失敗した場合](#埋め込みのキー取得に失敗した場合)）
- 埋め込みを含む本文を `note_update_article` で更新するには、記事キーが必要です。URLだけの行がある本文も、数字のIDでは更新できません
- 対応サービスは予告なく変更される場合があります
- 一部の動画やツイートは、投稿者の設定により埋め込みがブロックされる場合があります

## 他の機能との組み合わせ

埋め込みは他のMarkdown機能と組み合わせて使用できます。

```markdown
# 技術ノート

[TOC]

## はじめに

この記事では $${E = mc^2}$$ について解説します。

## 参考動画

以下の動画がわかりやすいです。

https://www.youtube.com/watch?v=NMHcEDcympM

## まとめ

物理学は面白い。
```

目次、数式などと併用しても正しく処理されます。
