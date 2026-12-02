# human_device_simulation

**What:** A reproducible 3D content-production pipeline that renders a clothed, articulated human
operating physical devices (a RoboCasa microwave, a procedural desktop printer, a procedural Samsung-style microwave with
21 contact-tested membrane keys, a procedural espresso machine — since 2026-10-18 a coffee *station* with a hopper lid, a
three-position steam dial, a scale with a TARE key, 25 props, a contents ledger, pour / add actions and, since 2026-10-20, its own family set — since 2026-10-21 re-cut into 17 primitives, 12 aliases and a 27-procedure library — and a 40-task corpus — and, since 2026-10-12
in its second version, a procedural induction range with four zone knobs and twelve contact-tested oven keys) from three synchronized views
(external, first-person, hand detail), with MuJoCo contact dynamics for selected device parts
(button press, tray push), honest mechanism labels, numerical validation, and a static HTML
video gallery. Not an AI benchmark, not a robot demo, not generative video.
Full specification: `human-device-simulation.md` (v1.0, 2026-10-05).

**When:** Started 2026-10-05; demo (both sequences, preview quality) published 2026-10-06; five devices / 14 runs by
2026-10-11; induction range v2 + authored display states 2026-10-12; semantic action layer (families with grounded arguments)
2026-10-14; every device task re-expressed as a program of sentences and re-recorded, 42 videos republished 2026-10-16; IVG-style
LLM grounding (Gemini) 2026-10-17; the coffee station (ledger, pour / add, four workflows) 2026-10-18; an explicit scene graph per
command and sub-goals per task program with a progress record on every task block (18/18 done) 2026-10-18; the coffee machine's own
family set (35 coffee + 10 generic = 45 ids, `config/families/coffee_machine.yaml`) and the 40-task coffee corpus, replayed on the CPU
(40/40 tasks, 81/81 sub-goals), 2026-10-20; the exemplar measured and rendered 2026-10-21: eight coffee sweep sets, every continuous step proven from the effect close-up camera (119/119 probes), neighbour values distinct (14/16 pairs ≥ 0.10), the 12 rendered corpus tasks and 24 sweep clips rendered (183 H200-h) and published (240 videos, 80 runs); the family set re-cut into minimal actions 2026-10-21 (17 primitives + 12 aliases + 27 procedures, state-driven device logic, the 40 tasks rewritten and measured for diversity on the CPU; not re-rendered yet).

**Status:** demo complete, polish pending (2026-10-21: the coffee exemplar is published — continuous effects with the effect close-up camera, 15 sweep sets — and its action space was re-cut the same day into 17 primitive families, 12 aliases and 27 procedures (`config/families/coffee_machine.yaml`, `config/procedures/coffee_machine.yaml`; design `claude_tasks/human_device_simulation/plans/2026-10-21-minimal-actions-design.md`): the 40 tasks are written in primitives (490 sentences, 40/40 on the CPU, 81/81 sub-goals), diversity measured (`results/human_device_simulation/tables/coffee_diversity.md`); the published videos still show the 45-family programs until the render plan re-bakes and re-renders them; deferred: the tray water behind the grate, the grind-dose pair under the difference bar). M0–M3 ran: toolchain preflight (Gate A), assets + rig (Gates B/C), the
microwave sequence `microwave_use` (51 s) and the printer sequence `printer_use` (35 s), each with a MuJoCo contact
test (positive + negative control) for its key, rendered from three cameras at 960×540 and published at
https://jxb1st.github.io/human_device_simulation/. Deferred for the demo: the Stage H numerical validation module,
palm-push tray physics, 1080p final renders. See `STATUS.md` for what actually ran. Render engine: Cycles OptiX on H200
(≈3 s/frame at 960×540, 32 spp); EEVEE headless hangs on nodes whose allocated GPU is not `/dev/nvidia0`.

2026-12-01 (coffee_manual_coverage batch 1): the coffee station's filter baskets are props seated in the portafilter (`basket_single_1/2`, the
dual-wall pair built but unplaced), plus the Razor dose trimmer (primitive `trim`, 18 primitives now) and the dosing funnel; scene anchors
`basket_seat` / `funnel_seat` on the portafilter, device anchors `deck_end_right_front` / `_back`; `submit_jobs/human_device_simulation_assets.slurm`
rebuilds the props, the machine and the scene. See `claude_tasks/coffee_manual_coverage/plans/2026-12-01-gap-closing-design.md`.

