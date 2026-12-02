"""The explicit scene graph (design 2026-10-18-scene-graph-subgoals-design.md Sec. 6): nodes, edges and attributes built from a
session's state after every command, the device logics' structured attributes and counters, and the session's bookkeeping."""
import json
from pathlib import Path

import pytest

from device_video.semantic import scene_graph as SG
from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


@needs_scenes
def test_initial_coffee_graph_has_nodes_edges_and_contents():
    s = Session("coffee_machine")
    g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert g["t"] == 1.0 and set(g["nodes"]) >= {"coffee_machine", "hopper_lid", "steam_dial", "display:scale", "cup_place", "cup", "hopper", "left_hand", "beans"}
    assert g["nodes"]["hopper"]["kind"] == "object" and g["nodes"]["drip_tray"]["kind"] == "part" and g["nodes"]["drip_tray"]["attrs"]["open"] == 0.0   # the hopper is a prop since plan 2 Task 4
    assert g["nodes"]["hopper"]["attrs"]["capacity"] == 250.0 and g["nodes"]["portafilter"]["attrs"]["tamped"] is False
    assert {"type": "contains", "from": "hopper", "to": "beans", "attrs": {"amount": 60.0, "unit": "g"}} in g["edges"]
    assert {"type": "at", "from": "cup", "to": "home", "attrs": {}} in g["edges"]
    assert g["nodes"]["left_hand"]["attrs"] == {"holds": None, "at": None}
    assert g["nodes"]["coffee_machine"]["attrs"]["busy"] is False and "displays" not in g["nodes"]["coffee_machine"]["attrs"]
    assert g["nodes"]["display:scale"]["attrs"]["text"] == "0.0"            # the coffee logic's graph_attrs() names the scale text
    json.dumps(g)                                                   # serializable


@needs_scenes
def test_edges_follow_a_move_a_pour_and_a_lock():
    s = Session("coffee_machine")
    s.step("move the cup under the group head"); g1 = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert SG.edges_from(g1, "at", "cup") == [{"type": "at", "from": "cup", "to": "cup_place", "attrs": {}}]
    s.step("add 3 scoops of ice into the glass"); g2 = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert SG.edges_from(g2, "contains", "glass") == [{"type": "contains", "from": "glass", "to": "ice", "attrs": {"amount": 75.0, "unit": "mL"}}]   # the ledger keeps one unit per container: ice in the glass counts in mL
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


@needs_scenes
def test_coffee_logic_counts_shots_and_steam():
    s = Session("coffee_machine")
    for c in ("move the portafilter into the grinder cradle", "grind", "wait 9 seconds", "move the portafilter back where it was", "move the tamper onto the portafilter",
              "move the tamper back where it was", "move the portafilter into the group head", "move the cup under the group head", "press the 2 CUP key", "wait 32 seconds"):
        assert s.step(c)["status"] == "ok", c
    a = s.logic.graph_attrs()
    assert a["shots_done"] == 1 and a["busy"] is False
    assert a["last_shot"] == {"key": "2 cup", "target_ml": 60.0, "ml": 60.0, "stopped": False, "elapsed_s": 30.0, "verdict": "in range", "kind": "espresso"}   # corpus names (plan 2 Task 5)
    assert a["displays"] == {"scale": "0.0"}
    s2 = Session("coffee_machine")
    assert s2.logic.graph_attrs()["last_shot"] == {"key": None, "target_ml": None, "ml": None, "stopped": None, "elapsed_s": None, "verdict": None, "kind": None}
    for c in ("turn the steam dial to steam", "wait 4 seconds"):
        assert s2.step(c)["status"] == "ok"
    assert s2.logic.graph_attrs()["steam_s_total"] == pytest.approx(4.0) and s2.logic.graph_attrs()["busy"] is True
    s3 = Session("coffee_machine", initial_state={"device": {"power": False}})   # POWER switches it on (the machine starts on since Task 6; keys
    for c in ("press the POWER key", "wait until the machine is ready", "press the PROGRAM key", "press the 1 CUP key"):   # pressed while it is off do nothing: Task 8;
                                                                                                                              # it heats 25 s after POWER on (coffee_manual_coverage batch 4)
        assert s3.step(c)["status"] == "ok"
    a3 = s3.logic.graph_attrs()
    assert a3["power"] is True and s3.logic.programming and "programmed" not in a3       # the old string attr went with coffee_program (plan 2 Task 10): programmed_ml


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


