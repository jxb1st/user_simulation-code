# coffee_sim_realism

**What:** make the first-person footage of the coffee station look closer to the real how-to videos without touching the action
space, the device logic's rules or the rollout cost: visual effects keyed from existing state (steam, milk foam, espresso streams
and crema, water and splash), drinks that look different (fill colour by mixture, foam caps per drink), a served ending (the cup
on a serving spot), asset variants (cups, bean roasts), finger curl by grasp radius. Judged on six of coffee_manual_coverage's real
videos: before / after / real per step on the site, plus a vision-model judge's per-step scores.

**When:** started and completed 2026-12-02.

**Status:** completed 2026-12-02 — simulator work (Tasks 1–7; 873 tests), six realism programs baked (557769) and rendered from the first-person camera (557770, 11.8 GPU h), the judge before/after (realism 2.19 → 2.27, same action 28 % → 31 %, same object 47 % → 52 % over 108 steps), site live at https://jxb1st.github.io/coffee_sim_realism/ . Results: results/coffee_sim_realism/, logs claude_tasks/coffee_sim_realism/.
`…/2026-12-02-realism-plan.md`.

## Contents
```
config/videos.yaml          the six videos (slug, youtube id, title, goal) — a subset of coffee_manual_coverage
config/programs/            realism_<slug>.yaml: the re-enactment programs + the served ending (+ variants), their own run ids
coverage/programs.py        build the programs from coffee_manual_coverage's; run them in the session
judge/judge.py              the vision-model judge (Gemini): per real step, the real video at its timestamp vs one simulated frame
page/build_site.py          the site generator (page/coffee_sim_realism/)
```
Before footage: `outputs/coffee_sim_realism/before/<slug>_ego.mp4` (+ `<slug>_semantic.json`), copied from the coverage re-enactments
before any change. Simulator changes live in `experiments/human_device_simulation` (see claude_tasks/coffee_sim_realism/readmelog.md).
