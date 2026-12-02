"""Composite held-prop motions (coffee family set, Task 3): `use_tool` (pick a tool, carry its contact point over an anchor, stroke /
stir / press_down / twist there, carry it back and set it down), `handle_prop` (pick a prop, swirl / tap it in place, set it down)
and `pour` with `tilt_deg`. The steps are built by hand here; the coffee families emit them in later tasks."""
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R

from device_video import display, motion, transforms as T

SCENE_DIR = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine")
needs_scenes = pytest.mark.skipif(not (SCENE_DIR / "scene.json").exists(), reason="scenes not built")
LEAD = display.TOOL_PHASES["reach"] + display.TOOL_PHASES["grasp"] + display.TOOL_PHASES["carry"]      # the motion starts here (2.8 s)


@pytest.fixture(scope="module")
def base():
    seq, scene_info, device, rig, controls, grips = motion.load_inputs("coffee_setup", SCENE_DIR)
    assert {"tamper", "jug", "milk_carton"} <= set(scene_info["props_world"]) and "tamp_on_basket" in scene_info["anchors_world"]
    return seq, scene_info, device, rig, controls, grips


def _seq(steps, settle=0.15):
    return {"sequence_id": "tools_test", "seed": 1, "scene": "coffee_machine", "device": "coffee_machine", "control_hz": 100,
            "settle_s": settle, "steps": steps}


def _tool(motion_name, params, motion_s, prop="tamper", grasp="knob"):
    return {"id": "tool", "action": "use_tool", "hand": "right", "prop": prop, "grasp": grasp, "anchor": "tamp_on_basket",
            "motion": motion_name, "params": params, "motion_s": motion_s, "duration_s": sum(display.TOOL_PHASES.values()) + motion_s,
            "lift_m": 0.10, "mechanism": "assisted_grasp", "subject": "tamp_on_basket", "subject_kind": "place"}


def _handle(motion_name, params, motion_s):
    return {"id": "handle", "action": "handle_prop", "hand": "right", "prop": "jug", "grasp": "handle", "motion": motion_name,
            "params": params, "motion_s": motion_s, "duration_s": sum(display.TOOL_PHASES.values()) + motion_s,
            "mechanism": "assisted_grasp", "subject": "prop_home.jug", "subject_kind": "container"}


def _compile(base, steps):
    _, scene_info, device, rig, controls, grips = base
    return motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)


def _window(motion_s):
    return int(round(LEAD * 100)), int(round((LEAD + motion_s) * 100))


def test_tool_phases_budget():
    assert sum(display.TOOL_PHASES.values()) == pytest.approx(4.9)
    step = {"action": "use_tool", "t_start": 10.0, "motion_s": 1.5, "duration_s": 6.4, "t_end": 16.4}
    assert display._effective_time(step) == pytest.approx(10.0 + LEAD + 1.5)                  # the display switches when the motion ends


@needs_scenes
def test_press_down_dips_the_tool_and_returns_it_home(base):
    s = {"id": "tamp", "action": "use_tool", "hand": "right", "prop": "tamper", "grasp": "knob", "anchor": "tamp_on_basket", "motion": "press_down",
         "params": {"depth_m": 0.012, "hold_s": 0.6}, "motion_s": 1.2, "duration_s": 6.1, "lift_m": 0.10, "mechanism": "assisted_grasp",
         "subject": "tamp_on_basket", "subject_kind": "place"}                                       # the coffee scene's subject camera needs the kind
    tg = _compile(base, [s])
    tr = tg.prop_tracks["tamper"]
    home = np.asarray(base[1]["props_world"]["tamper"]["world_pos"], float)
    assert np.linalg.norm(tr[-1, :3] - home) < 1e-3 and np.allclose(tr[-1, 3:], tr[0, 3:], atol=1e-6)
    i_mid = int(round((1.2 + 0.4 + 1.2 + 0.6) * 100))
    assert tr[i_mid, 2] < tr[i_mid - 60, 2] - 0.008                                               # pressed down ≥ 8 mm
    above = np.asarray(base[1]["anchors_world"]["tamp_on_basket"]["position"], float) + [0.0, 0.0, 0.02]
    assert np.linalg.norm(tr[i_mid - 60, :3] - above) < 1e-3                                      # the base sits above_m over the anchor first
    assert tr[i_mid, 2] == pytest.approx(above[2] - 0.012, abs=1e-4)
    assert tg.ownership["prop.tamper"][i_mid] == motion.OWNER_ASSISTED and tg.ownership["prop.tamper"][-1] == motion.OWNER_NONE
    kinds = [(e["type"], e.get("prop")) for e in tg.events if e["type"] in ("attach", "detach")]
    assert kinds == [("attach", "tamper"), ("detach", "tamper")]


