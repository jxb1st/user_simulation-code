#!/bin/bash
# encode_reenact.sh [slug ...]: the rendered external view of each re-enacted video (outputs/human_device_simulation/runs/real_<slug>_seed37/
# videos/demo/external.mp4, 960×540 10 fps crf 18) → page/coffee_manual_coverage/assets/reenact/<slug>.mp4 (same size, crf 22: the scene is
# mostly still, so a run of 3000 frames is ≈ 2 MB). FORCE=1 re-encodes assets that are newer than their source.
# Login-node work: ffmpeg with one thread. Without arguments: every slug in config/reenact.yaml whose render exists.
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
OUT=page/coffee_manual_coverage/assets/reenact; mkdir -p "$OUT"
if [ $# -eq 0 ]; then
  set -- $(python3 -c "import yaml; print(' '.join(c['slug'] for c in yaml.safe_load(open('experiments/coffee_manual_coverage/config/reenact.yaml'))['videos'].values()))")
fi
for S in "$@"; do
  SRC=outputs/human_device_simulation/runs/real_${S}_seed37/videos/demo/external.mp4
  [ -f "$SRC" ] || { echo "$S: not rendered"; continue; }
  if [ -z "${FORCE:-}" ] && [ -f "$OUT/$S.mp4" ] && [ "$OUT/$S.mp4" -nt "$SRC" ]; then echo "$S: up to date"; continue; fi
  nice -n 10 ffmpeg -y -hide_banner -loglevel error -threads 1 -i "$SRC" -c:v libx264 -crf 22 -preset medium -threads 1 -pix_fmt yuv420p -movflags +faststart -an "$OUT/$S.mp4" \
    && echo "$S: $(( $(stat -c %s "$OUT/$S.mp4") / 1024 )) kB"
done
