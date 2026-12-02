#!/bin/bash
# One-off: squash the page repository's git history into a single root commit, force-push it, shrink .git and verify the live site is unchanged.
# Usage: squash_page_history.sh [--dry-run]     (--dry-run: guards + measurements only; prints the mutating commands, runs none of them)
set -euo pipefail
PAGE=/gpfs/projects/embodied3d/jianxu/interactive_model/page/human_device_simulation
URL=https://jxb1st.github.io/human_device_simulation
CLIP=media/fam_open_037_seed37/external.mp4
DRY=0
case "${1:-}" in "") ;; --dry-run) DRY=1 ;; *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;; esac
cd "$PAGE"

# 1. guards (git fetch is the only thing that touches the repository here)
git fetch -q origin
dirty=$(git status --porcelain)
branch=$(git rev-parse --abbrev-ref HEAD)
head=$(git rev-parse HEAD)
remote=$(git rev-parse origin/main)
fail=0
if [ -z "$dirty" ]; then echo "GUARD clean tree: OK"; else echo "GUARD clean tree: FAIL"; echo "$dirty"; fail=1; fi
if [ "$branch" = main ]; then echo "GUARD branch main: OK"; else echo "GUARD branch main: FAIL (on $branch)"; fail=1; fi
if [ "$remote" = "$head" ]; then echo "GUARD origin/main == HEAD: OK ($head)"; else echo "GUARD origin/main == HEAD: FAIL (HEAD $head, origin/main $remote)"; fail=1; fi
[ "$fail" = 0 ] || { echo "refusing: a guard failed"; exit 1; }

# 2. before
echo "BEFORE .git: $(du -sh .git | cut -f1)"
echo "BEFORE commits: $(git log --oneline | wc -l)"
echo "BEFORE git count-objects -vH:"; git count-objects -vH

# 3. live snapshot
live_md5() { curl -s "$URL/index.html" | md5sum | cut -d' ' -f1; }
live_len() { curl -sI "$URL/$CLIP" | grep -i '^content-length' | tr -d '\r' | awk '{print $2}'; }
md5_before=$(live_md5)
len_before=$(live_len)
echo "LIVE index.html md5: $md5_before"
echo "LIVE external.mp4 content-length: $len_before"
[ -n "$len_before" ] || { echo "refusing: could not read the live content-length of $CLIP"; exit 1; }

# 4. squash
STEPS=(
  "git checkout --orphan squash"
  "git add -A"
  "git commit -q -m 'Site snapshot, history squashed on $(date +%F)'"
  "git branch -D main"
  "git branch -m main"
  "git push --force origin main"
  "git reflog expire --expire=now --all"
  "git gc --prune=now --aggressive"
)
if [ "$DRY" = 1 ]; then
  echo "DRY-RUN: would run in $PAGE:"
  printf '  %s\n' "${STEPS[@]}"
  echo "DRY-RUN: then poll $URL every 30 s for up to 10 min until md5 == $md5_before and content-length == $len_before"
  exit 0
fi
git checkout --orphan squash
git add -A
git commit -q -m "Site snapshot, history squashed on $(date +%F)"
git branch -D main
git branch -m main
git push --force origin main
git reflog expire --expire=now --all
git gc --prune=now --aggressive

# 5. after
echo "AFTER .git: $(du -sh .git | cut -f1)"
echo "AFTER git count-objects -vH:"; git count-objects -vH
n=$(git log --oneline | wc -l)
echo "AFTER commits: $n  root: $(git rev-parse --short HEAD)"
[ "$n" = 1 ] || { echo "FAIL: expected 1 commit, found $n"; exit 1; }

# 6. wait for Pages (cache ~10 min) until both live checks equal the snapshot
for i in $(seq 1 20); do
  md5_now=$(live_md5); len_now=$(live_len)
  if [ "$md5_now" = "$md5_before" ] && [ "$len_now" = "$len_before" ]; then echo "LIVE unchanged after $(( (i-1)*30 ))s: md5 $md5_now, content-length $len_now"; exit 0; fi
  [ "$i" = 20 ] || sleep 30
done
[ "$md5_now" = "$md5_before" ] || echo "FAIL: live index.html md5 differs (before $md5_before, now $md5_now)"
[ "$len_now" = "$len_before" ] || echo "FAIL: live external.mp4 content-length differs (before $len_before, now $len_now)"
exit 1
