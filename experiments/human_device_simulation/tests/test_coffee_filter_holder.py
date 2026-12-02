"""coffee_manual_coverage batch 3 (2026-12-01): the water filter holder in the tank, its date ring, and the cartridge swap through it."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "filter_holder" not in SCENE.read_text(), reason="scene not rebuilt with the filter holder")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_date_ring_needs_the_tank_out_and_the_holder_in_it():
    s = Session("coffee_machine")
    _rejected(s.step("set the date dial 2 months ahead"), "slide", "out first")
    _ok(s.step("slide out the water tank"))
    fb = _ok(s.step("set the date dial 2 months ahead"))
    assert s.logic.filter_date_months == 2 and "2 months" in fb["message"]
    step = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "handle_prop"][0]
    assert step["prop"] == "filter_holder" and step["motion"] == "twist"


@needs_scenes
def test_the_holder_moves_only_empty_and_the_cartridges_seat_in_it():
    s = Session("coffee_machine")
    _ok(s.step("slide out the water tank"))
    _rejected(s.step("move the water filter holder on the scale"), "take the old cartridge out of the water filter holder first")
    _ok(s.step("move the old filter cartridge in the sink"))
    _ok(s.step("move the water filter holder on the scale"))
    _rejected(s.step("move the new filter cartridge in the filter seat"), "put the water filter holder back in the tank first")
    _ok(s.step("move the water filter holder back where it was"))
    _ok(s.step("move the new filter cartridge in the filter seat"))
    assert s.logic.cartridge() == "new" and s.logic.filter_age == 0


@needs_scenes
def test_the_date_ring_twist_compiles():
    """The executor accepts a twist as a handle_prop motion (2026-12-02: the re-enacted setup video stopped at compile with
    "motion 'twist' is not one of ('swirl', 'tap') for handle_prop")."""
    s = Session("coffee_machine")
    _ok(s.step("slide out the water tank"))
    _ok(s.step("set the date dial 2 months ahead"))
    step = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "handle_prop"][0]
    s.ex._reach_error(step)                                                 # compiles the step alone: raises if the motion is unknown
    assert step["hand"] == "left" and step["params"]["angle_rad"] == 1.04     # the left hand turns the ring (the right one's wrist fell 5 cm short)