## Contents

```text
human_device_simulation/
├── README.md
├── STATUS.md                        # completed work, commands actually run, defects, next actions
├── PROJECT_SUMMARY.md               # what the project built: assets, spaces, action trajectories, runs, checks (2026-10-14)
├── ACTION_SPACE.md                  # design: the action space as parameterized families with grounded arguments (2026-10-14)
├── human-device-simulation.md       # the specification being implemented (+ .html rendering)
├── requirements.txt / requirements.lock.txt
├── config/project.yaml              # units, frame convention, rates, tool paths, SLURM account
├── config/programs/                 # semantic programs: a scene + English action sentences (python -m device_video semantic run --program <id>); coffee_*.yaml = the 40-task coffee corpus
├── config/programs_retired/         # the nine pre-2026-10-20 coffee programs (kept for the record; not globbed by catalog / progress / tests)
├── config/families/                 # per-device family tables (coffee_machine.yaml: 35 coffee + 10 generic ids, templates / slots / meaning) → semantic/family_set.py
├── config/sweeps.yaml               # parameter sweeps: one family, one sentence template, several values → config/programs/sweep_*.yaml (python -m device_video semantic sweeps)
├── config/primitive_clips.yaml      # one clip per primitive of the coffee set: the primitive's own sentence(s) after the least setup → config/programs/prim_*.yaml (python -m device_video semantic clips)
├── device_video/                    # orchestration package: cli, paths, subproc, doctor, physics, video, site, catalog, preflight
│   └── semantic/                    #   action families: vocab, grounding, quantities, device_logic, families (expansion), program (runner),
│                                #   scene_graph (nodes / edges per command), subgoals (conditions over the graph → progress record, ACTION_SPACE.md Sec. 12),
│                                #   action_space (the model-facing per-device command list, ACTION_SPACE.md Sec. 9), session (one command at a time + feedback)
├── blender/                         # scripts executed inside Blender's Python (--background)
│   ├── build_induction_range.py     #   procedural induction_range v2: zone knobs, oven membrane keys, rack (textures from device_video/induction_range.py)
│   ├── bake_run.py                  #   measured key motion, effects, and the per-step display states (device_video/display.py) → scene.blend
│   ├── visibility_probe.py          #   Cycles emission probe: the subject mesh green, with / without the body → visible fraction (device_video/visibility.py)
│   ├── build_microwave.py           #   procedural microwave_v2 (uses procgeo.py helpers; textures from device_video/microwave_v2.py)
│   ├── build_coffee_machine.py      #   procedural coffee_machine (textures from device_video/coffee_machine.py)
│   └── catalog_stills.py            #   Cycles stills for the page catalogue
├── setup/                           # install_env.sh (conda env), install_blender.sh (pinned Blender 4.5.14)
├── tools/                           # operational helpers: submit_renders.sh, encode_runs.sh, publish_site.sh, check_frames.py (--visibility), cam_probe/variant.py,
│                                 #   visibility_report.py (every continuous step probed), effect_diff.py (neighbouring sweep values),
│                                 #   pose_explorer.py (candidate close-up poses measured in one job), coffee_coverage.py (the 40-task corpus replayed on the CPU → coverage and family × task tables), page checks (tools/README.md)
└── tests/                           # pytest, CPU only
```

Raw artifacts: `outputs/human_device_simulation/` (preflight/, runs/, reports/, site/).
Clean results: `results/human_device_simulation/`. SLURM: `submit_jobs/human_device_simulation_*.slurm`.
Task logs and plans: `claude_tasks/human_device_simulation/` (roadmap: `plans/2026-10-05-roadmap.md`).
Large downloads (Blender, asset packs): `/gpfs/scrubbed/jxb1st/human_device/`.

## Environment

