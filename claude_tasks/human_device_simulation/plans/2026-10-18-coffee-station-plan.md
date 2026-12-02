# Coffee Station Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the coffee_machine scene a coffee station with a hopper lid, a three-position steam dial, a scale with a display and TARE key, eight new props, a contents ledger with fill-level visuals, `pour` / `add` families, and four workflow programs (bean to cup, iced americano, latte, cleanup) baked, rendered and published with the existing prompt / harness / pipeline.

**Architecture:** The asset grows inside the existing procedural builder and adapter (`blender/build_coffee_machine.py` → measured JSON → `device_video/coffee_machine.py` → `config/devices/coffee_machine.yaml`), props inside `blender/build_props.py` + `config/props.yaml`. A new `device_video/semantic/ledger.py` holds contents per container; `CoffeeMachineLogic` owns the ledger and all rates; `pour`/`add` become expander families emitting one new executor primitive (`pour`, with an optional scoop dip) implemented in `motion.py`; fill levels are a new persistent `state_fx` event shown by `bake_run.py`; the scale is a device display + contact key. Programs may carry `initial_state`.

**Tech Stack:** Python 3.11 (`/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`), Blender 4.5 (`/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender`), MuJoCo (key contacts), SLURM (`submit_jobs/human_device_simulation_bake.slurm` on gpu-h200-mig, `…_render.slurm` on gpu-h200), pytest. Always `export PYTHONPATH=/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation OPENBLAS_NUM_THREADS=2` and absolute paths. The experiment tree is not a git repository: the "commit" of every task is an entry in `claude_tasks/human_device_simulation/readmelog.md` (dated section, one bullet per task) — only `page/` clones are git repos.

**Spec:** `claude_tasks/human_device_simulation/plans/2026-10-18-coffee-station-design.md` (approved 2026-10-18).

## Global Constraints

- One device per scene; the station is one asset; no held state across commands; pours return the source in the same command.
- Units: beans/grounds g, liquids mL, ice in scoops (25 g each, 1 g = 1 mL of room); all rates authored constants (Sec. 4 of the spec).
- Scene default: hopper 60 g, jug empty, basket empty, tank 1200 mL, drip tray 0, bag 250 g, carton 1000 mL, pitcher 1500 mL, bucket 250 g, cup/glass/dosing cup empty; programs may override with `initial_state:`.
- Grind size domain 1 (finest) … 16 (coarsest); fine = 3, medium = 8, coarse = 14; θ = θmax·(size − 8.5)/7.5; start at 8.
- Shot: 1 CUP 30 mL, 2 CUP 60 mL; flow = 2.4 mL/s · 2^(θ/θmax) after 5 s pre-infusion; reported time includes pre-infusion; bands 2 CUP 25–35 s, 1 CUP 15–25 s; "too fast — grind finer" / "choked — grind coarser"; press the same key again to stop early.
- Grinder: dose 8–22 g over the grind-amount dial range (default 18 g), 2 g/s, needs lid closed, beans, a portafilter or dosing cup in the cradle. Hot water 15 mL/s. Steam: ≥ 100 mL of milk in the jug under the wand, 6 s → foamed; no jug → +10 mL drip tray.
- Pours are capped by source contents and destination room and the feedback says so; refusals only for state (lid, lock, empty basket, no cup, empty tank, no milk, empty source, full destination).
- Every new part, control, prop and place is used by at least one program; no internal ids in model-facing text; the 28 non-coffee programs re-expand byte-identically; 203+ tests pass; no GPU job without a CPU check frame first; no SLURM submission without the user's explicit go (the user authorised option A on 2026-10-18: re-bake and re-render every coffee run).

## Review Focus

1. "pour the espresso from the cup into the glass" when the cup holds 0 mL → refused `precondition_failed` ("the cup is empty") rather than a silent no-op (Task B4 test `test_pour_from_empty_source_is_refused`).
2. A wait of 2 s after 2 CUP (shorter than the pre-infusion) → no espresso yet, shot still running, feedback says "shot running, 0 mL so far"; the next wait continues it (Task B2 test `test_shot_spans_several_waits`).
3. "move the portafilter into the group head" while the dosing cup is in the cradle and the portafilter still holds grounds in the cradle → ordinary move; the grounds travel with the portafilter (ledger keyed by container, not place) (Task B2 test `test_contents_travel_with_the_container`).
4. "add 3 scoops of ice into the cup" (a 200 mL cup) → capped to the room, feedback says how many scoops went in (Task B4 test `test_add_caps_to_room`).
5. A program `initial_state` naming an unknown container or substance → `KeyError` at session start, not a default (Task B6 test `test_initial_state_rejects_unknown_rows`).

---

## Phase A — the asset (CPU only)

### Task A1: Hopper lid hinge, hot-water / deck / scale places, scale display + TARE key, hopper and tank fill regions

**Files:**
- Modify: `blender/build_coffee_machine.py` (:150-156 hopper; :231 pivots; :243-255 named_geoms; buttons loop :105-114)
- Modify: `device_video/coffee_machine.py` (:18-22 PANEL_CONTROLS/BUTTON_IDS; `write_textures` :108-117; `write_yaml` :142-219)
- Modify: `device_video/semantic/vocab.py` (`PART_NAMES` :22-31, `REGION_NAMES` :38-49)
- Test: `tests/test_coffee_machine.py`

