"""The coffee station's programs: the 40 corpus programs (plan 2 Task 10) replace the nine pre-plan-2 ones; every command of every
coffee program is accepted, a few workflows end in the right ledger state, every task program succeeds on its sub-goals, and the
programs of the other scenes still expand byte-identically to their stored sequences."""
import glob
from pathlib import Path

import pytest
import yaml

from device_video.semantic.program import load_program, session_for

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
SEMANTIC = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic")
SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
DRINKS = ["espresso_single", "espresso_double", "bean_to_cup", "ristretto", "lungo", "americano", "long_black", "iced_americano", "latte",
          "cappuccino", "flat_white", "cortado", "macchiato", "iced_latte", "hot_water_tea"]
PREPARATION = ["grind_dial_dose", "dosing_cup", "weigh_tare", "distribute_tamp", "program_shot", "double_wall", "preheat"]
MAINTENANCE = ["purge_group", "purge_wipe_wand", "knock_out_rinse", "empty_tray", "empty_knock_box", "refill_tank", "replace_filter", "backflush",
               "clean_cycle", "descale", "clean_grinder", "empty_hopper", "wipe_machine", "rinse_jug", "rinse_cup", "start_of_day", "end_of_day", "weekly"]
COFFEE = [f"coffee_{x}" for x in DRINKS + PREPARATION + MAINTENANCE]         # the corpus (plan 2 Task 10): 40 programs, in corpus order
RETIRED = ["coffee_make_espresso", "coffee_steam_milk", "coffee_program", "coffee_setup", "coffee_bean_to_cup", "coffee_iced_americano",
           "coffee_latte", "coffee_cleanup", "space_coffee_machine"]        # pre-plan-2 programs, kept under config/programs_retired/


def _run(pid):
    return session_for(load_program(CONFIG / "programs" / f"{pid}.yaml"))


def test_the_corpus_replaced_the_retired_programs():
    """The nine pre-plan-2 coffee programs live in config/programs_retired/ (kept for the record); the 40 corpus programs, and only
    they and the check program, are the coffee scene's programs."""
    retired = CONFIG / "programs_retired"
    assert sorted(p.stem for p in retired.glob("*.yaml")) == sorted(RETIRED)
    coffee = sorted(p.stem for p in (CONFIG / "programs").glob("*.yaml")
                    if yaml.safe_load(p.read_text())["scene"] == "coffee_machine" and not p.stem.startswith(("sweep_", "prim_")))
    assert coffee == sorted(COFFEE + ["check_hopper", "check_tools_a", "check_tools_b"])      # (the parameter sweeps and the one-clip-per-primitive programs are generated
    for pid in COFFEE:
        prog = load_program(CONFIG / "programs" / f"{pid}.yaml")
        assert prog["program_id"] == pid and prog["seed"] == 37 and prog["goal"] and prog["subgoals"]


@needs_scenes
@pytest.mark.parametrize("pid", COFFEE)
def test_coffee_program_every_command_accepted(pid):
    s = _run(pid)
    bad = [(r.text, r.feedback) for r in s.results if r.status != "planned"]
    assert not bad, bad
    assert len(s.results) >= 1 and s.ex.t < 300                                         # the longest corpus task (cappuccino) runs 186 s
    doubled = [fb["message"] for fb in s.feedback if "the the " in fb["message"]]
    assert not doubled, doubled                                                            # ids are named by the session; messages never add their own "the"


@needs_scenes
def test_bean_to_cup_ends_with_a_dialled_in_double_shot():
    s = _run("coffee_bean_to_cup")
    L = s.logic.ledger
    assert L.amount("glass_cup", "espresso") == pytest.approx(60.0) and L.flag("glass_cup", "crema")
    assert L.amount("hopper", "beans") == pytest.approx(180.0 - 16.0) and L.amount("bean_bag", "beans") == pytest.approx(250.0 - 120.0)
    assert L.amount("portafilter", "grounds") == pytest.approx(16.0) and L.flag("portafilter", "puck") and L.amount("dosing_cup") == 0
    assert s.logic.grind_size() == pytest.approx(7.0) and s.logic.dose_g() == pytest.approx(16.0) and s.state.obj_at["glass_cup"] == "prop_home.glass_cup"


@needs_scenes
def test_iced_americano_ends_with_espresso_water_and_ice_in_the_glass():
    s = _run("coffee_iced_americano")
    L = s.logic.ledger
    assert L.amount("glass", "ice") == pytest.approx(75.0) and L.amount("glass", "espresso") == pytest.approx(60.0)
    assert L.amount("glass", "water") == pytest.approx(100.0) and L.amount("glass_cup") == 0


