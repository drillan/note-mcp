---
name: start-issue
description: GitHub の issue の番号を渡されて着手するときに使います。issue を読み、規則に沿った名前のブランチを作り、実装計画の承認を得て issue に記録します。
argument-hint: <issue番号>
---

# issue への着手

対象の issue: $ARGUMENTS

1. `gh issue view <issue番号> --comments` で、本文とコメントを読む。番号がない、issue が読めない、閉じている、のどれかなら止まって確認する
2. `.claude/git-conventions.md` を読み、ブランチ名を決める。`git branch -a --list "*/<issue番号>-*"` で既存のブランチを探し、あればそれを使う
3. ブランチがなければ、最新の `origin/main` から作る。別の作業と並行するときは、同じファイルの「Git Worktree」の規則で worktree を作り、その中で `uv sync --all-groups` を実行する
4. 計画を立てる。仕様を詰める必要があれば `superpowers:brainstorming`、手順が複数に分かれるなら `superpowers:writing-plans` を使う。計画には、影響するファイル、先に書くテスト、確認の方法を含める。設計と計画のファイルはコミットしない（スクラッチ領域に書き、issue に記録する）
5. 計画の承認を得てから、`issue-reporter` スキルの Plan の形式で issue に記録する

承認の前に実装を始めないでください。テストの承認（憲法 Article 1）は、計画の承認とは別に必要です。