- Python: `/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python` (3.11; `bash setup/install_env.sh`)
- Blender 4.5.14 LTS: `/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender` (`bash setup/install_blender.sh`)
- MuJoCo 3.5.0, FFmpeg 4.4 (libx264) from the base conda
- Cluster: account `embodied3d`, partition `gpu-h200` (debug QOS for tests, normal for renders)

## microwave_v2: the procedural Samsung-style microwave (2026-10-09)

Modelled from the user's reference video (a Samsung MC28-class convection unit): 0.517 × 0.310 × 0.475 m glossy-black body, left-hinged
door with a vertical handle bar, tinted window over a perforated screen, LED 7-segment display, a 3 × 6 grid of membrane preset keys
plus Stop/Eco and +30s/Start (each a 1.5 mm tactile-membrane slide joint with spring physics → `contact_dynamics`), a jog dial (hinge) with a Select key
on its axis, glass turntable on a roller ring + coupler (`device_motor`), lamp grille, mica cover, convection fan grille, grill tubes,
vents, feet, cord. The old `microwave` (RoboCasa Microwave032), its scene, sequences and runs are kept unchanged.

```bash
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python; PROC=/gpfs/scrubbed/jxb1st/human_device/assets/processed/microwave_v2
$PY -m device_video.microwave_v2 textures --out $PROC/textures                       # key labels/icons, 7-seg display, dial, perforation (PIL)
<blender> --background --disable-autoexec --python-exit-code 1 --python blender/build_microwave.py -- \
    --textures $PROC/textures --out-blend $PROC/microwave_v2.blend --measured $PROC/microwave_v2.measured.json
$PY -m device_video.microwave_v2 yaml --measured $PROC/microwave_v2.measured.json --out config/devices/microwave_v2.yaml   # adapter: 25 parts, 25 anchors
$PY -m device_video build --scene microwave_v2 && $PY -m device_video run --sequence microwave_v2_cook        # CPU stages incl. MuJoCo key tests
```

Tasks on microwave_v2 (programs of action sentences in `config/programs/`, since 2026-10-14; the original step lists are in `config/sequences_legacy/`), all from the same stance:

| sequence | steps / length | what happens | contact keys |
|---|---|---|---|
| `microwave_v2_cook` | 49 / 58.8 s | door, bowl in, close, Microwave key, dial time, +30s/Start, cycle, Stop/Eco, door, bowl out | Microwave, Start, Stop/Eco |
| `microwave_v2_reheat` | 36 / 49.9 s | door, mug in (handle grasp), close, +30s/Start twice, cycle, door, mug out | Start ×2 |
| `microwave_v2_defrost` | 43 / 57.0 s | door, bowl in, close, Power Defrost, dial weight, +30s/Start, cycle, door, bowl out | Power Defrost, Start |
| `microwave_v2_set_clock` | 23 / 18.7 s | Clock key, dial hours, Select (key on the dial axis), dial minutes, Select | Clock, Select ×2 |

Any other key is addressed as anchor `key_<id>_face` / part `key_<id>` (ids in `device_video/microwave_v2.py: KEY_GRID`), so new tasks
are a YAML edit. The scene holds the bowl at (0.42, 0.12) and the mug at (0.30, 0.10) (handle toward −X).
Reach: from the stance in `config/scenes/microwave_v2.yaml` the right hand needs the full lean and a 13 cm knee bend (`motion.MAX_DROP`,
raised from 0.08) for the bottom key row.

## The first-person camera tracks the gaze (2026-10-21)

