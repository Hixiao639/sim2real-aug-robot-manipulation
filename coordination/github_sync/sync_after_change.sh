#!/usr/bin/env bash
set -euo pipefail
EXPECTED_HTTPS='https://github.com/Hixiao639/sim2real-aug-robot-manipulation.git'
EXPECTED_SSH='git@github.com:Hixiao639/sim2real-aug-robot-manipulation.git'
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
ORIGIN="$(git remote get-url origin)"
if [[ "$ORIGIN" != "$EXPECTED_HTTPS" && "$ORIGIN" != "$EXPECTED_SSH" ]]; then
  printf 'PUBLIC_SYNC_REJECT: unexpected origin %s\n' "$ORIGIN" >&2
  exit 2
fi
BRANCH="$(git symbolic-ref --short HEAD)"
if [[ -z "$BRANCH" ]]; then
  echo 'PUBLIC_SYNC_REJECT: detached HEAD' >&2
  exit 2
fi
push_and_verify() {
  git push --set-upstream origin "HEAD:refs/heads/$BRANCH"
  local_sha="$(git rev-parse HEAD)"
  remote_sha="$(git ls-remote origin "refs/heads/$BRANCH" | awk '{print $1}')"
  if [[ -z "$remote_sha" || "$remote_sha" != "$local_sha" ]]; then
    printf 'PUBLIC_SYNC_UNVERIFIED local=%s remote=%s\n' "$local_sha" "$remote_sha" >&2
    exit 2
  fi
  printf 'PUBLIC_SYNC_VERIFIED branch=%s sha=%s\n' "$BRANCH" "$local_sha"
}
if [[ "$#" -ge 1 && "$1" == "--push-only" ]]; then
  push_and_verify
  exit 0
fi
if [[ "$#" -ne 1 || -z "$1" ]]; then
  echo 'usage: sync_after_change.sh "short commit message"' >&2
  exit 2
fi
git fetch origin "$BRANCH"
if [[ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$BRANCH")" ]]; then
  echo 'PUBLIC_SYNC_REJECT: remote branch moved; review/rebase first' >&2
  exit 2
fi
git add -A
python3 coordination/github_sync/check_staged.py
git diff --cached --check
if ! git diff --cached --quiet; then
  before="$(git rev-parse HEAD)"
  if ! git commit -m "$1"; then
    if [[ "$(git rev-parse HEAD)" == "$before" ]]; then
      echo 'PUBLIC_SYNC_REJECT: commit failed' >&2
      exit 2
    fi
  fi
fi
push_and_verify
