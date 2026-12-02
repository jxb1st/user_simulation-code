#!/bin/bash
# Bake the 21 re-enacted real videos (experiments/coffee_manual_coverage/config/programs/real_*.yaml) on MIG instances, one program per
# array task (compile → bake targets → proxies → MuJoCo → bake run → record; CPU work, ≈ 1–3 min each). Submit from the repo root:
#   sbatch submit_jobs/coffee_manual_coverage_bake.slurm
#SBATCH --job-name=coffee_manual_coverage_bake
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --array=0-20
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
mapfile -t LIST < <(ls experiments/coffee_manual_coverage/config/programs/real_*.yaml | sort)
P=${LIST[$SLURM_ARRAY_TASK_ID]}
cd experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID program=$P"
$PY -m device_video semantic run --program "$P" --force
code=$?
echo "BAKE_DONE program=$P exit=$code"
exit $code
