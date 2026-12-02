# Coffee exemplar, plan 2 of 3 — the coffee machine's own family set, state, assets and the 40-task corpus

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The coffee machine exposes its own action set of 45 family ids (36 coffee-specific — the design's 34 rows with lock/unlock and weigh/tare as separate ids — plus 9 generic), every real-world coffee task
in the corpus (40 programs) is accepted and satisfies its sub-goals on the CPU, and every family and prop is used by at least
one task.

**Architecture:** A yaml family table (`config/families/coffee_machine.yaml`) is loaded into a `FamilySet`; a parser is built
from its templates; `CoffeeExpander(Expander)` implements one `fam_<id>` per coffee family on top of the existing helpers
(`_approach`, `_press_entity`, `_turn_to`, `_open_close`, `_pour`, `fam_move`, `fam_wait`) and two new composite motion actions
(`use_tool`, `handle_prop`) plus a `tilt_deg` on `pour`; `CoffeeMachineLogic` grows the state the families change and the
sub-goals test; new props (tools, cleaning supplies, a glass cup, a sink, the hopper / lid / burr as props) are built
procedurally and placed within reach; the action-space printer and the Action space page read the device's set.

**Tech Stack:** as plan 1. Blender builds (props, device, scene) run on MIG; no GPU render in this plan.

**Spec:** `2026-10-19-coffee-machine-exemplar-design.md` (Parts A, D, E; the Part E ruling on hopper / lid / burr as props) and
the corpus reference `2026-10-19-coffee-corpus.md` (sentences, sub-goals, start states, attribute names). Depends on plan 1
(level entries, `use_tool` needs nothing from plan 1; the sweep sets of plan 3 need both).

## Global Constraints

- As plan 1 (paths, `PYTHONPATH`, MIG for Blender, no git, tests green, heredoc quoting).
- The generic families (`families.py` `FAMILIES`, `parse_action`, `Expander.fam_*`) stay byte-for-byte usable by the other
  four devices: `tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically` must keep passing.
- Entity kinds stay `device | part | control | display | region | object` (vocab.py): new props are objects; places are regions;
  containers are objects or regions that `logic.container_of` maps to a ledger row.
- Rule 2 of the action space stays: nothing is carried across commands; every family returns the hand empty.
- Attribute names in the scene graph are the ones fixed at the end of the corpus reference.
- Numbers of the design's family table (shot words 30 / 60 / 20 / 90 mL; texture velvety 8 s, thick 14 s; tamp light 5, firm
  15 kPa-words → puck 22 → 18 mm; hot water 15 mL/s; purge 10 mL/s into the tray; backflush 30 mL per cycle; clean cycle 150 mL,
  descale 300 mL into the tray) are the defaults and may be tuned ± but never removed.

## Review Focus

1. A sentence that matches a coffee template *and* a generic one ("pour 120 mL of milk slowly into the cup" vs generic `pour`):
   the coffee parser must win and the generic pour must not consume `slowly` — test in Task 1.
2. `brew` with the portafilter not locked, or `steam` with 50 mL of milk, or `backflush` without the cleaning disc: refused
   with a precondition reason and no step emitted (the executor rolls back) — tests in Tasks 7, 8, 9.
3. A program whose `start_state` sets a light the device logic would never set itself (CLEAN on with 0 shots): the light must
   show in the settle step's `state_fx` and clear only when the cycle runs — test in Task 5.
4. The sink: a pour into "the sink" must move the amount out of the ledger (the sink holds unboundedly) and the empty / rinse
   families must leave the container at 0 and back home — test in Task 9.
5. Every prop must be reachable from the fixed stance after the re-spacing: the compile-time reach check (`_solve_lean`) must
   not raise for any of the 40 programs' steps — covered by the corpus compile in Task 10 (`--until compile` on every program).

---

### Task 1: The family table and its parser

**Files:**
- Create: `config/families/coffee_machine.yaml`
- Create: `device_video/semantic/family_set.py`
- Test: `tests/test_family_set.py` (new)

**Interfaces:**
- Produces: `family_set.load_set(device_id) -> FamilySet | None` (`None` when `config/families/<device_id>.yaml` is absent); `FamilySet(device: str, families: list[Family], by_id: dict)`; `Family(id, templates: list[str], slots: dict[str, str], meaning: str, view: str, generic: bool, examples: {"accept": [[sentence, args]], "refuse": [sentence]})`; `family_set.build_parser(fs) -> list[tuple[str, re.Pattern]]` (coffee-specific families only, in table order; every `<slot>` becomes a named group from `SLOT_PATTERNS`); `family_set.parse_with(fs, text) -> ActionRequest` (coffee patterns first, then `families.parse_action`; `family` of a generic family is the generic id). `SLOT_PATTERNS` keys: `ref` (`.+?`), `qty` (`\d+(?:\.\d+)?\s*(?:mL|ml|g|kg|scoops?)`), `dur` (`\d+(?:\.\d+)?\s*(?:s|sec|seconds?|min(?:utes?)?)`), `count` (`\d+|once|twice|three times|\w+ times`), `angle`, `length`, `shot` (`single|double|ristretto|lungo`), `texture` (`velvety|thick foam|microfoam`), `pressure` (`lightly|firmly|with \d+ kg`), `on_off` (`on|off`), `key` (`1 CUP|2 CUP`), `filter` (`single|double)(?: wall)?`), `size` (`\d+|fine|medium|coarse`), `celsius` (`\d+\s*°C`), `n` (`\d+`).

