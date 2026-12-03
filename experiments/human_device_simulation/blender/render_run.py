"""Render one camera of a baked run to numbered PNG frames (resumable), with a render report.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/render_run.py -- \
      --run-dir <run> --view external|ego|detail --profile-json <profile.json> [--frame-start 0 --frame-end N]
      [--resume] [--allow-software-gl] [--max-frames K]

Frames: <run>/frames/<view>/frame_%06d.png, frame index = video frame (t = index / fps). With --resume, frames whose
PNG already exists are skipped. Writes <run>/frames/<view>/render_report.json (engine, device, GL renderer, s/frame,
frames rendered/skipped, resolution, samples) — the truth about what rendered this view.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blender_args import parse_script_args  # noqa: E402
from device_video.frames_util import frame_list  # noqa: E402



def _read_report(path):
    """render_report.json is shared by the chunks of one camera: another chunk may be writing it; retry, then treat it as absent."""
    for _ in range(5):
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            time.sleep(1.0)
    print(f"[render_run] {path} unreadable after retries (another chunk writing?); starting a fresh report")
    return {}

def configure(scene, prof, device, allow_software_gl):
    scene.render.engine = prof["engine"]
    scene.render.resolution_x, scene.render.resolution_y = prof["width"], prof["height"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    info = {"engine": prof["engine"], "device": device, "compute_device_type": None, "compute_devices": []}
    if prof["engine"] == "CYCLES":
        scene.cycles.samples = prof["samples"]
        scene.cycles.use_denoising = prof.get("denoise", True)
        scene.cycles.max_bounces = prof.get("max_bounces", 8)
        if device == "GPU":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            chosen = None
            for dev_type in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = dev_type
                except TypeError:
                    continue
                prefs.refresh_devices()
                if any(d.type == dev_type for d in prefs.devices):
                    chosen = dev_type
                    break
            if chosen is None:
                raise RuntimeError("Cycles GPU requested but no OPTIX/CUDA device was found")
            for d in prefs.devices:
                d.use = d.type == chosen
            scene.cycles.device = "GPU"
            info["compute_device_type"] = chosen
            info["compute_devices"] = [d.name for d in prefs.devices if d.use]
        else:
            scene.cycles.device = "CPU"
    else:
        scene.eevee.taa_render_samples = prof["samples"]
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--view", required=True, help="external | ego | detail | another fixed camera of the scene yaml (front)")
    ap.add_argument("--fixed-camera-json", default=None,
                    help="{position_m, look_at_m, lens_mm}: makes cam.<view> when the bake predates this camera (2026-12-02: front)")
    ap.add_argument("--profile-json", required=True)
    ap.add_argument("--device", default="GPU", choices=["GPU", "CPU"])
    ap.add_argument("--frame-start", type=int, default=None)
    ap.add_argument("--frame-end", type=int, default=None)
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--frame-step", type=int, default=1, help="render every N-th frame of the range (the user loop: 36 = one per 1.2 s tick)")
    ap.add_argument("--frames-dir", default=None, help="write the frames and the report here instead of run_dir/frames/<profile>/<view>")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--allow-software-gl", action="store_true")
    ap.add_argument("--lens-mm", type=float, default=None,
                    help="camera lens override for pose exploration (tools/check_frames.py); the production arrays render the lens baked into the scene")
    a = parse_script_args(ap)
    run_dir = Path(a.run_dir)
    prof = json.loads(Path(a.profile_json).read_text())
    manifest = json.loads((run_dir / "manifest.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str((run_dir / "scene.blend").resolve()))
    scene = bpy.context.scene
    cam_name = {"external": "cam.external", "ego": "cam.ego", "detail": "cam.detail"}.get(a.view, f"cam.{a.view}")
    if cam_name not in bpy.data.objects:
        if not a.fixed_camera_json:
            raise KeyError(f"{cam_name} is not in the bake and no --fixed-camera-json was given")
        from mathutils import Vector
        spec = json.loads(a.fixed_camera_json)                           # a fixed camera added to the scene yaml after this bake
        cam_data = bpy.data.cameras.new(cam_name); cam_data.lens = float(spec["lens_mm"]); cam_data.clip_start = 0.02
        cam = bpy.data.objects.new(cam_name, cam_data); scene.collection.objects.link(cam)
        cam.location = spec["position_m"]
        cam.rotation_euler = (Vector(spec["look_at_m"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = bpy.data.objects[cam_name]
    if a.lens_mm is not None:
        scene.camera.data.lens = a.lens_mm
    if scene.render.fps != manifest["timing"]["fps"]:
        raise RuntimeError(f"scene fps {scene.render.fps} != manifest fps {manifest['timing']['fps']}")
    n_frames = manifest["timing"]["n_frames"]
    f0 = a.frame_start if a.frame_start is not None else 0
    f1 = a.frame_end if a.frame_end is not None else n_frames - 1
    if a.max_frames is not None:
        f1 = min(f1, f0 + a.max_frames - 1)
    frames_dir = Path(a.frames_dir) if a.frames_dir else run_dir / "frames" / prof["profile"] / a.view   # profile-specific: never mixes resolutions
    frames_dir.mkdir(parents=True, exist_ok=True)
    if "trajectory_hash" not in manifest:
        raise KeyError("manifest.json has no trajectory_hash; re-run `device_video run` to refresh the records")
    rep_path = frames_dir / "render_report.json"
    if a.resume and rep_path.exists():
        old = _read_report(rep_path)
        same = (old.get("profile", {}).get("width"), old.get("profile", {}).get("height"), old.get("engine"), old.get("trajectory_hash")) == \
               (prof["width"], prof["height"], prof["engine"], manifest["trajectory_hash"])
        if not same:
            raise RuntimeError(f"--resume refused: existing frames in {frames_dir} were rendered with a different profile/engine/"
                               f"trajectory ({old.get('profile', {}).get('width')}x{old.get('profile', {}).get('height')}, {old.get('engine')}, "
                               f"{str(old.get('trajectory_hash'))[:12]}…); delete them or render without --resume")
    info = configure(scene, prof, a.device, a.allow_software_gl)
    info["egl_vendor_env"] = os.environ.get("__EGL_VENDOR_LIBRARY_FILENAMES")
    # Camera-only visibility adjustment for the first-person view (spec 12.1): head-interior meshes listed in
    # scene.json are hidden for this render only; nothing else changes and the list is recorded in the report.
    hidden = []
    scene_json = run_dir / "scene.json"
    if a.view == "ego":
        if not scene_json.exists():
            raise FileNotFoundError(f"{scene_json} missing: the ego view needs the scene's ego_hide_objects list")
        for name in json.loads(scene_json.read_text()).get("ego_hide_objects", []):
            obj = bpy.data.objects.get(name)
            if obj is None:
                raise KeyError(f"ego_hide_objects: {name!r} not in the scene")
            obj.hide_render = True
            hidden.append(name)
    info["hidden_for_this_camera"] = hidden
    times, skipped = [], 0
    t_begin = time.perf_counter()
    frames = frame_list(f0, f1, a.frame_step)
    rendered = []
    for f in frames:
        out = frames_dir / f"frame_{f:06d}.png"
        if a.resume and out.exists() and out.stat().st_size > 0:
            skipped += 1
            continue
        scene.frame_set(f)
        scene.render.filepath = str(out.with_suffix(""))
        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        times.append(round(time.perf_counter() - t0, 3))
        if len(times) == 1 and prof["engine"] == "BLENDER_EEVEE_NEXT":
            import gpu
            renderer = gpu.platform.renderer_get()
            info["gpu_renderer"] = renderer
            if a.device == "GPU" and re.search(r"llvmpipe|softpipe|swrast", renderer, re.IGNORECASE) and not a.allow_software_gl:
                raise RuntimeError(f"EEVEE on software GL ({renderer}); refusing to render the run with it")
        rendered.append(f)
        if len(times) % 10 == 1 or f == frames[-1]:
            done = len(times) + skipped
            total = len(frames)
            el = time.perf_counter() - t_begin
            eta = (el / max(1, len(times))) * (total - done) if times else 0
            print(f"[render_run] {a.view} frame {f}/{f1} ({done}/{total}, {100 * done / total:.0f}%) "
                  f"{times[-1]:.2f}s elapsed {el:.0f}s eta {eta:.0f}s", flush=True)
    report = dict(info, view=a.view, camera=cam_name, lens_mm=float(scene.camera.data.lens), lens_mm_override=a.lens_mm,
                  profile=prof, blender_version=bpy.app.version_string,
                  width=prof["width"], height=prof["height"], samples=prof["samples"], fps=scene.render.fps,
                  frame_start=f0, frame_end=f1, frame_step=a.frame_step, frames=frames, frames_rendered=len(times), frames_skipped=skipped,
                  seconds_per_frame_mean=(round(sum(times) / len(times), 3) if times else None),
                  first_frame_s=(times[0] if times else None), total_s=round(time.perf_counter() - t_begin, 1),
                  trajectory_hash=manifest["trajectory_hash"], inputs_hash=manifest.get("inputs_hash"))
    rep_path = frames_dir / "render_report.json"
    if rep_path.exists() and a.resume:
        old = _read_report(rep_path)
        report["previous_reports"] = old.get("previous_reports", []) + [{k: old.get(k) for k in ("frames_rendered", "seconds_per_frame_mean", "total_s")}]
    tmp = rep_path.with_suffix(f".json.{os.getpid()}")
    tmp.write_text(json.dumps(report, indent=2)); os.replace(tmp, rep_path)            # atomic: other chunks never see a half-written file
    print(f"[render_run] {a.view}: rendered {len(times)} frames, skipped {skipped}; "
          f"{report['seconds_per_frame_mean']} s/frame; wrote {rep_path}")


main()
