#!/bin/bash
# Stage A preflight on a GPU node: doctor, EEVEE on the H200 (NVIDIA EGL vendor from config), one deliberately
# software-GL EEVEE run for comparison, Cycles OptiX, encode checks, MuJoCo contact trace.
# Submit from the repository root: sbatch submit_jobs/human_device_simulation_preflight.slurm
#SBATCH --job-name=human_device_simulation_preflight
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=debug
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=00:50:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
OUT=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/preflight
mkdir -p "$OUT"
rc=0
echo "node=$(hostname) job=$SLURM_JOB_ID"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

# Blender environment from config/project.yaml (tools.blender_env); recorded and required by every render.
eval "$($PY -m device_video env)" || { echo "device_video env failed"; exit 1; }
echo "blender env: __EGL_VENDOR_LIBRARY_FILENAMES=${__EGL_VENDOR_LIBRARY_FILENAMES:-<unset>}"
$PY -m device_video doctor --out "$OUT/preflight_compute_node.json" || rc=1

render() {  # name engine device frames samples [extra args...]
  local name=$1 engine=$2 device=$3 frames=$4 samples=$5; shift 5
  echo "=== render $name ==="
  $BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/preflight_render.py -- \
    --out-dir "$OUT/$name" --engine "$engine" --device "$device" --frames "$frames" \
    --width 960 --height 540 --samples "$samples" "$@" > "$OUT/$name.log" 2>&1
  local code=$?
  echo "$code" > "$OUT/$name.exit"
  echo "exit=$code"; tail -2 "$OUT/$name.log"
  [ "$code" = "0" ] || rc=1
}
render eevee_gpu  BLENDER_EEVEE_NEXT GPU 60 16
render cycles_gpu CYCLES            GPU 10 64
# Comparison run without the NVIDIA EGL vendor: expected to land on llvmpipe; allowed explicitly and labelled.
( unset __EGL_VENDOR_LIBRARY_FILENAMES; render eevee_software_gl BLENDER_EEVEE_NEXT GPU 10 16 --allow-software-gl )

for name in eevee_gpu cycles_gpu eevee_software_gl; do
  if [ "$(cat "$OUT/$name.exit")" = "0" ]; then
    $PY -m device_video preflight video --frames-dir "$OUT/$name/frames" --out "$OUT/$name/preview.mp4" --fps 30
    code=$?; echo "$code" > "$OUT/${name}_video.exit"; [ "$code" = "0" ] || rc=1
  fi
done
$PY -m device_video preflight physics --out-dir "$OUT/physics"
code=$?; echo "$code" > "$OUT/physics.exit"; [ "$code" = "0" ] || rc=1
echo "PREFLIGHT_DONE rc=$rc"
exit $rc
