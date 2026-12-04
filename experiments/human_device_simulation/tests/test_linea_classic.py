"""The Linea Classic S station (allen_espresso_room, 2026-12-03): textures and the generated adapter, the family table and procedures,
and the logic through Session.step on the espresso_room scene — the BREW toggle, the HOT WATER toggle, the steam knob, the main switch,
the keypad (heating, OFF, the barista menu), the backflush with the blind filter and powder, soaking in the tub, the drain grill."""
from pathlib import Path

import pytest
import yaml

from device_video import linea_classic as lc
from device_video.semantic import family_set as FS
from device_video.semantic.session import Session

EXP = Path(__file__).resolve().parents[1]
MEASURED = Path("/gpfs/scrubbed/jxb1st/human_device/assets/processed/linea_classic/linea_classic.measured.json")
SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "espresso_room" / "scene.json").exists(), reason="espresso_room scene not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


def test_textures_are_written(tmp_path):
    lc.write_textures(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert {"band_print.png", "keypad_print.png", "gauge_face.png", "ring_steam.png", "ring_main.png", "knob_face.png", "knob_plain.png", "button_ring.png",
            "display_idle.png", "textures.json"} <= names
    with pytest.raises(KeyError):
        lc.ring_image("nope")


@pytest.mark.skipif(not MEASURED.exists(), reason="processed linea_classic asset not built on this machine")
def test_generated_yaml(tmp_path):
    import mujoco
    from device_video import physics
    out = tmp_path / "linea_classic.yaml"
    lc.write_yaml(MEASURED, out)
    dev = yaml.safe_load(out.read_text())
    buttons = [n for n, p in dev["parts"].items() if p.get("mechanism_default") == "contact_dynamics"]
    assert sorted(buttons) == sorted(f"btn_{k}" for k in lc.BUTTON_IDS)
    for n in buttons:
        model = mujoco.MjModel.from_xml_string(physics.build_device_mjcf(dev, n))
        assert model.njnt == 1
    assert {dev["parts"][p]["joint_type"] for p in ("steam_knob", "main_switch", "grind_size", "steam_wand", "gauge_needle")} == {"hinge"}
    assert {dev["parts"][p]["joint_type"] for p in ("drip_tray", "drain_grill")} == {"slide"}
    assert dev["parts"]["main_switch"]["joint_range_rad"][0] < -1.2 and dev["parts"]["main_switch"]["joint_range_rad"][1] == 0.0   # rest = "1"
    assert dev["parts"]["drain_grill"]["joint_axis_world"] == [0.0, 0.0, 1.0]
    for a in ("cradle_rest", "group_locked", "cup_place", "hot_water_place", "jug_place", "wand_grip", "tray_lip", "grill_handle", "hopper_seat", "burr_seat",
              "hopper_fill", "top_shelf", "deck_place", "deck_end_left", "drain_well", "display_face", "gauge_face", "steam_knob_grip", "main_switch_grip", "grind_size_grip"):
        assert a in dev["anchors"], a
    assert dev["anchors"]["grill_handle"]["handle_axis_world"] == [0.0, 0.0, 1.0] and dev["anchors"]["grill_handle"]["grip_template"] == "knob_grip"
    for a, part in (("grind_size_grip", "grind_size"), ("steam_knob_grip", "steam_knob"), ("main_switch_grip", "main_switch")):
        assert dev["anchors"][a]["parent_part"] == part, a                                  # bake 560713: the collar's tab moves with the joint
    assert dev["displays"]["display"]["material"] == "linea_display" and dev["displays"]["display"]["default"] is True
    assert {"fx_brew", "fx_hot_water", "fx_steam", "fx_grind", "fx_led_brew_on", "fx_gauge_boiler_up", "fx_tray_fill", "fx_wand_milk", "fx_wand_tip"} <= set(dev["illustrative_effects"])
    assert dev["bbox"]["min"][0] > -0.26 and dev["bbox"]["max"][0] < 0.26                 # the station's bbox is the machine body (the grinder stays out)
    assert dev["anchors"]["cradle_rest"]["position_m"][0] > 0.3                             # … but the grinder's fork is right of it
    group, cup = dev["anchors"]["group_locked"]["position_m"], dev["anchors"]["cup_place"]["position_m"]
    assert group[2] + 0.045 - cup[2] == pytest.approx(0.118, abs=2e-3)                      # tall-cup clearance: 11.5 cm over the alcove floor, the grill 3 mm lower
    committed = yaml.safe_load((EXP / "config" / "devices" / "linea_classic.yaml").read_text())
    assert committed["parts"].keys() == dev["parts"].keys()


def test_display_texts_render_as_seven_segments():
    """Bake 560713: 'OFF' had no glyph for 'O'. Every text the logic can show renders."""
    from device_video.display import seven_segment_image
    for text in ("OFF", "93.5", "PrG", "Cb", "tC", "AP", "End", "on", "oFF", "20.0", ""):
        seven_segment_image(text, size=(600, 260))


def test_family_table_and_procedures_parse():
    from device_video.semantic.procedures import load_procedures
    fs = FS.load_set("linea_classic")
    assert fs is not None
    ids = {f.id for f in fs.families}
    assert {"press", "turn", "move", "pour", "grind", "tamp", "knock", "wipe", "wash", "soak", "press_together", "serve", "wait", "read"} <= ids
    assert "trim" not in ids and "date_dial" not in ids
    for entry in list(fs.families) + list(fs.aliases):
        for text, args in entry.examples["accept"]:
            req = FS.parse_with(fs, text)
            assert req is not None and (req.family == entry.id or getattr(req, "alias", None) == entry.id), (entry.id, text, req)
    procs = load_procedures("linea_classic")
    assert {"pull_shot", "hot_water", "steam_until", "backflush_run", "blind_filter_in", "switch_on", "empty_tray"} <= set(procs)


@needs_scenes
def test_brew_switch_toggles_the_pump_and_the_display_reads():
    s = Session("espresso_room")
    assert "93.5" in _ok(s.step("read the display"))["message"]
    assert "1.3 bar" in _ok(s.step("check the pressure gauge"))["message"]
    _ok(s.step("press the BREW switch"))
    assert s.logic.shot and not s.logic.shot["done"] and s.logic.shot["kind"] == "water"
    _ok(s.step("wait 2 seconds"))
    fb = _ok(s.step("press the BREW switch"))
    assert s.logic.shot["done"] and "stopped" in fb["message"] and s.logic.ledger.amount("drip_tray", "water") == pytest.approx(30.0)
    _rejected(s.step("stop the shot"), "no shot")
    s.logic.ledger.add("drip_tray", "water", 300.0)
    assert s.logic.state_fx_for("drip_tray") == set()                     # bake 560713: no Empty Me! float on the Linea's tray


@needs_scenes
def test_hot_water_key_and_steam_knob():
    s = Session("espresso_room", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}}}})
    _ok(s.step("move the cup under the hot water wand")); _ok(s.step("press the HOT WATER key"))
    assert s.logic.steam_position() == "hot water"
    _ok(s.step("wait 4 seconds")); _ok(s.step("press the HOT WATER key"))
    assert s.logic.steam_position() == "off" and s.logic.ledger.amount("cup", "hot_water") == pytest.approx(60.0) and "cup" in s.logic.warm
    _ok(s.step("swing out the steam wand")); _ok(s.step("move the jug under the steam wand"))
    _ok(s.step("turn the steam knob to open"))
    assert s.logic.steam_position() == "steam" and s.logic.joints["steam_knob"] == pytest.approx(1.57)
    _ok(s.step("wait until the milk is velvety")); _ok(s.step("turn the steam knob to closed"))
    assert s.logic.steam_position() == "off" and s.logic.ledger.flag("jug", "foamed") and s.logic.wand_dirty
    _ok(s.step("move the jug beside the machine")); _ok(s.step("swing in the steam wand"))
    assert "the milk film is gone" in _ok(s.step("wipe the steam wand with the cloth"))["message"] and not s.logic.wand_dirty


