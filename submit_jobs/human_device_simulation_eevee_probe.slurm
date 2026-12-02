#!/bin/bash
# Diagnose EEVEE headless behaviour on a specific node: env, visible devices, EEVEE 3 frames under a timeout, Cycles 2 frames.
# Submit with: sbatch --nodelist=<node> submit_jobs/human_device_simulation_eevee_probe.slurm
#SBATCH --job-name=human_device_simulation_eevee_probe
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=debug
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:15:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
OUT=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/preflight/eevee_probe_$(hostname)
mkdir -p "$OUT"
echo "node=$(hostname) job=$SLURM_JOB_ID CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
nvidia-smi -L; nvidia-smi --query-gpu=index,name,pci.bus_id,utilization.gpu,memory.used --format=csv
ls -la /dev/nvidia* 2>&1 | head -12
eval "$($PY -m device_video env)"
echo "EGL env: $__EGL_VENDOR_LIBRARY_FILENAMES"
run() {  # name timeout engine extra...
  local name=$1 to=$2 engine=$3; shift 3
  echo "=== $name ($engine, timeout ${to}s) ==="
  timeout "$to" $BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/preflight_render.py -- \
    --out-dir "$OUT/$name" --engine "$engine" --device GPU --frames 3 --width 640 --height 360 --samples 8 "$@" > "$OUT/$name.log" 2>&1
  echo "exit=$?"; grep -E 'GL renderer|preflight_render\] frame|Error|rror' "$OUT/$name.log" | head -5
}
run eevee_default 180 BLENDER_EEVEE_NEXT
( export EGL_PLATFORM=device; run eevee_platform_device 180 BLENDER_EEVEE_NEXT )
( unset __EGL_VENDOR_LIBRARY_FILENAMES; run eevee_mesa_software 240 BLENDER_EEVEE_NEXT --allow-software-gl )
run cycles_optix 300 CYCLES
echo PROBE_DONE
