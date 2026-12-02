#!/bin/bash
# Diagnose bake_targets.py timing (debug QoS, MIG): run the OLD script and the NEW bulk-key script directly in Blender on the same
# compiled targets (microwave_v2_cook_bakecheck), stdout streamed to logs, each under a timeout.
#SBATCH --job-name=coffee_user_simulation_bakediag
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
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
eval "$($PY -m device_video env)"
BL=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
RUN=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/microwave_v2_cook_bakecheck_seed37
SCENE=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_microwave_v2
OLD=blender/bake_targets_before_bulk.py   # the per-sample keyframe_insert version (kept for timing comparisons only)
mkdir -p $RUN/diag
for V in ${VARIANTS:-old new}; do
  SCRIPT=$([ $V = old ] && echo $OLD || echo blender/bake_targets.py)
  echo "== $V script: $SCRIPT $(date +%H:%M:%S)"
  t0=$(date +%s)
  BAKE_TARGETS_DEBUG=1 timeout ${BAKE_TIMEOUT:-780} $BL --background --disable-autoexec --python-exit-code 1 --python $SCRIPT -- \
    --scene-blend $SCENE/kitchen_microwave_v2.blend --targets $RUN/targets --rig-json $PWD/config/human_rig.json \
    --controls-json $PWD/config/human_controls.json --scene-json $SCENE/scene.json --out-blend $RUN/diag/scene_targets_$V.blend \
    --proxies $RUN/diag/proxies_$V.npz > $RUN/diag/$V.log 2>&1
  echo "$V exit=$? wall=$(( $(date +%s) - t0 ))s"
  grep -E "bake_targets\]|Error|Traceback" $RUN/diag/$V.log | tail -8
done
echo "BAKEDIAG_DONE"
