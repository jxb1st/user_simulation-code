# allen_espresso_room

**What:** The Allen School's espresso room as a user-simulation scene: its machine, a La Marzocco Linea Classic S 1-group EE
(semi-automatic, plumbed-in, separate grinder), built as a sixth device of `human_device_simulation`; every user task of the machine's
official manual re-created as a simulated program; and real how-to videos of the Linea Classic placed beside their simulated
re-enactments with the steps aligned in time (the protocol of `coffee_manual_coverage`).

**When:** started 2026-12-03, completed 2026-12-04.

**Status:** completed — the station (machine + grinder) built as device `linea_classic` of the simulator, its logic, family table and
procedures, the `espresso_room` scene (layout v4c after three rounds of CPU check frames; a common-sense layout until the room's photos
arrive); 20 manual tasks as programs and 15 real videos (Gemini step lists, 354 steps, mapped by hand) re-enacted as 15 programs, every
sentence accepted; all 35 programs baked (MIG) and rendered from the first-person and front cameras (H200, 93 GPU-h ≈ $84); the page
published at https://jxb1st.github.io/allen_espresso_room/ (repository `jxb1st/allen_espresso_room`, card on the panel).

## Contents

```text
config/videos.yaml            the 15 real videos (YouTube ids, channel, group, model); the page embeds them, never re-hosts them
config/manual_tasks.yaml      every user task of the Linea Classic S manual with its steps and indicators (20 tasks + 3 not modelled)
config/reenact.yaml           GENERATED: per video the start state, prepend / insert sentences (from coverage/mapping_data.py)
config/programs/              manual_<task>.yaml (20, from coverage/manual_programs.py) and real_<slug>.yaml (15, from coverage/reenact.py)
coverage/mapping_data.py      the hand-written mapping of all 354 real steps → our sentences (+ the manual tasks' status); writes mapping.yaml + reenact.yaml
coverage/mapping.yaml         GENERATED from mapping_data.py (covered / mechanism / gap / out per step)
coverage/steps.py             Gemini watches each video from its URL → outputs/allen_espresso_room/steps/<id>.json
coverage/manual_programs.py   build: the manual programs; run: every program through the simulator's session on the CPU → results/.../tables/manual.md
coverage/reenact.py           build: the real_* programs; run: through the session → results/.../tables/reenact.md
coverage/report.py            the coverage tables → results/allen_espresso_room/tables/coverage.md
```

The simulator side (device, logic, families, procedures, scene, props) lives in `experiments/human_device_simulation/` — see
`claude_tasks/allen_espresso_room/readmelog.md` for the file list.

## Environment

Python env of `human_device_simulation` (`google-genai` for the step lists; the key is read from `~/.config/gemini/api_key`). Step lists
and the CPU session runs happen on the login node (pinned, `taskset -c 2-3 nice -n 10`); every bake and render is a Slurm job.

## Commands

```bash
cd experiments/allen_espresso_room
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
$PY -m coverage.steps                       # Gemini step lists (skips videos that have one)
python3 -m coverage.mapping_data            # mapping.yaml + reenact.yaml from the tables
$PY -m coverage.manual_programs build && $PY -m coverage.manual_programs run
$PY -m coverage.reenact build && $PY -m coverage.reenact run
$PY -m coverage.report                      # the coverage tables
# bake (MIG, one program per array task) and render (H200), from the repo root:
sbatch submit_jobs/allen_espresso_room_bake.slurm
sbatch --export=ALL,VIEWS=ego submit_jobs/allen_espresso_room_render.slurm       # then VIEWS=front, VIEWS=external
```
