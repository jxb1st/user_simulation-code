#!/bin/bash
# After the six ego renders (realism_<slug>_seed37/videos/demo/ego.mp4): page videos, the after judge (frames + Gemini scores + table),
# the site rebuilt and pushed with the panel card.   bash experiments/coffee_sim_realism/tools/after_renders.sh
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export OPENBLAS_NUM_THREADS=2
set -e
bash experiments/coffee_sim_realism/tools/encode_videos.sh after
( cd experiments/coffee_sim_realism && nice -n 10 $PY -m judge.judge frames --condition after && nice -n 10 $PY -m judge.judge score --condition after && nice -n 10 $PY -m judge.judge table )
nice -n 10 $PY experiments/coffee_sim_realism/page/build_site.py
$PY - <<'PYEOF'
import json; from pathlib import Path
mf = Path("page/interactive_model_panel/experiments.json"); entry = json.loads(Path("experiments/coffee_sim_realism/page/manifest_entry.json").read_text())
items = json.loads(mf.read_text()); items = [entry if e["slug"] == entry["slug"] else e for e in items]; mf.write_text(json.dumps(items, indent=4, ensure_ascii=False) + "\n")
PYEOF
python3 .claude/skills/publish-panel/check_page.py --panel page/interactive_model_panel --exp page/coffee_sim_realism --redesigned | tail -1
echo "ready to push: git -C page/coffee_sim_realism add -A && commit && push; then the panel manifest"
