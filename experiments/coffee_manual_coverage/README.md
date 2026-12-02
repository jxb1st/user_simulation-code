# coffee_manual_coverage

**What:** Does the coffee-station simulation of `human_device_simulation` cover what a real espresso machine's users actually do?
The checklist is the Breville Barista Express (BES870) instruction book and a set of real how-to videos of that machine (Breville's
own tutorials plus third-party drink recipes). Every video is split into its physical steps; every step and every manual task is
mapped to the simulation's action space (primitives, aliases, procedures, props, device states) and marked covered / covered by a
different mechanism / not covered. The gaps are then closed in the simulator (new actions, props, device states) and each real video
is re-enacted as a simulated program and rendered, so the page shows the real video next to the simulated one with the steps aligned.

**When:** started 2026-12-01, completed 2026-12-02 (steps 1–3). Page: https://jxb1st.github.io/coffee_manual_coverage/ (repository `jxb1st/coffee_manual_coverage`, built by `page/build_site.py`).

**Status:** completed 2026-12-02 — step 1 (the audit) done 2026-12-01: 21 videos / 318 steps, 79 % covered or covered by a different mechanism; 48 manual tasks, 74 %; 14 kinds of gap. Step 2 (closing the gaps in `human_device_simulation`, six batches, design `claude_tasks/coffee_manual_coverage/plans/2026-12-01-gap-closing-design.md`) done the same day: 99 % of the steps and 98 % of the tasks (`results/coffee_manual_coverage/tables/coverage.md`); the simulator has 25 primitives and its 40 corpus tasks still pass. Step 3a done: every video re-enacted as a program and run on the CPU (21/21 run to the end, 371/371 sentences accepted; `results/coffee_manual_coverage/tables/reenact.md`, shown under each step on the page). Step 3b done (2026-12-02): the first bake found seven executor and wording faults (the hopper lid's 14 cm return lift, the date ring's twist unknown to the executor, two right-hand twists past the wrist's reach, places on moved props, "filter holder" meaning the portafilter, three glass placements out of reach), all fixed on the CPU; bakes 552347/552471/552792, render 552793 (external view, 10 fps, 23 GPU hours). The page shows each real video beside its simulation with the steps aligned in time (tools/encode_reenact.sh writes the page videos).

## Contents

```text
config/videos.yaml         the real videos (YouTube ids, channel, group); the page embeds them, never re-hosts them
config/manual_tasks.yaml   every task of the manual with its steps and indicators (the checklist)
coverage/steps.py          Gemini watches each video from its URL and returns the step list → outputs/coffee_manual_coverage/steps/<id>.json
coverage/mapping.yaml      each real step and manual task → our action space (status + our sentence or the gap id), by hand
coverage/report.py         validates the mapping and writes results/coffee_manual_coverage/tables/coverage.md
coverage/reenact.py        build: mapping + config/reenact.yaml → config/programs/real_<slug>.yaml (one program per video, actions tagged with the
                           video's step number); run: every program through the simulator's session on the CPU → outputs/coffee_manual_coverage/reenact/,
                           results/coffee_manual_coverage/tables/reenact.md
config/reenact.yaml        per video: start state, bridging sentences (prepend / insert after a step), steps not executed
page/                      build_site.py + content.yaml + wide.css → page/coffee_manual_coverage/ (the site: tables, the manual's tasks, the videos embedded beside their step lists)
```

## Environment

Python env of `human_device_simulation` (`google-genai` for the video step lists; key read from `~/.config/gemini/api_key`).
Step lists are extracted on the login node (network + JSON only); every bake and render runs as a Slurm job.

## Commands

```bash
cd experiments/coffee_manual_coverage
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
OPENBLAS_NUM_THREADS=2 taskset -c 2-3 nice -n 10 $PY -m coverage.steps          # step lists (skips videos that have one)
OPENBLAS_NUM_THREADS=2 taskset -c 2-3 nice -n 10 $PY -m coverage.report         # the coverage tables
PYTHONPATH=../human_device_simulation OPENBLAS_NUM_THREADS=2 taskset -c 2-3 nice -n 10 $PY -m coverage.reenact build   # the 21 programs
PYTHONPATH=../human_device_simulation OPENBLAS_NUM_THREADS=2 taskset -c 2-3 nice -n 10 $PY -m coverage.reenact run     # run them on the CPU
sbatch submit_jobs/coffee_manual_coverage_bake.slurm                                   # from the repo root: bake the 21 (MIG array)
sbatch --dependency=afterok:<bake job id> submit_jobs/coffee_manual_coverage_render.slurm   # render the external view at 10 fps (H200 array)
$PY experiments/coffee_manual_coverage/page/build_site.py                      # the site (from the project root)
python .claude/skills/publish-panel/check_page.py --panel page/interactive_model_panel --exp page/coffee_manual_coverage --redesigned
```

## Source material

- Manual: Breville the Barista Express BES870 Instruction Book, US/CM edition (2021), https://assets.breville.com/BES870/BES870_USCM_IB_O21.pdf
- Videos: see `config/videos.yaml` (Breville USA tutorial series for the Barista Express; third-party recipes)
