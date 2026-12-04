"""`run`: produce one authoritative run of a sequence (spec Stage F).

Stages (each writes its artefacts under outputs/human_device_simulation/runs/<run_id>/ and is skipped when up to date):
  1 compile   targets.npz/.json/_schema.json          (device_video.motion)
  2 bake      scene_targets.blend, proxies.npz        (blender/bake_targets.py)
  3 proxies   proxies_check.json                      (device_video.proxies) — must pass
  4 physics   physics/<step_id>/{model.xml,controls.npz,state.npz,negative/state.npz,summary.json} per contact step — must pass
  5 bake_run  scene.blend, trajectory.npz, trajectory_schema.json   (blender/bake_run.py)
  6 records   manifest.json (with trajectory_hash), events.jsonl
A run directory whose manifest carries a different inputs hash is refused unless --force (content-based invalidation).
"""
import hashlib
import json
import os
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

from device_video import display as display_mod, motion, physics, proxies as proxies_mod, scene as scene_mod
from device_video.build import blender_cmd
from device_video.paths import CONFIG_DIR, EXPERIMENT_DIR, blender_env, load_project_config, outputs_dir, reports_dir, resolve
from device_video.subproc import run_logged

SCHEMA_VERSION = "1.1"
CAMERAS = ["external", "ego", "detail"]
LIMITATION_TEXT = {
    "kinematic": "Kinematic human body (IK-driven); no whole-body balance, muscle or human contact simulation.",
    "contact_dynamics": "contact_dynamics: only the receiving device part is simulated in MuJoCo; the fingertip is a kinematic mocap proxy.",
    "assisted_grasp": "assisted_grasp: carried objects and pulled/rotated parts follow the hand through an explicit attachment; not a frictional grasp.",
    "device_motor": "device_motor: internal part motion (turntable) is an authored actuator track.",
    "illustrative_effect": "illustrative_effect: lights, display and paper output are authored visual effects; no heating, printing or electronics are simulated.",
}


def inputs_hash(paths):
    h = hashlib.sha256()
    for p in paths:
        p = Path(p)
        h.update(p.name.encode())
        if p.suffix == ".blend":
            st = p.stat()
            h.update(f"{st.st_size}:{int(st.st_mtime)}".encode())
        else:
            h.update(p.read_bytes())
    return h.hexdigest()


def file_hash(path, extra=()):
    """Hash of the recorded WORLD state in trajectory.npz (bones, controls, joints, fingertips, time) — camera paths
    (cam.*) are derived views and are excluded, so re-framing a camera does not invalidate the other cameras' frames.
    `extra` files (the authored display states) join the hash: their change makes existing frames stale too."""
    z = np.load(path)
    h = hashlib.sha256()
    for key in sorted(k for k in z.files if not k.startswith("cam.")):
        h.update(key.encode())
        h.update(np.ascontiguousarray(z[key]).tobytes())
    for p in extra:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


def contact_steps(events):
    return [e for e in events if e.get("type") == "step" and e.get("mechanism") == "contact_dynamics"]


def require_physics_for_contact_steps(events, run_dir):
    """Every contact_dynamics step must have its own passing physics record under physics/<step_id>/."""
    out = []
    for e in contact_steps(events):
        part = e["device_part"]
        s = Path(run_dir) / "physics" / e["id"] / "summary.json"
        if not s.exists():
            raise FileNotFoundError(f"contact_dynamics step {e['id']!r} needs physics results for part {part!r}: {s} missing")
        summary = json.loads(s.read_text())
        if summary.get("pass") is not True:
            raise RuntimeError(f"physics for step {e['id']!r} (part {part!r}) did not pass: {summary.get('checks')}")
        out.append((e["id"], part))
    return out


def physics_events(step_id, part, state, interval=None, activation_m=0.002, release_m=0.0005):
    """Measured events of one contact step from the physics state (sliced to the step interval when given)."""
    t, q, ncon = np.asarray(state["t"]), np.asarray(state["q"]), np.asarray(state["ncon"])
    sel = np.ones(len(t), dtype=bool) if interval is None else (t >= interval[0] - 1e-9) & (t <= interval[1] + 1e-9)
    base = {"step": step_id, "part": part, "mechanism": "contact_dynamics"}
    idx = np.flatnonzero((ncon > 0) & sel)
    if len(idx) == 0:
        return [{"type": "contact_missing", **base}]
    ev = [{"type": "contact_start", "t": float(t[idx[0]]), **base}]
    act = np.flatnonzero((np.abs(q) >= activation_m) & sel)
    if len(act):
        ev.append({"type": "button_activated", "t": float(t[act[0]]), "q_m": float(q[act[0]]), **base})
        rel = np.flatnonzero((np.arange(len(q)) > act[-1]) & (np.abs(q) < release_m) & sel)
        if len(rel):
            ev.append({"type": "button_released", "t": float(t[rel[0]]), "q_m": float(q[rel[0]]), **base})
    ev.append({"type": "contact_end", "t": float(t[idx[-1]]), **base})
    return ev


