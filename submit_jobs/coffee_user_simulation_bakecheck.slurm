#!/bin/bash
# Validate the bulk-keyed blender/bake_targets.py on a MIG instance (debug QoS): bake two published sequences under new ids and compare the
# resulting trajectory.npz with the published runs (bake_run evaluates the baked keys, so equal trajectories = equal animation).
# Submit from the repo root: sbatch submit_jobs/coffee_user_simulation_bakecheck.slurm
#SBATCH --job-name=coffee_user_simulation_bakecheck
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
export PYTHONPATH=$PWD/experiments/human_device_simulation:$PWD/experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
echo "node=$(hostname) job=$SLURM_JOB_ID cpus=$SLURM_CPUS_PER_TASK"
for RID in microwave_v2_cook_seed37 coffee_latte_seed37; do
  SEQ=$($PY tmp/bakecheck.py prepare $RID)
  echo "== $RID → $SEQ"
  t0=$(date +%s)
  (cd experiments/human_device_simulation && $PY -u -m device_video run --sequence "$SEQ" --force)
  echo "run exit=$? wall=$(( $(date +%s) - t0 ))s"
  $PY tmp/bakecheck.py compare $RID
done
echo "BAKECHECK_DONE"
