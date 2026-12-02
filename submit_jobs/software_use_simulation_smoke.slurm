#!/bin/bash
#SBATCH --job-name=software_use_simulation_smoke
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
# Smoke of the Blender server (software_use_simulation Task 5): Xvfb + Blender GUI + swsim client; one program's sentences step by step.
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/software_use_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PROGRAM=${PROGRAM:-blender_donut_materials}
OUT=outputs/software_use_simulation/smoke_${PROGRAM}_$SLURM_JOB_ID
echo "node $(hostname -s) program $PROGRAM out $OUT"
$PY -m swsim smoke --program $PROGRAM --out $OUT --port $((5000 + SLURM_JOB_ID % 1000)) ${FIRST:+--first $FIRST}
echo "exit $?"; echo "--- server.log"; tail -40 $OUT/server.log; echo "--- blender.log tail"; tail -20 $OUT/blender.log; ls $OUT/frames | wc -l
