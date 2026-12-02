"""Continuous fill levels (coffee exemplar plan 1, Task 2): a `level` event scales one fill mesh per container between two
frames; caps riding on the fill get a Z offset. Pure Python, no Blender."""
import pytest

from device_video.fx import level_keys

NAMES = ["prop.jug", "prop.jug.fx_jug_fill", "prop.jug.fx_jug_foam", "prop.cup", "prop.cup.fx_cup_fill"]


def _ev(id, t0, t1, v0, v1, cap=350.0, h=0.084, carries=("fx_jug_foam",)):
    return {"type": "level", "id": id, "t0": t0, "t1": t1, "v0": v0, "v1": v1, "capacity": cap, "height_m": h, "carries": list(carries)}


def test_fill_scales_between_the_event_frames():
    keys = level_keys([_ev("fx_jug_fill", 10.0, 12.5, 0.0, 175.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["scale_z"] == [(300, 0.0), (375, 0.5)]
    assert keys["prop.jug.fx_jug_foam"]["loc_dz"] == [(300, pytest.approx(-0.084)), (375, pytest.approx(-0.042))]
    assert "prop.cup.fx_cup_fill" not in keys


def test_second_pour_continues_from_the_first():
    keys = level_keys([_ev("fx_jug_fill", 10.0, 11.0, 0.0, 30.0), _ev("fx_jug_fill", 20.0, 21.0, 30.0, 50.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["scale_z"] == [(300, 0.0), (330, pytest.approx(30 / 350)), (600, pytest.approx(30 / 350)), (630, pytest.approx(50 / 350))]


def test_negative_volume_clamps_to_zero_and_events_are_time_ordered():
    keys = level_keys([_ev("fx_jug_fill", 20.0, 21.0, 30.0, -5.0), _ev("fx_jug_fill", 0.0, 0.0, 30.0, 30.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["scale_z"] == [(0, pytest.approx(30 / 350)), (600, pytest.approx(30 / 350)), (630, 0.0)]


def test_unknown_object_raises():
    with pytest.raises(KeyError, match="fx_bowl_fill"):
        level_keys([_ev("fx_bowl_fill", 0, 1, 0, 1)], NAMES, 30)


def test_other_event_types_are_ignored():
    assert level_keys([{"type": "state_fx", "id": "fx_cup_crema", "t": 1.0}], NAMES, 30) == {}


def test_an_empty_fill_is_hidden_until_its_first_pour_and_after_it_is_emptied():
    """A fill at level 0 must not render (a zero-scale column is a disc of liquid colour on the floor): hide keys follow the level."""
    keys = level_keys([_ev("fx_jug_fill", 10.0, 12.5, 0.0, 175.0), _ev("fx_jug_fill", 20.0, 21.0, 175.0, 0.0)], NAMES, 30)
    assert keys["prop.jug.fx_jug_fill"]["hide"] == [(0, True), (300, False), (630, True)]
    keys = level_keys([_ev("fx_jug_fill", 0.0, 0.0, 30.0, 30.0)], NAMES, 30)     # starts non-empty: shown from frame 0
    assert keys["prop.jug.fx_jug_fill"]["hide"] == [(0, False)]


def test_fill_materials_follow_the_first_substance_that_fills_an_empty_container():
    """The glass is built with an americano fill; when milk is the first thing poured into it the fill must render as milk
    (prop.fx_milk); a container that starts non-empty keeps its built material; hot water maps to the water material."""
    from device_video.fx import fill_materials
    ev = [{"type": "level", "id": "fx_glass_fill", "t0": 10.0, "t1": 11.0, "v0": 0.0, "v1": 30.0, "substance": "milk"},
          {"type": "level", "id": "fx_glass_fill", "t0": 20.0, "t1": 21.0, "v0": 30.0, "v1": 60.0, "substance": "espresso"},
          {"type": "level", "id": "fx_water_pitcher_fill", "t0": 0.0, "t1": 0.0, "v0": 1500.0, "v1": 1500.0, "substance": "water"},
          {"type": "level", "id": "fx_cup_fill", "t0": 30.0, "t1": 31.0, "v0": 0.0, "v1": 120.0, "substance": "hot_water"},
          {"type": "state_fx", "id": "fx_cup_crema", "t": 1.0}]
    assert fill_materials(ev) == {"fx_glass_fill": "prop.fx_milk", "fx_cup_fill": "prop.fx_water"}


def test_the_drip_tray_water_keeps_its_built_material_when_it_fills_from_empty():
    """Plan 3 Task 1 review, Important 2: the tray's water column is built with its own light, slightly emissive opaque material so it
    reads in the shadowed basin under the chrome grid; filling the tray from empty (a purge, a backflush) must not swap it for the
    semi-transparent prop.fx_water the way a glass takes the substance it first receives."""
    from device_video.fx import fill_materials
    ev = [{"type": "level", "id": "fx_tray_fill", "t0": 5.0, "t1": 7.0, "v0": 0.0, "v1": 30.0, "substance": "water"},
          {"type": "level", "id": "fx_glass_fill", "t0": 10.0, "t1": 11.0, "v0": 0.0, "v1": 30.0, "substance": "milk"}]
    assert fill_materials(ev) == {"fx_glass_fill": "prop.fx_milk"}
