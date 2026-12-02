"""The coffee station's props (2026-10-18): the eight new props in props.yaml and the fill / effect meshes the props blend carries."""
import json
from pathlib import Path

import pytest
import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config"
PROPS = yaml.safe_load((CONFIG / "props.yaml").read_text())
PROPS_MEASURED = Path(PROPS["props_measured"])
NEW = ("bean_bag", "dosing_cup", "glass", "ice_bucket", "scoop", "milk_carton", "water_pitcher", "knock_box",
       "cloth", "cleaning_disc", "tablet_tub", "descaler", "wdt_tool", "filter_cartridge", "filter_cartridge_new", "grinder_brush", "glass_cup",
       "hopper", "hopper_lid", "burr")                                                    # plan 2 Task 4: tools, cleaning supplies, the glass cup, the hopper / lid / burr
NOT_GRASPABLE = ("sink",)                                                                  # a place, not a prop the hand picks up


def test_props_yaml_has_the_station_props():
    props = PROPS["props"]
    for pid in NEW:
        assert props[pid]["object"] == f"prop.{pid}" and props[pid]["grasps"] and props[pid]["mass_kg"] > 0, pid
        assert props[pid]["bbox"]["min"][2] == 0.0                                            # origin at the bottom
    assert props["portafilter"]["bbox"]["min"][1] < -0.14                                     # the handle still points to -Y
    for pid in NOT_GRASPABLE:
        assert props[pid]["object"] == f"prop.{pid}" and "grasps" not in props[pid] and props[pid]["bbox"]["min"][2] == 0.0


def test_new_prop_grasps_use_the_brief_grips():
    """Plan 2 Task 4: each new prop's grasp name and grip template (the brief's table) and the new palm_wrap grip."""
    want = {"cloth": ("top", "palm_wrap"), "cleaning_disc": ("rim", "pinch"), "tablet_tub": ("body", "handle_wrap"), "descaler": ("neck", "handle_wrap"),
            "wdt_tool": ("handle", "pinch"), "filter_cartridge": ("top", "pinch"), "filter_cartridge_new": ("top", "pinch"),   # pinch the tab from above (review fix 1: pinch_side from above is degenerate)
            "grinder_brush": ("handle", "bar_grip"), "glass_cup": ("side", "handle_wrap"), "hopper": ("collar", "handle_wrap"),
            "hopper_lid": ("knob", "knob_grip"), "burr": ("ring", "pinch")}
    for pid, (gname, grip) in want.items():
        assert list(PROPS["props"][pid]["grasps"]) == [gname] and PROPS["props"][pid]["grasps"][gname]["grip_template"] == grip, pid
    grips = yaml.safe_load((CONFIG / "grips.yaml").read_text())["grips"]
    assert grips["palm_wrap"] == {"curl": {"thumb": 0.4, "index": 0.5, "middle": 0.5, "ring": 0.5, "pinky": 0.5}, "thumb_abduction_rad": 0.5,
                                  "contact_point": "palm", "orientation": {"forward": "-normal", "palm": "down"}}


@pytest.mark.skipif(not PROPS_MEASURED.exists(), reason="props blend not built on this machine")
def test_props_blend_lists_single_fill_meshes():
    """Continuous fills (2026-10-19): one scalable fill mesh per container, its height recorded, no stacked _k levels."""
    import re
    m = json.loads(PROPS_MEASURED.read_text())
    fx = set(m["fx_objects"])
    assert {"fx_jug_fill", "fx_cup_fill", "fx_glass_fill", "fx_water_pitcher_fill", "fx_cup_crema", "fx_glass_icecube3", "fx_jug_foam", "fx_portafilter_puck",
            "fx_dosing_cup_grounds", "fx_knock_box_puck", "fx_milk_carton_pour", "fx_bean_bag_pour", "fx_scoop_ice"} <= fx
    assert not [x for x in fx if re.fullmatch(r"fx_\w+_fill_\d+", x) and "ice_bucket" not in x]      # the ice bucket keeps its one "full of ice" mesh
    assert m["fills"]["fx_jug_fill"] == pytest.approx(0.084, abs=1e-3) and m["fills"]["fx_cup_fill"] == pytest.approx(0.050, abs=1e-3)
    for pid in NEW + NOT_GRASPABLE:
        assert pid in m and "bbox_min" in m[pid]
    assert {"fx_glass_cup_fill", "fx_glass_cup_crema", "fx_glass_cup_milk", "fx_glass_cup_rosetta", "fx_sink_water", "fx_hopper_fill", "fx_burr_grounds",
            "fx_portafilter_grounds", "fx_descaler_pour"} <= fx                                     # plan 2 Task 4
    assert m["fills"]["fx_portafilter_grounds"] == pytest.approx(0.022, abs=1e-4)                # 22 g ↔ the full heap (the grind / tamp levels scale it)
    assert m["fills"]["fx_dosing_cup_grounds"] == pytest.approx(0.030, abs=1e-4)                 # plan 3 Task 1: a scalable column, 25 g (the ledger cap) ↔ 30 mm
    assert m["fills"]["fx_hopper_fill"] > 0.05 and m["fills"]["fx_glass_cup_fill"] > 0.05     # the hopper's bean column moved from the device to the prop
