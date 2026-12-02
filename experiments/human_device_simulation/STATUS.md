# STATUS — human_device_simulation

Spec: `human-device-simulation.md`. Roadmap and plans: `claude_tasks/human_device_simulation/plans/`.
Only work that actually ran is listed as completed. A script that exists but has not run is not a stage.

## Completed

- 2026-10-14 (later) **every device task is a program of action sentences**: `config/programs/<task>.yaml` (14 tasks, same ids as
  before) replaced the hand-authored step lists (`config/sequences/` → `config/sequences_legacy/`, tests only). Executor additions:
  places "into <device>", "under <part>", "beside <device>", "onto <prop>" (`on_object:` scene anchors), footprint occupancy, close
  verbs with particles, dial on/off and keypad clock settings; device logics for the coffee machine, printer and mechanical microwave;
  microwave v2 clock mode as an encoder (hours → Select → minutes). Physics negative control judged in the press window (it was judged
  over the whole run and tripped on the left hand carrying the bowl past the panel). Bakes run as MIG array tasks
  (`submit_jobs/human_device_simulation_bake.slurm`, ≤ 2 min each) instead of the 4-core login node. Result: 14/14 runs baked, 89/89
  sentences succeeded, 26/26 presses activated, 14 117 frames; device pages show a sentence table per task; tab "Actions and grips" →
  "Execution layer". Tests: 187. See claude_tasks/human_device_simulation/resultlog.md (2026-10-14, later).

- 2026-10-14 **Semantic action layer** (user: the action space must be families with grounded arguments, not discrete actions — ACTION_SPACE.md):
  `device_video/semantic/` adds the scene vocabulary, the grounder (spatial / ordinal / relational / history / image references, ties
  reported as ambiguous), the quantity parser (fractions, units, levels, durations, extents), device state machines that derive displays
  and effects from validated events, the 12 action families with their expansion into execution primitives, and a program runner.
  14 programs of English sentences executed end to end (door 25/37/60/100 %, four ways of naming a zone knob, four destinations for a
  move, six keypad references, a refusal set); every run passes proxies and physics; new page "Action families". Tests: 180 passed.
- 2026-10-12 **Display states + induction_range v2** (user: the range had only 2 movable parts; the microwave_v2 display never changed
  after a key press): (1) `device_video/display.py` — a step's `display:` (text / list spread over the step / countdown) becomes
  `display` events, rendered to PNGs per run and switched in `bake_run.py` through keyed Mix nodes on the display material; the
  four microwave_v2 sequences now show P100 / dial sweeps / countdowns / End / 18:00, the range sequences show the oven temperature,
  the clock and the zone level. (2) The range rebuilt: four zone knobs (hinge, pinch turns with re-grips), twelve oven membrane keys
  (contact_dynamics, same contract as microwave_v2), per-zone level displays, a sliding lower rack — 20 parts / 24 anchors instead of
  3 / 31 touch anchors; four sequences rewritten. (3) Pipeline fixes found on the way: left-hand presses now drive the physics with the
  left fingertip (were silently simulated with the right), scenes pin their validated reach fraction, render records also key on the
  display states. (4) Found by CPU check frames: every pinch grip placed the straight index tip on the knob (8.6 cm short) — now a
  measured pinch contact per grip (`assemble_scene` → scene.json `pinch_contacts`); the microwave_v2 right-hand detail camera moved
  front-left-above (the old lens sat in the bowl during dial turns); range stance 0.11 m + reach_fraction 0.88; microwave_v2 negative
  control shifted diagonally. All 8 runs re-baked (CPU) and re-rendered (preview, 24 videos); page republished (commit 5aa38f6).
  Known limitation: the front-left-above detail camera shows the forearm beside the hand during right-hand presses on the lowest
  microwave_v2 key row (Start); the fingertip stays visible. Tests: 139 passed.
- 2026-10-12 **Page relayout** (user: only the first run showed in the viewer, text sections unwanted, label every video with its task):
  `site build` now writes one block per task grouped by device with all three videos inline (captioned task · camera · duration),
  the goal clause, phase chips, timeline (playhead, click-to-seek) and keyframes; Methods / Evidence / Reproducibility / Downloads
  and the single-run viewer are gone (credits stay as a one-line footer). 42 videos on the page; checked with headless Chromium
  (Playwright) at 1280 and 420 px, no JS errors. Tests: 133 passed. Page commit 78f5dfe.
- 2026-10-12 **Tabs** (user: one page was too long; one small page per asset, switchable): index.html overview (tiles, device
  cards, human + props, scenes) + one page per device (still, close-ups, task blocks with videos, movable-parts diagram) +
  actions.html; shared tab bar. Page heights 1.8 k / 4–4.6 k / 1.5 k px instead of 18 k. Tests: 133 passed.
