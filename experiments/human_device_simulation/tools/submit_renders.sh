#!/bin/bash
# submit_renders.sh <run_id> ...: one render array per baked run (3 views × ceil(n_frames/500) chunks, full H200s); prints job ids.
# VIEWS="ego" (space-separated subset of external ego detail) renders only those views, e.g. after a camera re-framing.
# Frames left by an older trajectory (render_report.json hash != manifest hash) are deleted first: render_run.py --resume refuses them.
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
VIEWS=${VIEWS:-external ego detail}
NV=$(echo $VIEWS | wc -w)
for RUN in "$@"; do
  D=outputs/human_device_simulation/runs/$RUN
  N_FRAMES=$($PY -c "import json; print(json.load(open('$D/manifest.json'))['timing']['n_frames'])")
  for V in $VIEWS; do
    REP=$D/frames/preview/$V/render_report.json
    if [ -f "$REP" ]; then
      SAME=$($PY -c "import json; print(json.load(open('$REP')).get('trajectory_hash') == json.load(open('$D/manifest.json'))['trajectory_hash'])")
      if [ "$SAME" != "True" ]; then echo "$RUN/$V: stale frames (other trajectory) removed"; rm -rf "$D/frames/preview/$V"; fi
    fi
  done
  N=$(( (N_FRAMES + 499) / 500 ))
  OUT=$(sbatch --array=0-$((NV * N - 1)) --export=ALL,RUN_ID=$RUN,PROFILE=preview,N_CHUNKS=$N,VIEWS="$VIEWS" submit_jobs/human_device_simulation_render.slurm 2>&1)
  echo "$RUN frames=$N_FRAMES chunks=$N views=$NV tasks=$((NV * N)) $(echo "$OUT" | grep -E 'COST|Submitted' | tr '\n' ' ')"
done
