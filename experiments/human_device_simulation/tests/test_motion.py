import copy
import json
from pathlib import Path

import numpy as np
import pytest

from device_video import motion

SCENE_DIR = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_microwave")


@pytest.fixture(scope="module")
def inputs():
    assert (SCENE_DIR / "scene.json").exists(), "run `python -m device_video build --scene microwave` first"
    return motion.load_inputs("microwave_press", SCENE_DIR)


def test_min_jerk_endpoints_and_zero_velocity():
    assert motion.min_jerk(0.0) == 0.0 and motion.min_jerk(1.0) == 1.0
    assert abs(motion.min_jerk(0.001) - 0.0) < 1e-6 and abs(motion.min_jerk(0.999) - 1.0) < 1e-6   # zero end velocity
    u = np.linspace(0, 1, 11)
    assert np.all(np.diff(motion.min_jerk(u)) >= 0)


def test_compile_representative_sequence_duration(inputs):
    tg = motion.compile_sequence(*inputs)
    assert 10.0 <= tg.total_s <= 15.0
    assert len(tg.t) == int(round(tg.total_s * 100)) + 1 and abs(tg.t[1] - 0.01) < 1e-9 and tg.t[0] == 0.0
    for name in ("hand_R_pos", "hand_R_quat", "curl_R", "look_pos", "root_offset", "spine_pitch", "fingertip_R_goal"):
        assert len(getattr(tg, name)) == len(tg.t), name


def test_quaternion_continuity(inputs):
    tg = motion.compile_sequence(*inputs)
    q = tg.hand_R_quat
    assert np.allclose(np.linalg.norm(q, axis=1), 1.0, atol=1e-9)
    assert np.all(np.sum(q[1:] * q[:-1], axis=1) >= 0.0)
    step = np.linalg.norm(np.diff(tg.hand_R_pos, axis=0), axis=1)
    assert step.max() < 0.02                                   # < 2 cm per 10 ms control step (bounded speed)


def test_unreachable_anchor_rejected(inputs):
    seq, scene_info, device, rig, controls, grips = inputs
    far = copy.deepcopy(scene_info)
    far["anchors_world"]["start_button_face"]["position"][1] += 1.0
    with pytest.raises(ValueError, match="reach"):
        motion.compile_sequence(seq, far, device, rig, controls, grips)


def test_same_hand_steps_serialized(inputs):
    seq, scene_info, device, rig, controls, grips = inputs
    bad = copy.deepcopy(seq)
    bad["steps"].insert(3, {"id": "second", "action": "reach", "hand": "right", "target": "door_handle",
                            "grip": "handle_wrap", "duration_s": 1.0, "overlap": True, "mechanism": "kinematic"})
    with pytest.raises(ValueError, match="same hand"):
        motion.compile_sequence(bad, scene_info, device, rig, controls, grips)


def test_press_depth_beyond_face(inputs):
    seq, scene_info, device, rig, controls, grips = inputs
    tg = motion.compile_sequence(*inputs)
    ev = {e["id"]: e for e in tg.events if e["type"] == "step"}
    face = np.asarray(scene_info["anchors_world"]["start_button_face"]["position"])
    normal = np.asarray(scene_info["anchors_world"]["start_button_face"]["normal"])
    depth = next(s for s in seq["steps"] if s["id"] == "press")["depth_m"]
    k = int(round((ev["press"]["t_hold_start"] + 0.1) * 100))
    assert np.allclose(tg.fingertip_R_goal[k], face - normal * depth, atol=1e-6)
    assert tg.ownership["device.start_button"][k] == motion.OWNER_PHYSICS


def test_contact_interval_joint_is_nan(inputs):
    tg = motion.compile_sequence(*inputs)
    ev = {e["id"]: e for e in tg.events if e["type"] == "step"}
    i0, i1 = int(round(ev["press"]["t_start"] * 100)), int(round(ev["press"]["t_end"] * 100))
    track = tg.device_tracks["start_button"]
    assert np.all(np.isnan(track[i0:i1 + 1])) and np.all(track[:i0] == 0.0) and np.all(track[i1 + 1:] == 0.0)


def test_lean_brings_target_within_reach(inputs):
    seq, scene_info, device, rig, controls, grips = inputs
    far = copy.deepcopy(scene_info)
    far["anchors_world"]["start_button_face"]["position"][1] += 0.14      # beyond the straight-arm wrist reach
    tg = motion.compile_sequence(seq, far, device, rig, controls, grips)
    assert tg.spine_pitch.max() > 0.05                         # a torso lean was needed and authored
    ev = {e["id"]: e for e in tg.events if e["type"] == "step"}
    k = int(round(ev["press"]["t_hold_start"] * 100))
    shoulder = motion.shoulder_estimate(far, tg.root_offset[k], tg.spine_pitch[k])
    assert np.linalg.norm(tg.hand_R_pos[k] - shoulder) <= motion.REACH_FRACTION * far["arm_length_R_m"] + 1e-6
    assert tg.spine_pitch[-1] == 0.0 and np.allclose(tg.root_offset[-1], 0.0)   # retreat relaxes the lean


def test_lean_stays_modest_for_the_start_key(inputs):
    tg = motion.compile_sequence(*inputs)
    assert tg.spine_pitch.max() <= 0.25                        # a slight lean at most from the production stance
    assert np.all(np.abs(np.diff(tg.spine_pitch)) < 0.01)      # smooth (no lean jumps between samples)


