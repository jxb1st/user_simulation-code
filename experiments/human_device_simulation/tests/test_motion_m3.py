"""M3 primitives: pull/push/rotate on device parts (assisted), pick_place of props with attachments, two hands."""
import copy
from pathlib import Path

import numpy as np
import pytest

from device_video import motion

SCENE_DIR = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_microwave")


@pytest.fixture(scope="module")
def base():
    seq, scene_info, device, rig, controls, grips = motion.load_inputs("microwave_press", SCENE_DIR)
    assert "props_world" in scene_info and "bowl" in scene_info["props_world"], "rebuild the scene with props first"
    return seq, scene_info, device, rig, controls, grips


def _seq(steps, settle=0.15):
    return {"sequence_id": "m3_test", "seed": 1, "scene": "microwave", "device": "microwave", "control_hz": 100,
            "settle_s": settle, "steps": steps}


DOOR_OPEN = [
    {"id": "settle", "action": "idle", "duration_s": 0.5},
    {"id": "reach", "action": "reach", "hand": "left", "target": "door_handle", "grip": "handle_wrap", "duration_s": 1.5, "standoff_m": 0.06},
    {"id": "align", "action": "pregrasp", "hand": "left", "target": "door_handle", "grip": "handle_wrap", "duration_s": 0.5, "standoff_m": 0.0},
    {"id": "open", "action": "pull", "hand": "left", "part": "door", "anchor": "door_handle", "grip": "handle_wrap", "to": -1.2,
     "duration_s": 2.0, "mechanism": "assisted_grasp"},
    {"id": "let_go", "action": "release", "hand": "left", "target": "door_handle", "standoff_m": 0.05, "duration_s": 0.5},
    {"id": "back", "action": "retreat", "hand": "left", "duration_s": 1.0},
]


def test_pull_hand_follows_handle(base):
    seq, scene_info, device, rig, controls, grips = base
    tg = motion.compile_sequence(_seq(DOOR_OPEN), scene_info, device, rig, controls, grips)
    ev = {e["id"]: e for e in tg.events if e["type"] == "step"}
    i_end = int(round(ev["open"]["t_end"] * 100))
    i_start = int(round(ev["open"]["t_start"] * 100))
    track = tg.device_tracks["door"]
    assert abs(track[i_end] - (-1.2)) < 1e-9 and track[i_start] == 0.0 and np.all(np.diff(track[i_start:i_end + 1]) <= 1e-12)
    handle_end = motion.anchor_on_part(scene_info, "door_handle", "door", -1.2)
    assert np.allclose(tg.contact_goal_L[i_end], handle_end["position"], atol=1e-6)      # the grasped point follows the handle
    assert tg.ownership["device.door"][i_start + 5] == motion.OWNER_ASSISTED
    assert tg.ownership["device.door"][i_end + 20] == motion.OWNER_NONE                  # released: door stays, no owner
    assert track[-1] == -1.2                                                             # the door stays open after release
    attach = [e for e in tg.events if e["type"] == "attach"]
    detach = [e for e in tg.events if e["type"] == "detach"]
    assert attach[0]["part"] == "door" and attach[0]["hand"] == "left" and abs(attach[0]["t"] - ev["open"]["t_start"]) < 1e-9
    assert detach[0]["part"] == "door" and abs(detach[0]["t"] - ev["open"]["t_end"]) < 1e-9


def test_anchor_on_part_hinge_and_slide(base):
    _, scene_info, device, _, _, _ = base
    a0 = motion.anchor_on_part(scene_info, "door_handle", "door", 0.0)
    assert np.allclose(a0["position"], scene_info["anchors_world"]["door_handle"]["position"])
    pivot = np.asarray(scene_info["pivots_world"]["door"]["pivot"])
    a1 = motion.anchor_on_part(scene_info, "door_handle", "door", -np.pi / 2)
    axis = np.asarray(scene_info["pivots_world"]["door"]["axis"])
    r0, r1 = np.asarray(a0["position"]) - pivot, np.asarray(a1["position"]) - pivot
    r0p, r1p = r0 - (r0 @ axis) * axis, r1 - (r1 @ axis) * axis                             # components perpendicular to the hinge
    assert abs(np.linalg.norm(r0) - np.linalg.norm(r1)) < 1e-9 and abs(r0p @ r1p) < 1e-6    # rotated 90° about the hinge
    assert abs(r0 @ axis - r1 @ axis) < 1e-9                                               # axial component unchanged
    b = motion.anchor_on_part(scene_info, "start_button_face", "start_button", 0.003)
    assert np.allclose(np.asarray(b["position"]) - scene_info["anchors_world"]["start_button_face"]["position"], [0, 0.003, 0], atol=1e-9)


