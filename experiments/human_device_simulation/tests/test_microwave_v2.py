"""microwave_v2: key layout, textures, generated adapter YAML and MuJoCo contact models for every membrane key (CPU only)."""
import json
from pathlib import Path

import pytest
import yaml

from device_video import microwave_v2 as mv

EXP = Path(__file__).resolve().parents[1]
MEASURED = Path("/gpfs/scrubbed/jxb1st/human_device/assets/processed/microwave_v2/microwave_v2.measured.json")


def test_key_grid_is_three_by_six_with_unique_ids():
    ids = [k for k, _, _ in mv.KEY_GRID]
    assert len(ids) == 18 and len(set(ids)) == 18
    assert {k for k, _, _ in mv.BOTTOM_KEYS} == {"stop_eco", "start_30s"}


def test_textures_are_written(tmp_path):
    mv.write_textures(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert {"key_microwave.png", "key_stop_eco.png", "key_start_30s.png", "dial.png", "display_1800.png", "perforation.png", "textures.json"} <= names
    from PIL import Image
    im = Image.open(tmp_path / "key_start_30s.png")
    assert im.mode == "RGBA" and im.getbbox() is not None          # something is drawn


def test_seven_segment_known_glyphs():
    im = mv.seven_segment_image("18:00")
    assert im.getbbox() is not None
    with pytest.raises(KeyError):
        mv.seven_segment_image("X")


@pytest.mark.skipif(not MEASURED.exists(), reason="processed microwave_v2 asset not built on this machine")
def test_generated_yaml_contact_keys_build_mujoco_models(tmp_path):
    import mujoco
    from device_video import physics
    out = tmp_path / "microwave_v2.yaml"
    mv.write_yaml(MEASURED, out)
    dev = yaml.safe_load(out.read_text())
    keys = [n for n, p in dev["parts"].items() if p.get("mechanism_default") == "contact_dynamics"]
    assert len(keys) == 21                                          # 18 presets + stop + start + dial select
    for n in keys:
        xml = physics.build_device_mjcf(dev, n)
        model = mujoco.MjModel.from_xml_string(xml)
        assert model.njnt == 1
        p = dev["parts"][n]
        assert p["physics"]["max_penetration_m"] < p["joint_range_m"][1]
        assert f"{n}_face" in dev["anchors"] or n == "dial_select"
    assert dev["placement"]["bottom_offset_m"] > 0.15
    assert dev["parts"]["door"]["joint_type"] == "hinge" and dev["parts"]["turntable"]["mechanism_default"] == "device_motor"
    committed = yaml.safe_load((EXP / "config" / "devices" / "microwave_v2.yaml").read_text())
    assert committed["parts"].keys() == dev["parts"].keys()          # the committed adapter matches the generator