@needs_scenes
def test_state_line_clock_is_the_executor_time_after_finish():
    """The state line's clock is the executor's (retreat and end hold included), as before the graph; the graph gives the rest."""
    s = Session("microwave_v2")
    s.step("open the microwave door"); s.finish()
    assert s.ex.t > s.graphs[-1]["t"] and s.state_text().startswith(f"t {s.ex.t:.1f} s · microwave door open 100%")


@needs_scenes
def test_new_props_are_objects_at_home_and_the_hopper_seats_on_the_grinder():
    """Plan 2 Task 4: the twelve new props are objects at their homes; the hopper is a prop seated on the grinder (its home is the
    device anchor hopper_seat), it holds the 60 g of beans, and the hopper lid is no longer a device part."""
    s = Session("coffee_machine"); g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    for pid in ("cloth", "cleaning_disc", "tablet_tub", "descaler", "wdt_tool", "filter_cartridge_new", "grinder_brush", "glass_cup", "sink", "hopper", "hopper_lid", "burr"):
        assert g["nodes"][pid]["kind"] == "object", pid
    assert [e for e in g["edges"] if e["type"] == "at" and e["from"] == "hopper"][0]["to"] == "home"
    assert g["nodes"]["hopper"]["attrs"]["total"] == 60.0 and "hopper_lid" not in {p for p in g["nodes"] if g["nodes"][p]["kind"] == "part"}
    seat = s.graph.anchors["hopper_seat"]["position"]
    assert s.graph.by_id["hopper"].extra["home"] == pytest.approx(seat)                      # the hopper's home is the seat (at_anchor)
    assert s.graph.by_id["hopper_lid"].extra["home"] == pytest.approx(s.graph.anchors["hopper_fill"]["position"])   # the lid sits on the hopper's rim
    assert s.graph.by_id["hopper_fill"].extra["on_object"] == "hopper" and s.graph.by_id["sink_in"].extra["on_object"] == "sink"


# ---- plan 2 Task 5: every attribute the coffee corpus' sub-goals test (corpus reference, "Scene-graph attributes")
@needs_scenes
def test_graph_attrs_carry_every_corpus_attribute():
    s = Session("coffee_machine"); a = s.logic.graph_attrs()
    for k in ("power", "filter", "programmed_ml", "group_dirty", "wand_dirty", "tray_ml", "knock_box_pucks", "tank_ml", "filter_age", "clean_light",
              "descale_light", "grinder_clean", "locked", "last_shot", "backflush_cycles", "busy"):
        assert k in a, k
    c = s.logic.container_attrs("portafilter"); assert {"grounds_g", "tamped_kpa", "distributed", "puck", "clean"} <= set(c)
    j = s.logic.container_attrs("jug"); assert {"milk_ml", "foam_ml", "milk_temp_c", "swirled", "tapped", "clean"} <= set(j)


