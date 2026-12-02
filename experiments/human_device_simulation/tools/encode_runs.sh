#!/bin/bash
# encode_runs.sh <run_id> ...: encode the rendered frames of each run into mp4s (login node, ffmpeg).
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation || exit 1
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=2
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
for RUN in "$@"; do
  echo "== $RUN"; $PY -m device_video render --run "$RUN" --profile preview --encode-only 2>&1 | tail -3
done
