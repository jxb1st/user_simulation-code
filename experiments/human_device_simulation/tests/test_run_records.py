import json

import numpy as np
import pytest

from device_video import run as run_mod


def test_inputs_hash_changes_with_content(tmp_path):
    a = tmp_path / "a.yaml"
    a.write_text("x: 1\n")
    h1 = run_mod.inputs_hash([a])
    a.write_text("x: 2\n")
    h2 = run_mod.inputs_hash([a])
    assert h1 != h2 and len(h1) == 64


def test_contact_steps_require_physics(tmp_path):
    events = [{"type": "step", "id": "press", "action": "press", "mechanism": "contact_dynamics", "device_part": "start_button",
               "t_start": 4.1, "t_end": 4.9},
              {"type": "step", "id": "reach", "action": "reach", "mechanism": "kinematic", "t_start": 1.2, "t_end": 3.35}]
    with pytest.raises(FileNotFoundError, match="start_button"):
        run_mod.require_physics_for_contact_steps(events, tmp_path)
    (tmp_path / "physics" / "press").mkdir(parents=True)
    (tmp_path / "physics" / "press" / "summary.json").write_text(json.dumps({"pass": False, "checks": {}, "part": "start_button"}))
    with pytest.raises(RuntimeError, match="did not pass"):
        run_mod.require_physics_for_contact_steps(events, tmp_path)
    (tmp_path / "physics" / "press" / "summary.json").write_text(json.dumps({"pass": True, "checks": {}, "part": "start_button"}))
    assert run_mod.require_physics_for_contact_steps(events, tmp_path) == [("press", "start_button")]


def test_actual_events_from_physics_state():
    t = np.arange(0, 2.0, 0.01)
    q = np.zeros_like(t)
    ncon = np.zeros_like(t, dtype=int)
    q[60:120] = np.linspace(0, 0.003, 60)
    q[120:150] = 0.003
    q[150:170] = np.linspace(0.003, 0.0, 20)
    ncon[58:172] = 1
    ev = run_mod.physics_events("press", "start_button", {"t": t, "q": q, "ncon": ncon}, activation_m=0.0025)
    kinds = [e["type"] for e in ev]
    assert kinds == ["contact_start", "button_activated", "button_released", "contact_end"]
    assert abs(ev[0]["t"] - 0.58) < 1e-9 and abs(ev[3]["t"] - 1.71) < 1e-9
    assert ev[1]["q_m"] >= 0.0025 and all(e["mechanism"] == "contact_dynamics" for e in ev)


def test_actual_events_report_missing_contact():
    t = np.arange(0, 1.0, 0.01)
    ev = run_mod.physics_events("press", "start_button", {"t": t, "q": np.zeros_like(t), "ncon": np.zeros_like(t, dtype=int)})
    assert ev == [{"type": "contact_missing", "step": "press", "part": "start_button", "mechanism": "contact_dynamics"}]


def test_manifest_schema(tmp_path):
    m = run_mod.build_manifest(run_id="x_seed1", seq={"sequence_id": "x", "seed": 1, "steps": []}, scene_id="s", device_id="d",
                               total_s=11.0, control_hz=100, fps=30, n_frames=331, inputs_hash="0" * 64,
                               step_events=[{"id": "press", "mechanism": "contact_dynamics"}], asset_hashes={"a": ["b"]},
                               limitations=["kinematic body"], tool_versions={"blender": "4.5.14"})
    for key in ("run_id", "schema_version", "seed", "versions", "asset_hashes", "mechanisms", "timing", "cameras", "limitations",
                "inputs_hash", "status"):
        assert key in m, key
    assert m["timing"] == {"total_s": 11.0, "control_hz": 100, "fps": 30, "n_frames": 331, "frame_time_s": "index / fps"}
    assert m["status"] == "pending" and m["cameras"] == ["external", "ego", "detail"]


def test_same_hand_overlap_detected_across_non_adjacent_steps():
    from device_video import motion
    seq = {"sequence_id": "x", "control_hz": 100, "steps": [
        {"id": "a", "action": "reach", "hand": "right", "target": "t", "duration_s": 3.0, "overlap": True},
        {"id": "b", "action": "idle", "duration_s": 1.0},
        {"id": "c", "action": "reach", "hand": "right", "target": "t", "duration_s": 1.0}]}
    with pytest.raises(ValueError, match="same hand"):
        motion._schedule(seq)


def test_physics_dirs_are_per_step(tmp_path):
    events = [{"type": "step", "id": "press_1", "action": "press", "mechanism": "contact_dynamics", "device_part": "start_button",
               "t_start": 1.0, "t_end": 1.8},
              {"type": "step", "id": "press_2", "action": "press", "mechanism": "contact_dynamics", "device_part": "start_button",
               "t_start": 5.0, "t_end": 5.8}]
    for sid in ("press_1", "press_2"):
        (tmp_path / "physics" / sid).mkdir(parents=True)
        (tmp_path / "physics" / sid / "summary.json").write_text(json.dumps({"pass": True, "checks": {}, "part": "start_button"}))
    assert run_mod.require_physics_for_contact_steps(events, tmp_path) == [("press_1", "start_button"), ("press_2", "start_button")]


def test_physics_events_are_sliced_to_the_step_interval():
    t = np.arange(0, 10.0, 0.01)
    q, ncon = np.zeros_like(t), np.zeros_like(t, dtype=int)
    for a, b in ((100, 180), (500, 580)):            # two presses in one state record
        q[a:b] = 0.003
        ncon[a:b] = 1
    ev = run_mod.physics_events("press_2", "start_button", {"t": t, "q": q, "ncon": ncon}, interval=(4.9, 6.0), activation_m=0.002)
    assert ev[0]["type"] == "contact_start" and abs(ev[0]["t"] - 5.0) < 1e-9
    assert ev[-1]["type"] == "contact_end" and abs(ev[-1]["t"] - 5.79) < 1e-9


def test_render_status_requires_every_camera():
    assert run_mod.render_status("preview", {"external": True, "ego": True, "detail": True}, ["external", "ego", "detail"]) == "rendered_preview"
    assert run_mod.render_status("preview", {"external": True, "detail": True}, ["external", "ego", "detail"]) == "rendered_preview_partial"
    assert run_mod.render_status("preview", {"external": False, "ego": True, "detail": True}, ["external", "ego", "detail"]) == "rendered_preview_partial"


def test_sphere_lead():
    from device_video import physics
    assert physics.sphere_lead([0, 1, 0], [0, 1, 0], 0.007) == pytest.approx(0.0)
    assert physics.sphere_lead([0, np.cos(np.radians(35.4)), -np.sin(np.radians(35.4))], [0, 1, 0], 0.007) == pytest.approx(0.0013, abs=1e-4)


def test_limitations_follow_mechanisms():
    lim = run_mod.limitations_for([{"id": "press", "mechanism": "contact_dynamics"}, {"id": "idle", "mechanism": "kinematic"}],
                                  [{"type": "effect", "id": "turntable", "mechanism": "device_motor"}])
    text = " ".join(lim)
    assert "contact_dynamics" in text and "device_motor" in text and "assisted_grasp" not in text