@needs_scenes
def test_tap_lifts_the_jug_twice_in_place(base):
    tg = _compile(base, [_handle("tap", {"lift_m": 0.03, "taps": 2}, 0.8)])
    tr = tg.prop_tracks["jug"]
    z = tr[:, 2]
    peaks = ((z[1:-1] > z[:-2]) & (z[1:-1] > z[2:]) & (z[1:-1] > z[0] + 0.02)).sum()
    assert peaks == 2 and np.linalg.norm(tr[-1] - tr[0]) < 1e-3
    assert np.ptp(tr[:, 0]) < 1e-6 and np.ptp(tr[:, 1]) < 1e-6 and z.max() == pytest.approx(z[0] + 0.03, abs=1e-4)   # in place: only z moves


@needs_scenes
def test_pour_tilt_deg_sets_the_tilt(base):
    s = {"id": "pour", "action": "pour", "hand": "right", "prop": "milk_carton", "grasp": "body", "over": "prop_home.jug", "over_z": 0.1,
         "lip_m": 0.036, "lip_h": 0.215, "pour_s": 2.0, "duration_s": 8.3, "lift_m": 0.12, "mechanism": "assisted_grasp", "tilt_deg": 45}

    def tilt_of(step):
        tg = _compile(base, [step])
        ev = next(e for e in tg.events if e["type"] == "step")
        i_g, i_h = int(round(ev["t_attach"] * 100)), int(round((ev["t_pour0"] + ev["t_pour1"]) / 2 * 100))
        q_g, q_h = tg.hand_R_quat[i_g], tg.hand_R_quat[i_h]
        return np.degrees(2 * np.arccos(min(1.0, abs(float(np.dot(q_g, q_h))))))

    assert tilt_of(s) == pytest.approx(45.0, abs=2.0)
    assert tilt_of({k: v for k, v in s.items() if k != "tilt_deg"}) == pytest.approx(70.0, abs=2.0)   # the default stays 70°


@needs_scenes
def test_stroke_moves_the_contact_back_and_forth_along_the_axis(base):
    strokes = 3
    tg = _compile(base, [_tool("stroke", {"axis": [1.0, 0.0, 0.0], "length_m": 0.08, "strokes": strokes}, strokes * 0.5)])
    tr = tg.prop_tracks["tamper"]
    i_m, i_w = _window(strokes * 0.5)
    centre = np.asarray(base[1]["anchors_world"]["tamp_on_basket"]["position"], float) + [0.0, 0.0, 0.02]
    x = tr[i_m:i_w + 1, 0] - centre[0]
    sgn = np.sign(np.diff(x))
    sgn = sgn[sgn != 0]
    assert (sgn[1:] != sgn[:-1]).sum() >= 2 * strokes
    assert x.max() == pytest.approx(0.04, abs=1e-3) and x.min() == pytest.approx(-0.04, abs=1e-3)   # centred on the anchor, ±length/2
    assert np.ptp(tr[i_m:i_w + 1, 1]) < 1e-6 and np.ptp(tr[i_m:i_w + 1, 2]) < 1e-6
    assert np.linalg.norm(tr[-1, :3] - tr[0, :3]) < 1e-3


@needs_scenes
def test_twist_turns_the_tool_about_the_anchor_and_back(base):
    tg = _compile(base, [_tool("twist", {"angle_rad": 0.8}, 0.8)])
    tr = tg.prop_tracks["tamper"]
    i_m, i_w = _window(0.8)
    rel = _yaw(tr[i_w]) * _yaw(tr[i_m]).inv()
    assert rel.as_rotvec() == pytest.approx([0.0, 0.0, 0.8], abs=0.02)                            # turned about world Z by angle_rad
    centre = np.asarray(base[1]["anchors_world"]["tamp_on_basket"]["position"], float) + [0.0, 0.0, 0.02]
    assert np.linalg.norm(tr[i_m:i_w + 1, :3] - centre, axis=1).max() < 1e-3                       # through the anchor (the base stays on it)
    assert np.linalg.norm(tr[-1, :3] - tr[0, :3]) < 1e-3 and np.allclose(tr[-1, 3:], tr[0, 3:], atol=1e-6)   # untwisted and home


def _yaw(pose):
    return R.from_quat(T.quat_wxyz_to_scipy(pose[3:]))


