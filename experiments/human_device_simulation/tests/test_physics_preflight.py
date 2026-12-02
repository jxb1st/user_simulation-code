import mujoco
import numpy as np
import pytest

from device_video import physics


def test_positive_press_moves_button():
    arr = physics.run_button_test()
    assert arr["button_q"].min() <= -0.002          # at least 2 mm of 4 mm travel
    assert arr["ncon"].max() >= 1


def test_negative_control_button_static():
    arr = physics.run_button_test(x_offset_m=0.06)
    assert np.abs(arr["button_q"]).max() < 1e-4
    assert arr["ncon"].max() == 0


def test_button_returns_after_release():
    arr = physics.run_button_test()
    assert abs(arr["button_q"][-1]) < 2e-4 and arr["ncon"][-1] == 0


def test_control_rate_timestamps():
    arr = physics.run_button_test(duration_s=0.5)
    dt = np.diff(arr["time"])
    assert np.allclose(dt, 0.01, atol=1e-6) and len(arr["time"]) == 50


def test_missing_name_raises():
    model = mujoco.MjModel.from_xml_string(physics.BUTTON_TEST_XML)
    with pytest.raises(KeyError, match="no_such_body"):
        physics.require_id(model, mujoco.mjtObj.mjOBJ_BODY, "no_such_body")


def test_button_contact_test_writes_evidence(tmp_path):
    summary = physics.button_contact_test(tmp_path)
    assert summary["pass"] is True
    for name in ("positive.npz", "negative.npz", "model.xml", "summary.json"):
        assert (tmp_path / name).exists()
    assert summary["positive"]["min_button_q_m"] <= -0.002
    assert summary["negative"]["max_abs_button_q_m"] < 1e-4


def test_summary_params_come_from_model(tmp_path):
    summary = physics.button_contact_test(tmp_path)
    model = mujoco.MjModel.from_xml_string(physics.BUTTON_TEST_XML)
    jid = physics.require_id(model, mujoco.mjtObj.mjOBJ_JOINT, "button_slide")
    bid = physics.require_id(model, mujoco.mjtObj.mjOBJ_BODY, "button")
    p = summary["params"]
    assert p["spring_stiffness_n_per_m"] == float(model.jnt_stiffness[jid])
    assert p["damping_n_s_per_m"] == float(model.dof_damping[model.jnt_dofadr[jid]])
    assert p["button_mass_kg"] == float(model.body_mass[bid])
    assert p["button_range_m"] == [float(v) for v in model.jnt_range[jid]]
    assert p["physics_hz"] == 600 and p["control_hz"] == 100
    assert summary["positive"]["samples"] == int(round(p["duration_s"] * p["control_hz"]))


def test_non_mocap_body_rejected():
    model = mujoco.MjModel.from_xml_string(physics.BUTTON_TEST_XML)
    with pytest.raises(ValueError, match="mocap"):
        physics.require_mocap_id(model, "button")
