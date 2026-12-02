#!/bin/bash
# Demo footage of one episode's final bake at 15 fps (every 2nd frame of the 30 fps bake), both views, encoded for the presentation
# cut. Resumable (frames on disk are kept). Submit from the repo root:
#   sbatch --export=ALL,RUN_ID=<episode>_final_seed37 submit_jobs/coffee_user_simulation_demo_render15.slurm
#SBATCH --job-name=coffee_user_simulation_demo_render15
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID cpus=$SLURM_CPUS_PER_TASK gpus=${SLURM_GPUS_ON_NODE:-?}"
: "${RUN_ID:?set RUN_ID via --export, the episode final run id}"
cd experiments/human_device_simulation
$PY -u -m userloop.demo_render --run "$RUN_ID" --step 2 --views external,ego --device GPU
code=$?
echo "DEMO_RENDER15_DONE run=$RUN_ID exit=$code"
exit $code
