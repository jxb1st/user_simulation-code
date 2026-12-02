"""Authored display states: 7-segment textures, per-step `display:` parsing, countdown expansion, run textures (CPU only)."""
import json

import pytest

from device_video import display as D

DEV = {"device_id": "x", "displays": {"main": {"material": "x_display", "size": [120, 52], "color": [90, 170, 255], "idle": "18:00", "default": True},
                                      "zone_fl": {"material": "x_display_zone_fl", "size": [44, 44], "color": [240, 210, 40], "idle": ""}}}


def test_seven_segment_glyphs_and_errors():
    im = D.seven_segment_image("18:00", size=(120, 52))
    assert im.mode == "RGBA" and im.getbbox() is not None
    assert D.seven_segment_image("", size=(44, 44)).getbbox() is None            # idle zone display: nothing lit
    with pytest.raises(KeyError):
        D.seven_segment_image("X")


def test_seven_segment_decimal_point():
    """A '.' is a dot at the baseline after the previous digit (the scale shows grams with one decimal): narrower than a digit."""
    im = D.seven_segment_image("18.0", size=(120, 52))
    wide = D.seven_segment_image("18:0", size=(120, 52))
    assert im.getbbox() is not None and im.getbbox()[2] - im.getbbox()[0] < wide.getbbox()[2] - wide.getbbox()[0]
    assert D.seven_segment_image("0.0", size=(120, 52)).getbbox() is not None
    ev = D.display_events([{"id": "a", "action": "idle", "duration_s": 1.0, "t_start": 0.0, "t_end": 1.0, "display": {"scale": "120.0"}}], {"displays": {"scale": {}}}, 1.0)
    assert ev and ev[0]["text"] == "120.0"


def test_tick_down_keeps_width():
    assert D._tick_down("2:00") == "1:59" and D._tick_down(" 2:00") == " 1:59" and D._tick_down("0:01") == "0:00"
    assert D._tick_down("0:00") is None and D._tick_down("10") == " 9"


def test_step_states_effective_times():
    press = {"id": "p", "action": "press", "t_start": 10.0, "duration_s": 0.4, "hold_s": 0.3, "t_end": 10.7, "display": "P100"}
    assert D.step_states(press, DEV) == [("main", 10.4, "P100")]
    rot = {"id": "r", "action": "rotate", "t_start": 20.0, "t_end": 22.0, "display": ["0:30", "1:00", "2:25"]}
    assert D.step_states(rot, DEV) == [("main", 20.0, "0:30"), ("main", 21.0, "1:00"), ("main", 22.0, "2:25")]
    idle = {"id": "i", "action": "idle", "t_start": 30.0, "t_end": 35.0, "display": {"zone_fl": "5", "main": {"countdown": "2:25"}}}
    assert sorted(D.step_states(idle, DEV)) == [("main", 30.0, ("countdown", "2:25")), ("zone_fl", 30.0, "5")]
    with pytest.raises(KeyError, match="unknown display"):
        D.step_states({"id": "b", "action": "idle", "t_start": 0, "t_end": 1, "display": {"oven": "350"}}, DEV)
    with pytest.raises(KeyError, match="displays"):
        D.step_states({"id": "b", "action": "idle", "t_start": 0, "t_end": 1, "display": "1"}, {"device_id": "y"})


def test_display_events_expand_countdown_until_next_state():
    steps = [{"id": "a", "action": "press", "t_start": 1.0, "duration_s": 0.5, "t_end": 1.8, "display": {"countdown": "0:03"}},
             {"id": "b", "action": "idle", "t_start": 2.0, "t_end": 6.0},
             {"id": "c", "action": "press", "t_start": 4.0, "duration_s": 0.2, "t_end": 4.5, "display": "18:00"}]
    ev = D.display_events(steps, DEV, total_s=10.0)
    assert [(e["t"], e["text"]) for e in ev] == [(1.5, "0:03"), (2.5, "0:02"), (3.5, "0:01"), (4.2, "18:00")]
    assert all(e["type"] == "display" and e["display"] == "main" and e["mechanism"] == "illustrative_effect" for e in ev)
    # a countdown with nothing after it runs to the end of the sequence (and stops at zero)
    ev = D.display_events([steps[0]], DEV, total_s=10.0)
    assert [e["text"] for e in ev] == ["0:03", "0:02", "0:01", "0:00"]
    with pytest.raises(KeyError, match="glyph"):
        D.display_events([{"id": "z", "action": "idle", "t_start": 0, "t_end": 1, "display": "Xy"}], DEV, 2.0)


def test_write_states_renders_pngs(tmp_path):
    ev = [{"type": "display", "display": "main", "t": 1.5, "text": "2:25"}, {"type": "step"},
          {"type": "display", "display": "zone_fl", "t": 2.0, "text": "5"}, {"type": "display", "display": "main", "t": 2.52, "text": "2:24"}]
    path = D.write_states(tmp_path, DEV, ev, fps=30)
    doc = json.loads(path.read_text())
    assert doc["main"]["material"] == "x_display" and [s["frame"] for s in doc["main"]["states"]] == [45, 76]
    assert [s["text"] for s in doc["zone_fl"]["states"]] == ["5"]
    assert (tmp_path / "display" / "main" / "01.png").exists() and (tmp_path / "display" / "zone_fl" / "00.png").exists()
    assert D.write_states(tmp_path, DEV, [{"type": "step"}], fps=30) is None


def test_pick_place_and_pour_display_states_wait_for_the_hand():
    """A moved container's reading changes when it lands (detach) or lifts (attach), a pour's when the stream ends: not at the step start."""
    dev = {"device_id": "x", "displays": {"scale": {"default": True}}}
    mv = {"id": "m", "action": "pick_place", "t_start": 10.0, "duration_s": 4.0, "t_end": 14.0, "display": {"scale": "120.0"}}
    assert D.step_states(mv, dev) == [("scale", pytest.approx(10.0 + D.PICK_PLACE_DETACH_FRAC * 4.0), "120.0")]
    assert D.step_states({**mv, "display_at": "attach"}, dev) == [("scale", pytest.approx(10.0 + D.PICK_PLACE_ATTACH_FRAC * 4.0), "120.0")]
    pour = {"id": "p", "action": "pour", "t_start": 2.0, "duration_s": 9.0, "t_end": 11.0, "pour_s": 3.0, "display": {"scale": "18.0"}}
    assert D.step_states(pour, dev) == [("scale", pytest.approx(2.0 + D.POUR_LEAD_S + 3.0), "18.0")]
    assert D.step_states({**pour, "dip": "bucket_dip"}, dev) == [("scale", pytest.approx(2.0 + D.POUR_LEAD_S + D.POUR_DIP_S + 3.0), "18.0")]
