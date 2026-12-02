# Scene Graph and Sub-goal Predicates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every task program carries sub-goals as conditions over an explicit scene graph; every run records which command satisfied which sub-goal and whether the task was done, and the web page shows it.

**Architecture:** A pure builder turns the session's state (joints, places, held objects, device logic, ledger) into one JSON scene graph per command boundary; a small closed predicate language (node-attribute atoms and edge atoms, AND only) is loaded from the program YAML, validated against the initial graph and evaluated over the list of graphs into a progress record; the page generators render the record as a chip strip per task. No bake, no render: all 37 programs are replayed on the CPU and only `semantic.json` files change.

**Tech Stack:** Python 3.11 (`/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`), PyYAML, numpy, pytest; the existing `device_video.semantic` package and the `catalog` / `space_page` / `pipeline_page` generators; `tools/publish_site.sh` for the page.

**Spec:** `/gpfs/projects/embodied3d/jianxu/interactive_model/claude_tasks/human_device_simulation/plans/2026-10-18-scene-graph-subgoals-design.md` (approved 2026-10-18; the microwave/range demos stay at 4 s).

## Global Constraints

- Run everything with `cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation && export PYTHONPATH=$PWD OPENBLAS_NUM_THREADS=2` and the conda python above; login node, CPU only, no SLURM.
- The experiment tree is not a git repository: a task's "commit" step is a line appended to the ledger `claude_tasks/human_device_simulation/plans/ledger-scene-graph-subgoals.md` (`Task <N>: complete …`); the page clones under `page/` are git repos and are committed only in Task 7.
- `sequence.yaml` steps of every program stay byte-identical (`tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically`, exemption: the four `fam_move_*`).
- Predicates read the graph only; never the sentence, the normalized request or the feedback text.
- No silent defaults: an unknown node, attribute, edge, substance, place or key in a sub-goal raises `SubgoalError` at load time naming the valid names; a program without `subgoals` gets `progress: null`.
- In the YAML atoms every string value is quoted (`"off"`, `"2 cup"`, `"6:30"`): PyYAML reads bare `off` as `False` and `6:30` as `390`.
- Page: mentor-facing, minimal words, no blue/teal text; chips use the existing palette (`#4fc3a1`, `#f2784b` as borders only); extend the generators, never hand-edit HTML.
- Existing stored prompts (`outputs/semantic/<id>/prompt_turn1.txt`) must be reproduced byte-for-byte after the state line reads the graph.

## Review Focus

