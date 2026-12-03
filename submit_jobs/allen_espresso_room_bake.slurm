#!/bin/bash
# Bake the allen_espresso_room programs (20 manual tasks manual_*.yaml + 15 re-enacted real videos real_*.yaml, 35 array tasks) on MIG instances, one program per
# array task (compile → bake targets → proxies → MuJoCo → bake run → record; CPU work, ≈ 1–3 min each). Submit from the repo root:
#   sbatch submit_jobs/allen_espresso_room_bake.slurm                                   # all 21
#   sbatch --array=0-1 --export=ALL,PROGRAMS="espresso_ee backflush" submit_jobs/allen_espresso_room_bake.slurm   # a subset
#SBATCH --job-name=allen_espresso_room_bake
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --array=0-34
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
if [ -n "${PROGRAMS:-}" ]; then                                      # PROGRAMS="espresso_ee backflush": only these slugs (array 0-(n-1))
  read -r -a SLUGS <<< "$PROGRAMS"; LIST=(); for S in "${SLUGS[@]}"; do LIST+=("experiments/allen_espresso_room/config/programs/$S.yaml"); done
else
  mapfile -t LIST < <(ls experiments/allen_espresso_room/config/programs/*.yaml | sort)
fi
P=$PWD/${LIST[$SLURM_ARRAY_TASK_ID]}                      # absolute: the CLI resolves a relative path against the simulator's corpus folder after the cd
cd experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID program=$P"
$PY -m device_video semantic run --program "$P" --force
code=$?
echo "BAKE_DONE program=$P exit=$code"
exit $code
