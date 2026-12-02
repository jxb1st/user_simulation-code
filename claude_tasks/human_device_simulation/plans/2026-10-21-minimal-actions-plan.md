# Minimal actions (coffee machine) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-cut the coffee machine's action space into 17 primitive families, 12 aliases and a corpus-level procedure library, make the device logic state-driven, rewrite the 40-task corpus in primitives, measure its diversity, and show the three layers on the locally built pages — CPU only, no bake, render or publish.

**Architecture:** The family table (`config/families/coffee_machine.yaml`) declares primitives (templates, slots) and aliases (`alias_of`, static `args` or `computed`); `family_set.parse_with` returns the primitive request with the alias stamped. Procedures live in `config/procedures/coffee_machine.yaml` and are expanded to sentences by `program.load_program`, so the session, the expander and the device logic see primitives only. `CoffeeMachineLogic` keeps its time-sliced `wait_plan` and loses every "arming" entry point: key runs, cycles, steam, warm / clean follow from the state a primitive finds; `wait_until` and `read` are added. `CoffeeExpander` keeps the motion helpers and loses the 20 macro families. The corpus, the coverage tool (now with diversity metrics) and the pages follow.

**Tech Stack:** Python 3.11 (conda env `human_device`), PyYAML, numpy, pytest; Playwright (local page check only).

**Spec:** `claude_tasks/human_device_simulation/plans/2026-10-21-minimal-actions-design.md` (read it first; its "Builder check — settled" section overrides the body where they differ).

## Global Constraints

- Paths: `E` = `/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation`; `PY` = `/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`; `R` = the repo root `/gpfs/projects/embodied3d/jianxu/interactive_model`.
- Every test command: `cd $E && export PYTHONPATH=$E OPENBLAS_NUM_THREADS=2 && taskset -c 0-1 $PY -m pytest <files> -q` (login node, two cores). Session tests carry the existing `needs_scenes` marker (the scenes are built).
- No git at the repo root: no commit steps. At setup, `snap.sh` copies `$E` (without `outputs`, `__pycache__`) and `$R/claude_tasks/human_device_simulation/plans` to `<workspace>/base/`; `pkg.sh` writes `diff -ruN --exclude=__pycache__ base/ <same paths>` as the review package. A task ends with its test run and its ledger line.
- No SLURM job, no Blender render, no `tools/publish_site.sh`, no push. `site build` runs locally only (Task 8) and its "not published" messages for the 36 stale runs are expected.
- The pinned numbers of the design's "Constraints" do not change (grind 2 g/s; 1 CUP 30 / 2 CUP 60 mL; hot water 15 mL/s; foam 10·s from 4 s, cap 120 and the jug's room; milk 5 °C/s from 4 °C, ≤ 100; wand purge 10 mL/s; water through the open group 15 mL/s; backflush hold 10 s / 30 mL; clean hold 3 s / 25 s / 150 mL; descale hold 5 s / 25 s / 300 mL, 100 mL descaler, tank to 1000 mL; preheat 60 mL warms; 45 mL rinses; tamp 22 − 4·kPa/15 mm ≥ 15; milk poured slowly 20 mL/s at 45°, rosetta ≥ 80 mL foam; wand out 0.6).
- Textures: microfoam 50, velvety 80, thick foam 120 mL of foam (the `steam_until` words map to the same thresholds).
- Device time advances only inside wait steps (`wait_plan` chunks) — unchanged.
- The 40 corpus programs keep their `program_id`, `corpus: {row, tier, rendered}`, `goal` and sub-goals (a window moves only when a procedure changes an amount by construction; the corpus doc says why). The task expansion bound is 300 s.
- The other four devices' programs expand byte-identically (`tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically` stays green at every task end).
- `tests/test_site_check.py` Blender-backed tests stay gated as they are; nothing in this plan runs Blender.

## Review Focus

1. A sentence that matches both an alias and a generic form ("turn the machine on" vs the generic `set`): the alias wins and the record carries `alias` (Task 1, `test_alias_beats_the_generic_form`).
2. `wait until` on a condition that already holds: accepted at 0 s with feedback "already …", never refused (Task 4, `test_wait_until_an_already_true_condition_takes_no_time`).
3. `pour up to <qty>` into a destination that already holds that much or more: refused with "already holds", nothing moves (Task 5, `test_pour_up_to_a_level_refuses_when_already_there`).
4. A held key whose hold reaches a cycle's `hold_s` while the state only half matches (the disc in the basket but the portafilter not locked): a manual run, and the feedback says which condition was missing (Task 3, `test_a_half_matching_hold_is_a_manual_run_and_says_why`).
5. A procedure argument that grounds to nothing ("preheat the mug"): the program loads, and the session refuses the first expanded sentence naming that sentence and its procedure (Task 2, `test_a_bad_procedure_argument_fails_at_the_expanded_sentence`).

---

## Setup (before Task 1)

