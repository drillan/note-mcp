# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

note.com 用の MCP サーバーです。`.specify/memory/constitution.md`（憲法）の原則に従います。実装の前に必ず確認してください。次の条は例外なしで守ります。

- **Article 1**: テストファースト。テストを先に書いてユーザーの承認を得て、失敗を確認してから実装する
- **Article 5**: 品質チェックのエラーをすべて解消してからコミットする
- **Article 6**: 推測・ハードコードの禁止。データの取得に失敗したとき、既定値で続けない
- **Article 7**: 重複の禁止。実装の前に既存のコードを探す。重複を見つけたら作業を止め、リファクタリングの計画を立てる
- **Article 9**: すべての関数・メソッド・変数に型注釈を付ける。`Any` を避け、型エラーを無視しない
- **Article 11**: 命名規則（`.claude/git-conventions.md`）に従う

仕様が曖昧なときは実装を止めて確認します（Article 2）。docstring は Google-style で書きます（Article 10）。

## コマンド

```bash
# 依存関係のインストール（開発用とドキュメント用を含む）
uv sync --all-groups

# e2e 以外のすべてのテスト（tests/e2e は --run-e2e を付けたときだけ走る）
uv run pytest

# 特定のテスト
uv run pytest tests/unit/test_file.py::TestClass::test_function -v

# コミット前のチェック（必須）。ast-grep の規則は rules/ にある
uv run ruff check --fix . && uv run ruff format . && uv run mypy . && uv run ast-grep scan

# e2e は開発用アカウントでだけ、このスクリプトから走らせる（絞り込みは -k、詳細: docs/development/testing.md）
NOTE_MCP_E2E_DEV_USER=<開発用アカウントのユーザー名> scripts/run_e2e_dev.sh <開発用のデータディレクトリ>
```

e2e のプレビューは、既定では headless です。画面を見るときは `NOTE_MCP_TEST_HEADLESS=false` を付けます。

## 実装の決まり

- 記事の操作は API だけで行う。Playwright を使うのは、ログイン、プレビュー、investigator（通信の記録とブラウザ操作の機能）だけ
- ツールの失敗は、文字列で返さずに `ToolError` を送出する（`src/note_mcp/decorators.py`、`docs/development/architecture.md`）
- `tests/e2e/` の外のテストは、`tests/isolation.py` がネットワーク・キーリング・ブラウザを遮断する。この遮断を外さない
- `httpx` ではなく `httpx2` を使う
- 変換の規則は `tests/golden/` で固定している。期待値を記録し直す前に、差分を読む
- ルビ（`｜漢字《かんじ》`）は変換せず、そのまま note.com に送る。`<ruby>` タグは note.com が取り除く

note.com の API の調査には `.claude/skills/api-investigator/SKILL.md` と `docs/api/investigator.md` を使います。

## 変更の記録

このファイルに変更の履歴を書きません。

| 内容 | 書く場所 |
|------|---------|
| 利用者に影響する変更 | `CHANGELOG.md`（書き方: `docs/development/contributing.md`） |
| 変更の理由 | コミットメッセージ |
| 確認したことと、未確認のこと | PR の本文 |
| 調査で分かった note.com の動作 | issue のコメントと、関係する `docs/` |

2026-12-03 までの履歴は、`git show 2be87d1:CLAUDE.md` の Recent Changes にあります。

## Test URLs (実在するURL)

テスト・動作確認時は**必ず以下の実在するURL**を使用すること。架空のURLを生成してはならない。

