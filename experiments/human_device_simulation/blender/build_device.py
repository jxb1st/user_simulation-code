"""Build a device scene in Blender from a JSON description written by `device_video.devices.describe_mjcf`.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_device.py -- \
      --desc <device.json> --device-id microwave --out-blend <path.blend> --measured <path.json>

Hierarchy (all names prefixed dev.<id>.):
  <body>                       empty at the body's world pose (zero configuration)
  <body>.pivot.<joint>         empty at the joint pivot, local +Z = joint axis; parent of the moving body's empty
  <body>.<mesh>                imported OBJ visual (raw MJCF coordinates, metres)
  <body>.col.<n> / .region.<name>   hidden collision / region primitives (never rendered)
Measured facts (bounding boxes, named collision geoms, joint pivots) are written to --measured as JSON.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402


def world_matrix(pos, quat_wxyz):
    return Matrix.Translation(Vector(pos)) @ Quaternion(quat_wxyz).to_matrix().to_4x4()


def new_empty(name, matrix, parent=None, size=0.05, display="PLAIN_AXES"):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = display
    e.empty_display_size = size
    bpy.context.scene.collection.objects.link(e)
    e.matrix_world = matrix
    if parent is not None:
        set_parent_keep_world(e, parent)
    return e


def set_parent_keep_world(obj, parent):
    mw = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_world = mw


def pivot_matrix(pivot, axis):
    """Frame whose +Z is the joint axis (any roll), located at the pivot."""
    z = Vector(axis).normalized()
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(z)
    return Matrix.Translation(Vector(pivot)) @ rot.to_matrix().to_4x4()


def import_obj(path):
    before = set(bpy.data.objects)
    # forward=Y, up=Z keeps the file coordinates unchanged (MuJoCo reads OBJ raw, Z up)
    bpy.ops.wm.obj_import(filepath=str(path), forward_axis="Y", up_axis="Z")
    new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if len(new) != 1:
        raise RuntimeError(f"{path}: expected one mesh object from import, got {len(new)}")
    return new[0]


def make_material(name, spec, cache):
    key = name or "default"
    if key in cache:
        return cache[key]
    mat = bpy.data.materials.new(f"dev.{key}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.45
    if spec is None:
        raise KeyError(f"material {name!r} is not defined in the device description")
    if spec.get("texture_file"):
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(spec["texture_file"])
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    elif spec.get("rgba"):
        r, g, b, _ = spec["rgba"]
        bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
    # MJCF alpha applies whether or not a texture is present (e.g. the microwave window: texture + rgba alpha 0.75)
    alpha = spec["rgba"][3] if spec.get("rgba") else 1.0
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.blend_method = "BLEND"
        bsdf.inputs["Transmission Weight"].default_value = 0.8
        bsdf.inputs["Roughness"].default_value = 0.05
    cache[key] = mat
    return mat


def add_primitive(name, geom, parent, prefix):
    t, s = geom["type"], geom["size"]
    if t == "box":
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        o = bpy.context.active_object
        o.scale = (s[0], s[1], s[2])
    elif t == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(radius=s[0], depth=2 * s[1], vertices=32)
        o = bpy.context.active_object
    elif t == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=s[0])
        o = bpy.context.active_object
    elif t == "capsule":
        bpy.ops.mesh.primitive_cylinder_add(radius=s[0], depth=2 * (s[1] + s[0]), vertices=24)
        o = bpy.context.active_object
    else:
        raise NotImplementedError(f"collision geom type {t!r} ({name})")
    o.name = name
    o.matrix_world = world_matrix(geom["world_pos"], geom["world_quat"])
    if t == "box":
        o.scale = (s[0], s[1], s[2])          # cube of size 2 scaled by the MJCF half-extents
    o.hide_render = True
    o.display_type = "WIRE"
    o["mjcf_geom"] = geom.get("name") or ""
    o["geom_type"] = t
    o["geom_size"] = s
    set_parent_keep_world(o, parent)
    return o


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desc", required=True)
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--measured", required=True)
    a = parse_script_args(ap)
    desc = json.loads(Path(a.desc).read_text())
    if desc["quaternion_order"] != "wxyz" or desc["units"] != "m":
        raise ValueError("description must be in metres with wxyz quaternions")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    P = f"dev.{a.device_id}."
    mats = {}
    empties, pivots = {}, {}
    measured = {"device_id": a.device_id, "source": desc["source"], "bodies": {}, "joints": {}, "named_geoms": {},
                "overall_bbox": None}
    all_min, all_max = [math.inf] * 3, [-math.inf] * 3

    for b in desc["bodies"]:
        parent_obj = empties[b["parent"]] if b["parent"] else None
        body_matrix = world_matrix(b["world_pos"], b["world_quat"])
        attach_to = parent_obj
        for j in b["joints"]:
            piv = new_empty(f"{P}{b['name']}.pivot.{j['name']}", pivot_matrix(j["world_pivot"], j["world_axis"]),
                            parent=attach_to, size=0.08, display="ARROWS")
            piv["joint_name"], piv["joint_type"] = j["name"], j["type"]
            piv["joint_range"] = j["range"] if j["range"] else [0.0, 0.0]
            piv["joint_axis_world"] = j["world_axis"]
            piv["rest_basis"] = [v for row in piv.matrix_basis for v in row]   # pose = rest @ delta(local Z)
            pivots[(b["name"], j["name"])] = piv
            measured["joints"][j["name"]] = {"body": b["name"], "type": j["type"], "world_pivot": j["world_pivot"],
                                             "world_axis": j["world_axis"], "range": j["range"]}
            attach_to = piv
        e = new_empty(f"{P}{b['name']}", body_matrix, parent=attach_to, size=0.1)
        e["mjcf_body"] = b["name"]
        empties[b["name"]] = e
        bmin, bmax = [math.inf] * 3, [-math.inf] * 3
        for g in b["visual_geoms"]:
            o = import_obj(g["mesh_file"])
            o.name = f"{P}{b['name']}.{g['mesh']}"
            o.matrix_world = world_matrix(g["world_pos"], g["world_quat"])
            if any(abs(s - 1.0) > 1e-9 for s in o.scale):
                raise RuntimeError(f"{o.name}: non-unit scale after import {tuple(o.scale)}")
            o.data.materials.clear()
            o.data.materials.append(make_material(g["material"], desc["materials"].get(g["material"]), mats))
            o["mjcf_body"], o["mjcf_mesh"] = b["name"], g["mesh"]
            set_parent_keep_world(o, e)
            lo, hi = world_bbox(o)
            bmin = [min(x, y) for x, y in zip(bmin, lo)]
            bmax = [max(x, y) for x, y in zip(bmax, hi)]
        for n, g in enumerate(b["collision_geoms"]):
            o = add_primitive(f"{P}{b['name']}.col.{n}", g, e, P)
            if g.get("name"):
                measured["named_geoms"][g["name"]] = {"body": b["name"], "type": g["type"], "size": g["size"],
                                                      "world_pos": g["world_pos"], "world_quat": g["world_quat"]}
        for g in b["region_geoms"]:
            o = add_primitive(f"{P}{b['name']}.region.{g.get('name') or 'r'}", g, e, P)
            o.hide_viewport = True
            if g.get("name"):
                measured["named_geoms"][g["name"]] = {"body": b["name"], "type": g["type"], "size": g["size"],
                                                      "world_pos": g["world_pos"], "world_quat": g["world_quat"],
                                                      "region": True}
        if b["visual_geoms"]:
            measured["bodies"][b["name"]] = {"bbox_min": bmin, "bbox_max": bmax, "parent": b["parent"],
                                             "visual_meshes": [g["mesh"] for g in b["visual_geoms"]]}
            all_min = [min(x, y) for x, y in zip(all_min, bmin)]
            all_max = [max(x, y) for x, y in zip(all_max, bmax)]
    measured["overall_bbox"] = {"min": all_min, "max": all_max,
                                "size": [hi - lo for lo, hi in zip(all_min, all_max)]}
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    print(f"[build_device] {len(empties)} bodies, {len(pivots)} pivots, bbox size {measured['overall_bbox']['size']}")
    print(f"[build_device] saved {a.out_blend} and {a.measured}")


main()
