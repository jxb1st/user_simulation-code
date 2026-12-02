"""Stage A preflight commands: physics trace, video encode check, Gate A report."""
import json
import re
from pathlib import Path

from device_video import physics, video
from device_video.paths import load_project_config

FINAL_PIXELS = 1920 * 1080
SOFTWARE_GL = re.compile(r"llvmpipe|softpipe|swrast", re.IGNORECASE)
RENDER_RUNS = ("eevee_gpu", "eevee_software_gl", "eevee_egl_nvidia", "eevee_egl_nvidia_device", "eevee_vulkan",
               "cycles_gpu", "cycles_cpu_login", "eevee_login")


def _final_frames(cfg):
    return 2 * 3 * 45 * cfg["rates"]["video_fps"]          # two devices, three views, ~45 s each


def physics_main(out_dir):
    summary = physics.button_contact_test(out_dir)
    print(json.dumps({"pass": summary["pass"], "checks": summary["checks"],
                      "positive_min_q_mm": round(summary["positive"]["min_button_q_m"] * 1e3, 3),
                      "negative_max_abs_q_mm": round(summary["negative"]["max_abs_button_q_m"] * 1e3, 4)},
                     indent=2))
    return 0 if summary["pass"] else 1


def video_checks(info, n_png, fps, width, height):
    """Named checks of an encoded clip against its source frames (spec 12.3)."""
    return {"frame_count": info["frames"] == n_png,
            "fps": abs(info["fps"] - fps) < 1e-6,
            "duration": abs(info["duration_s"] - info["frames"] / fps) < 1.0 / fps,
            "dimensions": (info["width"], info["height"]) == (width, height)}


def video_main(frames_dir, out, fps):
    out = Path(out)
    nums = video.list_frames(frames_dir)
    mp4 = video.encode_frames(frames_dir, out, fps=fps, expected_first=0)
    info = video.probe(mp4)
    video.decode_check(mp4)
    w, h = video.png_size(Path(frames_dir) / f"frame_{nums[0]:06d}.png")
    checks = video_checks(info, len(nums), fps, w, h)
    last_i = max(0, info["frames"] - 1)
    first = video.extract_frame(mp4, 0, out.with_name(out.stem + "_first.png"))
    last = video.extract_frame(mp4, last_i, out.with_name(out.stem + "_last.png"))
    motion = video.mean_abs_diff(first, last)
    poster = video.extract_frame(mp4, last_i // 2, out.with_name(out.stem + "_poster.png"))
    checks["motion"] = motion >= 1.0
    checks["at_least_two_frames"] = info["frames"] >= 2
    rep = {"video": str(mp4), "first_frame": nums[0], "frame_count_png": len(nums), "probe": info,
           "motion_mean_abs_diff": round(motion, 3), "poster": str(poster), "checks": checks,
           "ok": all(checks.values())}
    out.with_suffix(".mp4.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return 0 if rep["ok"] else 1


def estimate_render(seconds_per_frame_sample, sample_pixels, target_pixels, total_frames):
    spf = seconds_per_frame_sample * target_pixels / sample_pixels
    return {"seconds_per_frame_scaled": spf, "device_hours": spf * total_frames / 3600,
            "note": "linear pixel scaling from a short measured sample; not a promise"}


def _load_json(p):
    return json.loads(Path(p).read_text()) if Path(p).exists() else None


def _exit_code(d, name):
    f = d / f"{name}.exit"
    if not f.exists():
        return None
    txt = f.read_text().strip()
    return int(txt.split("=")[-1]) if txt else None


def build_report(preflight_dir):
    cfg = load_project_config()
    d = Path(preflight_dir)
    final_frames = _final_frames(cfg)
    renders = {}
    for name in RENDER_RUNS:
        rr = _load_json(d / name / "render_report.json")
        pv = _load_json(d / name / "preview.mp4.json")
        code = _exit_code(d, name)
        log = str(d / f"{name}.log") if (d / f"{name}.log").exists() else None
        if rr is None:
            renders[name] = {"status": "not_run" if code is None else f"failed (exit {code})", "log": log}
            continue
        if code not in (None, 0):
            renders[name] = {"status": f"failed (exit {code})", "log": log, "render": rr}
            continue
        software = bool(rr.get("device") == "GPU" and SOFTWARE_GL.search(rr.get("gpu_renderer") or ""))
        if rr["frames"] < 2 or rr["seconds_per_frame_mean"] <= 0:
            est = {"status": "insufficient_sample"}
        else:
            est = estimate_render(rr["seconds_per_frame_mean"], rr["width"] * rr["height"], FINAL_PIXELS, final_frames)
            est["device"] = "software_gl" if software else (rr.get("compute_device_type") or rr.get("gpu_renderer")
                                                              if rr["device"] == "GPU" else "CPU")
        renders[name] = {"status": "software_gl" if software else "ok", "render": rr, "preview": pv,
                         "final_estimate": est, "log": log}
    physics_summary, physics_source = None, None
    for cand in ("physics", "physics_login_node"):
        if (d / cand / "summary.json").exists():
            physics_summary, physics_source = _load_json(d / cand / "summary.json"), cand
            break
    usable = [(n, r) for n, r in renders.items() if r["status"] == "ok" and r.get("preview") and r["preview"].get("ok")
              and r["final_estimate"].get("status") != "insufficient_sample"]
    headline = None
    if usable:
        n, r = min(usable, key=lambda nr: nr[1]["final_estimate"]["device_hours"])
        headline = {"run": n, **r["final_estimate"]}
    return {"schema_version": "1.1",
            "doctor_login": _load_json(d / "preflight_login_node.json"),
            "doctor_compute": _load_json(d / "preflight_compute_node.json"),
            "renders": renders,
            "headline_estimate": headline,
            "physics": {**physics_summary, "source": physics_source} if physics_summary else {"pass": None, "status": "not_run"},
            "browser_playback": "pending (no browser on the cluster; user verifies the served page)",
            "gate_a": bool(usable and physics_summary and physics_summary.get("pass") is True)}


def report_main(preflight_dir, out):
    rep = build_report(preflight_dir)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2))
    print(f"gate_a={rep['gate_a']}  renders=" + ", ".join(f"{k}:{v['status']}" for k, v in rep["renders"].items()))
    if rep["headline_estimate"]:
        h = rep["headline_estimate"]
        print(f"headline: {h['run']} → {h['seconds_per_frame_scaled']:.2f} s/frame at 1080p, {h['device_hours']:.1f} device-hours")
    return 0 if rep["gate_a"] else 1
