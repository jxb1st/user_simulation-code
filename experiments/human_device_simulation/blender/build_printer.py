"""Procedural generic desktop printer (documented generic device; no manufacturer accuracy is claimed).

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_printer.py -- \
      --out-blend <printer_generic.blend> --measured <printer_generic.measured.json>

Device frame: metres, origin at the centre of the body's bounding box, +Z up, front faces -Y (same convention as the
microwave adapter). Hierarchy uses the same naming as build_device.py so the motion/physics layers treat both devices
alike:
  dev.printer.object                              root empty
  dev.printer.object.<part>                       static visual parts (base, body, lid, panel, keys, flap, feet)
  dev.printer.paper_tray.pivot.tray_slide         slide pivot, local +Z = world -Y (positive = pulled out), range [0, 0.18]
  dev.printer.paper_tray.{tray,cover,grip,paper_stack}   moving parts under the pivot
  dev.printer.btn_ok.pivot.btn_ok_slide           slide pivot on the front face, local +Z = world -Y, range [-0.002, 0]
  dev.printer.object.output_sheet                 thin A4 sheet at the output slot (illustrative print; hidden by default)
Every pivot stores `rest_basis`; a joint value v is applied as matrix_basis = rest @ delta(v) in the pivot's local frame.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402

P = "dev.printer."
BW, BD, BH = 0.44, 0.34, 0.165          # body width (x), depth (y), height (z)
BASE_H = 0.070                          # dark lower base that houses the paper tray
TRAY_W, TRAY_D, TRAY_H = 0.30, 0.30, 0.028
TRAY_TRAVEL = 0.18
A4 = (0.210, 0.297)


def mat(name, rgb, rough=0.45, metallic=0.0, emission=None, strength=3.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if emission:
        b.inputs["Emission Color"].default_value = (*emission, 1.0)
        b.inputs["Emission Strength"].default_value = strength
    return m


def set_parent_keep_world(obj, parent):
    bpy.context.view_layer.update()                   # objects made without operators have a stale matrix_world
    mw = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_world = mw
    bpy.context.view_layer.update()


def _new_mesh_object(name, bm_build, material, smooth_angle_deg=40):
    """Create a mesh object whose geometry is centred on its own origin (no operators, no baked translation)."""
    import bmesh
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bm_build(bm)
    bm.to_mesh(mesh)
    bm.free()
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material)
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(smooth_angle_deg)) if hasattr(mesh, "set_sharp_from_angle") else None
    return o


def box(name, size, center, material, bevel=0.006, segments=3, parent=None):
    import bmesh

    def build(bm):
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)

    o = _new_mesh_object(name, build, material)
    o.location = center
    if bevel:
        bmod = o.modifiers.new("bevel", "BEVEL")
        bmod.width = min(bevel, min(size) * 0.3)
        bmod.segments = segments
        bmod.limit_method = "ANGLE"
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def cylinder(name, radius, depth, center, material, axis="Z", parent=None, vertices=48):
    import bmesh

    def build(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=vertices, radius1=radius, radius2=radius, depth=depth)
        if axis == "Y":
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts)

    o = _new_mesh_object(name, build, material)
    o.location = center
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def cut_box(target, size, center):
    """Boolean-subtract an axis-aligned box from target (apertures: tray slot, output slot, tray well)."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=center)
    cutter = bpy.context.active_object
    cutter.scale = size
    bpy.ops.object.transform_apply(scale=True)
    mod = target.modifiers.new("cut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    mod.solver = "EXACT"
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def new_empty(name, matrix, parent=None, size=0.05, display="PLAIN_AXES"):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = display
    e.empty_display_size = size
    bpy.context.scene.collection.objects.link(e)
    e.matrix_world = matrix
    if parent is not None:
        set_parent_keep_world(e, parent)
    return e


def pivot_matrix(pivot, axis):
    z = Vector(axis).normalized()
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(z)
    return Matrix.Translation(Vector(pivot)) @ rot.to_matrix().to_4x4()


def make_pivot(name, center, axis_world, joint_name, joint_range, parent):
    piv = new_empty(name, pivot_matrix(center, axis_world), parent=parent, size=0.06, display="ARROWS")
    piv["joint_name"], piv["joint_type"] = joint_name, "slide"
    piv["joint_range"] = list(joint_range)
    piv["joint_axis_world"] = list(axis_world)
    piv["rest_basis"] = [v for row in piv.matrix_basis for v in row]
    return piv


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--measured", required=True)
    a = parse_script_args(ap)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    shell = mat("printer_shell", (0.88, 0.88, 0.86), rough=0.45)
    base_dark = mat("printer_base", (0.11, 0.11, 0.12), rough=0.55)
    panel_dark = mat("printer_panel", (0.07, 0.07, 0.08), rough=0.3)
    display = mat("printer_display", (0.02, 0.05, 0.06), rough=0.15, emission=(0.1, 0.5, 0.55), strength=0.8)
    led_green = mat("printer_led", (0.1, 0.9, 0.3), rough=0.3, emission=(0.2, 1.0, 0.4))
    key = mat("printer_key", (0.80, 0.80, 0.78), rough=0.5)
    paper = mat("paper", (0.97, 0.97, 0.95), rough=0.85)
    rubber = mat("rubber", (0.06, 0.06, 0.06), rough=0.9)

    root = new_empty(P + "object", Matrix.Identity(4), size=0.1)
    z0 = -BH / 2                                       # bottom of the body
    front = -BD / 2                                    # front face y
    # Lower base (dark) houses the tray; upper shell (light) with a scanner-style lid at the back and a control strip in front
    base = box(P + "object.base", (BW, BD, BASE_H), (0, 0, z0 + BASE_H / 2), base_dark, bevel=0.008, parent=root)
    shell_h = BH - BASE_H - 0.020
    body = box(P + "object.body", (BW - 0.006, BD - 0.006, shell_h), (0, 0, z0 + BASE_H + shell_h / 2), shell,
               bevel=0.012, parent=root)
    lid_d = BD - 0.11
    lid = box(P + "object.lid", (BW - 0.03, lid_d, 0.020), (0, BD / 2 - 0.02 - lid_d / 2, z0 + BH - 0.010), shell,
              bevel=0.009, parent=root)
    seam = box(P + "object.lid_seam", (BW - 0.034, lid_d - 0.004, 0.003), (0, BD / 2 - 0.02 - lid_d / 2, z0 + BH - 0.0215),
               base_dark, bevel=0.0, parent=root)
    # Tray aperture in the base front
    cut_box(base, (TRAY_W + 0.008, 0.10, TRAY_H + 0.006), (0, front + 0.04, z0 + 0.006 + (TRAY_H + 0.006) / 2))
    # Output slot through the shell front with an angled output flap below it
    slot_z = z0 + BASE_H + 0.014
    cut_box(body, (TRAY_W - 0.02, 0.08, 0.012), (0, front + 0.03, slot_z))
    flap = box(P + "object.output_flap", (TRAY_W - 0.03, 0.10, 0.004), (0, front - 0.048, slot_z - 0.012), base_dark,
               bevel=0.002, parent=root)
    flap.rotation_euler = (math.radians(-6), 0, 0)
    # Control strip on the top-front, in front of the lid: dark panel, display, three keys, LED
    top = z0 + BH - 0.020 + 0.0005                     # top of the shell
    strip_y = front + 0.055
    panel = box(P + "object.panel", (0.17, 0.075, 0.004), (BW / 2 - 0.115, strip_y, top + 0.002), panel_dark, bevel=0.002,
                parent=root)
    disp = box(P + "object.display", (0.062, 0.036, 0.0015), (BW / 2 - 0.165, strip_y, top + 0.0048), display,
               bevel=0.0005, parent=root)
    keys = {}
    for kname, kx, ky, r in (("btn_power", BW / 2 - 0.055, strip_y + 0.018, 0.009),
                             ("btn_menu", BW / 2 - 0.085, strip_y - 0.016, 0.007),
                             ("btn_cancel", BW / 2 - 0.055, strip_y - 0.016, 0.007)):
        keys[kname] = cylinder(P + f"object.{kname}", r, 0.005, (kx, ky, top + 0.0055), key, parent=root)
    cylinder(P + "object.led_power", 0.003, 0.002, (BW / 2 - 0.055, strip_y + 0.032, top + 0.005), led_green, parent=root)
    # Front-face OK/resume key: slide joint pressed toward +Y
    ok_center = Vector((BW / 2 - 0.05, front - 0.003 + 0.003, z0 + BASE_H + shell_h - 0.030))
    ok_pivot = make_pivot(P + "btn_ok.pivot.btn_ok_slide", ok_center, (0, -1, 0), "btn_ok_slide", (-0.002, 0.0), root)
    btn_ok = box(P + "btn_ok.key", (0.030, 0.008, 0.013), tuple(ok_center + Vector((0, -0.004, 0))), key, bevel=0.002,
                 parent=ok_pivot)
    # Paper tray: slide pivot, local +Z = world -Y; closed position flush with the base front
    tray_c = Vector((0, front + 0.01 + TRAY_D / 2, z0 + 0.006 + TRAY_H / 2 + 0.003))   # cover flush with the base front
    tray_pivot = make_pivot(P + "paper_tray.pivot.tray_slide", tray_c, (0, -1, 0), "tray_slide", (0.0, TRAY_TRAVEL), root)
    tray = box(P + "paper_tray.tray", (TRAY_W, TRAY_D, TRAY_H), tuple(tray_c), base_dark, bevel=0.004, parent=tray_pivot)
    cut_box(tray, (TRAY_W - 0.024, TRAY_D - 0.030, TRAY_H), (tray_c.x, tray_c.y + 0.006, tray_c.z + TRAY_H * 0.45))
    tray_front_y = tray_c.y - TRAY_D / 2
    cover = box(P + "paper_tray.cover", (TRAY_W + 0.030, 0.010, TRAY_H + 0.016), (0, tray_front_y - 0.005, tray_c.z + 0.002),
                base_dark, bevel=0.004, parent=tray_pivot)
    grip = box(P + "paper_tray.grip", (0.10, 0.006, 0.012), (0, tray_front_y - 0.012, tray_c.z + 0.002), rubber,
               bevel=0.002, parent=tray_pivot)
    stack = box(P + "paper_tray.paper_stack", (A4[0], A4[1], 0.010),
                (0, tray_c.y + 0.006, tray_c.z - TRAY_H / 2 + 0.002 + 0.005), paper, bevel=0.0, parent=tray_pivot)
    # Output sheet on the flap (illustrative print result), hidden until the cycle produces it
    sheet = box(P + "object.output_sheet", (A4[0], A4[1], 0.0006), (0, front - 0.09, slot_z - 0.010), paper, bevel=0.0,
                parent=root)
    sheet.rotation_euler = (math.radians(-6), 0, 0)
    sheet.hide_render = True
    sheet.hide_viewport = True
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(P + f"object.foot_{sx}_{sy}", 0.012, 0.006, (sx * (BW / 2 - 0.03), sy * (BD / 2 - 0.04), z0 - 0.003),
                     rubber, parent=root, vertices=24)

    sheet.hide_viewport = False                        # hidden objects are not depsgraph-evaluated: unhide to measure
    bpy.context.view_layer.update()
    sheet_rest_center = list(sheet.matrix_world.translation)
    sheet_lo, sheet_hi = world_bbox(sheet)
    sheet.hide_viewport = True
    measured = {"device_id": "printer_generic", "bodies": {}, "joints": {}, "named_geoms": {}}
    lo_all, hi_all = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            lo, hi = world_bbox(o)
            measured["bodies"][o.name] = {"bbox_min": lo, "bbox_max": hi, "parent": o.parent.name if o.parent else None}
            lo_all = [min(x, y) for x, y in zip(lo_all, lo)]
            hi_all = [max(x, y) for x, y in zip(hi_all, hi)]
    measured["overall_bbox"] = {"min": lo_all, "max": hi_all, "size": [h - l for l, h in zip(lo_all, hi_all)]}
    for piv in (tray_pivot, ok_pivot):
        measured["joints"][piv["joint_name"]] = {"pivot_object": piv.name, "type": piv["joint_type"],
                                                "world_pivot": list(piv.matrix_world.translation),
                                                "world_axis": list(piv["joint_axis_world"]), "range": list(piv["joint_range"])}
    clo, chi = world_bbox(cover)
    glo, ghi = world_bbox(grip)
    klo, khi = world_bbox(btn_ok)
    measured["named_geoms"] = {
        "tray_cover_face": {"center": [0.0, clo[1], (clo[2] + chi[2]) / 2], "size": [chi[0] - clo[0], 0.0, chi[2] - clo[2]],
                            "normal": [0, -1, 0]},
        "tray_grip": {"center": [(glo[0] + ghi[0]) / 2, glo[1], (glo[2] + ghi[2]) / 2],
                      "size": [ghi[0] - glo[0], ghi[1] - glo[1], ghi[2] - glo[2]]},
        "ok_key_face": {"center": [(klo[0] + khi[0]) / 2, klo[1], (klo[2] + khi[2]) / 2],
                        "size": [khi[0] - klo[0], 0.0, khi[2] - klo[2]], "normal": [0, -1, 0]},
        "paper_stack_top": {"center": [0.0, tray_c.y + 0.006, tray_c.z - TRAY_H / 2 + 0.012]},
        "output_sheet_rest": {"center": sheet_rest_center, "bbox_min": sheet_lo, "bbox_max": sheet_hi},
        "btn_power_top": {"center": list(keys["btn_power"].matrix_world.translation), "normal": [0, 0, 1]},
    }
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    print(f"[build_printer] bbox size {[round(v, 3) for v in measured['overall_bbox']['size']]}; saved {a.out_blend}")


main()