def render_status(profile, ok_by_view, cameras):
    complete = all(ok_by_view.get(c) is True for c in cameras)
    return f"rendered_{profile}" if complete else f"rendered_{profile}_partial"


def limitations_for(step_events, effect_events):
    mechs = ["kinematic"] + sorted({e["mechanism"] for e in step_events} | {e["mechanism"] for e in effect_events} - {"kinematic"})
    return [LIMITATION_TEXT[m] for m in mechs if m in LIMITATION_TEXT]


def build_manifest(run_id, seq, scene_id, device_id, total_s, control_hz, fps, n_frames, inputs_hash, step_events,
                   asset_hashes, limitations, tool_versions):
    return {"run_id": run_id, "schema_version": SCHEMA_VERSION, "sequence_id": seq["sequence_id"], "seed": seq.get("seed"),
            "scene_id": scene_id, "device_id": device_id, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "versions": tool_versions, "asset_hashes": asset_hashes,
            "mechanisms": [{"step": e["id"], "mechanism": e["mechanism"]} for e in step_events],
            "timing": {"total_s": total_s, "control_hz": control_hz, "fps": fps, "n_frames": n_frames,
                       "frame_time_s": "index / fps"},
            "cameras": list(CAMERAS), "limitations": list(limitations), "inputs_hash": inputs_hash,
            "status": "pending", "render": {}, "owner_review": "pending"}


def _asset_hashes():
    reg = yaml.safe_load((CONFIG_DIR / "assets.yaml").read_text())
    return {a["id"]: [f["sha256"] for f in a.get("files", [])] for a in reg["assets"]}


def _tool_versions(cfg):
    import mujoco
    return {"blender": cfg["tools"]["blender_version"], "mujoco": mujoco.__version__,
            "python": platform.python_version(), "numpy": np.__version__}


def _blender(cfg, script, args, log_path, run_dir, stage):
    env = {**os.environ, **blender_env(cfg)}
    proc = run_logged(blender_cmd(cfg, script, args), log_path, cwd=EXPERIMENT_DIR, env=env, check=False, capture=True)
    (Path(run_dir) / f"{stage}.log").write_text((proc.stdout or "") + (proc.stderr or ""))
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout or "").splitlines()[-12:])
        raise RuntimeError(f"{stage} failed (exit {proc.returncode}); see {Path(run_dir) / f'{stage}.log'}\n{tail}")
    return proc


