#!/usr/bin/env bash
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
test -x coordination/github_sync/sync_after_change.sh
test -x coordination/github_sync/hooks/pre-commit
test -x coordination/github_sync/hooks/post-commit
git config --local core.hooksPath "$ROOT/coordination/github_sync/hooks"
printf 'Git hooks installed at %s\n' "$(git config --local --get core.hooksPath)"
