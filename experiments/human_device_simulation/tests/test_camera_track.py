"""The effect close-up camera (coffee exemplar plan 1, Task 6): a subject-framing track, held over a step, its x offset on the
acting hand's own side (mirrored for the left hand), blended over 0.5 s at step boundaries. Pure numpy, no Blender."""
import numpy as np
import pytest

from device_video.motion import subject_track

CFG = {"mode": "subject", "lens_mm": 50,
       "default": {"container": {"offset_m": [0.3, -0.3, 0.28], "look_offset_m": [0, 0, 0.02]},
                   "control": {"offset_m": [0.2, -0.25, 0.1], "look_offset_m": [0, 0, 0]}},
       "poses": {"scale_place": {"offset_m": [0.1, -0.4, 0.3], "look_offset_m": [0, 0, 0.05]}}}
ANCH = {"jug_place": np.array([0.2, 0.3, 0.95]), "cup_place": np.array([-0.1, 0.3, 0.92]), "scale_place": np.array([0.4, 0.2, 0.9])}


def _steps():
    return [{"id": "a", "t_start": 0.0, "t_end": 2.0, "hand": "right", "subject": "jug_place", "subject_kind": "container"},
            {"id": "b", "t_start": 2.0, "t_end": 4.0, "hand": "left", "subject": "cup_place", "subject_kind": "container"}]


def test_camera_holds_the_pose_over_a_step_and_mirrors_for_the_left_hand():
    t = np.arange(0, 4.01, 0.01)
    pos, look = subject_track(_steps(), ANCH, CFG, t, None)
    assert pos.shape == (len(t), 3) and look.shape == (len(t), 3)
    assert pos[50] == pytest.approx(ANCH["jug_place"] + [0.3, -0.3, 0.28]) and look[50] == pytest.approx(ANCH["jug_place"] + [0, 0, 0.02])
    assert pos[350] == pytest.approx(ANCH["cup_place"] + [-0.3, -0.3, 0.28])          # left hand: the x offset is mirrored (−x, the left-hand side)


def test_blend_is_half_a_second_and_monotone():
    t = np.arange(0, 4.01, 0.01)
    pos, _ = subject_track(_steps(), ANCH, CFG, t, None)
    assert pos[199] == pytest.approx(pos[150]) and pos[251] == pytest.approx(pos[300])
    x = pos[200:251, 0]
    assert np.all(np.diff(x) <= 1e-9)                                                 # from the jug's x to the cup's x without overshoot


def test_step_without_subject_keeps_the_previous_pose_and_the_first_pose_starts_at_zero():
    steps = _steps(); steps[1] = {"id": "b", "t_start": 2.0, "t_end": 4.0, "hand": "left"}
    steps.insert(0, {"id": "settle", "t_start": -1.0, "t_end": 0.0})                  # no subject before the first one
    t = np.arange(-1.0, 4.01, 0.01)
    pos, _ = subject_track(steps, ANCH, CFG, t, None)
    assert pos[480] == pytest.approx(pos[200]) and pos[0] == pytest.approx(pos[150])


def test_named_pose_beats_the_kind_default_and_a_callable_resolves_positions():
    steps = [{"id": "w", "t_start": 0.0, "t_end": 1.0, "hand": "right", "subject": "scale_place", "subject_kind": "place"}]
    t = np.arange(0, 1.01, 0.01)
    pos, look = subject_track(steps, lambda step: ANCH[step["subject"]], CFG, t, None)
    assert pos[50] == pytest.approx(ANCH["scale_place"] + [0.1, -0.4, 0.3]) and look[50] == pytest.approx(ANCH["scale_place"] + [0, 0, 0.05])


def test_unknown_kind_without_a_pose_raises():
    steps = [{"id": "w", "t_start": 0.0, "t_end": 1.0, "hand": "right", "subject": "cup_place", "subject_kind": "mystery"}]
    with pytest.raises(KeyError, match="mystery"):
        subject_track(steps, ANCH, CFG, np.arange(0, 1.01, 0.01), None)


