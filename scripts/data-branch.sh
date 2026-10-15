#!/usr/bin/env bash
# data ブランチ (スナップショットと要約結果の置き場) の checkout と更新。
#
# 使用方法:
#   scripts/data-branch.sh checkout <dir> [branch]
#   scripts/data-branch.sh commit <dir> <branch> <message> [pathspec...]
#
# checkout は branch を <dir> に worktree として取り出す。remote に無ければ空の orphan
# branch を作る。worktree は main の checkout と設定 (認証を含む) を共有するため、
# 別途トークンを配置しない。commit は差分があるときだけ commit して push する。
set -euo pipefail

usage() {
  echo "使用方法: $0 checkout <dir> [branch] | commit <dir> <branch> <message> [pathspec...]" >&2
  exit 2
}

git_identity() {
  git -c "user.name=${GIT_USER_NAME:-github-actions[bot]}" \
    -c "user.email=${GIT_USER_EMAIL:-41898282+github-actions[bot]@users.noreply.github.com}" \
    "$@"
}

checkout() {
  local dir="$1" branch="${2:-data}"
  if [ -e "$dir" ]; then
    echo "$dir は既に存在する" >&2
    exit 1
  fi
  if git fetch --quiet origin "refs/heads/$branch" 2>/dev/null; then
    git worktree add --quiet -B "$branch" "$dir" FETCH_HEAD
    echo "data branch: $branch を $dir に取り出した ($(git -C "$dir" rev-parse --short HEAD))"
  else
    # 初回は remote に branch が無い。履歴を持たない branch として作る。
    git worktree add --quiet --orphan -b "$branch" "$dir"
    echo "data branch: $branch を新規に作成した ($dir)"
  fi
}

commit() {
  local dir="$1" branch="$2" message="$3" current
  shift 3
  # checkout 中の branch と push 先が異なると、無関係な履歴を push しようとして
  # non-fast-forward で失敗するか、別 branch を上書きする。先に照合して止める。
  current="$(git -C "$dir" symbolic-ref --quiet --short HEAD || true)"
  if [ "$current" != "$branch" ]; then
    echo "$dir の branch は '$current' であり、push 先 '$branch' と一致しない" >&2
    exit 1
  fi
  git -C "$dir" add -A -- "$@"
  if git -C "$dir" diff --cached --quiet; then
    echo "data branch: $branch に変更はない"
    return 0
  fi
  git_identity -C "$dir" commit --quiet -m "$message"
  git -C "$dir" push --quiet origin "HEAD:refs/heads/$branch"
  echo "data branch: $branch に push した ($(git -C "$dir" rev-parse --short HEAD))"
}

case "${1:-}" in
  checkout)
    [ $# -ge 2 ] || usage
    checkout "$2" "${3:-data}"
    ;;
  commit)
    [ $# -ge 4 ] || usage
    commit "$2" "$3" "$4" "${@:5}"
    ;;
  *)
    usage
    ;;
esac
