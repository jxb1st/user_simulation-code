"""Key runs and cleaning cycles from the state (minimal-actions plan Task 3; design Part D 1–2): a 1 CUP / 2 CUP press starts a run whatever
the basket holds (espresso, an untamped shot, water through a spent puck, a dump behind the blind disc, water through the open group),
a held key is the manual run, a hold of a cycle's length with the matching state starts that cycle, the same key stops a run."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
DISC_LOCKED = {"at": {"cleaning_disc": "tamp_on_basket", "portafilter": "group_locked"}}
DISC_TABLET_LOCKED = {"at": {"cleaning_disc": "tamp_on_basket", "portafilter": "group_locked"}, "ledger": {"portafilter": {"contents": {"tablet": 1.0}}}}
DESCALER_IN = {"ledger": {"water_tank": {"contents": {"descaler": 100.0, "water": 900.0}}}}
TAMPED_LOCKED = {"device": {"tamped_kpa": 15.0}, "ledger": {"portafilter": {"contents": {"grounds": 18.0}}}, "at": {"portafilter": "group_locked", "glass_cup": "cup_place"}}
UNTAMPED_LOCKED = {"ledger": {"portafilter": {"contents": {"grounds": 18.0}}}, "at": {"portafilter": "group_locked", "glass_cup": "cup_place"}}
SPENT_LOCKED = {"ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"puck": True}}}, "at": {"portafilter": "group_locked", "glass_cup": "cup_place"}}


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_a_short_press_with_nothing_locked_runs_water_into_the_tray():
    s = Session("coffee_machine")
    _ok(s.step("press the 1 CUP key")); _ok(s.step("wait 5 seconds"))
    assert s.logic.tray_ml() == pytest.approx(30.0) and s.logic.group_dirty is False and s.logic.shot["done"] and s.logic.shot["kind"] == "water"


@needs_scenes
def test_a_held_key_runs_for_the_hold_and_stops_at_release():
    s = Session("coffee_machine")
    fb = _ok(s.step("hold the 1 CUP key for 3 seconds"))
    assert s.logic.tray_ml() == pytest.approx(45.0) and s.logic.shot["done"] and s.logic.shot["manual"]
    assert fb["elapsed_s"] >= 3.0


@needs_scenes
def test_untamped_grounds_give_a_fast_shot_without_crema():
    s = Session("coffee_machine", initial_state=UNTAMPED_LOCKED)
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 60 seconds"))
    L = s.logic.ledger
    assert L.amount("glass_cup", "espresso") == pytest.approx(60.0) and L.flag("glass_cup", "crema") is False and L.flag("portafilter", "puck") is True
    assert s.logic.last_shot_rec["verdict"].startswith("under-extracted") and s.logic.shot["kind"] == "untamped"


@needs_scenes
def test_a_spent_puck_passes_only_water():
    s = Session("coffee_machine", initial_state=SPENT_LOCKED)
    _ok(s.step("press the 1 CUP key")); _ok(s.step("wait 10 seconds"))
    L = s.logic.ledger
    assert L.amount("glass_cup", "water") == pytest.approx(30.0) and L.amount("glass_cup", "espresso") == 0 and L.flag("portafilter", "puck") is True
    assert s.logic.shot["kind"] == "spent"


@needs_scenes
def test_the_blind_disc_dumps_the_run_into_the_tray():
    s = Session("coffee_machine", initial_state=DISC_LOCKED)
    s.logic.group_dirty = True
    _ok(s.step("press the 1 CUP key")); _ok(s.step("wait 5 seconds"))
    assert s.logic.tray_ml() == pytest.approx(30.0) and s.logic.ledger.amount("glass_cup") == 0 and s.logic.group_dirty is True and s.logic.shot["kind"] == "blind"


@needs_scenes
def test_a_ten_second_hold_with_the_disc_locked_in_is_a_backflush_cycle():
    s = Session("coffee_machine", initial_state=DISC_LOCKED)
    s.logic.group_dirty = True
    _ok(s.step("hold the 1 CUP key for 10 seconds")); _ok(s.step("wait 10 seconds"))
    assert s.logic.backflush_cycles == 1 and s.logic.tray_ml() == pytest.approx(30.0) and s.logic.group_dirty is False and s.logic.shot is None


@needs_scenes
def test_a_three_second_hold_with_the_disc_and_a_tablet_is_the_cleaning_cycle():
    s = Session("coffee_machine", initial_state=DISC_TABLET_LOCKED)
    s.logic.clean_light = True
    _ok(s.step("hold the 1 CUP key for 3 seconds")); _ok(s.step("wait 25 seconds"))
    assert s.logic.clean_light is False and s.logic.tray_ml() == pytest.approx(150.0) and s.logic.ledger.amount("portafilter", "tablet") == 0


@needs_scenes
def test_a_five_second_hold_with_descaler_in_the_tank_descales():
    s = Session("coffee_machine", initial_state=DESCALER_IN)
    s.logic.descale_light = True
    _ok(s.step("hold the 2 CUP key for 5 seconds")); _ok(s.step("wait 25 seconds"))
    assert s.logic.descale_light is False and s.logic.tray_ml() == pytest.approx(300.0) and s.logic.tank_ml() == pytest.approx(700.0)


@needs_scenes
def test_a_half_matching_hold_is_a_manual_run_and_says_why():
    s = Session("coffee_machine", initial_state={"at": {"cleaning_disc": "tamp_on_basket"}})       # the disc in the basket, the portafilter NOT locked
    fb = _ok(s.step("hold the 1 CUP key for 10 seconds"))
    assert s.logic.cycle is None and s.logic.shot["manual"] and s.logic.tray_ml() == pytest.approx(150.0)
    assert "lock the portafilter" in fb["message"]


@needs_scenes
def test_the_same_key_stops_a_programmed_run():
    s = Session("coffee_machine")
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 2 seconds")); _ok(s.step("press the 2 CUP key"))
    assert s.logic.shot["done"] and s.logic.last_shot_rec["stopped"] is True and s.logic.tray_ml() == pytest.approx(30.0)


@needs_scenes
def test_a_key_while_a_cycle_runs_is_refused():
    s = Session("coffee_machine", initial_state=DISC_LOCKED)
    _ok(s.step("hold the 1 CUP key for 10 seconds"))
    _rejected(s.step("press the 2 CUP key"), "backflush cycle is running")


@needs_scenes
def test_a_tamped_shot_is_as_before():
    s = Session("coffee_machine", initial_state=TAMPED_LOCKED)
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 60 seconds"))
    L = s.logic.ledger
    assert L.amount("glass_cup", "espresso") == pytest.approx(60.0) and L.flag("glass_cup", "crema") is True and s.logic.last_shot_rec["verdict"] == "in range"
