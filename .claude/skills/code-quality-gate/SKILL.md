---
name: code-quality-gate
description: note-mcp でコミットや PR の作成をする前に使います。品質チェック（憲法 Article 5）を実行し、エラーが残ったままのコミットを防ぎます。
allowed-tools: Read Bash Grep
---

# コミット前の品質チェック

次の 2 つを実行し、すべて成功してからコミットします（憲法 Article 5、例外なし）。

```bash
uv run ruff check --fix . && uv run ruff format . && uv run mypy . && uv run ast-grep scan
uv run pytest
```

- 失敗したら、直して最初から実行し直す。時間の制約を理由に飛ばさない
- 型エラーを `# type: ignore` で黙らせない（憲法 Article 9）
- ast-grep の規則は `rules/` にある
- 報告には、実行したコマンドと出力の結果をそのまま書く
