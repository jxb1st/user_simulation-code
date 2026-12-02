#!/bin/bash
# Render one baked run: array over (camera × frame chunk), Cycles OptiX on one H200 per task.
# Submit from the repo root, e.g. 4 chunks per camera (12 tasks):
#   sbatch --array=0-11 --export=ALL,RUN_ID=microwave_use_seed37,PROFILE=preview,N_CHUNKS=4 submit_jobs/human_device_simulation_render.slurm
# Task index → camera = idx / N_CHUNKS (VIEWS, default "external ego detail"), chunk = idx % N_CHUNKS (contiguous frame range).
# Then encode: cd experiments/human_device_simulation && $PY -m device_video render --run $RUN_ID --profile $PROFILE --encode-only
#SBATCH --job-name=human_device_simulation_render
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=normal
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --array=0-2
#SBATCH --output=slurm_logs/%x-%A_%a.out
#SBATCH --error=slurm_logs/%x-%A_%a.err
set -uo pipefail
mkdir -p slurm_logs
: "${RUN_ID:?set RUN_ID via --export}"
: "${PROFILE:?set PROFILE via --export}"
N_CHUNKS=${N_CHUNKS:-1}
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
read -r -a VIEW_LIST <<< "${VIEWS:-external ego detail}"
VIEW=${VIEW_LIST[$((SLURM_ARRAY_TASK_ID / N_CHUNKS))]}
CHUNK=$((SLURM_ARRAY_TASK_ID % N_CHUNKS))
N_FRAMES=$($PY -c "import json; print(json.load(open('../../outputs/human_device_simulation/runs/$RUN_ID/manifest.json'))['timing']['n_frames'])")
F0=$(( CHUNK * N_FRAMES / N_CHUNKS ))
F1=$(( (CHUNK + 1) * N_FRAMES / N_CHUNKS - 1 ))
echo "node=$(hostname) job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID run=$RUN_ID profile=$PROFILE view=$VIEW frames=$F0-$F1 (of $N_FRAMES)"
nvidia-smi -L
eval "$($PY -m device_video env)"
PROFILE_JSON=../../outputs/human_device_simulation/runs/$RUN_ID/render_profile_$PROFILE.json
$PY -c "from device_video.render import load_profile; import json; print(json.dumps(load_profile('$PROFILE')))" > "$PROFILE_JSON.$SLURM_ARRAY_TASK_ID" && mv -f "$PROFILE_JSON.$SLURM_ARRAY_TASK_ID" "$PROFILE_JSON"
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/render_run.py -- \
  --run-dir ../../outputs/human_device_simulation/runs/$RUN_ID --view $VIEW --profile-json "$PROFILE_JSON" --device GPU \
  --frame-start $F0 --frame-end $F1 --resume > ../../outputs/human_device_simulation/runs/$RUN_ID/render_${PROFILE}_${VIEW}_chunk${CHUNK}.log 2>&1
code=$?
tail -2 ../../outputs/human_device_simulation/runs/$RUN_ID/render_${PROFILE}_${VIEW}_chunk${CHUNK}.log
echo "RENDER_DONE view=$VIEW chunk=$CHUNK exit=$code"
exit $code
