#!/usr/bin/env bash
# Run the e2e tests against the dev account's file session, to notice changes
# on note.com early (spec FR-022). Never runs on the keyring (production) session.
#
# Usage:
#   NOTE_MCP_E2E_DEV_USER=<dev urlname> scripts/run_e2e_dev.sh [DATA_DIR] [pytest args...]
#
#   DATA_DIR                The dev session's data directory. Defaults to $NOTE_MCP_DATA_DIR.
#   NOTE_MCP_E2E_DEV_USER   The dev account's urlname. The run stops unless the
#                           session in DATA_DIR belongs to this account.
#
# The output is also written to DATA_DIR/e2e-logs/e2e-<timestamp>.log.
# The exit code is the one of pytest.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

fail() {
  echo "run_e2e_dev.sh: $*" >&2
  exit 2
}

if [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; then
  data_dir="$1"
  shift
else
  data_dir="${NOTE_MCP_DATA_DIR:-}"
fi

[ -n "$data_dir" ] || fail "開発用のデータディレクトリを引数か NOTE_MCP_DATA_DIR で指定してください"
[ -d "$data_dir" ] || fail "データディレクトリがありません: $data_dir"
[ -n "${NOTE_MCP_E2E_DEV_USER:-}" ] || fail "開発用アカウントのユーザー名を NOTE_MCP_E2E_DEV_USER で指定してください"

export USE_FILE_SESSION=1
export NOTE_MCP_DATA_DIR="$data_dir"

if ! session_user="$(uv --directory "$ROOT" run python -c '
from note_mcp.auth.session import SessionManager
session = SessionManager().load()
if session is None:
    raise SystemExit("セッションがありません")
print(session.username)
')"; then
  fail "セッションを読めませんでした: $data_dir"
fi

if [ "$session_user" != "$NOTE_MCP_E2E_DEV_USER" ]; then
  fail "セッションのユーザー（$session_user）が NOTE_MCP_E2E_DEV_USER（$NOTE_MCP_E2E_DEV_USER）と違うため、走らせません"
fi
echo "e2e を走らせるアカウント: $session_user（$data_dir）"

log_dir="$data_dir/e2e-logs"
mkdir -p "$log_dir"
log_file="$log_dir/e2e-$(date +%Y%m%d-%H%M%S).log"

set +e
uv --directory "$ROOT" run pytest tests/e2e --run-e2e -q -p no:cacheprovider "$@" 2>&1 | tee "$log_file"
status=${PIPESTATUS[0]}
set -e

echo "ログ: $log_file（終了コード $status）"
exit "$status"