@needs_scenes
def test_main_switch_keypad_and_menu():
    s = Session("espresso_room", initial_state={"device": {"main_on": False}})
    assert "blank" in _ok(s.step("read the display"))["message"]
    _ok(s.step("turn the main switch to 1"))
    assert s.logic.main_on and not s.logic.power and "OFF" in _ok(s.step("read the display"))["message"]
    _ok(s.step("press the BREW switch"))                                  # the press lands, nothing runs
    assert s.logic.shot is None
    _ok(s.step("press the T2 key"))
    assert s.logic.power and 20.0 < s.logic.heating_left_s <= 25.0                        # the press's own seconds already count (advance)
    _ok(s.step("wait until the machine is ready"))
    assert s.logic.ready and "fx_led_brew_on" in s.logic.state_fx_for("device")
    _ok(s.step("hold the T3 key for 3 seconds"))
    assert s.logic.display_text() == "PrG"
    _ok(s.step("press the T2 key")); _ok(s.step("press the T3 key"))
    assert s.logic.display_text() == "on"
    _ok(s.step("press the T1 key"))
    assert s.logic.display_text() == "oFF" and not s.logic.coffee_boiler
    _ok(s.step("press the T2 key")); _ok(s.step("press the T3 key")); _ok(s.step("press the T2 key")); _ok(s.step("press the T3 key"))
    assert s.logic.display_text() == "93.5"
    _ok(s.step("press the T2 key twice")); _ok(s.step("press the T3 key"))
    assert s.logic.coffee_c == pytest.approx(94.5) and s.logic.display_text() == "tC"
    _ok(s.step("press the T2 key twice")); _ok(s.step("press the T3 key"))
    assert s.logic.menu is None and s.logic.display_text() == "94.5"
    fb = _ok(s.step("press the T3 and T2 keys together"))
    assert "OFF" in fb["message"] and not s.logic.power and s.logic.display_text() == "OFF"
    _ok(s.step("turn the main switch to 0"))
    assert not s.logic.main_on and s.logic.display_text() == ""