**Interfaces:**
- Produces (YAML `parts`): `hopper_lid` hinge (`joint_range_rad [0, 1.75]`, `open_angle_rad 1.75`, `mechanism_default assisted_grasp`), `btn_tare` slide key (label `TARE`, physics = `BUTTON_PHYSICS`), `steam_dial` unchanged range `[-1.5, 1.5]`.
- Produces (YAML `anchors`): `hopper_lid_knob` (grip `knob_grip`, parent `hopper_lid`), `btn_tare_face` (grip `index_point`), places `hot_water_place`, `scale_place`, `deck_place`, `hopper_fill`, `tank_fill` (each `rotation_wxyz [1,0,0,0]`, no grip).
- Produces (YAML `displays`): `{"scale": {"material": "coffee_scale_display", "size": [600, 260], "color": [90, 170, 255], "idle": "0.0", "default": true}}`; the scale meshes `object.scale_pan`, `object.scale_body`, `object.scale_face` (face uses `emissive_image_material("coffee_scale_display", display_scale_idle.png)`), the TARE cap `btn_tare.cap` with pivot `btn_tare.pivot.btn_tare_slide` (slide +Y, face normal −Y), scale at device x = +0.26 … +0.41, y = −0.02 … +0.13 (right of the machine, on the counter plane z = BOT).
- Produces (vocab): `PART_NAMES["hopper_lid"] = ["hopper lid", "lid", "bean hopper lid"]`; `REGION_NAMES`: `hot_water_place` → ["under the hot water outlet", "under the hot-water outlet", "hot water outlet", "hot water spout"], `scale_place` → ["scale", "on the scale", "scale pan"], `deck_place` → ["top deck", "cup warmer", "warming tray", "top of the machine"], `hopper_fill` → ["hopper", "bean hopper", "grinder hopper", "beans hopper"], `tank_fill` → ["water tank", "tank", "reservoir"].

- [ ] **Step 1: Write the failing tests** in `tests/test_coffee_machine.py` (extend `test_generated_yaml`; a new `test_station_additions`):

```python
def test_station_additions(tmp_path):
    out = tmp_path / "coffee_machine.yaml"; cm.write_yaml(MEASURED, out); dev = yaml.safe_load(out.read_text())
    assert dev["parts"]["hopper_lid"]["joint_type"] == "hinge" and dev["parts"]["hopper_lid"]["open_angle_rad"] == pytest.approx(1.75)
    assert dev["parts"]["btn_tare"]["label"] == "TARE" and dev["parts"]["btn_tare"]["mechanism_default"] == "contact_dynamics"
    assert dev["displays"]["scale"]["material"] == "coffee_scale_display" and dev["displays"]["scale"]["idle"] == "0.0"
    for a in ("hot_water_place", "scale_place", "deck_place", "hopper_fill", "tank_fill"):
        assert "rotation_wxyz" in dev["anchors"][a] and "grip_template" not in dev["anchors"][a]
    assert dev["anchors"]["hopper_lid_knob"]["parent_part"] == "hopper_lid" and dev["anchors"]["btn_tare_face"]["grip_template"] == "index_point"
    assert dev["anchors"]["scale_place"]["position_m"][0] > 0.25            # right of the machine (steam side)
```
and in `test_textures_are_written`: `"display_scale_idle.png"` in `names`.