def run_main(sequence, seed=None, force=False, until=None) -> int:
    cfg = load_project_config()
    seq = motion.load_sequence(sequence)
    if seed is not None:
        seq["seed"] = int(seed)
    sc, dev = scene_mod.load(seq["scene"])
    scene_dir = outputs_dir(cfg) / "scenes" / sc["scene_id"]
    scene_json, scene_blend = scene_dir / "scene.json", scene_dir / f"{sc['scene_id']}.blend"
    if not scene_json.exists() or not scene_blend.exists():
        print(f"run: scene not built ({scene_blend}); run `python -m device_video build --scene {seq['scene']}` first")
        return 2
    run_id = f"{seq['sequence_id']}_seed{seq['seed']}"
    run_dir = outputs_dir(cfg) / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    seq_path = Path(sequence) if Path(sequence).exists() else next(c for c in (CONFIG_DIR / "sequences" / f"{sequence}.yaml", CONFIG_DIR / "sequences_legacy" / f"{sequence}.yaml") if c.exists())
    h = inputs_hash([seq_path, CONFIG_DIR / "scenes" / f"{seq['scene']}.yaml", CONFIG_DIR / "devices" / f"{sc['device']}.yaml",
                     CONFIG_DIR / "grips.yaml", CONFIG_DIR / "props.yaml", resolve(cfg["assets"]["human_rig_json"]),
                     resolve(cfg["assets"]["human_controls_json"]), scene_json, scene_blend,
                     EXPERIMENT_DIR / "device_video" / "motion.py", EXPERIMENT_DIR / "device_video" / "physics.py", EXPERIMENT_DIR / "device_video" / "display.py",
                     EXPERIMENT_DIR / "device_video" / "fx.py",
                     EXPERIMENT_DIR / "blender" / "bake_targets.py", EXPERIMENT_DIR / "blender" / "bake_run.py"])
    manifest_path = run_dir / "manifest.json"
    old_manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if old_manifest is not None and old_manifest.get("inputs_hash") != h and not force:
        print(f"run: {run_dir} was produced from different inputs (hash {old_manifest.get('inputs_hash', '')[:12]}… vs {h[:12]}…); "
              "pass --force to rebuild it")
        return 3
    log = reports_dir(cfg) / "commands.jsonl"
    stamp = run_dir / "stages.json"
    stages = json.loads(stamp.read_text()) if stamp.exists() and not force else {}
    if stages.get("inputs_hash") != h:
        stages = {"inputs_hash": h}

    def done(name, value=True):
        stages[name] = value
        stamp.write_text(json.dumps(stages, indent=1))

    # 1 compile
    targets = run_dir / "targets"
    if not stages.get("compile"):
        inputs = motion.load_inputs(seq_path, scene_dir)
        inputs = (seq, *inputs[1:])
        tg = motion.compile_sequence(*inputs)
        tg.save(targets)
        done("compile")
        print(f"[1/6] compile: {tg.total_s:.2f} s, {len(tg.t)} samples")
    tmeta = json.loads(targets.with_suffix(".json").read_text())
    if until == "compile":
        return 0
    # 2 bake targets
    if not stages.get("bake_targets"):
        _blender(cfg, "bake_targets.py", ["--scene-blend", str(scene_blend), "--targets", str(targets),
                                           "--rig-json", str(resolve(cfg["assets"]["human_rig_json"])),
                                           "--controls-json", str(resolve(cfg["assets"]["human_controls_json"])),
                                           "--scene-json", str(scene_json), "--out-blend", str(run_dir / "scene_targets.blend"),
                                           "--proxies", str(run_dir / "proxies.npz")], log, run_dir, "bake_targets")
        done("bake_targets")
        print("[2/6] bake_targets: scene_targets.blend, proxies.npz")
    if until == "bake_targets":
        return 0
    # 3 proxies check
    rep = proxies_mod.check(np.load(run_dir / "proxies.npz"), proxies_mod.hold_windows(tmeta["events"]))
    (run_dir / "proxies_check.json").write_text(json.dumps(rep, indent=1))
    hold_err = f"{rep['tip_error_hold_max_m'] * 1e3:.3f} mm" if rep.get("tip_error_hold_max_m") is not None else "n/a (no press holds)"
    print(f"[3/6] proxies: ok={rep['ok']} hold tip error {hold_err}, max speed {rep['max_tip_speed_m_s']:.2f} m/s")
    if not rep["ok"]:
        print(f"run: proxies check failed: {rep['checks']}")
        return 1
    if until == "proxies":
        return 0
    # 4 physics for every contact_dynamics step (one record per step)
    pos, quat = scene_mod.device_world_transform(sc, dev)
    p = np.load(run_dir / "proxies.npz")
    actual_events = []
    for e in contact_steps(tmeta["events"]):
        part, sid = e["device_part"], e["id"]
        pdir = run_dir / "physics" / sid
        if not (stages.get(f"physics.{sid}") and (pdir / "summary.json").exists()):
            # the proxy sphere's surface must coincide with the fingertip: centre = tip − r · finger direction (of the pressing hand)
            tip_key, dir_key = ("index_tip", "index_dir") if (e.get("hand") or "right") == "right" else ("index_tip_L", "index_dir_L")
            if dir_key not in p:
                raise KeyError(f"step {sid!r}: proxies.npz has no {e['hand']}-hand index record ({dir_key}); re-bake with the current bake_targets.py")
            centre_world = p[tip_key] - physics.FINGERTIP_RADIUS_M * p[dir_key]
            tip_dev = physics.world_to_device(centre_world, pos, quat)
            # negative control: the whole fingertip path shifted clear of the part; a panel of close-set buttons needs a per-device
            # direction (e.g. straight up) so that a neighbouring press does not land on this key after the shift
            neg = dev["parts"][part]["physics"].get("negative_offset_m")
            s = physics.run_device(dev, part, p["t"], tip_dev, pdir, interval=(e["t_start"], e["t_end"]), negative_offset_dev=neg)
            # how far the sphere's leading point is ahead of the visible fingertip during the press (reviewer I3)
            normal = np.asarray(dev["parts"][part]["face_normal_world"], float)
            i0, i1 = int(round(e["t_start"] * tmeta["meta"]["control_hz"])), int(round(e["t_end"] * tmeta["meta"]["control_hz"]))
            lead = max(physics.sphere_lead(p[dir_key][k], -normal) for k in range(i0, i1 + 1))
            s["sphere_lead_max_m"] = float(lead)
            s["visible_tip_penetration_max_m"] = max(0.0, float(s["positive"]["max_penetration_m"] - lead))
            s["step"] = sid
            (pdir / "summary.json").write_text(json.dumps(s, indent=2))
            done(f"physics.{sid}", s["pass"])
            print(f"[4/6] physics {sid}/{part}: pass={s['pass']} travel {s['positive']['min_or_max_travel_m'] * 1e3:.2f} mm, "
                  f"penetration {s['positive']['max_penetration_m'] * 1e3:.2f} mm (sphere lead {lead * 1e3:.2f} mm), "
                  f"negative travel {s['negative']['max_abs_travel_m'] * 1e3:.3f} mm; checks {s['checks']}")
        st = np.load(pdir / "state.npz")
        act = float(dev["parts"][part]["physics"]["activation_m"])
        actual_events += physics_events(sid, part, st, interval=(e["t_start"], e["t_end"] + 0.5), activation_m=act)
    try:
        parts = require_physics_for_contact_steps(tmeta["events"], run_dir)
    except (FileNotFoundError, RuntimeError) as err:
        print(f"run: {err}")
        return 1
    if until == "physics":
        return 0
    # 5 bake the authoritative run (display states rendered first: one PNG per authored state, switched in the bake)
    display_json = display_mod.write_states(run_dir, dev, tmeta["events"], sc["render"]["fps"])
    if not stages.get("bake_run"):
        _blender(cfg, "bake_run.py", ["--scene-blend", str(run_dir / "scene_targets.blend"), "--targets", str(targets),
                                       "--run-dir", str(run_dir), "--scene-json", str(scene_json),
                                       "--rig-json", str(resolve(cfg["assets"]["human_rig_json"])),
                                       "--controls-json", str(resolve(cfg["assets"]["human_controls_json"])),
                                       "--steps", ",".join(f"{sid}:{part}" for sid, part in parts)]
                 + (["--displays", str(display_json)] if display_json else []), log, run_dir, "bake_run")
        done("bake_run")
        (run_dir / "scene_targets.blend").unlink(missing_ok=True)       # the target scene is baked into scene.blend: 450 MB per run freed (2026-12-03)
        print("[5/6] bake_run: scene.blend, trajectory.npz")
    # 6 records
    step_events = [e for e in tmeta["events"] if e.get("type") == "step"]
    effect_events = [e for e in tmeta["events"] if e.get("type") == "effect"]
    fps = sc["render"]["fps"]
    n_frames = int(np.ceil(round(tmeta["total_s"] * fps, 6))) + 1
    traj_hash = file_hash(run_dir / "trajectory.npz", extra=[display_json] if display_json else [])
    manifest = build_manifest(run_id, seq, sc["scene_id"], dev["device_id"], tmeta["total_s"], tmeta["meta"]["control_hz"], fps,
                              n_frames, h, step_events, _asset_hashes(), limitations_for(step_events, effect_events), _tool_versions(cfg))
    manifest["trajectory_hash"] = traj_hash
    manifest["stages"] = stages
    manifest["proxies_check"] = {k: rep[k] for k in ("ok", "tip_error_hold_max_m", "max_tip_speed_m_s")}
    manifest["physics"] = {sid: {k: v for k, v in json.loads((run_dir / "physics" / sid / "summary.json").read_text()).items()
                                 if k in ("part", "checks", "pass", "thresholds", "sphere_lead_max_m", "visible_tip_penetration_max_m")}
                           for sid, part in parts}
    manifest["status"] = "baked"
    # keep render records of a previous pass only if they refer to this very trajectory
    if old_manifest and old_manifest.get("trajectory_hash") == traj_hash:
        manifest["render"] = old_manifest.get("render", {})
        manifest["status"] = old_manifest.get("status", "baked")
    manifest_path.write_text(json.dumps(manifest, indent=1))
    (run_dir / "scene.json").write_text(scene_json.read_text())        # camera names, ego visibility list, anchors used
    (run_dir / "sequence.yaml").write_text(seq_path.read_text())      # the authored or generated sequence this run executed
    with open(run_dir / "events.jsonl", "w") as f:
        for e in tmeta["events"]:
            f.write(json.dumps({"source": "planned", **e}) + "\n")
        for e in actual_events:
            f.write(json.dumps({"source": "measured", **e}) + "\n")
    print(f"[6/6] records: manifest.json ({manifest['status']}, trajectory {traj_hash[:12]}…), events.jsonl "
          f"({len(tmeta['events'])} planned + {len(actual_events)} measured)")
    return 0
