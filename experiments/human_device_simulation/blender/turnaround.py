"""Render turnaround stills of a saved scene (device or human) for the asset audit.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/turnaround.py -- \
      --blend <scene.blend> --out-dir <dir> [--engine BLENDER_EEVEE_NEXT|CYCLES] [--device GPU|CPU]
      [--width 640 --height 480 --samples 16] [--pose <pivot_object>=<value> ...] [--tag open]
      [--views front,side,back,top,three_quarter] [--target x,y,z] [--distance 1.6]

Views orbit the scene's bounding-box centre (or --target). --pose sets a joint pivot (hinge: rotation about local Z in
radians; slide: translation along local Z in metres) before rendering, so open/closed states can be compared.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402

VIEW_DIRS = {  # unit vector from target toward the camera, +Z up, device front faces -Y
    "front": (0.0, -1.0, 0.25), "side": (1.0, 0.0, 0.25), "back": (0.0, 1.0, 0.25), "top": (0.0, -0.001, 1.0),
    "three_quarter": (0.8, -0.8, 0.45), "three_quarter_left": (-0.8, -0.8, 0.45), "detail": (0.35, -1.0, 0.1),
}


def scene_bbox():
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                lo = [min(a, b) for a, b in zip(lo, p)]
                hi = [max(a, b) for a, b in zip(hi, p)]
    return Vector(lo), Vector(hi)


def apply_pose(spec):
    """Set a joint pivot to a value in ITS OWN local frame: hinge = rotation about local Z (rad), slide = translation
    along local Z (m). The rest basis stored by the builders keeps the pivot's orientation intact."""
    name, value = spec.split("=")
    o = bpy.data.objects[name]
    jt = o.get("joint_type")
    if "rest_basis" not in o:
        raise KeyError(f"{name}: pivot has no rest_basis property (rebuild the device scene)")
    rest = Matrix([list(o["rest_basis"][i * 4:(i + 1) * 4]) for i in range(4)])
    if jt == "hinge":
        delta = Matrix.Rotation(float(value), 4, "Z")
    elif jt == "slide":
        delta = Matrix.Translation((0.0, 0.0, float(value)))
    else:
        raise ValueError(f"{name} is not a joint pivot (joint_type={jt!r})")
    o.matrix_basis = rest @ delta


def configure(scene, a):
    scene.render.engine = a.engine
    scene.render.resolution_x, scene.render.resolution_y = a.width, a.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if a.engine == "CYCLES":
        scene.cycles.samples = a.samples
        scene.cycles.use_denoising = True
        if a.device == "GPU":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for dev_type in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = dev_type
                except TypeError:
                    continue
                prefs.refresh_devices()
                if any(d.type == dev_type for d in prefs.devices):
                    break
            else:
                raise RuntimeError("no OPTIX/CUDA device for Cycles GPU")
            for d in prefs.devices:
                d.use = d.type == prefs.compute_device_type
            scene.cycles.device = "GPU"
    else:
        scene.eevee.taa_render_samples = a.samples
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.35, 0.37, 0.4, 1.0)
    bg.inputs["Strength"].default_value = 0.8


def add_lights(center, radius):
    bpy.ops.object.light_add(type="AREA", location=(center.x - radius, center.y - 2 * radius, center.z + 2 * radius))
    key = bpy.context.active_object
    key.data.energy = 250 * radius * radius
    key.data.size = 2 * radius
    key.rotation_euler = (math.radians(55), 0.0, math.radians(-25))
    bpy.ops.object.light_add(type="AREA", location=(center.x + 2 * radius, center.y - radius, center.z + radius))
    fill = bpy.context.active_object
    fill.data.energy = 90 * radius * radius
    fill.data.size = 3 * radius
    fill.rotation_euler = (math.radians(60), 0.0, math.radians(60))
    bpy.ops.object.light_add(type="SUN", location=(0, 0, 5))
    sun = bpy.context.active_object
    sun.data.energy = 1.5
    sun.rotation_euler = (math.radians(35), math.radians(-20), math.radians(40))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engine", default="BLENDER_EEVEE_NEXT", choices=["BLENDER_EEVEE_NEXT", "CYCLES"])
    ap.add_argument("--device", default="GPU", choices=["GPU", "CPU"])
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--views", default="front,side,back,three_quarter")
    ap.add_argument("--pose", action="append", default=[])
    ap.add_argument("--tag", default="")
    ap.add_argument("--target", default=None)
    ap.add_argument("--distance", type=float, default=None)
    a = parse_script_args(ap)

    bpy.ops.wm.open_mainfile(filepath=str(Path(a.blend).resolve()))
    scene = bpy.context.scene
    for p in a.pose:
        apply_pose(p)
    bpy.context.view_layer.update()
    lo, hi = scene_bbox()
    center = (lo + hi) / 2 if a.target is None else Vector([float(v) for v in a.target.split(",")])
    radius = max((hi - lo).length / 2, 0.05)
    dist = a.distance or radius * 2.6
    configure(scene, a)
    add_lights(center, radius)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.lens = 45
    scene.camera = cam
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for view in a.views.split(","):
        d = Vector(VIEW_DIRS[view]).normalized()
        cam.location = center + d * dist
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        tag = f"_{a.tag}" if a.tag else ""
        scene.render.filepath = str(out / f"{view}{tag}.png")
        bpy.ops.render.render(write_still=True)
        print(f"[turnaround] {scene.render.filepath}", flush=True)
    print(f"[turnaround] bbox min={tuple(round(v, 3) for v in lo)} max={tuple(round(v, 3) for v in hi)}")


main()
