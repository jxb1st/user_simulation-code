"""coffee_machine: textures, generated adapter YAML, MuJoCo button models, effect profile and scene anchors (CPU only)."""
from pathlib import Path

import pytest
import yaml

from device_video import coffee_machine as cm

EXP = Path(__file__).resolve().parents[1]
MEASURED = Path("/gpfs/scrubbed/jxb1st/human_device/assets/processed/coffee_machine/coffee_machine.measured.json")


def test_textures_are_written(tmp_path):
    cm.write_textures(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert {"panel_print.png", "gauge_face.png", "ring_grind_size.png", "ring_steam.png", "knob_face.png", "button_ring.png", "textures.json",
            "display_scale_idle.png"} <= names
    with pytest.raises(KeyError):
        cm.dial_ring_image("nope")


@pytest.mark.skipif(not MEASURED.exists(), reason="processed coffee_machine asset not built on this machine")
def test_generated_yaml(tmp_path):
    import mujoco
    from device_video import physics
    out = tmp_path / "coffee_machine.yaml"
    cm.write_yaml(MEASURED, out)
    dev = yaml.safe_load(out.read_text())
    buttons = [n for n, p in dev["parts"].items() if p.get("mechanism_default") == "contact_dynamics"]
    assert sorted(buttons) == sorted(f"btn_{k}" for k in cm.BUTTON_IDS + cm.SCALE_BUTTON_IDS)        # the panel row and the scale's TARE key
    for n in buttons:
        model = mujoco.MjModel.from_xml_string(physics.build_device_mjcf(dev, n))
        assert model.njnt == 1 and dev["parts"][n]["physics"]["max_penetration_m"] < dev["parts"][n]["joint_range_m"][1]
    assert dev["parts"]["gauge_needle"]["effect_profile"]["to"] > 2.0
    assert {dev["parts"][p]["joint_type"] for p in ("steam_wand", "grind_size", "steam_dial", "grind_amount")} == {"hinge"}
    assert {dev["parts"][p]["joint_type"] for p in ("drip_tray", "water_tank")} == {"slide"}
    for a in ("cradle_rest", "group_locked", "cup_place", "jug_place", "wand_grip", "tray_lip", "tank_handle"):
        assert a in dev["anchors"]
    assert dev["anchors"]["steam_dial_grip"]["grip_template"] == "pinch_side"
    committed = yaml.safe_load((EXP / "config" / "devices" / "coffee_machine.yaml").read_text())
    assert committed["parts"].keys() == dev["parts"].keys()


def test_scene_anchor_resolves():
    from device_video import scene as sm
    sc, dev = sm.load("coffee_machine")
    r = sm.resolve_for_blender(sc, dev)
    a = r["device"]["anchors_world"]
    assert "tamp_on_basket" in a and "prop_home.portafilter" in a and "cup_place" in a
    assert abs(a["tamp_on_basket"]["position"][2] - 0.945) < 1e-6
    assert {p["id"] for p in sc["props"]} == {"latte_mug", "takeaway_cup", "portafilter", "tamper", "cup", "jug", "dosing_cup", "glass", "milk_carton", "water_pitcher", "ice_bucket", "scoop", "bean_bag", "knock_box",   # the station (2026-10-18)
                                              "cloth", "cleaning_disc", "tablet_tub", "descaler", "wdt_tool", "filter_cartridge", "filter_cartridge_new", "grinder_brush",
                                              "glass_cup", "sink", "hopper", "hopper_lid", "burr",
                                              "basket_single_1", "basket_single_2", "razor", "dosing_funnel", "filter_holder", "cleaning_tool"}   # coffee_manual_coverage batch 1                                      # plan 2 Task 4: 25 props
    homes = {p["id"]: p for p in r["props"]}
    for pid, anchor in (("hopper", "hopper_seat"), ("burr", "burr_seat"), ("filter_cartridge", "tank_filter_seat"), ("hopper_lid", "hopper_fill"),
                        ("cloth", "top_shelf"), ("cleaning_disc", "deck_end_left")):
        assert homes[pid]["world_pos"] == pytest.approx(a[anchor]["position"]), pid          # a prop entry `at_anchor:` sits at the device anchor
        assert a[f"prop_home.{pid}"]["position"] == pytest.approx(a[anchor]["position"]), pid
    assert homes["sink"]["world_pos"][:2] == pytest.approx([-0.40, 0.32]) and homes["sink"]["grasps_world"] == {}   # 2 cm behind the brief's 0.30 (ruling: the ice bucket fits in front); not graspable
    for name in ("sink_in", "wand_wipe", "counter_wipe"):
        assert name in a


def test_a_prop_at_an_unknown_anchor_fails_loudly():
    from device_video import scene as sm
    sc, dev = sm.load("coffee_machine")
    sc["props"] = [{"id": "hopper", "at_anchor": "no_such_anchor"}]
    with pytest.raises(KeyError, match="no_such_anchor"):
        sm.resolve_for_blender(sc, dev)
    sc["props"] = [{"id": "hopper", "at_anchor": "hopper_seat", "position_xy_m": [0.0, 0.0]}]
    with pytest.raises(ValueError, match="both"):
        sm.resolve_for_blender(sc, dev)


@pytest.mark.skipif(not MEASURED.exists(), reason="processed coffee_machine asset not built on this machine")
def test_station_additions(tmp_path):
    """The station (2026-10-18; plan 2 Task 4): TARE key and scale display, the places, the hopper / lid / burr as props seated on
    device anchors (no hopper_lid part), the old filter cartridge's seat in the tank, the wand's milk film and the panel lights."""
    import json
    out = tmp_path / "coffee_machine.yaml"
    cm.write_yaml(MEASURED, out)
    dev = yaml.safe_load(out.read_text())
    assert "hopper_lid" not in dev["parts"] and "hopper_lid_knob" not in dev["anchors"]
    assert dev["parts"]["btn_tare"]["label"] == "TARE" and dev["parts"]["btn_tare"]["mechanism_default"] == "contact_dynamics"
    assert dev["displays"]["scale"]["material"] == "coffee_scale_display" and dev["displays"]["scale"]["idle"] == "0.0"
    for a in ("hot_water_place", "scale_place", "deck_place", "hopper_fill", "tank_fill", "hopper_seat", "burr_seat", "tank_filter_seat", "top_shelf", "deck_end_left"):
        assert "rotation_wxyz" in dev["anchors"][a] and "grip_template" not in dev["anchors"][a], a
    assert dev["anchors"]["btn_tare_face"]["grip_template"] == "index_point"
    assert dev["anchors"]["scale_place"]["position_m"][0] > 0.25                                   # right of the machine (steam side)
    seat, burr, fill = (dev["anchors"][a]["position_m"] for a in ("hopper_seat", "burr_seat", "hopper_fill"))
    assert dev["anchors"]["hopper_seat"]["twist_rad"] == pytest.approx(0.5)                      # the hopper seats with a twist
    assert dev["anchors"]["hopper_fill"]["on_object"] == "hopper" and seat[:2] == pytest.approx(fill[:2]) and seat[:2] == pytest.approx(burr[:2])
    props = yaml.safe_load((EXP / "config" / "props.yaml").read_text())["props"]
    assert fill[2] - seat[2] == pytest.approx(props["hopper"]["bbox"]["max"][2], abs=1e-4)        # the pour-in point / lid seat is the hopper's rim
    assert burr[2] + props["burr"]["bbox"]["max"][2] < seat[2]                                     # the burr sits under the seated hopper
    tank = dev["anchors"]["tank_filter_seat"]
    assert tank["parent_part"] == "water_tank" and tank["position_m"][2] < dev["anchors"]["tank_fill"]["position_m"][2] - 0.15   # near the tank floor
    assert {"fx_hot_water", "fx_tank_fill", "fx_wand_milk", "fx_led_clean_on", "fx_led_descale_on",
            "fx_tray_fill", "fx_led_power_on", "fx_led_filter_on"} <= set(dev["illustrative_effects"])           # plan 3 Task 1: tray water, POWER / FILTER lights
    assert "fx_hopper_fill" not in dev["illustrative_effects"] and "fx_hopper_fill" not in dev["fills"] and "fx_tank_fill_1" not in dev["illustrative_effects"]
    assert dev["fills"]["fx_tank_fill"] == pytest.approx(0.180, abs=1e-3)
    assert dev["fills"]["fx_tray_fill"] == pytest.approx(0.035, abs=1e-3)                          # the tray basin's inner depth ↔ the 500 mL ledger cap
    assert dev["anchors"]["gauge_face"]["parent_part"] == "body" and dev["anchors"]["gauge_face"]["normal_world"] == [0.0, -1.0, 0.0]   # backflush's subject
    m = json.loads(MEASURED.read_text())
    assert {"fx_wand_milk", "fx_led_clean_on", "fx_led_descale_on", "fx_led_power_on", "fx_led_filter_on", "fx_tray_fill"} <= set(m["fx"])   # the hidden effect meshes the device carries
    assert m["fx"]["fx_tray_fill"].startswith("dev.coffee_machine.drip_tray.") and m["fills"]["fx_tray_fill"] == pytest.approx(0.035, abs=1e-3)   # slides with the tray
    assert m["fx"]["fx_led_power_on"].startswith("dev.coffee_machine.object.") and "dev.coffee_machine.object.led_power" in m["bodies"]   # a dark static LED under the lit cap
    assert "hopper_lid_swing" not in m["joints"] and not [b for b in m["bodies"] if ".hopper_lid." in b or b.endswith("object.hopper")]


def _measured_fill_geoms():
    import json
    return json.loads(MEASURED.read_text()).get("fill_geoms") if MEASURED.exists() else None


@pytest.mark.skipif(_measured_fill_geoms() is None, reason="the coffee_machine asset predates the fill_geoms record (plan 3 Task 1 fix): rebuild it")
def test_the_tray_water_column_sits_in_the_basin_under_the_grid_and_grows_upward():
    """Plan 3 Task 1 review, Important 1: the tray's water column had its bottom origin set after it was parented to the tray pivot
    (whose local +Z is world −Y), so the built column sat 17.5 mm too high and 17.5 mm toward +Y and showed over the grid. The build
    records the column's world box, origin and scale axis: it must fill the basin from its floor (the tray bottom + 10 mm) to under
    the grid's underside, inside the basin walls (8 mm), its origin at its bottom and its local +Z (the level's scale axis) world +Z."""
    import json
    m = json.loads(MEASURED.read_text())
    f = m["fill_geoms"]["fx_tray_fill"]
    tray, grid = m["bodies"]["dev.coffee_machine.drip_tray.tray"], m["bodies"]["dev.coffee_machine.drip_tray.grid"]
    assert f["bbox_min"][2] == pytest.approx(tray["bbox_min"][2] + 0.0105, abs=5e-4)              # 0.5 mm over the basin floor
    assert f["bbox_max"][2] == pytest.approx(f["bbox_min"][2] + m["fills"]["fx_tray_fill"], abs=1e-6)
    assert f["bbox_max"][2] < grid["bbox_min"][2]                                                  # full, still under the grid's underside
    for d in (0, 1):
        assert tray["bbox_min"][d] + 0.008 <= f["bbox_min"][d] and f["bbox_max"][d] <= tray["bbox_max"][d] - 0.008
    assert f["origin"][2] == pytest.approx(f["bbox_min"][2], abs=1e-6)                             # the scale grows it upward from the floor
    assert f["scale_axis_world"] == pytest.approx([0.0, 0.0, 1.0], abs=1e-6)
