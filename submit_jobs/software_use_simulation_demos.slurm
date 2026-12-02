#!/bin/bash
#SBATCH --job-name=software_use_simulation_demos
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:55:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
# The four task programs end to end with the fake agents (software_use_simulation Tasks 6/7): record, states, frames, demo.mp4 each.
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/software_use_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
OUT=${OUT:-outputs/software_use_simulation/demos}
echo "node $(hostname -s) out $OUT programs ${PROGRAMS:-all}"
$PY -m swsim demos --out $OUT --port $((5000 + SLURM_JOB_ID % 1000)) ${PROGRAMS:+--programs $PROGRAMS}
echo "exit $?"; echo "--- server.log tail"; tail -30 $OUT/server.log
