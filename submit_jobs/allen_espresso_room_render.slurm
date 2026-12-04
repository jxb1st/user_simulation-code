#!/bin/bash
# Render the allen_espresso_room runs (manual tasks and re-enacted videos): the external view at 10 fps (every 3rd frame of the 30 fps bake, preview quality) through
# coffee_user_simulation's strided renderer (resumable: frames on disk are kept), one run per array task on a full H200 (≈ 3.4 s a frame: 20 min – 7 h each, real_classic_full the longest).
# Submit from the repo root after the bakes: sbatch --dependency=afterok:<bake job id> submit_jobs/allen_espresso_room_render.slurm
#   the first-person view: sbatch --export=ALL,VIEWS=ego submit_jobs/allen_espresso_room_render.slurm
#SBATCH --job-name=allen_espresso_room_render
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=08:00:00
#SBATCH --array=0-34
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
mapfile -t LIST < <(ls experiments/allen_espresso_room/config/programs/*.yaml | sort)
RUN_ID=$(basename "${LIST[$SLURM_ARRAY_TASK_ID]}" .yaml)_seed37
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID run=$RUN_ID"
cd experiments/human_device_simulation
$PY -u -m userloop.demo_render --run "$RUN_ID" --step 3 --views "${VIEWS:-external}" --device GPU      # VIEWS=ego for the first-person view
code=$?
echo "RENDER_DONE run=$RUN_ID exit=$code"
exit $code
