"""Task 3: the scene graph Blender writes (blender/state.py) and the sub-goals evaluated on it (swsim/graph.py)."""
import json
import subprocess
from pathlib import Path

import pytest

from swsim import graph, programs
from swsim.paths import BLENDER_SCRIPTS, EXP_DIR

FIX = EXP_DIR / "tests" / "fixtures"
IDS = programs.list_programs()


def fixture_graph(pid):
    p = FIX / f"graph_{pid}.json"
    if not p.exists():
        pytest.skip(f"fixture {p.name} not generated")
    return json.loads(p.read_text())


@pytest.mark.parametrize("pid", IDS)
def test_fixture_graph_shape(pid):
    g = fixture_graph(pid)
    assert set(g) == {"t", "nodes", "edges"} and g["edges"] == []
    assert g["nodes"]["blender"]["kind"] == "device"
    dev = g["nodes"]["blender"]["attrs"]
    for k in ("workspace", "shading", "mode", "frame", "frame_end", "active", "selected", "n_objects", "n_materials", "sculpt_strokes", "playing"):
        assert k in dev, k
    objs = {k: v for k, v in g["nodes"].items() if v["kind"] == "object"}
    assert "Camera" in objs and objs["Camera"]["attrs"]["type"] == "CAMERA"
    for o in objs.values():
        for k in ("type", "verts", "location", "scale", "smooth", "modifiers", "n_modifiers", "materials", "n_materials", "material",
                  "base_color", "n_keyframes", "keyframe_z_drop", "has_geometry_nodes", "nodes", "instances"):
            assert k in o["attrs"], k


def test_materials_fixture_has_the_prepared_donut():
    g = fixture_graph("blender_donut_materials")
    donut, icing = g["nodes"]["Torus.001"]["attrs"], g["nodes"]["Torus.002"]["attrs"]
    assert donut["verts"] == 768 and icing["verts"] == 1263
    assert "solidify" in icing["modifiers"] and icing["modifiers"]["solidify"]["thickness"] > 0
    assert donut["n_materials"] == 0 and donut["material"] is None


def test_sprinkles_fixture_has_the_action_and_materials():
    g = fixture_graph("blender_donut_sprinkles")
    icing = g["nodes"]["Torus.002"]["attrs"]
    assert icing["n_keyframes"] >= 2 and icing["keyframe_z_drop"] > 1.0
    assert icing["material"] == "frosting" and g["nodes"]["material:frosting"]["kind"] == "material"


@pytest.mark.parametrize("pid", IDS)
def test_subgoals_validate_and_evaluate_on_the_initial_graph(pid):
    prog = programs.load_program(pid)
    sgs = graph.load_subgoals(prog)
    assert [s.id for s in sgs] == [s["id"] for s in prog.subgoals_raw]
    rec = graph.evaluate(sgs, [fixture_graph(pid)], t_ref_s=0.0)
    assert rec["n_subgoals"] == len(sgs) and rec["success"] is False
    assert all("last_true" in r for r in rec["subgoals"])


def test_unknown_attribute_is_an_error():
    prog = programs.load_program("blender_donut_materials")
    prog.subgoals_raw = [{"id": "x", "words": "x", "all": [{"node": "Torus.001", "attr": "colour", "is": 1}]}]
    with pytest.raises(graph.SubgoalError):
        graph.load_subgoals(prog)


def test_names_resolve_roles():
    prog = programs.load_program("blender_donut_materials")
    prog.subgoals_raw = [{"id": "x", "words": "x", "all": [{"node": "donut", "attr": "verts", "min": 1}]}]
    assert graph.load_subgoals(prog)[0].atoms[0].node == "Torus.001"


def _g(t, **objs):
    nodes = {"blender": {"kind": "device", "attrs": {"workspace": "Layout"}}}
    for k, v in objs.items():
        nodes[k] = {"kind": "object", "attrs": v}
    return {"t": t, "nodes": nodes, "edges": []}


def test_evaluate_records_last_true_and_a_missing_node_is_false():
    prog = programs.load_program("blender_donut_materials")
    prog.subgoals_raw = [{"id": "big", "words": "big", "all": [{"node": "icing", "attr": "verts", "min": 100}]},
                         {"id": "once", "words": "once", "when": "once", "all": [{"node": "icing", "attr": "verts", "min": 100}]}]
    sgs = graph.load_subgoals(prog)
    gs = [_g(0.0), _g(1.2, **{"Torus.002": {"verts": 500}}), _g(2.4, **{"Torus.002": {"verts": 500}}), _g(3.6, **{"Torus.002": {"verts": 5}})]
    rec = graph.evaluate(sgs, gs, t_ref_s=3.6)
    end, once = rec["subgoals"]
    assert end["first_true"]["command"] == 1 and end["last_true"]["command"] == 2 and end["true_at_end"] is False and end["satisfied"] is False
    assert once["satisfied"] is True and once["first_true"]["t_s"] == 1.2
    assert rec["t_ref_s"] == 3.6


def test_state_text_is_one_line():
    g = fixture_graph("blender_donut_materials")
    line = graph.state_text(g)
    assert "\n" not in line and "Torus.001" in line and "768" in line


def test_regenerate_one_fixture_matches(needs_blender):
    prog = programs.load_program("blender_donut_materials")
    out = EXP_DIR / "tests" / "fixtures" / "_regen.json"
    cmd = ["nice", "-n", "10", "taskset", "-c", "2-3", str(needs_blender), "-b", str(prog.initial_file), "--python", str(BLENDER_SCRIPTS / "state.py"), "--", "--out", str(out)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=180, env={"OPENBLAS_NUM_THREADS": "2", "PATH": "/usr/bin:/bin", "HOME": str(Path.home())})
    g = json.loads(out.read_text()); out.unlink()
    assert set(g["nodes"]) == set(fixture_graph("blender_donut_materials")["nodes"])