def test_avoid_box_flips_the_side_and_then_pushes_out():
    """The lens never sits inside the body's box (cfg avoid: x range and y_max): the mirrored side is used, else x is pushed out."""
    cfg = dict(CFG, avoid={"x": [-0.22, 0.34], "y_max": -0.02, "margin_m": 0.05})
    anch = {"cup_home": np.array([-0.25, 0.10, 0.90])}
    t = np.arange(0, 1.01, 0.01)
    # left hand on a left-side cup: the mirrored pose (x +0.3 → -0.25+0.3 = 0.05, y -0.20) is inside the body → the un-mirrored side (x -0.55) is used
    pos, _ = subject_track([{"id": "a", "t_start": 0.0, "t_end": 1.0, "hand": "left", "subject": "cup_home", "subject_kind": "container"}], anch, cfg, t, None)
    assert pos[50] == pytest.approx([-0.55, -0.20, 1.18])
    # both sides inside: a subject at x 0.06 with a tiny x offset → pushed to the box edge plus the margin on the hand's free side
    cfg2 = dict(cfg, default={"container": {"offset_m": [0.02, -0.30, 0.28], "look_offset_m": [0, 0, 0]}})
    anch2 = {"c": np.array([0.06, 0.20, 0.90])}
    pos, _ = subject_track([{"id": "a", "t_start": 0.0, "t_end": 1.0, "hand": "right", "subject": "c", "subject_kind": "container"}], anch2, cfg2, t, None)
    assert pos[50] == pytest.approx([-0.27, -0.10, 1.18])                       # right hand → left side → x = -0.22 - 0.05


def test_overlap_look_and_the_step_it_runs_alongside_share_a_start_and_blend_once_from_the_previous_pose():
    """`_schedule` gives an overlap look_at the same t_start as the normal step after it; the camera must not jump to the look's
    pose at that boundary — it blends once, from the previous pose to the normal step's subject (the last subject at that start)."""
    steps = [{"id": "a", "t_start": 0.0, "t_end": 2.0, "hand": "right", "subject": "jug_place", "subject_kind": "container"},
             {"id": "look", "t_start": 2.0, "t_end": 2.6, "subject": "scale_place", "subject_kind": "place"},
             {"id": "b", "t_start": 2.0, "t_end": 4.0, "hand": "right", "subject": "cup_place", "subject_kind": "container"}]
    t = np.arange(0, 4.01, 0.01)
    pos, _ = subject_track(steps, ANCH, CFG, t, None)
    assert pos[200] == pytest.approx(pos[150])                                         # continuous at the boundary: still the jug pose
    assert pos[300] == pytest.approx(ANCH["cup_place"] + [0.3, -0.3, 0.28])            # the normal step's subject wins, not the look's


# ---- first-person gaze stream (2026-10-21): the point the ego camera looks at, from the steps' subjects
from device_video.motion import CAM_BLEND_S, ego_look_track

REST = np.array([0.0, 0.3, 1.0])


def _resolve(step):
    """Static anchors from ANCH; a prop subject as a per-sample (N, 3) line moving along +x (the stream's length is read from t)."""
    name = step["subject"]
    if name.startswith("prop_home."):
        n = _resolve.n
        return np.column_stack([np.arange(n) * 0.001, np.zeros(n), np.ones(n)])
    return ANCH[name]


def test_ego_gaze_opens_on_the_rest_point_and_moves_to_the_first_subject():
    steps = [{"id": "settle", "t_start": 0.0, "t_end": 1.0, "action": "idle"},
             {"id": "a", "t_start": 1.0, "t_end": 3.0, "action": "pour", "hand": "right", "subject": "jug_place"}]
    t = np.arange(0, 4.01, 0.01); _resolve.n = len(t)
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=np.zeros((len(t), 3)))
    assert out.shape == (len(t), 3)
    assert out[50] == pytest.approx(REST) and out[100] == pytest.approx(REST)                   # up to the step start
    mid = out[125]                                                                              # inside the 0.5 s blend
    assert not np.allclose(mid, REST) and not np.allclose(mid, ANCH["jug_place"])
    assert out[150] == pytest.approx(ANCH["jug_place"]) and out[300] == pytest.approx(ANCH["jug_place"])


