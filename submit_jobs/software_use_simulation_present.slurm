#!/bin/bash
#SBATCH --job-name=software_use_simulation_present
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=00:40:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
# The presentation cut of every closed-loop episode (captions, tick counter, event markers, end card): CPU-only ffmpeg work, run on a
# MIG slice rather than the login node. Resumable: an episode whose cut is newer than its record is kept (FORCE=1 re-cuts all).
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/software_use_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
EPISODES=${EPISODES:-outputs/software_use_simulation/episodes}; OUT=${OUT:-results/software_use_simulation/episodes}
echo "node $(hostname -s) episodes $EPISODES out $OUT"
$PY -m swsim present --episodes $EPISODES --out $OUT ${FORCE:+--force}
echo "exit $?"
