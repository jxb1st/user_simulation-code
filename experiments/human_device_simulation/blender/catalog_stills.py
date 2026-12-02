"""Catalogue stills for the gallery (Cycles CPU, transparent background; works on a headless login node where
Workbench/EEVEE have no GL context): one or more render jobs per .blend.

  blender --background --disable-autoexec --python-exit-code 1 <asset.blend> --python blender/catalog_stills.py -- \
      --jobs <jobs.json> --report <report.json>

jobs.json: [{"id", "out_png", "size": [w, h], "color_type": "TEXTURE"|"OBJECT", "include": [object-name prefixes]|null,
             "show": [object names to un-hide], "pose": {"<pivot object>": {"joint_type": "hinge"|"slide", "value": v}},
             "colors": {"<object name>": [r, g, b, a]}, "labels": {"<name>": [x, y, z]},
             "label_objects": {"<name>": "<object name>"} (label at the object's posed bounding-box centre),
             "view_dir": [x, y, z], "pad": 1.15}]
Every pivot pose is applied as rest_basis @ delta(v) in the pivot's local frame (local +Z = joint axis), the same rule
as bake_run.py. The report lists, per job, the normalized image coordinates (x right, y down) of every label point.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector


def visible_bbox(objs):
    pts = []
    for o in objs:
        pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def frame_camera(scene, cam, objs, view_dir, pad):
    lo, hi = visible_bbox(objs)
    centre = (lo + hi) / 2
    radius = (hi - lo).length / 2
    d = Vector(view_dir).normalized()
    fov = cam.data.angle
    dist = radius / math.sin(fov / 2) * pad
    cam.location = centre + d * dist
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = d.to_track_quat("Z", "Y")      # camera +Z (its backward axis) along centre->camera: looks at the centre
    # tighten: the bounding sphere is conservative; pull in until the projected corners touch the frame
    corners = [o.matrix_world @ Vector(b) for o in objs for b in o.bound_box]
    for _ in range(12):
        bpy.context.view_layer.update()
        proj = [world_to_camera_view(scene, cam, p) for p in corners]
        xs = [p.x for p in proj]; ys = [p.y for p in proj]
        span = max(max(xs) - min(xs), max(ys) - min(ys))
        print(f"[catalog_stills] framing: dist {(cam.location - centre).length:.3f} span {span:.3f}", flush=True)
        if span >= 1.0 / pad:
            break
        cam.location = centre + (cam.location - centre) * max(span * pad, 0.6)
    bpy.context.view_layer.update()
    # recentre on the projected bbox
    proj = [world_to_camera_view(scene, cam, p) for p in corners]
    cx = (max(p.x for p in proj) + min(p.x for p in proj)) / 2; cy = (max(p.y for p in proj) + min(p.y for p in proj)) / 2
    right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0)); up = cam.matrix_world.to_3x3() @ Vector((0, 1, 0))
    dist = (cam.location - centre).length
    w = 2 * dist * math.tan(fov / 2)
    aspect = scene.render.resolution_x / scene.render.resolution_y
    cam.location += right * (cx - 0.5) * w * (1 if aspect >= 1 else aspect) + up * (cy - 0.5) * w / (aspect if aspect >= 1 else 1)
    return centre


def apply_pose(pose):
    for pname, spec in pose.items():
        piv = bpy.data.objects[pname]
        if "rest_basis" in piv:
            rest = Matrix([list(piv["rest_basis"][i * 4:(i + 1) * 4]) for i in range(4)])
        else:
            rest = piv.matrix_basis.copy()
        v = float(spec["value"])
        delta = Matrix.Rotation(v, 4, "Z") if spec["joint_type"] == "hinge" else Matrix.Translation((0.0, 0.0, v))
        piv.matrix_basis = rest @ delta


def run_job(job):
    scene = bpy.context.scene
    for o in bpy.data.objects:
        o.hide_render = o.hide_render or o.hide_viewport
    for name in job.get("show", []):
        bpy.data.objects[name].hide_render = False
        bpy.data.objects[name].hide_viewport = False
    include = job.get("include")
    if include:
        for o in bpy.data.objects:
            if o.type == "MESH" and not any(o.name.startswith(p) for p in include):
                o.hide_render = True
    apply_pose(job.get("pose", {}))
    bpy.context.view_layer.update()
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.color = (0.62, 0.63, 0.62, 1.0)
    for name, rgba in job.get("colors", {}).items():
        bpy.data.objects[name].color = rgba
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]
    cam_data = bpy.data.cameras.new("catalog_cam"); cam = bpy.data.objects.new("catalog_cam", cam_data)
    scene.collection.objects.link(cam); scene.camera = cam
    cam_data.lens = 50.0; cam_data.sensor_width = 36.0; cam_data.clip_start = 0.01; cam_data.clip_end = 100.0
    scene.render.resolution_x, scene.render.resolution_y = job.get("size", [900, 675]); scene.render.resolution_percentage = 100
    scene.render.engine = "CYCLES"; scene.cycles.device = "CPU"; scene.cycles.samples = int(job.get("samples", 64))
    scene.cycles.use_denoising = True; scene.cycles.denoiser = "OPENIMAGEDENOISE"; scene.cycles.denoising_use_gpu = False
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"; scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "AgX"
    if job.get("color_type", "TEXTURE") == "OBJECT":          # flat per-part colours (schematic view)
        for o in meshes:
            r, g, b, a = o.color
            m = bpy.data.materials.new(f"catalog.{o.name}"); m.use_nodes = True
            bsdf = m.node_tree.nodes["Principled BSDF"]
            bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0); bsdf.inputs["Roughness"].default_value = 0.55
            if a < 1.0:
                bsdf.inputs["Alpha"].default_value = a; m.surface_render_method = "BLENDED"
            o.data = o.data.copy(); o.data.materials.clear(); o.data.materials.append(m)
    world = bpy.data.worlds.new("catalog_world"); world.use_nodes = True; scene.world = world
    bg = world.node_tree.nodes["Background"]; bg.inputs["Color"].default_value = (0.9, 0.9, 0.9, 1.0); bg.inputs["Strength"].default_value = 0.35
    frame_camera(scene, cam, meshes, job.get("view_dir", [-1.0, -1.4, 0.75]), float(job.get("pad", 1.15)))
    bpy.context.view_layer.update()
    centre = sum((o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box), Vector()) / (8 * len(meshes))
    dist = (cam.location - centre).length
    for name, rel, energy in (("key", Vector((-0.6, -0.5, 0.9)), 55.0), ("fill", Vector((0.9, -0.6, 0.4)), 22.0), ("rim", Vector((0.3, 0.9, 0.8)), 30.0)):
        ld = bpy.data.lights.new(f"catalog_{name}", "AREA"); ld.energy = energy * dist * dist; ld.size = 1.2 * dist
        lo = bpy.data.objects.new(f"catalog_{name}", ld); scene.collection.objects.link(lo)
        lo.location = centre + rel.normalized() * dist * 1.6
        lo.rotation_mode = "QUATERNION"; lo.rotation_quaternion = (centre - lo.location).to_track_quat("-Z", "Y")
    scene.render.filepath = job["out_png"]
    Path(job["out_png"]).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(write_still=True)
    print(f"[catalog_stills] camera matrix rows: {[[round(x, 3) for x in r] for r in cam.matrix_world]}", flush=True)
    labels = {}
    for name, p in job.get("labels", {}).items():
        v = world_to_camera_view(scene, cam, Vector(p))
        labels[name] = [round(v.x, 4), round(1.0 - v.y, 4)]
    for name, oname in job.get("label_objects", {}).items():
        o = bpy.data.objects[oname]
        lo, hi = visible_bbox([o])
        v = world_to_camera_view(scene, cam, (lo + hi) / 2)
        labels[name] = [round(v.x, 4), round(1.0 - v.y, 4)]
    lo, hi = visible_bbox(meshes)
    return {"id": job["id"], "png": job["out_png"], "labels": labels, "n_meshes": len(meshes),
            "bbox": [[round(x, 3) for x in lo], [round(x, 3) for x in hi]],
            "camera": {"location": [round(x, 4) for x in cam.location], "lens_mm": cam_data.lens}}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser(); ap.add_argument("--jobs", required=True); ap.add_argument("--report", required=True)
    a = ap.parse_args(argv)
    jobs = json.loads(Path(a.jobs).read_text())
    blend = bpy.data.filepath
    out = []
    for job in jobs:
        bpy.ops.wm.open_mainfile(filepath=blend)      # fresh state for every job
        out.append(run_job(job))
        print(f"[catalog_stills] {job['id']} -> {job['out_png']} ({out[-1]['n_meshes']} meshes)", flush=True)
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(out, indent=1))


main()
