# Coffee exemplar, plan 1 of 3 — continuous effects and the effect close-up camera

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every continuous argument on the coffee station (a volume, an angle, a distance) drives a per-frame visible change,
framed by a camera that looks at the thing changing, with the visibility and the difference between neighbouring values measured.

**Architecture:** The executor attaches `level` entries (fill id, from, to, capacity) to the steps that move liquid; the motion
compiler turns them into timed `level` events and also writes a subject-framing camera track; `fx.level_keys` turns level events
into Z-scale keyframes that `bake_run.py` applies to one scalable fill mesh per container; a Workbench "visibility probe" renders a
check frame with and without the human and reports the visible fraction of the effect mesh; an `effect_diff` tool compares end
frames of neighbouring sweep values. `open … to 30°` / `to 6 cm` are parsed as angles and lengths.

**Tech Stack:** Python 3 (numpy, scipy, PyYAML, pytest), Blender 4.5 headless (bmesh, constraints, keyframes, Workbench), SLURM
MIG jobs for bakes and check frames. No GPU render in this plan (plan 3 renders).

**Spec:** `claude_tasks/human_device_simulation/plans/2026-10-19-coffee-machine-exemplar-design.md` (Parts B and C; Part D's
sweep sets `pour_small` and `wand_angle` are used here as the proof). Plans 2 and 3 follow.

## Global Constraints

- Experiment root `E=/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation`; Python
  `PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`; Blender
  `BL=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender`. Every command: `cd $E && export PYTHONPATH=$E
  OPENBLAS_NUM_THREADS=2`. Absolute paths everywhere (the shell cwd drifts between calls).
- Tests: `$PY -m pytest tests -q` must stay green (344 pass today); scene-dependent tests use the existing `needs_scenes` marker.
- No computation on the login node beyond short CPU work: Blender builds (props, scene), bakes and check frames run inside a
  MIG job (`sbatch -p gpu-h200-mig --gpus=1 --cpus-per-task=2 --mem=16G --time=00:40:00 --qos=normal --account=embodied3d
  -J human_device_simulation_build -o slurm_logs/%x-%j.out -e slurm_logs/%x-%j.err --wrap "…"` from the repo root
  `/gpfs/projects/embodied3d/jianxu/interactive_model`). Heredocs containing backticks are quoted (`<<'EOF'`).
- The experiment root is not a git repository: "commit" steps are ledger lines, not git commands. Nothing is pushed in this plan.
- Existing conventions stay: step dicts and their field names (`motion.py` survey 2026-10-19), `state_fx` for show / hide caps,
  `fx_<pid>_pour` streams, `Targets.ARRAYS`, `trajectory.npz` arrays, `render_run.py` view → camera dict.
- Anti-goals from the spec: nothing authored per value; a camera that shows the hand while the effect is hidden; quantized
  effects.

## Review Focus

1. A pour that is capped by the destination's room (asked 300 mL, 120 mL fits): the level event must end at the fitted amount,
   not the asked one — test in Task 4.
2. Two pours into the same container inside one program: the second level event must start where the first ended, and the
   fill keyframes must not jump back to zero between them — test in Task 2 (`level_keys`) and Task 4.
3. A subject anchor that belongs to a moving prop (the jug being filled while it stands at `jug_place`): the camera must frame
   the anchor's position at the step's time, not the prop's home — test in Task 6.
4. `open the hopper lid to 90°` beyond the lid's 63° travel, and `pull out the drip tray to 20 cm` beyond 12 cm: refused with
   the travel in the message, never clamped silently — test in Task 1.
5. A check frame where the effect mesh is fully outside the camera's view (0 pixels with and without the body): visibility must
   be reported as 0 with a reason, not a division by zero — test in Task 7.

---

### Task 1: Angles and lengths as `open` / `close` arguments

**Files:**
- Modify: `device_video/semantic/quantities.py` (after `parse_fraction`, ~line 93)
- Modify: `device_video/semantic/families.py::_open_close` (~line 420–447) and the open/close regexes in `_PATTERNS` (~line 72–94)
- Test: `tests/test_quantities_continuous.py` (new), `tests/test_semantic.py` (append)