def test_ego_gaze_follows_a_moving_prop_per_sample():
    steps = [{"id": "a", "t_start": 0.0, "t_end": 2.0, "action": "handle_prop", "hand": "right", "subject": "prop_home.jug", "prop": "jug"}]
    t = np.arange(0, 2.01, 0.01); _resolve.n = len(t)
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=np.zeros((len(t), 3)))
    line = _resolve(steps[0])
    assert out[int(CAM_BLEND_S * 100)] == pytest.approx(line[int(CAM_BLEND_S * 100)])
    assert out[150] == pytest.approx(line[150]) and out[199] == pytest.approx(line[199])


def test_ego_gaze_holds_the_completion_over_a_retreat():
    steps = [{"id": "a", "t_start": 0.0, "t_end": 2.0, "action": "pour", "hand": "right", "subject": "jug_place"},
             {"id": "back", "t_start": 2.0, "t_end": 3.4, "action": "retreat", "hand": "right"},
             {"id": "end", "t_start": 3.4, "t_end": 4.4, "action": "idle"}]
    t = np.arange(0, 4.41, 0.01); _resolve.n = len(t)
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=np.zeros((len(t), 3)))
    assert out[330] == pytest.approx(ANCH["jug_place"]) and out[-1] == pytest.approx(ANCH["jug_place"])


def test_ego_gaze_holds_a_moving_prop_where_it_ended():
    steps = [{"id": "a", "t_start": 0.0, "t_end": 1.0, "action": "handle_prop", "hand": "right", "subject": "prop_home.jug", "prop": "jug"},
             {"id": "back", "t_start": 1.0, "t_end": 2.0, "action": "retreat", "hand": "right"}]
    t = np.arange(0, 2.01, 0.01); _resolve.n = len(t)
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=np.zeros((len(t), 3)))
    line = _resolve(steps[0])
    assert out[150] == pytest.approx(line[100]) and out[200] == pytest.approx(line[100])        # the prop's position at the step's end


def test_ego_gaze_last_subject_at_a_start_wins_and_the_blend_is_half_a_second():
    steps = [{"id": "settle", "t_start": 0.0, "t_end": 1.0, "action": "idle"},
             {"id": "glance", "t_start": 1.0, "t_end": 1.6, "action": "look_at", "subject": "scale_place"},
             {"id": "carry", "t_start": 1.0, "t_end": 5.0, "action": "pick_place", "hand": "left", "subject": "cup_place", "prop": "cup"}]
    t = np.arange(0, 5.01, 0.01); _resolve.n = len(t)
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=np.zeros((len(t), 3)))
    assert out[100] == pytest.approx(REST)
    assert out[150] == pytest.approx(ANCH["cup_place"]) and out[200] == pytest.approx(ANCH["cup_place"])
    x = out[100:151, 0]
    assert np.all(np.diff(x) * np.sign(ANCH["cup_place"][0] - REST[0]) >= -1e-9)             # monotone, no overshoot


def test_ego_gaze_without_any_subject_is_the_body_gaze():
    steps = [{"id": "settle", "t_start": 0.0, "t_end": 1.0, "action": "idle"}, {"id": "back", "t_start": 1.0, "t_end": 2.0, "action": "retreat", "hand": "right"}]
    t = np.arange(0, 2.01, 0.01); _resolve.n = len(t)
    fallback = np.column_stack([np.zeros(len(t)), np.arange(len(t)) * 0.01, np.ones(len(t))])
    out = ego_look_track(steps, _resolve, t, rest=REST, fallback=fallback)
    assert out == pytest.approx(fallback)


def test_ego_gaze_without_a_rest_point_starts_from_the_body_gaze():
    steps = [{"id": "settle", "t_start": 0.0, "t_end": 1.0, "action": "idle"},
             {"id": "a", "t_start": 1.0, "t_end": 3.0, "action": "pour", "hand": "right", "subject": "jug_place"}]
    t = np.arange(0, 3.01, 0.01); _resolve.n = len(t)
    fallback = np.column_stack([np.zeros(len(t)), np.arange(len(t)) * 0.01, np.ones(len(t))])
    out = ego_look_track(steps, _resolve, t, rest=None, fallback=fallback)
    assert out[50] == pytest.approx(fallback[50]) and out[100] == pytest.approx(fallback[100])
    assert out[200] == pytest.approx(ANCH["jug_place"])
