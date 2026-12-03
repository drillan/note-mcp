#!/usr/bin/env bash
# Squash-merge a PR into main after its checks pass, then update the local main
# and remove the PR's worktree and branches.
#
# Usage: scripts/merge-pr.sh <PR number>
#
# Run it from the main checkout or from any worktree. The main checkout must be
# on main. Nothing is merged while the main checkout or the PR's worktree has
# uncommitted changes. Files that git ignores are deleted with the worktree.
#
# Exit codes: 0 when everything is done, 2 when the script refuses to merge,
# otherwise the one of the gh or git command that failed. A failure after the
# merge also stops the script; the message says that the PR is already merged.

set -euo pipefail

fail() {
  echo "merge-pr.sh: $*" >&2
  exit 2
}

require_clean() {
  local changes
  changes="$(git -C "$1" status --porcelain)"
  [ -z "$changes" ] || fail "未コミットの変更があるため、マージしません: $1"$'\n'"$changes"
}

# bash reads a script while running it, and this file can be in the worktree
# that is removed. A function is read to its end before it starts.
main() {
  [ $# -eq 1 ] && [[ "$1" =~ ^[0-9]+$ ]] || fail "PR の番号を 1 つ指定してください: scripts/merge-pr.sh <PR番号>"
  local pr="$1" worktrees main_checkout current
  worktrees="$(git worktree list --porcelain)"
  main_checkout="$(awk '/^worktree / && !found { print substr($0, 10); found = 1 }' <<<"$worktrees")"
  cd "$main_checkout"

  current="$(git branch --show-current)"
  [ "$current" = main ] || fail "$main_checkout のブランチが main ではありません: $current"

  local info state draft cross base branch head
  info="$(gh pr view "$pr" --json state,isDraft,isCrossRepository,baseRefName,headRefName,headRefOid \
    --jq '[.state, .isDraft, .isCrossRepository, .baseRefName, .headRefName, .headRefOid] | @tsv')"
  IFS=$'\t' read -r state draft cross base branch head <<<"$info"
  [ "$state" = OPEN ] || fail "PR #$pr は開いていません: $state"
  [ "$draft" = false ] || fail "PR #$pr は下書きです（isDraft: $draft）"
  [ "$cross" = false ] || fail "PR #$pr はフォークからの PR です（isCrossRepository: $cross）"
  [ "$base" = main ] || fail "PR #$pr のマージ先が main ではありません: $base"

  local local_head worktree
  local_head="$(git for-each-ref --format='%(objectname)' "refs/heads/$branch")"
  if [ -n "$local_head" ] && [ "$local_head" != "$head" ]; then
    fail "手元の $branch（$local_head）が PR の head（$head）と違います"
  fi
  worktree="$(awk -v ref="branch refs/heads/$branch" \
    '/^worktree / { path = substr($0, 10) } $0 == ref { print path }' <<<"$worktrees")"

  gh pr checks "$pr" --watch --fail-fast

  # Checked after the wait, because files can change during it.
  require_clean "$main_checkout"
  [ -z "$worktree" ] || require_clean "$worktree"

  gh pr merge "$pr" --squash --match-head-commit "$head"

  trap 'echo "merge-pr.sh: PR #$1 はマージ済みですが、後片付けに失敗しました" >&2' ERR
  git pull --ff-only origin main
  [ -z "$worktree" ] || git worktree remove "$worktree"
  # A squash merge leaves the branch unmerged for "git branch -d". Both deletions
  # name the merged commit, so a branch that moved meanwhile is kept.
  [ -z "$local_head" ] || git update-ref -d "refs/heads/$branch" "$head"
  git push --force-with-lease="refs/heads/$branch:$head" origin --delete "refs/heads/$branch"

  echo "PR #$pr をマージし、$branch を片付けました"
}

main "$@"
exit
