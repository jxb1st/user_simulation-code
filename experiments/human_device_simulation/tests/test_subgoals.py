"""Sub-goals as conditions over the scene graph (design 2026-10-18-scene-graph-subgoals-design.md Sec. 7): the two atom forms, load-time
validation, the once / end semantics of the progress record, and the results table."""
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
    ({"id": "x", "words": "w", "all": [{"edge": "at", "from": "bowl", "to": "cavity_place", "min": 1}]}, "contains"),
    ({"id": True, "words": "w", "all": [{"node": "door", "attr": "open", "is": 1}]}, "id must be a string"),    # yaml `id: on` (plan 2 Task 10)
    ({"id": "x", "words": 7, "all": [{"node": "door", "attr": "open", "is": 1}]}, "words must be a string")])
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


def test_progress_refuses_a_run_with_different_steps():
    from device_video.semantic.program import ProgressRefused, progress_program
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "config" / "programs"
    sem = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic/fam_move_fl/semantic.json")
    before = sem.stat().st_mtime
    with pytest.raises(ProgressRefused, match="fam_move_fl_seed37"):
        progress_program(root / "fam_move_fl.yaml")
    assert sem.stat().st_mtime == before


def test_min_over_a_null_counter_is_false_not_an_error():
    """A counter that is null before its first event (last_shot.t_s at index 0) does not meet a threshold; it does not abort the run."""
    g = _g(1.0); g["nodes"]["microwave_v2"]["attrs"]["last_shot"] = {"t_s": None}
    atom = SGL.load({"subgoals": [{"id": "x", "words": "w", "all": [{"node": "device", "attr": "last_shot.t_s", "min": 25}]}]}, g)[0].atoms[0]
    assert SGL.holds(atom, g) is False
    g2 = _g(2.0); g2["nodes"]["microwave_v2"]["attrs"]["last_shot"] = {"t_s": 30.0}
    assert SGL.holds(atom, g2) is True


SCENES = __import__("pathlib").Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_microwave_v2" / "scene.json").exists(), reason="scenes not built")
BAD = {"program_id": "zz_bad_subgoal_test", "scene": "microwave_v2", "actions": ["open the microwave door"],
       "subgoals": [{"id": "x", "words": "w", "all": [{"node": "cup", "attr": "open", "is": 1}]}]}


@needs_scenes
def test_expand_and_write_validates_subgoals_before_writing_anything():
    import shutil
    from device_video.paths import load_project_config, outputs_dir
    from device_video.semantic.program import expand_and_write
    out = outputs_dir(load_project_config()) / "semantic" / BAD["program_id"]
    shutil.rmtree(out, ignore_errors=True)
    try:
        with pytest.raises(SGL.SubgoalError, match="cup"):
            expand_and_write(dict(BAD))
        assert not out.exists()
    finally:
        shutil.rmtree(out, ignore_errors=True)


@needs_scenes
def test_progress_all_reports_a_bad_subgoal_and_continues(tmp_path, capsys):
    import shutil, yaml
    from device_video.paths import load_project_config, outputs_dir
    from device_video.semantic.program import progress_all
    p = tmp_path / "zz_bad_subgoal_test.yaml"
    p.write_text(yaml.safe_dump(BAD, sort_keys=False))
    out = outputs_dir(load_project_config()) / "semantic" / BAD["program_id"]
    try:
        assert progress_all([str(p)]) == 1
        assert "error   zz_bad_subgoal_test" in capsys.readouterr().out
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_record_carries_its_atoms_and_their_text():
    """The progress record is self-contained: each sub-goal lists its atoms (node ids resolved) and `atom_text` prints one."""
    graphs = [_g(1.0), _g(5.0, bowl_at="cavity_place", glass_ice=80.0)]
    by = {s["id"]: s for s in SGL.evaluate(SGL.load(PROG, graphs[0]), graphs)["subgoals"]}
    assert by["loaded"]["all"] == [{"edge": "at", "from": "bowl", "to": "cavity_place"}, {"node": "door", "attr": "open", "max": 0.05}]
    assert by["started"]["all"] == [{"node": "microwave_v2", "attr": "running", "is": True}]        # "device" resolved to the node
    assert by["ice"]["all"] == [{"edge": "contains", "from": "glass", "to": "ice", "min": 75}]
    assert by["no_ice"]["all"] == [{"edge": "contains", "from": "glass", "to": "none"}]
    assert [SGL.atom_text(a) for a in by["loaded"]["all"]] == ["at(bowl, cavity_place)", "door.open ≤ 0.05"]
    assert SGL.atom_text({"node": "microwave_v2", "attr": "mode", "is": None}) == "microwave_v2.mode = none"
    assert SGL.atom_text({"node": "microwave_v2", "attr": "running", "is": True}) == "microwave_v2.running = true"
    assert SGL.atom_text({"node": "microwave_v2", "attr": "clock", "not": "6:30"}) == 'microwave_v2.clock ≠ "6:30"'
    assert SGL.atom_text({"node": "coffee_machine", "attr": "last_shot.mL", "min": 50}) == "coffee_machine.last_shot.mL ≥ 50"
    assert SGL.atom_text({"edge": "contains", "from": "glass", "to": "ice", "min": 75}) == "contains(glass, ice) ≥ 75"
    assert SGL.atom_text({"edge": "contains", "from": "glass", "to": "none"}) == "contains(glass, none)"
    assert SGL.atom_text({"edge": "at", "from": "bowl", "to": "home"}) == "at(bowl, home)"


