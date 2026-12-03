#!/bin/bash
# encode_videos.sh before|after [slug ...]: the ego videos of a condition → page/coffee_sim_realism/assets/<condition>/<slug>_ego.mp4
# (960×540 10 fps, crf 26; login-node ffmpeg, one thread). before: outputs/coffee_sim_realism/before/<slug>_ego.mp4;
# after: outputs/human_device_simulation/runs/realism_<slug>_seed37/videos/demo/ego.mp4. FORCE=1 re-encodes.
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
COND=$1; shift
OUT=page/coffee_sim_realism/assets/$COND; mkdir -p "$OUT"
if [ $# -eq 0 ]; then set -- $(python3 -c "import yaml; print(' '.join(v['slug'] for v in yaml.safe_load(open('experiments/coffee_sim_realism/config/videos.yaml'))['videos']))"); fi
for S in "$@"; do
  if [ "$COND" = before ]; then SRC=outputs/coffee_sim_realism/before/${S}_ego.mp4; else SRC=outputs/human_device_simulation/runs/realism_${S}_seed37/videos/demo/ego.mp4; fi
  [ -f "$SRC" ] || { echo "$COND $S: not rendered"; continue; }
  if [ -z "${FORCE:-}" ] && [ -f "$OUT/${S}_ego.mp4" ] && [ "$OUT/${S}_ego.mp4" -nt "$SRC" ]; then echo "$COND $S: up to date"; continue; fi
  nice -n 10 ffmpeg -y -hide_banner -loglevel error -threads 1 -i "$SRC" -c:v libx264 -crf 26 -preset medium -threads 1 -pix_fmt yuv420p -movflags +faststart -an "$OUT/${S}_ego.mp4" \
    && echo "$COND $S: $(( $(stat -c %s "$OUT/${S}_ego.mp4") / 1024 )) kB"
done
