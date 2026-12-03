"""coffee_sim_realism Task 6 (2026-12-02): cup variants — a latte mug and a takeaway cup share the cup's home; a program's
`start_state.variants: {cup: latte_mug}` puts that one on the counter and leaves the others out."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "latte_mug" not in SCENE.read_text(), reason="scene not rebuilt with the cup variants")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _seq(s):
    out = s.sequence("x")
    return out[0] if isinstance(out, tuple) else out


@needs_scenes
def test_the_default_scene_has_the_cup_and_no_mug():
    s = Session("coffee_machine")
    assert "cup" in s.graph.by_id and "latte_mug" not in s.graph.by_id and "takeaway_cup" not in s.graph.by_id
    assert s.step("move the mug under the group head")["status"] == "rejected"
    assert sorted(_seq(s).get("absent_props", [])) == ["latte_mug", "takeaway_cup"]


@needs_scenes
def test_a_program_can_put_the_latte_mug_on_the_counter_instead():
    s = Session("coffee_machine", initial_state={"variants": {"cup": "latte_mug"}, "ledger": {"latte_mug": {"contents": {"espresso": 60}, "flags": {"crema": True}}}})
    assert "latte_mug" in s.graph.by_id and "cup" not in s.graph.by_id
    _ok(s.step("move the mug under the group head"))
    assert s.ex.state.obj_at["latte_mug"] == "cup_place"
    _ok(s.step("move the cup back where it was"))                           # "the cup" is the mug now
    _ok(s.step("serve the mug"))
    assert s.logic.ledger.capacity["latte_mug"] == 320.0 and "fx_latte_mug_crema" in s.logic.state_fx_for("latte_mug")
    assert sorted(_seq(s)["absent_props"]) == ["cup", "takeaway_cup"]


@needs_scenes
def test_the_takeaway_cup_takes_a_shot_and_is_served():
    s = Session("coffee_machine", initial_state={"variants": {"cup": "takeaway_cup"}, "device": {"tamped_kpa": 15, "distributed": True},
                                                 "ledger": {"portafilter": {"contents": {"grounds": 22.0}, "flags": {"tamped": True}}}})
    for a in ("lock the portafilter into the group head", "move the takeaway cup under the group head", "press the 2 CUP key", "wait until the shot stops", "serve the paper cup"):
        _ok(s.step(a))
    assert s.logic.ledger.amount("takeaway_cup", "espresso") == pytest.approx(60.0) and s.ex.state.obj_at["takeaway_cup"] == "serve_spot"


def test_an_unknown_variant_is_refused():
    with pytest.raises(KeyError):
        Session("coffee_machine", initial_state={"variants": {"cup": "teapot"}})


def test_condition_phrases_name_the_cup_variants():
    """'the mug' / 'the paper cup' in a wait condition reach the variant's ledger row; 'the cup' means the variant on the counter."""
    s = Session("coffee_machine", initial_state={"variants": {"cup": "latte_mug"}})
    assert s.logic._cid_of_phrase("the mug") == "latte_mug" and s.logic._cid_of_phrase("the cup") == "latte_mug"
    s2 = Session("coffee_machine", initial_state={"variants": {"cup": "takeaway_cup"}})
    assert s2.logic._cid_of_phrase("the paper cup") == "takeaway_cup" and s2.logic._cid_of_phrase("the cup") == "takeaway_cup"
    assert Session("coffee_machine").logic._cid_of_phrase("the cup") == "cup"


def test_bean_roast_is_a_device_start_state_and_reaches_the_bake():
    s = Session("coffee_machine", initial_state={"device": {"roast": "dark"}})
    assert s.logic.roast == "dark"
    seq = s.sequence("x"); seq = seq[0] if isinstance(seq, tuple) else seq
    assert seq["roast"] == "dark"
    assert Session("coffee_machine").logic.roast == "medium"
    with pytest.raises(ValueError):
        Session("coffee_machine", initial_state={"device": {"roast": "burnt"}})
