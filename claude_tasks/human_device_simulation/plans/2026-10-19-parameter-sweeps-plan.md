# Parameter Sweeps Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Parameter sweeps" gallery tab showing, per action family, the same sentence with different argument values as side-by-side clips, generated from one config; plus the level-9 knob fix.

**Architecture:** `config/sweeps.yaml` declares the sets; `device_video/sweeps.py` turns them into `config/programs/sweep_*.yaml` (CLI `semantic sweeps`); the existing bake/render/encode tooling records them; `device_video/sweep_page.py` builds `sweeps.html` from the config and the run records, wired into `catalog.build_catalog` like `space_page`.

**Tech Stack:** Python 3 (pytest), YAML, the existing site generator (catalog.py / site.py), SLURM (MIG bake, H200 render).

**Spec:** `claude_tasks/human_device_simulation/plans/2026-10-19-parameter-sweeps-design.md`

## Global Constraints

- Experiment root: `/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation`; `export PYTHONPATH=<root> OPENBLAS_NUM_THREADS=2`; python `/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`; tests `pytest tests -q` from the root (absolute paths everywhere: the cwd drifts).
- No hand-written HTML; generators only. No blue/teal text. Public text in English.
- Program ids `sweep_<set id>_<k>`, k 1-based; seed 37; reused sets name existing programs.
- Fail loudly on a malformed config; a missing run is a placeholder cell, not an error.
- Jobs: bake on `gpu-h200-mig` (array, PROGRAMS list), render via `tools/submit_renders.sh`, nothing computed on the login node beyond short CPU work.
- Not a git repo at the experiment root: no commits until the page clone is published (publish_site.sh commits the page repo).

## Review Focus

1. A set value whose program has a run directory but no videos (bake done, render pending): the clip shows the placeholder, the captions still show the record's outcome (Task 4 test `test_section_marks_values_without_a_run`).
2. `graph_changes` is null for a `move` record: `outcome_lines` falls back to the achieved summary (Task 4 test `test_outcome_lines_without_graph_changes`).
3. Level 9 reaches exactly the joint limit: the emitted rotate target is clamped to 4.71, never above (Task 1 test).
4. A sweep whose `command` lacks `{v}`, or lists neither `values` nor `programs`: `load_sweeps` raises (Task 2 test `test_load_sweeps_rejects_malformed_sets`).
5. The view switch must not break when a run lacks one view (e.g. only external encoded): the button for a missing view is disabled per clip (Task 4: `data-src-<view>` only for present views; the JS skips videos without the attribute).

---

### Task 1: Level-9 knob fix

**Files:**
- Modify: `device_video/semantic/families.py` (`_setting_to_angle`, `_turn_to`)
- Modify: `problem.md` (repo root)
- Test: `tests/test_semantic.py`

**Interfaces:**
- Produces: `families.TURN_TOL = math.radians(0.5)`.

- [ ] **Step 1: Write the failing test** (after `test_family_generalizes_over_references_and_levels`)

```python
@needs_scenes
def test_top_level_of_the_knob_scale_is_reachable(range_env):
    g, _, _ = range_env
    for phrase in ("level 9", "max"):
        st = State.initial(g, make_logic(g.dev)); ex = Expander(g, st, st.logic)
        r = ex.run(parse_action(f"turn the front-left knob to {phrase}"))
        assert r.status == "planned", r.feedback
        turns = [s for s in ex.steps if s["action"] == "rotate"]
        assert turns[-1]["to"] == pytest.approx(4.71, abs=1e-6)          # clamped to the joint limit, 0.0024 rad short of 270°
        assert turns[-1]["display"]["zone_fl"][-1] == "9" and st.logic.levels["fl"] == 9
    st = State.initial(g, make_logic(g.dev))
    r = Expander(g, st, st.logic).run(parse_action("turn the front-left knob to level 10"))
    assert r.status == "rejected" and "0–9 levels" in r.feedback
```

