import numpy as np
import pytest

from device_video import proxies


def _synthetic(n=301, hz=100, err=0.0, gap=False):
    t = np.arange(n) / hz
    goal = np.stack([np.zeros(n), 0.3 * np.sin(t), np.full(n, 1.0)], axis=1)
    tip = goal + np.array([err, 0.0, 0.0])
    if gap:
        t = t.copy()
        t[150:] += 0.01                                   # a skipped control sample shifts every later timestamp
    goal_L = goal + np.array([-0.4, 0.0, 0.0])
    return {"t": t, "control_hz": hz, "fps": 30, "fingertip_goal": goal, "index_tip": tip,
            "hand_target_pos": goal, "hand_target_goal": goal, "wrist_pos": goal, "hand_target_goal_L": goal_L, "wrist_pos_L": goal_L}


def test_check_passes_on_consistent_proxies():
    rep = proxies.check(_synthetic(), hold_windows=[(1.0, 1.5, "right")])
    assert rep["ok"] is True
    assert rep["checks"]["timestamps_are_index_over_hz"] and rep["checks"]["tip_matches_goal_in_holds"]
    assert rep["tip_error_hold_max_m"] < 1e-9


def test_check_flags_tip_goal_mismatch_in_hold():
    rep = proxies.check(_synthetic(err=0.004), hold_windows=[(1.0, 1.5, "right")])
    assert rep["ok"] is False and rep["checks"]["tip_matches_goal_in_holds"] is False
    assert abs(rep["tip_error_hold_max_m"] - 0.004) < 1e-9


def test_check_flags_timestamp_drift():
    rep = proxies.check(_synthetic(gap=True), hold_windows=[(1.0, 1.5, "right")])
    assert rep["checks"]["timestamps_are_index_over_hz"] is False and rep["ok"] is False


def test_check_flags_excessive_speed():
    d = _synthetic()
    d["index_tip"][200] += np.array([0.5, 0.0, 0.0])    # a 50 cm jump in one control step
    rep = proxies.check(d, hold_windows=[(1.0, 1.5, "right")])
    assert rep["checks"]["bounded_speed"] is False and rep["max_tip_speed_m_s"] > 10


def test_hold_windows_from_events():
    events = [{"type": "step", "id": "press", "action": "press", "t_hold_start": 4.5, "t_end": 4.9},
              {"type": "step", "id": "align", "action": "pregrasp", "t_start": 3.35, "t_end": 4.1, "settle_s": 0.15}]
    assert proxies.hold_windows(events) == [(4.5, 4.9, "right"), (3.95, 4.1, "right")]


def test_hold_windows_skip_palm_grips():
    events = [{"type": "step", "id": "grasp_handle", "action": "pregrasp", "grip": "handle_wrap", "t_start": 2.95, "t_end": 3.7, "settle_s": 0.15},
              {"type": "step", "id": "align_start", "action": "pregrasp", "grip": "index_point", "t_start": 26.95, "t_end": 27.6, "settle_s": 0.15}]
    assert proxies.hold_windows(events) == [(27.45, 27.6, "right")]


def test_left_hand_hold_uses_left_tip():
    d = _synthetic()
    d["index_tip_L"] = d["fingertip_goal"] + np.array([0.0, 0.0, 0.003])      # left tip 3 mm off its goal
    d["fingertip_goal_L"] = d["fingertip_goal"]
    assert proxies.check(d, hold_windows=[(1.0, 1.5, "right")])["ok"] is True
    rep = proxies.check(d, hold_windows=[(1.0, 1.5, "left")])
    assert rep["ok"] is False and abs(rep["tip_error_hold_max_m"] - 0.003) < 1e-9
    with pytest.raises(KeyError, match="left-hand"):
        proxies.check(_synthetic(), hold_windows=[(1.0, 1.5, "left")])


def test_check_tracks_the_left_wrist_too():
    d = _synthetic()
    d["wrist_pos_L"] = d["hand_target_goal_L"] + np.array([0.0, 0.008, 0.0])      # 8 mm short, as a left arm at its reach limit
    rep = proxies.check(d, hold_windows=[(1.0, 1.5, "right")])
    assert rep["checks"]["wrist_tracks_target"] is False and rep["ok"] is False
    assert abs(rep["wrist_error_max_L_m"] - 0.008) < 1e-9 and rep["wrist_error_max_m"] < 1e-9


def test_check_requires_the_left_wrist_record():
    d = _synthetic(); del d["wrist_pos_L"]
    with pytest.raises(KeyError, match="left"):
        proxies.check(d, hold_windows=[(1.0, 1.5, "right")])
