# coffee_manual_coverage

**What:** Does the coffee-station simulation of `human_device_simulation` cover what a real espresso machine's users actually do?
The checklist is the Breville Barista Express (BES870) instruction book and a set of real how-to videos of that machine (Breville's
own tutorials plus third-party drink recipes). Every video is split into its physical steps; every step and every manual task is
mapped to the simulation's action space (primitives, aliases, procedures, props, device states) and marked covered / covered by a
different mechanism / not covered. The gaps are then closed in the simulator (new actions, props, device states) and each real video
is re-enacted as a simulated program and rendered, so the page shows the real video next to the simulated one with the steps aligned.

**When:** started 2026-12-01. Page: https://jxb1st.github.io/coffee_manual_coverage/ (repository `jxb1st/coffee_manual_coverage`, built by `page/build_site.py`).

**Status:** in progress — step 1 (the audit) done 2026-12-01: 21 videos / 318 steps, 79 % covered or covered by a different mechanism; 48 manual tasks, 74 %; 14 kinds of gap. Step 2 (closing the gaps in `human_device_simulation`, six batches, design `claude_tasks/coffee_manual_coverage/plans/2026-12-01-gap-closing-design.md`) done the same day: 99 % of the steps and 98 % of the tasks (`results/coffee_manual_coverage/tables/coverage.md`); the simulator has 25 primitives and its 40 corpus tasks still pass. Step 3 (re-enacting the videos as programs, baking, rendering, the side-by-side page) to follow.

## Contents

```text
config/videos.yaml         the real videos (YouTube ids, channel, group); the page embeds them, never re-hosts them
config/manual_tasks.yaml   every task of the manual with its steps and indicators (the checklist)
coverage/steps.py          Gemini watches each video from its URL and returns the step list → outputs/coffee_manual_coverage/steps/<id>.json
coverage/mapping.yaml      each real step and manual task → our action space (status + our sentence or the gap id), by hand
coverage/report.py         validates the mapping and writes results/coffee_manual_coverage/tables/coverage.md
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
$PY experiments/coffee_manual_coverage/page/build_site.py                      # the site (from the project root)
python .claude/skills/publish-panel/check_page.py --panel page/interactive_model_panel --exp page/coffee_manual_coverage --redesigned
```

## Source material

- Manual: Breville the Barista Express BES870 Instruction Book, US/CM edition (2021), https://assets.breville.com/BES870/BES870_USCM_IB_O21.pdf
- Videos: see `config/videos.yaml` (Breville USA tutorial series for the Barista Express; third-party recipes)