- 2026-10-12 **Redesign** (user: the tab design was ugly, no blue text): tab strip = one rendered thumbnail + label per page
  (human still for Overview, device stills, press frame for Actions), active tab underlined in white; neutral palette with
  white/grey text only (no accent colour on numbers, task names or tabs), IBM Plex Sans / Mono via Google Fonts, borderless
  panels; mechanism chips use a coloured left edge instead of coloured text; grip bars grey. Page commit 5fb4a55.
- 2026-10-05 **M0 / Gate A passed** (`outputs/human_device_simulation/reports/preflight.json`). Env, Blender 4.5.14 LTS,
  MPFB 2.0.17, MuJoCo 3.5.0, FFmpeg 4.4; `device_video` CLI; independent review fixed (1 Critical + 9 Important).
- 2026-10-05 **M1 / Gates B and C passed** (asset audit, rig tests). Microwave032 (CC BY 4.0) + generic procedural
  printer + MPFB human with IK. Independent review fixed (9 Important).
- 2026-10-05 **M2 completed**: scene assembly, sequence compiler, target baking + proxies, device physics (positive +
  negative control), authoritative run records, render + encode stages; representative run `microwave_press_seed37`
  (11 s). Independent review fixed (1 Critical + Important: profile-specific frame dirs, hash provenance, …).
- 2026-10-06 **M3 demo — microwave** `microwave_use_seed37`: 51.1 s, 38 steps, door/knob/bowl `assisted_grasp`, START key
  `contact_dynamics` (3.21 mm travel, negative control 0), turntable `device_motor`, interior light `illustrative_effect`;
  3 cameras at 960×540 (Cycles OptiX, ≈3 s/frame, 12 array tasks). Gallery built (`site build`) and published.
