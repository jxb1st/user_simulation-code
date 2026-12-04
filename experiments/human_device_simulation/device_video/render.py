"""`render`: render a baked run's cameras (locally, or print the SLURM command) and encode verified MP4s.

  python -m device_video render --run <run_id> --profile preview --views all [--local] [--resume] [--max-frames K]
  python -m device_video render --run <run_id> --profile preview --encode-only

Outputs are profile-specific: frames in runs/<run_id>/frames/<profile>/<view>/frame_%06d.png with a render_report.json
per view (engine, device, GL renderer, s/frame, profile, trajectory_hash), videos in runs/<run_id>/videos/<profile>/
<view>.mp4 (+ .json with the probe, checks and poster). Encoding refuses incomplete frame sets, frames rendered with a
different profile, and frames rendered from a different bake (trajectory hash).
"""
import json
import os
from pathlib import Path

import yaml

from device_video import video
from device_video.build import blender_cmd
from device_video.paths import CONFIG_DIR, EXPERIMENT_DIR, REPO_ROOT, blender_env, load_project_config, outputs_dir, reports_dir
from device_video.run import render_status
from device_video.subproc import run_logged

VIEWS = ("external", "ego", "detail")


def load_profile(name):
    p = Path(name) if Path(name).exists() else CONFIG_DIR / "render" / f"{name}.yaml"
    return yaml.safe_load(p.read_text())


def encode_view(run_dir, view, n_frames, fps, prof, trajectory_hash):
    run_dir = Path(run_dir)
    frames_dir = run_dir / "frames" / prof["profile"] / view
    out = run_dir / "videos" / prof["profile"] / f"{view}.mp4"
    report_path = frames_dir / "render_report.json"
    if not report_path.exists():
        raise FileNotFoundError(f"{view}: no render_report.json in {frames_dir} (frames must come from render_run.py)")
    report = json.loads(report_path.read_text())
    rp = report.get("profile", {})
    if (rp.get("width"), rp.get("height")) != (prof["width"], prof["height"]):
        raise ValueError(f"{view}: frames were rendered with profile {rp.get('width')}x{rp.get('height')}, "
                         f"not profile {prof['profile']} ({prof['width']}x{prof['height']})")
    if report.get("trajectory_hash") != trajectory_hash:
        raise ValueError(f"{view}: frames come from trajectory {str(report.get('trajectory_hash'))[:12]}…, the run's trajectory is "
                         f"{str(trajectory_hash)[:12]}… (re-render after a re-bake)")
    nums = video.list_frames(frames_dir)
    if len(nums) != n_frames or nums[0] != 0:
        raise ValueError(f"{view}: {len(nums)} frames starting at {nums[0]}, expected {n_frames} starting at 0 (render incomplete)")
    mp4 = video.encode_frames(frames_dir, out, fps=fps, expected_first=0, expected_count=n_frames)
    info = video.probe(mp4)
    video.decode_check(mp4)
    # motion: mean |frame_0 - frame_k| over the frame (0-255 scale) at 1/4, 1/2, 3/4 and the end; a still image scores ~0, encoder
    # noise < 0.1. 0.3 (was 1.0) keeps a short panel task seen from the far external camera (~0.6) from being flagged as static.
    motion = video.motion_score(mp4, n_frames, out.parent / "probe")
    checks = {"frame_count": info["frames"] == n_frames, "fps": abs(info["fps"] - fps) < 1e-6,
              "duration": abs(info["duration_s"] - n_frames / fps) < 1.0 / fps,
              "dimensions": (info["width"], info["height"]) == (prof["width"], prof["height"]),
              "motion": motion >= 0.3}
    poster = video.extract_frame(mp4, n_frames // 2, out.with_name(f"{view}_poster.png"))
    if all(checks.values()):                                               # the video is the product: its PNG frames go (quota, 2026-12-03);
        for f in frames_dir.glob("frame_*.png"):                           # render_report.json and the logs stay (the manifest cites them)
            f.unlink()
    rep = {"video": str(mp4), "probe": info, "checks": checks, "ok": all(checks.values()), "poster": str(poster),
           "render_report": report, "frame_count_png": len(nums), "trajectory_hash": trajectory_hash, "profile": prof["profile"],
           "last_sample_time_s": (n_frames - 1) / fps, "encoded_duration_s": info["duration_s"], "motion_score": round(motion, 3)}
    out.with_suffix(".mp4.json").write_text(json.dumps(rep, indent=1))
    return rep


def _run_dir_ok(run_id):
    """The baked run's directory, or a RuntimeError naming what is missing (manifest.json, scene.blend, trajectory_hash)."""
    cfg = load_project_config()
    run_dir = outputs_dir(cfg) / "runs" / run_id
    if not (run_dir / "manifest.json").exists() or not (run_dir / "scene.blend").exists():
        raise RuntimeError(f"render: {run_dir} has no baked run (manifest.json / scene.blend missing)")
    if "trajectory_hash" not in json.loads((run_dir / "manifest.json").read_text()):
        raise RuntimeError(f"render: {run_dir}/manifest.json has no trajectory_hash; re-run `python -m device_video run`")
    return run_dir


def _blender_call(args, log_path):
    """One blender/render_run.py subprocess; raises RuntimeError with the log tail on a non-zero exit."""
    cfg = load_project_config()
    env = {**os.environ, **blender_env(cfg)}
    proc = run_logged(blender_cmd(cfg, "render_run.py", args), reports_dir(cfg) / "commands.jsonl", cwd=EXPERIMENT_DIR, env=env, check=False, capture=True)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    Path(log_path).write_text((proc.stdout or "") + (proc.stderr or ""))
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout or "").splitlines()[-8:])
        raise RuntimeError(f"render_run exit {proc.returncode}; see {log_path}\n{tail}")


