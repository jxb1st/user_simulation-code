#!/bin/bash
# Stage A follow-up: does EEVEE Next use the H200 headless? Try forced NVIDIA EGL vendor and the Vulkan backend.
#SBATCH --job-name=human_device_simulation_eevee_backend
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=debug
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=00:30:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
OUT=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/preflight
mkdir -p "$OUT"
echo "node=$(hostname) job=$SLURM_JOB_ID"; nvidia-smi -L
echo "vulkan icds:"; ls /usr/share/vulkan/icd.d/ 2>&1
echo "egl vendors:"; ls /usr/share/glvnd/egl_vendor.d/ 2>&1

run() {  # name  extra-blender-args...   (env vars set by caller)
  local name=$1; shift
  echo "=== $name ==="
  $BLENDER --background --disable-autoexec --python-exit-code 1 "$@" --python blender/preflight_render.py -- \
    --out-dir "$OUT/$name" --engine BLENDER_EEVEE_NEXT --device GPU --frames 5 --width 960 --height 540 --samples 16 \
    > "$OUT/$name.log" 2>&1
  echo "$?" > "$OUT/$name.exit"
  echo "exit=$(cat "$OUT/$name.exit")"
  python3 -c "import json,sys; d=json.load(open('$OUT/$name/render_report.json')); print('renderer:', d['gpu_renderer'], 'spf:', d['seconds_per_frame_mean'])" 2>/dev/null || tail -3 "$OUT/$name.log"
}
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
run eevee_egl_nvidia
export EGL_PLATFORM=device
run eevee_egl_nvidia_device
unset __EGL_VENDOR_LIBRARY_FILENAMES EGL_PLATFORM
run eevee_vulkan --gpu-backend vulkan
echo EEVEE_BACKEND_DONE