def test_rotate_knob_turns_the_hand(base):
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "reach", "action": "reach", "hand": "right", "target": "timer_knob_grip", "grip": "pinch", "duration_s": 1.2, "standoff_m": 0.05},
             {"id": "align", "action": "pregrasp", "hand": "right", "target": "timer_knob_grip", "grip": "pinch", "duration_s": 0.4, "standoff_m": 0.0},
             {"id": "turn", "action": "rotate", "hand": "right", "part": "timer_knob", "anchor": "timer_knob_grip", "grip": "pinch", "to": 1.2,
              "duration_s": 1.0, "mechanism": "assisted_grasp"},
             {"id": "let_go", "action": "release", "hand": "right", "target": "timer_knob_grip", "standoff_m": 0.05, "duration_s": 0.4}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    ev = {e["id"]: e for e in tg.events if e["type"] == "step"}
    i0, i1 = int(round(ev["turn"]["t_start"] * 100)), int(round(ev["turn"]["t_end"] * 100))
    assert abs(tg.device_tracks["timer_knob"][i1] - 1.2) < 1e-9
    q0, q1 = tg.hand_R_quat[i0], tg.hand_R_quat[i1]
    ang = 2 * np.arccos(min(1.0, abs(float(np.dot(q0, q1)))))
    assert abs(ang - 1.2) < 1e-3                                       # the wrist rotates with the knob


def test_pick_place_object_pose_continuous_and_placed(base):
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "pick", "action": "pick_place", "hand": "left", "prop": "bowl", "grasp": "side_wrap_left", "place": "cavity_place",
              "lift_m": 0.08, "duration_s": 4.0, "mechanism": "assisted_grasp"},
             {"id": "back", "action": "retreat", "hand": "left", "duration_s": 1.0}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    pose = tg.prop_tracks["bowl"]                                         # (N, 7): pos + quat wxyz, planned world pose
    assert pose.shape[1] == 7 and np.all(np.isfinite(pose))
    jumps = np.linalg.norm(np.diff(pose[:, :3], axis=0), axis=1)
    assert jumps.max() < 0.02                                             # ≤ 2 m/s: no teleport at attach/detach
    place = np.asarray(scene_info["anchors_world"]["cavity_place"]["position"])
    assert np.allclose(pose[-1, :3], place, atol=1e-6)                   # bottom centre on the turntable
    assert np.allclose(pose[0, :3], scene_info["props_world"]["bowl"]["world_pos"])
    ev = [e for e in tg.events if e["type"] in ("attach", "detach")]
    assert [e["type"] for e in ev] == ["attach", "detach"] and ev[0]["prop"] == "bowl"
    i_att, i_det = int(round(ev[0]["t"] * 100)), int(round(ev[1]["t"] * 100))
    assert tg.ownership["prop.bowl"][i_att + 10] == motion.OWNER_ASSISTED and tg.ownership["prop.bowl"][i_det + 10] == motion.OWNER_NONE
    assert pose[i_att:i_det, 2].max() >= place[2] + 0.07                   # lifted during transport


def test_attach_requires_proximity(base):
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "grab", "action": "attach", "hand": "right", "prop": "bowl", "grasp": "side_wrap_right"}]
    with pytest.raises(ValueError, match="proximity"):
        motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)


def test_compile_error_names_the_step(base):
    """A compile failure says which step (id and action) could not be executed, so a long sequence can be debugged."""
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "grab", "action": "attach", "hand": "right", "prop": "bowl", "grasp": "side_wrap_right"}]
    with pytest.raises(ValueError, match=r"step grab \(attach\).*proximity"):
        motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)


def test_state_fx_events(base):
    """A step's `state_fx` list becomes persistent state events at the step's end: show ids, and clears for "-id" entries."""
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.5, "state_fx": ["fx_cup_fill_1", "-fx_cup_crema"]},
             {"id": "pause", "action": "idle", "duration_s": 0.3}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    ev = [e for e in tg.events if e["type"] == "state_fx"]
    assert ev == [{"type": "state_fx", "id": "fx_cup_fill_1", "group": "fx_cup_fill", "t": 0.5, "mechanism": "illustrative_effect"},
                  {"type": "state_fx", "clear": "fx_cup_crema", "t": 0.5, "mechanism": "illustrative_effect"}]


