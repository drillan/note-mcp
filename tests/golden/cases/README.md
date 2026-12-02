# 変換のゴールデンテストのケース

`tests/golden/test_golden.py` が、ここにある入力を変換し、記録した出力と 1 文字ずつ比較します。期待する出力は 2026-11-30 の実装の出力を記録し、目で確認したものです。変換の規則を変えたときは、出力の差分を読んでから期待する出力を書き換えてください。

| ディレクトリ | 入力 | 期待する出力 | 変換 |
|---|---|---|---|
| `markdown_to_html/` | `*.md` | `*.html` | `markdown_to_html()`。要素の ID と埋め込みの仮のキーは 1, 2, 3… の連番に置き換える |
| `html_to_markdown/` | `*.html` | `*.md` | `html_to_markdown()` |
| `local_images/` | `*.md` | `*.json` | `note_create_from_file` が使うローカル画像の検出と、パスの置き換え |

新しいケースは入力だけを置き、`uv run python -m tests.golden.golden record <ディレクトリ名>` で期待する出力を記録します。期待する出力がない入力があると、テストは失敗します。

## 入力の出どころ

- `markdown_to_html/` と `local_images/` の入力は手で書いた
- `html_to_markdown/` の入力は、`markdown_to_html/` の同名の入力を開発用アカウントで下書きとして保存し、GET `/v3/notes/{key}` で読み戻した本文をそのまま使った（2026-11-30）。`many_lists.html` だけは手で書いた（リスト変換の旧上限 100 回を超える 105 個のリスト）
- `html_to_markdown/line_break.html` は手で書いた（Issue #335）。先頭の 2 段落は、開発用アカウントで note.com のエディタが送った本文（2026-12-02、#335 のコメント）に `name`・`id` を付けたもの。3 つ目はエディタが空行に入れる空段落 `<p><br></p>`
- `html_to_markdown/list_then_embed.html` は、Issue #322 の確認で開発用アカウントに公開した記事の本文を GET `/v3/notes/{key}` で読み戻したもの（2026-12-01、Issue #328）。リストの直後に埋め込みがある
- `html_to_markdown/adjacent_ordered_lists.html` は、開発用アカウントで note.com のエディタにキーで打って作った本文の DOM（2026-12-02、#331 のコメント）。`name`・`id` は省いてある。番号付きのリストが 2 つ隣り合う
- `html_to_markdown/linked_image.html` は手で書いた（Issue #460）。`<figure>` は、開発用アカウントで確認した形（2026-12-02、#460 の本文。`rel` は `nofollow noopener`）に合わせた。最後の段落は、#460 より前の `markdown_to_html()` が書いた形

## HTML の往復

`test_html_comes_back` は、`markdown_to_html/` のすべての出力を `html_to_markdown()` と `markdown_to_html()` に通し、要素の ID と埋め込みの仮のキーを除いて同じ HTML に戻ることを確認します（Issue #467）。`note_draft.body` の形（そのまま）と、`data.body` の形（`<code>` の ID、`<img />` の `/`、画像の `contenteditable`・`draggable` がない）の両方を入力にします。戻らないケースはありません。

## 往復で元の Markdown に戻らないもの

`html_to_markdown/` の出力は、`markdown_to_html/` の同名の入力とほぼ同じ Markdown になります。次の違いは、note.com の制約によるもので、内容は欠けません。

| ケース | 違い |
|---|---|
| `heading` | `#` は h2 として保存されるので、`##` に戻る（note.com は h2・h3 しか保存しない。Issue #296） |
| `code_block` | コードブロックの言語名は note.com が保存しないので、戻らない |

`html_to_markdown/line_break` の入力は `markdown_to_html/line_break` の出力ではありません（同名の入力から作っていない）。その出力を `markdown_to_html()` に戻すと、空段落 `<p><br></p>` を除いて入力と同じ構造の HTML になります。

`many_lists` の出力は、105 個のリストの間に空行が入り、記号が `-` と `*` の交互になります。これを `markdown_to_html()` に戻すと、105 個のリストのままです（Issue #331）。

`html_to_markdown/` の `heading`・`list`・`list_item_code_block` の入力は、Issue #296 のあとに保存し直したもの（2026-12-01）。それより前に保存された形（`<li>温州みかん<p></p></li>` など）は `tests/unit/test_html_to_markdown.py` の `TestNoteStoredContentIsKept` で確認している。
