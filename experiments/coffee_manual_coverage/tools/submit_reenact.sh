#!/bin/bash
# Submit the bake array for the 21 re-enacted videos (or, with slugs, only those), then the render array for all 21 that waits for the
# bakes to succeed.   bash experiments/coffee_manual_coverage/tools/submit_reenact.sh [slug ...]
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
mkdir -p slurm_logs
if [ $# -gt 0 ]; then
  BAKE=$(sbatch --parsable --array=0-$(($# - 1)) --export=ALL,PROGRAMS="$*" submit_jobs/coffee_manual_coverage_bake.slurm) || exit 1
  echo "bake   job $BAKE  ($# MIG tasks: $*)"
else
  BAKE=$(sbatch --parsable submit_jobs/coffee_manual_coverage_bake.slurm) || exit 1
  echo "bake   job $BAKE  (21 MIG tasks)"
fi
RENDER=$(sbatch --parsable --dependency=afterok:$BAKE submit_jobs/coffee_manual_coverage_render.slurm) || exit 1
echo "render job $RENDER (21 H200 tasks, starts when every bake succeeded)"
