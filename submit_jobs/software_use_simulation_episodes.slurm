#!/bin/bash
#SBATCH --job-name=software_use_simulation_episodes
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=normal
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:40:00
#SBATCH --array=0-11
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
# The closed loop (software_use_simulation step 2): one array task = one case × persona; Gemini user + Gemini assistant on the
# Blender server. The Gemini key is read from ~/.config/gemini/api_key by the client and never printed.
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/software_use_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
OUT=${OUT:-outputs/software_use_simulation/episodes}
echo "node $(hostname -s) array $SLURM_ARRAY_TASK_ID out $OUT"
$PY -m swsim episodes --index $SLURM_ARRAY_TASK_ID --out $OUT --port $((5000 + (SLURM_JOB_ID + SLURM_ARRAY_TASK_ID) % 1000)) ${EXTRA:-}
echo "exit $?"
