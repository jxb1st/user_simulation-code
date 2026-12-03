#!/bin/bash
# Submit the bake array for the six realism programs (or, with slugs, only those), then the first-person render array that waits for
# the bakes to succeed.   bash experiments/coffee_sim_realism/tools_submit_realism.sh [slug ...]
cd /gpfs/projects/embodied3d/jianxu/interactive_model || exit 1
mkdir -p slurm_logs
if [ $# -gt 0 ]; then
  BAKE=$(sbatch --parsable --array=0-$(($# - 1)) --export=ALL,PROGRAMS="$*" submit_jobs/coffee_sim_realism_bake.slurm) || exit 1
  echo "bake   job $BAKE  ($# MIG tasks: $*)"
else
  BAKE=$(sbatch --parsable submit_jobs/coffee_sim_realism_bake.slurm) || exit 1
  echo "bake   job $BAKE  (6 MIG tasks)"
fi
RENDER=$(sbatch --parsable --dependency=afterok:$BAKE --export=ALL,VIEWS=ego submit_jobs/coffee_sim_realism_render.slurm) || exit 1
echo "render job $RENDER (6 H200 tasks, first-person view, starts when every bake succeeded)"