| サービス | URL |
|---------|-----|
| YouTube | https://www.youtube.com/watch?v=NMHcEDcympM |
| X (Twitter) | https://x.com/patraqushe/status/1326880858007990275 |
| note.com | https://note.com/drillan/n/n7379c02632c9 |
| GitHub Gist | https://gist.github.com/drillan/71aab0a37b413be66bedf6c011d7cd37 |
| GitHub Repository | https://github.com/drillan/note-mcp |
| noteマネー（日本株） | https://money.note.com/companies/5243 |
| noteマネー（指数） | https://money.note.com/indices/NKY |
| noteマネー（投資信託） | https://money.note.com/investments/0331418A |
| noteマネー（米国株） | https://money.note.com/us-companies/GOOG |
| connpass | https://fin-py.connpass.com/event/381982/ |
| 一般のサイト（記事カード） | https://www.python.org/ |
| CodePen | https://codepen.io/valhead/pen/nyQbLO |
| CodePen（チーム） | https://codepen.io/team/css-tricks/pen/ZGYZBx |
| Docswell | https://www.docswell.com/s/praxi_S_pace/K4VVQL-python |
| Docswell（`www.` なし、記事カード） | https://docswell.com/s/kyoto-kaira/ZN7JMV-2026-04-30-210720 |
| Docswell（タグ、記事カード） | https://www.docswell.com/tag/python |
| Vimeo | https://vimeo.com/76979871 |
| Vimeo（プレーヤー） | https://player.vimeo.com/video/76979871 |
| ニコニコ動画 | https://www.nicovideo.jp/watch/sm9 |
| SoundCloud（曲） | https://soundcloud.com/forss/flickermood |
| SoundCloud（sets） | https://soundcloud.com/freeambientmusic/sets/ambient-music |
| SoundCloud（ユーザー、記事カード） | https://soundcloud.com/forss |
| SoundCloud（ユーザーの曲の一覧） | https://soundcloud.com/forss/tracks |
| SoundCloud（`/pages/`、記事カード） | https://soundcloud.com/pages/contact |
| SoundCloud（検索、記事カード） | https://soundcloud.com/search/sounds?q=a |
| SoundCloud（`m.`、記事カード） | https://m.soundcloud.com/spitbox/sets/ambient |
| Spotify（track） | https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC |
| Spotify（album） | https://open.spotify.com/album/0bIumJekzhCF39qE59Q5ld |
| Spotify（playlist） | https://open.spotify.com/playlist/3r9Atus504uqFgTs4VgG50 |
| Spotify（artist） | https://open.spotify.com/artist/2wOqMjp9TyABvtHdOSOTUS |
| Spotify（episode） | https://open.spotify.com/episode/2KusHSqtXBjREVnj0Ql97M |
| Apple Podcasts | https://podcasts.apple.com/us/podcast/talk-python-to-me/id979020229 |
| Bluesky（投稿） | https://bsky.app/profile/bsky.app/post/3kh5rarr3gn2n |
| Bluesky（プロフィール） | https://bsky.app/profile/bsky.app |

## Issue Workflow

issue対応時は以下のワークフローに従う。

**標準ワークフロー:**

| Step | 作業内容 | コマンド/操作 |
|------|---------|--------------|
| 1 | issueを作成 | GitHub上で手動作成 |
| 2 | issueを読み込み、ブランチ作成、計画立案 | `/start-issue <issue番号>` |
| 3 | 計画承認後、TDDワークフローに従って実装 | TDD実装 |
| 4 | PR作成 | `/commit-commands:commit-push-pr` |
| 5 | PRレビュー | `/pr-review-toolkit:review-pr` |
| 6 | レビューコメント対応 | `/review-pr-comments` |
| 7 | PRマージ | `/merge-pr <PR番号>` |

**ブランチ・コミット・worktree命名規則:**

@.claude/git-conventions.md

**進捗記録（issue-reporter）:**

ワークフロー実施中、以下のタイミングでissue-reporterスキルに従い対象issueにコメントを投稿する:

| タイミング | 報告タイプ | 例 |
|-----------|-----------|-----|
| 計画立案完了時 | Plan | 実装計画、予想される課題 |
| 重要な知見発見時 | Insight | API仕様の発見、設計変更の決定 |
| 問題・ブロッカー発覚時 | Problem | テスト失敗の原因、実装上の障害 |

詳細: `.claude/skills/issue-reporter/SKILL.md`

## Documentation

`docs/` は Sphinx と MyST-Parser で書きます。ガイドラインは `.claude/docs.md` にあります。
