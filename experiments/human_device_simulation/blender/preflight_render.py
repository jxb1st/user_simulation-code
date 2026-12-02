"""Stage A preflight: build a trivial animated scene and render it headless.

Run inside Blender:
  blender --background --disable-autoexec --python-exit-code 1 --python blender/preflight_render.py -- \
      --out-dir DIR --engine {BLENDER_EEVEE_NEXT,CYCLES} --device {CPU,GPU} --frames 60 --width 960 --height 540
Writes DIR/frames/frame_NNNNNN.png and DIR/render_report.json (measured seconds per frame).
"""
import argparse
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402


def build_scene(frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, frames - 1
    scene.render.fps = 30

    bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
    floor = bpy.context.active_object
    m = bpy.data.materials.new("floor")
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.62, 0.62, 0.64, 1)
    floor.data.materials.append(m)

    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(-1.0, 0, 0.3))
    cube = bpy.context.active_object
    cm = bpy.data.materials.new("cube")
    cm.use_nodes = True
    cm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.20, 0.55, 0.45, 1)
    cube.data.materials.append(cm)
    cube.keyframe_insert("location", frame=0)
    cube.keyframe_insert("rotation_euler", frame=0)
    cube.location = (1.0, 0, 0.3)
    cube.rotation_euler = (0, 0, math.pi)
    cube.keyframe_insert("location", frame=frames - 1)
    cube.keyframe_insert("rotation_euler", frame=frames - 1)

    bpy.ops.object.light_add(type="SUN", location=(2, -2, 4))
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.rotation_euler = (0.7, 0.2, 0.6)
    bpy.ops.object.light_add(type="AREA", location=(-1.5, -2.5, 3))
    area = bpy.context.active_object
    area.data.energy = 400
    area.data.size = 2
    area.rotation_euler = (0.6, -0.3, -0.4)

    bpy.ops.object.camera_add(location=(0, -4.5, 2.2), rotation=(1.15, 0, 0))
    scene.camera = bpy.context.active_object
    return scene


def configure_engine(scene, a):
    scene.render.engine = a.engine
    scene.render.resolution_x, scene.render.resolution_y = a.width, a.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    info = {"engine": a.engine, "device": a.device, "compute_device_type": None, "compute_devices": []}
    if a.engine == "CYCLES":
        scene.cycles.samples = a.samples
        scene.cycles.use_denoising = True
        if a.device == "GPU":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            chosen = None
            for dev_type in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = dev_type
                except TypeError:
                    continue
                (prefs.refresh_devices if hasattr(prefs, "refresh_devices") else prefs.get_devices)()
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
        scene.eevee.taa_render_samples = a.samples
    return info


def gpu_renderer_name():
    try:
        import gpu
        return gpu.platform.renderer_get()
    except Exception as e:  # no GPU context (e.g. Cycles-only CPU run)
        return f"unavailable: {e}"


def gpu_vendor_name():
    try:
        import gpu
        return gpu.platform.vendor_get()
    except Exception as e:
        return f"unavailable: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engine", choices=["BLENDER_EEVEE_NEXT", "CYCLES"], required=True)
    ap.add_argument("--device", choices=["CPU", "GPU"], default="GPU")
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=540)
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--allow-software-gl", action="store_true",
                    help="do not fail when a GPU EEVEE render lands on a software GL renderer (llvmpipe)")
    a = parse_script_args(ap)

    out = Path(a.out_dir)
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene = build_scene(a.frames)
    info = configure_engine(scene, a)
    info["egl_vendor_env"] = os.environ.get("__EGL_VENDOR_LIBRARY_FILENAMES")
    times = []
    for f in range(a.frames):
        scene.frame_set(f)
        scene.render.filepath = str(frames_dir / f"frame_{f:06d}")
        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        times.append(round(time.perf_counter() - t0, 3))
        print(f"[preflight_render] frame {f + 1}/{a.frames} {times[-1]:.2f}s", flush=True)
        if f == 0 and a.engine == "BLENDER_EEVEE_NEXT":
            # The GL context exists only after the first render; check the renderer now, before spending more frames.
            renderer = gpu_renderer_name()
            info["gpu_vendor"] = gpu_vendor_name()
            print(f"[preflight_render] GL renderer: {renderer} / vendor: {info['gpu_vendor']}", flush=True)
            if a.device == "GPU" and re.search(r"llvmpipe|softpipe|swrast", renderer, re.IGNORECASE) \
                    and not a.allow_software_gl:
                raise RuntimeError(f"EEVEE requested on GPU but the GL renderer is {renderer!r} (software); export "
                                   "__EGL_VENDOR_LIBRARY_FILENAMES (config tools.blender_env) or pass --allow-software-gl")
    report = dict(info, blender_version=bpy.app.version_string, gpu_renderer=gpu_renderer_name(),
                  width=a.width, height=a.height, samples=a.samples, frames=a.frames,
                  first_frame_s=times[0],
                  seconds_per_frame_mean=round(sum(times[1:]) / (len(times) - 1), 3) if len(times) > 1 else times[0],
                  seconds_per_frame_list=times)
    (out / "render_report.json").write_text(json.dumps(report, indent=2))
    print("[preflight_render] wrote", out / "render_report.json")


main()