@needs_scenes
def test_latte_ends_with_velvety_milk_on_the_double_shot():
    s = _run("coffee_latte")
    L = s.logic.ledger
    assert L.amount("glass_cup", "espresso") == pytest.approx(60.0) and L.amount("glass_cup", "milk") == pytest.approx(120.0)
    assert L.amount("jug", "milk") == pytest.approx(30.0) and L.amount("milk_carton", "milk") == pytest.approx(850.0)
    assert s.logic.swirled and s.logic.tapped and not s.logic.wand_dirty


@needs_scenes
def test_knock_out_rinse_empties_the_basket_into_the_knock_box():
    s = _run("coffee_knock_out_rinse")
    L = s.logic.ledger
    assert L.amount("knock_box", "puck") == 1 and L.amount("portafilter") == 0 and not L.flag("portafilter", "puck")
    assert not L.flag("portafilter", "locked") and s.logic.clean["portafilter"] and s.state.obj_at["portafilter"] == "prop_home.portafilter"


@needs_scenes
def test_other_scenes_programs_expand_byte_identically():
    """The station changed nothing for the other four scenes: their stored sequences are what the code writes today."""
    checked = 0
    for f in sorted(glob.glob(str(CONFIG / "programs" / "*.yaml"))):
        prog = load_program(f)
        if prog["scene"] == "coffee_machine" or prog["program_id"].startswith("fam_move_"):
            continue                       # the four fam_move_* sequences stored on 2026-10-14 predate a look-at change (ACTION_SPACE.md Sec. 9)
        stored = SEMANTIC / prog["program_id"] / "sequence.yaml"
        if not stored.exists():
            continue
        s = session_for(prog)
        seq, _ = s.sequence(prog["program_id"], prog.get("goal"))
        assert seq["steps"] == yaml.safe_load(stored.read_text())["steps"], prog["program_id"]
        checked += 1
    assert checked >= 24


TASKS = COFFEE + ["microwave_v2_cook", "microwave_v2_reheat", "microwave_v2_defrost", "microwave_v2_set_clock", "microwave_use", "printer_use",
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
    assert all(x["holds_from"]["command"] >= 1 for x in rec["subgoals"] if x["when"] == "end"), "a terminal condition that held from the start belongs inside another sub-goal"


@needs_scenes
def test_knock_out_rinse_milestones_and_terminal_condition():
    """A start state that holds at command 0 is no milestone; the terminal condition holds from the last command on."""
    from device_video.semantic import subgoals as SGL
    prog = load_program(CONFIG / "programs" / "coffee_knock_out_rinse.yaml")
    s = session_for(prog)
    rec = SGL.evaluate(SGL.load(prog, s.graphs[0]), s.graphs)
    by = {x["id"]: x for x in rec["subgoals"]}
    assert by["unlocked"]["first_true"]["command"] == 1 and by["puck_out"]["first_true"]["command"] == 3     # unlock · onto the knock box · knock
    assert by["clean_home"]["holds_from"]["command"] == 9 and rec["success"]                # rinse_portafilter's last step brings it home; the final move is a no-op
    locked = SGL.evaluate(SGL.load({"subgoals": [{"id": "locked", "words": "locked in", "all": [{"edge": "locked_in", "from": "portafilter", "to": "group_locked"}]}]}, s.graphs[0]), s.graphs)
    assert locked["subgoals"][0]["first_true"]["command"] == 0 and locked["subgoals"][0]["holds_from"] is None    # locked in at the start, never again


@needs_scenes
def test_probe_programs_have_no_subgoals():
    for f in sorted(glob.glob(str(CONFIG / "programs" / "*.yaml"))):
        prog = load_program(f)
        if prog["program_id"].startswith(("fam_", "space_", "sweep_", "check_", "prim_")):   # probes, coverage runs, parameter sweeps, check-frame programs and the
            assert "subgoals" not in prog, prog["program_id"]                                  # one-clip-per-primitive programs carry no sub-goals
        else:
            assert prog["program_id"] in TASKS and len(prog["subgoals"]) >= 1


@needs_scenes
def test_finalized_record_keeps_graph_changes_and_achieved():
    """What run_program and progress_program write for a recorded run: every action carries its graph_changes and its achieved values."""
    from device_video.semantic.program import expand_program, finalize_record
    prog = load_program(CONFIG / "programs" / "microwave_v2_cook.yaml")                  # a recorded run with targets (the coffee corpus is not baked yet)
    s = session_for(prog)
    seq, _ = s.sequence(prog["program_id"], prog.get("goal"))
    record = {"actions": [{**r.as_record(), "graph_changes": ch} for r, ch in zip(s.results, s.changes)]}
    run_dir = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/microwave_v2_cook_seed37")
    rec = finalize_record(s, record, run_dir, seq)
    assert rec["run_dir"] == str(run_dir) and all("graph_changes" in a and a["achieved"] and a["status"] == "succeeded" for a in rec["actions"])
