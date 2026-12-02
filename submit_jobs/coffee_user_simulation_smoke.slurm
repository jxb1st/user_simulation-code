#!/bin/bash
# Smoke test of the user loop's render path on a MIG instance (debug QoS): 10 loop-profile frames of an existing coffee run on the GPU
# (Cycles OptiX), then on the CPU if the GPU render fails. Submit from the repo root: sbatch submit_jobs/coffee_user_simulation_smoke.slurm
#SBATCH --job-name=coffee_user_simulation_smoke
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:20:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=${SLURM_ARRAY_TASK_ID:-0} cpus=$SLURM_CPUS_PER_TASK gpus=${SLURM_GPUS_ON_NODE:-?}"
RUN=${RUN:-coffee_latte_seed37}
$PY -m userloop smoke-render --run "$RUN" --view ego --frames 10 --device GPU
gpu=$?
echo "SMOKE_GPU exit=$gpu"
if [ "$gpu" != "0" ]; then
  $PY -m userloop smoke-render --run "$RUN" --view ego --frames 10 --device CPU
  echo "SMOKE_CPU exit=$?"
fi
$PY -m userloop smoke-render --run "$RUN" --view external --frames 10 --device $([ "$gpu" = "0" ] && echo GPU || echo CPU)
echo "SMOKE_DONE"
