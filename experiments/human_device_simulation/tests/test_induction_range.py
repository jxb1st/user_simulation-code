"""induction_range v2: textures, generated adapter YAML (knobs, membrane keys, rack, displays), MuJoCo key models, floor placement (CPU only)."""
from pathlib import Path

import pytest
import yaml

from device_video import induction_range as ir

CONFIG = Path(__file__).resolve().parents[1] / "config"

EXP = Path(__file__).resolve().parents[1]
MEASURED = Path("/gpfs/scrubbed/jxb1st/human_device/assets/processed/induction_range/induction_range.measured.json")


def test_textures(tmp_path):
    ir.write_textures(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert {"panel_print.png", "cooktop_print.png", "key_bake.png", "key_off.png", "oven_1200.png", "zone_off.png", "textures.json"} <= names
    assert len(ir.KEYS) == 12 and len({k for k, _, _, _ in ir.KEYS}) == 12 and len(ir.KNOBS) == 4
    from PIL import Image
    assert Image.open(tmp_path / "zone_off.png").getbbox() is None        # idle zone display: dark


@pytest.mark.skipif(not MEASURED.exists(), reason="processed induction_range asset not built on this machine")
def test_generated_yaml_parts_and_contact_keys(tmp_path):
    import mujoco
    from device_video import physics
    out = tmp_path / "induction_range.yaml"
    ir.write_yaml(MEASURED, out)
    dev = yaml.safe_load(out.read_text())
    assert {"body", "oven_door", "drawer", "rack", "knob_fl", "knob_rl", "knob_fr", "knob_rr"} <= set(dev["parts"])
    keys = [n for n, p in dev["parts"].items() if p.get("mechanism_default") == "contact_dynamics"]
    assert len(keys) == 12
    for n in keys:
        model = mujoco.MjModel.from_xml_string(physics.build_device_mjcf(dev, n))
        assert model.njnt == 1
        assert dev["parts"][n]["physics"]["max_penetration_m"] < dev["parts"][n]["joint_range_m"][1]
        assert f"{n}_face" in dev["anchors"] and dev["anchors"][f"{n}_face"]["grip_template"] == "index_point"
    for z in ("fl", "rl", "fr", "rr"):
        k = dev["parts"][f"knob_{z}"]
        assert k["joint_type"] == "hinge" and k["joint_axis_world"] == [0.0, 1.0, 0.0] and k["mechanism_default"] == "assisted_grasp"
        assert dev["anchors"][f"knob_{z}_grip"]["parent_part"] == f"knob_{z}" and dev["anchors"][f"knob_{z}_grip"]["normal_world"] == [0.0, -1.0, 0.0]
        assert dev["displays"][f"zone_{z}"]["material"] == f"induction_range_display_zone_{z}"
    assert dev["parts"]["rack"]["joint_type"] == "slide" and dev["parts"]["rack"]["joint_axis_world"] == [0.0, -1.0, 0.0]
    assert dev["displays"]["oven"]["default"] and dev["displays"]["oven"]["idle"] == "12:00"
    assert not any(a.get("touch") for a in dev["anchors"].values())      # no capacitive touch keys any more
    assert dev["placement"]["stands_on_floor"] and 0.45 < dev["placement"]["bottom_offset_m"] < 0.50
    committed = yaml.safe_load((EXP / "config" / "devices" / "induction_range.yaml").read_text())
    assert committed["parts"].keys() == dev["parts"].keys() and committed["anchors"].keys() == dev["anchors"].keys()


def test_floor_placement_and_knob_tasks():
    from device_video import scene as sm
    from device_video.motion import load_sequence
    sc, dev = sm.load("induction_range")
    pos, _ = sm.device_world_transform(sc, dev)
    assert abs(pos[2] - dev["placement"]["bottom_offset_m"]) < 1e-9          # on the floor, not on the counter
    r = sm.resolve_for_blender(sc, dev)
    assert "zone_fl" in r["device"]["anchors_world"] and r["device"]["anchors_world"]["key_bake_face"]["position"][2] > 1.0
    assert r["device"]["pivots_world"]["knob_fl"]["joint_type"] == "hinge"
    from device_video.semantic.program import expand_program, load_program
    seq = expand_program(load_program(CONFIG / "programs" / "range_boil.yaml"))[0]        # the task is a program of sentences; the expansion is the step list
    turns = [s for s in seq["steps"] if s["action"] == "rotate"]
    assert turns and all(s["part"] == "knob_fl" and s["mechanism"] == "assisted_grasp" and "zone_fl" in s["display"] for s in turns)
    seq = expand_program(load_program(CONFIG / "programs" / "range_bake.yaml"))[0]
    presses = [s for s in seq["steps"] if s["action"] == "press"]
    assert presses and all(s["mechanism"] == "contact_dynamics" and s["device_part"].startswith("key_") for s in presses)