def test_save_and_load_roundtrip(inputs, tmp_path):
    tg = motion.compile_sequence(*inputs)
    tg.save(tmp_path / "targets")
    back = motion.Targets.load(tmp_path / "targets")
    assert np.allclose(back.hand_R_pos, tg.hand_R_pos) and back.events == tg.events
    assert (tmp_path / "targets_schema.json").exists()


# Blender measurements on the kitchen_coffee_machine rig (2026-10-18): the spine bones at rest (base first) and the right shoulder,
# then the shoulder's world position after bake_targets.py applied a 0.43 rad spine pitch (and, second case, a 5 cm root shift).
COFFEE_RIG = {"human_world_matrix": [[-1.0, 0.0, 0.0, 0.06], [0.0, -1.0, 0.0, -0.24], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
              "spine_base_world_rest": [0.06, -0.233, 0.944], "shoulder_R_world": [0.2453, -0.2213, 1.4103],
              "spine_chain_world_rest": [[[0.06, -0.233, 0.944], [0.06, -0.268, 1.03]], [[0.06, -0.268, 1.03], [0.06, -0.257, 1.101]],
                                         [[0.06, -0.257, 1.101], [0.06, -0.262, 1.169]], [[0.06, -0.262, 1.169], [0.06, -0.281, 1.312]],
                                         [[0.06, -0.281, 1.312], [0.06, -0.23, 1.513]]]}


def test_shoulder_estimate_follows_the_distributed_spine_pitch():
    # the rig spreads spine_pitch over its five spine bones, so the shoulder travels far less than a single pivot at the hip would move it
    est = motion.shoulder_estimate(COFFEE_RIG, np.zeros(3), 0.43)
    assert np.linalg.norm(est - np.array([0.2453, -0.0998, 1.3735])) < 0.002
    est = motion.shoulder_estimate(COFFEE_RIG, np.array([0.0, 0.05, 0.0]), 0.43)
    assert np.linalg.norm(est - np.array([0.2453, -0.0495, 1.3733])) < 0.002


def test_shoulder_estimate_requires_the_spine_chain():
    old = {k: v for k, v in COFFEE_RIG.items() if k != "spine_chain_world_rest"}
    with pytest.raises(KeyError, match="assemble_scene"):
        motion.shoulder_estimate(old, np.zeros(3), 0.1)


def test_targets_roundtrip_keeps_the_camera_track(tmp_path):
    """Plan 1 Task 6: cam_pos / cam_look (subject camera) survive save / load; absent arrays stay None."""
    import numpy as np
    from device_video.motion import Targets
    n = 5
    z = np.zeros((n, 3)); q = np.tile([1.0, 0, 0, 0], (n, 1))
    tg = Targets(t=np.arange(n) / 100, hand_R_pos=z, hand_R_quat=q, hand_L_pos=z, hand_L_quat=q, curl_R=np.zeros((n, 5)), thumb_abd_R=np.zeros(n),
                 curl_L=np.zeros((n, 5)), thumb_abd_L=np.zeros(n), look_pos=z, root_offset=z, spine_pitch=np.zeros(n), fingertip_R_goal=z,
                 fingertip_L_goal=z, contact_goal_R=z, contact_goal_L=z, device_tracks={}, prop_tracks={}, ownership={}, events=[], total_s=0.04,
                 meta={"control_hz": 100}, cam_pos=np.ones((n, 3)), cam_look=np.full((n, 3), 2.0))
    tg.save(tmp_path / "targets")
    back = Targets.load(tmp_path / "targets")
    assert back.cam_pos is not None and back.cam_pos[3, 1] == 1.0 and back.cam_look[0, 2] == 2.0
    tg.cam_pos = tg.cam_look = None
    tg.save(tmp_path / "t2"); assert Targets.load(tmp_path / "t2").cam_pos is None


def test_targets_roundtrip_keeps_the_ego_gaze_stream(tmp_path):
    """First-person gaze (2026-10-21): ego_look (N, 3) survives save / load as an optional array, like cam_pos."""
    import numpy as np
    from device_video.motion import Targets
    n = 5
    z = np.zeros((n, 3)); q = np.tile([1.0, 0, 0, 0], (n, 1))
    tg = Targets(t=np.arange(n) / 100, hand_R_pos=z, hand_R_quat=q, hand_L_pos=z, hand_L_quat=q, curl_R=np.zeros((n, 5)), thumb_abd_R=np.zeros(n),
                 curl_L=np.zeros((n, 5)), thumb_abd_L=np.zeros(n), look_pos=z, root_offset=z, spine_pitch=np.zeros(n), fingertip_R_goal=z,
                 fingertip_L_goal=z, contact_goal_R=z, contact_goal_L=z, device_tracks={}, prop_tracks={}, ownership={}, events=[], total_s=0.04,
                 meta={"control_hz": 100}, ego_look=np.full((n, 3), 3.0))
    tg.save(tmp_path / "targets")
    back = Targets.load(tmp_path / "targets")
    assert back.ego_look is not None and back.ego_look[4, 2] == 3.0 and back.cam_pos is None
    tg.ego_look = None
    tg.save(tmp_path / "t2"); assert Targets.load(tmp_path / "t2").ego_look is None


def test_compiled_sequence_without_subjects_has_the_body_gaze_as_ego_look(inputs):
    tg = motion.compile_sequence(*inputs)
    assert tg.ego_look is not None and tg.ego_look.shape == tg.look_pos.shape
    assert np.allclose(tg.ego_look, tg.look_pos)
