#!/bin/bash
# Check frames of baked runs on MIG instances (tools/check_frames.py: CPU Cycles through a copy of the run's blend, ~2 min a frame on 2 CPUs):
# one array task per spec "run_id=step:view:frac[,step:view:frac…]". Submit from the repo root, e.g. one frame per primitive clip:
#   sbatch --array=0-16 --export=ALL,SPECS="prim_grind_seed37=a04_grind_2:detail:0.75 prim_tap_seed37=a02_tap_jug:detail:0.91 …" submit_jobs/human_device_simulation_check_frames.slurm
# Frames land in outputs/human_device_simulation/checks/chk_<run>/run/frames/preview/<view>/frame_<n>.png.
# A spec with several frames carries commas, which `--export=ALL,SPECS=…` splits on: set SPECS (and HD_CHECK_DIR / CHECK_ARGS) in the
# environment and submit with `--export=ALL`.
# CHECK_ARGS="--lens-mm 28" passes options through to check_frames.py (HD_CHECK_DIR is passed through too: one folder per lens).
#SBATCH --job-name=human_device_simulation_check
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:40:00
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
: "${SPECS:?set SPECS via --export (space-separated run_id=step:view:frac[,…])}"
read -r -a LIST <<< "$SPECS"
S=${LIST[$SLURM_ARRAY_TASK_ID]}
RUN=${S%%=*}; FRAMES=${S#*=}
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID run=$RUN frames=$FRAMES cpus=$SLURM_CPUS_PER_TASK"
$PY tools/check_frames.py "$RUN" ${CHECK_ARGS:-} ${FRAMES//,/ }
code=$?
echo "CHECK_DONE run=$RUN exit=$code"
exit $code