def test_pick_place_twist(base):
    """A pick_place with `twist_rad` turns the carried prop about the vertical by that angle over the end of the carry (the portafilter's
    lock); a negative twist is applied at the start of the carry (the unlock)."""
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "move", "action": "pick_place", "hand": "left", "prop": "bowl", "grasp": "side_wrap_left", "place": "cavity_place", "lift_m": 0.08,
              "duration_s": 4.0, "mechanism": "assisted_grasp", "twist_rad": 0.8},
             {"id": "back", "action": "retreat", "hand": "left", "duration_s": 1.0}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    ev = next(e for e in tg.events if e["type"] == "step" and e["id"] == "move")
    i_att, i_det = int(round(ev["t_attach"] * 100)), int(round(ev["t_detach"] * 100))
    pose = tg.prop_tracks["bowl"]
    q0, q1 = pose[i_att][3:], pose[i_det][3:]
    yaw = (motion._rot(q1) * motion._rot(q0).inv()).as_rotvec()
    assert abs(yaw[2] - 0.8) < 0.05 and abs(yaw[0]) < 0.1 and abs(yaw[1]) < 0.1                  # turned 0.8 rad about the vertical
    place = np.asarray(scene_info["anchors_world"]["cavity_place"]["position"])
    assert np.allclose(pose[-1, :3], place, atol=1e-6) and np.linalg.norm(np.diff(pose[:, :3], axis=0), axis=1).max() < 0.02   # still placed, no jump
    assert ev["twist_rad"] == pytest.approx(0.8)


def test_pick_place_unlock_twist_turns_at_the_start_of_the_carry_and_stays(base):
    """A negative twist (the unlock) turns the prop over the first fifth of the carry and the turn stays: the prop is set down at its
    grasp yaw + twist (plan 3 Task 1 debug: the locked-in portafilter, +0.8, lands home at yaw 0; from 2026-10-18 the twist was undone
    over the carry, a workaround for start states that put the portafilter in the group head without its lock twist). The lean is
    solved for where the twisted hand ends. −0.4 rad: the bowl turned by −0.5 or more is out of the left arm's reach at the cavity."""
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "move", "action": "pick_place", "hand": "left", "prop": "bowl", "grasp": "side_wrap_left", "place": "cavity_place", "lift_m": 0.08,
              "duration_s": 4.0, "mechanism": "assisted_grasp", "twist_rad": -0.4},
             {"id": "back", "action": "retreat", "hand": "left", "duration_s": 1.0}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    ev = next(e for e in tg.events if e["type"] == "step" and e["id"] == "move")
    i_att, i_det = int(round(ev["t_attach"] * 100)), int(round(ev["t_detach"] * 100))
    i_mid = int(round((ev["t_start"] + 0.55 * 4.0) * 100))                      # just after the first fifth of the carry
    pose = tg.prop_tracks["bowl"]
    yaw_mid = (motion._rot(pose[i_mid][3:]) * motion._rot(pose[i_att][3:]).inv()).as_rotvec()[2]
    yaw_end = (motion._rot(pose[i_det][3:]) * motion._rot(pose[i_att][3:]).inv()).as_rotvec()[2]
    assert abs(yaw_mid + 0.4) < 0.05                                               # unlocked
    assert abs(yaw_end + 0.4) < 1e-6                                               # and still turned at the place
    place = np.asarray(scene_info["anchors_world"]["cavity_place"]["position"])
    assert np.allclose(pose[-1, :3], place, atol=1e-6) and np.linalg.norm(np.diff(pose[:, :3], axis=0), axis=1).max() < 0.02


def test_pick_place_refuses_a_twist_that_swings_the_hand_beyond_the_arm(base):
    """The reach is checked on the twisted samples too (plan 3 Task 1 debug, job 374229): the bowl turned −0.8 at the cavity puts the
    left hand out of reach — refused at compile time (OutOfReach), not left to Blender's IK."""
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "move", "action": "pick_place", "hand": "left", "prop": "bowl", "grasp": "side_wrap_left", "place": "cavity_place", "lift_m": 0.08,
              "duration_s": 4.0, "mechanism": "assisted_grasp", "twist_rad": -0.8}]
    with pytest.raises(motion.OutOfReach, match="out of reach of the L arm"):
        motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)


def test_support_hand_has_no_object_ownership(base):
    seq, scene_info, device, rig, controls, grips = base
    steps = [{"id": "settle", "action": "idle", "duration_s": 0.3},
             {"id": "right_reach", "action": "reach", "hand": "right", "target": "door_handle", "grip": "open", "duration_s": 1.0, "standoff_m": 0.1, "overlap": True},
             {"id": "pick", "action": "pick_place", "hand": "left", "prop": "bowl", "grasp": "side_wrap_left", "place": "cavity_place",
              "lift_m": 0.08, "duration_s": 4.0, "mechanism": "assisted_grasp"}]
    tg = motion.compile_sequence(_seq(steps), scene_info, device, rig, controls, grips)
    own = tg.ownership
    assert set(np.unique(own["prop.bowl"])) <= {motion.OWNER_NONE, motion.OWNER_ASSISTED}
    assert np.all(own["hand_L"] == motion.OWNER_KINEMATIC) and np.all(own["hand_R"] == motion.OWNER_KINEMATIC)
    att = next(e for e in tg.events if e["type"] == "attach")
    assert att["hand"] == "left"                                          # the only object owner is the grasping hand
    assert np.linalg.norm(np.diff(tg.hand_R_pos, axis=0), axis=1).max() > 0   # the right hand did move (reach ran)
