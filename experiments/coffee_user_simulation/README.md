# coffee_user_simulation

**What:** Interactive Visual Gym's closed loop — a simulated user (Gemini, IVG persona cards, an action queue it revises) carries out a
coffee task on the human_device_simulation engine while an assistant (Gemini) watches rendered frames every two ticks and can change
the outcome only by talking; a harness schedules execution errors (skip tamping, over-steam the milk) with IVG's takeover / release
rules. One task (`coffee_latte`), the three IVG benchmark personas, the assistant's reply delayed two 1.2 s ticks. The episodes are
recorded scorer-ready; no metrics this round. Design: `claude_tasks/coffee_user_simulation/plans/2026-11-16-ivg-closed-loop-design.md`.

**When:** started 2026-11-16; the three episodes and the page 2026-11-17.

**Status:** completed 2026-11-17 (three episodes: classic_novice won in 160 ticks, baseline and classic_expert stopped by the idle rule at 3/4 sub-goals; two-view demo footage rendering as a follow-up), page at
https://jxb1st.github.io/coffee_user_simulation/ (repository `jxb1st/coffee_user_simulation`, built by `page/build_site.py`).

## Contents

```text
userloop/            the package (imports device_video from ../human_device_simulation)
  constants.py       TICK_S 1.2 · POLL 2 · WINDOW 8 · LATENCY 2 ticks · caps; models
  prompts/           IVG CookSim's texts with the coffee bar's nouns (sources: plans/ivg_cooksim_prompts.md)
  cases.py           load_case (program + event schedule + Tref) · load_personas (IVG cards rendered)
  gemini.py          GeminiText (user) · GeminiVision (assistant) · parse_json_reply
  frames.py          tick ↔ frame · the 1042×318 side-by-side composite
  engine.py          CoffeeEngine: issue / idle / prefix bake / per-tick frames (Session + run_main + render_frames)
  user_agent.py      the simulated user: IVG system prompt per turn, reply contract, apply_plan_update
  events.py          EventSpec · Scheduler (plan-position floors) · Takeover (injection, arming, release, restore)
  assistant_agent.py the assistant under test: system prompt, per-call message, 8 frames, reply
  rollout.py         Episode: the tick loop, record.json, states.jsonl, status.txt, checkpoint + resume
  dryrun.py          FakeRunner / FakeRenderer (CLI --dry-run and tests)
  cli.py             python -m userloop run | tref | smoke-render | present
config/cases.yaml    latte_v1: coffee_latte + 2 scheduled errors (omit_subgoal: skip tamping; mis_prep: thick foam)
config/personas.yaml the statement bank and the three personas
figures/             pipeline figures (build_figures.py → fig1…fig6 SVG, figures.md/json; experiment-pipeline-figures skill)
page/                the experiment page: content.yaml (prose) + build_site.py → ../../page/coffee_user_simulation/; player.{html,css,js}
                     (the Action space block reads the device simulation's action-space record, config/primitive_clips.yaml and its published prim_* clips)
tests/               pytest, CPU only (fakes for Gemini, the bake runner and the renderer)
../../submit_jobs/coffee_user_simulation_{smoke,rollout,demo_render}.slurm
```

## Commands

```bash
# reference time of a case (CPU)
$PY -m userloop tref --case latte_v1
# prompt check with real Gemini, fake bake / render, 6 ticks (login node)
$PY -m userloop run --case latte_v1 --persona baseline --dry-run 6
# smoke test of the loop render on a MIG instance (debug QoS), then the episodes (one per array task), then the demo footage
sbatch submit_jobs/coffee_user_simulation_smoke.slurm
sbatch --array=0-2 --export=ALL,EPISODES="latte_v1:baseline:37 latte_v1:classic_novice:37 latte_v1:classic_expert:37",DEVICE=GPU submit_jobs/coffee_user_simulation_rollout.slurm
sbatch --export=ALL,RUN_ID=latte_v1-baseline-s37_final_seed37 submit_jobs/coffee_user_simulation_demo_render.slurm
# presentation cut of an episode (per-tick JPEGs, or the demo footage when it exists) → results/coffee_user_simulation/<episode>/
$PY -m userloop present --episode outputs/coffee_user_simulation/latte_v1-baseline-s37 --footage auto
# the page (figures first: cd figures && $PY build_figures.py); --media also rebuilds the demo copy and the clips
$PY experiments/coffee_user_simulation/page/build_site.py --media && python3 tmp/add_manifest_entry.py
```

## Tests

```bash
cd /gpfs/projects/embodied3d/jianxu/interactive_model
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
PYTHONPATH=experiments/human_device_simulation:experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=2 taskset -c 2-3 $PY -m pytest experiments/coffee_user_simulation/tests -q -p no:cacheprovider
```