- [ ] **S1** Workspace: `sdd-workspace <this plan>`; write `snap.sh` and `pkg.sh` into it as in Global Constraints; run `snap.sh` (base = the tree as published at 683d797 + plan 3's fixes; suite 949).
- [ ] **S2** Freeze the old corpus' diversity numbers with the **old** code, before anything changes: write `$E/tools/corpus_pairs_old.py` (throwaway, deleted in Task 7) that parses every `config/programs/coffee_*.yaml` with `family_set.parse_with`, grounds each action's object / container slots by the sentence's "the <name>" phrases, and writes `$R/results/human_device_simulation/tables/coffee_diversity_old.json` = `{"distinct_sentences": 86, "total_sentences": 232, "tasks_per_family": {...}, "pairs": [[family, object], ...]}`. Expected: the two counts above; 45 keys; pairs ≈ 70–90.
- [ ] **S3** Pre-flight (ledger rows): Task 1 produces `ActionRequest.alias` consumed by Tasks 5 and 7; Task 2 produces `prog["provenance"]` consumed by Task 7; Task 3 produces `on_press(e, hold_s)` + `hold_plan` consumed by Task 5; Task 4 produces `wait_until` / `read` / `TEXTURES` consumed by Task 5; Task 5's primitives are what Task 6's programs are written in; Task 7's rows / metrics are what Task 8 renders.

---

### Task 1: The family table — primitives, forms and aliases

**Files:**
- Rewrite: `config/families/coffee_machine.yaml`
- Modify: `device_video/semantic/family_set.py` (SLOT_PATTERNS, `Alias`, `FamilySet.aliases`, `load_set`, `parse_with`), `device_video/semantic/families.py:45-66` (`ActionRequest.alias`, `ActionResult.alias`), `device_video/semantic/action_space.py:175-190,282-290` (reference texts for `src`, `dst`, `substance`; aliases listed under their primitive), `device_video/semantic/session.py:139-145` (`_listed_templates` includes alias forms)
- Test: `tests/test_family_set.py`, `tests/test_action_space.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `family_set.Alias(id, alias_of, templates, slots, args: dict | None, computed: bool, examples)`; `FamilySet.aliases: list[Alias]`, `FamilySet.by_alias: dict`; `SLOT_PATTERNS` += `cond: r".+?"`, `src: r".+?"`, `dst: r".+?"`, `substance: r"[a-z ]+?"`, `pourqty: r"(?:up to )?\d+(?:\.\d+)?\s*(?:mL|ml|g|kg|scoops?|tablets?)|everything|all|half"`, `manner: r"slowly"`, and `texture` gains `microfoam`; `parse_with(fs, text) -> ActionRequest` tries primitive templates (table order), then alias templates, then `families.parse_action`; a static alias returns `ActionRequest(family=alias_of, args={k: v.format(**slots)}, alias=id)`, a computed one `ActionRequest(family=alias_of, args=<its own slots>, alias=id)`; `ActionRequest.alias: str = None`, `ActionResult.alias: str = None`.
- The table (exact ids, in this order): primitives `look_at, read, wait, press, turn, open, close, move, pour, add, grind, distribute, tamp, knock, swirl, tap, wipe`; of these `look_at, press, turn, open, close, move, add` are `generic: true`; `wait, read, pour` and the seven coffee ones carry their own templates. Aliases (ids): `power, select_filter, tare, stop, set_dose, set_grind_size, lock, unlock, dose, empty, swing_out_wand, latte_art`; computed: `power, select_filter, stop, unlock, latte_art`.
- Templates (the first of ≥ 3 per primitive; the builder writes the other forms): wait — `wait <dur>`, `wait until <cond>`, `wait until <cond> for at most <dur>`; read — `read <ref>`, `check <ref>`, `what does <ref> read`; pour — `pour <pourqty> of <substance> from <src> into <dst>( <manner>)?`, `pour <pourqty> from <src> into <dst>( <manner>)?`, `tip <pourqty> from <src> into <dst>`; grind — `grind`, `grind <qty>`, `run the grinder( for <qty>)?`; wipe — `wipe <ref>( with the cloth)?`, `wipe down <ref>`, `brush the grinder throat( with the grinder brush)?`, `brush out the grinder`; knock — `knock out the puck`, `knock the puck out`, `bang the portafilter on the knock box`.
- Static alias args: `set_dose → turn {ref: "the grind amount dial", to: "{qty}"}`; `set_grind_size → turn {ref: "the grind size dial", to: "{size}"}`; `tare → press {ref: "the TARE key"}`; `lock → move {obj: "the portafilter", rel: "into", place: "the group head"}`; `dose → pour {pourqty: "everything", substance: "grounds", src: "the dosing cup", dst: "the portafilter"}`; `empty → pour {pourqty: "everything", src: "{ref}", dst: "the sink"}`; `swing_out_wand → open {ref: "the steam wand", frac: "0.6"}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_family_set.py`:

```python
def test_set_has_the_seventeen_primitives_and_twelve_aliases():
    fs = load_set("coffee_machine")
    assert [f.id for f in fs.families] == ["look_at", "read", "wait", "press", "turn", "open", "close", "move", "pour", "add",
                                            "grind", "distribute", "tamp", "knock", "swirl", "tap", "wipe"]
    assert [a.id for a in fs.aliases] == ["power", "select_filter", "tare", "stop", "set_dose", "set_grind_size", "lock", "unlock",
                                           "dose", "empty", "swing_out_wand", "latte_art"]
    assert {a.id for a in fs.aliases if a.computed} == {"power", "select_filter", "stop", "unlock", "latte_art"}

def test_every_primitive_has_at_least_three_forms():
    fs = load_set("coffee_machine")
    assert all(len(f.templates) >= 3 for f in fs.families if not f.generic)

def test_static_alias_builds_the_primitive_arguments():
    r = parse_with(load_set("coffee_machine"), "set the dose to 16 g")
    assert (r.family, r.alias, r.args) == ("turn", "set_dose", {"ref": "the grind amount dial", "to": "16 g"})

def test_computed_alias_keeps_its_own_slots():
    r = parse_with(load_set("coffee_machine"), "select the double wall filter")
    assert (r.family, r.alias, r.args) == ("press", "select_filter", {"filter": "double wall"})

def test_alias_beats_the_generic_form():
    r = parse_with(load_set("coffee_machine"), "turn the machine on")
    assert (r.family, r.alias) == ("press", "power")

def test_wait_until_and_read_forms_parse():
    fs = load_set("coffee_machine")
    r = parse_with(fs, "wait until the shot stops for at most 40 seconds")
    assert (r.family, r.args) == ("wait", {"cond": "the shot stops", "dur": "40 seconds"})
    assert parse_with(fs, "check the water tank").family == "read"

def test_pour_forms_parse_levels_and_manner():
    fs = load_set("coffee_machine")
    r = parse_with(fs, "pour up to 1000 mL of water from the water pitcher into the water tank")
    assert r.args == {"pourqty": "up to 1000 mL", "substance": "water", "src": "the water pitcher", "dst": "the water tank"}
    r = parse_with(fs, "pour everything from the jug into the glass cup slowly")
    assert (r.family, r.args["pourqty"], r.args["manner"]) == ("pour", "everything", "slowly")

def test_the_old_macro_sentences_no_longer_parse():
    fs = load_set("coffee_machine")
    for s in ("descale the machine", "preheat the cup", "backflush the group head 5 times", "steam the milk for 8 seconds"):
        with pytest.raises(ValueError):
            parse_with(fs, s)
```

Keep `test_accept_examples_parse_to_their_family` / `test_refuse_examples_do_not_parse_to_that_family` and extend them over `fs.aliases` (an alias accept example parses to `family == alias_of` and `alias == id`).

- [ ] **Step 2: Run** `pytest tests/test_family_set.py -q`. Expected: FAIL (`load_set` has no `aliases`; the yaml still lists 45 families).
- [ ] **Step 3: Rewrite the yaml** with the 17 primitives, 12 aliases (`aliases:` list after `families:`), `slot_text` for `cond`, `pourqty`, `manner`, `qty`, `dur`, `pressure`, `size`, `texture` …, accept / refuse examples for all 29 entries; implement `Alias`, `SLOT_PATTERNS`, `load_set` (validates `alias_of`, `args` placeholders ⊆ slots, `computed xor args`), `parse_with`; add `alias` to `ActionRequest` / `ActionResult`; `action_space._family_set_entries` fills `src` / `dst` with the containers text and `substance` with the substances text, and appends an `aliases` list (`[{"id", "templates", "of": alias_of}]`) to the space; `render_text` prints each alias's forms under its primitive as `  also: <form>`; `Session._listed_templates` includes alias templates.
- [ ] **Step 4: Run** `pytest tests/test_family_set.py tests/test_action_space.py -q`. Expected: PASS except tests pinned to the 45-family set (`test_coffee_space_lists_its_own_families_and_others_keep_the_generic_ten`, `test_rejection_lists_the_forms_of_the_devices_own_set`): update their expectations to the 17 + 12 and re-run → PASS.
- [ ] **Step 5: Run** `pytest tests/test_family_set.py tests/test_action_space.py tests/test_semantic.py -q`. Expected: PASS. (The coffee family / program / coverage tests go red now and come back in Tasks 5–7; the ledger line names them.)

### Task 2: Procedures and program expansion

**Files:**
- Create: `config/procedures/coffee_machine.yaml`, `device_video/semantic/procedures.py`
- Modify: `device_video/semantic/program.py:23-31` (`load_program`), `:75-95` (`expand_and_write`: `proc` per action in the record)
- Test: `tests/test_procedures.py` (new)

**Interfaces:**
- Consumes: `family_set.load_set`, `parse_with` (Task 1).
- Produces: `procedures.Procedure(id, params: dict[str, str], words: str, steps: list[str], example_args: dict)`; `load_procedures(device_id) -> dict[str, Procedure]` (raises `ValueError` on a step that names a procedure, a `{param}` not in `params`, or a step that does not parse with `example_args`); `expand_actions(actions, procs) -> (sentences: list[str], provenance: list[dict | None])`, provenance entry `{"proc": id, "args": {...}, "k": 1-based step, "n": steps, "repeat": 1-based}`; an action is a `str`, `{"action": str}` or `{"proc": id, "args": {...}, "times": n}` (`times` default 1); `program.load_program` sets `prog["actions"]` to the sentences and `prog["provenance"]`; the record's `actions[i]["proc"]` = that entry.
- The yaml entries (ids): `pull_shot {key}`, `brew_for {key, dur}`, `brew_to {key, cup, qty}`, `program_shot {key, qty}`, `hot_water {cup, qty}`, `preheat {cup}`, `rinse {container}`, `rinse_portafilter`, `purge_group {dur}`, `steam {dur}`, `steam_until {texture}`, `steam_to {celsius}`, `purge_wand {dur}`, `wipe_wand`, `weigh {obj}`, `knock_out`, `fill_hopper {qty}`, `empty_hopper`, `refill_tank {qty}`, `empty_tray`, `empty_tank`, `replace_filter`, `backflush_cycle`, `blind_basket_in`, `blind_basket_out`, `clean_cycle`, `descale`, `clean_grinder` — steps exactly as the design's Part C table, in primitive / alias sentences (`purge_group {dur}` = `hold the 1 CUP key for {dur}`; `brew_for` = press · wait · press).

- [ ] **Step 1: Write the failing tests**:

```python
def test_procedure_expands_with_its_arguments():
    procs = load_procedures("coffee_machine")
    sents, prov = expand_actions([{"proc": "preheat", "args": {"cup": "the glass cup"}}], procs)
    assert sents == ["move the glass cup under the hot water outlet", "turn the steam dial to hot water", "wait 4 seconds",
                     "turn the steam dial to off", "pour everything from the glass cup into the sink", "move the glass cup back where it was"]
    assert prov[0] == {"proc": "preheat", "args": {"cup": "the glass cup"}, "k": 1, "n": 6, "repeat": 1} and prov[-1]["k"] == 6

def test_times_repeats_a_procedure():
    sents, prov = expand_actions([{"proc": "backflush_cycle", "times": 3}], load_procedures("coffee_machine"))
    assert len(sents) == 6 and [p["repeat"] for p in prov] == [1, 1, 2, 2, 3, 3]

def test_plain_sentences_keep_no_provenance():
    sents, prov = expand_actions(["tare the scale", {"action": "wait 2 seconds"}], {})
    assert sents == ["tare the scale", "wait 2 seconds"] and prov == [None, None]

def test_unknown_procedure_or_missing_argument_raises():
    procs = load_procedures("coffee_machine")
    with pytest.raises(ValueError): expand_actions([{"proc": "descale_twice"}], procs)
    with pytest.raises(ValueError): expand_actions([{"proc": "preheat"}], procs)

def test_every_procedure_step_parses_against_the_family_set():
    fs = load_set("coffee_machine")
    for p in load_procedures("coffee_machine").values():
        for s in p.steps:
            parse_with(fs, s.format(**p.example_args))

def test_procedures_do_not_nest(tmp_path):   # a yaml whose step is "{proc: preheat}" → load_procedures(path=...) raises ValueError

def test_load_program_expands_procs_and_keeps_provenance(tmp_path):   # a program with two procs and a sentence: actions are 13 strings, provenance aligned

@needs_scenes
def test_a_bad_procedure_argument_fails_at_the_expanded_sentence(tmp_path):
    # program: [{proc: preheat, args: {cup: "the mug"}}] loads; session_for(prog).feedback[0]["status"] == "rejected" and
    # the record's actions[0]["proc"]["proc"] == "preheat"
```

- [ ] **Step 2: Run** `pytest tests/test_procedures.py -q`. Expected: FAIL (`procedures` module missing).
- [ ] **Step 3: Implement** `procedures.py` and the yaml (28 entries, each with `example_args`), `load_program` expansion (`load_procedures(prog["scene"])` only when any action is a `proc` dict; the procedures file is required then), `expand_and_write` provenance.
- [ ] **Step 4: Run** `pytest tests/test_procedures.py tests/test_program_initial_state.py tests/test_subgoals.py -q`. Expected: PASS.

### Task 3: Key runs and cycles from the state

**Files:**
- Modify: `device_video/semantic/device_logic.py` (`DeviceLogic.on_press(self, e, hold_s=0.3)` and the four other logics' signatures; `CoffeeMachineLogic`: `check_press`, `on_press`, `_run_kind`, `hold_plan`, `release_key`, `wait_plan`'s shot branch, `_finish_shot`, `graph_attrs`; delete `purge`, `begin_purge`, `check_purge`, `begin_cycle`, `_shot_reason`'s use in `check_press`, `check_brew`, `check_stop`, `shot_target`, `brew_plan`, `check_backflush`, `check_clean_cycle`, `plan_descale`), `device_video/semantic/families.py:333-366` (`_press_entity` passes `hold_s=hold` to `on_press`)
- Test: `tests/test_coffee_runs.py` (new), `tests/test_coffee_logic.py` (the purge / brew-family tests rewritten to primitive sentences)

**Interfaces:**
- Consumes: Task 1's parser (sentences used in the tests: `press the 1 CUP key`, `hold the 1 CUP key for 3 seconds`, `wait 5 seconds`).
- Produces: `on_press(e, hold_s=0.3) -> display`: 1 CUP / 2 CUP with the power on → when `hold_s >= CYCLES[k]["hold_s"]` and `cycle_state_matches(k)` for the key's cycle(s) → `self.cycle = {..., "running": True}` (the cycle runs in the following waits via `cycle_plan` as today); else `self.shot = {"key", "kind": _run_kind(), "manual": hold_s >= 1.0, "target_ml": programmed or None, "t_s": 0, "mL": 0, "into": set(), "done": False}`; the same key while a run is open stops it. `hold_plan(hold_s) -> chunks` = `wait_plan(hold_s)` when the press opened a manual run (else `[]`); `release_key(e)` ends a manual run. `_run_kind() -> "espresso" | "untamped" | "spent" | "blind" | "water"` per the design's Part D 1. `check_press(e)` refuses only "a <cycle words> is running". `wait_plan`'s run branch: espresso as today; untamped → `flow_mls(16)`, no crema, puck set, verdict "under-extracted: the grounds were not tamped"; spent → water (15 mL/s) into the vessel under `cup_place` else the tray, puck stays; blind → nothing out, the run's volume into the tray at the end; water → 15 mL/s into the vessel else the tray, and `group_dirty = False` when the run ends after ≥ 1 s. `last_cycle_miss: str` = why a hold matched no cycle (feedback). `graph_attrs` keeps `shot_running`, `busy`; `purge` keys go.
- Cycle state matches: backflush = the cleaning disc at `tamp_on_basket`, the portafilter locked, no tablet in it; clean = the same with a tablet; descale = ≥ 100 mL of descaler in the water tank, tank closed.

- [ ] **Step 1: Write the failing tests** in `tests/test_coffee_runs.py` (through `Session.step`, scene `coffee_machine`, helpers `_ok` / `_rejected` as in `test_coffee_logic.py`):

```python
def test_a_short_press_with_nothing_locked_runs_water_into_the_tray():
    s = Session("coffee_machine"); _ok(s.step("press the 1 CUP key")); _ok(s.step("wait 5 seconds"))
    assert s.logic.tray_ml() == pytest.approx(30.0) and s.logic.group_dirty is False and s.logic.shot["done"]

def test_a_held_key_runs_for_the_hold_and_stops_at_release():
    s = Session("coffee_machine"); _ok(s.step("hold the 1 CUP key for 3 seconds"))
    assert s.logic.tray_ml() == pytest.approx(45.0) and s.logic.shot["done"] and s.logic.shot["manual"]

def test_untamped_grounds_give_a_fast_shot_without_crema():   # cradle, grind 18 g, back home, lock, cup under, press 2 CUP, wait until done
    ... assert cup espresso 60, flag crema False, portafilter puck True, s.logic.last_shot_rec["verdict"].startswith("under-extracted")

def test_a_spent_puck_passes_only_water():                    # a start_state with puck: true, locked → press 1 CUP, wait → cup water 30, puck still True

def test_the_blind_disc_dumps_the_run_into_the_tray():        # disc in, locked, press 1 CUP (short), wait → cup 0, tray +30, group_dirty unchanged

def test_a_ten_second_hold_with_the_disc_locked_in_is_a_backflush_cycle():
    # disc in, locked: hold the 1 CUP key for 10 seconds; wait 10 seconds → backflush_cycles 1, tray +30, group_dirty False, no shot

def test_a_three_second_hold_with_the_disc_and_a_tablet_is_the_cleaning_cycle():   # … clean_light False at the end, tray +150

def test_a_five_second_hold_with_descaler_in_the_tank_descales():                  # descaler 100 mL + water to 1000 in the tank, closed: hold 2 CUP 5 s; wait 25 s → tray +300, descale_light False

def test_a_half_matching_hold_is_a_manual_run_and_says_why():
    # disc in the basket, portafilter NOT locked: hold the 1 CUP key for 10 seconds → a manual water run (tray +150) and the feedback
    # message contains "lock the portafilter"

def test_the_same_key_stops_a_programmed_run():               # press 2 CUP (water), wait 2 seconds, press 2 CUP → tray 30, done, stopped

def test_a_key_while_a_cycle_runs_is_refused():
```

- [ ] **Step 2: Run** `pytest tests/test_coffee_runs.py -q`. Expected: FAIL (`check_press` refuses "lock portafilter in the group head first"; no manual run).
- [ ] **Step 3: Implement** the logic changes; `_press_entity`: after the press steps, `chunks = logic.hold_plan(hold)` → `self._emit_chunks(chunks, "hold")` then `logic.release_key(e)` (only for logics that define `hold_plan`; `getattr` with a `[]` default).
- [ ] **Step 4: Run** `pytest tests/test_coffee_runs.py tests/test_coffee_logic.py -q`. Expected: PASS after the rewritten purge / brew tests in `test_coffee_logic.py` use primitive sentences (`hold the 1 CUP key for 3 seconds` for the purge; `press the 2 CUP key` + `wait 40 seconds` for a shot).
- [ ] **Step 5: Run** `pytest tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically tests/test_semantic.py -q`. Expected: PASS (the base `on_press` signature change is transparent).

### Task 4: Steam, hot-water flags, wait-until and read

**Files:**
- Modify: `device_video/semantic/device_logic.py` (`wait_plan` steam / hot-water branches, `on_knob`, `TEXTURES`, `hot_in`, `warm`, `clean`, `on_pour`, `empty_part`; delete `check_preheat`, `on_preheated`, `check_rinse`, `on_rinsed`, `begin_wand_purge`, `end_wand_purge`, `on_steamed`, `purged`, `check_steam`, `steam_seconds`, `steam_plan`, `check_purge_wand`, `check_hot_water`; add `parse_condition`, `condition_true`, `predict_s`, `wait_until`, `WaitRefused`, `read`)
- Test: `tests/test_coffee_logic.py` (+ new tests), `tests/test_coffee_conditions.py` (new; `parse_condition` is pure)

**Interfaces:**
- Consumes: Task 3's run model (`wait_until` predicts the shot's end from it).
- Produces: `TEXTURES = {"microfoam": 50.0, "velvety": 80.0, "thick foam": 120.0}`; `parse_condition(text) -> Condition(kind, **args)` with kinds `holds(container, qty, substance|None)`, `shot_done`, `grinder_done`, `cycle_done(kind|None)`, `scale_reads(qty)`, `milk_texture(word)`, `milk_temp(celsius)`, `light_off(name)`, `key_ran(key, qty)` (a text that is none → `ValueError` naming the seven forms); `condition_true(c) -> bool`; `predict_s(c) -> float | None` (seconds until true from the running processes; `None` when nothing running can make it true, including a foam target above the jug's room); `wait_until(text, cap_s=60.0) -> chunks` (slices `wait_plan` at the predicted crossing, re-checks, raises `WaitRefused(reason)` — a `ValueError` subclass — at once when `predict_s` is `None` and the condition is false, or after `cap_s`; returns `[]` when already true); `read(ref_text_or_entity) -> (words: str, values: dict)` for the scale, the pressure gauge, the lights, the water tank, the hopper, the drip tray, the knock box, the jug and any cup; `READABLE: dict[str, callable]`. Steam: position `steam` with the jug under and ≥ 50 mL → as today; otherwise condensate `WAND_PURGE_MLS·dt` into the tray and `wand_inside_clean = True` once ≥ 1 s; `on_knob(e, q)` returns the wand-film fx when the steam dial leaves `steam` after `steam_s > 0` this session (`wand_dirty = True`). Hot water: `hot_in[cid] += got`; a cup is in `warm` once `hot_in ≥ 60`; `rinse_pending[cid]` once `hot_in ≥ 45` (the portafilter is `clean` at once when ≥ 45 mL ran through it without a puck); emptying a vessel with `rinse_pending` (via `on_pour` to the sink or `empty_part`) sets `clean[cid] = True` and resets `hot_in`.

- [ ] **Step 1: Write the failing tests**:

```python
# tests/test_coffee_conditions.py (pure)
def test_parse_condition_covers_the_seven_forms():
    assert parse_condition("the glass cup holds 45 mL of hot water").kind == "holds"
    assert parse_condition("the shot stops").kind == "shot_done" and parse_condition("the shot has stopped").kind == "shot_done"
    assert parse_condition("the descaling cycle ends").kind == "cycle_done"
    assert parse_condition("the scale reads 18 g").kind == "scale_reads"
    assert parse_condition("the milk is velvety").kind == "milk_texture" and parse_condition("the milk reaches 60 °C").kind == "milk_temp"
    assert parse_condition("the CLEAN light goes off").kind == "light_off" and parse_condition("the 2 CUP key has run 45 mL").kind == "key_ran"
    with pytest.raises(ValueError): parse_condition("the moon rises")

# tests/test_coffee_logic.py (sessions)
def test_steam_with_nothing_under_the_wand_purges_into_the_tray():
    # swing out the steam wand; turn the steam dial to steam; wait 2 seconds; turn the steam dial to off → tray +20, wand_inside_clean True, wand_dirty False
def test_leaving_steam_after_foaming_puts_the_film_on_the_wand():
    # 150 mL milk in the jug, jug under the wand, dial to steam, wait 8 seconds, dial to off → foam 80, temp 44, wand_dirty True, the dial-off step carries state_fx
def test_sixty_ml_of_hot_water_warms_the_cup_and_emptying_after_forty_five_cleans_it():
def test_the_basket_is_clean_after_forty_five_ml_through_it():
def test_wait_until_the_cup_holds_45_ml_ends_the_chunk_at_the_crossing():
    # cup under the outlet, dial to hot water: "wait until the glass cup holds 45 mL of hot water" → elapsed 3.0 s, cup hot_water 45.0 exactly
def test_wait_until_an_already_true_condition_takes_no_time():   # feedback message contains "already"
def test_wait_until_refuses_at_once_when_nothing_can_change_it():  # "wait until the scale reads 18 g" with nothing running → rejected, message names the condition
def test_wait_until_refuses_after_the_cap():                       # a water run (30 mL, 2 s) and "wait until the glass cup holds 300 mL of hot water for at most 5 seconds" … rejected after 5 s, world unchanged (tray back to its value before)
def test_thick_foam_is_refused_when_the_jug_has_no_room():         # 300 mL milk: "wait until the milk is thick foam" → rejected, message contains "230"
def test_read_the_scale_and_the_lights():                          # "read the scale" → message "0.0 g"; "check the DESCALE light" → "off"
```

- [ ] **Step 2: Run** `pytest tests/test_coffee_conditions.py tests/test_coffee_logic.py -q -k "condition or steam or warm or clean or wait_until or read"`. Expected: FAIL (`parse_condition` missing; steam without `begin_wand_purge` adds a one-off 10 mL).
- [ ] **Step 3: Implement** (the predictor: one function per running process returning the seconds to the condition's crossing — the hot-water fill, the shot volume, the manual run, the grinder, the cycle timer, the foam / temperature ramp, the program recording — and `None` otherwise). The expander side (`fam_wait` with `cond`, `fam_read`) is Task 5; here the tests may call `s.logic.wait_until` / `s.logic.read` directly after driving the state with sentences.
- [ ] **Step 4: Run** `pytest tests/test_coffee_conditions.py tests/test_coffee_logic.py tests/test_coffee_runs.py -q`. Expected: PASS.

### Task 5: The expander — primitives and aliases, the macros removed

**Files:**
- Rewrite: `device_video/semantic/coffee_families.py` (keep `_save/_restore`, `_move_to`, `_set_part`, `_dial`, `_press_key`, `_run_chunks`, `_use_tool`, `_handle_prop`, `_pour_out`, `_aim_at_sink`, `_pour_all`, `_retarget`, `_reach_error`, `_amount`, `_check`, `_object`, `_grams`, `_column_m`, the WIPE / BRUSH tables; add `ALIASES`, `TWIST_RAD`, `fam_wait`, `fam_read`, `fam_pour`, `fam_press`, `fam_move`, `fam_grind`, `fam_knock`, `fam_wipe`; keep `fam_distribute`, `fam_tamp`, `fam_swirl`, `fam_tap`; delete the 20 macro families and `_hot_rinse`, `_hopper_off`, `_hopper_on`, `_blind_basket_in`, `_blind_basket_out`, `_cycle`)
- Modify: `device_video/semantic/families.py:251-273` (`Expander.run` stamps `res.alias = req.alias`), `device_video/semantic/device_logic.py` (`check_move` into the cradle keeps only the basket-type check; `on_move` no longer arms grinding; `check_grind(target, g)` carries the cradle reasons; new `arm_dose(target)` (the push: `grinding = {target, left_g: dose_g(), done_g: 0}`); `on_move(knock_rest)` no longer transfers the puck; new `check_knock()` / `on_knock()`; `check_wipe` adds the wand-out reason; `plan_rosetta` used by `fam_pour`)
- Delete: `tests/test_coffee_families_1.py` … `_4.py`
- Test: `tests/test_coffee_primitives.py`, `tests/test_coffee_aliases.py` (new)

**Interfaces:**
- Consumes: `ActionRequest.alias` (Task 1), `hold_plan` / `release_key` (Task 3), `wait_until` / `read` / `WaitRefused` (Task 4).
- Produces: `CoffeeExpander.ALIASES: dict[str, callable(self, req) -> ActionRequest | str]` for the five computed aliases (a returned `str` is an accepted no-op's feedback: `power` already in that state); `CoffeeExpander.run(req)` resolves `req.alias in ALIASES` before dispatch and stamps `res.alias`; `TWIST_RAD = {"prop_home.hopper": 0.5, "tank_filter_seat": 0.5, "prop_home.filter_cartridge": 0.5}` — `fam_move` passes `twist_rad=+v` when the destination is a key, `−v` when the origin is (the group head keeps `motion.LOCK_TWIST_RAD`); `fam_pour`: `dst` = the sink → `_pour_out` (props) or the tipped-part abstraction (a slid-out drip tray / water tank: `parts_open ≥ 0.5`, else refuse "slide the drip tray out first"); `pourqty` `everything | all` → all, `half`, `up to <qty>` → `qty − dst amount` (refuse "already holds" when ≤ 0), `<qty>`; `manner == "slowly"` → `rate=MILK_POUR_MLS, tilt_deg=MILK_TILT_DEG` and `rosetta = logic.plan_rosetta(dst)` when the source is the jug; `fam_grind`: no `qty` → `logic.arm_dose()` + a 0.5 s `push` step at the cradle; `qty` → `grind_plan(g)` chunks (the hold); both `_check(logic.check_grind(target, g))` with the target = the basket at `cradle_rest` (refuse "set the portafilter or the dosing cup in the grinder cradle first" when none); `fam_knock`: `_check(logic.check_knock())` then `_handle_prop(pf, "tap", {"lift_m": 0.03, "taps": 2}, 0.8, …, state_fx=logic.on_knock())`; `fam_wipe`: the cloth sites + `"grinder throat" → ("burr_seat", grinder_brush, BRUSH_IN_THROAT)`; `fam_wait`: `cond` → `logic.wait_until(cond, cap)` chunks (`WaitRefused` → `_Reject("precondition_failed", str(e))`), feedback "waited <t> s until <cond>" or "<cond> already holds"; `fam_read`: `logic.read(req.args["ref"])` → `look_at` + `idle` steps, feedback = the words, `normalized` = the values; `fam_press`: `_press_entity(..., hold_max_s=10.0)`.

- [ ] **Step 1: Write the failing tests**: in `tests/test_coffee_primitives.py` one accept and one refuse per primitive through `Session.step` (17 × 2, named `test_<primitive>_accepts_…` / `test_<primitive>_refuses_…`; the accept asserts the steps' actions and the state the design gives, e.g. `test_grind_without_an_amount_arms_the_dial_dose`: cradle, `grind`, `wait until the grinder stops` → 18 g, elapsed 9.0 s; `test_grind_with_an_amount_is_a_hold`: `grind 14 g` → 14 g, the command's own elapsed 7.0 s; `test_a_basket_set_in_the_cradle_does_not_grind`; `test_knock_needs_the_portafilter_on_the_knock_box`; `test_wipe_refuses_the_wand_swung_out`; `test_move_twists_come_from_the_anchor_table` (the hopper off its seat: `twist_rad == -0.5`, back: `+0.5`); `test_pour_everything_from_the_slid_out_tray_into_the_sink`; `test_pour_up_to_a_level`; `test_pour_up_to_a_level_refuses_when_already_there`; `test_pour_slowly_from_the_jug_makes_a_rosetta_on_a_crema_shot`); in `tests/test_coffee_aliases.py` one accept per alias (12) asserting `s.results[-1].alias == <id>` and the primitive's effect, plus `test_power_already_on_is_a_no_op`, `test_stop_the_shot_refuses_without_a_shot`, `test_unlock_refuses_when_not_locked`, `test_latte_art_needs_a_crema_shot`, `test_run_stamps_the_alias_on_the_result`, `test_no_macro_family_remains` (`not any(n.startswith("fam_") and n[4:] in {"descale", "preheat", "backflush", "steam", "rinse", "clean_cycle", "clean_grinder", "replace_filter", "refill_tank", "fill_hopper", "empty_hopper", "hot_water", "purge_group", "purge_wand", "program_shot", "weigh", "knock_out", "brew", "pour_milk", "select_filter", "power", "stop", "tare", "set_dose", "set_grind_size", "lock", "unlock", "dose", "empty"} for n in dir(CoffeeExpander))`).
- [ ] **Step 2: Run** `pytest tests/test_coffee_primitives.py tests/test_coffee_aliases.py -q`. Expected: FAIL (no `fam_knock`, `fam_read`; the macro methods still exist).
- [ ] **Step 3: Rewrite** `coffee_families.py` and the logic hooks listed above; delete the four old test files.
- [ ] **Step 4: Run** `pytest tests/test_coffee_primitives.py tests/test_coffee_aliases.py tests/test_coffee_logic.py tests/test_coffee_runs.py tests/test_semantic.py tests/test_ledger.py -q`. Expected: PASS.
- [ ] **Step 5: Run** `pytest tests/test_coffee_programs.py::test_other_scenes_programs_expand_byte_identically -q`. Expected: PASS.

### Task 6: Corpus v2 — the 40 programs, the sweeps, the corpus document

**Files:**
- Rewrite: `config/programs/coffee_*.yaml` (40), `config/sweeps.yaml` (the 8 coffee sets)
- Create: `claude_tasks/human_device_simulation/plans/2026-10-21-coffee-corpus-v2.md` (the 40 rows: id, R/C, the action list with `proc:` steps as written, sub-goals in words, and a "why this window moved" column where one did); the old corpus doc gets a one-line "superseded by …" header
- Modify: `tests/test_coffee_programs.py` (bound 200 → 300 s; the named end-state tests keep their assertions), `tests/test_sweeps.py` (the coffee sets' `before` / `command` / `after`)
- Test: `tests/test_coffee_programs.py`, `tests/test_sweeps.py`

**Interfaces:**
- Consumes: Task 2's `proc:` steps, Task 5's primitives and aliases.
- Produces: 40 programs whose `actions` mix sentences and `proc:` steps; `rendered: true` on the same 12 ids as today; the sweep sets `grind_mass` (before `move the portafilter into the grinder cradle`, command `grind {v}`, after `move the portafilter back where it was`), `steam_time` (before `lock …`, `pour 150 mL of milk …`, `swing out the steam wand`, `move the jug under the steam wand`, `turn the steam dial to steam`; command `wait {v}`; after `turn the steam dial to off`, `move the jug beside the machine`), `hot_water` (before `move the glass cup under the hot water outlet`, `turn the steam dial to hot water`; command `wait until the glass cup holds {v} of hot water`; after `turn the steam dial to off`, `move the glass cup back where it was`), `tamp_pressure` (before cradle · `grind` · `wait until the grinder stops` · back; command `tamp the grounds {v}`); `grind_dose`, `pour_amount`, `pour_small`, `wand_angle` unchanged.
- Authoring rules the programs must satisfy (tested in Task 7): R1 every primitive in ≥ 3 tasks, every alias and procedure in ≥ 1; R2 every prop in ≥ 2 sentences; R3 ≥ 2 forms per primitive across the corpus; R4 ≥ 5 tasks interleave (a `wait until` after at least one other sentence since the process started — e.g. latte: `press the 2 CUP key` · the steam procedure · `wait until the shot stops`); R5 ≥ 5 (primitive, object) pairs absent from `coffee_diversity_old.json`.

- [ ] **Step 1: Raise the bound and run** `pytest tests/test_coffee_programs.py -q`. Expected: FAIL (the programs still use macro sentences: "not a command I know").
- [ ] **Step 2: Rewrite the 15 drink programs** (sentences + `proc:` steps; sub-goals untouched unless a window must move).
- [ ] **Step 3: Rewrite the 7 preparation and 18 maintenance programs**; write the corpus doc as you go.
- [ ] **Step 4: Run** `pytest tests/test_coffee_programs.py -q`. Expected: PASS (`test_forty_programs_all_accepted_with_their_subgoals`, `test_every_task_program_succeeds_on_its_subgoals`, the four named end-state tests, the 300 s bound).
- [ ] **Step 5: Rewrite the sweep sets and their tests**; run `pytest tests/test_sweeps.py -q` and `$PY -m device_video semantic sweeps` (writes the 48 sweep programs; CPU). Expected: PASS; 48 program ids printed.
- [ ] **Step 6: Run** `pytest tests/test_coffee_programs.py tests/test_sweeps.py tests/test_procedures.py -q`. Expected: PASS.

### Task 7: Coverage, matrices and diversity metrics

**Files:**
- Rewrite: `tools/coffee_coverage.py`
- Delete: `tools/corpus_pairs_old.py` (S2's throwaway; its json stays under `results/`)
- Modify: `tests/test_coffee_coverage.py`; create `tests/test_corpus_rules.py`
- Outputs: `results/human_device_simulation/tables/coffee_task_coverage.md`, `coffee_family_matrix.md` (primitives × tasks), `coffee_procedure_matrix.md`, `coffee_diversity.md`; `outputs/human_device_simulation/semantic/coffee_coverage.json`

**Interfaces:**
- Consumes: `prog["provenance"]` (Task 2), `ActionResult.alias` (Task 5), `coffee_diversity_old.json` (S2).
- Produces: `coverage_rows()` rows = `{row, id, program_id, tier, rendered, n_actions (sentences after expansion), n_procs, procedures: [ids], primitives: [ids in first-use order], aliases: [ids], forms: {primitive: [template ids used]}, accepted, n_subgoals, subgoals_ok, run_s, interleaves: bool}`; `family_matrix() -> {primitive: [task ids]}` (17 rows, set order); `procedure_matrix() -> {proc: [task ids]}`; `pair_matrix() -> {primitive: sorted objects}` (the grounded object / container / part / control of each accepted sentence); `diversity_metrics() -> {"entropy": float, "tasks_per_primitive": {"min", "median", "max", "per": {...}}, "distinct_ratio": float, "slot_spread": {slot: {"n": int, "values": [...]}}, "pairs": int, "new_pairs": [[p, o], ...], "long_tail": {"primitives": [...], "props": [...], "aliases": [...], "procedures": [...]}, "interleaving": [task ids], "run_length_s": float, "old": {... from S2's json}}`; `write_tables()`, `write_json()`; `totals_text()`; the json keys `rows`, `matrix`, `procedures`, `pairs`, `metrics`, `generic` (the seven generic ids), `sweeps` (unchanged shape).

- [ ] **Step 1: Write the failing tests** (`tests/test_corpus_rules.py`, all `needs_scenes`): `test_corpus_rule_R1_every_primitive_in_three_tasks_every_alias_and_procedure_used`, `test_corpus_rule_R2_every_prop_in_two_sentences`, `test_corpus_rule_R3_two_forms_per_primitive`, `test_corpus_rule_R4_five_tasks_interleave`, `test_corpus_rule_R5_five_new_primitive_object_pairs`, `test_diversity_targets_met` (`entropy >= 0.75`, `tasks_per_primitive.min >= 3`, every slot `n >= 3`, `pairs >= 60`, every long-tail list empty, `len(interleaving) >= 5`); in `tests/test_coffee_coverage.py`: `test_matrix_rows_are_the_seventeen_primitives_in_set_order`, `test_rows_count_expanded_sentences_and_name_their_procedures` (latte: `n_actions == len(prog["actions"])`, `"steam_until" in procedures`), `test_json_and_markdown_agree` (kept).
- [ ] **Step 2: Run** `pytest tests/test_corpus_rules.py tests/test_coffee_coverage.py -q`. Expected: FAIL (`procedure_matrix` missing; `family_matrix` keyed by the old ids).
- [ ] **Step 3: Rewrite the tool** (rows from a session per program; forms = which template matched — expose `family_set.match(fs, text) -> (family, template index, args, alias)` beside `parse_with`; pairs from `res.grounded` ids), run `$PY tools/coffee_coverage.py --json`, read `coffee_diversity.md`.
- [ ] **Step 4: Run** `pytest tests/test_corpus_rules.py tests/test_coffee_coverage.py -q`. Expected: PASS. If a rule fails, the fix is in the corpus (Task 6's files), never in the threshold; ledger the program changed and why.

### Task 8: Pages — the three layers on the Action space page, the corpus table, a local build

**Files:**
- Modify: `device_video/space_page.py:261-293` (`set_section_html`: "Primitives" (commands + forms), "Aliases" (under their primitive), "Procedures" (each `<details>` expanded to its sentences), "Primitive × task", "Procedure × task", "Diversity" (the metrics table, old vs new)), `:311-322` (`lead_html` counts primitives / aliases / procedures), `device_video/catalog.py:154-172` (`_coverage_table_html` columns task · tier · sentences · procedures · primitives · accepted · sub-goals · rendered), `:132-152` (`_coverage_doc` compares the expanded sentence count), `tools/coffee_page_check.py` if it pins the old columns
- Test: `tests/test_action_space.py`, `tests/test_catalog.py`; a local build + checker run

**Interfaces:**
- Consumes: Task 7's json (`rows`, `matrix`, `procedures`, `pairs`, `metrics`), Task 1's `space["aliases"]`, Task 2's `load_procedures`.
- Produces: `space_page.procedures_html(procs) -> str`, `space_page.metrics_html(metrics) -> str`; the coffee section of `space.html`; the corpus table of `coffee_machine.html`.

- [ ] **Step 1: Write the failing tests**: `test_space_page_lists_primitives_aliases_and_procedures_for_the_coffee_machine` (the section html contains `<h3>Primitives</h3>`, 17 `.cmd` rows, `also:` lines under `turn` naming `set the dose to`, a `<details class="proc">` per procedure with its expanded sentences, two matrices, the metrics table with "entropy"), `test_space_page_lead_counts_the_three_layers`, `test_corpus_table_has_procedure_and_primitive_columns`, `test_coverage_doc_refuses_a_stale_sentence_count` (updated to the expanded count).
- [ ] **Step 2: Run** `pytest tests/test_action_space.py tests/test_catalog.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement**; then build locally: `$PY -m device_video semantic space --scene coffee_machine` (writes the new action-space files), `$PY tools/coffee_coverage.py --json`, `$PY -m device_video site build --runs <the 36 run dirs as in tools/README.md> --out /gpfs/scrubbed/jxb1st/tmp/site_p4 2>&1 | tee $SP/site_build_p4.log`. Expected: the build completes; 36 lines "the last bake attempt used other inputs … not published" (stale runs); `coffee_machine.html` has the corpus table, `space.html` the coffee section.
- [ ] **Step 4: Playwright**: copy `$SP/p3_site_check.py` to `$SP/p4_site_check.py`, drop the video-count assertions, keep: no console errors, no horizontal overflow at 1280 / 420 on `space.html`, `coffee_machine.html`, `sweeps.html`, the procedure `<details>` toggles open; run it on the local build. Expected: PASS; screenshots `$SP/p4_space_1280.png`, `$SP/p4_space_420.png` looked at.
- [ ] **Step 5: Run** `pytest tests/test_action_space.py tests/test_catalog.py tests/test_sweep_page.py -q`. Expected: PASS.

### Task 9: Docs, logs, memory, the whole suite

**Files:**
- Modify: `experiments/human_device_simulation/ACTION_SPACE.md` (a "Three layers: primitives, aliases, procedures" section with the minimality criterion and the 17 / 12 / 28 lists), `experiments/human_device_simulation/README.md` (Status / When), `tools/README.md` (coverage tool outputs), `claude_tasks/human_device_simulation/{resultlog,readmelog,paperlog}.md` (dated 2026-10-21 sections: old vs new diversity numbers, the three layers, the rulings), `progress.md`, `problem.md` (anything that bit), memory `coffee-exemplar.md` (+ a new `minimal-actions.md` and its MEMORY.md line)
- Test: the whole suite

- [ ] **Step 1: Run the whole suite** `pytest tests -q 2>&1 | tail -5 > <workspace>/suite_final.txt`. Expected: all green; the count in the ledger.
- [ ] **Step 2: Write the docs and logs**; `resultlog.md` carries the table: metric · old (from `coffee_diversity_old.json`) · new (from `coffee_diversity.md`) · target.
- [ ] **Step 3: Review package** `pkg.sh` → the final whole-plan review (fresh reviewer, most capable model), fix pass by TDD, suite green, ledger.

---

## Later (not this plan, for the record)

- Bake the 40 programs + 48 sweep programs on MIG (`submit_jobs/human_device_simulation_bake.slurm`), check frames for the new primitives (grind push / hold, knock, read, the twisted moves, the tipped tray), re-render the 12 rendered tasks + 24 sweep clips (≈ $200 at the longer run lengths), plus **one short clip per primitive (17 × 3 views, ≈ $5)** embedded beside each primitive on the Action space page so every family has a video; then device time during motion (the builder-check's question 1); then publish with another history squash.
