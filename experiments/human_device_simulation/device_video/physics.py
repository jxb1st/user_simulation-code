"""MuJoCo physics. M0: spring-button contact test (positive + negative control)."""
import json
from pathlib import Path

import mujoco
import numpy as np

# A front-panel push button: the panel lies in the XZ plane with its face at y = 0 and the device body
# behind it (+Y). The button slides along -Y/+Y; the fingertip approaches from -Y, so gravity (-Z) is
# perpendicular to the travel axis. The panel/button contact pair is excluded explicitly: MuJoCo does not
# parent-filter contacts against a body welded to the world, and a real key sits in an aperture.
BUTTON_TEST_XML = """
<mujoco model="button_contact_test">
  <option timestep="0.0016666667" gravity="0 0 -9.81"/>
  <worldbody>
    <body name="panel" pos="0 0 0">
      <geom name="panel_geom" type="box" size="0.05 0.01 0.05" pos="0 0.01 0" rgba="0.3 0.3 0.3 1"/>
      <body name="button" pos="0 0 0">
        <joint name="button_slide" type="slide" axis="0 -1 0" range="-0.004 0" limited="true"
               stiffness="400" damping="2" springref="0"/>
        <geom name="button_geom" type="cylinder" size="0.008 0.002" pos="0 -0.002 0" zaxis="0 -1 0"
              mass="0.01" rgba="0.8 0.1 0.1 1"/>
      </body>
    </body>
    <body name="fingertip" mocap="true" pos="0 -0.03 0">
      <geom name="fingertip_geom" type="sphere" size="0.007" rgba="0.9 0.7 0.6 1"/>
    </body>
  </worldbody>
  <contact>
    <exclude body1="panel" body2="button"/>
  </contact>
</mujoco>
"""
# Geometry: button face at y = -0.004 m; fingertip radius 0.007 m touches it at y = -0.011 m.
# y_press_m = -0.008 commands 3 mm beyond first contact, so the button should travel about 3 mm (q -> -0.003).


def require_id(model, obj_type, name):
    i = mujoco.mj_name2id(model, obj_type, name)
    if i < 0:
        raise KeyError(f"MuJoCo model has no {obj_type} named {name!r}")
    return i


def require_mocap_id(model, body_name):
    """Index into data.mocap_pos for a mocap body; a non-mocap body would otherwise silently map to -1."""
    mid = int(model.body_mocapid[require_id(model, mujoco.mjtObj.mjOBJ_BODY, body_name)])
    if mid < 0:
        raise ValueError(f"body {body_name!r} is not a mocap body")
    return mid


def model_params(model):
    """Executed parameter values read back from the compiled model (never hand-copied)."""
    jid = require_id(model, mujoco.mjtObj.mjOBJ_JOINT, "button_slide")
    bid = require_id(model, mujoco.mjtObj.mjOBJ_BODY, "button")
    return {"spring_stiffness_n_per_m": float(model.jnt_stiffness[jid]),
            "damping_n_s_per_m": float(model.dof_damping[model.jnt_dofadr[jid]]),
            "button_mass_kg": float(model.body_mass[bid]),
            "button_range_m": [float(v) for v in model.jnt_range[jid]],
            "slide_axis": [float(v) for v in model.jnt_axis[jid]],
            "gravity": [float(v) for v in model.opt.gravity],
            "timestep_s": float(model.opt.timestep)}


def smooth_step(u):
    u = float(np.clip(u, 0.0, 1.0))
    return 0.5 - 0.5 * np.cos(np.pi * u)


def fingertip_depth(t, y_start, y_press, t_down=0.5, t_hold=0.3, t_up=0.5):
    """Fingertip centre y over time: approach, hold, retreat (cosine-eased)."""
    if t < t_down:
        return y_start + (y_press - y_start) * smooth_step(t / t_down)
    if t < t_down + t_hold:
        return y_press
    if t < t_down + t_hold + t_up:
        return y_press + (y_start - y_press) * smooth_step((t - t_down - t_hold) / t_up)
    return y_start