@needs_scenes
@pytest.mark.parametrize("kind", ["stir", "swirl"])
def test_circles_are_horizontal_and_turn_the_asked_turns(base, kind):
    if kind == "stir":
        tg, prop, r, turns, centre = (_compile(base, [_tool("stir", {"radius_m": 0.012, "turns": 3}, 1.8)]), "tamper", 0.012, 3,
                                      np.asarray(base[1]["anchors_world"]["tamp_on_basket"]["position"], float) + [0.0, 0.0, 0.02])
    else:
        tg, prop, r, turns, centre = (_compile(base, [_handle("swirl", {"radius_m": 0.015, "turns": 2}, 1.0)]), "jug", 0.015, 2,
                                      np.asarray(base[1]["props_world"]["jug"]["world_pos"], float))
    tr = tg.prop_tracks[prop]
    i_m, i_w = _window(turns * (0.6 if kind == "stir" else 0.5))
    d = tr[i_m:i_w + 1, :3] - centre
    assert np.abs(d[:, 2]).max() < 1e-6 and np.linalg.norm(d[:, :2], axis=1).max() == pytest.approx(r, abs=1e-4)
    ang = np.unwrap(np.arctan2(d[:, 1], d[:, 0])[np.linalg.norm(d[:, :2], axis=1) > r / 2])
    assert abs(ang[-1] - ang[0]) / (2 * np.pi) == pytest.approx(turns, abs=0.3)
    assert np.linalg.norm(tr[-1] - tr[0]) < 1e-3


@needs_scenes
def test_bad_motion_and_budget_fail_loudly(base):
    with pytest.raises(ValueError, match="motion"):
        _compile(base, [_handle("stroke", {"axis": [1, 0, 0], "length_m": 0.08, "strokes": 3}, 1.5)])
    with pytest.raises(ValueError, match="motion"):
        _compile(base, [_tool("spin", {}, 1.0)])
    bad = _tool("press_down", {"depth_m": 0.012, "hold_s": 0.6}, 1.2)
    bad["duration_s"] = 5.0
    with pytest.raises(ValueError, match="duration_s"):
        _compile(base, [bad])
    with pytest.raises(KeyError):
        _compile(base, [_tool("press_down", {"hold_s": 0.6}, 1.2)])


@needs_scenes
def test_a_level_on_a_use_tool_step_runs_over_the_press_not_the_step(base):
    """The tamp's puck-height level (coffee family set, Task 7) sinks while the tamper presses, not while it is carried, and stops
    when the tamper starts to rise (whole-plan review, Important 4): over the press_down's descent + hold, t_motion0 … t_motion0 +
    motion_s − ramp (ramp = (1.2 − 0.6) / 2 = 0.3 s)."""
    s = _tool("press_down", {"depth_m": 0.012, "hold_s": 0.6}, 1.2)
    s["level"] = [{"id": "fx_portafilter_grounds", "v0": 22.0, "v1": 18.0, "capacity": 22.0, "height_m": 0.022, "carries": [], "substance": "grounds"}]
    tg = _compile(base, [s])
    ev = next(e for e in tg.events if e["type"] == "step")
    lv = [e for e in tg.events if e["type"] == "level"]
    assert len(lv) == 1 and (lv[0]["v0"], lv[0]["v1"]) == (22.0, 18.0)
    assert lv[0]["t0"] == pytest.approx(ev["t_motion0"]) and lv[0]["t1"] == pytest.approx(ev["t_motion0"] + 0.9)
    assert ev["t_level1"] == pytest.approx(lv[0]["t1"]) and ev["t_motion1"] - lv[0]["t1"] == pytest.approx(0.3, abs=0.011)
    assert lv[0]["t0"] == pytest.approx(ev["t_start"] + LEAD, abs=0.011) and lv[0]["t1"] == pytest.approx(ev["t_start"] + LEAD + 0.9, abs=0.011)
    tr = tg.prop_tracks["tamper"]                                                 # the tamper is at full depth when the level ends
    i1, i_m = int(round(lv[0]["t1"] * 100)), int(round(ev["t_motion0"] * 100))
    assert tr[i1, 2] == pytest.approx(tr[i_m, 2] - 0.012, abs=2e-4) and tr[i1 + 15, 2] > tr[i1, 2] + 0.003


