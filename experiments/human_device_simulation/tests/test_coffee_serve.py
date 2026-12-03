"""coffee_sim_realism Task 5 (2026-12-02): a drink ends served — the cup set down on the serving spot in front of the person."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "serve_spot" not in SCENE.read_text(), reason="scene not rebuilt with the serving spot")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


@needs_scenes
def test_the_cup_is_served_on_the_serving_spot_within_reach():
    s = Session("coffee_machine", initial_state={"ledger": {"cup": {"contents": {"espresso": 30, "milk": 120}}}})
    fb = _ok(s.step("move the cup to the serving spot"))
    assert s.ex.state.obj_at["cup"] == "serve_spot" and "serving spot" in fb["message"]
    step = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "pick_place"][0]
    s.ex._reach_error(step)                                                 # the executor reaches it (OutOfReach otherwise)
    assert s.step("move the glass cup to the serving spot")["status"] == "rejected"   # one drink at a time on the spot
    _ok(s.step("move the cup back where it was"))
    _ok(s.step("move the glass cup to the serving spot"))
