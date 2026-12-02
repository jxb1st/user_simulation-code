#!/bin/bash
#SBATCH --job-name=software_use_simulation_episode_debug
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:40:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
# One closed-loop episode with the real agents on the real server (debug QoS), for a look before the array.
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/software_use_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
CASE=${CASE:-materials_v1}; PERSONA=${PERSONA:-classic_novice}; OUT=${OUT:-outputs/software_use_simulation/episodes_debug}
echo "node $(hostname -s) case $CASE persona $PERSONA out $OUT"
$PY -m swsim episode --case $CASE --persona $PERSONA --out $OUT --port $((5000 + SLURM_JOB_ID % 1000)) ${EXTRA:-}
echo "exit $?"