1. A sub-goal naming a node of another scene (`cup` in a microwave program) → `SubgoalError` listing the scene's node ids (Task 4 test `test_load_refuses_unknown_node_attr_edge_substance`).
2. A `once` sub-goal that is already true at index 0 and never flips (door closed) → not satisfied, verdict false, cross on the page (Task 4 test `test_once_needs_a_transition_after_index_zero`).
3. An `end` sub-goal that flips during the run (cleanup's locked portafilter: true at 0, false after 1, true from 8) → `holds_from.command == 8` (Task 5 test `test_cleanup_locked_in_holds_from_the_last_command`).
4. A rejected command in a session → graphs stay aligned with commands (`len(graphs) == len(commands) + 1`) and its change record is empty (Task 3 test `test_rejected_command_changes_nothing_in_the_graph`).
5. `semantic progress` on a run whose stored sequence differs (`fam_move_fl`) → refused by name, nothing written (Task 5 test `test_progress_refuses_a_run_with_different_steps`).

---

### Task 1: The scene graph builder

**Files:**
- Create: `experiments/human_device_simulation/device_video/semantic/scene_graph.py`
- Modify: `experiments/human_device_simulation/device_video/semantic/device_logic.py` (`DeviceLogic.graph_attrs`, base only)
- Test: `experiments/human_device_simulation/tests/test_scene_graph.py`

**Interfaces:**
- Consumes: `vocab.SceneGraph` (`entities`, `by_id`, `of_kind`, `device_id`, `anchors`), `state.State` (`joints`, `obj_at`, `held`, `hands_at`), `DeviceLogic` (`ledger`, `graph_attrs()`), `ledger.Ledger` (`unit`, `capacity`, `contents`, `flags`, `total`), `ledger.SUBSTANCE_WORDS`.
- Produces:
  - `NODE_KINDS = ("device", "part", "control", "display", "region", "object", "container", "hand", "substance")`, `EDGE_TYPES = ("at", "held_by", "contains", "locked_in")`
  - `place_of(graph, anchor: str) -> str` — `"home"` for `prop_home.*`, the region id when `graph.by_id[anchor].kind == "region"`, else `KeyError`.
  - `build(graph, state, logic, t: float) -> dict` — `{"t": t, "nodes": {id: {"kind": k, "attrs": {...}}}, "edges": [{"type", "from", "to", "attrs"}]}`, JSON-serializable (floats rounded to 4, numpy → float).
  - `diff(before: dict, after: dict) -> dict` — `{"nodes": {id: {attr: [old, new]}}, "edges": {"added": [...], "removed": [...], "changed": [{"type","from","to","attrs": {k: [old,new]}}]}}`; edges keyed by `(type, from, to)`.
  - `node_attr(g: dict, node_id: str, path: str)` — dotted path into `nodes[node_id]["attrs"]`; `KeyError` whose message lists the valid names at the failing level; `"device"` is accepted as an alias of the device node id.
  - `edges_from(g: dict, type: str, from_id: str) -> list[dict]`.
  - `DeviceLogic.graph_attrs(self) -> dict` — default `{**self.snapshot(), "busy": False, "displays": {}}`.
- Node attributes: device = `graph_attrs()` without `displays`; part = `joint`, `open` (fraction from `control["closed"]`/`["open"]` as `session.describe_state` computes it); control = `joint`, `label`, plus `level` (int) when `control["level_deg"]`; display (`display:<did>`) = `text` from `graph_attrs()["displays"].get(did)` (None when the logic gives none); region = none; object = none; hand (`left_hand`, `right_hand`) = `holds` (object id or None), `at` (`state.hands_at`); every ledger row (an object, a part such as `drip_tray`/`water_tank`, or a new `container` node such as `hopper`) adds `unit`, `capacity`, `total` and one attribute per flag; substance nodes (id = ledger key, e.g. `hot_water`) = `words`.
- Edges: `at(object → place_of(obj_at))` for every object in `state.obj_at`; `held_by(object → hand)` from `state.held`; `contains(container → substance, amount, unit)` for every positive amount; `locked_in(row → place_of(obj_at[row]))` for every ledger row whose `locked` flag is true.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scene_graph.py
import json, pytest
from device_video.semantic import scene_graph as SG
from device_video.semantic.session import Session
from pathlib import Path
SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")

@needs_scenes
def test_initial_coffee_graph_has_nodes_edges_and_contents():
    s = Session("coffee_machine")
    g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert g["t"] == 1.0 and set(g["nodes"]) >= {"coffee_machine", "hopper_lid", "steam_dial", "display:scale", "cup_place", "cup", "hopper", "left_hand", "beans"}
    assert g["nodes"]["hopper"]["kind"] == "container" and g["nodes"]["drip_tray"]["kind"] == "part" and g["nodes"]["drip_tray"]["attrs"]["open"] == 0.0
    assert g["nodes"]["hopper"]["attrs"]["capacity"] == 250.0 and g["nodes"]["portafilter"]["attrs"]["tamped"] is False
    assert {"type": "contains", "from": "hopper", "to": "beans", "attrs": {"amount": 60.0, "unit": "g"}} in g["edges"]
    assert {"type": "at", "from": "cup", "to": "home", "attrs": {}} in g["edges"]
    assert g["nodes"]["left_hand"]["attrs"] == {"holds": None, "at": None}
    assert g["nodes"]["coffee_machine"]["attrs"]["busy"] is False and "displays" not in g["nodes"]["coffee_machine"]["attrs"]
    assert g["nodes"]["display:scale"]["attrs"]["text"] is None            # the base graph_attrs() gives no display text; Task 2 fills it
    json.dumps(g)                                                   # serializable

@needs_scenes
def test_edges_follow_a_move_a_pour_and_a_lock():
    s = Session("coffee_machine")
    s.step("move the cup under the group head"); g1 = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert SG.edges_from(g1, "at", "cup") == [{"type": "at", "from": "cup", "to": "cup_place", "attrs": {}}]
    s.step("add 3 scoops of ice into the glass"); g2 = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert SG.edges_from(g2, "contains", "glass") == [{"type": "contains", "from": "glass", "to": "ice", "attrs": {"amount": 75.0, "unit": "g"}}]
    s.step("move the portafilter into the group head"); g3 = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert SG.edges_from(g3, "locked_in", "portafilter") == [{"type": "locked_in", "from": "portafilter", "to": "group_locked", "attrs": {}}]
    d = SG.diff(g2, g3)
    assert d["nodes"]["portafilter"]["locked"] == [False, True] and {"type": "at", "from": "portafilter", "to": "group_locked", "attrs": {}} in d["edges"]["added"]
    assert SG.node_attr(g3, "device", "steam") == "off" and SG.node_attr(g3, "steam_wand", "open") == 0.0
    with pytest.raises(KeyError, match="busy"):
        SG.node_attr(g3, "device", "no_such_attr")
    with pytest.raises(KeyError):
        SG.place_of(s.graph, "bucket_dip")

@needs_scenes
def test_range_graph_carries_display_and_knob_levels():
    s = Session("induction_range")
    s.step("set the front-left zone to level 5"); g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert g["nodes"]["knob_fl"]["attrs"]["level"] == 5 and g["nodes"]["display:zone_fl"]["kind"] == "display"
    assert SG.node_attr(g, "device", "levels.fl") == 5
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_scene_graph.py -q 2>&1 | tail -5`
Expected: FAIL / ERROR with `No module named 'device_video.semantic.scene_graph'`.

- [ ] **Step 3: Implement `scene_graph.py` and `DeviceLogic.graph_attrs`**

`build` walks `graph.entities` by kind, then the ledger rows, then the hands; `_jsonable(v)` converts numpy scalars and rounds floats to 4 places. The coffee logic's `snapshot()` has `at` (a dict) — fine. For the display text of `display:zone_fl` etc. the base `graph_attrs()["displays"]` is `{}` so `text` is `None` in this task (Task 2 fills it).

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_scene_graph.py -q 2>&1 | tail -5`
Expected: 3 passed. (`test_range_graph_carries_display_and_knob_levels` asserts only the node kind and the knob level, so it passes before Task 2.)

- [ ] **Step 5: Record**

Append `Task 1: complete (tests: pytest tests/test_scene_graph.py → 3 passed)` to the ledger.

---

### Task 2: Device logics expose the counters the sub-goals need

**Files:**
- Modify: `device_video/semantic/device_logic.py` (`CoffeeMachineLogic`, `MicrowaveV2Logic`, `MicrowaveRobocasaLogic`, `InductionRangeLogic`, `PrinterLogic`)
- Test: `tests/test_scene_graph.py` (append)

**Interfaces:**
- Consumes: Task 1's `graph_attrs()` contract.
- Produces `graph_attrs()` per logic (all JSON-serializable):
  - coffee: `power, mode, busy, grinding (bool), shot_running (bool), steam (position words), grind_size (float, 2 dp), dose_g (float, 1 dp), scale_g (float: mass on the scale minus tare), tare_g, shots_done (int), last_shot {"key","mL","t_s","verdict","stopped"} (every field None until a shot finishes), programmed (None | "1 cup" | "2 cup"), steam_s_total (float), at (dict), displays {"scale": scale_text()}`; `busy` = grinding or shot running or steam position ≠ "off" or programming.
  - microwave_v2: `mode, set_time_s, weight_g, remaining_s, running, display (text), clock, cycles_started, cycles_completed, busy (= running), displays {"main": text}`.
  - microwave (RoboCasa): `set_time_s, remaining_s, running, cycles_started, cycles_completed, busy (= running), displays {}`.
  - induction range: `levels {z: int}, hot {z: bool}, mode, temp_f, oven_display (stripped text), clock, heat_s {z: float}, oven_heat_s (float), busy (any level > 0 or mode == "bake"), displays {"oven": stripped oven text, "zone_fl": …, "zone_fr": …, "zone_rl": …, "zone_rr": …}` (zone texts from `_zone_text`).
  - printer: `tray_open, paper, printing, pages_printed, busy (= printing), displays {}`.
- Counter updates: coffee `_finish_shot` → `shots_done += 1`, `last_shot_rec = {...}` (the sentence `last_shot` stays for `state_fields` and the existing tests); coffee `on_press` with `mode == "program"` and a CUP key → `programmed = label`; coffee `wait_plan`, in the branch taken when `steam_position() == "steam"`, before the jug test → `steam_s_total += dt`; microwave_v2 / robocasa `on_press` Start when a cycle starts (not the +30 s on a running cycle) → `cycles_started += 1`; their `tick` when `remaining_s` reaches 0 → `cycles_completed += 1`; range: new `tick(dt)` adds `dt` to `heat_s[z]` for every zone with level > 0 and to `oven_heat_s` while `mode == "bake"` (`Expander` calls `logic.tick(dur)` for every wait, families.py:268); printer `tick` → `if self.printing: pages_printed += 1` before clearing `printing`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_scene_graph.py`)

```python
@needs_scenes
def test_coffee_logic_counts_shots_and_steam():
    s = Session("coffee_machine")
    for c in ("move the portafilter into the grinder cradle", "wait 9 seconds", "move the portafilter back where it was", "move the tamper onto the portafilter",
              "move the tamper back where it was", "move the portafilter into the group head", "move the cup under the group head", "press the 2 CUP key", "wait 32 seconds"):
        assert s.step(c)["status"] == "ok", c
    a = s.logic.graph_attrs()
    assert a["shots_done"] == 1 and a["last_shot"] == {"key": "2 cup", "mL": 60.0, "t_s": 30.0, "verdict": "in range", "stopped": False} and a["busy"] is False
    assert a["displays"] == {"scale": "0.0"}
    s2 = Session("coffee_machine")
    assert s2.logic.graph_attrs()["last_shot"] == {"key": None, "mL": None, "t_s": None, "verdict": None, "stopped": None}
    for c in ("turn the steam dial to steam", "wait 4 seconds"):
        assert s2.step(c)["status"] == "ok"
    assert s2.logic.graph_attrs()["steam_s_total"] == pytest.approx(4.0) and s2.logic.graph_attrs()["busy"] is True
    s3 = Session("coffee_machine")
    for c in ("press the POWER key", "press the PROGRAM key", "press the 1 CUP key"):
        assert s3.step(c)["status"] == "ok"
    assert s3.logic.graph_attrs()["programmed"] == "1 cup"

@needs_scenes
def test_microwave_logic_counts_cycles_and_keeps_the_clock():
    s = Session("microwave_v2")
    for c in ("press the Microwave key", "turn the dial to 0:10", "press the Start key"):
        assert s.step(c)["status"] == "ok", c
    assert s.logic.graph_attrs()["cycles_started"] == 1 and s.logic.graph_attrs()["busy"] is True
    assert s.step("wait 12 seconds")["status"] == "ok"
    a = s.logic.graph_attrs()
    assert a["cycles_completed"] == 1 and a["running"] is False and a["display"] == "End" and a["displays"] == {"main": "End"}
    s2 = Session("microwave_v2")
    for c in ("press the Clock key", "turn the dial to 6:00", "press the Select key", "turn the dial to 6:30", "press the Select key"):
        assert s2.step(c)["status"] == "ok", c
    assert s2.logic.graph_attrs()["clock"] == "6:30" and s2.logic.graph_attrs()["mode"] is None

@needs_scenes
def test_range_and_printer_logics_count_heat_and_pages():
    s = Session("induction_range")
    for c in ("set the front-left zone to level 5", "wait 4 seconds", "set the oven to 400 °F", "wait 3 seconds"):
        assert s.step(c)["status"] == "ok", c
    a = s.logic.graph_attrs()
    assert a["heat_s"]["fl"] == pytest.approx(7.0) and a["heat_s"]["fr"] == 0.0 and a["oven_heat_s"] == pytest.approx(3.0)
    assert a["oven_display"] == "400" and a["displays"]["zone_fl"] == "5" and a["busy"] is True
    p = Session("printer")
    for c in ("pull out the paper tray", "move the paper stack into the paper tray", "push the paper tray back in", "press the OK key"):
        assert p.step(c)["status"] == "ok", c
    assert p.logic.graph_attrs()["pages_printed"] == 0 and p.logic.graph_attrs()["busy"] is True
    assert p.step("wait 4 seconds")["status"] == "ok"
    assert p.logic.graph_attrs()["pages_printed"] == 1 and p.logic.graph_attrs()["busy"] is False
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_scene_graph.py -q 2>&1 | tail -5`
Expected: the three new tests FAIL on `KeyError: 'shots_done'` / `'cycles_started'` / `'heat_s'`.

- [ ] **Step 3: Implement the five `graph_attrs()` overrides and the counter updates** as listed under Interfaces.

- [ ] **Step 4: Run the semantic suite**

Run: `pytest tests/test_scene_graph.py tests/test_coffee_logic.py tests/test_coffee_programs.py tests/test_action_space.py tests/test_semantic.py -q 2>&1 | tail -5`
Expected: all passed (the stored sequences are untouched: counters change no step).

- [ ] **Step 5: Record** `Task 2: complete (tests: … → N passed)` in the ledger.

---

### Task 3: The session keeps the graphs; the state line reads them; semantic.json exports them

**Files:**
- Modify: `device_video/semantic/session.py` (`Session.__init__`, `Session.step`, `describe_state`)
- Modify: `device_video/semantic/program.py` (`expand_and_write`)
- Test: `tests/test_scene_graph.py` (append), `tests/test_action_space.py` (append)

**Interfaces:**
- Consumes: Task 1 `build`, `diff`, `edges_from`, `node_attr`.
- Produces: `Session.graphs: list[dict]` (index 0 = after `initial_state`, before the first command; index k = after command k), `Session.changes: list[dict]` (one `diff` per command, `{"nodes": {}, "edges": {"added": [], "removed": [], "changed": []}}` for a rejected one); `describe_state(graph, state, logic, t)` keeps its signature and wording but takes part openings, knob levels, object places and the hands from `build(...)` (the device words still come from `logic.describe()` and container words from `ledger.words`); `expand_and_write` adds `"scene_graph": {"initial": s.graphs[0], "final": s.graphs[-1]}` to the record and `"graph_changes": s.changes[i]` to each action record (via `r.as_record()` + the key).

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_scene_graph.py
@needs_scenes
def test_session_keeps_one_graph_per_command_boundary():
    s = Session("microwave_v2")
    assert len(s.graphs) == 1 and s.graphs[0]["t"] == 1.0
    s.step("open the microwave door"); s.step("move the bowl into the microwave")
    assert len(s.graphs) == 3 and len(s.changes) == 2 and s.changes[0]["nodes"]["door"]["open"] == [0.0, 1.0]
    assert SG.edges_from(s.graphs[2], "at", "bowl")[0]["to"] == "cavity_place"

@needs_scenes
def test_rejected_command_changes_nothing_in_the_graph():
    s = Session("microwave_v2")
    fb = s.step("move the bowl into the microwave")
    assert fb["status"] == "rejected" and len(s.graphs) == 2 and s.graphs[1]["nodes"] == s.graphs[0]["nodes"]
    assert s.changes[0] == {"nodes": {}, "edges": {"added": [], "removed": [], "changed": []}}
```

```python
# append to tests/test_action_space.py
@needs_scenes
@pytest.mark.parametrize("pid", ["coffee_iced_americano", "microwave_v2_cook"])
def test_turn1_prompt_is_byte_identical_after_the_state_line_reads_the_graph(pid):
    prog = load_program(ROOT / "config" / "programs" / f"{pid}.yaml")
    s = Session(prog["scene"], prog.get("seed", 37), initial_state=prog.get("initial_state"))
    assert s.prompt(prog.get("goal"), queue=prog["actions"]) == (SEMANTIC / pid / "prompt_turn1.txt").read_text()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_scene_graph.py tests/test_action_space.py -q -k "boundary or rejected or byte_identical" 2>&1 | tail -5`
Expected: the two graph tests FAIL with `AttributeError: 'Session' object has no attribute 'graphs'`; the prompt test PASSES already (it pins today's text; it must still pass after Step 3).

- [ ] **Step 3: Implement** the `graphs`/`changes` bookkeeping in `Session.__init__` (after `self.ex._emit(settle)`) and `Session.step` (after `self.results.append(res)`), rewrite `describe_state` to read the graph, and extend `expand_and_write`.

- [ ] **Step 4: Run the tests and regenerate one program to see the export**

Run: `pytest tests/test_scene_graph.py tests/test_action_space.py tests/test_coffee_programs.py -q 2>&1 | tail -3`
Expected: all passed.
Run: `python -c "from device_video.semantic.program import expand_and_write, load_program; from device_video.paths import CONFIG_DIR; s, seq, p, rec, d = expand_and_write(load_program(CONFIG_DIR / 'programs' / 'coffee_program.yaml')); print(sorted(rec['scene_graph']), rec['actions'][0]['graph_changes']['nodes']['coffee_machine']['power'])"`
Expected: `['final', 'initial'] [False, True]` (writes only `outputs/semantic/coffee_program/`, never the run directory).

- [ ] **Step 5: Record** `Task 3: complete (…)`.

---

### Task 4: The sub-goal language: loader, evaluator, results table

**Files:**
- Create: `device_video/semantic/subgoals.py`
- Test: `tests/test_subgoals.py`

**Interfaces:**
- Consumes: Task 1 `node_attr`, `edges_from`, `EDGE_TYPES`; `ledger.SUBSTANCE_WORDS`.
- Produces:
  - `class SubgoalError(ValueError)`
  - `@dataclass Atom(kind: str, node: str = None, attr: str = None, edge: str = None, src: str = None, dst: str = None, op: str = None, value=None)` — `kind` ∈ {"node", "edge"}; node ops ∈ {"is", "not", "min", "max"}; edge ops ∈ {None (edge exists), "none" (no such edge), "min", "max"} (min/max only for `contains`).
  - `@dataclass Subgoal(id: str, words: str, when: str, atoms: list[Atom])` — `when` ∈ {"once", "end"}, default "end".
  - `load(prog: dict, graph0: dict) -> list[Subgoal] | None` — `None` when `"subgoals"` is absent. Validation (each failure a `SubgoalError` naming the sub-goal id and the valid alternatives): a sub-goal's keys ⊆ {id, words, when, all}, `id`/`words`/`all` required, `all` a non-empty list, ids unique; a node atom's keys = {node, attr} + exactly one of {is, not, min, max}; `node` is `"device"` or a node id of `graph0`; `attr` resolves with `node_attr` on `graph0`; an edge atom's keys = {edge, from, to} + at most one of {min, max}; `edge` ∈ `EDGE_TYPES`; `from` a node id; `to` a node id, `"home"` (only for `at`) or `"none"`; for `contains`, `to` ∈ `SUBSTANCE_WORDS`; min/max only on `contains`.
  - `holds(atom: Atom, g: dict) -> bool` — `min`/`max` on a non-numeric value raise `SubgoalError`.
  - `evaluate(subgoals: list[Subgoal], graphs: list[dict]) -> dict` — the progress record: `{"subgoals": [{"id", "words", "when", "first_true": {"command", "t_s"} | None, "holds_from": {"command", "t_s"} | None (end only), "true_at_end", "satisfied"}], "success", "n_satisfied", "n_subgoals", "t_ref_s": graphs[-1]["t"]}`; `first_true` for `once` = first k ≥ 1 with `truth[k] and not truth[k-1]`; for `end` = first k with `truth[k]` (may be 0); `holds_from` = start of the final true streak; `satisfied` = `first_true is not None` (once) / `true_at_end` (end); `success` = all satisfied. `t_s` = `graphs[k]["t"]`.
  - `write_table(rows: list[dict], path: Path) -> Path` — a Markdown table `| program | device | sub-goals | satisfied | success | t_ref_s |`, rows in the given order.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_subgoals.py
import pytest
from device_video.semantic import subgoals as SGL

def _g(t, door_open=0.0, bowl_at="home", running=False, mode=None, glass_ice=0.0):
    edges = [{"type": "at", "from": "bowl", "to": bowl_at, "attrs": {}}]
    if glass_ice:
        edges.append({"type": "contains", "from": "glass", "to": "ice", "attrs": {"amount": glass_ice, "unit": "g"}})
    return {"t": t, "nodes": {"microwave_v2": {"kind": "device", "attrs": {"running": running, "mode": mode, "levels": {"fl": 0}, "busy": running}},
                              "door": {"kind": "part", "attrs": {"open": door_open}}, "bowl": {"kind": "object", "attrs": {}},
                              "glass": {"kind": "object", "attrs": {"unit": "g"}}, "cavity_place": {"kind": "region", "attrs": {}},
                              "ice": {"kind": "substance", "attrs": {}}}, "edges": edges}

PROG = {"subgoals": [
    {"id": "loaded", "words": "bowl inside, door closed", "when": "once", "all": [{"edge": "at", "from": "bowl", "to": "cavity_place"}, {"node": "door", "attr": "open", "max": 0.05}]},
    {"id": "door_closed", "words": "door closed", "when": "once", "all": [{"node": "door", "attr": "open", "max": 0.05}]},
    {"id": "started", "words": "cycle running", "when": "once", "all": [{"node": "device", "attr": "running", "is": True}]},
    {"id": "stopped", "words": "stopped and cleared", "all": [{"node": "device", "attr": "running", "is": False}, {"node": "device", "attr": "mode", "is": None}]},
    {"id": "ice", "words": "ice in the glass", "all": [{"edge": "contains", "from": "glass", "to": "ice", "min": 75}]},
    {"id": "no_ice", "words": "nothing in the glass", "all": [{"edge": "contains", "from": "glass", "to": "none"}]}]}

def test_load_accepts_the_two_atom_forms_and_defaults_when_to_end():
    sg = SGL.load(PROG, _g(1.0))
    assert [s.when for s in sg] == ["once", "once", "once", "end", "end", "end"] and sg[0].atoms[0].kind == "edge" and sg[3].atoms[1].value is None
    assert SGL.load({"actions": []}, _g(1.0)) is None

@pytest.mark.parametrize("bad,msg", [
    ({"id": "x", "words": "w", "all": [{"node": "cup", "attr": "open", "is": 1}]}, "cup"),
    ({"id": "x", "words": "w", "all": [{"node": "door", "attr": "opened", "is": 1}]}, "open"),
    ({"id": "x", "words": "w", "all": [{"edge": "inside", "from": "bowl", "to": "cavity_place"}]}, "at, held_by, contains, locked_in"),
    ({"id": "x", "words": "w", "all": [{"edge": "contains", "from": "glass", "to": "sugar", "min": 1}]}, "beans"),
    ({"id": "x", "words": "w", "all": [{"node": "door", "attr": "open", "is": 1, "min": 0}]}, "exactly one"),
    ({"id": "x", "words": "w", "when": "always", "all": [{"node": "door", "attr": "open", "is": 1}]}, "once"),
    ({"id": "x", "words": "w", "all": [{"node": "door", "attr": "open", "is": 1}], "unless": 1}, "unless"),
    ({"id": "x", "words": "w", "all": []}, "non-empty"),
    ({"id": "x", "words": "w", "all": [{"edge": "at", "from": "bowl", "to": "cavity_place", "min": 1}]}, "contains")])
def test_load_refuses_unknown_node_attr_edge_substance(bad, msg):
    with pytest.raises(SGL.SubgoalError, match=msg):
        SGL.load({"subgoals": [bad]}, _g(1.0))

def test_once_needs_a_transition_after_index_zero():
    graphs = [_g(1.0), _g(5.0, door_open=1.0), _g(9.0, door_open=1.0, bowl_at="cavity_place"), _g(12.0, bowl_at="cavity_place"),
              _g(15.0, bowl_at="cavity_place", running=True, mode="microwave"), _g(19.0, bowl_at="cavity_place", mode=None)]
    rec = SGL.evaluate(SGL.load(PROG, graphs[0]), graphs)
    by = {s["id"]: s for s in rec["subgoals"]}
    assert by["loaded"]["first_true"] == {"command": 3, "t_s": 12.0} and by["loaded"]["satisfied"]
    assert by["door_closed"]["first_true"] == {"command": 3, "t_s": 12.0}             # false after 1, true again after 3: a real transition
    assert by["started"]["first_true"] == {"command": 4, "t_s": 15.0}
    assert by["stopped"]["holds_from"] == {"command": 5, "t_s": 19.0} and by["stopped"]["first_true"] == {"command": 0, "t_s": 1.0} and by["stopped"]["true_at_end"]
    assert by["no_ice"]["holds_from"] == {"command": 0, "t_s": 1.0} and by["no_ice"]["satisfied"]
    assert not by["ice"]["satisfied"] and by["ice"]["first_true"] is None
    assert rec["success"] is False and rec["n_satisfied"] == 5 and rec["n_subgoals"] == 6 and rec["t_ref_s"] == 19.0
    still = SGL.evaluate(SGL.load({"subgoals": [PROG["subgoals"][1]]}, graphs[0]), [graphs[0], graphs[0]])
    assert still["subgoals"][0]["first_true"] is None and still["success"] is False      # true from the start, never flipped: not a milestone

def test_min_on_a_non_numeric_attribute_is_an_error():
    with pytest.raises(SGL.SubgoalError, match="mode"):
        SGL.holds(SGL.load({"subgoals": [{"id": "x", "words": "w", "all": [{"node": "device", "attr": "mode", "min": 1}]}]}, _g(1.0))[0].atoms[0], _g(1.0, mode="microwave"))

def test_write_table(tmp_path):
    p = SGL.write_table([{"program": "a", "device": "d", "n_subgoals": 2, "n_satisfied": 2, "success": True, "t_ref_s": 10.5}], tmp_path / "t.md")
    assert p.read_text().splitlines()[0].startswith("| program |") and "| a | d | 2 | 2 | yes | 10.5 |" in p.read_text()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_subgoals.py -q 2>&1 | tail -3`
Expected: ERROR `No module named 'device_video.semantic.subgoals'`.

- [ ] **Step 3: Implement `subgoals.py`** as specified. `"device"` resolves to the single node of kind `device` in `graph0`. The `not` op is `!=`. `is` compares with `==` after no coercion (ints and floats compare equal in Python; strings exactly).

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_subgoals.py -q 2>&1 | tail -3`
Expected: all passed (14 incl. the parametrized cases).

- [ ] **Step 5: Record** `Task 4: complete (…)`.

---

### Task 5: Sub-goals for the 18 task programs, the progress record, `semantic progress`

**Files:**
- Modify: the 18 `config/programs/<task>.yaml` (append `subgoals:`), `device_video/semantic/program.py` (`expand_and_write`, new `progress_program`, `progress_all`), `device_video/cli.py` (`semantic progress`)
- Test: `tests/test_coffee_programs.py` (append), `tests/test_subgoals.py` (append)

**Interfaces:**
- Consumes: Task 3 `Session.graphs`, Task 4 `load`, `evaluate`, `write_table`.
- Produces: `expand_and_write` writes `"progress": evaluate(load(prog, s.graphs[0]), s.graphs)` (or `None`); `program.progress_program(path) -> dict` — expands the program in memory, and if `outputs/runs/<id>_seed<seed>/sequence.yaml` exists compares its `steps` list with the fresh `seq["steps"]`: on a difference raises `ProgressRefused(f"{run_id}: the run's steps differ from today's expansion (re-bake needed); nothing written")` before any file is written; otherwise calls `expand_and_write`, re-runs `achieved_values` when `targets.npz` exists and rewrites both `semantic.json` files exactly as `run_program` does; returns the record. `program.progress_all(programs=None) -> int` — every `config/programs/*.yaml` (or the given ids), prints one line per program (`ok <id> success=True 7/7` / `none <id> (no sub-goals)` / `refused <id>: …`), writes `results/human_device_simulation/tables/task_progress.md` with the task rows in `config/programs` order, returns 1 if anything was refused. CLI: `semantic progress [--program ID ...] [--all]`.

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_coffee_programs.py
TASKS = ["coffee_bean_to_cup", "coffee_iced_americano", "coffee_latte", "coffee_cleanup", "coffee_make_espresso", "coffee_steam_milk", "coffee_program", "coffee_setup",
         "microwave_v2_cook", "microwave_v2_reheat", "microwave_v2_defrost", "microwave_v2_set_clock", "microwave_use", "printer_use",
         "range_boil", "range_bake", "range_set_clock", "range_stockpot"]

@needs_scenes
@pytest.mark.parametrize("pid", TASKS)
def test_every_task_program_succeeds_on_its_subgoals(pid):
    from device_video.semantic import subgoals as SGL
    prog = load_program(CONFIG / "programs" / f"{pid}.yaml")
    s = session_for(prog)
    rec = SGL.evaluate(SGL.load(prog, s.graphs[0]), s.graphs)
    assert rec["success"], [(x["id"], x["when"], x["first_true"], x["true_at_end"]) for x in rec["subgoals"] if not x["satisfied"]]
    assert all(x["first_true"]["command"] >= 1 for x in rec["subgoals"] if x["when"] == "once")

@needs_scenes
def test_cleanup_locked_in_holds_from_the_last_command():
    from device_video.semantic import subgoals as SGL
    prog = load_program(CONFIG / "programs" / "coffee_cleanup.yaml")
    s = session_for(prog)
    rec = SGL.evaluate(SGL.load(prog, s.graphs[0]), s.graphs)
    ready = next(x for x in rec["subgoals"] if x["id"] == "ready")
    assert ready["holds_from"]["command"] == 8 and ready["first_true"]["command"] == 0 and rec["t_ref_s"] > 30

@needs_scenes
def test_probe_programs_have_no_subgoals():
    from device_video.semantic import subgoals as SGL
    for f in sorted(glob.glob(str(CONFIG / "programs" / "*.yaml"))):
        prog = load_program(f)
        if prog["program_id"].startswith(("fam_", "space_")):
            assert "subgoals" not in prog, prog["program_id"]
        else:
            assert prog["program_id"] in TASKS and len(prog["subgoals"]) >= 1
```

```python
# append to tests/test_subgoals.py
def test_progress_refuses_a_run_with_different_steps():
    from device_video.semantic.program import ProgressRefused, progress_program
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "config" / "programs"
    sem = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic/fam_move_fl/semantic.json")
    before = sem.stat().st_mtime
    with pytest.raises(ProgressRefused, match="fam_move_fl_seed37"):
        progress_program(root / "fam_move_fl.yaml")
    assert sem.stat().st_mtime == before
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_coffee_programs.py tests/test_subgoals.py -q -k "subgoals or holds_from or probe or refuses" 2>&1 | tail -5`
Expected: `test_every_task_program_succeeds_on_its_subgoals` fails with `TypeError` (`load` returns None → `evaluate(None, …)`), `test_probe_programs_have_no_subgoals` fails on the first task, `test_progress_refuses…` fails with `ImportError`.

- [ ] **Step 3: Probe the two thresholds that depend on a sign convention**

Run: `python - <<'EOF'
from device_video.semantic.session import Session
s = Session("coffee_machine"); s.step("turn the grind size dial 45 degrees clockwise"); s.step("turn the grind amount dial 50 degrees counter-clockwise")
print(round(s.logic.grind_size(), 1), round(s.logic.dose_g(), 1))
EOF`
Expected: `11.3 14.4` → atoms `grind_size min 11`, `dose_g max 15`. If it prints `5.7 21.6` the sign is the other way: use `grind_size max 6`, `dose_g min 21` and say so in the ledger.

- [ ] **Step 4: Append the `subgoals:` blocks to the 18 programs** — exactly these (string values quoted):

```yaml
# coffee_bean_to_cup
subgoals:
- {id: beans_in_hopper, words: fresh beans in the hopper from the bag, when: once, all: [{edge: contains, from: hopper, to: beans, min: 150}]}
- {id: cup_tared, words: dosing cup tared on the scale, when: once, all: [{edge: at, from: dosing_cup, to: scale_place}, {node: device, attr: tare_g, min: 0.01}]}
- {id: dosed, words: 18 g of grounds in the portafilter, when: once, all: [{edge: contains, from: portafilter, to: grounds, min: 17}]}
- {id: tamped_locked, words: tamped and locked in the group head, when: once, all: [{node: portafilter, attr: tamped, is: true}, {edge: locked_in, from: portafilter, to: group_locked}]}
- {id: shot_in_range, words: a double shot pulled, in range, when: once, all: [{node: device, attr: last_shot.key, is: "2 cup"}, {node: device, attr: last_shot.stopped, is: false}, {node: device, attr: last_shot.verdict, is: "in range"}]}
- {id: espresso_in_cup, words: 60 mL of espresso with crema in the cup, back on the counter, all: [{edge: contains, from: cup, to: espresso, min: 55}, {node: cup, attr: crema, is: true}, {edge: at, from: cup, to: home}]}
- {id: idle, words: nothing running, all: [{node: device, attr: busy, is: false}]}
# coffee_iced_americano
subgoals:
- {id: ice, words: 3 scoops of ice in the glass, when: once, all: [{edge: contains, from: glass, to: ice, min: 75}]}
- {id: shot, words: a single shot pulled into the cup, when: once, all: [{node: device, attr: last_shot.key, is: "1 cup"}, {node: device, attr: last_shot.stopped, is: false}]}
- {id: americano, words: espresso and hot water over the ice, glass back on the counter, all: [{edge: contains, from: glass, to: espresso, min: 25}, {edge: contains, from: glass, to: hot_water, min: 60}, {edge: at, from: glass, to: home}]}
- {id: idle, words: nothing running, steam dial off, all: [{node: device, attr: busy, is: false}, {node: device, attr: steam, is: "off"}]}
# coffee_latte
subgoals:
- {id: milk_in_jug, words: 150 mL of milk in the jug, when: once, all: [{edge: contains, from: jug, to: milk, min: 150}]}
- {id: foamed, words: milk steamed in the jug, when: once, all: [{node: jug, attr: foamed, is: true}]}
- {id: shot, words: a double shot pulled into the cup, when: once, all: [{node: device, attr: last_shot.key, is: "2 cup"}, {node: device, attr: last_shot.stopped, is: false}]}
- {id: latte, words: steamed milk on the shot, cup back on the counter, all: [{edge: contains, from: cup, to: espresso, min: 55}, {edge: contains, from: cup, to: milk, min: 100}, {edge: at, from: cup, to: home}]}
- {id: idle, words: steam dial off, wand back, nothing running, all: [{node: device, attr: steam, is: "off"}, {node: steam_wand, attr: open, max: 0.05}, {node: device, attr: busy, is: false}]}
# coffee_cleanup
subgoals:
- {id: knocked, words: the spent puck knocked into the knock box, when: once, all: [{edge: contains, from: knock_box, to: puck, min: 1}]}
- {id: purged, words: the steam wand purged into the drip tray, when: once, all: [{edge: contains, from: drip_tray, to: water, min: 10}]}
- {id: tray_out, words: drip tray pulled out, when: once, all: [{node: drip_tray, attr: open, min: 0.5}]}
- {id: ready, words: clean portafilter locked in, tray in, tank refilled, all: [{node: portafilter, attr: puck, is: false}, {edge: locked_in, from: portafilter, to: group_locked}, {node: drip_tray, attr: open, max: 0.05}, {edge: contains, from: water_tank, to: water, min: 750}]}
- {id: idle, words: steam dial off, nothing running, all: [{node: device, attr: steam, is: "off"}, {node: device, attr: busy, is: false}]}
# coffee_make_espresso
subgoals:
- {id: dosed, words: 18 g of grounds in the portafilter, when: once, all: [{edge: contains, from: portafilter, to: grounds, min: 17}]}
- {id: tamped_locked, words: tamped and locked in the group head, when: once, all: [{node: portafilter, attr: tamped, is: true}, {edge: locked_in, from: portafilter, to: group_locked}]}
- {id: shot, words: a double shot pulled, when: once, all: [{node: device, attr: last_shot.key, is: "2 cup"}, {node: device, attr: last_shot.stopped, is: false}]}
- {id: espresso_in_cup, words: espresso with crema in the cup, back on the counter, all: [{edge: contains, from: cup, to: espresso, min: 55}, {node: cup, attr: crema, is: true}, {edge: at, from: cup, to: home}]}
- {id: idle, words: nothing running, all: [{node: device, attr: busy, is: false}]}
# coffee_steam_milk
subgoals:
- {id: locked, words: portafilter locked in the group head, when: once, all: [{edge: locked_in, from: portafilter, to: group_locked}]}
- {id: wand_out, words: steam wand swung out, when: once, all: [{node: steam_wand, attr: open, min: 0.5}]}
- {id: jug_under, words: jug under the wand, when: once, all: [{edge: at, from: jug, to: jug_place}]}
- {id: steamed, words: steam run for 4 s, when: once, all: [{node: device, attr: steam_s_total, min: 4}]}
- {id: done, words: steam dial off, jug set down beside the machine, all: [{node: device, attr: steam, is: "off"}, {edge: at, from: jug, to: jug_down}, {node: device, attr: busy, is: false}]}
# coffee_program
subgoals:
- {id: on, words: machine switched on, all: [{node: device, attr: power, is: true}]}
- {id: programmed, words: single-shot dose programmed, all: [{node: device, attr: programmed, is: "1 cup"}]}
- {id: idle, words: nothing running, all: [{node: device, attr: busy, is: false}]}
# coffee_setup   (thresholds from Step 3)
subgoals:
- {id: tray_out, words: drip tray pulled out, when: once, all: [{node: drip_tray, attr: open, min: 0.5}]}
- {id: dialled, words: grind size and dose changed, all: [{node: device, attr: grind_size, min: 11}, {node: device, attr: dose_g, max: 15}]}
- {id: tray_in, words: drip tray pushed back in, all: [{node: drip_tray, attr: open, max: 0.05}]}
# microwave_v2_cook
subgoals:
- {id: loaded, words: bowl inside, door closed, when: once, all: [{edge: at, from: bowl, to: cavity_place}, {node: door, attr: open, max: 0.05}]}
- {id: time_set, words: 2:25 at full microwave power set, when: once, all: [{node: device, attr: mode, is: "microwave"}, {node: device, attr: set_time_s, is: 145}]}
- {id: started, words: cycle running, when: once, all: [{node: device, attr: running, is: true}]}
- {id: stopped, words: cycle stopped and cleared, all: [{node: device, attr: running, is: false}, {node: device, attr: mode, is: null}]}
- {id: unloaded, words: bowl back on the counter, all: [{edge: at, from: bowl, to: home}]}
# microwave_v2_reheat
subgoals:
- {id: loaded, words: mug inside, door closed, when: once, all: [{edge: at, from: mug, to: cavity_place}, {node: door, attr: open, max: 0.05}]}
- {id: started, words: cycle running with 1:00 from two +30 s presses, when: once, all: [{node: device, attr: running, is: true}, {node: device, attr: remaining_s, min: 55}]}
- {id: stopped, words: cycle stopped and cleared, all: [{node: device, attr: running, is: false}, {node: device, attr: mode, is: null}]}
- {id: unloaded, words: mug back on the counter, all: [{edge: at, from: mug, to: home}]}
# microwave_v2_defrost
subgoals:
- {id: loaded, words: bowl inside, door closed, when: once, all: [{edge: at, from: bowl, to: cavity_place}, {node: door, attr: open, max: 0.05}]}
- {id: weight_set, words: Power Defrost with 300 g set, when: once, all: [{node: device, attr: mode, is: "defrost"}, {node: device, attr: weight_g, is: 300}]}
- {id: started, words: cycle running, when: once, all: [{node: device, attr: running, is: true}]}
- {id: stopped, words: cycle stopped and cleared, all: [{node: device, attr: running, is: false}, {node: device, attr: mode, is: null}]}
- {id: unloaded, words: bowl back on the counter, all: [{edge: at, from: bowl, to: home}]}
# microwave_v2_set_clock
subgoals:
- {id: clock, words: clock set to 6:30, all: [{node: device, attr: clock, is: "6:30"}, {node: device, attr: mode, is: null}]}
- {id: idle, words: not running, all: [{node: device, attr: running, is: false}]}
# microwave_use
subgoals:
- {id: loaded, words: bowl inside, door closed, when: once, all: [{edge: at, from: bowl, to: cavity_place}, {node: door, attr: open, max: 0.05}]}
- {id: time_set, words: timer at 2 minutes, when: once, all: [{node: device, attr: set_time_s, is: 120}]}
- {id: started, words: cycle running, when: once, all: [{node: device, attr: running, is: true}]}
- {id: stopped, words: cycle stopped by the door, all: [{node: device, attr: running, is: false}]}
- {id: unloaded, words: bowl back on the counter, all: [{edge: at, from: bowl, to: home}]}
# printer_use
subgoals:
- {id: tray_out, words: paper tray pulled out, when: once, all: [{node: paper_tray, attr: open, min: 0.5}]}
- {id: paper_in, words: paper stack in the tray, when: once, all: [{edge: at, from: paper_stack_desk, to: paper_stack_place}]}
- {id: ready, words: tray closed with paper loaded, all: [{node: paper_tray, attr: open, max: 0.05}, {node: device, attr: paper, is: true}]}
- {id: printed, words: a page printed, all: [{node: device, attr: pages_printed, min: 1}, {node: device, attr: busy, is: false}]}
# range_boil
subgoals:
- {id: pan_on, words: saucepan on the front-left zone, when: once, all: [{edge: at, from: saucepan, to: zone_fl}]}
- {id: heating, words: front-left zone at level 5 and hot, when: once, all: [{node: device, attr: levels.fl, is: 5}, {node: device, attr: hot.fl, is: true}]}
- {id: off, words: every zone off, pan back on the counter, all: [{node: device, attr: levels.fl, is: 0}, {node: device, attr: levels.fr, is: 0}, {node: device, attr: levels.rl, is: 0}, {node: device, attr: levels.rr, is: 0}, {edge: at, from: saucepan, to: home}]}
# range_bake
subgoals:
- {id: set, words: 400 °F set, when: once, all: [{node: device, attr: temp_f, is: 400}]}
- {id: bake, words: oven in bake mode at 400 °F, preheating, all: [{node: device, attr: mode, is: "bake"}, {node: device, attr: temp_f, is: 400}, {node: device, attr: oven_heat_s, min: 4}]}
# range_set_clock
subgoals:
- {id: two, words: clock display at 2:00, when: once, all: [{node: device, attr: oven_display, is: "2:00"}]}
- {id: one, words: one step back to 1:00, all: [{node: device, attr: clock, is: "1:00"}]}
# range_stockpot
subgoals:
- {id: heating, words: front-right zone at level 7 and hot, when: once, all: [{node: device, attr: levels.fr, is: 7}, {node: device, attr: hot.fr, is: true}]}
- {id: off, words: every zone off, all: [{node: device, attr: levels.fl, is: 0}, {node: device, attr: levels.fr, is: 0}, {node: device, attr: levels.rl, is: 0}, {node: device, attr: levels.rr, is: 0}]}
```

- [ ] **Step 5: Run the 18-program test; fix thresholds only where the graph proves the design's number wrong** (record every such change as a `Ruling:` in the ledger with the measured value).

Run: `pytest tests/test_coffee_programs.py -q -k "subgoals or holds_from or probe" 2>&1 | tail -8`
Expected: 20 passed.

- [ ] **Step 6: Implement `progress_program`, `progress_all`, `ProgressRefused` in program.py and the CLI subparser**, then write the record in `expand_and_write`.

- [ ] **Step 7: Regenerate every program and check the outputs**

Run: `python -m device_video semantic progress --all 2>&1 | tail -40`
Expected: 18 `ok … success=True`, 15 `none …`, 4 `refused fam_move_… nothing written`; exit code 1 (the refusals); `results/human_device_simulation/tables/task_progress.md` has 18 rows.
Run: `python -c "import json; d=json.load(open('/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/coffee_iced_americano_seed37/semantic.json')); p=d['progress']; print(p['success'], p['t_ref_s'], [(s['id'], (s['first_true'] or s['holds_from'])['command']) for s in p['subgoals']]); m=json.load(open('/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/coffee_iced_americano_seed37/manifest.json')); print(m['timing']['total_s'])"`
Expected: `True <t_ref_s> [('ice', 1), ('shot', 10), ('americano', 17), ('idle', 16)]` then `129.33`; `t_ref_s` is within 1.5 s of the manifest's total (if the ids' commands differ, read the record and explain in the ledger before changing anything); the run's `actions[*].achieved` are still present.

- [ ] **Step 8: Full suite**

Run: `pytest -q 2>&1 | tail -3`
Expected: all passed (≥ 270 + the new tests); the byte-identity test still passes.

- [ ] **Step 9: Record** `Task 5: complete (…)`.

---

### Task 6: The pages

**Files:**
- Modify: `device_video/catalog.py` (`_subgoal_strip` new, `_task_block`, `_action_table`, `build_catalog`, `_semantic_page`, `_CSS`), `device_video/space_page.py` (the `_task_block` call), `device_video/pipeline_page.py` (`page`)
- Test: `tests/test_catalog.py` (append)

**Interfaces:**
- Consumes: the `progress` record of Task 5 (`_semantic_record(pid, run_dir).get("progress")`).
- Produces: `catalog._subgoal_strip(progress: dict | None, seek_id: str | None) -> str` — `None` → `<p class="small nosg">no sub-goals (coverage program)</p>`; else `<div class="subgoals">` with one `<span class="sg ok|no[ tl-bar]" data-seek="t" data-end="t" title="<id> · once|end">✓|✗ words <i>#k · t s</i></span>` per sub-goal (`k`/`t` from `first_true` for `once`, `holds_from` for `end`; an unsatisfied sub-goal has no `<i>` and no seek); `_task_block(seq_id, seq, goal, run_dir, man, ep, cat, progress=None)` — the strip right after `<p class="goal small" …>`, and in the header span `done · 4/4 sub-goals` / `not done · 3/4 sub-goals` when `progress` is a dict; `_action_table(sem)` — in the sentence cell of command k a `<span class="sgmark" title="sub-goal: <words>">◆</span>` for every sub-goal whose `first_true` (once) / `holds_from` (end) command is k ≥ 1; `build_catalog`: `n_done` per device → device header `N tasks · M done`, device card the same, overview tile `(f"{done}/{len(sequences)}", "tasks done")` after `"tasks"`; `_semantic_page`, `space_page.page` and `pipeline_page.page` pass `progress=sem.get("progress")` to `_task_block`; `pipeline_page.page` also adds `<h3>Progress record</h3>{_subgoal_strip(sem.get("progress"), rid)}` after the display states.
- CSS (catalog `_CSS`): `.subgoals{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 10px}.sg{display:inline-flex;gap:6px;align-items:baseline;border:1px solid var(--line);border-left:4px solid #f2784b;border-radius:6px;padding:3px 8px;font-size:.84rem;color:var(--ink);background:var(--panel-2)}.sg.ok{border-left-color:#4fc3a1}.sg i{font-style:normal;color:var(--muted);font-family:"IBM Plex Mono",monospace;font-size:.76rem}.sg.tl-bar{cursor:pointer}.sgmark{color:var(--muted);margin-left:6px;cursor:help}.nosg{margin:4px 0 10px}`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_catalog.py`)

```python
PROGRESS = {"subgoals": [{"id": "ice", "words": "ice in the glass", "when": "once", "first_true": {"command": 1, "t_s": 12.2}, "holds_from": None, "true_at_end": True, "satisfied": True},
                         {"id": "done", "words": "glass on the counter", "when": "end", "first_true": {"command": 0, "t_s": 1.0}, "holds_from": {"command": 17, "t_s": 118.9}, "true_at_end": True, "satisfied": True},
                         {"id": "milk", "words": "milk in the cup", "when": "end", "first_true": None, "holds_from": None, "true_at_end": False, "satisfied": False}],
            "success": False, "n_satisfied": 2, "n_subgoals": 3, "t_ref_s": 129.3}

def test_subgoal_strip_shows_satisfying_command():
    html = catalog._subgoal_strip(PROGRESS, "coffee_iced_americano_seed37")
    assert html.count('class="sg ok tl-bar"') == 2 and 'class="sg no"' in html
    assert '✓ ice in the glass <i>#1 · 12.2 s</i>' in html and 'data-seek="12.20"' in html and '#17 · 118.9 s' in html and "✗ milk in the cup" in html
    assert "data-seek" not in catalog._subgoal_strip(PROGRESS, None) and catalog._subgoal_strip(None, "x") == '<p class="small nosg">no sub-goals (coverage program)</p>'

def test_task_block_header_counts_subgoals(tmp_path):
    seq, steps, effects, measured = _seq("printer_use")
    block = catalog._task_block("printer_use", seq, ("g", "f"), None, None, None, tmp_path, progress=PROGRESS)
    assert "not done · 2/3 sub-goals" in block and block.index('class="subgoals"') > block.index('class="goal small"')
    plain = catalog._task_block("printer_use", seq, ("g", "f"), None, None, None, tmp_path)
    assert "no sub-goals (coverage program)" in plain and "sub-goals" not in plain.split('<p class="goal small"')[0]

def test_action_table_marks_the_rows_that_satisfied_a_subgoal():
    sem = {"actions": [{"text": f"c{i}", "status": "succeeded", "family": "move"} for i in range(1, 18)], "progress": PROGRESS}
    rows = catalog._action_table(sem).split("<tr")[2:]
    assert 'title="sub-goal: ice in the glass">◆' in rows[0] and 'title="sub-goal: glass on the counter">◆' in rows[16] and "◆" not in rows[1]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_catalog.py -q 2>&1 | tail -3`
Expected: 3 new FAIL (`AttributeError: module 'device_video.catalog' has no attribute '_subgoal_strip'`, `TypeError: unexpected keyword argument 'progress'`).

- [ ] **Step 3: Implement** the strip, the block, the table marker, the counts, the tile, the probe-page calls, the pipeline row and the CSS.

- [ ] **Step 4: Run the tests and build the site**

Run: `pytest tests/test_catalog.py tests/test_site_check.py -q 2>&1 | tail -3`
Expected: all passed.
Run: `SKIP_PUBLISH=1 bash tools/publish_site.sh "build only" 2>&1 | tail -5` — if the script has no build-only switch, run the `site build` line from it directly (`python -m device_video site build --runs <the RUNS list in the script> --profile preview`).
Expected: `check ok=True`, 111 videos.
Run: `python - <<'EOF'
import re, pathlib
site = pathlib.Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/site")
n = sum(p.read_text().count('class="subgoals"') for p in site.glob("*.html"))
dev = sum(p.read_text().count('class="subgoals"') for p in site.glob("*.html") if p.name not in ("pipeline.html", "index.html", "space.html", "semantic.html", "actions.html"))
print("strips", n, "on device pages", dev, "tile", re.search(r'<b>(\d+/\d+)</b><span>tasks done', (site / "index.html").read_text()).group(1),
      "probe labels", sum(p.read_text().count("no sub-goals (coverage program)") for p in site.glob("*.html")))
EOF`
Expected: `strips 20 on device pages 18 tile 18/18 probe labels 19` (pipeline.html holds two: the example's block and the progress-record row).

- [ ] **Step 5: Look at it**

Run: `python tools/shot.py /gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/site <scratchpad>/shots_sg` and read `coffee_machine.html` and `microwave_v2.html` screenshots at 1280 and 420 px.
Expected: chips under the goal line, check/cross glyphs, no overflow at 420 px, no blue/teal text.

- [ ] **Step 6: Record** `Task 6: complete (…)`.

---

### Task 7: Publish, docs, logs

**Files:**
- Modify: `experiments/human_device_simulation/ACTION_SPACE.md` (new `## 12 Scene graph and sub-goals (2026-10-18)`), `README.md` (semantic/ line: `scene_graph`, `subgoals`; a sentence in **What**), `STATUS.md`, `claude_tasks/human_device_simulation/{readmelog,resultlog,paperlog,progress}.md`, `page/interactive_model_panel/experiments.json` (summary sentence + stats `"18/18 tasks done"`), memory `human-device-roster.md`.
- Run: `tools/publish_site.sh "Scene graph and sub-goal progress on every task block (2026-10-18)"`.

- [ ] **Step 1: ACTION_SPACE.md Sec. 12** — the graph (node kinds, edges, device attributes incl. the new counters), the YAML schema with the two atom forms and the `once`/`end` semantics, the progress record fields, the 18-row table (program, sub-goals, success, t_ref_s) copied from `results/…/tables/task_progress.md`, the exemption of the four `fam_move_*`, the empty-jug finding.

- [ ] **Step 2: README / STATUS / logs / paperlog** — readmelog: commands (`semantic progress --all`, test files), file list; resultlog: the table and the sentence "18/18 programs satisfy their sub-goals; t_ref per task"; paperlog: a short "Progress tracking via scene-graph state" paragraph in the paper's terms; progress.md entry; memory file updated (recipe: add `subgoals:` to a new program).

- [ ] **Step 3: Publish**

Run: `bash tools/publish_site.sh "Scene graph and sub-goal progress on every task block (2026-10-18)" 2>&1 | tail -15`
Expected: site check ok, commit pushed, live pages curl 200.
Then the panel: edit `page/interactive_model_panel/experiments.json` (summary + stats), `git -C page/interactive_model_panel commit -am "…" && git push`.

- [ ] **Step 4: Live check**

Run (after ~10 min): `curl -s https://jxb1st.github.io/human_device_simulation/coffee_machine.html | grep -c 'class="subgoals"'` → `8`; `python tools/coffee_page_check.py https://jxb1st.github.io/human_device_simulation/` → no console errors, no overflow; `curl -s https://jxb1st.github.io/interactive_model_panel/experiments.json | grep -c "tasks done"` → `1`.

- [ ] **Step 5: Record** `Task 7: complete (…)` and the final review per superpowers:executing-plans.
