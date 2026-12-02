"""The final review's Critical / Important findings on the minimal-actions re-cut (plan 2026-10-21, fix pass): each fix pinned by a session test
that failed before it."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


@needs_scenes
def test_hot_water_over_a_basket_with_a_full_tray_never_raises():
    """Critical 1: the drip tray at 500 mL and 18 g of loose grounds in the basket — a wait is a wait, never an exception; only what fits is
    washed out, the rest stays, and the note says so."""
    s = Session("coffee_machine", initial_state={"ledger": {"drip_tray": {"contents": {"water": 500.0}}, "portafilter": {"contents": {"grounds": 18.0}}}})
    _ok(s.step("move the portafilter under the hot water outlet")); _ok(s.step("turn the steam dial to hot water"))
    fb = _ok(s.step("wait 2 seconds"))
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0) and s.logic.tray_ml() == pytest.approx(500.0)
    assert "overflow" in fb["message"] and s.logic.overflow_ml > 0


@needs_scenes
def test_any_cup_key_stops_an_open_run_and_no_cycle_starts_during_one():
    """Important 2: 1 CUP, 10 s, then 2 CUP — the open run stops (one puck, one record), nothing new brews from the same dose; a cycle hold
    while a run is open stops the run instead of starting the cycle."""
    s = Session("coffee_machine", initial_state={"device": {"tamped_kpa": 15.0}, "ledger": {"portafilter": {"contents": {"grounds": 18.0}}},
                                                 "at": {"portafilter": "group_locked", "glass_cup": "cup_place"}})
    _ok(s.step("press the 1 CUP key")); _ok(s.step("wait 10 seconds")); _ok(s.step("press the 2 CUP key"))
    assert s.logic.shot["done"] and s.logic.last_shot_rec["stopped"] is True and s.logic.shots_done == 1
    _ok(s.step("wait 30 seconds"))
    assert s.logic.ledger.amount("glass_cup", "espresso") < 30.0 and s.logic.shots_done == 1
    s2 = Session("coffee_machine", initial_state={"at": {"cleaning_disc": "tamp_on_basket", "portafilter": "group_locked"}})
    _ok(s2.step("press the 1 CUP key")); _ok(s2.step("hold the 1 CUP key for 10 seconds"))
    assert s2.logic.cycle is None and s2.logic.shot["done"] and s2.logic.last_shot_rec["stopped"] is True


@needs_scenes
def test_a_plain_manual_hold_reports_no_missed_cycle():
    """Important 3: purge_group's `hold the 1 CUP key for 3 seconds` and a 2 CUP hold with no descaler are plain manual runs: no "no … cycle" note;
    the note comes only when part of a cycle's state is in place."""
    s = Session("coffee_machine")
    fb = _ok(s.step("hold the 1 CUP key for 3 seconds")); assert "cycle" not in fb["message"]
    fb = _ok(s.step("hold the 2 CUP key for 5 seconds")); assert "cycle" not in fb["message"]
    s2 = Session("coffee_machine", initial_state={"at": {"cleaning_disc": "tamp_on_basket"}})
    assert "lock the portafilter" in _ok(s2.step("hold the 1 CUP key for 10 seconds"))["message"]
    s3 = Session("coffee_machine", initial_state={"ledger": {"water_tank": {"contents": {"descaler": 100.0, "water": 900.0}}}})
    _ok(s3.step("slide out the water tank"))
    assert "slide it in" in _ok(s3.step("hold the 2 CUP key for 5 seconds"))["message"]


@needs_scenes
def test_water_is_conserved_through_a_full_tray_and_a_puck_is_not_washed_out():
    """Important 4: a backflush into a nearly full tray keeps tank + tray + overflow constant and counts the overflow; hot water over a spent
    puck runs through, the puck and its grounds stay, the basket is not clean."""
    s = Session("coffee_machine", initial_state={"at": {"cleaning_disc": "tamp_on_basket", "portafilter": "group_locked"}, "ledger": {"drip_tray": {"contents": {"water": 490.0}}}})
    before = s.logic.tank_ml() + s.logic.tray_ml()
    _ok(s.step("hold the 1 CUP key for 10 seconds")); _ok(s.step("wait 10 seconds"))
    assert s.logic.backflush_cycles == 1 and s.logic.overflow_ml == pytest.approx(20.0)
    assert s.logic.tank_ml() + s.logic.tray_ml() + s.logic.overflow_ml == pytest.approx(before)
    s2 = Session("coffee_machine", initial_state={"device": {"clean": {"portafilter": False}}, "ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"puck": True}}}})
    _ok(s2.step("move the portafilter under the hot water outlet")); _ok(s2.step("turn the steam dial to hot water")); _ok(s2.step("wait 3 seconds")); _ok(s2.step("turn the steam dial to off"))
    assert s2.logic.ledger.flag("portafilter", "puck") and s2.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0) and s2.logic.clean["portafilter"] is False


@needs_scenes
def test_add_a_tablet_from_the_tub():
    """Important 5: `add` fetches a cleaning tablet from the tub (the design's Part A row 9), so the cleaning cycle's tablet is an `add` and the
    family reaches a third task without lowering the floor."""
    s = Session("coffee_machine")
    _ok(s.step("add 1 tablet of cleaning tablets into the portafilter"))
    assert s.logic.ledger.amount("portafilter", "tablet") == 1.0 and s.logic.ledger.amount("tablet_tub", "tablet") == 9.0 and s.results[-1].family == "add"


def test_the_coffee_text_block_says_the_ten_second_hold():
    """Important 9: the hold the coffee user model is told is the one its press accepts (10 s), not the generic 5 s."""
    from device_video.semantic.action_space import render_text
    s = Session("coffee_machine")
    text = render_text(s.space)
    assert "to 10 s" in text and "from 0.05 to 5 s" not in text


@needs_scenes
def test_refusals_and_readings_name_containers_once():
    """Important 10: a refused `wait until` and a `read` name a container by its id so the session's article is added once."""
    s = Session("coffee_machine")
    _ok(s.step("move the glass cup under the hot water outlet")); _ok(s.step("turn the steam dial to hot water"))
    fb = s.step("wait until the glass cup holds 500 mL of hot water")
    assert fb["status"] == "rejected" and "the glass cup" in fb["message"] and "the the" not in fb["message"]
    for sentence in ("check the hopper", "check the water tank", "read the drip tray"):
        msg = _ok(s.step(sentence))["message"]
        assert "the the" not in msg, msg


def test_rules_say_thick_foam_at_twelve_seconds():
    """Minor re-graded (a number the user model reads): thick foam = 120 mL at 10 mL/s = 12 s."""
    from device_video.semantic.device_logic import CoffeeMachineLogic
    text = " ".join(CoffeeMachineLogic.__new__(CoffeeMachineLogic).rules()) if False else None
    s = Session("coffee_machine")
    text = " ".join(s.logic.rules())
    assert "thick foam at 12 s" in text and "thick foam at 14 s" not in text