@needs_scenes
def test_a_pick_place_with_carries_moves_the_carried_prop_rigidly_with_the_carrier(base):
    """pick_place `carries` (Task 9 ruling 1): the cleaning disc resting in the portafilter's basket rides along when the portafilter is
    locked in (carry + the 0.8 rad lock twist): its offset to the carrier stays within 1 mm from grasp to release and it is left at the
    destination."""
    _, scene_info, device, rig, controls, grips = base
    step = {"id": "lock", "action": "pick_place", "hand": "right", "prop": "portafilter", "grasp": "handle", "place": "group_locked",
            "lift_m": 0.14, "duration_s": 4.5, "mechanism": "assisted_grasp", "twist_rad": 0.8, "carries": ["cleaning_disc"],
            "subject": "group_locked", "subject_kind": "place"}
    seq = dict(_seq([step]), initial_at={"cleaning_disc": "tamp_on_basket"})
    tg = motion.compile_sequence(seq, scene_info, device, rig, controls, grips)
    ev = next(e for e in tg.events if e["type"] == "step" and e["id"] == "lock")
    assert ev["carries"] == ["cleaning_disc"]
    pf, disc = tg.prop_tracks["portafilter"], tg.prop_tracks["cleaning_disc"]
    i_g, i_p = int(round(ev["t_attach"] * 100)), int(round(ev["t_detach"] * 100))
    rel = lambda j: R.from_quat(T.quat_wxyz_to_scipy(pf[j, 3:])).inv().apply(disc[j, :3] - pf[j, :3])
    r0 = rel(i_g)
    assert r0 == pytest.approx([0.0, 0.0, 0.045], abs=1e-3)                        # the disc sits on the basket
    assert max(np.linalg.norm(rel(j) - r0) for j in range(i_g, i_p + 1)) < 1e-3
    assert np.linalg.norm(disc[i_p, :3] - disc[i_g, :3]) > 0.2                       # it travelled with the portafilter
    locked = np.asarray(scene_info["anchors_world"]["group_locked"]["position"], float)
    assert np.linalg.norm(pf[-1, :3] - locked) < 1e-3 and np.allclose(disc[-1], disc[i_p], atol=1e-9)
    assert np.linalg.norm(disc[-1, :3] - (pf[-1, :3] + R.from_quat(T.quat_wxyz_to_scipy(pf[-1, 3:])).apply(r0))) < 1e-3
    assert tg.ownership["prop.cleaning_disc"][(i_g + i_p) // 2] == motion.OWNER_ASSISTED
    assert any(e["type"] == "carry" and e["prop"] == "cleaning_disc" and e["carrier"] == "portafilter" for e in tg.events)


@needs_scenes
def test_out_of_reach_is_a_typed_error_through_the_compile(base):
    """OutOfReach (a ValueError) for the lean solver's miss, kept typed when compile names the step; reach_error returns its message."""
    _, scene_info, device, rig, controls, grips = base
    with pytest.raises(motion.OutOfReach):
        motion._solve_lean(scene_info, [0.0, 2.0, 1.0], "R")
    far = {"id": "far", "action": "pour", "hand": "right", "prop": "jug", "grasp": "handle", "over": "sink_in", "over_z": 0.12,
           "lip_m": 0.05, "lip_h": 0.1, "pour_s": 1.0, "duration_s": 7.3, "lift_m": 0.12, "mechanism": "assisted_grasp",
           "subject": "sink_in", "subject_kind": "container"}
    with pytest.raises(motion.OutOfReach, match="step far"):
        motion.compile_sequence(_seq([far]), scene_info, device, rig, controls, grips)
    assert "out of reach" in motion.reach_error([far], "coffee_machine", scene_info)


@needs_scenes
def test_shift_above_and_tilt_place_and_tilt_the_tool_at_the_work(base):
    """use_tool's motion centre = the anchor + (shift_xy_m, above_m); tilt_rotvec tilts the held tool about its contact point through
    the motion and untilts it on the way back (whole-plan review, Critical 1: the grinder brush, handle up, into the throat)."""
    p = {"axis": [1.0, 0.0, 0.0], "length_m": 0.02, "strokes": 1, "shift_xy_m": [0.01, -0.02], "above_m": 0.005, "tilt_rotvec": [0.0, -0.5, 0.0]}
    tg = _compile(base, [_tool("stroke", p, 0.5)])
    tr = tg.prop_tracks["tamper"]
    i_m, i_w = _window(0.5)
    centre = np.asarray(base[1]["anchors_world"]["tamp_on_basket"]["position"], float) + [0.01, -0.02, 0.005]
    assert np.linalg.norm(tr[i_m, :3] - centre) < 1e-3 and np.linalg.norm(tr[i_w, :3] - centre) < 1e-3
    assert np.abs(tr[i_m:i_w + 1, 2] - centre[2]).max() < 1e-4 and np.ptp(tr[i_m:i_w + 1, 0]) == pytest.approx(0.02, abs=1e-3)
    for j in (i_m, (i_m + i_w) // 2, i_w):
        rel = _yaw(tr[j]) * _yaw(tr[0]).inv()
        assert rel.as_rotvec() == pytest.approx([0.0, -0.5, 0.0], abs=0.01)
    assert np.linalg.norm(tr[-1, :3] - tr[0, :3]) < 1e-3 and np.allclose(tr[-1, 3:], tr[0, 3:], atol=1e-6)   # untilted and home
    with pytest.raises(NotImplementedError, match="tilt_rotvec"):
        _compile(base, [_handle("tap", {"lift_m": 0.03, "taps": 2, "tilt_rotvec": [0.0, 0.1, 0.0]}, 0.8)])
