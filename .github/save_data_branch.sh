#!/usr/bin/env bash
set -euo pipefail
cd live-data
git add -A
git diff --cached --quiet && { echo "Nothing new"; exit 0; }
git -c user.name="nexora-collector" -c user.email="nexora-collector@users.noreply.github.com" \
  commit -qm "Data $(date -u +%Y-%m-%dT%H:%MZ)"
git push origin data
