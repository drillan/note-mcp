---
name: merge-pr
description: CI の成功を待って PR を squash マージし、worktree とブランチを片付けます。
argument-hint: <PR番号>
disable-model-invocation: true
allowed-tools: Bash(scripts/merge-pr.sh *)
---

# PR のマージ

次のコマンドを 1 回だけ実行し、終了コードと出力を報告してください。CI の完了まで待つので、バックグラウンドで実行します。

```bash
scripts/merge-pr.sh $ARGUMENTS
```

終了コードが 0 でなければ、そこで止まります。`gh pr merge` や `git worktree remove --force` で続きを進めないでください。「マージ済みですが、後片付けに失敗しました」と出たときは、残った worktree とブランチを報告します。
