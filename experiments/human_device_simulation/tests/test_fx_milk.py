"""coffee_sim_realism Task 3 (2026-12-02): the foam a pour carries into the cup decides its cap (a cappuccino's thick dome, a latte's thin film)."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists(), reason="scene not built")
START = {"device": {"power": True}, "ledger": {"jug": {"contents": {"milk": 150}}, "cup": {"contents": {"espresso": 30}, "flags": {"crema": True}}}}


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _steam_and_pour(texture):
    s = Session("coffee_machine", initial_state=START)
    for a in ("lock the portafilter into the group head", "swing out the steam wand", "move the jug under the steam wand", "turn the steam dial to steam",
              f"wait until the milk is {texture}", "turn the steam dial to off", "move the jug back where it was", "pour 100 mL of milk from the jug into the cup"):
        _ok(s.step(a))
    return s


@needs_scenes
def test_thick_foam_poured_in_gives_the_cup_a_thick_cap():
    s = _steam_and_pour("thick foam")
    assert s.logic.foam_in["cup"] == pytest.approx(120 * 100 / 150, abs=1.0)        # the pour takes its share of the jug's 120 mL of foam
    fx = s.logic.state_fx_for("cup")
    assert "fx_cup_foam_thick" in fx and "fx_cup_milk" in fx and "fx_cup_crema" not in fx


@needs_scenes
def test_velvety_milk_gives_a_latte_no_thick_cap():
    s = _steam_and_pour("velvety")
    fx = s.logic.state_fx_for("cup")
    assert "fx_cup_foam_thick" not in fx and "fx_cup_milk" in fx
    assert "fx_cup_foam_thick" in s.logic.CARRIES["cup"]                              # the cap rides on the fill surface like the others