- 2026-10-06 **M3 demo — printer** `printer_use_seed37`: 35.2 s, 29 steps, tray pull/push + paper stack `assisted_grasp`,
  OK key `contact_dynamics` (2.32 mm travel, 0.78 mm penetration, negative control 0), display + output sheet
  `illustrative_effect`; 3 cameras at 960×540 (job 346685, 18 array tasks; detail view re-rendered after moving its
  left-hand offset to the user's left). Site rebuilt with both runs (6 videos) and published at
  https://jxb1st.github.io/human_device_simulation/ ; panel card updated.
- Tests: `pytest tests` → 118 passed (2026-10-06).
- 2026-10-09 **Contents catalogue on the page** (`device_video/catalog.py`, `blender/catalog_stills.py`, part of `site build`): summary
  tiles, scene cards, asset cards with origin badges (6 Cycles stills, CPU, ~5 s each), movable-part diagrams (parts coloured and
  numbered on an open-device still, legend with joint type / travel / mechanism), 11 action-primitive cards with frames from the
  recorded runs, 7 grip-curl charts, and per-sequence phase chips + 5-lane timelines (gaze / left / right / body / device, measured
  contact events) + keyframe strips that jump the viewer. Published (page commit + panel card stat). Tests: 123 passed.

- 2026-10-09 **microwave_v2 — procedural Samsung-style microwave** (`blender/build_microwave.py`, `blender/procgeo.py`,
  `device_video/microwave_v2.py`): 67 meshes, 24 joints (door hinge, 20 membrane keys + dial Select key as 1.5 mm slide joints,
  jog dial hinge, turntable hinge), label/icon and 7-segment textures packed into the blend, adapter YAML generated from the
  measured JSON (25 parts, 25 anchors), asset registered. Scene `kitchen_microwave_v2`, sequence `microwave_v2_cook` (49 steps:
  door, bowl, Microwave key, dial, +30s/Start, cycle effects, Stop/Eco, door, bowl); `motion.MAX_DROP` 0.08 → 0.13 so the right
  hand reaches the bottom key row (reach scan in claude_tasks/.../findings.md). CPU run stages all pass (run `microwave_v2_cook_seed37`, 58.8 s, 1765 frames,
  status baked): key travel 1.59 mm, penetration 0.50 mm, negative control 0 for the Microwave, +30s/Start and Stop/Eco keys. Page catalogue shows the new device (asset card, parts
  diagram, three close-ups, sequence timeline). The old `microwave` device, scene, sequences, runs and page content are unchanged.
  Not rendered yet (GPU job not submitted).

- 2026-10-11 **microwave_v2 task set + videos**: sequences reheat (mug, +30s ×2), defrost (Power Defrost + dial + Start), set_clock
  (Clock + dial + Select ×2) added; all four runs baked, 10 key presses pass (1.59 mm / 0.50 mm). GPU renders submitted (external/ego
  done; the detail camera had to be moved: it sat behind the leaning torso; detail views re-rendered after a re-bake).
- 2026-10-11 **coffee_machine — procedural Barista Express-style espresso machine** (`blender/build_coffee_machine.py`,
  `device_video/coffee_machine.py`): 69 meshes, 12 joints (5 buttons, 3 dials, gauge needle, steam wand, drip tray, water tank); props
  portafilter / tamper / jug / cup; grips bar_grip / knob_grip / pinch_side; effects fx_grind / fx_brew / fx_steam via the generalised
  `fx_<name>` and `effect_profile` mechanisms; scene `kitchen_coffee_machine`; sequences make_espresso / steam_milk / program / setup
  all rendered (3 cameras) and published.

- 2026-10-11 **induction_range — procedural Frigidaire-style induction range** (`blender/build_induction_range.py`,
  `device_video/induction_range.py`): 52 meshes, oven door hinge + drawer slide, 24 capacitive touch keys as anchors (kinematic touch
  presses: `motion.py` now accepts `press` without `device_part`), zone glow/steam effects, floor placement (`scene.py on_floor`);
  props saucepan / stockpot; scene `kitchen_induction_range` (stance 0.16 m from the range, left counter at the cooktop height);
  sequences boil 38.1 s / bake 14.2 s / set_clock 12.5 s / stockpot 21.8 s all baked (proxies tip hold ≤ 0.002 mm) after the
  reach margin was tightened (REACH_FRACTION 0.92 → 0.90, MAX_SHIFT 0.05 → 0.12); rendered and published.

## Commands actually run (M3)

- `$PY -m device_video build --scene microwave` / `--scene printer` (several camera/stance iterations; final values in `config/scenes/`).
- `$PY -m device_video run --sequence microwave_use --force` / `--sequence printer_use --force` → all 6 stages.
- `sbatch --array=0-11 --export=ALL,RUN_ID=microwave_use_seed37,PROFILE=preview,N_CHUNKS=4 submit_jobs/human_device_simulation_render.slurm`
- `sbatch --array=0-17 --time=01:30:00 --export=ALL,RUN_ID=printer_use_seed37,PROFILE=preview,N_CHUNKS=6 submit_jobs/human_device_simulation_render.slurm` → 346685;
  detail-only re-render `--array=12-17`.
- `$PY -m device_video render --run <id> --profile preview --encode-only`; `$PY -m device_video site build --runs microwave_use_seed37,printer_use_seed37`.

## Current output paths

- Scenes: `outputs/human_device_simulation/scenes/{kitchen_microwave,office_printer,kitchen_microwave_v2}/`
- Runs: `outputs/human_device_simulation/runs/{microwave_use_seed37,printer_use_seed37}/` (targets, proxies, physics/<step>/,
  scene.blend, trajectory.npz + schema, manifest.json, events.jsonl, frames/preview/<view>/, videos/preview/)
- Gallery: `outputs/human_device_simulation/site/` → `page/human_device_simulation/` (repo jxb1st/human_device_simulation)
- Figures: `results/human_device_simulation/figures/` (candidates, rig poses, `printer_use_keyframes.png`)

## Outstanding defects / blockers (deferred for the demo)

- Stage H numerical validation module (spec) not implemented; validation is the per-run physics checks + encode checks.
- Printer tray closing is `assisted_grasp`, not the palm-push contact test of the spec; the output sheet is not a grasped prop.
- Visual: walls over-bright; paper stack clips the printer's front lip for < 0.5 s while being lowered; detail camera
  frames only the hovering hand during the sheet touch; preview quality only (no 1080p final renders).
- EEVEE headless hangs on nodes whose allocated GPU is not /dev/nvidia0 → Cycles OptiX is the production engine.
- PartNet-Mobility blocked (gated licence).

## Next actions (if the demo is continued)

- Final-quality renders (`--profile final`), lighting pass, Stage H validation module, tray push-close contact test.

## 2026-10-18 — coffee station published
Nine coffee programs (bean-to-cup, iced americano, latte, cleanup, espresso, steam milk, program, setup, coverage) baked under the
corrected reach model and rendered from three cameras (71.6 H200-hours); page commit a83c114, panel dc61d72. Defects found on the
way: `--resume` refuses frames of an older trajectory (clear them first; `tools/submit_renders.sh` does), the other scenes'
action-space records must be regenerated when a family is added (`semantic space --scene …`; the site build now says so).
Open: the hand close-up camera shows mostly the forearm during pours (a steeper camera needs a detail-view re-render).

## 2026-10-18 — scene graph and sub-goals
Every command boundary now yields an explicit scene graph (nodes, typed edges, device counters) and every task program carries
sub-goals as conditions over it (ACTION_SPACE.md Sec. 12); `semantic progress --all` replays the 37 programs on the CPU (no bake, no
render): 18/18 task programs satisfy their sub-goals, 15 probe programs have none, the four `fam_move_*` runs are refused (older
steps). The page shows the sub-goal strip on every task block, ◆ on the satisfying sentences, and tasks done per device and overall.
Open: the six 4-second demo cycles (microwave, range) are described as "running / stopped", not "cooked"; `coffee_steam_milk`
steams an empty jug.