def run_button_test(x_offset_m=0.0, physics_hz=600, control_hz=100, duration_s=1.6,
                    y_start_m=-0.030, y_press_m=-0.008):
    if physics_hz % control_hz:
        raise ValueError("physics_hz must be a multiple of control_hz")
    model = mujoco.MjModel.from_xml_string(BUTTON_TEST_XML)
    model.opt.timestep = 1.0 / physics_hz
    data = mujoco.MjData(model)
    jid = require_id(model, mujoco.mjtObj.mjOBJ_JOINT, "button_slide")
    qadr, dadr = model.jnt_qposadr[jid], model.jnt_dofadr[jid]
    mocap_id = require_mocap_id(model, "fingertip")
    steps = physics_hz // control_hz
    rec = {k: [] for k in ("time", "button_q", "button_qd", "fingertip_pos", "ncon")}
    for c in range(int(round(duration_s * control_hz))):
        t = c / control_hz
        data.mocap_pos[mocap_id] = (x_offset_m, fingertip_depth(t, y_start_m, y_press_m), 0.0)
        for _ in range(steps):
            mujoco.mj_step(model, data)
        rec["time"].append(float(data.time))            # float()/copy(): never keep views into MjData
        rec["button_q"].append(float(data.qpos[qadr]))
        rec["button_qd"].append(float(data.qvel[dadr]))
        rec["fingertip_pos"].append(np.array(data.mocap_pos[mocap_id], copy=True))
        rec["ncon"].append(int(data.ncon))
    return {k: np.asarray(v) for k, v in rec.items()}


# ---------------------------------------------------------------- device parts driven by kinematic hand proxies (M2)

FINGERTIP_RADIUS_M = 0.007
PANEL_PAD_M = 0.05
PANEL_THICKNESS_M = 0.02


def device_to_world(p_dev, pos, quat_wxyz):
    from device_video import transforms as T
    rot = T.quat_wxyz_to_matrix(quat_wxyz)
    return (np.asarray(p_dev, dtype=float) @ rot.T) + np.asarray(pos, dtype=float)


def world_to_device(p_world, pos, quat_wxyz):
    from device_video import transforms as T
    rot = T.quat_wxyz_to_matrix(quat_wxyz)
    return (np.asarray(p_world, dtype=float) - np.asarray(pos, dtype=float)) @ rot


def _fmt(v):
    return " ".join(f"{float(x):.6g}" for x in v)