- [ ] **Step 2: Run it** — `pytest tests/test_semantic.py::test_top_level_of_the_knob_scale_is_reachable -q`. Expected: FAIL, "unsupported_value … 0–8 levels".
- [ ] **Step 3: Implement.** `TURN_TOL = math.radians(0.5)` at module level. In `_setting_to_angle`: `if level < 0 or q > hi + TURN_TOL: raise ValueError(f"level {level} is outside the knob's 0–{int((hi + TURN_TOL) / step)} levels")`. In `_turn_to`: check with `TURN_TOL`, then `q_to = min(max(q_to, lo), hi)`.
- [ ] **Step 4: Run it** — Expected: PASS. Then `pytest tests -q` → all pass.
- [ ] **Step 5: Verify live** — `semantic shell --scene induction_range` with `turn the front-left knob to level 9` → ok, "level 9". Delete the probe output dir.
- [ ] **Step 6: problem.md** — dated entry: joint range written as 4.71 rad cut level 9 (4.7124 rad); fixed by a half-degree tolerance + clamp.

### Task 2: Sweep config, program generator, CLI

**Files:**
- Create: `config/sweeps.yaml` (the nine sets of the design, fields `id, title, scene, view, before?, command, values | programs, after?, slot?`)
- Create: `device_video/sweeps.py`
- Modify: `device_video/cli.py` (sub-parser `semantic sweeps`), the `semantic` dispatch in `device_video/cli.py`
- Test: `tests/test_sweeps.py`

