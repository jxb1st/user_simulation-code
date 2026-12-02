import copy
import json

import numpy as np
import pytest

from device_video import physics, scene


@pytest.fixture(scope="module")
def microwave():
    _, dev = scene.load("microwave")
    return dev


def _press_trajectory(dev, hz=100, lateral=(0.0, 0.0), depth=0.004, standoff=0.06):
    """Synthetic index-fingertip centre trajectory in the DEVICE frame: approach the START key face, press, hold, retreat."""
    part = dev["parts"]["start_button"]
    face = np.asarray(dev["anchors"]["start_button_face"]["position_m"], dtype=float)
    normal = np.asarray(dev["anchors"]["start_button_face"]["normal_world"], dtype=float)
    r = physics.FINGERTIP_RADIUS_M
    start = face + normal * standoff
    contact = face + normal * r                      # sphere centre at first contact
    pressed = contact - normal * depth
    seg = []
    for a, b, n in ((start, contact, 60), (contact, pressed, 30), (pressed, pressed, 40), (pressed, start, 60)):
        u = np.linspace(0, 1, n, endpoint=False)[:, None]
        seg.append(a + (b - a) * u)
    traj = np.vstack(seg + [start[None, :]])
    traj = traj + np.array([lateral[0], 0.0, lateral[1]])
    t = np.arange(len(traj)) / hz
    return t, traj


def test_build_device_mjcf_compiles_and_has_the_key_joint(microwave):
    xml = physics.build_device_mjcf(microwave, "start_button")
    import mujoco
    model = mujoco.MjModel.from_xml_string(xml)
    jid = physics.require_id(model, mujoco.mjtObj.mjOBJ_JOINT, "start_button")
    assert model.jnt_type[jid] == mujoco.mjtJoint.mjJNT_SLIDE
    assert np.allclose(model.jnt_range[jid], microwave["parts"]["start_button"]["joint_range_m"])
    assert model.jnt_stiffness[jid] == microwave["parts"]["start_button"]["physics"]["spring_n_per_m"]
    physics.require_mocap_id(model, "fingertip")


def test_run_device_positive_press(microwave, tmp_path):
    t, traj = _press_trajectory(microwave)
    s = physics.run_device(microwave, "start_button", t, traj, tmp_path, interval=(0.6, 1.3))
    assert s["positive"]["min_or_max_travel_m"] >= 0.002 and s["positive"]["max_ncon"] >= 1
    assert s["checks"]["contact_seen"] and s["checks"]["travel_ge_min"] and s["checks"]["returns_after_release"]
    assert (tmp_path / "state.npz").exists() and (tmp_path / "model.xml").exists() and (tmp_path / "negative" / "state.npz").exists()
    st = np.load(tmp_path / "state.npz")
    assert np.allclose(st["t"], t + 0.01) and np.allclose(st["t_control"], t) and len(st["q"]) == len(t)
    assert s["params"]["spring_n_per_m"] == microwave["parts"]["start_button"]["physics"]["spring_n_per_m"]


def test_run_device_negative_control_has_no_response(microwave, tmp_path):
    t, traj = _press_trajectory(microwave)
    s = physics.run_device(microwave, "start_button", t, traj, tmp_path, interval=(0.6, 1.3))
    assert s["negative"]["max_abs_travel_m"] < 1e-4 and s["negative"]["max_ncon"] == 0
    assert s["checks"]["negative_no_motion"] and s["checks"]["negative_no_contact"] and s["pass"] is True


def test_run_device_miss_is_reported_not_faked(microwave, tmp_path):
    t, traj = _press_trajectory(microwave, lateral=(0.0, 0.03))     # 3 cm above the key: misses it
    s = physics.run_device(microwave, "start_button", t, traj, tmp_path, interval=(0.6, 1.3))
    assert s["checks"]["contact_seen"] is False and s["pass"] is False


def test_world_to_device_transform_roundtrip(microwave):
    sc, dev = scene.load("microwave")
    pos, quat = scene.device_world_transform(sc, dev)
    p_dev = np.array([[0.257, -0.2008, -0.1375]])
    p_world = physics.device_to_world(p_dev, pos, quat)
    back = physics.world_to_device(p_world, pos, quat)
    assert np.allclose(back, p_dev, atol=1e-12)
    assert np.allclose(p_world[0], np.asarray(pos) + p_dev[0])                   # yaw 0 → pure translation


def test_state_time_is_simulation_time_after_stepping(microwave, tmp_path):
    t, traj = _press_trajectory(microwave)
    s = physics.run_device(microwave, "start_button", t, traj, tmp_path, interval=(0.6, 1.3))
    st = np.load(tmp_path / "state.npz")
    assert np.allclose(st["t"], t + 0.01)                   # state recorded after the control step (spec: times are real)
    assert np.allclose(np.load(tmp_path / "controls.npz")["t"], t)
    assert s["params"]["solref_limit"][0] >= 2 * s["params"]["timestep_s"] - 1e-12   # not silently clamped by refsafe
    assert "solimp_limit" in s["params"]


def test_part_thresholds_come_from_the_adapter(microwave, tmp_path):
    t, traj = _press_trajectory(microwave)
    s = physics.run_device(microwave, "start_button", t, traj, tmp_path, interval=(0.6, 1.3))
    ph = microwave["parts"]["start_button"]["physics"]
    assert s["thresholds"] == {"min_travel_m": ph["min_travel_m"], "max_penetration_m": ph["max_penetration_m"],
                               "activation_m": ph["activation_m"]}
    assert ph["max_penetration_m"] < microwave["parts"]["start_button"]["joint_range_m"][1]


def test_printer_ok_key_builds_and_presses(tmp_path):
    _, dev = scene.load("printer")
    xml = physics.build_device_mjcf(dev, "ok_button")
    import mujoco
    mujoco.MjModel.from_xml_string(xml)
    part = dev["parts"]["ok_button"]
    face = np.asarray(dev["anchors"]["ok_button_face"]["position_m"], float)
    normal = np.asarray(part["face_normal_world"], float)
    r = physics.FINGERTIP_RADIUS_M
    start, contact = face + normal * 0.05, face + normal * r
    pressed = contact - normal * 0.002                      # full 2 mm travel commanded; the limit stops the key
    seg = [a + (b - a) * np.linspace(0, 1, n, endpoint=False)[:, None] for a, b, n in ((start, contact, 50), (contact, pressed, 30), (pressed, pressed, 40), (pressed, start, 50))]
    traj = np.vstack(seg + [start[None, :]])
    t = np.arange(len(traj)) / 100
    s = physics.run_device(dev, "ok_button", t, traj, tmp_path, interval=(0.5, 1.2))
    assert s["checks"]["contact_seen"] and s["checks"]["travel_ge_min"] and s["pass"] is True


def test_inconsistent_face_normal_rejected(microwave):
    bad = copy.deepcopy(microwave)
    bad["parts"]["start_button"]["face_normal_world"] = [0.0, 1.0, 0.0]        # same direction as the press → nonsense
    with pytest.raises(ValueError, match="face_normal"):
        physics.build_device_mjcf(bad, "start_button")
