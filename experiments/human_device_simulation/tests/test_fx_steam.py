"""coffee_sim_realism Task 2 (2026-12-02): the steam at the wand is a pair of noise-alpha wisps, not a translucent cone."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_the_steam_effect_is_made_of_wisps():
    dev = yaml.safe_load((ROOT / "config" / "devices" / "coffee_machine.yaml").read_text())
    objs = dev["illustrative_effects"]["fx_steam"]["blender_objects"]
    assert sum("fx_steam_wisp" in o for o in objs) == 2, objs
    assert not any("fx_steam_cone" in o for o in objs), objs


def test_the_brew_streams_carry_crema_tips_and_the_hot_water_a_splash():
    """coffee_sim_realism Task 4: two tapered espresso streams with a crema-coloured tip each; the hot-water stream lands in a splash."""
    dev = yaml.safe_load((ROOT / "config" / "devices" / "coffee_machine.yaml").read_text())
    brew = dev["illustrative_effects"]["fx_brew"]["blender_objects"]
    assert sum("fx_brew_stream" in o for o in brew) == 2 and sum("fx_brew_crema" in o for o in brew) == 2, brew
    hot = dev["illustrative_effects"]["fx_hot_water"]["blender_objects"]
    assert any("fx_hot_water_splash" in o for o in hot), hot


def test_chunked_effect_intervals_merge_into_one():
    """A shot's fx_brew comes as 5 s wait chunks; keyed one by one, each chunk's leading 'hidden' key hid the previous chunk's tail and
    the streams vanished after the first 5 s (coffee_sim_realism Task 4 finding). Touching intervals of one id become one event."""
    from device_video import fx
    ev = [{"type": "effect", "id": "fx_brew", "t_start": 17.44, "t_end": 22.44}, {"type": "effect", "id": "fx_brew", "t_start": 22.44, "t_end": 27.44},
          {"type": "effect", "id": "fx_brew", "t_start": 27.44, "t_end": 32.44}, {"type": "effect", "id": "fx_hot_water", "t_start": 52.8, "t_end": 56.8},
          {"type": "effect", "id": "fx_brew", "t_start": 80.0, "t_end": 85.0}, {"type": "level", "id": "fx_cup_fill", "t0": 1, "t1": 2}]
    out = fx.merge_effect_intervals(ev, fps=30)
    brew = [(e["t_start"], e["t_end"]) for e in out if e.get("id") == "fx_brew"]
    assert brew == [(17.44, 32.44), (80.0, 85.0)]
    assert [e for e in out if e.get("type") == "level"] == [ev[-1]] and any(e.get("id") == "fx_hot_water" for e in out)
