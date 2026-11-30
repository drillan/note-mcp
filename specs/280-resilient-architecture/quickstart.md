# Quickstart: 段階ごとの確認手順

各段階の PR を出す前に、次をすべて通す（FR-023）。

## 1. 品質検査と単体テスト

```bash
uv run ruff check --fix . && uv run ruff format . && uv run mypy .
uv run pytest --ignore=tests/e2e
```

段階 6 のあとは、ast-grep の検査も加わる。

```bash
uv run ast-grep scan
```

## 2. e2e テスト（開発用アカウント）

本番アカウントで走らせないよう、必ず開発用のセッションを指定する。

```bash
# セッションが開発用アカウントであることを確かめる
USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=/home/driller/.note-mcp-dev \
  uv run python -c 'from note_mcp.auth.session import SessionManager; s = SessionManager().load(); print(s.username if s else None)'
# → keen_bee9362 と表示されること

USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=/home/driller/.note-mcp-dev uv run pytest tests/e2e
```

段階 6 のあとは、同じことを `scripts/run_e2e_dev.sh` で行う。

基準（2026-11-30）: 165 件すべて通過、所要約 2 分 30 秒。

## 3. 契約の確認

```bash
uv run pytest tests/contract
```

MCP ツールの名前と引数、note-writing が import する 5 つの経路が変わっていないことを確かめる（[contracts/](./contracts/)）。

## 4. 利用側への影響

Python の経路やエラーの文言に関わる段階（段階 1、2、4）では、マージのあとで note-writing の依存を更新して動作を確かめるよう、note-writing の担当セッションに知らせる。
