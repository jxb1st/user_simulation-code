#!/bin/bash
# encode_reenact.sh [slug ...]: the rendered external view of each re-enacted video (outputs/human_device_simulation/runs/real_<slug>_seed37/
# videos/demo/external.mp4, 960×540 10 fps crf 18) → page/coffee_manual_coverage/assets/reenact/<slug>.mp4 (854×480, crf 28, a few MB).
# Login-node work: ffmpeg with one thread. Without arguments: every slug in config/reenact.yaml whose render exists.
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
OUT=page/coffee_manual_coverage/assets/reenact; mkdir -p "$OUT"
if [ $# -eq 0 ]; then
  set -- $(python3 -c "import yaml; print(' '.join(c['slug'] for c in yaml.safe_load(open('experiments/coffee_manual_coverage/config/reenact.yaml'))['videos'].values()))")
fi
for S in "$@"; do
  SRC=outputs/human_device_simulation/runs/real_${S}_seed37/videos/demo/external.mp4
  [ -f "$SRC" ] || { echo "$S: not rendered"; continue; }
  if [ -f "$OUT/$S.mp4" ] && [ "$OUT/$S.mp4" -nt "$SRC" ]; then echo "$S: up to date"; continue; fi
  nice -n 10 ffmpeg -y -hide_banner -loglevel error -threads 1 -i "$SRC" -vf "scale=854:480" -c:v libx264 -crf 28 -preset medium -threads 1 -movflags +faststart -an "$OUT/$S.mp4" \
    && echo "$S: $(du -k "$OUT/$S.mp4" | cut -f1) kB"
done