**Interfaces:**
- Produces: `quantities.parse_angle(text) -> float` (radians; accepts "30°", "30 degrees", "30 deg", "0.5 rad", "a quarter turn" = π/2; raises `ValueError` otherwise), `quantities.parse_length(text) -> float` (metres; accepts "6 cm", "120 mm", "0.1 m", "4 in"; raises `ValueError`). `ActionResult.normalized` of open/close gains `"opening_rad"` (hinge) or `"opening_m"` (slide) and keeps `"opening_frac"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_quantities_continuous.py
import math, pytest
from device_video.semantic import quantities as Q

def test_parse_angle_degrees_and_radians():
    assert Q.parse_angle("30°") == pytest.approx(math.radians(30))
    assert Q.parse_angle("45 degrees") == pytest.approx(math.radians(45))
    assert Q.parse_angle("0.5 rad") == pytest.approx(0.5)
    assert Q.parse_angle("a quarter turn") == pytest.approx(math.pi / 2)

def test_parse_angle_rejects_non_angles():
    with pytest.raises(ValueError):
        Q.parse_angle("60%")

def test_parse_length_units():
    assert Q.parse_length("6 cm") == pytest.approx(0.06)
    assert Q.parse_length("120 mm") == pytest.approx(0.12)
    assert Q.parse_length("0.1 m") == pytest.approx(0.1)
    with pytest.raises(ValueError):
        Q.parse_length("halfway")
```

```python
# tests/test_semantic.py (append; uses the existing needs_scenes and _expander helpers)
@needs_scenes
def test_open_to_an_angle_and_a_length():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("open the hopper lid to 30°"))
    assert r.status == "planned" and r.normalized["opening_rad"] == pytest.approx(math.radians(30), abs=1e-6)
    assert r.normalized["opening_frac"] == pytest.approx(math.radians(30) / 1.1, abs=1e-3)      # the lid opens to 1.1 rad (63°)
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("pull out the drip tray to 6 cm"))
    assert r.status == "planned" and r.normalized["opening_m"] == pytest.approx(0.06) and r.normalized["opening_frac"] == pytest.approx(0.5)

@needs_scenes
def test_open_beyond_the_travel_is_refused_with_the_travel():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("open the hopper lid to 90°"))
    assert r.status == "rejected" and "63°" in r.feedback
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("pull out the drip tray to 20 cm"))
    assert r.status == "rejected" and "12 cm" in r.feedback
```

- [ ] **Step 2: Run them to verify they fail**

Run: `$PY -m pytest tests/test_quantities_continuous.py tests/test_semantic.py -k "angle or length or travel" -q`
Expected: FAIL — `AttributeError: module … has no attribute 'parse_angle'`; the semantic tests fail on `opening_rad` KeyError or a parse error for "30°".

- [ ] **Step 3: Implement `parse_angle` and `parse_length` in `quantities.py`**

Reuse `parse_number`; unit tables `ANGLE_UNITS = {"°": 1, "deg": 1, "degree": 1, "degrees": 1, "rad": 180/π}` (store degrees → radians) and `LENGTH_UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "inch": 0.0254}`; "a quarter turn" / "half a turn" / "a full turn" via `parse_extent`'s word table.

- [ ] **Step 4: Extend `_open_close` in `families.py`**

Order of interpretation of the `frac` group: `parse_fraction` → else `parse_angle` (hinge only; a slide part gets the refusal "the drip tray slides, give a distance") → else `parse_length` (slide only). Angle: `q_to = closed + sign(open − closed) · angle`; length likewise in metres; out of travel → `_Reject("unsupported_value", f"{name} opens to {travel}")` with the travel printed as `63°` or `12 cm`. Fill `normalized["opening_rad"|"opening_m"]` and `normalized["opening_frac"] = (q_to − closed)/(open − closed)`. Keep the regex accepting `to <anything>`.

- [ ] **Step 5: Run the tests**

Run: `$PY -m pytest tests/test_quantities_continuous.py tests/test_semantic.py -q`
Expected: PASS (all, including the existing fraction tests).

- [ ] **Step 6: Record** — ledger line `Task 1: complete (tests: … → N passed)`.

---

### Task 2: `fx.level_keys` — level events to scale and offset keyframes

**Files:**
- Modify: `device_video/fx.py` (append)
- Test: `tests/test_level_keys.py` (new)

**Interfaces:**
- Consumes: level event dicts as the compiler will emit them (Task 4): `{"type": "level", "id": "fx_jug_fill", "t0": 10.0, "t1": 12.5, "v0": 0.0, "v1": 150.0, "capacity": 350.0, "height_m": 0.084, "carries": ["fx_jug_foam"]}`.
- Produces: `fx.level_keys(events, object_names, fps) -> {object_name: {"scale_z": [(frame, s)], "loc_dz": [(frame, dz)]}}` — for the fill object (every object whose name matches `.<id>` exactly as `state_fx_keys` matches) `scale_z = max(v, 0)/capacity` keyed at `round(t0·fps)` and `round(t1·fps)` (LINEAR between, held outside), and for each carried object `loc_dz = (scale_z − 1)·height_m` at the same frames. Objects named by no event are absent. An id with no object → `KeyError`. Events of one id are applied in time order; a later event's `v0` is taken as given (the caller guarantees continuity).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_level_keys.py
import pytest
from device_video.fx import level_keys

NAMES = ["prop.jug", "prop.jug.fx_jug_fill", "prop.jug.fx_jug_foam", "prop.cup", "prop.cup.fx_cup_fill"]

