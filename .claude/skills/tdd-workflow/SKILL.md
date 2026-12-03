---
name: tdd-workflow
description: note-mcp で新機能の実装、バグ修正、リファクタリングを始めるときに使います。テストファースト（憲法 Article 1）のうち、このリポジトリに固有の決まりを示します。
allowed-tools: Read Edit Write Glob Grep Bash
---

# このリポジトリのテストファースト

Red-Green-Refactor の進め方は `superpowers:test-driven-development` に従います。ここには、このリポジトリに固有の決まりだけを書きます。

1. テストを先に書き、**ユーザーの承認を得てから**実装する（憲法 Article 1、例外なし）
2. 実装の前にテストを実行し、想定した理由で失敗することを確認する
3. 実装が終わったら `uv run pytest` で全体を確認し、`code-quality-gate` スキルのチェックを通す

## テストの置き場所

- 1 つの機能に 1 つのテストファイルを対応させる（例: `src/note_mcp/utils/table_of_contents.py` と `tests/unit/test_table_of_contents.py`）
- 単体テストは `tests/unit/` に置く。`tests/` の直下には置かない（ネットワークなどの遮断が効かず、`tests/unit/test_isolation.py` が失敗する）
- `tests/isolation.py` の遮断を外さない。note.com に届くテストは `tests/e2e/` だけに置く（`docs/development/testing.md`）
- 変換の規則は `tests/golden/` で固定している。期待値を記録し直す前に、差分を読む