The yaml carries exactly the 34 coffee families of the design table (ids: power, program_shot, select_filter, preheat, fill_hopper, set_grind_size, set_dose, grind, dose, distribute, tamp, lock, unlock, purge_group, brew, stop, weigh, tare, knock_out, steam, purge_wand, wipe, swirl, tap, pour_milk, hot_water, refill_tank, replace_filter, empty, rinse, backflush, clean_cycle, descale, clean_grinder, empty_hopper — `lock`/`unlock` and `weigh`/`tare` are separate ids, so 36 coffee ids = 34 rows of the table) plus the 7 generic entries (`open`, `close`, `press`, `turn`, `set`, `move`, `wait`, `look_at` — 8 ids, `generic: true`; `pour` is coffee-specific here because its templates gain nothing but is listed as generic too). Each entry has ≥ 2 accept examples and ≥ 1 refuse example; the meaning lines are the design table's.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_family_set.py
import pytest, yaml
from pathlib import Path
from device_video.semantic import family_set as FS

def _fs():
    fs = FS.load_set("coffee_machine"); assert fs is not None; return fs

def test_set_has_the_designed_families():
    fs = _fs()
    coffee = [f.id for f in fs.families if not f.generic]; generic = [f.id for f in fs.families if f.generic]
    assert len(coffee) == 36 and set(generic) == {"open", "close", "press", "turn", "set", "move", "pour", "wait", "look_at"}
    assert all(f.examples["accept"] and f.examples["refuse"] for f in fs.families if not f.generic)

def _examples(kind):
    fs = _fs()
    return [(f.id, ex) for f in fs.families if not f.generic for ex in f.examples[kind]]

@pytest.mark.parametrize("fid,ex", _examples("accept"))
def test_accept_examples_parse_to_their_family(fid, ex):
    sentence, args = ex
    req = FS.parse_with(_fs(), sentence)
    assert req.family == fid and {k: req.args[k] for k in args} == args

@pytest.mark.parametrize("fid,sentence", _examples("refuse"))
def test_refuse_examples_do_not_parse_to_that_family(fid, sentence):
    try:
        req = FS.parse_with(_fs(), sentence)
    except ValueError:
        return
    assert req.family != fid

def test_coffee_pattern_beats_the_generic_pour():
    req = FS.parse_with(_fs(), "pour 120 mL of milk slowly into the cup")
    assert req.family == "pour_milk" and req.args["qty"] == "120 mL"

def test_missing_set_is_none():
    assert FS.load_set("printer_generic") is None
```

- [ ] **Step 2: Run** `$PY -m pytest tests/test_family_set.py -q` → FAIL `ModuleNotFoundError`.
- [ ] **Step 3: Write the yaml and `family_set.py`.** Template compilation: escape the template, replace each `<slot>` by `(?P<slot>PATTERN)`, anchor `^…$`, flags `re.I`; optional words in templates are written `(with the cloth)?` style in the yaml and kept verbatim.
- [ ] **Step 4: Run** → PASS (≈ 120 parametrized cases). **Step 5: Record.**

---

### Task 2: `CoffeeExpander`, expander selection, the printed action space, the Action space page's acceptance

**Files:**
- Create: `device_video/semantic/coffee_families.py` (`class CoffeeExpander(Expander)`: `__init__(graph, state, logic)` → `self.fs = load_set(graph.dev["device_id"])`; `parse(text) -> ActionRequest` = `parse_with`; `run` inherited; the `fam_*` methods arrive in Tasks 6–9)
- Modify: `device_video/semantic/families.py`: `Expander.parse(text)` (= `parse_action`), `expander_for(graph, state, logic) -> Expander` (CoffeeExpander when `load_set` returns a set, else `Expander`); `device_video/semantic/session.py:32` uses `expander_for` and `self.ex.parse` in `step`; `program.py::session_for` unchanged (goes through `Session`)
- Modify: `device_video/semantic/action_space.py::device_action_space` (~168): when `load_set` returns a set, `families` = one entry per set family in table order (`templates` from the yaml; `slots` = `[[placeholder, text]]` from the yaml `slot_text`, the reference-type slots (`<key>`, `<dial>`, `<part>`, `<object>`, `<place>`, `<container>`) expanded with today's reference builders; generic ones built exactly as today), `unavailable` keeps go_to / pick_up / place
- Modify: `device_video/space_page.py::_space_of` (~15): the `FAMILY_COLORS` completeness check applies only when the space has no `family_set` key; `FAMILY_COLORS.get(f, "#9aa0a6")` wherever a colour is looked up
- Test: `tests/test_action_space.py` (append), `tests/test_coffee_logic.py` (append)

- [ ] **Step 1: Failing tests**

```python
# tests/test_action_space.py (append; needs_scenes as the file's other tests)
@needs_scenes
def test_coffee_space_lists_its_own_families_and_others_keep_the_generic_ten():
    s = Session("coffee_machine")
    fams = list(s.space["families"])
    assert len(fams) == 45 and fams[:2] == ["power", "program_shot"] and "grind" in fams and s.space["family_set"] == "coffee_machine"
    assert "grind <qty> into <container>" in s.space["families"]["grind"]["templates"][0] or any("grind" in t for t in s.space["families"]["grind"]["templates"])
    p = Session("microwave_v2")
    assert len(p.space["families"]) == 10 and "family_set" not in p.space

@needs_scenes
def test_space_page_accepts_a_device_with_its_own_set(tmp_path):
    from device_video import space_page
    s = Session("coffee_machine"); md, js = write_space(s.space, tmp_path)
    assert space_page._space_of({"action_space": str(js)})["family_set"] == "coffee_machine"