@needs_scenes
def test_backflush_with_the_blind_filter_and_powder():
    s = Session("espresso_room", initial_state={"device": {"group_dirty": True}})
    _ok(s.step("move the 2 cup basket on the top deck")); _ok(s.step("move the blind filter into the basket holder"))
    assert s.logic.basket() == "blind_filter"
    _ok(s.step("pour 3 g of detergent from the detergent into the portafilter"))
    assert "fx_blind_filter_powder" in s.logic.state_fx_for("portafilter")
    _ok(s.step("lock the portafilter into the group head"))
    for k in range(3):
        _ok(s.step("press the BREW switch")); _ok(s.step("wait 15 seconds")); fb = _ok(s.step("press the BREW switch"))
        assert s.logic.shot["kind"] == "blind"
    assert "clear" in fb["message"] and not s.logic.group_dirty and s.logic.ledger.amount("portafilter", "detergent") == 0
    _ok(s.step("unlock the portafilter")); _ok(s.step("move the blind filter back where it was")); _ok(s.step("move the 2 cup basket into the basket holder"))
    assert s.logic.basket() == "basket_single_2"


@needs_scenes
def test_soak_in_the_tub_and_the_drain_grill():
    s = Session("espresso_room", initial_state={"ledger": {"drip_tray": {"contents": {"water": 150.0}}}})
    _rejected(s.step("soak the blind filter in the soak tub for 30 minutes"), "300 mL")
    _ok(s.step("move the soak tub under the hot water wand")); _ok(s.step("press the HOT WATER key")); _ok(s.step("wait 20 seconds")); _ok(s.step("press the HOT WATER key"))
    _ok(s.step("move the soak tub back where it was")); _ok(s.step("pour 10 g of detergent from the detergent into the soak tub"))
    _ok(s.step("soak the blind filter in the soak tub for 30 minutes"))
    assert s.logic.soaking["blind_filter"]["in"] == "soak_tub" and s.state.obj_at["blind_filter"] == "soak_tub_in"
    _ok(s.step("wait 30 minutes")); fb = _ok(s.step("move the blind filter back where it was"))
    assert "clean" in fb["message"] and "blind_filter" in s.logic.washed
    _rejected(s.step("wash the drain grill"), "lift")
    _ok(s.step("open the drain grill")); _ok(s.step("wash the drain grill"))
    _rejected(s.step("wipe the drain well"), "slide the drip tray out")
    _ok(s.step("slide out the drip tray")); _rejected(s.step("wash the drip tray"), "empty")
    _ok(s.step("pour everything from the drip tray into the sink")); _ok(s.step("wash the drip tray")); _ok(s.step("wipe the drain well"))
    assert {"drip_tray", "drain_grill", "drain_well"} <= s.logic.wiped
    _ok(s.step("slide in the drip tray")); _ok(s.step("close the drain grill"))
