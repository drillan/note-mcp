# Documentation Guidelines

このファイルは、プロジェクトのドキュメンテーションガイドラインを提供します。

## Documentation System

Documentation is built with **Sphinx** + **MyST-Parser** (Markdown support). 依存は `pyproject.toml` の `docs` グループにあります。

### Building Docs

```bash
uv sync --all-groups
uv run make -C docs html
# Output: docs/_build/html/index.html
```

## Writing Guidelines

### Markup Syntax

Write all documentation in [MyST](https://myst-parser.readthedocs.io/en/latest/) format (Markdown for Sphinx).

**Supported extensions** (`docs/conf.py` の `myst_enable_extensions`):
- `colon_fence` - Directive syntax using `:::`
- `deflist` - Definition lists
- `tasklist` - Task lists with `[ ]` and `[x]`

**Common patterns**:

````markdown
# Table of contents
```{contents}
:depth: 2
:local:
```

# Admonitions
```{note}
This is a note.
```

# Code blocks with line numbers
```{code-block} python
:linenos:
def example():
    pass
```
````

### Tone and Style

プロフェッショナルで簡潔な技術文書を心がけてください。

**Avoid**:
- ❌ 誇張表現: "革命的"、"画期的"、"amazing"
- ❌ マーケティング用語: "best-in-class"、"cutting-edge"、"next-generation"
- ❌ 絶対的な表現: "完全サポート"、"必ず"、"絶対"
- ❌ 感嘆符: "！" for professional tone
- ❌ 内部用語: "Phase 1"、"Milestone 3" (代わりに "v0.2+" を使用)
- ❌ 内部参照: "Article 3"、"Article 8" (代わりに概念を直接参照)
- ❌ 過度な太字使用: 文中で`**`を多用すると可読性が低下します

**Prefer**:
- ✅ 事実に基づく記述: "supports"、"provides"、"enables"
- ✅ 限定的な表現: "多くの場合"、"通常"、"一般的に"
- ✅ バージョン表記: "v0.2+"、"since v0.3"、"as of v0.2"
- ✅ 明確で簡潔な技術的記述

### Emphasis

太字（`**bold**`）は本当に必要な場合のみ使用してください。過度な修飾はドキュメントの可読性を損ない、プロフェッショナルな印象を損ないます。

**使用が許可される場合:**
- セクション見出し（自動）
- 重要な警告や要件
- 初出の重要用語

**重要**: 通常の説明文では太字を使用せず、平文で記述してください。

**Avoid over-emphasis**:
```markdown
# ❌ 太字が多すぎる
**このライブラリ**は**すべての機能**に**優れたサポート**を提供します。

# ✅ 適切な太字使用
このライブラリはカスタムツールをサポートします。**注意**: APIキーが必要です。
```

### Code Block Highlighting

構文ハイライターエラーを避けるため、以下に注意してください。

**Common pitfalls**:

#### TOML
```toml
# ❌ TOMLでnullを使用しない
key = null

# ✅ 代わりにコメントを使用
# key = (not set)
```

#### JSON
```json
// ❌ 省略記号を使用しない
{
  "items": [...]
}

// ✅ 完全な構造を示すかコメントを使用
{
  "items": ["item1", "item2"]
}
```

#### Unknown lexers
````text
# ❌ サポートされていないlexerを使用しない
```unknownlang
code here
```

# ✅ 'text'または'bash'を使用
```text
code here
```
````

#### Special characters
```python
# ❌ コードブロック内で矢印記号を避ける
result → value  # ハイライトエラーの原因となる可能性

# ✅ 標準的なASCIIを使用
result = value
```

#### Nested code blocks

コードブロック内にさらにコードブロックを記載する場合（例: Markdown構文の例を示す場合）は、ネスト構文を使用します。

**ネストの方法:**

外側のコードブロックのバッククォートの数を増やします：
- 通常のコードブロック: 3つのバッククォート（```）
- 1段階ネスト: 4つのバッククォート（````）
- 2段階ネスト: 5つのバッククォート（`````）

**例:**

`````markdown
# ❌ 正しくレンダリングされない
```markdown
# MyST構文の例
```{note}
This is a note.
```
```

# ✅ 正しいネスト構文
````markdown
# MyST構文の例
```{note}
This is a note.
```
````
`````

**使用例:**

このファイル内でもネスト構文を使用しています：
- Markup Syntax セクション: MyST構文の例
- Unknown lexers セクション: コードブロックの例

## Structure Guidelines

### File Organization

```
docs/
├── index.md              # トップページ（toctree）
├── quickstart.md         # クイックスタート
├── guide/                # ガイド
├── api/                  # APIリファレンス
├── features/             # 機能詳細
├── development/          # 開発者向け
├── conf.py               # Sphinx の設定
└── Makefile              # ビルド
```

### Document Sections

機能ドキュメントの標準セクション:

1. **Overview** - 簡潔な紹介（2-3文）
2. **Quick Start** - 最小限の動作例
3. **Features** - 詳細な機能リスト
4. **Limitations** - 既知の制約
5. **Troubleshooting** - よくある問題と解決策
6. **FAQ** - よくある質問
7. **Examples** - サンプルコードへのリンク

### Cross-References

```markdown
# 別のドキュメントへのリンク（書いているページからの相対パス）
[記事操作](../guide/articles.md)

# ラベルを付けたセクションへのリンク
(linked-image)=
### リンク付きの画像

[リンク付きの画像](#linked-image)
[リンク付きの画像](../guide/articles.md#linked-image)
```

## Version Documentation

### Feature Status Labels

機能の成熟度を示すラベル:

- **v0.2+** - バージョン0.2以降で利用可能
- **Experimental** - 動作するが変更される可能性がある
- **Deprecated** - 将来削除される予定
- **Planned** - まだ実装されていない

**Example**:
```markdown
## Custom Tools (v0.2+)

### Basic Tools
Dependency-free tools are supported (v0.2+).

### Advanced Features (Experimental)
Advanced dependency injection is supported as an experimental feature.
```

### Version-Specific Notes

バージョン固有の動作を記載する場合:

```markdown
**Version Support**:
- v0.1: Basic support only
- v0.2+: Enhanced features
- v0.2+ (Experimental): Experimental features
```

## Common Warnings to Avoid

ドキュメントビルド時の一般的な警告を避けるため:

1. **Missing cross-references**
   ```markdown
   # ❌ 壊れたリンク
   [Non-existent file](missing.md)

   # ✅ 有効なリンク
   [Existing file](quickstart.md)
   ```

2. **Empty sections before transitions**
   ```markdown
   # ❌ 空のセクション
   ### Section Title

   ---

   # ✅ コンテンツを追加
   ### Section Title

   Content here.

   ---
   ```

3. **Missing toctree entries** (Sphinx)
   - すべてのドキュメントファイルを`index.md`のtoctreeに含める
   - ビルド出力で "document isn't included in any toctree" をチェック

4. **Heading level skips**
   ```markdown
   # ❌ 見出しレベルをスキップ
   # Heading 1
   ### Heading 3  # Skipped level 2

   # ✅ 連続したレベル
   # Heading 1
   ## Heading 2
   ### Heading 3
   ```

## Build Verification

### Before Committing

コミット前に、警告をエラーとして扱ってドキュメントをビルドしてください:

```bash
uv run make -C docs html SPHINXOPTS="-W --keep-going"
```

**Check for**:
- ❌ Errors (must fix)
- ⚠️ Warnings (must fix)
- ✅ Success message

### Clean Build

キャッシュなしでクリーンビルド:

```bash
uv run make -C docs clean
uv run make -C docs html SPHINXOPTS="-W --keep-going"
```

## Configuration

### Documentation System Configuration

**Sphinx Configuration (`docs/conf.py`)**

```python
# Project info
project = "note-mcp"

# Extensions
extensions = ["myst_parser"]

# HTML output
html_theme = "sphinx_rtd_theme"

# MyST configuration
myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "tasklist",
]
```

docstring からページを作る拡張（`sphinx.ext.autodoc` など）は使っていません。

## References

- [MyST Parser Documentation](https://myst-parser.readthedocs.io/en/latest/)
- [Sphinx Documentation](https://www.sphinx-doc.org/)
- [Claude Code Memory System](https://docs.claude.com/ja/docs/claude-code/memory)