def build_device_mjcf(dev, part_name, physics_hz=600):
    """MJCF (device frame, metres) of one contact-driven slide key: a static panel behind it, the key on a spring-loaded
    slide joint built from the adapter's face bbox and physics block, and a mocap fingertip sphere."""
    part = dev["parts"][part_name]
    if part.get("joint_type") != "slide" or part.get("mechanism_default") != "contact_dynamics":
        raise ValueError(f"part {part_name!r} is not a contact_dynamics slide part")
    for key in ("face_normal_world", "physics"):
        if key not in part:
            raise KeyError(f"part {part_name!r}: adapter field {key!r} is required for contact dynamics")
    for key in ("spring_n_per_m", "damping_n_s_per_m", "mass_kg", "min_travel_m", "activation_m", "max_penetration_m"):
        if key not in part["physics"]:
            raise KeyError(f"part {part_name!r}: physics.{key} is required (set it explicitly per interaction)")
    axis = np.asarray(part["joint_axis_world"], dtype=float)
    axis = axis / np.linalg.norm(axis)
    fb = part["face_bbox"]
    lo, hi = np.asarray(fb["min"], float), np.asarray(fb["max"], float)
    centre, half = (lo + hi) / 2, (hi - lo) / 2
    ai = int(np.argmax(np.abs(axis)))                         # the slide axis is one of the device axes
    # pressed direction = sign of the range end with the larger magnitude, along +axis; the panel sits on the pressed side
    rng = part["joint_range_m"]
    pressed_end = rng[1] if abs(rng[1]) >= abs(rng[0]) else rng[0]
    press_dir = axis * (1.0 if pressed_end >= 0 else -1.0)
    face_normal = np.asarray(part["face_normal_world"], dtype=float)
    if np.dot(face_normal, press_dir) >= -0.9:
        raise ValueError(f"part {part_name!r}: face_normal_world {face_normal.tolist()} must point against the press "
                         f"direction {press_dir.round(3).tolist()} (range {rng}, axis {axis.tolist()})")
    if part["physics"]["max_penetration_m"] >= abs(pressed_end):
        raise ValueError(f"part {part_name!r}: max_penetration_m must be below the travel {abs(pressed_end)} m (spec 13.1)")
    panel_half = half.copy()
    panel_half[[i for i in range(3) if i != ai]] += PANEL_PAD_M
    panel_half[ai] = PANEL_THICKNESS_M / 2
    panel_centre = centre + press_dir * (half[ai] + PANEL_THICKNESS_M / 2)
    ph = part["physics"]
    return f"""<mujoco model="{dev['device_id']}_{part_name}">
  <option timestep="{1.0 / physics_hz:.10f}" gravity="0 0 -9.81"/>
  <worldbody>
    <body name="panel" pos="{_fmt(panel_centre)}">
      <geom name="panel_geom" type="box" size="{_fmt(panel_half)}" rgba="0.3 0.3 0.3 1"/>
      <body name="{part_name}" pos="{_fmt(centre - panel_centre)}">
        <joint name="{part_name}" type="slide" axis="{_fmt(axis)}" range="{_fmt(rng)}" limited="true"
               stiffness="{ph['spring_n_per_m']}" damping="{ph['damping_n_s_per_m']}" springref="0"
               solreflimit="0.004 1" solimplimit="0.98 0.995 0.0005"/>
        <geom name="{part_name}_geom" type="box" size="{_fmt(half)}" mass="{ph['mass_kg']}" rgba="0.8 0.1 0.1 1"
              solref="0.005 1" solimp="0.95 0.99 0.001"/>
      </body>
    </body>
    <body name="fingertip" mocap="true" pos="{_fmt(centre - press_dir * 0.2)}">
      <geom name="fingertip_geom" type="sphere" size="{FINGERTIP_RADIUS_M}" rgba="0.9 0.7 0.6 1"
            solref="0.005 1" solimp="0.95 0.99 0.001"/>
    </body>
  </worldbody>
  <contact>
    <exclude body1="panel" body2="{part_name}"/>
  </contact>
</mujoco>
"""


def joint_params(model, joint_name, body_name):
    jid = require_id(model, mujoco.mjtObj.mjOBJ_JOINT, joint_name)
    bid = require_id(model, mujoco.mjtObj.mjOBJ_BODY, body_name)
    return {"spring_n_per_m": float(model.jnt_stiffness[jid]), "damping_n_s_per_m": float(model.dof_damping[model.jnt_dofadr[jid]]),
            "mass_kg": float(model.body_mass[bid]), "range_m": [float(v) for v in model.jnt_range[jid]],
            "axis": [float(v) for v in model.jnt_axis[jid]], "timestep_s": float(model.opt.timestep),
            "gravity": [float(v) for v in model.opt.gravity],
            "solref_limit": [float(v) for v in model.jnt_solref[jid]], "solimp_limit": [float(v) for v in model.jnt_solimp[jid]]}


def sphere_lead(index_dir, press_dir, radius=FINGERTIP_RADIUS_M):
    """How far the proxy sphere's leading point sits ahead of the visible fingertip along the press direction when the
    sphere is centred r behind the tip along the phalanx: r (1 − cos α), α = angle(phalanx, press direction)."""
    a = np.asarray(index_dir, float)
    b = np.asarray(press_dir, float)
    c = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    return float(radius * (1.0 - max(-1.0, min(1.0, c))))


