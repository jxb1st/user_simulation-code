#!/bin/bash
# Exports the simulation code (the three *_simulation experiments, their Slurm scripts and design documents) into the clone of
# jxb1st/user_simulation-code (private; user 2026-12-01): rsync without caches / tmp / PDFs / Blender backups, the project layout
# kept so PYTHONPATH and the Slurm scripts work from the repository root; README = tools/simulation_repo_readme.md.
# With a message it also commits and pushes (creating the GitHub repository on the first run).
#   bash experiments/human_device_simulation/tools/export_simulation_repo.sh                  # export + git status count
#   bash experiments/human_device_simulation/tools/export_simulation_repo.sh "what changed"   # export + commit + push
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
DST=${CODE_REPO_DIR:-/gpfs/scrubbed/jxb1st/user_simulation-code}
REPO=jxb1st/user_simulation-code
EXPS="human_device_simulation coffee_user_simulation software_use_simulation coffee_manual_coverage coffee_sim_realism allen_espresso_room"
mkdir -p "$DST/experiments" "$DST/submit_jobs" "$DST/claude_tasks"
EXCL=(--exclude .git --exclude __pycache__ --exclude '*.pyc' --exclude .pytest_cache --exclude tmp/ --exclude '*.pdf' --exclude '*.blend1'
      --exclude human-device-simulation.html --exclude tools/code_repo_header.md --exclude tools/simulation_repo_readme.md --exclude tools/simulation_repo_setup.md)
for e in $EXPS; do
  rsync -a --delete "${EXCL[@]}" "$ROOT/experiments/$e/" "$DST/experiments/$e/"
  mkdir -p "$DST/claude_tasks/$e"
  rsync -a --delete --exclude '*ledger*' "$ROOT/claude_tasks/$e/plans/" "$DST/claude_tasks/$e/plans/"
done
rsync -a --delete --include '*_simulation_*.slurm' --include 'coffee_manual_coverage*.slurm' --include 'coffee_sim_realism*.slurm' --include 'allen_espresso_room*.slurm' --exclude '*' "$ROOT/submit_jobs/" "$DST/submit_jobs/"
cp "$ROOT/experiments/human_device_simulation/tools/simulation_repo_readme.md" "$DST/README.md"
cp "$ROOT/experiments/human_device_simulation/tools/simulation_repo_setup.md" "$DST/SETUP.md"
cp "$ROOT/experiments/human_device_simulation/LICENSE" "$DST/LICENSE"
printf '__pycache__/\n*.pyc\n.pytest_cache/\ntmp/\n*.pdf\n*.blend1\n' > "$DST/.gitignore"
cd "$DST"
[ -d .git ] || git init -q -b main
git add -A
echo "changed files: $(git status --short | wc -l)"
if [ "${1:-}" ]; then
  git commit -q -m "$1" -m "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"
  if ! git remote get-url origin >/dev/null 2>&1; then
    ~/.local/bin/gh repo create "$REPO" --private --source=. --remote=origin --description "Code of the human-device, coffee-user and software-use simulation experiments"
  fi
  git push -q -u origin main && echo "pushed $(git rev-parse --short HEAD)"
fi