# ---- plan 2 Task 5: a program's `start_state: {device, ledger, at}` (the coffee corpus' maintenance tasks)
from pathlib import Path

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
START_PROG = """program_id: test_start_state
scene: coffee_machine
seed: 37
goal: run the cleaning cycle
start_state:
  device:
    clean_light: true
  ledger:
    drip_tray:
      contents:
        water: 200
actions:
- wait 1 second
subgoals:
- {id: lit, words: the CLEAN light is on, all: [{node: device, attr: clean_light, is: true}, {node: device, attr: tray_ml, min: 200}]}
"""


@needs_scenes
def test_start_state_program_loads_and_its_initial_graph_has_the_light(tmp_path):
    from device_video.semantic.program import load_program, session_for
    p = tmp_path / "test_start_state.yaml"
    p.write_text(START_PROG)
    prog = load_program(p)
    s = session_for(prog)
    assert s.graphs[0]["nodes"]["coffee_machine"]["attrs"]["clean_light"] is True
    pr = s.progress(SGL.load(prog, s.graphs[0]))
    assert pr["success"] and pr["subgoals"][0]["first_true"]["command"] == 0
    assert "fx_led_clean_on" in s.ex.steps[0]["state_fx"]


@needs_scenes
def test_start_state_blocks_are_checked_at_load(tmp_path):
    from device_video.semantic.program import load_program
    for bad, exc in ((START_PROG.replace("  ledger:", "  rows:"), KeyError),
                     (START_PROG.replace("start_state:", "initial_state: {}\nstart_state:"), ValueError)):
        p = tmp_path / "bad.yaml"
        p.write_text(bad)
        with pytest.raises(exc):
            load_program(p)


# the corpus' maintenance rows (2026-10-19-coffee-corpus.md, "Maintenance") with their start-state column: each must load and show in the graph
MAINTENANCE_START = {
    "purge_wipe_wand": ({"device": {"wand_dirty": True}}, [("coffee_machine", "wand_dirty", True)]),
    "knock_out_rinse": ({"device": {"clean": {"portafilter": False}}, "ledger": {"portafilter": {"contents": {"grounds": 18}, "flags": {"puck": True}}},
                         "at": {"portafilter": "group_locked"}}, [("portafilter", "puck", True), ("coffee_machine", "locked", True), ("portafilter", "clean", False)]),
    "empty_tray": ({"ledger": {"drip_tray": {"contents": {"water": 400}}}}, [("coffee_machine", "tray_ml", 400.0)]),
    "empty_knock_box": ({"ledger": {"knock_box": {"contents": {"puck": 3}}}}, [("coffee_machine", "knock_box_pucks", 3.0)]),
    "refill_tank": ({"ledger": {"water_tank": {"contents": {"water": 300}}}}, [("coffee_machine", "tank_ml", 300.0)]),
    "replace_filter": ({"device": {"filter_age": 60}}, [("coffee_machine", "filter_age", 60), ("water_tank", "cartridge", "old")]),
    "backflush": ({"device": {"group_dirty": True}}, [("coffee_machine", "group_dirty", True)]),
    "clean_cycle": ({"device": {"clean_light": True}}, [("coffee_machine", "clean_light", True)]),
    "descale": ({"device": {"descale_light": True}, "ledger": {"water_tank": {"contents": {"water": 1000}}}},
                [("coffee_machine", "descale_light", True), ("coffee_machine", "tank_ml", 1000.0)]),
    "clean_grinder": ({"device": {"grinder_clean": False}, "ledger": {"hopper": {"contents": {"beans": 60}}}}, [("hopper", "beans_g", 60.0), ("coffee_machine", "grinder_clean", False)]),
    "empty_hopper": ({"ledger": {"hopper": {"contents": {"beans": 60}}}}, [("hopper", "beans_g", 60.0), ("coffee_machine", "hopper_on", True)]),
    "rinse_jug": ({"device": {"clean": {"jug": False}}}, [("jug", "clean", False)]),
    "rinse_cup": ({"device": {"clean": {"glass_cup": False}}}, [("glass_cup", "clean", False)]),
    "start_of_day": ({"device": {"power": False}}, [("coffee_machine", "power", False)]),
    "end_of_day": ({"device": {"wand_dirty": True, "clean": {"portafilter": False}},
                    "ledger": {"portafilter": {"contents": {"grounds": 18}, "flags": {"puck": True}}, "drip_tray": {"contents": {"water": 300}},
                               "knock_box": {"contents": {"puck": 2}}, "water_tank": {"contents": {"water": 400}}}, "at": {"portafilter": "group_locked"}},
                   [("coffee_machine", "wand_dirty", True), ("coffee_machine", "locked", True), ("coffee_machine", "tray_ml", 300.0),
                    ("coffee_machine", "knock_box_pucks", 2.0), ("coffee_machine", "tank_ml", 400.0)]),
    "weekly": ({"device": {"group_dirty": True}, "ledger": {"drip_tray": {"contents": {"water": 200}}, "water_tank": {"contents": {"water": 500}}}},
               [("coffee_machine", "group_dirty", True), ("coffee_machine", "tray_ml", 200.0), ("coffee_machine", "tank_ml", 500.0)]),
}


@needs_scenes
@pytest.mark.parametrize("task", sorted(MAINTENANCE_START))
def test_every_maintenance_start_state_is_expressible(task, tmp_path):
    import yaml
    from device_video.semantic.program import load_program, session_for
    start, expect = MAINTENANCE_START[task]
    p = tmp_path / f"{task}.yaml"
    p.write_text(yaml.safe_dump({"program_id": f"test_{task}", "scene": "coffee_machine", "seed": 37, "goal": task, "start_state": start, "actions": ["wait 1 second"]}))
    s = session_for(load_program(p))
    for node, attr, value in expect:
        assert s.graphs[0]["nodes"][node]["attrs"][attr] == value, (node, attr)
