# software_use_simulation (step 1: simulator + interfaces) Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans) by the session that wrote it; ledger in `ledger-software-use.md`
> next to this file. Steps use checkbox syntax.

**Goal:** A Blender "software" the closed loop can drive: constrained sentences → scripted UI programs with real menu pop-ups in the
full Blender window under Xvfb → one framebuffer screenshot per 1.2 s tick → state as a scene graph with re-checkable sub-goals; the
four donut tasks, one clip per primitive, a novice-error catalogue, the engine / fake-agent / record interfaces, and the page.

**Architecture:** `blender/` (runs inside the Blender GUI: a JSON-lines TCP server, UI step execution, framebuffer capture, state
serialisation) ↔ `swsim/` (a normal Python package: the parser bound to the device simulation's `family_set`, programs, the engine
with `CoffeeEngine`'s surface, fakes, record, CLI) ↔ `config/` (families, procedures, programs, errors, anchors, clips) ↔ `page/`.

**Tech stack:** Python 3.12 (`/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python` for tests and the page, pytest),
Blender 4.5.14 LTS + its bundled Python/numpy, Xvfb (conda CDT) + Mesa llvmpipe on `gpu-h200-mig` debug jobs, ffmpeg for clips,
the device simulation's `device_video.semantic.{family_set, procedures, subgoals, scene_graph}` on `PYTHONPATH`.

**Spec:** `2026-11-23-software-use-simulation-design.md` (same folder).

## Global Constraints

- Tick = 1.2 s (`TICK_S`), frames 1920×1080 PNG, page playback 0.8 s per tick (as the coffee page).
- Nothing that draws runs on the login node; GUI work = `debug` QoS, `gpu-h200-mig`, `--gpus=1 --cpus-per-task=2 --mem=16G`.
- No bpy import at module import time in `swsim/`; `blender/*.py` may import bpy only inside functions or under `if "bpy" in sys.modules`.
- Every sentence shape the parser accepts is listed in `config/families/blender.yaml`; anything else is refused with a message and the forms.
- Public text: English, no IVG / CookSim / Gym names, no cluster paths. The dataset is named and cited.
- Fail loudly: unknown family, missing anchor, unknown node attribute, a failed operator → exception with the reason; no silent default.

## Review Focus

1. A sentence that parses but cannot run in the current state (extrude in object mode, a modifier on the camera) → refused with a reason
   from Blender, the tick count 0, the queue intact (test in T6 with the fake server; real check in the T7 clips).
2. An object name the scene does not have (`the icing` before it exists) → refused at parse-binding time with the names that exist (T1/T6).
3. Two warps or two menus in one tick → the second waits for the next tick: never two UI steps in one tick (T4 plan tests).
4. The framebuffer read while Blender is mid-redraw → the capture happens in the timer callback after the UI steps' redraw, never
   from the client process (T5).
5. Sub-goal true then false again (over-sculpt, a deleted material) → `last_true` and `true_at_end` recorded, not latched (T3/T6).

---

### Task 1: Action space config and parser bindings

**Files:** Create `experiments/software_use_simulation/config/families/blender.yaml`, `config/procedures/blender.yaml`,
`swsim/__init__.py`, `swsim/paths.py`, `swsim/actions.py`, `tests/conftest.py`, `tests/test_actions.py`.

**Interfaces (produces):**
- `swsim.paths`: `EXP_DIR`, `CONFIG_DIR`, `ASSETS_DIR`, `HDS_DIR` (…/human_device_simulation), `outputs_dir()`.
- `swsim.actions.SLOTS: dict` — the Blender slot patterns merged into `family_set.SLOT_PATTERNS` at import (`object`, `axis`, `amount`,
  `primitive`, `modifier`, `property`, `value`, `color`, `workspace`, `shading`, `mode`, `frame`, `node`, `brush`, `name`, `updown`, `inout`).
- `load_set() -> family_set.FamilySet` (device "blender", from our config dir, built with `family_set._family/_alias`).
- `class Refusal(ValueError)`: `.message`, `.forms` (list of templates).
- `parse(fs, sentence) -> Parsed(text, family, args, alias)` — `match` of family_set; raises `Refusal` when nothing matches
  (generic families are not used: every family is `generic: false`).
- `forms(fs) -> list[str]` (templates in table order, then aliases), `load_procedures(fs) -> dict[str, Procedure]` (our YAML path;
  every step parsed with its example args via `parse`), `expand_actions` re-exported from `device_video.semantic.procedures`.

- [ ] Step 1: write `tests/test_actions.py`: `test_every_accept_example_parses` (for each family and alias: `parse` gives the family
  and the example args), `test_every_refuse_example_is_refused` (raises `Refusal` whose `.forms` is non-empty),
  `test_unknown_shape_refused` ("make me a donut" → Refusal, message mentions "listed forms"), `test_procedures_load`
  (every procedure's steps parse with `example_args`; ids unique), `test_slot_patterns_registered` (`family_set.SLOT_PATTERNS["axis"]`).
- [ ] Step 2: run → fails (no module `swsim`).
- [ ] Step 3: write the YAML (≈24 families, ≈8 aliases, ≈4 procedures: `thicken the icing`, `scatter the sprinkles`, `drop the donut`,
  `color the <object> <color>`), `swsim/paths.py`, `swsim/actions.py`.
- [ ] Step 4: run → passes. Commit note in ledger (no git at the project root).

### Task 2: Programs

**Files:** Create `config/programs/blender_donut_base.yaml`, `…_materials.yaml`, `…_fall.yaml`, `…_sprinkles.yaml`, `swsim/programs.py`,
`tests/test_programs.py`.

**Interfaces:** `load_program(program_id) -> Program(id, goal, initial_file: Path, sentences: list[str], provenance: list, subgoals_raw: list, cases: dict)`;
`list_programs() -> [ids]`. Program YAML keys: `program_id, software: blender, goal, initial_file, task_source {dataset, task}, actions, subgoals`.

- [ ] Step 1: tests: four programs load; every sentence parses; initial files exist; sub-goal ids unique; `blender_donut_base` has ≥ 12 sentences.
- [ ] Step 2: run → fail. Step 3: implement + YAML. Step 4: run → pass.

### Task 3: State → scene graph, sub-goals

**Files:** Create `blender/state.py` (inside Blender; CLI `blender -b file --python blender/state.py -- --out g.json`), `swsim/graph.py`,
`tests/test_graph.py`, `tests/fixtures/graph_<program>.json` (generated once on the login node, pinned).

**Interfaces:** graph = `{"t": float, "nodes": {...}, "edges": []}` with nodes: `blender` (kind `device`: workspace, shading, frame,
frame_end, mode, active, selected (list), proportional, n_objects, n_materials), one per object by name (kind `object`: type, verts,
faces, location {x,y,z}, scale {x,y,z}, rotation {x,y,z}, smooth (bool), modifiers {<type lower>: {name, index, …params}}, n_modifiers,
materials (list), base_color {r,g,b} of the first material, keyframes (list of frames), has_geometry_nodes, instances (int, from the
evaluated depsgraph)), one per material (`material:<name>`: base_color {r,g,b}, users), one per node group (`nodes:<name>`: node_types (list), n_links).
`swsim.graph.load_subgoals(program, graph0)` → device simulation's `subgoals.load`; `evaluate(subgoals, graphs, t_ref_s)` → `subgoals.evaluate`,
plus `last_true` per sub-goal added by us.

- [ ] Step 1: tests: `test_fixture_graphs_have_device_node`, `test_subgoals_of_every_program_validate_on_its_initial_graph`,
  `test_evaluate_marks_last_true` (synthetic graphs true→false), `needs_blender` test that regenerates one fixture and compares keys.
- [ ] Step 2–4: fail → implement (`blender/state.py` pure functions `snapshot(t) -> dict`; `swsim/graph.py`) → pass. Generate fixtures with
  `nice -n 10 taskset -c 2-3 blender -b assets/<x>.blend --python blender/state.py -- --out tests/fixtures/graph_<x>.json`.

### Task 4: UI programs

**Files:** Create `config/ui_anchors.yaml`, `blender/ui.py` (pure: `plan(parsed, graph) -> list[UIStep]`; executors in `blender/exec.py`),
`tests/test_ui_plan.py`.

**Interfaces:** `UIStep(kind: warp|menu|op|set|mode|hold, anchor: str|None, name: str|None, args: dict, ticks: int)`;
`plan(parsed: Parsed, graph: dict) -> list[UIStep]` (resolves `the icing` → object name via `graph`; raises `KeyError` naming the known
objects); `ticks_of(steps) -> int`; anchors in `ui_anchors.yaml` = `{id: {area, region, fx, fy}}` fractions of the live rectangle, plus
`object:<name>` (projected 3D position) and `outliner:<name>` (row index).

- [ ] Step 1: tests: every family of the set has a plan on the `blender_donut_materials` fixture graph; the first step of every plan is a warp;
  `menu` steps are followed by an `op`; `ticks_of` within 1..6; unknown object → KeyError listing objects; amounts parsed to floats, axis to 0/1/2.
- [ ] Step 2–4.

### Task 5: Server, capture, client

**Files:** Create `blender/capture.py` (`read_xwd(path) -> ndarray`, `write_png(path, rgb)`, `draw_cursor(rgb, x, y)`),
`blender/server.py` (JSON lines over `127.0.0.1:<port>`; commands `hello, reset, issue, tick, state, save, quit`), `blender/exec.py`
(one `run_step(step)` per kind with `temp_override`), `swsim/client.py` (`BlenderClient.call(cmd, **kw) -> dict`, `Launcher` that starts
Xvfb + Blender from a job and waits for `hello`), `submit_jobs/software_use_simulation_smoke.slurm`, `tests/test_capture.py`, `tests/test_client.py`.

**Protocol:** `reset {file} → {ok, graph}`; `issue {steps: [UIStep dicts]} → {ok, ticks}` (queued); `tick {} → {ok, t, frame: path, graph,
running: {step index, ticks_left} | null, done: [step results], error: str|null}` — the server runs the due steps, lets one redraw happen
(the capture is taken in the *next* timer callback), composites the cursor, writes `frame_<tick:05d>.png`; `state → {graph}`.

- [ ] Step 1: tests: `read_xwd` on a synthetic 8×4 XWD written by the test; `write_png` round-trips through PIL; `draw_cursor` changes pixels
  only inside a 14×23 box; the client against a thread with a fake socket server (`hello`, `tick` echo).
- [ ] Step 2–4; then the smoke job: reset(donut_materials_start) → issue(plan("add a subdivision surface modifier to the donut")) → 6 ticks → six
  frames, mean pixel > 10, the panel visible. Look at the PNGs.

### Task 6: Engine, fakes, record, CLI

**Files:** Create `swsim/constants.py` (TICK_S 1.2, PRESENT_TICK_S 0.8, CAP_TICKS), `swsim/engine.py` (`SoftwareEngine`), `swsim/fakes.py`
(`FakeBlender` in-process server with a tiny state machine over graph dicts, `FakeUser`, `FakeAssistant`), `swsim/record.py`,
`swsim/rollout.py` (minimal loop: user turn → issue → ticks; no assistant polling yet beyond the fake's empty replies),
`swsim/cli.py` (`python -m swsim run --program P [--fake] --out DIR`, `python -m swsim forms`), `tests/test_engine.py`, `tests/test_rollout.py`.

**Interfaces:** `SoftwareEngine(program, client)`: `issue(sentence) -> IssueResult(text, status succeeded|rejected, feedback dict
{status, command, family, code, message, commands}, sim_t0, sim_t1, ticks, steps, family)`, `idle_tick()`, `frame_bytes(tick)`,
`frame_path(tick)`, `state_text_completed()`, `state_text_planned()`, `progress()`, `graph()`, `inject(spec) -> dict`, `save(path)`.
Record: `record.json` {program, software, conversation: [], moves: [], injections: [], actions: [{i, cmd, kind, t_issue, t_done, status,
feedback}], subgoals (evaluate output + last_true), outcome, ticks, frames_dir}; `states.jsonl` one graph per tick.

- [ ] Step 1: tests with `FakeBlender`: a refused sentence → status rejected, ticks 0; an accepted one → ticks = plan's; a run of
  `blender_donut_materials` with `FakeUser` ends with every sub-goal satisfied on the fake; record keys; `inject({"drop": k})` removes step k.
- [ ] Step 2–4.

### Task 7: Clips and demo videos

**Files:** Create `config/primitive_clips.yaml` (one entry per family: sentence, initial file, extra sentences before, ticks after),
`swsim/clips.py` (`clip_specs()`, `encode(frames, out_mp4, fps)` reusing the coffee loop's `encode_stepped`), `submit_jobs/software_use_simulation_clips.slurm`
(array: clips + 4 demo programs), `tests/test_clips.py`.

- [ ] Step 1: tests: every family has exactly one clip spec; every spec's sentences parse; demo list = the four programs.
- [ ] Step 2–4; run the array on debug MIG; look at every clip's frames (Read tool); fix anchors/timings; re-run what changed.

### Task 8: Error catalogue and injection

**Files:** Create `config/errors/blender.yaml`, `swsim/errors.py` (`load_errors() -> [ErrorSpec(id, words, symptom, kind drop|replace|param,
program, step_match, replacement, visible, sessions)]`, `apply(spec, sentences) -> sentences`), `tests/test_errors.py`.

- [ ] Step 1: tests: ≥ 10 entries; each names an existing program and matches ≥ 1 of its sentences; replacements parse; `apply` changes
  exactly one step; `SoftwareEngine.inject` records it.
- [ ] Step 2–4. Curate from `digitalcoach_blender_diagnosis_raw.md`.

### Task 9: Page

**Files:** Create `page/content.yaml`, `page/build_site.py`, `page/wide.css`, `page/player.js` (copied/adapted from coffee), outputs to
`page/software_use_simulation/`; panel manifest entry; repo `jxb1st/software_use_simulation`.

- [ ] Build; `check_page.py --exp`; Playwright screenshots at 1440 and 390 px; read the page as a stranger; commit, push, enable Pages,
  manifest, live checks (curl loop every 60 s ≤ 10 min).

### Task 10: Logs, README, memory

- [ ] README status/contents/commands; readmelog/resultlog/paperlog entries; memory file for the project; `problem.md` entry for the
  black-screenshot and libcrypto findings.