@needs_scenes
def test_corpus_attributes_sit_on_their_nodes_with_derived_values():
    s = Session("coffee_machine", initial_state={"ledger": {"knock_box": {"contents": {"puck": 3}}, "water_tank": {"contents": {"water": 300}},
                                                            "glass": {"contents": {"ice": 75, "water": 50}}, "cup": {"contents": {"hot_water": 120, "espresso": 30}, "flags": {"crema": True}},
                                                            "dosing_cup": {"contents": {"grounds": 15}}}})
    g = s.graphs[0]
    dev = g["nodes"]["coffee_machine"]["attrs"]
    assert {k: dev[k] for k in ("power", "filter", "programmed_ml", "group_dirty", "wand_dirty", "tray_ml", "knock_box_pucks", "tank_ml", "filter_age",
                                "clean_light", "descale_light", "grinder_clean", "hopper_on", "burr_on", "locked", "backflush_cycles", "busy")} == {
        "power": True, "filter": "single", "programmed_ml": {"1 cup": 30.0, "2 cup": 60.0}, "group_dirty": False, "wand_dirty": False, "tray_ml": 0.0,
        "knock_box_pucks": 3.0, "tank_ml": 300.0, "filter_age": 0, "clean_light": False, "descale_light": False, "grinder_clean": True,
        "hopper_on": True, "burr_on": True, "locked": False, "backflush_cycles": 0, "busy": False}
    assert dev["last_shot"] == {"key": None, "target_ml": None, "ml": None, "stopped": None, "elapsed_s": None, "verdict": None, "kind": None}
    for cup in ("cup", "glass_cup", "glass"):
        assert {"espresso_ml", "milk_ml", "water_ml", "ice_scoops", "crema", "rosetta", "warm", "clean"} <= set(g["nodes"][cup]["attrs"]), cup
    assert g["nodes"]["cup"]["attrs"]["water_ml"] == 120.0 and g["nodes"]["cup"]["attrs"]["espresso_ml"] == 30.0 and g["nodes"]["cup"]["attrs"]["crema"] is True
    assert g["nodes"]["glass"]["attrs"]["ice_scoops"] == 3 and g["nodes"]["glass"]["attrs"]["water_ml"] == 50.0
    assert g["nodes"]["hopper"]["attrs"]["beans_g"] == 60.0 and g["nodes"]["dosing_cup"]["attrs"]["grounds_g"] == 15.0
    pf = g["nodes"]["portafilter"]["attrs"]
    assert {k: pf[k] for k in ("grounds_g", "tamped_kpa", "distributed", "puck", "clean")} == {"grounds_g": 0.0, "tamped_kpa": 0.0, "distributed": False, "puck": False, "clean": True}
    jug = g["nodes"]["jug"]["attrs"]
    assert {k: jug[k] for k in ("milk_ml", "foam_ml", "milk_temp_c", "swirled", "tapped", "clean")} == {"milk_ml": 0.0, "foam_ml": 0.0, "milk_temp_c": 4.0, "swirled": False, "tapped": False, "clean": True}
    assert g["nodes"]["drip_tray"]["kind"] == "part" and g["nodes"]["drip_tray"]["attrs"]["open"] == 0.0          # tray_ml is the device's
    assert g["nodes"]["water_tank"]["attrs"]["open"] == 0.0 and g["nodes"]["water_tank"]["attrs"]["cartridge"] == "old"
    assert g["nodes"]["display:scale"]["attrs"]["text"] == "0.0"


@needs_scenes
def test_derived_attributes_follow_the_props_and_reach_the_diff():
    s = Session("coffee_machine")
    for c in ("move the hopper lid onto the top deck", "move the hopper onto the scale"):
        assert s.step(c)["status"] == "ok", c
    assert s.graphs[-1]["nodes"]["coffee_machine"]["attrs"]["hopper_on"] is False and s.changes[-1]["nodes"]["coffee_machine"]["hopper_on"] == [True, False]
    s = Session("coffee_machine", initial_state={"device": {"tamped_kpa": 15}, "ledger": {"portafilter": {"contents": {"grounds": 18}}}})
    assert s.step("move the portafilter into the group head")["status"] == "ok"
    assert s.graphs[-1]["nodes"]["coffee_machine"]["attrs"]["locked"] is True and s.changes[-1]["nodes"]["coffee_machine"]["locked"] == [False, True]
    s = Session("coffee_machine")
    for c in ("open the water tank", "move the old filter cartridge onto the scale"):
        assert s.step(c)["status"] == "ok", c
    assert s.graphs[-1]["nodes"]["water_tank"]["attrs"]["cartridge"] is None and s.changes[-1]["nodes"]["water_tank"]["cartridge"] == ["old", None]
    assert s.step("move the new filter cartridge onto the filter seat")["status"] == "ok"
    assert s.graphs[-1]["nodes"]["water_tank"]["attrs"]["cartridge"] == "new"