def _ev(id, t0, t1, v0, v1, cap=350.0, h=0.084, carries=("fx_jug_foam",)):
    return {"type": "level", "id": id, "t0": t0, "t1": t1, "v0": v0, "v1": v1, "capacity": cap, "height_m": h, "carries": list(carries)}

def test_fill_scales_between_the_event_frames():
    keys = level_keys([_ev("fx_jug_fill", 10.0, 12.5, 0.0, 175.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["scale_z"] == [(300, 0.0), (375, 0.5)]
    assert keys["prop.jug.fx_jug_foam"]["loc_dz"] == [(300, pytest.approx(-0.084)), (375, pytest.approx(-0.042))]
    assert "prop.cup.fx_cup_fill" not in keys

def test_second_pour_continues_from_the_first():
    keys = level_keys([_ev("fx_jug_fill", 10.0, 11.0, 0.0, 30.0), _ev("fx_jug_fill", 20.0, 21.0, 30.0, 50.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["scale_z"] == [(300, 0.0), (330, pytest.approx(30 / 350)), (600, pytest.approx(30 / 350)), (630, pytest.approx(50 / 350))]

def test_unknown_object_raises():
    with pytest.raises(KeyError):
        level_keys([_ev("fx_bowl_fill", 0, 1, 0, 1)], NAMES, 30)

def test_other_event_types_are_ignored():
    assert level_keys([{"type": "state_fx", "id": "fx_cup_crema", "t": 1.0}], NAMES, 30) == {}
```

- [ ] **Step 2: Run to verify failure** — `$PY -m pytest tests/test_level_keys.py -q` → FAIL `ImportError: cannot import name 'level_keys'`.
- [ ] **Step 3: Implement `level_keys` in `fx.py`** (pure Python; object matching copied from `state_fx_keys`'s regex).
- [ ] **Step 4: Run** → PASS. Also `$PY -m pytest tests/test_bake_events.py -q` → PASS (unchanged).
- [ ] **Step 5: Record.**

---

### Task 3: One scalable fill mesh per container (props and device), rebuilt on MIG

**Files:**
- Modify: `blender/build_props.py` (`fills` → `fill_column`; jug ~205, cup ~227, glass ~266, water_pitcher ~332)
- Modify: `blender/build_coffee_machine.py` (`water_tank.fx_tank_fill_{1..3}` ~241–243 → one `fx_tank_fill`; hopper beans heaps ~155–157 → one `object.fx_hopper_fill` — the hopper itself becomes a prop in plan 2, so the heap is temporary here and moves with it)
- Modify: `device_video/semantic/device_logic.py::CoffeeMachineLogic.state_fx_for` (~683–734): drop the `fx_<cid>_fill_k` branches for cup, glass, jug, water_tank, water_pitcher, hopper; keep crema / milk / foam / ice / grounds / puck / beans-in-bag ids.
- Test: `tests/test_props_coffee.py` (modify `test_props_blend_lists_fill_meshes`), `tests/test_coffee_logic.py` (append)

**Interfaces:**
- Produces: in `build_props.py`, `fill_column(parent, pid, r, z0, z1, material, suffix="fill") -> obj` creating `prop.<pid>.fx_<pid>_<suffix>` whose mesh spans z ∈ [0, z1−z0] in its own frame with the object located at z0 (so Z scale grows from the inner bottom) and a custom property `obj["height_m"] = z1 − z0`. Containers: jug (r 0.036, 0.006–0.090), cup (0.0265, 0.004–0.060), glass (as today's radius, bottom–top), water_pitcher (as today). Measured JSON `fx_objects` lists `fx_jug_fill`, `fx_cup_fill`, `fx_glass_fill`, `fx_water_pitcher_fill`, `fx_tank_fill`, `fx_hopper_fill`, and no `_k` fill names. `measured[pid]["fill"] = {"height_m": …, "capacity": <LEDGER_SPEC capacity>}` is NOT written here: capacities stay in `LEDGER_SPEC`; heights are read from the measured JSON by Task 4 (`measured["fills"] = {"fx_jug_fill": 0.084, …}`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_props_coffee.py (replace test_props_blend_lists_fill_meshes)
def test_props_blend_lists_single_fill_meshes():
    m = _measured()                                      # existing helper that skips without props.measured.json
    fx = set(m["fx_objects"])
    assert {"fx_jug_fill", "fx_cup_fill", "fx_glass_fill", "fx_water_pitcher_fill"} <= fx
    assert not [x for x in fx if re.fullmatch(r"fx_\w+_fill_\d+", x)]
    assert m["fills"]["fx_jug_fill"] == pytest.approx(0.084, abs=1e-3)
```

```python
# tests/test_coffee_logic.py (append)
def test_fill_meshes_are_no_longer_switched_by_state_fx():
    s = Session("coffee_machine")
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug"))
    ids = [x for st in s.ex.steps for x in st.get("state_fx", [])]
    assert not [x for x in ids if "_fill_" in x]
```

- [ ] **Step 2: Run to verify failure** — `$PY -m pytest tests/test_props_coffee.py tests/test_coffee_logic.py -k "fill" -q` → FAIL (`fx_jug_fill` missing; state_fx still lists `fx_jug_fill_1`).
- [ ] **Step 3: Implement `fill_column` and use it for the four props; write `measured["fills"]`; one `fx_tank_fill` and `fx_hopper_fill` in the device builder; drop the `_fill_k` branches in `state_fx_for`.**
- [ ] **Step 4: Rebuild props and the device and the scene inside one MIG job**

Run (repo root): `sbatch … --wrap "cd $E && export PYTHONPATH=$E && $BL -b --python blender/build_props.py -- --out-blend /gpfs/scrubbed/jxb1st/human_device/assets/processed/props/props.blend --measured /gpfs/scrubbed/jxb1st/human_device/assets/processed/props/props.measured.json && $BL -b --python blender/build_coffee_machine.py -- <the args the file's docstring gives> && $PY -m device_video.coffee_machine yaml --measured <measured json> --out config/devices/coffee_machine.yaml && $PY -m device_video build --scene coffee_machine"` (read each script's `--help` / docstring for the exact flags before submitting).
Expected: job COMPLETED; `outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json` newer than the job start; `grep -c fx_jug_fill_ props.measured.json` → 0.
- [ ] **Step 5: Run** `$PY -m pytest tests/test_props_coffee.py tests/test_coffee_logic.py tests/test_coffee_machine.py tests/test_scene_graph.py -q` → PASS.
- [ ] **Step 6: Record** (job id, elapsed).

---

### Task 4: Level entries on steps → timed level events → bake keyframes

**Files:**
- Modify: `device_video/semantic/device_logic.py` (`CoffeeMachineLogic`: new `FILL = {cid: fill id}` for cup / glass / jug / water_tank / water_pitcher / hopper, `fill_height(cid)` read once from `props.measured.json["fills"]` (device fills from the device yaml), `level_entry(cid, v0, v1) -> dict`, `on_pour` unchanged signature; `wait_plan` chunks gain `"level": [entries]` for the shot destination, the hot-water target and the tank; `levels_initial() -> [entries]` for non-empty starts)
- Modify: `device_video/semantic/families.py::_pour` (~609–670: `step["level"] = [...]` from the ledger before / after), `fam_wait` (copy the chunk's `level`), `Session.__init__` settle step (`level` = `logic.levels_initial()`)
- Modify: `device_video/motion.py::compile()` (~775–794: `step["level"]` → events `{"type": "level", "id", "t0", "t1", "v0", "v1", "capacity", "height_m", "carries"}` with `t0, t1` = the pour's tilt-hold interval `(t[idx_t], t[idx_h])` from `act_pour`, or `(t_start, t_end)` for any other action), `act_pour` stores `ev["t_pour0"], ev["t_pour1"]`
- Modify: `blender/bake_run.py` (after step 2a: `level_keys(events, names, fps)` → `obj.scale[2]` keys with LINEAR interpolation and `obj.location[2] = base + dz` keys for carried objects; before the first key the fill is at its initial scale)
- Modify: `device_video/run.py::file_hash` extra files: no change (new runs only) — but add `fx.py` to `inputs_hash` (~161–165) so a changed level logic re-bakes.
- Test: `tests/test_coffee_logic.py` (append), `tests/test_pour.py` (append), `tests/test_motion_m3.py` (append)

**Interfaces:**
- Produces: `CoffeeMachineLogic.level_entry(cid, v0, v1) -> {"id": "fx_jug_fill", "v0", "v1", "capacity": 350.0, "height_m": 0.084, "carries": ["fx_jug_foam"]}` (carries from `CARRIES = {"jug": ["fx_jug_foam"], "cup": ["fx_cup_crema", "fx_cup_milk"], …}`); a step may carry `"level": [entry, …]`; `Targets.events` contains `level` events; `bake_run.py` keys them.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_coffee_logic.py (append)
def test_pour_step_carries_a_level_entry_with_the_fitted_amount():
    s = Session("coffee_machine")
    _ok(s.step("pour 30 mL of milk from the milk carton into the jug"))
    lv = s.ex.steps[-1]["level"]
    assert [(e["id"], e["v0"], e["v1"], e["capacity"]) for e in lv] == [("fx_jug_fill", 0.0, 30.0, 350.0)]
    _ok(s.step("pour 20 mL of milk from the milk carton into the jug"))
    assert (s.ex.steps[-1]["level"][0]["v0"], s.ex.steps[-1]["level"][0]["v1"]) == (30.0, 50.0)
    _ok(s.step("pour 400 mL of milk from the milk carton into the jug"))         # only 300 fits
    assert s.ex.steps[-1]["level"][0]["v1"] == pytest.approx(350.0)

def test_shot_wait_chunks_carry_cup_levels():
    s = Session("coffee_machine")
    for c in ("move the portafilter into the grinder cradle", "wait 9 seconds", "move the portafilter back where it was",
              "move the tamper onto the portafilter", "move the tamper back where it was", "move the portafilter into the group head",
              "move the glass under the group head", "press the 2 CUP key"):
        _ok(s.step(c))
    _ok(s.step("wait 30 seconds"))
    lv = [e for st in s.ex.steps if st["action"] == "idle" for e in st.get("level", []) if e["id"] == "fx_glass_fill"]
    assert lv and lv[-1]["v1"] == pytest.approx(60.0, abs=1.0) and lv[0]["v0"] == 0.0
```

```python
# tests/test_pour.py (append, same skip marker and run helper as test_pour_compiles_and_returns_home)
def test_pour_level_event_spans_the_tilt_hold():
    tg = _compile_program_with(["pour 150 mL of milk from the milk carton into the jug"])    # helper as in the existing test
    ev = [e for e in tg.events if e["type"] == "level"]
    st = [e for e in tg.events if e["type"] == "step" and e["action"] == "pour"][0]
    assert len(ev) == 1 and st["t_start"] < ev[0]["t0"] < ev[0]["t1"] < st["t_end"]
    assert ev[0]["t1"] - ev[0]["t0"] == pytest.approx(st["pour_s"], abs=0.02)
```

- [ ] **Step 2: Run to verify failure** — `$PY -m pytest tests/test_coffee_logic.py tests/test_pour.py -k "level" -q` → FAIL (`KeyError: 'level'`).
- [ ] **Step 3: Implement** the logic entries, the step fields in `families.py`, the event conversion in `motion.py`, the keys in `bake_run.py`, `fx.py` in `inputs_hash`.
- [ ] **Step 4: Run** `$PY -m pytest tests -q` → all pass (expect ≈ 355).
- [ ] **Step 5: Bake one program on MIG to see the keys applied**

Run: `sbatch --array=0-0 --export=ALL,PROGRAMS="coffee_latte" submit_jobs/human_device_simulation_bake.slurm`, then `$PY - <<'EOF'` reading `outputs/human_device_simulation/runs/coffee_latte_seed37/targets.json` and printing the `level` events.
Expected: events for `fx_jug_fill` (0 → 150), `fx_cup_fill` during the shot (0 → 60) and the milk pour (60 → 180 on `fx_cup_fill`, foam carried); `bake_run.log` has no KeyError.
- [ ] **Step 6: Record.**

---

### Task 5: Pour stream and hold proportional to the amount (synchronised with the level)

**Files:**
- Modify: `device_video/semantic/families.py::_pour` (`pour_s = round(moved / POUR_RATE[unit], 2)` minimum 0.5 s; the `1.0 +` lead is dropped so the stream and the level event coincide), `display.py::_effective_time` for pour unchanged.
- Test: `tests/test_coffee_logic.py` (append)

- [ ] **Step 1: Failing test**

```python
def test_pour_hold_is_proportional_to_the_amount():
    s = Session("coffee_machine")
    _ok(s.step("pour 30 mL of milk from the milk carton into the jug")); a = s.ex.steps[-1]["pour_s"]
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug")); b = s.ex.steps[-1]["pour_s"]
    assert a == pytest.approx(0.5) and b == pytest.approx(2.5)
```

- [ ] **Step 2: Run** → FAIL (today `a == 1.5`, `b == 3.5`).
- [ ] **Step 3: Implement** (one line + the minimum).
- [ ] **Step 4: Run** `$PY -m pytest tests -q` → PASS; `tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically` must still pass (it only compares non-coffee scenes).
- [ ] **Step 5: Record.**

---

### Task 6: The effect close-up camera (subject framing)

**Files:**
- Modify: `config/scenes/coffee_machine.yaml` `cameras.detail` → `{mode: subject, lens_mm: 50, default: {container: {offset_m: [0.30, -0.30, 0.28], look_offset_m: [0, 0, 0.02]}, control: {offset_m: [0.22, -0.28, 0.12], look_offset_m: [0, 0, 0]}, part: {offset_m: [0.35, -0.35, 0.20], look_offset_m: [0, 0, 0]}}, poses: {jug_place: {...}, cup_place: {...}, hot_water_place: {...}, scale_place: {...}, tray_lip: {...}, tank_handle: {...}, wand_grip: {...}}}` (the builder sets the numbers inside the rule: subject in the central third, 40° above a rim, lens on the side opposite the acting hand)
- Modify: `device_video/semantic/families.py`: every emitted step gets `"subject": <anchor>` (`_emit` default: `step.get("subject") or step.get("over") or step.get("anchor") or step.get("target") or step.get("place")`), `kind` of the subject (`container` / `control` / `part` / `place`) in `"subject_kind"`
- Modify: `device_video/motion.py`: `subject_track(steps, anchor_pos, cfg, t, hand_side) -> (cam_pos (n,3), cam_look (n,3))` pure function (per step: pose = cfg.poses[anchor] or cfg.default[kind]; mirrored in x about the subject when the step's hand is left; held over the step; min-jerk blend over 0.5 s at boundaries; a step without a subject keeps the previous pose); `_Compiler.compile()` calls it when `scene["cameras"]["detail"].get("mode") == "subject"` and stores `cam_pos`, `cam_look` in `Targets` (`ARRAYS` + `save`/`load`)
- Modify: `blender/assemble_scene.py` (~184–221): in subject mode create empties `cam.detail.pos.S` / `cam.detail.look.S` and the camera's `COPY_LOCATION follow_S` + `TRACK_TO track_S`; no R/L rigs
- Modify: `blender/bake_targets.py` (~171–194): in subject mode key the two empties' locations from `cam_pos` / `cam_look` at every sample (LINEAR); skip the hand-switch keys
- Test: `tests/test_camera_track.py` (new, pure), `tests/test_motion.py` (append: save/load roundtrip includes the two arrays)

- [ ] **Step 1: Failing tests**

```python
# tests/test_camera_track.py
import numpy as np, pytest
from device_video.motion import subject_track

CFG = {"mode": "subject", "lens_mm": 50, "default": {"container": {"offset_m": [0.3, -0.3, 0.28], "look_offset_m": [0, 0, 0.02]}}, "poses": {}}
ANCH = {"jug_place": np.array([0.2, 0.3, 0.95]), "cup_place": np.array([-0.1, 0.3, 0.92])}

def _steps():
    return [{"id": "a", "t_start": 0.0, "t_end": 2.0, "hand": "right", "subject": "jug_place", "subject_kind": "container"},
            {"id": "b", "t_start": 2.0, "t_end": 4.0, "hand": "left", "subject": "cup_place", "subject_kind": "container"}]

def test_camera_holds_the_pose_over_a_step_and_mirrors_for_the_left_hand():
    t = np.arange(0, 4.01, 0.01)
    pos, look = subject_track(_steps(), ANCH, CFG, t, None)
    assert pos[50] == pytest.approx(ANCH["jug_place"] + [0.3, -0.3, 0.28]) and look[50] == pytest.approx(ANCH["jug_place"] + [0, 0, 0.02])
    assert pos[350] == pytest.approx(ANCH["cup_place"] + [-0.3, -0.3, 0.28])          # left hand: the lens goes to the right side

def test_blend_is_half_a_second_and_monotone():
    t = np.arange(0, 4.01, 0.01)
    pos, _ = subject_track(_steps(), ANCH, CFG, t, None)
    assert pos[199] == pytest.approx(pos[150]) and pos[251] == pytest.approx(pos[300])
    x = pos[200:251, 0]; assert np.all(np.diff(x) <= 1e-9)                               # moves from jug x to cup x without overshoot

def test_step_without_subject_keeps_the_previous_pose():
    steps = _steps(); steps[1] = {"id": "b", "t_start": 2.0, "t_end": 4.0, "hand": "left"}
    t = np.arange(0, 4.01, 0.01); pos, _ = subject_track(steps, ANCH, CFG, t, None)
    assert pos[380] == pytest.approx(pos[100])
```

- [ ] **Step 2: Run** → FAIL `ImportError: subject_track`.
- [ ] **Step 3: Implement `subject_track`, wire it into `compile()` and `Targets`, the assembler and the bake.** Review-focus 3: `anchor_pos` passed to `subject_track` is built per step from `self.anchor(name)` at the step's cursor (moving parts) and, for `prop_home.<id>` / `on_object` anchors, from the prop's pose at `t_start`.
- [ ] **Step 4: Run** `$PY -m pytest tests/test_camera_track.py tests/test_motion.py -q` → PASS; rebuild the scene on MIG (assembler changed) and bake `coffee_latte` again (bake slurm); `trajectory.npz` has `cam.detail` differing between frames of the milk pour and the shot.
- [ ] **Step 5: Check frames on MIG** for `coffee_latte_seed37`: `pour_milk_carton:detail:0.9`, `wait_…shot…:detail:0.9`, `pour_jug:detail:0.9` (ids from `targets.json`) → look at the PNGs: the jug / glass fill is in the central third and not behind the forearm. Adjust `poses` if not (config only).
- [ ] **Step 6: Record** (job ids; which poses were tuned).

---

### Task 7: Visibility probe (Workbench, with and without the body)

**Files:**
- Create: `blender/visibility_probe.py` (Blender script: `-- --run-dir --frame --view --subject <fx object name substring> --out <json>`; sets `scene.render.engine = "BLENDER_WORKBENCH"`, `shading.light = "FLAT"`, `shading.color_type = "OBJECT"`, every object's `color` grey, the subject object(s) pure green `(0, 1, 0, 1)` with `hide_render = False` forced for the frame, renders at the profile size to `<out>_with.png`; then hides the rig (`Human*`, `IK_*`) and every prop attached at that frame (from `targets.json` attach/detach events) and renders `<out>_without.png`; writes the JSON from `device_video.visibility.report`)
- Create: `device_video/visibility.py`: `green_mask(png_path) -> np.ndarray[bool]` (G > 200 and R, B < 80), `ratio(mask_with, mask_without) -> dict` (`{"visible_px", "unoccluded_px", "ratio", "bbox": [x0, y0, x1, y1] | None, "reason": None | "subject not in view"}`; ratio 0.0 with the reason when `unoccluded_px == 0`), `report(with_png, without_png) -> dict`
- Modify: `tools/check_frames.py`: new flag `--visibility <subject substring>` applied to every job; after the normal frame it runs the probe (CPU, same job) and prints `"<sid> <view> frame F visibility=0.63 (812/1290 px)"`, appending to `chk_<run>/visibility.json`
- Test: `tests/test_visibility.py` (new, synthetic arrays and PNGs via PIL)

- [ ] **Step 1: Failing tests**

```python
# tests/test_visibility.py
import numpy as np
from PIL import Image
from device_video.visibility import green_mask, ratio, report

def _png(tmp_path, name, arr):
    p = tmp_path / name; Image.fromarray(arr.astype(np.uint8)).save(p); return p

def test_ratio_counts_green_pixels_with_and_without():
    w = np.zeros((10, 10), bool); w[2:6, 2:6] = True            # 16 visible
    wo = np.zeros((10, 10), bool); wo[2:8, 2:8] = True          # 36 unoccluded
    r = ratio(w, wo)
    assert (r["visible_px"], r["unoccluded_px"], r["ratio"], r["bbox"]) == (16, 36, 16 / 36, [2, 2, 7, 7])

def test_subject_out_of_view_reports_zero_with_a_reason():
    r = ratio(np.zeros((4, 4), bool), np.zeros((4, 4), bool))
    assert r["ratio"] == 0.0 and r["reason"] == "subject not in view"

def test_green_mask_from_png(tmp_path):
    arr = np.full((4, 4, 3), 120); arr[1, 1] = (0, 255, 0); arr[2, 2] = (30, 230, 40)
    assert green_mask(_png(tmp_path, "a.png", arr)).sum() == 2

def test_report_reads_both_pngs(tmp_path):
    a = np.full((4, 4, 3), 120); a[1, 1] = (0, 255, 0)
    b = a.copy(); b[2, 2] = (0, 255, 0)
    assert report(_png(tmp_path, "w.png", a), _png(tmp_path, "wo.png", b))["ratio"] == 0.5
```

- [ ] **Step 2: Run** → FAIL `ModuleNotFoundError: device_video.visibility`.
- [ ] **Step 3: Implement `visibility.py`, the Blender probe, the `check_frames.py` flag.**
- [ ] **Step 4: Run** `$PY -m pytest tests/test_visibility.py -q` → PASS.
- [ ] **Step 5: Probe on MIG**: `tools/check_frames.py coffee_latte_seed37 pour_milk_carton:detail:0.95 --visibility fx_jug_fill` (inside the usual MIG wrap).
Expected: the log line prints a ratio; `visibility.json` has `ratio ≥ 0.5` for the jug at the end of the pour (otherwise tune `poses.jug_place` and re-bake; record the final value).
- [ ] **Step 6: Record.**

---

### Task 8: `effect_diff` — neighbouring values must differ in the effect view

**Files:**
- Modify: `device_video/visibility.py` (append `frame_diff(a_png, b_png, bbox) -> float` mean absolute difference over RGB inside the bbox, in 0–1 units; `bbox=None` → whole frame)
- Create: `tools/effect_diff.py` (`<png_a> <png_b> [--bbox x0 y0 x1 y1 | --bbox-from visibility.json]` prints `diff=0.0423 (threshold 0.0314)` and exits 1 below 8/255)
- Test: `tests/test_visibility.py` (append)

- [ ] **Step 1: Failing test**

```python
def test_frame_diff_inside_bbox(tmp_path):
    a = np.full((10, 10, 3), 100); b = a.copy(); b[2:4, 2:4] = 200
    pa, pb = _png(tmp_path, "a.png", a), _png(tmp_path, "b.png", b)
    from device_video.visibility import frame_diff
    assert frame_diff(pa, pb, [2, 2, 3, 3]) == pytest.approx(100 / 255)
    assert frame_diff(pa, pb, None) == pytest.approx(4 * 100 / 255 / 100)
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Record.**

---

### Task 9: Proof on two sweep sets (bake + check frames + visibility + difference, no GPU render)

**Files:**
- Modify: `config/sweeps.yaml`: add `pour_small` (scene coffee_machine, view detail, command `pour {v} of milk from the milk carton into the jug`, values `["30 mL", "50 mL", "100 mL"]`, note) and `wand_angle` (view detail, command `swing out the steam wand to {v}`, values `["20°", "40°", "55°"]`, note "the wand swings to 57°"); keep the nine existing sets.
- Create: `tools/visibility_report.py <run_id>…` — for each run reads `targets.json`, picks every step that has a `level` event or a `pull|push|rotate` action, forms `check_frames` jobs `<sid>:detail:1.0` with `--visibility <fill id or part object>` and writes `outputs/human_device_simulation/checks/visibility_<date>.md` (run · step · subject · ratio · ok/FAIL). Runs inside a MIG job.
- Test: `tests/test_sweeps.py` (append: the two sets load and generate 6 programs with the expected sentences)

- [ ] **Step 1: Failing test**

```python
def test_plan1_sweep_sets_generate_their_programs():
    sw = {s["id"]: s for s in load_sweeps()}
    assert [v for _, v in sw["pour_small"]["items"]] == ["30 mL", "50 mL", "100 mL"]
    assert program_yaml(sw["wand_angle"], 3)["actions"] == ["swing out the steam wand to 55°", "wait 1 second"]
```

- [ ] **Step 2: Run** → FAIL (KeyError). **Step 3: Add the sets; `$PY -m device_video semantic sweeps`** → 28 program files (22 + 6), the 6 new ids printed. **Step 4: Run** → PASS; `$PY -m pytest tests -q` green.
- [ ] **Step 5: Bake the six on MIG**: `sbatch --array=0-5 --export=ALL,PROGRAMS="sweep_pour_small_1 sweep_pour_small_2 sweep_pour_small_3 sweep_wand_angle_1 sweep_wand_angle_2 sweep_wand_angle_3" submit_jobs/human_device_simulation_bake.slurm` → 6 COMPLETED; records' outcome lines show `jug 0 → 30 / 50 / 100 mL` and `steam_wand 0° → 20° / 40° / 55°`.
- [ ] **Step 6: Visibility report on MIG**: `tools/visibility_report.py sweep_pour_small_{1,2,3}_seed37 sweep_wand_angle_{1,2,3}_seed37`.
Expected: every row `ratio ≥ 0.50`. A failing row → adjust that subject's pose in `cameras.detail.poses`, re-bake the run, repeat (record each change).
- [ ] **Step 7: Difference**: `tools/effect_diff.py` on the end-frame PNGs (`chk_<run>/run/frames/preview/detail/frame_<last>.png`) of (30, 50), (50, 100) mL and (20, 40), (40, 55)° with `--bbox-from` the visibility json.
Expected: every pair `diff ≥ 0.0314`. Record the four numbers.
- [ ] **Step 8: Record** — the ledger line lists the six visibility ratios and four diffs.

---

### Task 10: Docs for plan 1

**Files:** `README.md` (contents: `device_video/visibility.py`, `blender/visibility_probe.py`, `tools/effect_diff.py`, `tools/visibility_report.py`; the coffee scene's camera mode), `ACTION_SPACE.md` (new section 14 "Continuous effects and the effect close-up (2026-10-xx)"), `claude_tasks/human_device_simulation/readmelog.md` (dated section: commands, job ids), `resultlog.md` (the ratios and diffs table), `problem.md` (anything that bit), memory file `parameter-sweeps-page.md` (one line: level events + subject camera exist).

- [ ] **Step 1: Write the sections** (numbers from the ledger). **Step 2: `grep -n "level_keys\|subject_track" README.md ACTION_SPACE.md`** → both present. **Step 3: Record.**

---

## Self-review notes

- Spec coverage: Part B (fills, streams, angles / lengths, readouts) — Tasks 1–5; the scale readout at 2 Hz and the gauge
  needle per frame are **deferred to plan 2** (they ride on the `brew` / `weigh` families); Part C — Tasks 6–7; difference test —
  Task 8; proof — Task 9. The hopper fill of Task 3 is temporary (plan 2 moves it onto the hopper prop).
- Interfaces consistent: `level` entry keys (id, v0, v1, capacity, height_m, carries) in Tasks 2, 4; `cam_pos` / `cam_look` in
  Task 6 only; `visibility.report` consumed by `check_frames.py` and `visibility_report.py`.
- Review Focus 1–2 → Task 4 tests; 3 → Task 6 step 3 note; 4 → Task 1; 5 → Task 7.
