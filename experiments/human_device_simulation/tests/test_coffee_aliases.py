"""The 12 aliases (minimal-actions plan Task 5): each says one primitive sentence; the result carries the alias; the computed ones
build their request from the state and may refuse or accept as a no-op."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _alias(s, name, family):
    r = s.results[-1]
    assert (r.alias, r.family) == (name, family), (r.alias, r.family)


@needs_scenes
def test_power_presses_the_power_key_and_is_a_no_op_in_the_state_it_is_in():
    s = Session("coffee_machine")
    _ok(s.step("turn the machine off")); _alias(s, "power", "press"); assert s.logic.power is False
    fb = _ok(s.step("switch the machine off")); assert "already" in fb["message"] and not s.results[-1].steps
    _ok(s.step("turn the machine on")); assert s.logic.power is True


@needs_scenes
def test_select_filter_presses_filter_size_only_when_the_other_basket_is_selected():
    s = Session("coffee_machine")
    _ok(s.step("select the double wall filter")); _alias(s, "select_filter", "press"); assert s.logic.filter == "double"
    fb = _ok(s.step("choose the double filter")); assert "already" in fb["message"] and s.logic.filter == "double"


@needs_scenes
def test_tare_presses_tare():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter on the scale")); _ok(s.step("tare the scale")); _alias(s, "tare", "press")
    assert s.logic.scale_text() == "0.0"


@needs_scenes
def test_stop_presses_the_running_key_and_refuses_without_a_run():
    s = Session("coffee_machine")
    fb = s.step("stop the shot"); assert fb["status"] == "rejected" and "no shot" in fb["message"]
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 2 seconds")); _ok(s.step("stop the shot")); _alias(s, "stop", "press")
    assert s.logic.shot["done"] and s.logic.last_shot_rec["stopped"] is True


@needs_scenes
def test_set_dose_and_set_grind_size_turn_the_dials():
    s = Session("coffee_machine")
    _ok(s.step("set the dose to 16 g")); _alias(s, "set_dose", "turn"); assert s.logic.dose_g() == pytest.approx(16.0)
    _ok(s.step("set the grind size to fine")); _alias(s, "set_grind_size", "turn"); assert s.logic.grind_size() == pytest.approx(3.0)


@needs_scenes
def test_lock_and_unlock_move_the_portafilter_with_the_twist():
    s = Session("coffee_machine")
    fb = s.step("remove the portafilter"); assert fb["status"] == "rejected" and "not locked" in fb["message"]
    _ok(s.step("lock the portafilter into the group head")); _alias(s, "lock", "move"); assert s.logic.locked
    _ok(s.step("unlock the portafilter")); _alias(s, "unlock", "move"); assert not s.logic.locked and "portafilter" not in s.logic.at


@needs_scenes
def test_dose_pours_the_dosing_cup_into_the_portafilter():
    s = Session("coffee_machine", initial_state={"ledger": {"dosing_cup": {"contents": {"grounds": 16.0}}}})
    _ok(s.step("dose the portafilter from the dosing cup")); _alias(s, "dose", "pour")
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(16.0) and s.logic.ledger.amount("dosing_cup") == 0


@needs_scenes
def test_empty_pours_everything_into_the_sink():
    s = Session("coffee_machine", initial_state={"ledger": {"knock_box": {"contents": {"puck": 3.0}}}})
    _ok(s.step("empty the knock box into the sink")); _alias(s, "empty", "pour"); assert s.logic.knock_box_pucks() == 0


@needs_scenes
def test_swing_out_the_wand_opens_it_to_the_steaming_position():
    s = Session("coffee_machine")
    _ok(s.step("swing out the steam wand")); _alias(s, "swing_out_wand", "open"); assert s.results[-1].normalized["opening_frac"] == pytest.approx(0.6)


@needs_scenes
def test_latte_art_pours_the_jug_onto_the_crema_shot_and_refuses_without_one():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 120.0}, "flags": {"foamed": True}}}, "device": {"foam_ml": 80.0}})
    fb = s.step("pour the milk for latte art"); assert fb["status"] == "rejected" and "crema" in fb["message"]
    s2 = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 120.0}, "flags": {"foamed": True}}, "glass_cup": {"contents": {"espresso": 60.0}, "flags": {"crema": True}}},
                                                  "device": {"foam_ml": 80.0}})
    _ok(s2.step("pour the milk for latte art")); _alias(s2, "latte_art", "pour")
    assert s2.logic.ledger.amount("glass_cup", "milk") == pytest.approx(120.0) and "glass_cup" in s2.logic.rosetta


@needs_scenes
def test_run_stamps_the_alias_on_the_result_and_the_record():
    s = Session("coffee_machine")
    _ok(s.step("tare the scale")); _ok(s.step("press the TARE key"))
    assert [r.alias for r in s.results] == ["tare", None] and s.results[0].as_record()["alias"] == "tare"
