#!/usr/bin/env bash
# Put the "data" branch in ./live-data, creating it on the first run only.
set -euo pipefail
code=0
git ls-remote --exit-code --heads origin data >/dev/null || code=$?
if [ "$code" -eq 0 ]; then
  git fetch --depth=1 origin data
  git worktree add -B data live-data FETCH_HEAD
elif [ "$code" -eq 2 ]; then
  git worktree add --orphan -b data live-data
else
  echo "Could not reach the repository; stopping so no history is lost"
  exit 1
fi
