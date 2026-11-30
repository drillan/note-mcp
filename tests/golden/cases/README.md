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

## 記録した出力のうち、内容が欠けるもの

次の出力は今の振る舞いを記録したもので、正しい変換ではありません。直したときに期待する出力も書き換えます。

| ケース | 起きていること |
|---|---|
| `markdown_to_html/list` | 入れ子のリストで、`<p>` の開きと閉じがずれた HTML になる。note.com は入れ子の最初の項目を `<li>温州みかん<p></p></li>` として保存する |
| `markdown_to_html/list_item_code_block` | コードブロックが `<p>` の中に入る。note.com は前後に空の `<p></p>` を足して保存する |
| `markdown_to_html/heading` | `<h1>` は note.com に保存されず、「見出し1」が消える |
| `html_to_markdown/code_block` | コードブロック内の `&lt;hello&gt;` が消える |
| `html_to_markdown/embed`、`stock_notation` | 埋め込みの `<figure>` が出力から消える |
| `html_to_markdown/list` | 段落で包まれていない入れ子の最初の項目（温州みかん）が消える |
| `html_to_markdown/list_item_code_block` | コードブロックで始まる項目が消える |
| `html_to_markdown/text_align` | 中央寄せと右寄せの段落が `->中央寄せ右寄せ` の 1 行になる |
| `html_to_markdown/toc` | 目次（`<table-of-contents>`）が消える |
