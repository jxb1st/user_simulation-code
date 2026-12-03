"""coffee_manual_coverage batch 2 (2026-12-01): washing with the brush, soaking in a vessel of water, and the time skip of a long idle wait."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "wash_spot" not in SCENE.read_text(), reason="scene not rebuilt with the wash spot")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_washing_the_portafilter_washes_the_puck_away_and_returns_it():
    s = Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"puck": True}}}, "device": {"clean": {"portafilter": False}}})
    fb = _ok(s.step("wash the portafilter in the sink"))
    L = s.logic.ledger
    assert L.amount("portafilter") == 0 and not L.flag("portafilter", "puck") and s.logic.clean["portafilter"] and "portafilter" in s.logic.washed
    assert s.state.obj_at["portafilter"] == "prop_home.portafilter" and "scrubbed" in fb["message"]
    acts = [st["action"] for st in s.ex.steps if st["id"] in set(s.results[-1].steps)]
    assert acts.count("pick_place") == 2 and "use_tool" in acts                     # out to the wash spot, the brush, back home


@needs_scenes
def test_washing_refuses_a_locked_portafilter_a_full_jug_and_a_tray_that_is_in():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 100.0}}}})
    _ok(s.step("lock the portafilter into the group head"))
    _rejected(s.step("wash the portafilter"), "locked")
    _rejected(s.step("scrub the jug with the brush"), "empty", "first")
    _rejected(s.step("wash the drip tray"), "slide", "out first")
    _ok(s.step("slide out the drip tray"))
    fb = _ok(s.step("wash the drip tray"))
    assert "drip_tray" in s.logic.wiped and "where it stands" in fb["message"]
    _rejected(s.step("wash the counter"), "")


@needs_scenes
def test_soaking_cleans_after_the_time_and_a_long_wait_is_a_skip():
    s = Session("coffee_machine")
    _rejected(s.step("soak the 1 cup basket in the cup for 20 minutes"), "pour at least 60 mL")
    _ok(s.step("move the cup under the hot water outlet")); _ok(s.step("turn the steam dial to hot water")); _ok(s.step("wait 7 seconds")); _ok(s.step("turn the steam dial to off"))
    _ok(s.step("move the cup back where it was"))
    fb = _ok(s.step("soak the 1 cup basket in the cup for 20 minutes"))
    assert s.state.obj_at["basket_single_1"] == "cup_in" and "20 minutes" in fb["message"] and s.logic.soaking["basket_single_1"]["need_s"] == 1200.0
    _ok(s.step("wait 5 minutes"))
    fb = _ok(s.step("move the 1 cup basket back where it was"))
    assert "basket_single_1" not in s.logic.washed and "not clean yet" in fb["message"]
    _ok(s.step("soak the 1 cup basket in the cup"))                                   # the default: 20 minutes
    fb = _ok(s.step("wait 20 minutes"))
    skip = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "idle"]
    assert len(skip) == 1 and skip[0]["skip_s"] == 1200.0 and skip[0]["duration_s"] == 3.0 and "20 minutes pass" in fb["message"]
    _ok(s.step("move the 1 cup basket back where it was"))
    assert "basket_single_1" in s.logic.washed and s.logic.skipped_s == pytest.approx(1500.0)


@needs_scenes
def test_a_skip_is_refused_while_the_machine_runs_and_a_short_wait_is_no_skip():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}}}, "at": {"portafilter": "scale_place"}})
    _ok(s.step("swing out the steam wand to 40°")); _ok(s.step("move the jug under the steam wand")); _ok(s.step("turn the steam dial to steam"))
    fb = _ok(s.step("wait 1 minute"))                                                  # steaming: a timed wait, not a skip
    assert all(st.get("skip_s") is None for st in s.ex.steps if st["id"] in set(s.results[-1].steps)) and "pass" not in fb["message"]
    _ok(s.step("turn the steam dial to off"))
    _ok(s.step("wait 30 seconds"))
    assert all(st.get("skip_s") is None for st in s.ex.steps if st["id"] in set(s.results[-1].steps))


def test_wash_and_soak_are_primitives_with_clips():
    import yaml
    root = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation")
    ids = [f["id"] for f in yaml.safe_load((root / "config/families/coffee_machine.yaml").read_text())["families"]]
    assert ids[-9:] == ["trim", "wash", "soak", "date_dial", "press_together", "unscrew_tip", "screw_tip", "clear_tip", "serve"] and len(ids) == 26
    clips = yaml.safe_load((root / "config/primitive_clips.yaml").read_text())["clips"]
    assert [c["id"] for c in clips][-9:] == ["trim", "wash", "soak", "date_dial", "press_together", "unscrew_tip", "screw_tip", "clear_tip", "serve"]
