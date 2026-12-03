# 画像操作

note-mcpでは、記事の画像を3つの方法で操作できます。画像以外のファイルを読者に配るときは、[ファイルの添付](attachments.md)を使います。

## サポートされる形式

| 形式 | MIME Type |
|------|-----------|
| JPEG | image/jpeg |
| PNG | image/png |
| GIF | image/gif |

**最大ファイルサイズ**: 10MB

note.com は、本文用の画像でもアイキャッチでも WebP を受け付けません。`.webp` のファイルは送信前にエラーになるので、JPEG か PNG に変換してください。自動では変換しません。形式は拡張子で判断し、ファイルの中身は調べません。

## アイキャッチ画像

`note_upload_eyecatch`ツールで記事の見出し（アイキャッチ）画像をアップロードします。

```
記事ID 12345678 にアイキャッチ画像をアップロードしてください:
/path/to/header.jpg
```

アップロードした画像は自動的に記事の見出し画像として設定されます。

### パラメータ

| パラメータ | 説明 |
|-----------|------|
| `file_path` | アップロードする画像ファイルのパス |
| `note_id` | 画像を関連付ける記事のキー（例: `n1234567890ab`）または数字の ID |

## 本文用画像のアップロード

`note_upload_body_image`ツールで本文埋め込み用の画像をアップロードします。

```
本文用画像をアップロードしてください:
/path/to/figure.png
```

**重要**: このツールは画像をアップロードしてURLを返すだけです。画像を記事に直接挿入するには`note_insert_body_image`を使用してください。

### パラメータ

| パラメータ | 説明 |
|-----------|------|
| `file_path` | アップロードする画像ファイルのパス |

### レスポンス例

```
本文用画像をアップロードしました。URL: https://assets.st-note.com/...

※画像を記事に直接挿入するには note_insert_body_image を使用してください。
```

## 本文への画像挿入

`note_insert_body_image`ツールで画像を記事本文に直接挿入します。

```
記事 n1234567890ab に画像を挿入してください:
/path/to/diagram.png
キャプション: 図1. システム構成図
```

### パラメータ

| パラメータ | 説明 |
|-----------|------|
| `file_path` | 挿入する画像ファイルのパス |
| `article_id` | 画像を挿入する記事のキー（例: `n1234567890ab`）。数字の ID はエラーになる |
| `caption` | 画像のキャプション（オプション） |

### 動作

API経由で画像を挿入します（ブラウザ不要）:

1. 記事の現在のHTML本文を取得（公開済みの記事に未公開の変更があるときは、その変更の本文）
2. 画像ファイルをS3にアップロード
3. 画像HTML（`<figure><img><figcaption>`）を生成
4. 本文末尾に画像HTMLを追加
5. `draft_save` APIで記事を保存

アップロードの後に保存が失敗すると、エラーに記事キーと画像の 1 行（`![](画像URL "キャプション")`）が入ります。挿入し直す前に、`note_get_article` で本文を確認してください。行が無ければ、本文に足して `note_update_article` で保存します。確認せずに挿入し直すと、画像が 2 つ入る可能性があります。

## 画像へのリンクの設定

画像をクリックしたときの移動先は、記事の Markdown で指定します。`note_upload_body_image` が返す URL を使い、次の 1 行だけの段落を書きます。

```markdown
[![代替テキスト](画像URL "キャプション")](https://www.python.org/)
```

`note_create_from_file` に渡すファイルでは、画像 URL の代わりにローカルのパスを書けます。`note_insert_body_image` にはリンク先の引数がありません。規則は[記事操作](articles.md#linked-image)にあります。

## 幅の小さい画像

`width` が 620 未満の画像と、`width` が無い画像は、`note_get_article` の本文では 1 行の HTML になります。その行を残して保存すると、幅も残ります。規則は[記事操作](articles.md#small-image)にあります。

## 画像操作の比較

| ツール | 用途 | 方法 |
|--------|------|------|
| `note_upload_eyecatch` | アイキャッチ画像 | API |
| `note_upload_body_image` | 画像URLの取得 | API |
| `note_insert_body_image` | 本文への画像挿入 | API |

## 記事キーの確認

`note_insert_body_image`には記事キー（例: `n1234567890ab`）が必要です。`note_upload_eyecatch`では、記事キーと数字の ID のどちらも使えます。`note_list_articles`で記事一覧を取得し、キーを確認できます。

```
記事一覧を取得してください
```

## エラーハンドリング

### ファイルが見つからない

```
File not found: /path/to/image.jpg
```

→ ファイルパスを確認してください

### ファイル形式が無効

```
Invalid file format: .bmp. Allowed formats: .gif, .jpeg, .jpg, .png
```

→ サポートされる形式に変換してください

WebP のときは、変換先の案内が付きます。

```
Invalid file format: .webp. note.com does not accept WebP images. Convert the file to JPEG or PNG. Allowed formats: .gif, .jpeg, .jpg, .png
```

→ JPEG か PNG に変換してください

### ファイルサイズ超過

```
File size (15000000 bytes) exceeds maximum allowed size (10485760 bytes)
```

→ 10MB以下に圧縮してください

## ワークフロー例

### 記事作成から画像設定まで

1. 下書き記事を作成：
   ```
   タイトル「画像付き記事」で下書きを作成してください
   ```

2. 記事キーを確認：
   ```
   下書き記事の一覧を取得してください
   ```

3. アイキャッチ画像を設定：
   ```
   記事ID 12345678 にアイキャッチ画像を設定:
   /path/to/header.jpg
   ```

4. 本文に画像を挿入：
   ```
   記事 n1234567890ab に画像を挿入:
   /path/to/figure.png
   キャプション: 図1の説明
   ```

5. プレビューで確認：
   ```
   記事 n1234567890ab のプレビューを表示してください
   ```
