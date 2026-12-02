"""Task 4: a parsed sentence becomes a list of UI steps (pure Python, no bpy): warp → menu → op/set, one step per tick."""
import json

import pytest

from swsim import actions, programs
from swsim.paths import EXP_DIR

import ui                       # blender/ui.py is importable outside Blender (tests add blender/ to sys.path)

FIX = EXP_DIR / "tests" / "fixtures"


@pytest.fixture(scope="module")
def fs():
    return actions.load_set()


@pytest.fixture(scope="module")
def g():
    return json.loads((FIX / "graph_blender_donut_materials.json").read_text())


NAMES = {"donut": "Torus.001", "icing": "Torus.002"}


def plan(fs, g, sentence, names=NAMES):
    return ui.plan(actions.parse(fs, sentence), g, names)


def test_every_family_has_a_plan(fs, g):
    missing = []
    for f in fs.families:
        sentence = f.examples["accept"][0][0]
        try:
            steps = plan(fs, g, sentence, {**NAMES, "sprinkle": "Torus.002", "cube": "Torus.001", "torus": "Torus.001", "properties panel": "Torus.001"})
        except KeyError:
            continue                                     # a reference the fixture cannot bind is tested below
        if not steps:
            missing.append(f.id)
        assert all(isinstance(s, ui.UIStep) for s in steps), f.id
        assert 1 <= ui.ticks_of(steps) <= 8, (f.id, ui.ticks_of(steps))
        assert steps[0].kind == "warp", (f.id, steps[0])
    assert not missing


def test_menu_is_followed_by_the_operation(fs, g):
    steps = plan(fs, g, "add a subdivision surface modifier to the donut")
    kinds = [s.kind for s in steps]
    assert "menu" in kinds and kinds.index("menu") < len(kinds) - 1 and kinds[kinds.index("menu") + 1] in ("op", "set")
    assert any(s.kind == "set" and s.name == "props.context" and s.args["value"] == "MODIFIER" for s in steps)
    assert steps[-1].kind == "op" and steps[-1].name == "object.modifier_add" and steps[-1].args == {"type": "SUBSURF", "object": "Torus.001"}


def test_anchors_are_known(fs, g):
    for f in fs.families:
        for sentence, _ in f.examples["accept"]:
            try:
                steps = plan(fs, g, sentence, {**NAMES, "sprinkle": "Torus.002", "cube": "Torus.001", "torus": "Torus.001", "properties panel": "Torus.001"})
            except KeyError:
                continue
            for s in steps:
                if s.kind == "warp":
                    assert ui.anchor_known(s.anchor), (sentence, s.anchor)


def test_object_binding(fs, g):
    assert ui.bind_object("the donut", g, NAMES) == "Torus.001"
    assert ui.bind_object("torus.002", g, NAMES) == "Torus.002"
    assert ui.bind_object("the camera", g, NAMES) == "Camera"
    assert ui.bind_object("the active object", g, NAMES) == g["nodes"]["blender"]["attrs"]["active"]
    with pytest.raises(KeyError) as e:
        ui.bind_object("the sprinkle", g, NAMES)
    assert "Torus.001" in str(e.value) and "donut" in str(e.value)
    with pytest.raises(KeyError):
        ui.bind_object("the torus", g, {})           # Torus.001 and Torus.002: ambiguous


def test_amounts_axes_values_colors():
    assert ui.parse_amount("2 m") == (2.0, "m") and ui.parse_amount("-0.1 m") == (-0.1, "m")
    assert ui.parse_amount("90 degrees") == (90.0, "deg") and ui.parse_amount("1.5") == (1.5, None) and ui.parse_amount("50 %") == (0.5, "%")
    assert ui.axis_index("z") == 2
    assert ui.parse_value("0.05") == 0.05 and ui.parse_value("on") is True and ui.parse_value("48") == 48 and ui.parse_value("frosting") == "frosting"
    assert ui.color_rgb("pink") == pytest.approx((0.9, 0.4, 0.6)) and ui.color_rgb("#ff8000") == pytest.approx((1.0, 0.502, 0.0), abs=1e-3)


def test_move_plan_has_numbers(fs, g):
    steps = plan(fs, g, "move the donut 2 m along z")
    op = steps[-1]
    assert op.kind == "op" and op.name == "transform.translate" and op.args["value"] == [0.0, 0.0, 2.0] and op.args["object"] == "Torus.001"


def test_wait_holds_whole_ticks(fs, g):
    steps = plan(fs, g, "wait 3 seconds")
    assert [s.kind for s in steps] == ["warp", "hold"] and ui.ticks_of(steps) == 1 + 3      # ceil(3 / 1.2) = 3


def test_unknown_family_raises(fs, g):
    p = actions.parse(fs, "undo")
    p.family = "teleport"
    with pytest.raises(KeyError):
        ui.plan(p, g, NAMES)


def test_steps_serialise(fs, g):
    steps = plan(fs, g, "select the icing")
    d = [s.as_dict() for s in steps]
    assert json.loads(json.dumps(d)) == d and ui.UIStep.from_dict(d[0]) == steps[0]