```

```python
# tests/test_coffee_logic.py (append)
def test_session_uses_the_coffee_expander():
    from device_video.semantic.coffee_families import CoffeeExpander
    s = Session("coffee_machine"); assert isinstance(s.ex, CoffeeExpander)
    assert isinstance(Session("microwave_v2").ex, Expander) and not isinstance(Session("microwave_v2").ex, CoffeeExpander)
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `$PY -m pytest tests -q` → PASS (the 45 = 36 coffee + 9 generic).
- [ ] **Step 5: `$PY -m device_video semantic space --scene coffee_machine | head -80`** → the COMMANDS block starts with `power`, lists 45 families.
- [ ] **Step 6: Record.**

---

### Task 3: Composite motion actions `use_tool` and `handle_prop`; `pour` with `tilt_deg`

**Files:**
- Modify: `device_video/motion.py` (`act_use_tool`, `act_handle_prop`, the sub-motions `_motion_stroke / _stir / _press_down / _twist / _swirl / _tap`, `act_pour` reads `tilt_deg` default 70, `compile()` dispatch), `device_video/display.py` (`TOOL_PHASES = {"reach": 1.2, "grasp": 0.4, "carry": 1.2, "back": 1.2, "place": 0.4, "release": 0.5}`, `_effective_time` for `use_tool` = end of the motion)
- Test: `tests/test_motion_tools.py` (new; `needs_scenes`; builds inputs with `motion.load_inputs` on the coffee scene as `tests/test_pour.py` does)