- [ ] **Step 2: Run** `pytest tests/test_coffee_machine.py -q` → FAIL (`KeyError: 'hopper_lid'`, missing png).
- [ ] **Step 3: Builder.** In `build_coffee_machine.py` replace the static lid (:155-156) by `lidp = make_pivot(P + "hopper_lid.pivot.hopper_lid_swing", (hx, hy + 0.061, TOP + 0.100), (1, 0, 0), "hopper_lid_swing", "hinge", (0.0, 1.75), root)` with the lid cylinder and knob renamed `hopper_lid.disc` / `hopper_lid.knob` parented to `lidp`; append `lidp` to `pivots`. Add the scale: `object.scale_body` (box 0.15 × 0.15 × 0.014 at (0.335, 0.055, BOT + 0.007)), `object.scale_pan` (cylinder r 0.060 h 0.004 at z BOT + 0.016), `object.scale_face` (`labelled_box` 0.050 × 0.0006 × 0.018 on the front face at y = −0.02, material `emissive_image_material("coffee_scale_display", tex_dir/"display_scale_idle.png")`), the TARE button at (0.395, −0.02, BOT + 0.007) built like the panel buttons (r 0.006) but from a new `SCALE_BUTTONS = {"tare": (0.395, BOT + 0.007)}` dict (keys loop: `for kid in tman["buttons"]` keeps PANEL_X; a second loop for scale buttons). Device effect objects (hidden at build): `object.fx_hot_water` (stream cylinder r 0.002 from the outlet tip down to the grid), `object.fx_hopper_beans_1` / `_2` (bean heaps at two levels, replacing the static `object.hopper_beans`), `water_tank.fx_tank_fill_1..3` (water columns inside the tank body, children of the tank pivot); `write_yaml` lists them under `illustrative_effects`. `named_geoms` += `hot_water_place` ((0.075, ALCOVE_Y − 0.030, GRID_Z) — under the outlet, on the grid), `scale_place` ((0.335, 0.055, BOT + 0.018)), `deck_place` ((0.045, 0.085, TOP + 0.003)), `hopper_fill` ((hx, hy, TOP + 0.100)), `tank_fill` ((tk[0], tk[1], tk[2] + 0.120)), `hopper_lid_knob` (the knob's world centre, axis +Z), `scale_face` center/normal. Measure keys from both loops (`measured["keys"]` gains `tare` with its face).
- [ ] **Step 4: Adapter.** `coffee_machine.py`: `BUTTON_IDS` unchanged; add `SCALE_BUTTON_IDS = ["tare"]`, `BUTTON_LABELS["tare"] = "TARE"`; `write_textures` also writes `display_scale_idle.png` via `display.seven_segment_image("0.0", (600, 260), on=(90, 170, 255, 255))` and `textures.json["scale_buttons"]`. `write_yaml`: `parts["hopper_lid"] = hinge("hopper_lid", "hopper_lid_swing", "assisted_grasp", open_angle_rad=1.75)`; keys loop unchanged (it iterates `m["keys"]`, so `btn_tare` comes for free); anchors: `hopper_lid_knob` {parent_part hopper_lid, position ng["hopper_lid_knob"]["center"], approach_dir_world [0,0,1], handle_axis_world [0,0,1], approach_distance_m 0.08, grip_template knob_grip}; the five places from `ng` with `rotation_wxyz [1,0,0,0]`; `doc["displays"] = {...}` as in Interfaces; `catalog.views` += a `scale` close-up.
- [ ] **Step 5: Vocab words** (Interfaces). Also add `"hopper_lid"` words to `PART_NAMES`.
- [ ] **Step 6: Rebuild the asset** (login node, ~1 min): `python -m device_video.coffee_machine textures --out <tex dir from config>`; Blender build command from README :100-107; `python -m device_video.coffee_machine yaml --measured … --out config/devices/coffee_machine.yaml`. Run `pytest tests/test_coffee_machine.py tests/test_scene.py -q` → PASS.
- [ ] **Step 7: Log** in readmelog (A1 bullet).

### Task A2: Props — eight new props, bottomless portafilter, fill meshes

**Files:**
- Modify: `blender/build_props.py` (functions after :152 `cup()`, dict :215-217, measured :223-232)
- Modify: `config/props.yaml` (:33-60)
- Modify: `device_video/semantic/vocab.py` (`PROP_NAMES` :32-37, container ids :206)
- Test: `tests/test_props_coffee.py` (new)

**Interfaces:**
- Produces prop ids: `bean_bag`, `dosing_cup`, `glass`, `ice_bucket`, `scoop`, `milk_carton`, `water_pitcher`, `knock_box` (+ existing `portafilter` now bottomless: no spouts, a 54 mm basket, origin bottom of the basket ring).
- Every container prop carries hidden child meshes named `prop.<id>.fx_<group>_<k>`: cup/glass `fx_<id>_fill_1..4` (liquid columns at 25/50/75/100 %) and `fx_<id>_crema`, `fx_<id>_foam`; glass `fx_glass_ice_1..3`; jug `fx_jug_fill_1..3`, `fx_jug_foam`; dosing_cup `fx_dosing_cup_grounds`; portafilter `fx_portafilter_grounds`, `fx_portafilter_puck`; bean_bag none; knock_box `fx_knock_box_puck`; the device gets `object.fx_hopper_beans_1/2` (replaces the static `object.hopper_beans`), `water_tank.fx_tank_fill_1..3`, `object.fx_hot_water` (stream under the outlet), `object.fx_knock` none (the puck appearing is the state). Streams for pours are `prop.<id>.fx_pour` (a thin stream from the lip, pointing −Z after the tilt).
- props.yaml rows (bbox from the measured JSON, origin bottom centre): masses bean_bag 0.30, dosing_cup 0.12, glass 0.25, ice_bucket 0.60, scoop 0.08, milk_carton 1.05, water_pitcher 0.55, knock_box 1.20; grasps: bean_bag `body` (side wrap, approach +X), dosing_cup `rim` (pinch_side, approach +Z), glass `body` (side_wrap, +X), ice_bucket `handle`, scoop `handle` (bar_grip, +Z), milk_carton `body` (side_wrap, +X), water_pitcher `handle` (handle_wrap, +X), knock_box `rim` (bar_hook; only so the grounder can treat it as an object).
- `PROP_NAMES` words: bean_bag ["bean bag", "bag of beans", "coffee bag", "beans", "bag"], dosing_cup ["dosing cup", "dose cup", "grounds cup"], glass ["glass", "tall glass", "iced glass"], ice_bucket ["ice bucket", "bucket", "ice"], scoop ["scoop", "ice scoop"], milk_carton ["milk carton", "carton", "milk"], water_pitcher ["water pitcher", "pitcher", "water jug"], knock_box ["knock box", "knockbox", "grounds bin"]; container ids += the new ones except scoop.

- [ ] **Step 1: Failing test** `tests/test_props_coffee.py`:
```python
def test_props_yaml_has_the_station_props():
    props = yaml.safe_load((CONFIG / "props.yaml").read_text())["props"]
    for pid in ("bean_bag", "dosing_cup", "glass", "ice_bucket", "scoop", "milk_carton", "water_pitcher", "knock_box"):
        assert props[pid]["object"] == f"prop.{pid}" and props[pid]["grasps"] and props[pid]["mass_kg"] > 0
    assert props["portafilter"]["bbox"]["min"][1] < -0.14                                   # the handle still points to -Y
def test_props_blend_lists_fill_meshes():   # reads the measured JSON written by build_props
    m = json.loads(Path(PROPS_MEASURED).read_text())
    assert {"fx_cup_fill_1", "fx_cup_fill_4", "fx_cup_crema", "fx_glass_ice_3", "fx_jug_foam", "fx_portafilter_puck", "fx_dosing_cup_grounds"} <= set(m["fx_objects"])
```
- [ ] **Step 2: Run** → FAIL (`KeyError: 'bean_bag'`).
- [ ] **Step 3: Build functions** in `build_props.py` with `lathe` / boxes: `bean_bag()` (box 0.10 × 0.06 × 0.18 with a rolled top box, label material "KENYA / roasted on 2026-10-10" via `label_material`), `dosing_cup()` (lathe r 0.030 h 0.060), `glass()` (lathe double wall r 0.038 h 0.120), `ice_bucket()` (lathe r 0.065 h 0.130 + handle), `scoop()` (half-sphere r 0.025 + handle 0.12), `milk_carton()` (box 0.07 × 0.07 × 0.19, label), `water_pitcher()` (lathe r 0.065 h 0.200 + handle at +X), `knock_box()` (box 0.16 × 0.14 × 0.10 open top + a rubber bar across). Fill meshes per Interfaces as hidden children (`hide_render = hide_viewport = True`), named exactly. Portafilter: remove the spouts, add a basket cup. `main()` adds them to `props` and masses; measured JSON gains `"fx_objects": [names]` and grasp centres.
- [ ] **Step 4: props.yaml rows + PROP_NAMES + container ids.** Build the props blend (README command for `build_props.py`).
- [ ] **Step 5: Run** `pytest tests/test_props_coffee.py tests/test_scene.py -q` → PASS. Log A2.

### Task A3: Scene layout, places on props, reach check, build

**Files:**
- Modify: `config/scenes/coffee_machine.yaml` (props :20-24, anchors :25-27, human stance :16-18)
- Modify: `device_video/semantic/vocab.py` (`REGION_NAMES`: `knock_rest` → ["knock box", "on the knock box", "knockbox"], `bucket_dip` hidden from moves)
- Test: `tests/test_semantic.py` (new `test_coffee_station_places`)

**Interfaces:**
- Scene props (x, y on the counter, metres): portafilter (0.30, 0.12), tamper (0.42, 0.10), cup (−0.28, 0.12), glass (−0.40, 0.12), jug (0.50, 0.22), dosing_cup (0.36, 0.22), bean_bag (−0.42, 0.30), milk_carton (0.60, 0.30), water_pitcher (−0.58, 0.28), ice_bucket (−0.56, 0.12), scoop (−0.47, 0.22), knock_box (0.22, 0.34). The scale is part of the device (x ≈ 0.26–0.41, y −0.02 … 0.13 in device frame → world y 0.28–0.43 at the device pose). Adjust any position the reach check (Step 4) rejects, and move the stance (`human.stand_position_m`) if a device place fails; record the final numbers in the scene comments.
- Scene anchors: `knock_rest: {position_m: [0.22, 0.34, 0.90 + 0.10], on_object: knock_box}` (portafilter origin on the bar), `bucket_dip: {position_m: [-0.56, 0.12, 0.90 + 0.06], on_object: ice_bucket}` (scoop dip point), keep `tamp_on_basket`, `jug_down`.

- [ ] **Step 1: Failing test**:
```python
@needs_scenes
def test_coffee_station_places():
    g = SceneGraph("coffee_machine")
    assert {e.id for e in g.of_kind("object")} >= {"bean_bag", "dosing_cup", "glass", "ice_bucket", "scoop", "milk_carton", "water_pitcher", "knock_box"}
    assert g.by_id["knock_rest"].extra["on_object"] == "knock_box" and "hopper" in g.by_id["hopper_fill"].names
    assert g.by_id["hopper_lid"].kind == "part" and g.by_id["btn_tare"].kind == "control" and g.by_id["display:scale"].kind == "display"
```
- [ ] **Step 2: Run** → FAIL (scene not built / ids missing).
- [ ] **Step 3: Scene YAML** per Interfaces; `python -m device_video build --scene coffee_machine` (login node, Blender assemble, ~1–2 min).
- [ ] **Step 4: Reach check (CPU):** a scratch script in `tmp/` that opens a `Session("coffee_machine")` and runs, one per prop/place, `move <prop> <place>` for every (prop, place) pair a program uses (Task C1 list), expecting `planned`; then `python -m device_video run --sequence <that sequence> --until compile` on the written sequence to hit the IK proximity rule (`ATTACH_PROXIMITY_M`). Fix positions / stance until every pair compiles. Write the pairs that remain impossible into the scene comment and the design's reach fallback (drop tank refill if `tank_fill` fails).
- [ ] **Step 5: Run** `pytest tests/test_semantic.py -q -k coffee` → PASS. Log A3 with the final layout and any dropped step.

## Phase B — the semantic layer

### Task B1: Ledger

**Files:**
- Create: `device_video/semantic/ledger.py`
- Test: `tests/test_ledger.py` (new)

**Interfaces:**
```python
class LedgerError(ValueError): ...
class Ledger:
    def __init__(self, spec: dict)                     # {cid: {"unit": "g"|"mL", "capacity": float, "start": {substance: amount}, "flags": {name: bool}}}
    def has(self, cid) -> bool
    def amount(self, cid, substance=None) -> float      # one substance, or the total
    def room(self, cid) -> float
    def add(self, cid, substance, amount) -> float      # returns what fitted (capped by room); amount ≤ 0 → 0
    def remove(self, cid, substance, amount) -> float   # returns what was removed (capped by what is there)
    def transfer(self, src, dst, substance, amount) -> float   # capped by both; raises LedgerError when src has none of `substance` or dst has no room
    def flag(self, cid, name) -> bool; def set_flag(self, cid, name, value: bool)
    def apply(self, overrides: dict)                    # initial_state: {cid: {"contents": {...} | "flags": {...}}}; unknown cid/substance → KeyError
    def snapshot(self) -> dict                          # {cid: {"contents": {...}, "flags": {...}}}
    def words(self, cid) -> str                         # "60 mL of espresso with crema" / "18 g of grounds, tamped" / "empty"
SUBSTANCE_WORDS = {"beans": "beans", "grounds": "grounds", "water": "water", "espresso": "espresso", "hot_water": "hot water", "milk": "milk", "ice": "ice"}
```
- [ ] **Step 1: Failing tests** `tests/test_ledger.py`: `test_transfer_caps_by_source_and_room` (cup 200 mL with 60 espresso, jug 150 milk → transfer 150 → returns 140, cup total 200, jug 10), `test_transfer_from_empty_source_raises` (LedgerError), `test_apply_rejects_unknown` (KeyError for cid "teapot" and substance "tea"), `test_words` ("60 mL of espresso" / "empty" / "18 g of grounds, tamped" with flag tamped).
- [ ] **Step 2: Run** → FAIL (module missing). **Step 3: Implement** per Interfaces (plain dicts, floats rounded to 1 decimal in `words`). **Step 4: Run** → PASS. **Step 5: Log** B1.

### Task B2: Coffee logic on the ledger (grind, shot, hot water, steam, knock, scale, lid, lock, tamp)

**Files:**
- Modify: `device_video/semantic/device_logic.py` (`DeviceLogic` :12-77 gains `ledger = None`, `wait_plan`, `on_pour`, `container_of`; `CoffeeMachineLogic` :370-439 rewritten)
- Modify: `device_video/semantic/quantities.py` (`parse_setting` :185-215: dial positions `steam` / `hot water` / `hot-water` → `Setting(kind="position", value=+1 / −1)`, grind sizes `1..16`, `fine|medium|coarse` → `Setting(kind="grind", value)`)
- Modify: `device_video/semantic/families.py` (`fam_wait` :223-236 uses `logic.wait_plan`; `_setting_to_angle` :332-347 handles `position` and `grind`; `fam_move` calls `logic.on_move` before the step — unchanged — and `logic.on_lock(obj)` when `place_anchor == "group_locked"`; `_open_close` reports `logic.on_part`)
- Test: `tests/test_coffee_logic.py` (new)

**Interfaces:**
```python
# DeviceLogic (base)
ledger: Ledger | None = None
def container_of(self, entity) -> str | None          # object id → its ledger row; region ids hopper_fill→"hopper", tank_fill→"water_tank"; else None
def wait_plan(self, duration_s) -> list[dict]          # [{"duration_s", "effects": [...], "display": {...}, "look": anchor|None, "state_fx": [...]}]; base = one chunk from wait_effects
def on_pour(self, src_cid, dst_cid, substance, amount) -> tuple[float, dict, list]   # (moved, display changes, state_fx ids)
def on_lock(self, obj) -> dict                          # portafilter locked in the group head; fam_move adds "twist_rad": 0.8 to the pick_place step when place_anchor == "group_locked" (and -0.8 when leaving it); act_pick_place (motion.py:586-655) rotates the attached prop about world Z by twist_rad over the last 20 % of the move phase
def shot_verdict(self) -> str | None
# CoffeeMachineLogic constants
GRIND_RATE_G_S = 2.0; DOSE_G = (8.0, 22.0); PREINFUSION_S = 5.0; FLOW_MLS = 2.4; CUP_ML = {"1 cup": 30.0, "2 cup": 60.0}
BANDS_S = {"1 cup": (15.0, 25.0), "2 cup": (25.0, 35.0)}; HOT_WATER_MLS = 15.0; STEAM_FOAM_S = 6.0; PURGE_ML = 10.0
LEDGER_SPEC = {...}   # Sec. 4 of the spec, keys: hopper, portafilter, dosing_cup, cup, glass, jug, water_tank, drip_tray, knock_box, bean_bag, milk_carton, water_pitcher, ice_bucket
def grind_size(self) -> float                            # from the grind_size joint angle: 8.5 + 7.5·θ/θmax
def steam_position(self) -> str                          # "steam" | "off" | "hot water" from the steam_dial angle (|q| < 0.3 → off)
def scale_text(self) -> str                              # grams on the scale minus tare, one decimal, e.g. "18.0"; "0.0" idle
```
State machine fields: `power`, `mode`, `grinding` (with `grind_left_s`), `shot` (`{"key", "target_mL", "t_s", "mL", "done"}` or None), `tare_g`, `at` (prop → anchor), `lid_open`. `wait_plan` slices a wait into ≤ 5 s chunks while something runs and emits `state_fx` ids at the level thresholds (`fx_cup_fill_k` at 25/50/75/100 % of the target, `fx_cup_crema` at the end, `fx_hopper_beans_1/2`, `fx_portafilter_grounds`, `fx_tank_fill_k`), `effects` (`fx_grind`, `fx_brew` + `gauge_needle`, `fx_hot_water`, `fx_steam`, `display`), the scale `display` text whenever the mass on the scale changes.

- [ ] **Step 1: Failing tests** `tests/test_coffee_logic.py` (logic driven directly with a fake entity set from `SceneGraph("coffee_machine")`, `needs_scenes`): `test_grind_needs_lid_closed_and_beans`, `test_dose_follows_grind_amount_dial`, `test_shot_time_bands` (size 8 → 29.6 s in range; 14 → 20.0 s too fast; 3 → 46.6 s choked; 1 CUP at 8 → 17.5 s in range), `test_shot_spans_several_waits` (2 s wait → 0 mL, "shot running"; 30 s more → done), `test_contents_travel_with_the_container`, `test_hot_water_into_glass_under_outlet`, `test_steam_needs_milk_and_foams_after_6_s`, `test_knock_clears_puck`, `test_scale_display_and_tare` ("0.0" → portafilter with 18 g grounds on it → "468.0" (450 + 18) → TARE → "0.0" → grounds +2 → "2.0"), `test_steam_dial_positions` (parse "hot water" → −1.0·range, "steam" → +1.0·range? no: position ±1.0 rad of the ±1.5 range: `dial_target` returns ±1.0).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** per Interfaces and the Global Constraints (the twist in `act_pick_place` gets its own compile test `test_pick_place_twist` in `tests/test_motion_m3.py`: the prop's yaw at `t_detach` differs from the grasp yaw by 0.8 rad); `rules()` returns the rule lines the user model reads (lid, dose, lock, cup, bands, dial positions, scale, knock). **Step 4: Run** `pytest tests/test_coffee_logic.py tests/test_semantic.py -q` → PASS (the old coffee tests at test_semantic.py:214-262 are updated to the new rules: `wait 3 seconds` after cradle → 6 g ground; `press the 2 CUP key` without tamping → rejected). **Step 5: Log** B2.

### Task B3: Persistent state effects (`state_fx`) through motion → bake_run

**Files:**
- Modify: `device_video/motion.py` (`act_idle` :438-461; `compile` loop :658-680: every step may carry `state_fx: [ids]` applied at `t_end`)
- Modify: `blender/bake_run.py` (§2 :78-140: new branch for `type == "state_fx"`)
- Modify: `device_video/catalog.py` (`timeline_svg` device lane: a `state_fx` event draws a 2-px tick; `EFFECT_WORDS` for `fx_*_fill_*`)
- Test: `tests/test_motion_m3.py` (new `test_state_fx_events`), `tests/test_bake_events.py` (new, parses the generated keyframe plan without Blender: factor out `state_fx_keys(events, fx_names, fps) -> {object: [(frame, hidden)]}` into `device_video/display.py` or a new `device_video/fx.py` so it is testable; bake_run calls it)

**Interfaces:**
- Event: `{"type": "state_fx", "id": "fx_cup_fill_2", "group": "cup_fill", "t": 23.4, "mechanism": "illustrative_effect"}`; group = id without the trailing `_<k>` (or the whole id for `fx_cup_crema`-style ids, group = id).
- `fx.state_fx_keys(events, object_names, fps)`: for every object whose name contains `.fx_<id>`: hidden at frame 0; shown at its event frame; hidden again at the frame of the next event of the same group, or of a `state_fx` with `"clear": "<group>"`. Unknown id (no object) → `KeyError` (fail loudly).
- Clearing: a pour out of a container emits `{"type": "state_fx", "id": "fx_cup_fill_1", ...}` or `{"clear": "cup_fill"}` when it empties.

- [ ] **Step 1: Failing tests**: `test_state_fx_events` (a sequence with an idle step carrying `state_fx: ["fx_cup_fill_1"]` → one event at the step's `t_end`), `test_state_fx_keys_show_until_next_level` (events fill_1 at 10 s, fill_2 at 15 s, fps 30 → fill_1 keys [(0, True), (300, False), (450, True)], fill_2 [(0, True), (450, False)]; unknown object → KeyError).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (motion emits; `fx.py` computes; bake_run applies with `hide_render`/`hide_viewport` keyframes). **Step 4: Run** `pytest tests/test_motion_m3.py tests/test_bake_events.py -q` → PASS. **Step 5: Log** B3.

### Task B4: `pour` and `add` families and the `pour` executor primitive

**Files:**
- Modify: `device_video/semantic/families.py` (`FAMILIES` :15-29 meanings; regexes :81-82 (`pour` gains `all|half` and `the <substance>`; `add` gains `<n> scoops of ice`); `fam_pour` :504-511, `fam_add` :513-517 implemented)
- Modify: `device_video/semantic/quantities.py` (`parse_quantity` :72-90: units `scoop|scoops` → kind `scoops`; words `all`, `half` → `Qty(kind="fraction_of_source")`)
- Modify: `device_video/motion.py` (`act_pour`, registered in `compile` :658; shares phase code with `act_pick_place` via a helper `_pick(side, prop, grasp, i0, i_r, i_g)` and `_return(side, prop, home, i_a, i_p, i1)` factored out of `act_pick_place`)
- Modify: `device_video/semantic/action_space.py` (`COMMANDS` += `pour`: ["pour <quantity> of <substance> from <container> into <container>", "pour <quantity> from <container> into <container>"], `add`: ["add <quantity> of <substance> into <container>"]; `QUANTITY_SLOTS["<quantity>"]`; `device_action_space` adds the two families when `logic.ledger` is not None with slots `<container>` (containers of the scene with contents), `<substance>` (what the sources hold); `UNAVAILABLE` text for the others: "nothing to pour here: no container holds anything")
- Modify: `device_video/semantic/session.py` (`EFFECT_WORDS` += `fx_pour`, `fx_hot_water`, `fx_knock`; `describe_state` appends the ledger words of every container that is not empty)
- Test: `tests/test_pour.py` (new), `tests/test_action_space.py` (counts)

**Interfaces:**
- Step: `{"id": "pour_<src>", "action": "pour", "hand", "prop": src_id, "grasp", "over": dst_anchor, "dip": anchor|None, "amount": float, "unit": "g"|"mL", "substance", "pour_s": 1.0 + amount / rate (rate 60 mL/s liquids, 20 g/s grounds and beans, 1 scoop/s), "duration_s": 3.5 + pour_s + 3.0, "lift_m": 0.12, "fx": "fx_pour", "state_fx": [...], "mechanism": "assisted_grasp"}`; the prop ends back where it was (`prop_home.<id>`); `state.obj_at` unchanged.
- `act_pour`: pick (as pick_place), lift, carry to `over` + (0, 0, 0.10) + 0.05 toward the grasp side, tilt the hand 70° about the hand's forward axis over 0.5 s, hold `pour_s` while the `fx` object of the prop is shown (an `effect` event over the hold), untilt, carry back, place at the home spot, release. With `dip`: after the pick, lower the scoop to the `dip` anchor (0.4 s), lift, then pour.
- `fam_add`: substance → source: beans → bean_bag, milk → milk_carton, water → water_pitcher, grounds → dosing_cup, ice → (scoop, dip `bucket_dip`); then as `fam_pour` with `qty` in scoops × 25 g for ice.
- Preconditions (refusals, `precondition_failed`): source holds none of the substance (or is empty); destination full; destination `hopper_fill` with `hopper_lid` < 50 % open ("open the hopper lid first"); destination not a container (`unsupported`).
- Feedback (`res.feedback`, humanized by session): "poured 18 g of grounds from the dosing cup into the portafilter; the portafilter holds 18 g of grounds; the dosing cup is back on the counter" / capped: "poured 140 mL of the 150 mL asked; the cup is full".

- [ ] **Step 1: Failing tests** `tests/test_pour.py` (`needs_scenes`, coffee): `test_pour_grounds_into_portafilter` (after a grind into the dosing cup: planned, step action `pour`, `over == "prop_home.portafilter"`… no: destination anchor is the portafilter's *current* place (its `obj_at`), `state.obj_at["dosing_cup"]` unchanged, ledger moved 18 g), `test_pour_from_empty_source_is_refused`, `test_add_caps_to_room` (3 scoops into a cup with 150 mL → 2 scoops), `test_add_beans_needs_lid_open`, `test_add_ice_uses_the_scoop` (step has `dip == "bucket_dip"`, prop `scoop`), `test_pour_all_and_half`, `test_pour_families_unavailable_on_the_range` (the existing rejection tests keep passing with the new wording "nothing to pour here").
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** families + quantities + action space + session words. **Step 4: `act_pour`** with a compile test: expand "pour 120 mL of milk from the milk carton into the jug" and `run --until compile` on the written sequence (CPU) → the prop returns home within 2 mm (`test_pour_compiles_and_returns_home` in `tests/test_motion_m3.py`, using the built scene). **Step 5: Run** `pytest tests/test_pour.py tests/test_motion_m3.py tests/test_action_space.py tests/test_semantic.py -q` → PASS (update the action-space counts: coffee rows 10, slots). **Step 6: Log** B4.

### Task B5: Program `initial_state`, session start, state line, records

**Files:**
- Modify: `device_video/semantic/program.py` (`load_program` :21-26 accepts `initial_state`; `session_for` :29-33 passes it; `expand_and_write` :50-66 writes it into `semantic.json["initial_state"]`)
- Modify: `device_video/semantic/session.py` (`Session.__init__` :29-57 gains `initial_state=None` → `logic.ledger.apply(...)` + `state` places for `at` rows; `prompt()` state section prints the ledger line)
- Modify: `device_video/catalog.py` (`_task_block` :366-407: a "starts with …" line under the goal when `sem["initial_state"]`)
- Test: `tests/test_program_initial_state.py` (new)

- [ ] **Step 1: Failing tests**: `test_initial_state_applies_before_the_first_command` (a program dict with `initial_state: {portafilter: {contents: {grounds: 18}, flags: {tamped: true, puck: true}}}` → session ledger says 18 g; the state line contains "portafilter 18 g of grounds, tamped"), `test_initial_state_rejects_unknown_rows` (KeyError), `test_record_carries_initial_state` (`semantic.json["initial_state"]`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS; also `pytest tests -q` (full) → all pass. **Step 5: Log** B5.

### Task B6: Model-facing text and page rows for the new families and slots

**Files:**
- Modify: `device_video/semantic/action_space.py` (`render_text` :239-277: the REFERENCES section lists containers with their contents words; `reference_forms` += 'a container by name ("the jug"), the hopper or the water tank')
- Modify: `device_video/space_page.py` (`FAMILY_COLORS` += `pour` "#e0a458", `add` "#d98cb3`; nothing else: rows and slots are generic)
- Modify: `device_video/catalog.py` (`SEMANTIC_GROUPS` / `FAMILIES` table on the Action families page: meanings of pour/add updated from `families.FAMILIES`)
- Test: `tests/test_action_space.py` (`test_each_device_has_its_own_command_list`: coffee gains `pour`, `add`; printer/range keep them unavailable with reason "nothing to pour here: no container holds anything"; `test_space_page_commands…`: coffee rows 10)

- [ ] **Step 1: Failing tests** (extend the two tests). **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `pytest tests/test_action_space.py -q` → PASS; regenerate `semantic space --scene coffee_machine` and read the text once (no ids, slots one-to-one). **Step 5: Log** B6.

## Phase C — programs, runs, page

### Task C1: Programs (4 new, 2 rewritten, coverage), CPU expansion, Gemini grounding

**Files:**
- Create: `config/programs/coffee_bean_to_cup.yaml`, `coffee_iced_americano.yaml`, `coffee_latte.yaml`, `coffee_cleanup.yaml`
- Modify: `config/programs/coffee_make_espresso.yaml`, `coffee_steam_milk.yaml`, `space_coffee_machine.yaml`
- Test: `tests/test_action_space.py::test_coverage_programs_use_every_available_family_and_are_all_accepted` (already generic), new `tests/test_coffee_programs.py`

**Interfaces (the sentences, verbatim — the Gemini grounding and the rules must accept every one):**
- `coffee_bean_to_cup` (goal "Make a double espresso from fresh beans, dialled in"): open the hopper lid · add 120 g of beans into the hopper · close the hopper lid · turn the grind size dial to 7 · move the dosing cup onto the scale · press the TARE key · move the dosing cup into the grinder cradle · wait 9 seconds · move the dosing cup onto the scale · wait 1 second · pour the grounds from the dosing cup into the portafilter · move the dosing cup back where it was · move the tamper onto the portafilter · move the tamper back where it was · move the portafilter into the group head · move the cup under the group head · press the 2 CUP key · wait 35 seconds · move the cup back where it was.
- `coffee_iced_americano` (goal "Make an iced americano in the glass"): add 3 scoops of ice into the glass · move the portafilter into the grinder cradle · wait 9 seconds · move the portafilter back where it was · move the tamper onto the portafilter · move the tamper back where it was · move the portafilter into the group head · move the cup under the group head · press the 1 CUP key · wait 20 seconds · move the cup back where it was · pour the espresso from the cup into the glass · move the glass under the hot water outlet · turn the steam dial to hot water · wait 8 seconds · turn the steam dial to off · move the glass back where it was.
- `coffee_latte` (goal "Make a latte in the cup"): pour 150 mL of milk from the milk carton into the jug · swing out the steam wand to 60% · move the jug under the steam wand · turn the steam dial to steam · wait 8 seconds · turn the steam dial to off · move the jug beside the machine · swing the steam wand back · move the portafilter into the grinder cradle · wait 9 seconds · move the portafilter back where it was · move the tamper onto the portafilter · move the tamper back where it was · move the portafilter into the group head · move the cup under the group head · press the 2 CUP key · wait 32 seconds · move the cup back where it was · pour 120 mL of milk from the jug into the cup.
- `coffee_cleanup` (goal "Clean up after a shot and get the station ready", `initial_state: {portafilter: {contents: {grounds: 18}, flags: {tamped: true, puck: true, locked: true}}, water_tank: {contents: {water: 300}}}` and `at: {portafilter: group_locked}`): move the portafilter onto the knock box · move the portafilter back where it was · turn the steam dial to steam · wait 2 seconds · turn the steam dial to off · pull out the drip tray · push the drip tray back in · pour 500 mL of water from the water pitcher into the water tank · move the portafilter into the group head.
- `coffee_make_espresso`: as today but `wait 9 seconds` in the cradle, keep the tamp, `wait 32 seconds` after 2 CUP. `coffee_steam_milk`: prepend `pour 150 mL of milk from the milk carton into the jug`; `turn the steam dial to steam` / `to off`. `space_coffee_machine`: append `pour 100 mL of milk from the milk carton into the jug` and `add 2 scoops of ice into the glass`.

- [ ] **Step 1: Failing test** `tests/test_coffee_programs.py`: every coffee program expands with every command `planned` under `session_for(prog)`; `coffee_bean_to_cup` ends with the cup holding 60 mL of espresso and the shot verdict "in range (33.7 s)"; `coffee_cleanup` ends with 0 pucks in the basket and 1 in the knock box and the tank at 800 mL; the 28 non-coffee programs still produce byte-identical sequences (compare with the stored `sequence.yaml`).
- [ ] **Step 2: Run** → FAIL (programs missing). **Step 3: Write the programs** (verbatim sentences). **Step 4: Run** → PASS. **Step 5:** `semantic ground-eval --model gemini-3.8-flash --programs coffee_bean_to_cup coffee_iced_americano coffee_latte coffee_cleanup coffee_make_espresso coffee_steam_milk space_coffee_machine` → every command the same status as the rules; fix prompts/words for any disagreement that is a real error. **Step 6: Log** C1 with the agreement numbers.

### Task C2: CPU check frames before any GPU job

**Files:**
- Create: `tmp/coffee_check_frames.py` (scratch; copies the existing check-frame approach: compile + bake targets on CPU, render ONE frame per new hand–object interaction and fill state with Blender CPU at 480p)
- Test: visual (the frames are read with the image reader); the project rule (memory `cpu-check-frame-before-gpu`)

- [ ] **Step 1:** `python -m device_video semantic run --program <each coffee program> --until bake_targets` on the login node (compile + targets only; no bake).
- [ ] **Step 2:** render check frames at: lid opening, beans pour, dosing cup in cradle (grounds state), tare press, grounds pour, lock twist, each fill level in the cup, ice scoop, hot water stream, milk pours, knock, tank pour. Look at every frame; fix anchors / tilt / fill meshes until the hand is on the thing and the stream points into the vessel. **Step 3: Log** C2 with the frame paths.

### Task C3: Bake (MIG) and render (H200), encode, verify

- [ ] **Step 1:** ask nothing: the user authorised option A. Submit `sbatch --export=ALL,PROGRAMS="coffee_bean_to_cup coffee_iced_americano coffee_latte coffee_cleanup coffee_make_espresso coffee_steam_milk coffee_program coffee_setup space_coffee_machine" submit_jobs/human_device_simulation_bake.slurm` (array over the programs, MIG). Record job ids; check `sacct`; read logs; every run must reach `status bake_run done`, presses contact-tested.
- [ ] **Step 2:** per run `sbatch --array=0-$((3*N-1)) --export=ALL,RUN_ID=<id>,PROFILE=preview,N_CHUNKS=<N> submit_jobs/human_device_simulation_render.slurm` with N = ceil(frames / 500); then `python -m device_video render --run <id> --profile preview --encode-only`. Keep a table of job ids, elapsed and GPU-hours in resultlog.
- [ ] **Step 3:** watch one frame per camera per run at the key moments; confirm fills, streams, display text.

### Task C4: Page, docs, logs, memory

**Files:**
- Modify: `device_video/catalog.py` (device page: the props strip is automatic from props.yaml; add the ledger "starts with" line (B5); `DEVICE_LABELS` unchanged), `device_video/space_page.py` (nothing beyond B6)
- Modify: `ACTION_SPACE.md` (Sec. 3 `pour`/`add` now available on coffee; new Sec. 11 "Contents ledger and the coffee station"), `README.md` (What/When/Status, build commands for the new textures/props, program list), `claude_tasks/human_device_simulation/{paperlog,readmelog,resultlog,progress}.md`, memory `human-device-roster.md`
- Test: `tests/test_site_check.py` (existing) + the Playwright live check (scratch `shot_ground.py` pattern): coffee page shows 9 task blocks, props strip with 12 props, parts diagram with hopper lid + TARE; Action space page coffee rows = 10; no ids; no overflow; no console errors

- [ ] **Step 1:** `publish_site.sh "Coffee station: …"` (the script builds from the 14 task runs + all fam_/space_ runs; extend its RUNS list with the four new coffee runs). **Step 2:** live checks (both widths). **Step 3:** docs and logs; `problem.md` entries for anything that bit (reach, IK, tilt). **Step 4:** report to the user with the page link, GPU hours used, test count, and the verdicts of the four workflows.