def _fixed_camera_args(run_dir, view):
    """`--fixed-camera-json` for a fixed camera the scene yaml names but the bake does not hold (2026-12-02: `front` added after the
    re-enactment bakes); [] when the bake has the camera. Raises for a view that neither has."""
    if view in VIEWS:                                                       # every bake holds the three standard cameras
        return []
    info = json.loads((Path(run_dir) / "scene.json").read_text())
    if view in info["cameras"]:
        return []
    for path in sorted((CONFIG_DIR / "scenes").glob("*.yaml")):
        sc = yaml.safe_load(path.read_text())
        if sc.get("scene_id") == info["scene_id"]:
            spec = sc["cameras"].get(view)
            if spec and "position_m" in spec:
                return ["--fixed-camera-json", json.dumps({k: spec[k] for k in ("position_m", "look_at_m", "lens_mm")})]
            break
    raise KeyError(f"view {view!r}: not a camera of the bake {sorted(info['cameras'])} nor a fixed camera of the scene yaml")


def render_frames(run_id, profile, view, frame_start, frame_end, frame_step, frames_dir, device="GPU", resume=False):
    """Render every `frame_step`-th frame of [frame_start, frame_end] of one view of a baked run at `profile` into `frames_dir`
    (the user loop's per-tick frames: outside the run's own frame sets). No --resume by default: the loop's successive prefix bakes
    carry different trajectory hashes and render_run.py would refuse to extend the directory. Returns render_run.py's report dict;
    raises RuntimeError naming the view and the range when Blender fails."""
    run_dir = _run_dir_ok(run_id)
    prof = load_profile(profile)
    frames_dir = Path(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    prof_json = frames_dir.parent / f"render_profile_{prof['profile']}.json"
    if not prof_json.exists() or json.loads(prof_json.read_text()) != prof:
        prof_json.write_text(json.dumps(prof, indent=1))
    args = ["--run-dir", str(run_dir), "--view", view, "--profile-json", str(prof_json), "--device", device,
            "--frame-start", str(int(frame_start)), "--frame-end", str(int(frame_end)), "--frame-step", str(int(frame_step)),
            "--frames-dir", str(frames_dir)] + (["--resume"] if resume else []) + _fixed_camera_args(run_dir, view)
    try:
        _blender_call(args, frames_dir / f"render_{frame_start}_{frame_end}.log")
    except RuntimeError as e:
        raise RuntimeError(f"render_frames: {view} {frame_start} {frame_end} step {frame_step} at {prof['profile']} failed: {e}") from e
    return json.loads((frames_dir / "render_report.json").read_text())


def render_main(run_id, profile, views, local=False, resume=False, max_frames=None, encode_only=False, device="GPU",
                allow_software_gl=False, no_encode=False) -> int:
    cfg = load_project_config()
    run_dir = outputs_dir(cfg) / "runs" / run_id
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.exists() or not (run_dir / "scene.blend").exists():
        print(f"render: {run_dir} has no baked run (manifest.json / scene.blend missing); run `python -m device_video run` first")
        return 2
    manifest = json.loads(manifest_path.read_text())
    if "trajectory_hash" not in manifest:
        print("render: manifest has no trajectory_hash; re-run `python -m device_video run` to refresh the records")
        return 2
    prof = load_profile(profile)
    prof_json = run_dir / f"render_profile_{prof['profile']}.json"
    if not prof_json.exists() or json.loads(prof_json.read_text()) != prof:
        tmp = prof_json.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(prof, indent=1))
        tmp.replace(prof_json)                                         # atomic: array tasks may write concurrently
    view_list = list(VIEWS) if views in ("all", None) else [v.strip() for v in views.split(",")]
    n_frames, fps = manifest["timing"]["n_frames"], manifest["timing"]["fps"]
    log = reports_dir(cfg) / "commands.jsonl"
    if not encode_only:
        if not local:
            slurm = REPO_ROOT / "submit_jobs" / "human_device_simulation_render.slurm"
            print("render: GPU rendering is submitted as a SLURM job (not submitted by this command). From the repo root:")
            print(f"  sbatch --export=ALL,RUN_ID={run_id},PROFILE={prof['profile']} {slurm.relative_to(REPO_ROOT)}")
            print(f"  then: python -m device_video render --run {run_id} --profile {prof['profile']} --encode-only")
            return 0
        env = {**os.environ, **blender_env(cfg)}
        for view in view_list:
            args = ["--run-dir", str(run_dir), "--view", view, "--profile-json", str(prof_json), "--device", device] + _fixed_camera_args(run_dir, view)
            if resume:
                args.append("--resume")
            if max_frames is not None:
                args += ["--max-frames", str(max_frames)]
            if allow_software_gl:
                args.append("--allow-software-gl")
            proc = run_logged(blender_cmd(cfg, "render_run.py", args), log, cwd=EXPERIMENT_DIR, env=env, check=False, capture=True)
            log_file = run_dir / f"render_{prof['profile']}_{view}.log"
            log_file.write_text((proc.stdout or "") + (proc.stderr or ""))
            tail = [l for l in (proc.stdout or "").splitlines() if l.startswith("[render_run]")]
            print("\n".join(tail[-2:]) if tail else (proc.stdout or "")[-500:])
            if proc.returncode != 0:
                print(f"render: view {view} failed (exit {proc.returncode}); see {log_file}")
                return 1
    if (max_frames is not None or no_encode) and not encode_only:
        print("render: frames rendered; encoding skipped (run --encode-only once all views are complete)")
        return 0
    results = {}
    for view in view_list:
        try:
            rep = encode_view(run_dir, view, n_frames, fps, prof, manifest["trajectory_hash"])
        except (FileNotFoundError, ValueError) as e:
            print(f"render: encode {view}: {e}")
            return 1
        results[view] = rep
        print(f"render: {prof['profile']}/{view}.mp4 ok={rep['ok']} {rep['probe']['frames']} frames {rep['probe']['width']}x{rep['probe']['height']} "
              f"@ {rep['probe']['fps']:.0f} fps, {rep['probe']['duration_s']:.2f} s; checks {rep['checks']}")
    manifest = json.loads(manifest_path.read_text())                   # re-read: another task may have encoded meanwhile
    rec = manifest.setdefault("render", {}).setdefault(prof["profile"], {})
    for view, r in results.items():
        rr = r["render_report"] or {}
        rec[view] = {"ok": r["ok"], "engine": rr.get("engine"), "device": rr.get("compute_device_type"), "gpu_renderer": rr.get("gpu_renderer"),
                     "seconds_per_frame": rr.get("seconds_per_frame_mean"), "frames": r["probe"]["frames"],
                     "resolution": [r["probe"]["width"], r["probe"]["height"]], "hidden_for_this_camera": rr.get("hidden_for_this_camera", []),
                     "trajectory_hash": r["trajectory_hash"]}
    manifest["status"] = render_status(prof["profile"], {v: rec.get(v, {}).get("ok") for v in manifest["cameras"]}, manifest["cameras"])
    manifest_path.write_text(json.dumps(manifest, indent=1))
    print(f"render: manifest status {manifest['status']}")
    return 0 if all(r["ok"] for r in results.values()) else 1
