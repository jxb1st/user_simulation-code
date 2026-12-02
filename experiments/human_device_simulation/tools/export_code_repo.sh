#!/bin/bash
# Exports this experiment's code into the clone of jxb1st/human_device_simulation-code (private; user 2026-10-28): rsync without
# caches / tmp / PDFs, README = tools/code_repo_header.md + README.md; with a message it also commits and pushes.
#   bash tools/export_code_repo.sh                      # export + git status count
#   bash tools/export_code_repo.sh "what changed"       # export + commit + push
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
DST=${CODE_REPO_DIR:-/gpfs/scrubbed/jxb1st/human_device_simulation-code}
mkdir -p "$DST"
rsync -a --delete --exclude .git --exclude __pycache__ --exclude '*.pyc' --exclude .pytest_cache --exclude tmp/ --exclude '*.pdf' \
      --exclude human-device-simulation.html --exclude tools/code_repo_header.md "$HERE/" "$DST/"
{ cat "$HERE/tools/code_repo_header.md"; echo; cat "$HERE/README.md"; } > "$DST/README.md"
cd "$DST"
[ -d .git ] || git init -q -b main
git add -A
echo "changed files: $(git status --short | wc -l)"
if [ "${1:-}" ]; then
  git commit -q -m "$1" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>" && git push -q origin main && echo "pushed $(git rev-parse --short HEAD)"
fi