**Interfaces:**
- Produces step shapes:
  - `{"id", "action": "use_tool", "hand", "prop", "grasp", "anchor", "motion": "stroke" | "stir" | "press_down" | "twist", "params": {...}, "motion_s", "duration_s", "lift_m": 0.10, "mechanism": "assisted_grasp", "subject": anchor}` — pick the prop as `act_pour` does, carry its contact point over `anchor` (+ `params.get("above_m", 0.02)`), run the sub-motion for `motion_s`, carry back, set down at the pick pose, release. Params: stroke `{"axis": [dx, dy, dz], "length_m": 0.08, "strokes": 3}`; stir `{"radius_m": 0.012, "turns": 3}`; press_down `{"depth_m": 0.012, "hold_s": 0.6}`; twist `{"angle_rad": 0.8}` (about world Z through the anchor; the prop stays twisted: the step's `end_twist_rad` tells the compiler whether to untwist before returning — lock leaves it, so `use_tool` is not used for lock: see `pick_place twist_rad`).
  - `{"id", "action": "handle_prop", "hand", "prop", "grasp", "motion": "swirl" | "tap", "params", "motion_s", "duration_s", "mechanism": "assisted_grasp", "subject": "prop_home.<id>" | current anchor}` — pick at the prop's current pose, motion in place (swirl: horizontal circle `radius_m` 0.015 × `turns` 2; tap: lift `lift_m` 0.03 and down, `taps` 2), set down at the same pose.
  - `pour` gains `"tilt_deg"` (default 70) and `act_pour` uses it for the tilt rotation.
  - `duration_s` of both composite steps = `sum(TOOL_PHASES.values()) + motion_s` (`motion_s` = strokes·0.5, turns·0.6, hold_s + 0.6, 0.8 for twist, turns·0.5 for swirl, taps·0.4).

- [ ] **Step 1: Failing tests**

```python
# tests/test_motion_tools.py
@needs_scenes
def test_press_down_dips_the_tool_and_returns_it_home(base):
    seq, scene_info, device, rig, controls, grips = base            # coffee inputs
    s = {"id": "tamp", "action": "use_tool", "hand": "right", "prop": "tamper", "grasp": "top", "anchor": "tamp_on_basket", "motion": "press_down",
         "params": {"depth_m": 0.012, "hold_s": 0.6}, "motion_s": 1.2, "duration_s": 6.1, "lift_m": 0.10, "mechanism": "assisted_grasp", "subject": "tamp_on_basket"}
    tg = motion.compile_sequence(_seq([s]), scene_info, device, rig, controls, grips)
    tr = tg.prop_tracks["tamper"]; home = scene_info["props_world"]["tamper"]["position"]
    assert np.linalg.norm(tr[-1, :3] - home) < 1e-3
    i_mid = int(round((1.2 + 0.4 + 1.2 + 0.6) * 100)); assert tr[i_mid, 2] < tr[i_mid - 60, 2] - 0.008        # pressed down ≥ 8 mm

@needs_scenes
def test_tap_lifts_the_jug_twice_in_place(base):
    ...
    z = tg.prop_tracks["jug"][:, 2]; peaks = ((z[1:-1] > z[:-2]) & (z[1:-1] > z[2:]) & (z[1:-1] > z[0] + 0.02)).sum()
    assert peaks == 2 and np.linalg.norm(tg.prop_tracks["jug"][-1] - tg.prop_tracks["jug"][0]) < 1e-3

@needs_scenes
def test_pour_tilt_deg_sets_the_tilt(base):
    ...  # a pour step with "tilt_deg": 45 → the angle between hand_R_quat at the grasp sample and at the hold sample ≈ 45° ± 2°
```

- [ ] **Step 2: Run** → FAIL `NotImplementedError: use_tool`. **Step 3: Implement.** **Step 4: Run** `$PY -m pytest tests/test_motion_tools.py tests/test_motion_m3.py tests/test_pour.py -q` → PASS. **Step 5: Record.**

---

### Task 4: Assets — new props, the hopper / lid / burr as props, the sink, grips, scene re-spacing, device effects

**Files:**
- Modify: `blender/build_props.py` (new prop functions: `cloth`, `cleaning_disc`, `tablet_tub`, `descaler`, `wdt_tool`, `filter_cartridge` (old) and `filter_cartridge_new`, `grinder_brush`, `glass_cup` (r 0.035, h 0.12, Alpha 0.30 glass material, `fill_column` + `fx_glass_cup_crema`, `fx_glass_cup_milk`, `fx_glass_cup_rosetta` decal disc), `sink` (basin 0.30 × 0.24 × 0.12 m, open top, grey; a `fx_sink_water` puddle), `hopper` (clear body r 0.06 h 0.14 with `fill_column` `fx_hopper_fill`, a twist collar), `hopper_lid` (disc r 0.062 with a knob), `burr` (ring r 0.03 h 0.025, `fx_burr_grounds` dust ring); registration in `main()` with masses and grasps)
- Modify: `blender/build_coffee_machine.py` (remove `object.hopper`, the lid part and the bean heaps; add `hopper_seat` and `burr_seat` named points; `steam_wand.fx_wand_milk` (thin sleeve on the wand tip); `object.fx_led_clean_on` / `object.fx_led_descale_on` (emissive, hidden) and the static LEDs made dark), `device_video/coffee_machine.py` (yaml: drop `hopper_lid`; anchors `hopper_seat` (rotation for the twist), `burr_seat`, `hopper_fill` now `on_object: hopper`; illustrative effects list)
- Modify: `config/props.yaml` (entries with grasps: cloth `top` palm_wrap; cleaning_disc `rim` pinch; tablet_tub `body` handle_wrap; descaler `neck` handle_wrap; wdt_tool `handle` pinch; filter_cartridge(_new) `top` pinch_side; grinder_brush `handle` bar_grip; glass_cup `side` handle_wrap; sink none (not graspable); hopper `collar` handle_wrap; hopper_lid `knob` knob_grip; burr `ring` pinch), `config/grips.yaml` (`palm_wrap`: curl {0.4, 0.5, 0.5, 0.5, 0.5}, abduction 0.5, contact `palm`, orientation `{forward: "-normal", palm: "down"}`)
- Modify: `config/scenes/coffee_machine.yaml` (props list: the 12 existing + 12 new with positions; the sink at `[-0.40, 0.30]`; ice bucket, scoop, bean bag, knock box re-spaced to x ∈ [−0.34, −0.10]; hopper at `hopper_seat` is placed by the scene anchor `hopper_seat` with `on_object` semantics (home = the seat); scene anchors `sink_in {on_object: sink}`, `wand_wipe` (world, at the wand tip), `counter_wipe` (world, a 0.15 m segment start), `burr_seat` is a device anchor)
- Modify: `device_video/semantic/vocab.py` (`PROP_NAMES`, `REGION_NAMES` for the new ids; the container id tuple ~220 adds `sink`, `glass_cup`, `hopper` already there), `device_video/semantic/device_logic.py::LEDGER_SPEC` (`glass_cup {mL, 300}`, `sink {mL, 1e6}`, `tablet_tub {tablet, 10, start 10}`, `descaler {mL, 500, start 500}`), `motion.py` nothing
- Test: `tests/test_props_coffee.py` (`NEW` tuple extended), `tests/test_coffee_machine.py` (`test_station_additions` extended: `hopper_seat`, `burr_seat` anchors, no `hopper_lid` part, `fx_wand_milk`, `fx_led_clean_on` in the measured fx list), `tests/test_scene_graph.py` (append), `tests/test_coffee_logic.py` (append: reach)

- [ ] **Step 1: Failing tests**

```python
# tests/test_scene_graph.py (append)
@needs_scenes
def test_new_props_are_objects_at_home_and_the_hopper_seats_on_the_grinder():
    s = Session("coffee_machine"); g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    for pid in ("cloth", "cleaning_disc", "tablet_tub", "descaler", "wdt_tool", "filter_cartridge_new", "grinder_brush", "glass_cup", "sink", "hopper", "hopper_lid", "burr"):
        assert g["nodes"][pid]["kind"] == "object", pid
    assert [e for e in g["edges"] if e["type"] == "at" and e["from"] == "hopper"][0]["to"] == "home"
    assert g["nodes"]["hopper"]["attrs"]["total"] == 60.0 and "hopper_lid" not in {p for p in g["nodes"] if g["nodes"][p]["kind"] == "part"}

# tests/test_coffee_logic.py (append)
def test_every_new_prop_is_within_reach():
    s = Session("coffee_machine")
    for c in ("move the cloth onto the top deck", "move the cloth back where it was", "move the grinder brush onto the top deck", "move the grinder brush back where it was",
              "move the hopper lid onto the top deck", "move the hopper lid back where it was", "move the descaler beside the machine", "move the descaler back where it was"):
        _ok(s.step(c))
    assert all(r.status == "planned" for r in s.results)
```

Plus a compile check (Task 10 covers all programs; here one): `run_mod.run_main` with `--until compile` on a two-command program moving the sink-side props must not raise "out of reach".

- [ ] **Step 2: Run** → FAIL (unknown props). **Step 3: Build the meshes, entries, grips, scene; rebuild props + device + yaml + scene on MIG (same wrap as plan 1 Task 3).** Expected: the job COMPLETED, `scene.json["props_world"]` has 24 props, `config/devices/coffee_machine.yaml` has no `hopper_lid` part.
- [ ] **Step 4: Run** `$PY -m pytest tests -q` → PASS. Programs that said "open the hopper lid" (the old `coffee_bean_to_cup`) are retired in Task 10; until then their tests are marked `xfail(reason="retired in plan 2 Task 10")`.
- [ ] **Step 5: Check frame on MIG** of a `move the hopper lid onto the top deck` + `move the hopper onto the counter` program (`--until` full bake via the bake slurm; `check_frames … move_hopper:detail:0.5 move_hopper:external:1.0`) → the hopper is carried, not intersecting the grinder; the lid's knob grip looks right.
- [ ] **Step 6: Record** (job ids, final prop positions).

---

### Task 5: The state machine — new fields, lights, start states, graph attributes

**Files:**
- Modify: `device_video/semantic/device_logic.py::CoffeeMachineLogic` (`__init__` fields: `filter = "single"`, `programmed = {"1 cup": 30.0, "2 cup": 60.0}` (exists as `programmed`? keep the name), `group_dirty = False`, `wand_dirty = False`, `filter_age = 0`, `clean_light = False`, `descale_light = False`, `grinder_clean = True`, `locked = False` (mirror of the portafilter flag), `tamped_kpa = 0.0`, `distributed = False`, `milk_temp_c = 4.0`, `foam_ml = 0.0`, `warm = set()`, `clean = {cid: True}`, `backflush_cycles = 0`, `shot["target_ml"]`; ledger rows `drip_tray` (mL) and `knock_box` (puck) already exist → `tray_ml`, `knock_box_pucks` are derived attrs; `graph_attrs()` returns every attribute of the corpus reference list; `state_fx_for("device")` → `fx_led_clean_on` / `fx_led_descale_on`, `state_fx_for("steam_wand")` → `fx_wand_milk` when `wand_dirty`; `apply_start_state(d)` for the `device:` block of a program's `start_state`)
- Modify: `device_video/semantic/program.py` (`load_program`: optional `start_state: {device: {...}, ledger: {...}, at: {...}}` → passed as `initial_state` with the `device` block routed to `logic.apply_start_state`), `session.py` (apply it before the settle step so `initial_state_fx` includes the lights)
- Modify: `device_video/semantic/scene_graph.py` (nothing if `graph_attrs` carries the values; the portafilter / jug / cup attributes come from ledger flags and new `container_attrs(cid)` on the logic merged into the container node's attrs — add that hook in `build`)
- Test: `tests/test_coffee_logic.py` (append), `tests/test_scene_graph.py` (append), `tests/test_subgoals.py` (append: a `start_state` program loads and its initial graph has `clean_light: true`)

- [ ] **Step 1: Failing tests**

```python
def test_start_state_sets_device_fields_and_shows_the_light():
    s = Session("coffee_machine", initial_state={"device": {"clean_light": True, "wand_dirty": True}, "ledger": {"drip_tray": {"contents": {"water": 400.0}}}})
    g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert g["nodes"]["coffee_machine"]["attrs"]["clean_light"] is True and g["nodes"]["coffee_machine"]["attrs"]["tray_ml"] == 400.0
    settle = s.ex.steps[0]; assert {"fx_led_clean_on", "fx_wand_milk"} <= set(settle["state_fx"])

def test_graph_attrs_carry_every_corpus_attribute():
    s = Session("coffee_machine"); a = s.logic.graph_attrs()
    for k in ("power", "filter", "programmed_ml", "group_dirty", "wand_dirty", "tray_ml", "knock_box_pucks", "tank_ml", "filter_age", "clean_light",
              "descale_light", "grinder_clean", "locked", "last_shot", "backflush_cycles", "busy"):
        assert k in a, k
    c = s.logic.container_attrs("portafilter"); assert {"grounds_g", "tamped_kpa", "distributed", "puck", "clean"} <= set(c)
    j = s.logic.container_attrs("jug"); assert {"milk_ml", "foam_ml", "milk_temp_c", "swirled", "tapped", "clean"} <= set(j)
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `$PY -m pytest tests/test_coffee_logic.py tests/test_scene_graph.py tests/test_subgoals.py -q` → PASS; full suite green. **Step 5: Record.**

---

### Task 6: Families — power & setup, beans & grinding (power, program_shot, select_filter, preheat, fill_hopper, set_grind_size, set_dose, grind, dose)

**Files:**
- Modify: `device_video/semantic/coffee_families.py` (nine `fam_*`), `device_logic.py` (`on_power`, `plan_program(key, ml)`, `on_select_filter`, `check_grind(target)`, `grind_plan(g, target) -> chunks` (the existing grinding in `wait_plan` reused: `grind` = place in the cradle (`fam_move` internals via `self._move_to(obj, anchor, res)` extracted from `fam_move`), `wait` of `g / 2` s with level entries on `fx_portafilter_grounds` (height ∝ g, capacity 22 g — the grounds heap becomes a `fill_column` child in Task 4's props), take out), `preheat` = move under the outlet + dial hot water 4 s + dial off + pour into the sink + move back, sets `warm`; `fill_hopper` = move the lid onto the top deck, pour beans from the bag into the hopper (level on `fx_hopper_fill`), move the lid back)
- Test: `tests/test_coffee_families_1.py` (new; Session-based, `needs_scenes`)

**Interfaces:**
- Produces: `CoffeeExpander._move_to(obj, anchor, res) -> None` (emits the look + pick_place as `fam_move` does, updates state) and `CoffeeExpander._dial(part_id, setting_text, res)` (= `_turn_to` on a dial), reused by Tasks 7–9.

- [ ] **Step 1: Failing tests** — one accept and one refuse per family; the accept asserts the status, the emitted actions in order and the state; e.g.

```python
@needs_scenes
def test_grind_into_the_portafilter_at_the_dial_dose():
    s = Session("coffee_machine"); fb = _ok(s.step("grind into the portafilter"))
    acts = [st["action"] for st in s.ex.steps if st["id"] > s.results[-1].steps[0][:3]]
    assert acts[:2] == ["look_at", "pick_place"] and "idle" in acts and acts[-1] == "pick_place"       # to the cradle, grind, back home
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0)
    lv = [e for st in s.ex.steps for e in st.get("level", []) if e["id"] == "fx_portafilter_grounds"]; assert lv and lv[-1]["v1"] == pytest.approx(18.0)

@needs_scenes
def test_grind_refuses_an_empty_hopper():
    s = Session("coffee_machine", initial_state={"ledger": {"hopper": {"contents": {"beans": 0.0}}}})
    fb = s.step("grind into the portafilter"); assert fb["status"] == "rejected" and "hopper" in fb["message"] and not s.results[-1].steps
```

| family | accept assertion (after `_ok`) | refuse case |
|---|---|---|
| power | actions `[look_at, reach, pregrasp, press, release]`, `logic.power` toggles, display changes | "turn the machine sideways" → not parsed |
| program_shot | presses PROGRAM then 2 CUP, waits `ml/2` s, presses 2 CUP; `logic.programmed["2 cup"] == 45` | power off → rejected "switch the machine on" |
| select_filter | FILTER SIZE pressed until `logic.filter == "double"` (≤ 2 presses) | "select the triple wall filter" → not parsed |
| preheat | glass cup moved under the outlet, dial to hot water, idle 4 s, dial off, pour into the sink, back home; `"glass_cup" in logic.warm`; ledger glass_cup 0 | the cup holds 100 mL → rejected "not empty" |
| fill_hopper | lid to the top deck, pour beans 120 g, lid back; hopper 180 g; level `fx_hopper_fill` 60 → 180 | 300 g → capped at 250 (feedback says "190 g fitted") — accepted; bag empty → rejected |
| set_grind_size | dial turned; `logic.grind_size() == 6` | 17 → rejected "1–16" |
| set_dose | `logic.dose_g() == 16` | 25 g → rejected |
| dose | pour from the dosing cup into the portafilter; dosing cup 0 | dosing cup empty → rejected |

- [ ] **Step 2: Run** → FAIL `AttributeError: fam_power`. **Step 3: Implement the nine.** **Step 4: Run** `$PY -m pytest tests/test_coffee_families_1.py -q` → PASS; full suite green. **Step 5: Record.**

---

### Task 7: Families — portafilter & brewing (distribute, tamp, lock, unlock, purge_group, brew, stop, weigh, tare, knock_out)

**Files:** `coffee_families.py`, `device_logic.py` (`on_distribute`, `on_tamp(kpa)` → puck height level entry on `fx_portafilter_grounds` 22 → 18 mm by `kpa/15`, `check_lock` / `on_lock` (flag `locked`, `locked` attr), `check_brew(shot) -> target_ml`, `brew_plan` (press key, `wait_plan` until `shot.mL ≥ target` with `gauge_needle` effect and cup level entries, press to stop if the device would overrun; `last_shot`), `on_stop`, `scale_text` for weigh (display), `on_knock_out` (puck → knock box)), `tests/test_coffee_families_2.py`

| family | accept assertion | refuse case |
|---|---|---|
| distribute | `use_tool` with `wdt_tool`, motion stir, at `tamp_on_basket`; `logic.distributed` True; tool back home | basket empty → rejected |
| tamp | `use_tool` tamper press_down; `tamped_kpa == 15` for "firmly", 5 for "lightly", 20 for "with 20 kg"; level entry 22 → 18 mm at 15 | already tamped → rejected "already tamped" |
| lock | `pick_place` to `group_locked` with `twist_rad` 0.8; `logic.locked` True | basket holds a spent puck → rejected "knock out first" |
| unlock | `pick_place` home with `twist_rad` −0.8; `locked` False | not locked → rejected |
| purge_group | press 1 CUP, idle 3 s with level on `fx_tank_fill` falling and `fx_tray_fill` rising, press 1 CUP; `group_dirty` False; tray + 45 mL | portafilter locked with grounds → rejected "unlock first" |
| brew | "pull a double shot": press 2 CUP, idle chunks with `gauge_needle` effect and `fx_glass_cup_fill` levels, stops itself at 60 mL; `last_shot == {"key": "2 cup", "target_ml": 60, "ml": ≈60, "stopped": False}`; "brew 20 mL of espresso" → 20 mL; "brew for 15 seconds" → the mL the flow gives | not locked / not tamped / nothing under the group → rejected with that reason |
| stop | after `press the 2 CUP key` + `wait 10 seconds`: presses 2 CUP, `last_shot["stopped"]` True | no shot running → rejected |
| weigh | `pick_place` onto the scale, look, display shows the mass; `normalized["mass_g"]` | nothing to weigh (object unknown) → not grounded |
| tare | TARE pressed; display "0 g" | — (always allowed) |
| knock_out | `pick_place` onto the knock box + `handle_prop` tap ×2 + `pick_place` home; knock box pucks + 1; portafilter puck flag False | no puck → rejected |

- [ ] Steps 1–5 as Task 6 (tests first, FAIL, implement, PASS, record).

---

### Task 8: Families — milk & water (steam, purge_wand, wipe, swirl, tap, pour_milk, hot_water, refill_tank, replace_filter)

**Files:** `coffee_families.py`, `device_logic.py` (`steam_plan(seconds)` → wand out if closed (`_open_close` on `steam_wand` to 1.0), jug under the wand if not there, dial steam, `wait_plan` chunks with `foam_ml` rising (`foam_ml = min(120, 10·s)` for s ≥ 4) and level entries on `fx_jug_foam` carried by `fx_jug_fill`, `milk_temp_c = 4 + 5·s`, dial off; `wand_dirty` True; texture words → seconds; °C → seconds), `on_purge_wand(s)` (tray + 10 mL/s, `fx_steam` effect), `on_wipe(target)` (`wand_dirty` False → state_fx `-fx_wand_milk`; `wiped` set), `on_swirl` / `on_tap`, `pour_milk` = `_pour` with `tilt_deg` 45 and `pour_s = mL/20`, rosetta state_fx when foamed ≥ 80 mL on crema, `hot_water(mL)` = move under the outlet if needed, dial hot water, idle `mL/15` s with levels, dial off, `refill_tank` = tank out (`_open_close` 1.0), pour from the pitcher (level `fx_tank_fill`), tank in, `replace_filter` = tank out, `pick_place` old cartridge to `sink_in`, `pick_place` new cartridge to `tank_filter_seat` with `twist_rad` 0.5, tank in; `filter_age = 0`), `tests/test_coffee_families_3.py`

| family | accept assertion | refuse case |
|---|---|---|
| steam | "steam the milk until velvety" with 150 mL in the jug: wand opened, jug under, dial steam, idle ≈ 8 s, dial off; `foam_ml == 80`, `milk_temp_c == 44`, `wand_dirty` True; "for 12 seconds" → foam 120; "to 60 °C" → ≈ 11 s | 50 mL in the jug → rejected "at least 100 mL" |
| purge_wand | nothing under the wand: dial steam, idle 2 s, dial off; tray + 20 mL; `fx_steam` effect | jug under the wand → rejected "move the jug away" |
| wipe | `use_tool` cloth stroke along the wand (`anchor` wand_wipe, 3 strokes); `wand_dirty` False; `-fx_wand_milk` in state_fx; "wipe the counter" → `counter_wipe` | wand still steaming (dial on steam) → rejected |
| swirl | `handle_prop` swirl on the jug; `swirled` True | jug empty → rejected |
| tap | `handle_prop` tap; `tapped` True | jug empty → rejected |
| pour_milk | pour with `tilt_deg` 45, `pour_s == 6.0` for 120 mL; cup milk 120; `fx_glass_cup_rosetta` shown when foamed and the cup has crema | milk not steamed → accepted without the rosetta (not a refusal); cup not under reach… no: cup home → accepted |
| hot_water | glass cup gets 120 mL in 8 s, tank − 120; level entries on `fx_glass_cup_fill` | power off → rejected |
| refill_tank | tank out, pour, tank in; tank 2000; pitcher − (2000 − start) | pitcher empty → rejected |
| replace_filter | old cartridge at `sink_in`, new at the seat; `filter_age == 0`; tank in | — |

- [ ] Steps 1–5 as Task 6.

---

### Task 9: Families — cleaning (empty, rinse, backflush, clean_cycle, descale, clean_grinder, empty_hopper)

**Files:** `coffee_families.py`, `device_logic.py` (`empty(cid)` = tray / tank: slide out, `_pour` all into the sink (level falling), slide in; knock box / jug / cup: `_pour` all into the sink (`puck` unit: pucks → sink count); `rinse(cid)` = move under the outlet, dial hot water 3 s (+50 mL), dial off, `_pour` into the sink, move home; `clean[cid] = True`; `backflush(n)` = `pick_place` disc into the portafilter (`basket` anchor on the portafilter, `on_object`), lock, `n ×` (press 1 CUP hold 10 s → `wait_plan` chunk with tray level + 30 mL), unlock, disc home; `backflush_cycles += n`, `group_dirty` False; `clean_cycle` = disc + tablet (`tablet_tub` → portafilter, tablets − 1), lock, hold 1 CUP + 2 CUP + POWER 3 s (three `press` steps with `hold_s` 3 on the same hand are sequential presses; emit `press` of 1 CUP with hold 3 s and the logic treats the sequence as the cycle start), idle 25 s (tray + 150 mL level, `fx_brew` effect), `clean_light` False → `-fx_led_clean_on`, unlock, disc home; `descale` = tank out, `_pour` descaler 100 mL into the tank, `_pour` water to 1000 mL, tank in, press 2 CUP hold 5 s, idle 25 s (tray + 300 mL), `descale_light` False; `clean_grinder` = requires hopper 0 g: `pick_place` hopper to `deck_place` with `twist_rad` −0.5, `pick_place` burr to the top deck, `use_tool` brush stroke at `burr_seat` ×3 (`-fx_burr_grounds`), burr back, hopper back with `twist_rad` 0.5; `grinder_clean` True; `empty_hopper` = hopper to the counter (twist), `_pour` all beans into the bean bag (level `fx_hopper_fill` → 0), hopper back), `tests/test_coffee_families_4.py`

| family | accept assertion | refuse case |
|---|---|---|
| empty | "empty the drip tray into the sink" with tray 400: slide out, pour (level 400 → 0), slide in; sink + 400; "empty the knock box" with 3 pucks → 0 | tray empty → rejected "already empty" |
| rinse | portafilter under the outlet, hot water 3 s, pour into the sink, home; `clean["portafilter"]` True, grounds 0 | — |
| backflush | disc in, lock, 5 × (press hold 10 s + wait), unlock, disc home; `backflush_cycles == 5`; tray + 150 | disc already in the sink… no: disc missing → not grounded; portafilter holds grounds → rejected |
| clean_cycle | with `clean_light` True: … `clean_light` False, tablets 9, `-fx_led_clean_on` emitted | light off → accepted anyway (a cycle can run any time) — assert it still runs |
| descale | tank out, descaler 100 mL + water, tank in, hold, idle; `descale_light` False; tank contents include `descaler` | descaler bottle empty → rejected |
| clean_grinder | hopper 0 g: hopper off (twist −0.5), burr out, brush ×3, burr in, hopper on (twist 0.5); `grinder_clean` True | hopper holds beans → rejected "empty the hopper first" |
| empty_hopper | hopper off, pour 60 g into the bag, hopper on; hopper 0, bag 310 | hopper empty → rejected |

- [ ] Steps 1–5 as Task 6. After this task: `$PY -m pytest tests -q` green; `semantic space --scene coffee_machine` prints all 45 with slots.

---

### Task 10: The corpus — 40 programs, sub-goals, CPU verification, coverage table

**Files:**
- Create: `config/programs/coffee_<id>.yaml` × 40 from the corpus reference (sentences, `start_state`, sub-goals as conditions; `goal` one line)
- Delete (retire): `config/programs/coffee_make_espresso.yaml`, `coffee_steam_milk.yaml`, `coffee_program.yaml`, `coffee_setup.yaml`, `coffee_bean_to_cup.yaml`, `coffee_iced_americano.yaml`, `coffee_latte.yaml`, `coffee_cleanup.yaml`, `space_coffee_machine.yaml` → moved to `config/programs_retired/` (kept for the record; `catalog` ignores that folder); their `outputs/semantic/<pid>` and run folders stay
- Create: `tools/coffee_coverage.py` → `results/human_device_simulation/tables/coffee_task_coverage.md` (per task: id, tier, sentences, families used, accepted n/n, sub-goals k/k, rendered R/C, run length s) and `results/human_device_simulation/tables/coffee_family_matrix.md` (family × task)
- Modify: `tests/test_coffee_programs.py` (`COFFEE` = the 40 ids, `TASKS` = all 40; drop the retired ids), `tests/test_action_space.py` (the "coverage programs use every family" test now reads the family matrix for the coffee machine)
- Test: `tests/test_coffee_programs.py`, `tests/test_coffee_coverage.py` (new)

- [ ] **Step 1: Failing tests**

```python
# tests/test_coffee_coverage.py
from device_video.semantic.family_set import load_set
from tools.coffee_coverage import family_matrix          # (tools/ gets an __init__.py or the test adds the path)

@needs_scenes
def test_every_coffee_family_appears_in_a_corpus_program():
    fs = load_set("coffee_machine"); m = family_matrix()          # {family: [program ids]}
    missing = [f.id for f in fs.families if not m.get(f.id)]
    assert not missing, missing

@needs_scenes
def test_forty_programs_all_accepted_with_their_subgoals():
    rows = coverage_rows()                                          # from tools.coffee_coverage
    assert len(rows) == 40 and all(r["accepted"] == r["n_actions"] and r["subgoals_ok"] == r["n_subgoals"] for r in rows), [r["id"] for r in rows if r["accepted"] != r["n_actions"] or r["subgoals_ok"] != r["n_subgoals"]]
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Write the 40 programs and the tool; run `$PY -m device_video semantic progress --all`** → 40/40 (plus the other devices unchanged). Each refusal found here is a family bug: fix it under its task's tests (ledger each). **Step 4: Compile every program** (`run_main(..., until="compile")` in a loop on the login node is CPU-only and short: ≈ 2 s each) → no "out of reach" (Review Focus 5). **Step 5: Run** `$PY -m pytest tests -q` → green. **Step 6: Record** (the coverage table's totals in the ledger).

---

### Task 11: Docs for plan 2

**Files:** `README.md` (config/families, programs_retired, tools/coffee_coverage.py), `ACTION_SPACE.md` (Sec. 15 "Per-asset family sets: the coffee machine (2026-10-xx)" with the family table and the corpus totals), `readmelog.md`, `resultlog.md` (coverage totals, refusals met and fixed), `paperlog.md` (one paragraph: a per-asset vocabulary with 36 coffee verbs, coverage of 40 manual-derived tasks), `problem.md`, memory `human-device-roster.md` (coffee station: 24 props, own family set).

- [ ] Write; `grep` for the new names; record.

---

## Self-review notes

- Spec coverage: Part A mechanism (Tasks 1–2), the 34-row table (Tasks 6–9: 36 ids), new state (Task 5), Part D corpus
  (Task 10), Part E assets (Task 4), the printed action space (Task 2); the sweeps page and the Action space page sections
  are plan 3. `trim` dropped per the design's post-check decisions.
- Interfaces: `_move_to`, `_dial` (Task 6) used by 7–9; `use_tool` / `handle_prop` (Task 3) used by 7–9; level entries from
  plan 1 used by Tasks 6–9; attribute names from the corpus reference (Task 5) used by Task 10.
- Review Focus 1 → Task 1; 2 → Tasks 7, 8, 9; 3 → Task 5; 4 → Task 9; 5 → Task 10 step 4.
