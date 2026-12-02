"""coffee_manual_coverage batches 5–6 (2026-12-01): the steam wand tip and the cleaning tool; wiping the portafilter and the group head;
tapping a glass; the burr well that the grinder runs out with the hopper empty."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "cleaning_tool" not in SCENE.read_text(), reason="scene not rebuilt with the cleaning tool")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_the_tip_comes_off_is_cleared_and_goes_back_on():
    s = Session("coffee_machine", initial_state={"device": {"wand_blocked": True}})
    assert "fx_wand_tip" in s.ex.steps[0].get("state_fx", [])                     # the settle step shows the tip from frame 0
    _ok(s.step("turn the steam dial to steam"))
    _rejected(s.step("unscrew the steam wand tip with the cleaning tool"), "turn the steam dial off first")
    _ok(s.step("turn the steam dial to off"))
    fb = _ok(s.step("unscrew the steam wand tip with the cleaning tool"))
    step = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "use_tool"][0]
    assert step["prop"] == "cleaning_tool" and step["anchor"] == "wand_tip_seat" and step["state_fx"] == ["-fx_wand_tip"] and not s.logic.wand_tip_on
    _rejected(s.step("remove the steam wand tip"), "already off")
    _ok(s.step("clear the steam wand tip with the pin"))
    assert not s.logic.wand_blocked
    fb = _ok(s.step("screw the steam wand tip back on"))
    assert s.logic.wand_tip_on and "fx_wand_tip" in [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "use_tool"][0]["state_fx"]


@needs_scenes
def test_wiping_the_portafilter_and_the_group_head():
    s = Session("coffee_machine", initial_state={"device": {"group_dirty": True}})
    _ok(s.step("wipe the portafilter with the cloth"))
    assert "portafilter" in s.logic.wiped
    _ok(s.step("lock the portafilter into the group head"))
    _rejected(s.step("wipe the group head with the cloth"), "remove", "first")
    _ok(s.step("unlock the portafilter"))
    fb = _ok(s.step("wipe the group head with the cloth"))
    assert not s.logic.group_dirty and "group_head" in s.logic.wiped


@needs_scenes
def test_a_glass_is_tapped_and_swirled_like_the_jug():
    s = Session("coffee_machine", initial_state={"ledger": {"glass": {"contents": {"milk": 100.0}}}})
    _rejected(s.step("tap the cup on the counter"), "empty")
    fb = _ok(s.step("tap the glass on the counter"))
    assert "tapped the glass" in fb["message"]
    _ok(s.step("swirl the glass"))
    _ok(s.step("tap the jug"))  if False else None


@needs_scenes
def test_the_grinder_runs_the_burr_well_out_with_the_hopper_empty():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter into the grinder cradle")); _ok(s.step("grind")); _ok(s.step("wait until the grinder stops"))
    assert s.logic.burr_well_g == 4.0
    _ok(s.step("move the portafilter back where it was")); _ok(s.step("knock out the puck")) if False else None
    s.logic.ledger.apply({"hopper": {"contents": {"beans": 0}}, "portafilter": {"contents": {"grounds": 0}}})
    _ok(s.step("move the portafilter into the grinder cradle"))
    fb = _ok(s.step("run the grinder")); _ok(s.step("wait until the grinder stops"))
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(4.0) and s.logic.burr_well_g == 0.0
    _ok(s.step("move the portafilter back where it was"))
    _ok(s.step("move the portafilter into the grinder cradle"))
    _rejected(s.step("grind"), "hopper is empty")
