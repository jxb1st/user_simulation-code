#!/bin/bash
# One closed-loop episode per array task on a MIG instance: EPISODES="case:persona:seed …" via --export. Resumable (--resume).
# Submit from the repo root, e.g.:
#   sbatch --array=0-2 --export=ALL,EPISODES="latte_v1:baseline:37 latte_v1:classic_novice:37 latte_v1:classic_expert:37",DEVICE=GPU submit_jobs/coffee_user_simulation_rollout.slurm
#SBATCH --job-name=coffee_user_simulation_rollout
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=${SLURM_ARRAY_TASK_ID:-0} cpus=$SLURM_CPUS_PER_TASK gpus=${SLURM_GPUS_ON_NODE:-?}"
: "${EPISODES:?set EPISODES via --export (space-separated case:persona:seed)}"
read -r -a LIST <<< "$EPISODES"
E=${LIST[${SLURM_ARRAY_TASK_ID:-0}]}
IFS=: read -r CASE PERSONA SEED <<< "$E"
DEVICE=${DEVICE:-GPU}
echo "episode case=$CASE persona=$PERSONA seed=$SEED device=$DEVICE"
$PY -m userloop run --case "$CASE" --persona "$PERSONA" --seed "$SEED" --device "$DEVICE" --latency fixed --resume
code=$?
echo "ROLLOUT_DONE case=$CASE persona=$PERSONA seed=$SEED exit=$code"
exit $code
