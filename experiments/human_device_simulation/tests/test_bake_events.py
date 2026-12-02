"""Persistent state effects (coffee station, 2026-10-18): fill-level meshes shown from their event until the next level of the same
group or an explicit clear — the keyframe plan bake_run applies, computed without Blender."""
import pytest

from device_video.fx import group_of, state_fx_keys


def test_group_of():
    assert group_of("fx_cup_fill_2") == "fx_cup_fill" and group_of("fx_cup_crema") == "fx_cup_crema" and group_of("fx_glass_icecube1") == "fx_glass_icecube1"


def test_state_fx_keys_show_until_next_level():
    events = [{"type": "state_fx", "id": "fx_cup_fill_1", "group": "fx_cup_fill", "t": 10.0},
              {"type": "state_fx", "id": "fx_cup_fill_2", "group": "fx_cup_fill", "t": 15.0},
              {"type": "state_fx", "id": "fx_cup_crema", "group": "fx_cup_crema", "t": 15.0},
              {"type": "state_fx", "clear": "fx_cup_crema", "t": 20.0}]
    names = ["prop.cup", "prop.cup.fx_cup_fill_1", "prop.cup.fx_cup_fill_2", "prop.cup.fx_cup_fill_3", "prop.cup.fx_cup_crema", "prop.cup.fx_cup_milk"]
    keys = state_fx_keys(events, names, 30)
    assert keys["prop.cup.fx_cup_fill_1"] == [(0, True), (300, False), (450, True)]
    assert keys["prop.cup.fx_cup_fill_2"] == [(0, True), (450, False)]
    assert keys["prop.cup.fx_cup_crema"] == [(0, True), (450, False), (600, True)]
    assert "prop.cup.fx_cup_fill_3" not in keys and "prop.cup" not in keys                     # untouched meshes keep the build's hidden state
    with pytest.raises(KeyError, match="fx_cup_foam"):
        state_fx_keys([{"type": "state_fx", "id": "fx_cup_foam", "group": "fx_cup_foam", "t": 1.0}], names, 30)