`cam.ego` rides on the head bone (`cameras.ego.offset_local_m`, near the eyes) and tracks the empty `cam.ego.look`, keyed per
control sample from the compiler's gaze stream (`motion.ego_look_track`, saved as `ego_look` in `targets.npz`): each step's
`subject` (the control, place or container the hands act on; a carried prop and a `prop_home.<pid>` subject followed per
sample), held over retreats so the completion stays in view, blended over 0.5 s at a change, `cameras.ego.rest_look_m` (the
device) before the first subject. The rig's own head and `LOOK_target` (influence 0.6) are untouched, so a re-framing does not
change the trajectory hash: only the ego view is re-rendered (`VIEWS="ego" tools/submit_renders.sh …` after deleting the old
ego frames). Before this the camera sat at a fixed −22° pitch and followed the head's 60 % turn: clips opened on the wall and
lifted props left the frame (mentor's review, 2026-10-21). `pitch_deg` is gone from the scene yamls; a scene built from a yaml
without `rest_look_m` fails. The other four scenes get the rig at their next `build --scene`.

## coffee_machine: the procedural Barista Express-style espresso machine (2026-10-11)

Modelled from the user's reference video (Breville/Sage Barista Express): 0.31 × 0.335 × 0.33 m brushed-steel body with a bean
hopper (0.465 m overall), five chrome push buttons with lit rings (POWER, FILTER SIZE, PROGRAM, 1 CUP, 2 CUP: 2 mm slide joints,
`contact_dynamics`), GRIND AMOUNT / GRIND SIZE / STEAM dials (hinges, `assisted_grasp`), a pressure gauge whose needle is a hinge
driven as an effect, a steam wand (hinge about Z, swings out), grinder outlet with a portafilter cradle, chrome group head, drip
tray and water tank (slides). Props: 54 mm portafilter, tamper, milk jug, espresso cup (`build_props.py`, `config/props.yaml`).
Effects: `fx_grind` (grounds in the cradle), `fx_brew` (two streams + needle), `fx_steam` (cone at the wand tip), `display` (rings).

```bash
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python; PROC=/gpfs/scrubbed/jxb1st/human_device/assets/processed/coffee_machine
$PY -m device_video.coffee_machine textures --out $PROC/textures
<blender> --background --disable-autoexec --python-exit-code 1 --python blender/build_coffee_machine.py -- \
    --textures $PROC/textures --out-blend $PROC/coffee_machine.blend --measured $PROC/coffee_machine.measured.json
$PY -m device_video.coffee_machine yaml --measured $PROC/coffee_machine.measured.json --out config/devices/coffee_machine.yaml   # 13 parts, 15 anchors
$PY -m device_video build --scene coffee_machine && $PY -m device_video semantic run --program coffee_espresso_double   # one of the 40 corpus tasks
```

Historical (2026-10-12, the hand-written step lists of the first coffee build; retired 2026-10-20 to `config/programs_retired/` /
`config/sequences_legacy/`, replaced by the 40-task corpus below):

| sequence | steps / length | what happens | contact buttons |
|---|---|---|---|
| `coffee_make_espresso` | 29 / 59.4 s | portafilter → cradle (grind), → counter, tamp, → group head; cup under; 2 CUP; extraction; take the cup | 2 CUP |
| `coffee_steam_milk` | 27 / 34.4 s | swing the wand out, jug under it, steam dial on, steam, dial off, jug back | — |
| `coffee_program` | 24 / 19.0 s | POWER, FILTER SIZE, PROGRAM, 1 CUP on the panel | 4 |
| `coffee_setup` | 22 / 21.2 s | grind-size dial (left hand, left face), grind-amount dial, drip tray out and back | — |

Scene `kitchen_coffee_machine`: machine on the counter at (0, 0.30), human at (0.06, −0.24); portafilter, tamper, cup and jug on the
counter; scene-level anchor `tamp_on_basket` (scene YAML `anchors:`) for the tamper on the resting portafilter.

**The coffee station since 2026-10-20** (`ACTION_SPACE.md` Sec. 15). 25 props on the counter and on generated device anchors (the twelve
of 2026-10-18 + cloth, cleaning_disc, tablet_tub, descaler, wdt_tool, filter_cartridge, filter_cartridge_new, grinder_brush, glass_cup,
sink, hopper, hopper_lid, burr); the machine starts powered on. It has **its own family set of 45 ids** (35 coffee + the generic ten),
a declarative table `config/families/coffee_machine.yaml` parsed by `device_video/semantic/family_set.py` and executed by
`CoffeeExpander` (`semantic/coffee_families.py`); other devices keep the ten shared families. Its tasks are the **40-task corpus**
`config/programs/coffee_<id>.yaml` (15 drinks, 7 preparation, 18 maintenance; 12 marked for rendering): espresso_single, espresso_double,
bean_to_cup, ristretto, lungo, americano, long_black, iced_americano, latte, cappuccino, flat_white, cortado, macchiato, iced_latte,
hot_water_tea; grind_dial_dose, dosing_cup, weigh_tare, distribute_tamp, program_shot, double_wall, preheat; purge_group,
purge_wipe_wand, knock_out_rinse, empty_tray, empty_knock_box, refill_tank, replace_filter, backflush, clean_cycle, descale,
clean_grinder, empty_hopper, wipe_machine, rinse_jug, rinse_cup, start_of_day, end_of_day, weekly. Replayed on the CPU: 40/40 tasks
succeed, 232/232 sentences, 81/81 sub-goals, 40 of 45 families used (`tools/coffee_coverage.py`). The nine earlier coffee programs are in
`config/programs_retired/`. Not yet rendered or on the page (plan 3).

## induction_range: the procedural Frigidaire-style induction range (2026-10-11)

Modelled from the user's reference video: a 30-inch freestanding stainless range (0.762 × 0.65 × 0.914 m, 0.23 m backguard) with a
black glass cooktop (four printed zones; a zone glows red and steams when on: `fx_zone_<k>`, `fx_steam_fl`), a capacitive touch
panel (24 keys: two zone blocks and the oven block with Bake / Quick Bake / Broil / light / Self Clean / Set Clock / arrows / Timer /
Bake Time / OFF / Start Time, oven and zone displays), an oven door (bottom hinge, bar handle, window) and a storage drawer (slide).
Touch keys have no moving part: a press is a **kinematic** fingertip touch on the glass (no MuJoCo test possible), labelled as such.
Opening the oven door and the drawer are not used in tasks: with fixed feet the door would swing into the legs and the drawer handle is
0.10 m above the floor. Props: saucepan and stockpot. The range stands on the floor (`device_pose.on_floor`); the counter on the user's
left holds the saucepan; the stockpot starts on the front-right zone.

| sequence | steps / length | what happens |
|---|---|---|
| `range_boil` | 28 / 38.1 s | saucepan onto the front-left zone (left hand), On-Off, + ×3, glow + steam, On-Off, pan back |
| `range_bake` | 14 / 14.2 s | Bake (left hand), up ×2 (right hand), oven display + lamp through the window |
| `range_set_clock` | 16 / 12.5 s | Set Clock (left), up ×2, down (right), display |
| `range_stockpot` | 20 / 21.8 s | right zone On-Off, + ×2, glow, On-Off (right hand) |

## Demo runs (M2–M3)

```bash
cd experiments/human_device_simulation; PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
eval "$($PY -m device_video env)"
$PY -m device_video build --scene microwave && $PY -m device_video semantic run --program microwave_use   # runs/microwave_use_seed37 (a program of sentences, config/programs/)
$PY -m device_video build --scene printer   && $PY -m device_video semantic run --program printer_use     # runs/printer_use_seed37
#   `run --sequence <yaml>` still executes a hand-written step list (config/sequences_legacy/); the page is built from programs only.
$PY -m device_video semantic space --scene microwave_v2                      # the model-facing action space of a scene (text; writes outputs/.../semantic/action_space/<device>.{md,json})
$PY -m device_video semantic progress --all                                  # CPU replay of every program: scene graph + sub-goal progress into semantic.json, results/.../tables/task_progress.md
$PY -m device_video semantic space --scene microwave_v2 --goal "Heat the bowl for 1:30" --prompt   # the whole user-model prompt (IVG App. J.5 sections 1–4) around that block
$PY -m device_video semantic shell --scene microwave_v2 --commands cmds.txt --run   # one command per line → feedback + state line each; then bakes the program (config/programs/space_<scene>.yaml are the per-device coverage programs)
$PY -m device_video semantic run --program microwave_v2_cook --grounding both --model gemini-3.8-flash   # references resolved by Gemini (IVG-style LLM grounding), rules logged alongside; key in ~/.config/gemini/api_key
$PY figures/pipeline_figure.py && PLAYWRIGHT_BROWSERS_PATH=/gpfs/scrubbed/jxb1st/ms-playwright $PY figures/export_svg.py results/human_device_simulation/figures/pipeline_figure.svg 1480 600   # paper figure: closed loop in three parts (SVG → PDF + PNG)
$PY -m device_video semantic run --program coffee_bean_to_cup                # coffee station: one of the 40 corpus tasks (coffee_espresso_double, coffee_latte, coffee_backflush, coffee_end_of_day, …; ACTION_SPACE.md Sec. 15)
$PY -m device_video semantic space --scene coffee_machine                    # the coffee machine's own 45-family action space (config/families/coffee_machine.yaml)
$PY tools/coffee_coverage.py                                                 # replay the 40 corpus tasks → results/.../tables/coffee_task_coverage.md, coffee_family_matrix.md
$PY -m device_video semantic ground-eval --model gemini-3.8-flash          # replay every program with Gemini grounding (CPU, no bake): grounding_<model>.json per program (prompt + answer per call), totals, results table; the Action space page reads these
(cd ../..; sbatch --array=0-17 --time=01:30:00 --export=ALL,RUN_ID=printer_use_seed37,PROFILE=preview,N_CHUNKS=6 submit_jobs/human_device_simulation_render.slurm)
$PY -m device_video render --run printer_use_seed37 --profile preview --encode-only
$PY -m device_video site build --runs microwave_use_seed37,printer_use_seed37,space_printer_seed37   # outputs/.../site → page/human_device_simulation (task, fam_* and space_* runs)
#   page layout (2026-10-12): tabs. index.html = overview (tiles, device cards, human + props, scenes); <device>.html = that
#   device's still + close-ups, one block per task (the run's three videos captioned "<task> · <camera>", phase chips, step
#   timeline with playhead + measured contacts, keyframes; a bar/keyframe click seeks the three videos) and its movable-part
#   diagram; each task block starts with its sentence table (status · sentence · family · grounded target · normalized · achieved);
#   pipeline.html = the semantic pipeline (Scene · Sentence → Read → Match → Check → Apply · motion and video) carrying one sentence through every stage, the microwave_v2_cook trace over its videos, and the refused sentences of fam_rejections with the stage that stopped each (device_video/pipeline_page.py);
#   space.html = the model-facing action space (device_video/space_page.py): first the Human section — the human asset's own action
#   space, config/human_actions.yaml → device_video/human_space.py: the 14 executor step actions (look_at, reach, pregrasp, press, release,
#   retreat, pull, push, rotate, pick_place, pour, use_tool, handle_prop, idle) with signature, arguments, meaning and one clip each cut
#   from a published run (2026-11-03) — then family × device matrix, each device's generated
#   command list + the text block a model reads, and its space_<scene> coverage run (command → feedback table, 3 videos);
#       (the text block is rendered line by line with hanging indents: one group per family, NOT AVAILABLE HERE, REFERENCES, numbered RULES in bold;
#       an unavailable open/close names the blocked parts and why)
#   (semantic.html, the Action families page, and actions.html, the Execution layer page, were removed on 2026-10-28); sweeps.html ("Parameter sweeps", device_video/sweep_page.py, 2026-10-19) = per set the same
#       sentence with a different argument value, clips side by side with the value and what changed under each (config/sweeps.yaml);
#   Generated by device_video/catalog.py
#   (+ blender/catalog_stills.py for the stills; --force-stills re-renders them); site check covers every *.html.
```

## How to run (M0)

```bash
cd experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
$PY -m pytest tests -v                                                   # CPU unit tests
$PY -m device_video doctor --out ../../outputs/human_device_simulation/preflight/preflight_login_node.json
$PY -m device_video preflight physics --out-dir ../../outputs/human_device_simulation/preflight/physics_login_node
(cd ../.. && sbatch submit_jobs/human_device_simulation_preflight.slurm)  # GPU job; submit from the repo root so slurm_logs/ resolves
$PY -m device_video preflight report --preflight-dir ../../outputs/human_device_simulation/preflight \
    --out ../../outputs/human_device_simulation/reports/preflight.json   # Gate A
$PY -m device_video assets audit                                         # checksums + licence/permission report
eval "$($PY -m device_video env)"                                        # exports tools.blender_env before any Blender render
```