def _simulate(xml, part_name, t, tip, physics_hz):
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    jid = require_id(model, mujoco.mjtObj.mjOBJ_JOINT, part_name)
    qadr, dadr = model.jnt_qposadr[jid], model.jnt_dofadr[jid]
    gid = require_id(model, mujoco.mjtObj.mjOBJ_GEOM, f"{part_name}_geom")
    mocap_id = require_mocap_id(model, "fingertip")
    dt = float(np.median(np.diff(t)))
    control_hz = int(round(1.0 / dt))
    if physics_hz % control_hz:
        raise ValueError(f"physics_hz {physics_hz} is not a multiple of control_hz {control_hz}")
    steps = physics_hz // control_hz
    n = len(t)
    q, qd, ncon, force, dist = np.zeros(n), np.zeros(n), np.zeros(n, dtype=int), np.zeros(n), np.zeros(n)
    t_state = np.zeros(n)
    f6 = np.zeros(6)
    data.mocap_pos[mocap_id] = tip[0]
    mujoco.mj_forward(model, data)
    for k in range(n):
        data.mocap_pos[mocap_id] = tip[k]
        for _ in range(steps):
            mujoco.mj_step(model, data)
        t_state[k] = float(data.time)                       # the real simulation time of the recorded state (t[k] + dt)
        q[k], qd[k] = float(data.qpos[qadr]), float(data.qvel[dadr])
        fsum, dmin, nk = 0.0, np.inf, 0
        for i in range(data.ncon):
            c = data.contact[i]
            if gid in (c.geom1, c.geom2):
                nk += 1
                mujoco.mj_contactForce(model, data, i, f6)
                fsum += abs(float(f6[0]))
                dmin = min(dmin, float(c.dist))
        ncon[k], force[k], dist[k] = nk, fsum, (dmin if nk else np.nan)
    return model, {"t": t_state, "t_control": np.asarray(t, float).copy(), "q": q, "qd": qd, "ncon": ncon,
                   "contact_force_n": force, "contact_dist_m": dist, "control_hz": control_hz, "physics_hz": physics_hz}


