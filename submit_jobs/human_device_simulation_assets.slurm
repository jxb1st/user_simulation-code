#!/bin/bash
# Rebuild the coffee station's assets after a change to the props or the device (coffee_manual_coverage, 2026-12-01): the props blend +
# measured JSON (blender/build_props.py), the coffee machine blend + measured JSON + config/devices/coffee_machine.yaml (the adapter), then
# the production scene (python -m device_video build --scene coffee_machine). Blender work: a debug-QoS MIG job, a few minutes.
# Submit from the repo root: sbatch submit_jobs/human_device_simulation_assets.slurm
#SBATCH --job-name=human_device_simulation_assets
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
PROC=/gpfs/scrubbed/jxb1st/human_device/assets/processed
echo "node=$(hostname) job=$SLURM_JOB_ID"
eval "$($PY -m device_video env)" || { echo "device_video env failed"; exit 1; }
set -e
echo "=== props"
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/build_props.py -- --out-blend $PROC/props/props.blend --measured $PROC/props/props.measured.json
echo "=== coffee machine"
$PY -m device_video.coffee_machine textures --out $PROC/coffee_machine/textures
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/build_coffee_machine.py -- --textures $PROC/coffee_machine/textures --out-blend $PROC/coffee_machine/coffee_machine.blend --measured $PROC/coffee_machine/coffee_machine.measured.json
$PY -m device_video.coffee_machine yaml --measured $PROC/coffee_machine/coffee_machine.measured.json --out config/devices/coffee_machine.yaml
echo "=== scene"
$PY -m device_video build --scene coffee_machine
echo "ASSETS_DONE"
