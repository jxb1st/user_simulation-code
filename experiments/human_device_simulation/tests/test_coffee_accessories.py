"""coffee_manual_coverage batch 1 (2026-12-01): the filter baskets as props seated in the portafilter, the dosing funnel on its rim and
the Razor dose trimmer — through Session.step on the rebuilt coffee scene."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
SCENE = SCENES / "kitchen_coffee_machine" / "scene.json"
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "basket_single_1" not in SCENE.read_text(), reason="scene not rebuilt with the accessories")
TAMPED = {"device": {"tamped_kpa": 15, "distributed": True}, "ledger": {"portafilter": {"contents": {"grounds": 22.0}, "flags": {"tamped": True}}}}


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_portafilter_starts_with_the_single_2cup_basket_and_carries_it():
    s = Session("coffee_machine")
    assert s.logic.basket() == "basket_single_2" and s.logic.basket_kind() == ("single", 2)
    _ok(s.step("move the portafilter into the grinder cradle"))
    step = next(st for st in s.ex.steps if st["id"].endswith("move_portafilter"))
    assert step.get("carries") == ["basket_single_2"]                     # the seated basket rides along
    _rejected(s.step("move the 2 cup basket on the scale"), "put the portafilter back in its place first")
    _ok(s.step("move the portafilter back where it was"))
    assert s.logic.basket() == "basket_single_2"


@needs_scenes
def test_pry_out_and_fit_another_basket():
    s = Session("coffee_machine")
    _rejected(s.step("move the 1 cup basket into the portafilter"), "take the 2 cup basket out of the portafilter first")
    _ok(s.step("move the 2 cup basket beside the machine"))
    assert s.logic.basket() is None
    _ok(s.step("move the portafilter into the grinder cradle"))
    _rejected(s.step("grind"), "no filter basket")                                                  # a bare portafilter grinds nothing
    _ok(s.step("move the portafilter back where it was"))
    _ok(s.step("move the 1 cup basket into the portafilter"))
    assert s.logic.basket() == "basket_single_1" and s.logic.basket_kind() == ("single", 1)
    _rejected(s.step("move the 2 cup basket into the portafilter"), "1 cup basket")      # the engine's occupancy rule answers first
    _ok(s.step("move the portafilter into the grinder cradle"))
    assert [st for st in s.ex.steps if st["id"].endswith("move_portafilter")][-1].get("carries") == ["basket_single_1"]


@needs_scenes
def test_no_basket_means_water_and_a_dual_wall_basket_regulates_the_shot():
    s = Session("coffee_machine", initial_state=TAMPED)
    _ok(s.step("move the 2 cup basket beside the machine")) if False else None     # grounds in: the basket cannot leave
    _rejected(s.step("move the 2 cup basket beside the machine"), "holds")
    _ok(s.step("set the grind size to 16"))                                       # coarsest: a single-wall shot would run too fast
    _ok(s.step("lock the portafilter into the group head")); _ok(s.step("move the glass cup under the group head"))
    _ok(s.step("press the 2 CUP key")); fb = _ok(s.step("wait until the shot stops"))
    assert "too fast" in s.logic.last_shot
    s2 = Session("coffee_machine", initial_state=TAMPED)
    s2.logic.at["basket_single_2"] = "jug_down"; s2.logic.at["basket_dual_2"] = "basket_seat"      # the dual-wall basket seated
    assert s2.logic.basket() == "basket_dual_2"
    _ok(s2.step("set the grind size to 16"))
    _ok(s2.step("lock the portafilter into the group head")); _ok(s2.step("move the glass cup under the group head"))
    _ok(s2.step("press the 2 CUP key")); _ok(s2.step("wait until the shot stops"))
    assert "in range" in s2.logic.last_shot


@needs_scenes
def test_funnel_blocks_tamping_and_razor_trims_to_the_dose():
    s = Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 22.0}}}})
    _ok(s.step("move the dosing funnel onto the portafilter"))
    assert s.logic.funnel_on()
    _rejected(s.step("tamp the grounds firmly"), "take the dosing funnel off")
    _rejected(s.step("trim the dose with the Razor"), "take the dosing funnel off")
    _ok(s.step("distribute the grounds"))
    _ok(s.step("move the dosing funnel back where it was"))
    _rejected(s.step("trim the dose with the Razor"), "tamp the grounds first")
    _ok(s.step("tamp the grounds firmly"))
    fb = _ok(s.step("trim the dose with the Razor"))
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0) and s.logic.trimmed and "4 g scraped" in fb["message"]
    step = next(st for st in s.ex.steps if st["id"].endswith("twist_razor"))
    assert step["action"] == "use_tool" and step["motion"] == "twist" and step["level"][0]["id"] == "fx_portafilter_grounds"
    _rejected(s.step("trim the puck"), "nothing to trim")


def test_trim_is_a_primitive_with_a_clip():
    import yaml
    fs = yaml.safe_load(Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/config/families/coffee_machine.yaml").read_text())
    ids = [f["id"] for f in fs["families"]]
    assert "trim" in ids and len(ids) == 26
    clips = yaml.safe_load(Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/config/primitive_clips.yaml").read_text())
    assert [c for c in clips["clips"] if c["id"] == "trim"][0]["sentences"] == ["trim the dose with the Razor"]


@needs_scenes
def test_the_hopper_lid_goes_back_with_the_low_lift():
    """A prop that rests on the device's top (the lid on the hopper's rim, or on the cup deck) is carried with the 6 cm lift both ways:
    the 14 cm lift of the way back (the deck counts as "inside" the device box) put the left wrist 1 cm past the arm (bake 552347)."""
    s = Session("coffee_machine")
    _ok(s.step("move the hopper lid on the top deck"))
    _ok(s.step("move the hopper lid back where it was"))
    lifts = [st["lift_m"] for st in s.ex.steps if st.get("prop") == "hopper_lid" and st["action"] == "pick_place"]
    assert lifts == [0.06, 0.06], lifts


@needs_scenes
def test_a_place_on_a_moved_prop_follows_it():
    """soak the basket in the glass once the glass stands under the group head: the place is where the glass is now, so the hand that
    reaches the basket beside the machine (the right) is chosen, not the one nearest the glass's empty home spot (bake 552471: the left
    arm, 21 cm short of the basket)."""
    s = Session("coffee_machine", initial_state={"ledger": {"glass": {"contents": {"water": 150}}}})
    _ok(s.step("move the 2 cup basket beside the machine"))
    _ok(s.step("move the glass under the group head"))
    _ok(s.step("soak the 2 cup basket in the glass for 20 minutes"))
    step = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "pick_place"][0]
    assert step["hand"] == "right", step