def run_device(dev, part_name, t, tip_dev, out_dir, interval, negative_offset_dev=None, physics_hz=600):
    """Simulate one contact-driven part against the index-fingertip trajectory (device frame), plus the negative control
    (same trajectory shifted clear of the part). Writes model.xml, controls.npz, state.npz, negative/state.npz, summary.json."""
    out = Path(out_dir)
    (out / "negative").mkdir(parents=True, exist_ok=True)
    xml = build_device_mjcf(dev, part_name, physics_hz)
    (out / "model.xml").write_text(xml)
    tip_dev = np.asarray(tip_dev, dtype=float)
    t = np.asarray(t, dtype=float)
    if negative_offset_dev is None:
        axis = np.abs(np.asarray(dev["parts"][part_name]["joint_axis_world"], float))
        lateral = np.zeros(3)
        lateral[[i for i in range(3) if i != int(np.argmax(axis)) and i != 2][0]] = -0.05   # sideways, not up/down
        negative_offset_dev = lateral
    np.savez(out / "controls.npz", t=t, fingertip_dev=tip_dev, negative_offset_dev=np.asarray(negative_offset_dev, float))
    model, pos = _simulate(xml, part_name, t, tip_dev, physics_hz)
    _, neg = _simulate(xml, part_name, t, tip_dev + np.asarray(negative_offset_dev, float), physics_hz)
    np.savez(out / "state.npz", **pos)
    np.savez(out / "negative" / "state.npz", **neg)
    part = dev["parts"][part_name]
    rng = part["joint_range_m"]
    pressed_sign = 1.0 if (rng[1] if abs(rng[1]) >= abs(rng[0]) else rng[0]) >= 0 else -1.0
    th = {"min_travel_m": float(part["physics"]["min_travel_m"]), "max_penetration_m": float(part["physics"]["max_penetration_m"]),
          "activation_m": float(part["physics"]["activation_m"])}
    hz = pos["control_hz"]
    i0, i1 = int(round(interval[0] * hz)), int(round(interval[1] * hz)) + 1          # control-grid indices (M15: no float drops)
    i1 = min(i1, len(t))
    travel = float(np.max(pos["q"][i0:i1] * pressed_sign)) if i1 > i0 else 0.0
    pen = pos["contact_dist_m"][i0:i1]
    max_pen = float(-np.nanmin(pen)) if np.any(~np.isnan(pen)) else 0.0
    s_pos = {"min_or_max_travel_m": travel, "max_ncon": int(pos["ncon"][i0:i1].max()) if i1 > i0 else 0,
             "max_contact_force_n": float(pos["contact_force_n"][i0:i1].max()) if i1 > i0 else 0.0,
             "max_penetration_m": max_pen, "final_q_m": float(pos["q"][-1]), "final_ncon": int(pos["ncon"][-1]),
             "samples": int(len(t))}
    # the negative control is judged in the same press window as the positive run: the shifted path must not touch or move the key
    # while the real fingertip presses it (outside the window the same hand may pass the panel while carrying a prop)
    s_neg = {"max_abs_travel_m": float(np.abs(neg["q"][i0:i1]).max()) if i1 > i0 else 0.0, "max_ncon": int(neg["ncon"][i0:i1].max()) if i1 > i0 else 0,
             "max_abs_travel_whole_run_m": float(np.abs(neg["q"]).max()), "max_ncon_whole_run": int(neg["ncon"].max())}
    checks = {"travel_ge_min": travel >= th["min_travel_m"], "contact_seen": s_pos["max_ncon"] >= 1,
              "returns_after_release": abs(s_pos["final_q_m"]) < 2e-4 and s_pos["final_ncon"] == 0,
              "negative_no_motion": s_neg["max_abs_travel_m"] < 1e-4, "negative_no_contact": s_neg["max_ncon"] == 0,
              "penetration_le_max": max_pen <= th["max_penetration_m"]}
    summary = {"device_id": dev["device_id"], "part": part_name, "mechanism": "contact_dynamics (kinematic mocap fingertip)",
               "mujoco_version": mujoco.__version__, "interval_s": [float(interval[0]), float(interval[1])],
               "state_time_note": "state.npz t = simulation time after the control step (controls.npz t + 1/control_hz)",
               "params": {**joint_params(model, part_name, part_name), "fingertip_radius_m": FINGERTIP_RADIUS_M,
                          "control_hz": pos["control_hz"], "physics_hz": physics_hz,
                          "negative_offset_dev_m": [float(v) for v in negative_offset_dev]},
               "thresholds": th, "positive": s_pos, "negative": s_neg, "checks": checks, "pass": all(checks.values())}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def _summarize(arr):
    return {"samples": int(len(arr["time"])), "min_button_q_m": float(arr["button_q"].min()),
            "max_abs_button_q_m": float(np.abs(arr["button_q"]).max()),
            "final_button_q_m": float(arr["button_q"][-1]), "max_ncon": int(arr["ncon"].max()),
            "final_ncon": int(arr["ncon"][-1])}


def button_contact_test(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run_args = {"physics_hz": 600, "control_hz": 100, "duration_s": 1.6, "y_start_m": -0.030, "y_press_m": -0.008}
    negative_x_offset_m = 0.06
    model = mujoco.MjModel.from_xml_string(BUTTON_TEST_XML)
    model.opt.timestep = 1.0 / run_args["physics_hz"]
    params = {**run_args, "negative_x_offset_m": negative_x_offset_m, **model_params(model)}
    pos = run_button_test(0.0, **run_args)
    neg = run_button_test(negative_x_offset_m, **run_args)
    np.savez(out / "positive.npz", **pos)
    np.savez(out / "negative.npz", **neg)
    (out / "model.xml").write_text(BUTTON_TEST_XML)
    s_pos, s_neg = _summarize(pos), _summarize(neg)
    checks = {"positive_travel_ge_2mm": s_pos["min_button_q_m"] <= -0.002,
              "positive_contact_seen": s_pos["max_ncon"] >= 1,
              "positive_returns_after_release": abs(s_pos["final_button_q_m"]) < 2e-4 and s_pos["final_ncon"] == 0,
              "negative_no_motion": s_neg["max_abs_button_q_m"] < 1e-4,
              "negative_no_contact": s_neg["max_ncon"] == 0}
    summary = {"test": "spring_button_contact", "mechanism": "contact_dynamics (kinematic mocap fingertip)",
               "mujoco_version": mujoco.__version__, "params": params, "positive": s_pos, "negative": s_neg,
               "checks": checks, "pass": all(checks.values())}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
