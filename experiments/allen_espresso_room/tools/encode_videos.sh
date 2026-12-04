#!/bin/bash
# encode_videos.sh [run_stem ...]: the rendered view (VIEW=ego, default; front; external) of each allen_espresso_room run
# (outputs/human_device_simulation/runs/<stem>_seed37/videos/demo/<view>.mp4, 960×540 10 fps crf 18) → page/allen_espresso_room/assets/
# {manual|reenact}/<stem>_<view>.mp4 (same size, crf 22 external / 26 ego). FORCE=1 re-encodes assets that are newer than their source.
# Login-node work: ffmpeg with one thread. Without arguments: every program yaml of the experiment whose render exists.
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
VIEW=${VIEW:-ego}; CRF=${CRF:-$([ "$VIEW" = ego ] && echo 26 || echo 22)}
if [ $# -eq 0 ]; then
  set -- $(ls experiments/allen_espresso_room/config/programs/*.yaml | xargs -n1 basename | sed 's/\.yaml$//')
fi
for S in "$@"; do
  case "$S" in manual_*) KIND=manual;; real_*) KIND=reenact;; *) echo "$S: not a manual_ / real_ program"; continue;; esac
  OUT=page/allen_espresso_room/assets/$KIND; mkdir -p "$OUT"
  SRC=outputs/human_device_simulation/runs/${S}_seed37/videos/demo/$VIEW.mp4
  [ -f "$SRC" ] || { echo "$S: not rendered"; continue; }
  if [ -z "${FORCE:-}" ] && [ -f "$OUT/${S}_$VIEW.mp4" ] && [ "$OUT/${S}_$VIEW.mp4" -nt "$SRC" ]; then echo "$S: up to date"; continue; fi
  nice -n 10 ffmpeg -y -hide_banner -loglevel error -threads 1 -i "$SRC" -c:v libx264 -crf "$CRF" -preset medium -threads 1 -pix_fmt yuv420p -movflags +faststart -an "$OUT/${S}_$VIEW.mp4" \
    && echo "$S: $(( $(stat -c %s "$OUT/${S}_$VIEW.mp4") / 1024 )) kB"
done
