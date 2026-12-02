#!/bin/bash
# The presentation footage of one episode: its final bake rendered at the demo profile (960x540, 32 spp, 15 fps) for the two demo views
# on a full H200, then encoded. Submit from the repo root: sbatch --export=ALL,RUN_ID=latte_v1-baseline-s37_final_seed37 submit_jobs/coffee_user_simulation_demo_render.slurm
#SBATCH --job-name=coffee_user_simulation_demo_render
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=03:00:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=${SLURM_ARRAY_TASK_ID:-0} cpus=$SLURM_CPUS_PER_TASK gpus=${SLURM_GPUS_ON_NODE:-?}"
: "${RUN_ID:?set RUN_ID via --export, the episode final run id}"
cd experiments/human_device_simulation
$PY -m device_video render --run "$RUN_ID" --profile demo --views external,ego --local --resume
code=$?
echo "DEMO_RENDER_DONE run=$RUN_ID exit=$code"
exit $code
