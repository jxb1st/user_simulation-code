"""The 17 primitives through Session.step (minimal-actions plan Task 5): one accept and one refuse per primitive, the steps each
expands into and the state it leaves; the macro families are gone."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
GROUNDS = {"ledger": {"portafilter": {"contents": {"grounds": 18.0}}}}
MILK = {"ledger": {"jug": {"contents": {"milk": 150.0}}}}
PUCK = {"ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"puck": True}}}}


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(s, fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    assert not s.results[-1].steps
    return fb


def _steps(s):
    ids = set(s.results[-1].steps)
    return [st for st in s.ex.steps if st["id"] in ids]


def _acts(s):
    return [st["action"] for st in _steps(s)]


# ---- look_at, read, wait
@needs_scenes
def test_look_at_accepts_a_listed_thing_and_refuses_an_unknown_one():
    s = Session("coffee_machine")
    _ok(s.step("look at the scale")); assert _acts(s) == ["look_at", "idle"]
    _rejected(s, s.step("look at the moon"))


@needs_scenes
def test_read_says_the_reading_and_refuses_what_has_none():
    s = Session("coffee_machine")
    fb = _ok(s.step("read the scale")); assert "0.0 g" in fb["message"] and _acts(s) == ["look_at", "idle"]
    assert "60 g of beans" in _ok(s.step("check the hopper"))["message"] and s.results[-1].grounded["target"]["entity"] == "hopper"
    assert "read the scale" and s.results[0].grounded == {}                              # the scale is a display, not an entity
    _rejected(s, s.step("read the tamper"))


@needs_scenes
def test_wait_runs_time_and_wait_until_refuses_what_nothing_can_bring_about():
    s = Session("coffee_machine")
    assert _ok(s.step("wait 2 seconds"))["elapsed_s"] >= 2.0
    assert "already" in _ok(s.step("wait until the shot stops"))["message"]
    _rejected(s, s.step("wait until the scale reads 18 g"), "nothing")


# ---- press, turn, open, close
@needs_scenes
def test_press_accepts_a_key_and_refuses_a_missing_one():
    s = Session("coffee_machine")
    _ok(s.step("press the TARE key")); assert "press" in _acts(s)
    _rejected(s, s.step("press the moon key"))


@needs_scenes
def test_turn_sets_a_dial_and_refuses_a_setting_outside_its_domain():
    s = Session("coffee_machine")
    _ok(s.step("turn the steam dial to hot water")); assert s.logic.steam_position() == "hot water"
    _rejected(s, s.step("turn the grind amount dial to 40 g"))


@needs_scenes
def test_open_and_close_slide_the_tank_and_refuse_a_part_already_there():
    s = Session("coffee_machine")
    _ok(s.step("slide out the water tank")); assert s.logic.parts_open["water_tank"] == pytest.approx(1.0)
    _ok(s.step("slide in the water tank")); assert s.logic.parts_open["water_tank"] == pytest.approx(0.0)
    _rejected(s, s.step("close the drip tray"), "already")


# ---- move
@needs_scenes
def test_move_carries_a_prop_and_refuses_what_the_device_blocks():
    s = Session("coffee_machine")
    _ok(s.step("move the glass cup under the group head")); assert s.logic.at["glass_cup"] == "cup_place"
    _rejected(s, s.step("move the burr on the scale"), "hopper")


@needs_scenes
def test_move_twists_come_from_the_anchor_table():
    s = Session("coffee_machine")
    _ok(s.step("move the hopper lid on the top deck")); _ok(s.step("move the hopper on the scale"))
    assert _steps(s)[-1]["twist_rad"] == pytest.approx(-0.5) and not s.logic.hopper_on()
    _ok(s.step("move the hopper back where it was")); assert _steps(s)[-1]["twist_rad"] == pytest.approx(0.5) and s.logic.hopper_on()
    _ok(s.step("slide out the water tank")); _ok(s.step("move the old filter cartridge in the sink"))
    assert _steps(s)[-1]["twist_rad"] == pytest.approx(-0.5)
    _ok(s.step("move the new filter cartridge in the filter seat"))
    assert _steps(s)[-1]["twist_rad"] == pytest.approx(0.5) and s.logic.cartridge() == "new" and s.logic.filter_age == 0


# ---- pour, add
@needs_scenes
def test_pour_moves_an_amount_everything_and_refuses_an_empty_source():
    s = Session("coffee_machine")
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug")); assert s.logic.ledger.amount("jug", "milk") == pytest.approx(150.0)
    _ok(s.step("pour everything from the jug into the sink")); assert s.logic.ledger.amount("jug") == 0 and s.logic.ledger.amount("sink", "milk") == pytest.approx(150.0)
    _rejected(s, s.step("pour everything from the jug into the sink"), "empty")


@needs_scenes
def test_pour_everything_from_the_slid_out_tray_into_the_sink_and_refuse_it_slid_in():
    s = Session("coffee_machine", initial_state={"ledger": {"drip_tray": {"contents": {"water": 400.0}}}})
    _rejected(s, s.step("pour everything from the drip tray into the sink"), "slide")
    _ok(s.step("slide out the drip tray")); fb = _ok(s.step("pour everything from the drip tray into the sink"))
    assert s.logic.tray_ml() == 0 and _acts(s)[-1] == "idle" and _steps(s)[-1]["duration_s"] == pytest.approx(2.0)
    _ok(s.step("slide in the drip tray"))


@needs_scenes
def test_pour_up_to_a_level_fills_the_difference_and_refuses_when_already_there():
    s = Session("coffee_machine", initial_state={"ledger": {"water_tank": {"contents": {"water": 500.0}}}})
    _ok(s.step("slide out the water tank")); _ok(s.step("pour up to 1000 mL of water from the water pitcher into the water tank"))
    assert s.logic.tank_ml() == pytest.approx(1000.0) and s.results[-1].normalized["moved"] == pytest.approx(500.0)
    _rejected(s, s.step("pour up to 1000 mL of water from the water pitcher into the water tank"), "already holds")


@needs_scenes
def test_pour_into_the_tank_needs_it_slid_out():
    s = Session("coffee_machine")
    _rejected(s, s.step("pour 100 mL of water from the water pitcher into the water tank"), "slide")


@needs_scenes
def test_pour_slowly_from_the_jug_makes_a_rosetta_on_a_crema_shot():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}, "flags": {"foamed": True}}, "glass_cup": {"contents": {"espresso": 60.0}, "flags": {"crema": True}}},
                                                 "device": {"foam_ml": 80.0}})
    _ok(s.step("pour 120 mL of milk from the jug into the glass cup slowly"))
    step = [st for st in _steps(s) if st["action"] == "pour"][0]
    assert step["tilt_deg"] == 45 and step["pour_s"] == pytest.approx(6.0) and "glass_cup" in s.logic.rosetta and s.results[-1].normalized["rosetta"] is True


@needs_scenes
def test_pour_a_tablet_from_the_tub_counts_one():
    s = Session("coffee_machine")
    _ok(s.step("pour 1 tablet from the tablet tub into the portafilter")); assert s.logic.ledger.amount("portafilter", "tablet") == 1.0


@needs_scenes
def test_add_scoops_ice_and_refuses_scoops_of_milk():
    s = Session("coffee_machine")
    _ok(s.step("move the glass on the top deck")); _ok(s.step("add 3 scoops of ice into the glass")); assert s.logic.ice_scoops("glass") == 3
    _rejected(s, s.step("add 2 scoops of milk into the glass"))


# ---- grind
@needs_scenes
def test_grind_without_an_amount_arms_the_dial_dose():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter in the grinder cradle")); fb = _ok(s.step("grind"))
    assert s.logic.grinding and s.logic.ledger.amount("portafilter", "grounds") == 0 and "18 g" in fb["message"]
    fb = _ok(s.step("wait until the grinder stops"))
    assert s.results[-1].normalized["duration_s"] == pytest.approx(9.0) and s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0)


@needs_scenes
def test_grind_with_an_amount_is_a_hold():
    s = Session("coffee_machine")
    _ok(s.step("move the dosing cup in the grinder cradle")); fb = _ok(s.step("grind 14 g"))
    assert s.logic.ledger.amount("dosing_cup", "grounds") == pytest.approx(14.0) and fb["elapsed_s"] >= 7.0 and not s.logic.grinding


@needs_scenes
def test_a_basket_set_in_the_cradle_does_not_grind():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter in the grinder cradle")); _ok(s.step("wait 5 seconds"))
    assert s.logic.ledger.amount("portafilter", "grounds") == 0 and not s.logic.grinding


@needs_scenes
def test_grind_refuses_an_empty_cradle_and_a_lid_off():
    s = Session("coffee_machine")
    _rejected(s, s.step("grind"), "cradle")
    _ok(s.step("move the hopper lid on the top deck")); _ok(s.step("move the portafilter in the grinder cradle"))
    _rejected(s, s.step("grind"), "hopper lid")


# ---- distribute, tamp
@needs_scenes
def test_distribute_stirs_the_grounds_and_refuses_a_basket_away_from_home():
    s = Session("coffee_machine", initial_state=GROUNDS)
    _ok(s.step("stir the grounds with the WDT tool"))
    st = [x for x in _steps(s) if x["action"] == "use_tool"][0]
    assert st["prop"] == "wdt_tool" and st["motion"] == "stir" and st["params"]["turns"] == 3 and s.logic.distributed
    s2 = Session("coffee_machine", initial_state=GROUNDS); _ok(s2.step("move the portafilter in the grinder cradle"))
    _rejected(s2, s2.step("distribute the grounds"), "portafilter")


@needs_scenes
def test_tamp_presses_the_puck_and_refuses_an_empty_basket():
    s = Session("coffee_machine", initial_state=GROUNDS)
    _ok(s.step("tamp the grounds firmly"))
    st = [x for x in _steps(s) if x["action"] == "use_tool"][0]
    assert st["prop"] == "tamper" and st["motion"] == "press_down" and s.results[-1].normalized["kpa"] == 15.0 and s.logic.tamped_kpa == 15.0
    s2 = Session("coffee_machine"); _rejected(s2, s2.step("tamp the grounds lightly"), "empty")


# ---- knock, swirl, tap
@needs_scenes
def test_knock_drops_the_puck_into_the_knock_box_and_refuses_the_portafilter_elsewhere():
    s = Session("coffee_machine", initial_state=PUCK)
    _rejected(s, s.step("knock out the puck"), "knock box")
    _ok(s.step("move the portafilter on the knock box"))
    assert s.logic.ledger.flag("portafilter", "puck") is True                      # setting it down knocks nothing
    _ok(s.step("knock out the puck"))
    st = [x for x in _steps(s) if x["action"] == "handle_prop"][0]
    assert st["motion"] == "tap" and st["params"]["taps"] == 2 and not s.logic.ledger.flag("portafilter", "puck") and s.logic.knock_box_pucks() == 1


@needs_scenes
def test_swirl_and_tap_handle_the_jug_and_refuse_it_empty():
    s = Session("coffee_machine", initial_state=MILK)
    _ok(s.step("give the jug a swirl")); assert s.logic.swirled and _steps(s)[-1]["motion"] == "swirl"
    _ok(s.step("tap the jug on the counter")); assert s.logic.tapped and _steps(s)[-1]["motion"] == "tap"
    s2 = Session("coffee_machine"); _rejected(s2, s2.step("swirl the jug"), "empty")


# ---- wipe
@needs_scenes
def test_wipe_strokes_a_surface_and_the_wand_and_refuses_the_wand_swung_out():
    s = Session("coffee_machine", initial_state={"device": {"wand_dirty": True}})
    _ok(s.step("wipe down the counter")); assert "counter" in s.logic.wiped and _steps(s)[-1]["params"]["strokes"] == 3
    _ok(s.step("swing out the steam wand"))
    _rejected(s, s.step("wipe the steam wand with the cloth"), "swing")
    _ok(s.step("swing in the steam wand")); _ok(s.step("wipe the steam wand with the cloth")); assert s.logic.wand_dirty is False


@needs_scenes
def test_brush_cleans_the_throat_with_the_hopper_and_burr_out_and_refuses_them_in():
    s = Session("coffee_machine", initial_state={"device": {"grinder_clean": False}, "ledger": {"hopper": {"contents": {"beans": 0.0}}}})
    _rejected(s, s.step("brush the grinder throat with the grinder brush"), "hopper")
    _ok(s.step("move the hopper lid on the top deck")); _ok(s.step("move the hopper on the scale"))
    _rejected(s, s.step("brush the grinder throat"), "burr")
    _ok(s.step("move the burr under the group head")); _ok(s.step("brush the grinder throat with the grinder brush"))
    assert s.logic.grinder_clean and _steps(s)[-1]["prop"] == "grinder_brush"


def test_no_macro_family_remains():
    from device_video.semantic.coffee_families import CoffeeExpander
    gone = {"descale", "preheat", "backflush", "steam", "rinse", "clean_cycle", "clean_grinder", "replace_filter", "refill_tank", "fill_hopper", "empty_hopper",
            "hot_water", "purge_group", "purge_wand", "program_shot", "weigh", "knock_out", "brew", "pour_milk", "select_filter", "power", "stop", "tare",
            "set_dose", "set_grind_size", "lock", "unlock", "dose", "empty"}
    assert not [n for n in dir(CoffeeExpander) if n.startswith("fam_") and n[4:] in gone]
    assert {n[4:] for n in dir(CoffeeExpander) if n.startswith("fam_")} >= {"wait", "read", "pour", "grind", "distribute", "tamp", "knock", "swirl", "tap", "wipe"}
