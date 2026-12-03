"""coffee_sim_realism Task 1 (2026-12-02): a fill's colour follows what it holds (an americano is not blue water, a latte is not black)."""
from pathlib import Path

import pytest

from device_video import fx
from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists(), reason="scene not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


@needs_scenes
def test_level_entries_carry_the_fill_mix():
    s = Session("coffee_machine", initial_state={"device": {"tamped_kpa": 15, "distributed": True},
                                                 "ledger": {"glass_cup": {"contents": {"water": 120}},
                                                            "portafilter": {"contents": {"grounds": 22.0}, "flags": {"tamped": True}}}})
    _ok(s.step("lock the portafilter into the group head"))
    _ok(s.step("move the glass cup under the group head"))
    _ok(s.step("press the 2 CUP key"))
    _ok(s.step("wait until the shot stops"))
    entries = [e for st in s.ex.steps for e in st.get("level", []) if e["id"] == "fx_glass_cup_fill"]
    assert entries, "the shot should have filled the glass cup"
    mix = entries[-1]["mix"]
    assert mix["water"] == pytest.approx(120 / 180, abs=0.02) and mix["espresso"] == pytest.approx(60 / 180, abs=0.02), mix


def test_fill_colour_blends_by_volume_with_coffee_weighted():
    esp = fx.fill_colour({"espresso": 1.0}); water = fx.fill_colour({"water": 1.0}); amer = fx.fill_colour({"water": 0.67, "espresso": 0.33})
    latte = fx.fill_colour({"milk": 0.7, "espresso": 0.3})
    assert esp[0] == fx.FILL_PALETTE["espresso"] and water[0] == fx.FILL_PALETTE["water"]
    assert sum(esp[0]) < sum(amer[0]) < sum(water[0])                       # an americano sits between coffee and water
    assert all(0.3 < c < 0.8 for c in latte[0]) and latte[0] == fx.LATTE     # a latte is beige, neither white nor black
    assert amer[0][0] > amer[0][2] * 2                                       # an americano is brown: red well above blue (no grey average of water and coffee)
    assert fx.fill_colour({"water": 0.9, "espresso": 0.1})[0][0] > 0.3 and fx.fill_colour({"water": 0.5, "descaler": 0.5})[0][1] > 0.7
    assert fx.fill_colour({"beans": 1.0}) is None and fx.fill_colour({}) is None


def test_fill_colour_keys_ramp_over_each_level_event():
    events = [{"type": "level", "id": "fx_glass_cup_fill", "t0": 1.0, "t1": 3.0, "v0": 0, "v1": 120, "mix": {"water": 1.0}},
              {"type": "level", "id": "fx_glass_cup_fill", "t0": 10.0, "t1": 40.0, "v0": 120, "v1": 180, "mix": {"water": 0.667, "espresso": 0.333}},
              {"type": "level", "id": "fx_tray_fill", "t0": 1.0, "t1": 2.0, "v0": 0, "v1": 50, "mix": {"water": 1.0}},
              {"type": "level", "id": "fx_hopper_fill", "t0": 1.0, "t1": 2.0, "v0": 0, "v1": 120, "mix": {"beans": 1.0}}]
    keys = fx.fill_colour_keys(events, fps=30)
    assert set(keys) == {"fx_glass_cup_fill"}                                # the tray keeps its built water; beans are no liquid
    frames = [k[0] for k in keys["fx_glass_cup_fill"]]
    assert frames == [30, 90, 300, 1200]
    assert keys["fx_glass_cup_fill"][1][1] == fx.FILL_PALETTE["water"] and keys["fx_glass_cup_fill"][2][1] == fx.FILL_PALETTE["water"]   # the old colour holds until the pour starts
    assert sum(keys["fx_glass_cup_fill"][3][1]) < sum(fx.FILL_PALETTE["water"])                                                           # then the coffee tints it
