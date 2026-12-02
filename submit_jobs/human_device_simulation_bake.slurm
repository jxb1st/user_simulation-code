#!/bin/bash
# Bake task programs (compile → bake targets → proxies → MuJoCo → bake run → records; CPU work) on cheap MIG instances, one program per array task (the MIG QoS caps CPUs at 2 per GPU).
# Submit from the repo root:
#   sbatch --array=0-7 --export=ALL,PROGRAMS="printer_use range_boil ..." submit_jobs/human_device_simulation_bake.slurm
#SBATCH --job-name=human_device_simulation_bake
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=01:30:00
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
: "${PROGRAMS:?set PROGRAMS via --export (space-separated program ids)}"
read -r -a LIST <<< "$PROGRAMS"
P=${LIST[$SLURM_ARRAY_TASK_ID]}
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID program=$P cpus=$SLURM_CPUS_PER_TASK"
$PY -m device_video semantic run --program "$P" --force
code=$?
echo "BAKE_DONE program=$P exit=$code"
exit $code