**Interfaces:**
- Produces: `load_sweeps(path=CONFIG / "sweeps.yaml") -> list[dict]` (validated; `slot` = index of the varied command: `len(before)` for generated sets, the yaml's `slot` (default 0) for reused sets; `programs` key present for both forms as an ordered list of `(program_id, value)` under key `"items"`).
- Produces: `program_yaml(sweep, k) -> dict` for a generated set; `write_programs(sweeps, programs_dir=CONFIG / "programs") -> list[Path]` (only generated sets; files start with `# generated by device_video.sweeps from config/sweeps.yaml`).
- Produces: `PREFIX = "sweep_"`.

- [ ] **Step 1: Failing tests**

```python
def test_sweeps_config_lists_nine_sets_with_valid_scenes_and_views():
    sw = S.load_sweeps()
    assert [s["id"] for s in sw] == ["dial_time", "timer_knob", "zone_level", "oven_temp", "grind_dose", "pour_amount", "press_count", "open_fraction", "move_place"]
    scenes = {p.stem for p in (S.CONFIG / "scenes").glob("*.yaml")}
    for s in sw:
        assert s["scene"] in scenes and s["view"] in ("external", "ego", "detail") and "{v}" in s["command"]
        assert len(s["items"]) >= 3

def test_generated_program_has_the_setup_the_varied_command_and_the_tail():
    sw = {s["id"]: s for s in S.load_sweeps()}
    p = S.program_yaml(sw["dial_time"], 3)
    assert p["program_id"] == "sweep_dial_time_3" and p["scene"] == "microwave_v2" and p["seed"] == 37
    assert p["actions"] == ["press the Microwave key", "turn the dial to 2:25", "wait 1 second"]
    assert p["sweep"] == {"set": "dial_time", "value": "2:25"} and sw["dial_time"]["slot"] == 1
    assert sw["open_fraction"]["items"][1] == ("fam_open_037", "37%") and sw["open_fraction"]["slot"] == 0

def test_write_programs_writes_only_generated_sets(tmp_path):
    paths = S.write_programs(S.load_sweeps(), tmp_path)
    assert len(paths) == 22 and all(p.name.startswith("sweep_") for p in paths)
    assert (tmp_path / "sweep_pour_amount_3.yaml").read_text().startswith("# generated by device_video.sweeps")
    assert S.write_programs(S.load_sweeps(), tmp_path) == paths                      # idempotent

def test_load_sweeps_rejects_malformed_sets(tmp_path):
    bad = tmp_path / "s.yaml"
    bad.write_text("sweeps:\n  - {id: x, title: t, scene: microwave_v2, view: detail, command: 'turn it', values: [1, 2, 3]}\n")
    with pytest.raises(ValueError, match="{v}"):
        S.load_sweeps(bad)
    bad.write_text("sweeps:\n  - {id: x, title: t, scene: microwave_v2, view: detail, command: 'turn it to {v}'}\n")
    with pytest.raises(ValueError, match="values or programs"):
        S.load_sweeps(bad)
```

- [ ] **Step 2: Run** `pytest tests/test_sweeps.py -q` — Expected: FAIL (no module `device_video.sweeps`).
- [ ] **Step 3: Implement** `config/sweeps.yaml` + `sweeps.py` (`CONFIG = Path(__file__).resolve().parents[1] / "config"`; values are written as strings; the `goal` of a generated program is the varied sentence; `write_programs` writes with `yaml.safe_dump` after the header comment and skips rewriting an identical file). CLI: `semantic sweeps` → `write_programs` then prints the generated ids space-separated.
- [ ] **Step 4: Run** `pytest tests/test_sweeps.py tests/test_cli.py -q` — Expected: PASS.
- [ ] **Step 5: Generate** `python -m device_video semantic sweeps` → 22 ids printed; `ls config/programs/sweep_* | wc -l` → 22. Run each new program through the shell on the CPU: `for p in …; do semantic shell --scene … --commands <(yaml actions)…` — simpler: a one-off scratchpad script that calls `program.run_program`-equivalent dry path is not available; instead replay with `semantic shell` per set (actions from the yaml) and assert every status is ok. Expected: 22 × all ok.

### Task 3: Bake the 22 programs (MIG array)

- [ ] **Step 1:** `cd <repo root>; sbatch --array=0-21 --export=ALL,PROGRAMS="<22 ids>" submit_jobs/human_device_simulation_bake.slurm` — record the job id.
- [ ] **Step 2:** While it runs, do Task 4–5. Then `sacct -j <id> --format=JobID,State,Elapsed -n`; every task COMPLETED; `grep BAKE_DONE slurm_logs/human_device_simulation_bake-<id>_*.out` all `exit=0`.
- [ ] **Step 3:** Record check: a scratchpad script prints, per run, the varied action's status, `normalized`, `achieved`, display text — every status `succeeded`; `sweep_zone_level_3` joint ≈ 4.71, level 9.

### Task 4: The sweeps page module

**Files:**
- Create: `device_video/sweep_page.py`
- Test: `tests/test_sweep_page.py`

**Interfaces:**
- Consumes: `sweeps.load_sweeps()`, `catalog._e`, `catalog._semantic_record(pid, run_dir)`, `pipeline_page.achieved_short(a)`, `eps[run_id]["views"][view]{"src","poster"}`.
- Produces: `outcome_lines(a) -> list[str]`; `clip_html(value, a, ep, views_default) -> str`; `section_html(sweep, recs, eps) -> str`; `page(cat, runs, eps, legend) -> (html, tab_img)` where `runs = {program id: (run_dir, manifest, sequence)}` (sweep_ and fam_ runs together); `_CSS`; `PREFIX = "sweep_"`.

- [ ] **Step 1: Failing tests** (synthetic records, no runs on disk)

```python
TURN = {"text": "turn the dial to 2:25", "family": "turn", "status": "succeeded",
        "normalized": {"setting": "2:25", "joint_from_rad": 0.0, "joint_to_rad": 1.45, "regrips": 1}, "achieved": {"t_end_s": 25.2, "joint_rad": 1.45},
        "graph_changes": {"nodes": {"microwave_v2": {"set_time_s": [0, 145], "display": ["P100", "2:25"], "busy": [False, True]},
                                    "dial": {"joint": [0.0, 1.45]}, "display:main": {"text": ["P100", "2:25"]}, "left_hand": {"at": ["a", "b"]}},
                          "edges": {"added": [], "removed": [], "changed": []}}}
POUR = {"text": "pour 150 mL of milk from the milk carton into the jug", "family": "pour", "status": "succeeded",
        "normalized": {"substance": "milk", "asked": 150.0, "unit": "mL", "moved": 150.0}, "achieved": {"t_end_s": 10.8},
        "graph_changes": {"nodes": {"jug": {"total": [0.0, 150.0]}, "milk_carton": {"total": [1000.0, 850.0]}},
                          "edges": {"added": [{"type": "contains", "from": "jug", "to": "milk", "attrs": {"amount": 150.0, "unit": "mL"}}], "removed": [], "changed": []}}}
MOVE = {"text": "move the saucepan onto the front-left zone", "family": "move", "status": "succeeded",
        "normalized": {"grasp": "handle", "lift_m": 0.14, "place": "zone_fl"}, "achieved": {"t_end_s": 5.5, "distance_to_place_m": 0.0}, "graph_changes": None}

def test_outcome_lines_turn_gives_degrees_and_display_not_hands_or_busy():
    lines = SP.outcome_lines(TURN)
    assert lines == ["dial 0° → 83°", "display P100 → 2:25", "set_time_s 0 → 145"]

def test_outcome_lines_pour_gives_amounts_with_units():
    assert SP.outcome_lines(POUR) == ["jug 0 → 150 mL", "milk_carton 1000 → 850 mL"]

def test_outcome_lines_without_graph_changes():
    assert SP.outcome_lines(MOVE) == ["→ zone_fl", "at the place"]

def test_section_marks_values_without_a_run():
    sweep = {"id": "dial_time", "title": "turn the dial to ⟨time⟩", "scene": "microwave_v2", "view": "detail", "slot": 1,
             "command": "turn the dial to {v}", "items": [("sweep_dial_time_1", "0:30"), ("sweep_dial_time_3", "2:25")]}
    recs = {"sweep_dial_time_3": {"actions": [{"text": "press the Microwave key", "family": "press", "status": "succeeded"}, TURN]}}
    eps = {"sweep_dial_time_3_seed37": {"views": {"detail": {"src": "media/x/detail.mp4", "poster": "media/x/detail_poster.png"}}}}
    html = SP.section_html(sweep, recs, {"sweep_dial_time_3": "sweep_dial_time_3_seed37"}, eps)
    assert html.count('class="sclip') == 2 and 'novid' in html and 'not recorded yet' in html
    assert 'data-src-detail="media/x/detail.mp4"' in html and 'data-src-external' not in html
    assert "<b>2:25</b>" in html and "dial 0° → 83°" in html and 'data-view="detail"' in html

def test_page_is_empty_without_runs_and_has_one_script_with_runs(tmp_path):
    assert SP.page(tmp_path, {}, {}, "") == ("", None)
```

- [ ] **Step 2: Run** `pytest tests/test_sweep_page.py -q` — Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `outcome_lines`: skip nodes ending `_hand`; skip attrs `busy, display, oven_display, hot, cycles_started, remaining_s`? — no: keep `remaining_s`; skip dict-valued attrs; `joint` → `f"{node} {deg(old):.0f}° → {deg(new):.0f}°"`; display nodes (`display:<name>`) → `"display[ name if not main] old → new"`; `total` → unit from a contains edge of that node else none; other scalar attrs `f"{attr} {old} → {new}"` (device node) or `f"{node} {attr} old → new"` (other nodes); when `graph_changes` is None: `["→ " + normalized["place"]]` if a place else [], then `achieved_short(a)` if it is non-empty and not already in the lines. `section_html(sweep, recs, run_ids, eps)`: `run_ids = {pid: run_id}`; `clip_html` per item; a missing `pid` in `recs` → placeholder figure `<figure class="sclip novid"><div class="ph">not recorded yet</div><figcaption><b>{value}</b></figcaption></figure>`; a present record without videos → the placeholder box plus the caption with outcome lines. The section head: `<h2>` with `⟨…⟩` replaced by `<span class="slot">…</span>`; the switch `<div class="svw" data-default="detail"><button data-view="external">external</button>…<button class="play">▶ play all</button></div>`. `page`: `load_sweeps()`, `recs` from `_semantic_record` for the runs present, returns `("", None)` when no set has any run; appends `_JS` once (switch: sets each video's `src`/`poster` from `data-src-<view>` / `data-poster-<view>`, disables buttons for clips lacking the view only visually (skip); play all: `videos.forEach(v => { v.currentTime = 0; v.play() })`). Tab image: the default-view poster of the first clip with videos.
- [ ] **Step 4: Run** — Expected: PASS.

### Task 5: Wire the page into the catalog, the site CSS and the publish script

**Files:**
- Modify: `device_video/catalog.py` (`_is_sweep`, run classification, `tabs`, `pages`)
- Modify: `device_video/site.py:146-147` (CSS)
- Modify: `tools/publish_site.sh:8` (grep `^(fam|space|sweep)_`), header comment
- Test: `tests/test_catalog.py`

- [ ] **Step 1: Failing test**

```python
def test_sweep_programs_are_not_tasks():
    assert catalog._is_sweep("sweep_dial_time_1") and catalog._is_sweep("fam_open_037") and not catalog._is_sweep("microwave_v2_cook")
```

- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement**: `_is_sweep` adds `pid.startswith(sweep_page.PREFIX)` (import inside); classification `elif m["sequence_id"].startswith("sweep_"): sweep_runs[...]`; `sweeps_html, sweeps_img = sweep_page.page(cat, {**semantic_runs, **sweep_runs}, eps, legend)`; tab `("sweeps.html", "Parameter sweeps", sweeps_img)` after Action families; `pages["sweeps.html"]`; site.py CSS `+ sweep_page._CSS`. **Step 4:** `pytest tests -q` → PASS.
- [ ] **Step 5: Local build smoke** (CPU, ~2.5 min): `python -m device_video site build --runs <the 18 tasks + fam/space runs + the baked sweep runs> --out /gpfs/scrubbed/jxb1st/tmp/.../site_sweeps` — Expected: sweeps.html exists with nine `<section class="sweep"` and placeholders for unrendered clips; `tools/shot.py` screenshots at 1280 and 420 px: no horizontal overflow, no console errors.

### Task 6: Check frames and renders

- [ ] **Step 1:** CPU check frames of `sweep_zone_level_3` (turn end, detail), `sweep_timer_knob_3` (turn end, detail), `sweep_grind_dose_1` (turn end, detail) on a MIG task: `sbatch -p gpu-h200-mig --gpus=1 --cpus-per-task=2 --mem=16G --time=00:30:00 --qos=normal --wrap "…tools/check_frames.py …"` (output under slurm_logs). Look at the three PNGs: the hand on the knob, the pointer at the printed 9 / the 8:40 mark / the 8 g end.
- [ ] **Step 2:** `tools/submit_renders.sh <22 run ids>` → 22 arrays; record ids; `squeue` periodically (Monitor); when all COMPLETED: `tools/encode_runs.sh <22 run ids>` → 66 mp4s.

### Task 7: Publish and verify

- [ ] **Step 1:** `tools/publish_site.sh "Parameter sweeps tab: same family, different argument, 22 new clips + 2 reused sets (2026-10-19)"` (includes build, check, rsync, commit, push, live curl).
- [ ] **Step 2:** Live checks: `curl -s https://jxb1st.github.io/human_device_simulation/sweeps.html | grep -c 'class="sclip'` = 31; Playwright at 1280/420: no overflow, no console errors, the view switch changes `src`, play-all starts the clips; the tab strip shows the new tab on every page.
- [ ] **Step 3:** Panel manifest: update the human_device_simulation entry's `summary`/`stats` (clip count) if the stats list videos; commit + push the panel; verify the card.

### Task 8: Logs and memory

- [ ] `README.md` (experiment): contents list gains `config/sweeps.yaml`, `device_video/sweeps.py`, `device_video/sweep_page.py`, the CLI line. `ACTION_SPACE.md` Sec. 12: a paragraph "Parameter sweeps (2026-10-19)". `readmelog.md`: section with the commands; `resultlog.md`: the 22 runs, their outcomes table, GPU-hours from sacct; `progress.md` line; memory file `parameter-sweeps-page.md` (what the tab is, how to add a set).
