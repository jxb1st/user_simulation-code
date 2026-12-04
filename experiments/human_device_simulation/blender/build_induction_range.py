"""Procedural 30-inch freestanding induction range (induction_range, v2 2026-10-12). A documented generic model laid out after
the user's reference video; no manufacturer accuracy is claimed. Controls on the backguard panel: four zone knobs, twelve oven
membrane keys, an oven display and four one-character zone displays. Other moving parts: oven door, storage drawer, lower rack.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_induction_range.py -- \
      --textures <dir from `python -m device_video.induction_range textures`> --out-blend <induction_range.blend> --measured <json>

Device frame: metres, origin at the centre of the body's bounding box (cooktop top = +H/2), +Z up, front faces -Y.
  dev.induction_range.object                            root empty; static parts under object.*
  dev.induction_range.oven_door.pivot.oven_door_hinge   hinge, local +Z = world +X, range [0, 1.45]
  dev.induction_range.drawer.pivot.drawer_slide         slide, local +Z = world -Y (positive = pulled out), range [0, 0.30]
  dev.induction_range.rack.pivot.rack_slide             slide, local +Z = world -Y (positive = pulled out), range [0, 0.25]
  dev.induction_range.knob_<z>.pivot.knob_<z>_turn      hinge, local +Z = world +Y (positive = clockwise for the user), range [0, 4.71]
  dev.induction_range.key_<id>.pivot.key_<id>_slide     slide, local +Z = world +Y (pressed = positive), range [0, 0.0015]
  dev.induction_range.object.fx_zone_<z> / fx_steam_fl  hidden effect objects (shown by the fx_* effects)
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402
from procgeo import (principled, label_material, emissive_image_material, box, labelled_box, cylinder, annulus, cut_box,  # noqa: E402
                     new_empty, make_pivot, world_bbox, face_bbox)

P = "dev.induction_range."
W, D, H = 0.762, 0.650, 0.914                      # body: width, depth, floor-to-cooktop
FRONT, BACK, BOT, TOP = -D / 2, D / 2, -H / 2, H / 2
GLASS_W, GLASS_D = 0.700, 0.560                    # cooktop glass
BG_H, BG_D = 0.230, 0.090                          # backguard
PANEL_W, PANEL_H = 0.740, 0.148                    # panel glass print (aspect 5)
PANEL_Z = TOP + 0.115
PANEL_Y = BACK - BG_D - 0.002                      # centre plane of the panel glass (4 mm thick); its front face is PANEL_Y - 0.002
PANEL_FACE = PANEL_Y - 0.002
DOOR_W, DOOR_H, DOOR_T = 0.730, 0.560, 0.032
DOOR_Z0 = BOT + 0.150                              # door bottom edge (hinge)
DRAWER_H = 0.120
CAV_W, CAV_H, CAV_D = 0.600, 0.420, 0.450
KEY_W, KEY_H, KEY_T, KEY_TRAVEL = 0.036, 0.024, 0.0024, 0.0015
KNOB_R, KNOB_DEPTH = 0.019, 0.022
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from device_video.induction_range import KEYS, KNOBS, ZONE_DISPLAYS, OVEN_DISPLAY, ZONES  # noqa: E402


def panel_xz(fx, fz):
    return (-PANEL_W / 2 + fx * PANEL_W, PANEL_Z - PANEL_H / 2 + fz * PANEL_H)


def glass_xy(fx, fy):
    return (-GLASS_W / 2 + fx * GLASS_W, -GLASS_D / 2 + 0.02 + fy * GLASS_D)


def _membrane_key(kid, kx, kz, body_mat, label_mat, root):
    piv = make_pivot(P + f"key_{kid}.pivot.key_{kid}_slide", (kx, PANEL_FACE, kz), (0, 1, 0), f"key_{kid}_slide", "slide", (0.0, KEY_TRAVEL), root)
    return labelled_box(P + f"key_{kid}.cap", (KEY_W, KEY_T, KEY_H), (kx, PANEL_FACE - 0.0004 + KEY_T / 2, kz), body_mat, label_mat, parent=piv)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--textures", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--measured", required=True)
    a = parse_script_args(ap)
    tex = Path(a.textures)
    tman = json.loads((tex / "textures.json").read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)

    steel = principled("ir_brushed_steel", (0.60, 0.60, 0.61), rough=0.35, metallic=1.0)
    steel_dark = principled("ir_dark_steel", (0.30, 0.30, 0.31), rough=0.5, metallic=0.9)
    black_glass = principled("ir_black_glass", (0.012, 0.012, 0.014), rough=0.08, coat=0.6)
    plastic = principled("ir_black_plastic", (0.04, 0.04, 0.04), rough=0.5)
    key_plastic = principled("ir_key_plastic", (0.02, 0.02, 0.022), rough=0.3, coat=0.4)
    rubber = principled("ir_rubber", (0.04, 0.04, 0.04), rough=0.9)
    liner = principled("ir_oven_liner", (0.22, 0.22, 0.23), rough=0.6)
    chrome = principled("ir_chrome", (0.85, 0.85, 0.86), rough=0.15, metallic=1.0)
    white_mark = principled("ir_white_mark", (0.92, 0.92, 0.90), rough=0.5)
    door_glass = principled("ir_door_glass", (0.05, 0.05, 0.06), rough=0.05, transmission=0.55, ior=1.5, coat=0.3)
    red_glow = principled("ir_zone_glow", (0.9, 0.1, 0.05), rough=0.6, emission=(1.0, 0.12, 0.04), strength=6.0)
    steam = principled("ir_steam", (1.0, 1.0, 1.0), rough=1.0, alpha=0.16)
    cooktop_print = label_material("ir_cooktop_print", str(tex / "cooktop_print.png"), base_rgb=(0.012, 0.012, 0.014), rough=0.08, coat=0.6)
    panel_print = label_material("ir_panel_print", str(tex / "panel_print.png"), base_rgb=(0.012, 0.012, 0.014), rough=0.08, coat=0.6)
    oven_display = emissive_image_material("induction_range_display", str(tex / "oven_1200.png"), strength=2.5)
    zone_display = {zid: emissive_image_material(f"induction_range_display_zone_{zid}", str(tex / "zone_off.png"), strength=2.5) for zid in tman["knobs"]}
    key_mats = {kid: label_material(f"ir_key_{kid}", str(tex / f"key_{kid}.png"), base_rgb=(0.02, 0.02, 0.022), rough=0.3, coat=0.4) for kid in tman["keys"]}

    root = new_empty(P + "object", Matrix.Identity(4), size=0.15)

    # ---- body: stainless cabinet with the oven cavity, door opening and drawer recess
    body = box(P + "object.body", (W, D, H), (0, 0, 0), steel, bevel=0.010, segments=4, parent=root)
    cut_box(body, (CAV_W, CAV_D + 0.02, CAV_H), (0, FRONT + CAV_D / 2 - 0.01 + DOOR_T, DOOR_Z0 + 0.04 + CAV_H / 2))     # oven cavity
    cut_box(body, (DOOR_W + 0.004, DOOR_T + 0.02, DOOR_H + 0.004), (0, FRONT + DOOR_T / 2 - 0.01, DOOR_Z0 + DOOR_H / 2))   # door recess
    cut_box(body, (DOOR_W + 0.004, 0.46, DRAWER_H + 0.004), (0, FRONT + 0.22, BOT + 0.010 + DRAWER_H / 2))                # drawer recess
    liner_c = (0, FRONT + DOOR_T + CAV_D / 2, DOOR_Z0 + 0.04 + CAV_H / 2)
    cav = box(P + "object.oven_liner", (CAV_W - 0.001, CAV_D - 0.001, CAV_H - 0.001), liner_c, liner, bevel=0.010, segments=4, parent=root)
    cut_box(cav, (CAV_W - 0.016, CAV_D - 0.016, CAV_H - 0.016), (liner_c[0], liner_c[1] - 0.030, liner_c[2]))
    # two racks: the lower one slides out (part `rack`), the upper one is static
    rack_front_y = liner_c[1] - 0.18
    rp = make_pivot(P + "rack.pivot.rack_slide", (0.0, liner_c[1], liner_c[2] - 0.10), (0, -1, 0), "rack_slide", "slide", (0.0, 0.25), root)
    for k, (dz, prefix, parent) in enumerate(((-0.10, "rack.", rp), (0.08, "object.rack1_", root))):
        for j in range(8):
            cylinder(P + f"{prefix}bar{j}", 0.003, CAV_W - 0.05, (0, rack_front_y + j * 0.05, liner_c[2] + dz), chrome, axis="X", parent=parent, vertices=10)
        for sx in (-1, 1):
            cylinder(P + f"{prefix}rail{'l' if sx < 0 else 'r'}", 0.004, CAV_D - 0.08, (sx * (CAV_W / 2 - 0.03), liner_c[1], liner_c[2] + dz), chrome, axis="Y", parent=parent, vertices=10)
    rack_grip = [0.0, rack_front_y - 0.003, liner_c[2] - 0.10]
    cylinder(P + "object.oven_lamp", 0.015, 0.006, (CAV_W / 2 - 0.02, liner_c[1] + 0.05, liner_c[2] + 0.12), plastic, axis="X", parent=root, vertices=16)
    # cooktop glass with printed zones, trim and backguard with the control panel
    labelled_box(P + "object.cooktop_glass", (GLASS_W, GLASS_D, 0.006), (0, 0.02, TOP + 0.003), black_glass, cooktop_print, parent=root, bevel=0.002, face="+Z")
    box(P + "object.cooktop_trim", (W, D, 0.004), (0, 0, TOP + 0.002), steel_dark, bevel=0.002, parent=root)
    cut_box(bpy.data.objects[P + "object.cooktop_trim"], (GLASS_W + 0.002, GLASS_D + 0.002, 0.02), (0, 0.02, TOP + 0.002))
    box(P + "object.backguard", (W, BG_D, BG_H), (0, BACK - BG_D / 2, TOP + BG_H / 2), steel, bevel=0.008, parent=root)
    box(P + "object.panel_surround", (PANEL_W + 0.010, 0.004, PANEL_H + 0.050), (0, PANEL_Y + 0.0015, PANEL_Z), black_glass, bevel=0.0, parent=root)
    labelled_box(P + "object.panel_glass", (PANEL_W, 0.004, PANEL_H), (0, PANEL_Y, PANEL_Z), black_glass, panel_print, parent=root, bevel=0.0)
    # oven membrane keys (slide joints) and the oven display
    key_objs = {}
    for kid, _, fx, fz in KEYS:
        kx, kz = panel_xz(fx, fz)
        key_objs[kid] = _membrane_key(kid, kx, kz, key_plastic, key_mats[kid], root)
    ox, oz = panel_xz(*OVEN_DISPLAY)
    labelled_box(P + "object.oven_display", (0.090, 0.002, 0.034), (ox, PANEL_FACE - 0.001, oz), black_glass, oven_display, parent=root, bevel=0.0)
    # zone knobs (hinge about +Y at the panel face) with a pointer and a static bezel, and the one-character zone displays above them
    knob_objs = {}
    for zid, fx, fz in KNOBS:
        kx, kz = panel_xz(fx, fz)
        kp = make_pivot(P + f"knob_{zid}.pivot.knob_{zid}_turn", (kx, PANEL_FACE, kz), (0, 1, 0), f"knob_{zid}_turn", "hinge", (0.0, 4.71), root)
        knob = cylinder(P + f"knob_{zid}.knob", KNOB_R, KNOB_DEPTH, (kx, PANEL_FACE - KNOB_DEPTH / 2, kz), plastic, axis="Y", parent=kp, vertices=48, bevel=0.002)
        box(P + f"knob_{zid}.pointer", (0.003, 0.0012, 0.013), (kx, PANEL_FACE - KNOB_DEPTH - 0.0005, kz + KNOB_R - 0.0085), white_mark, bevel=0.0, parent=kp)
        annulus(P + f"object.knob_bezel_{zid}", KNOB_R + 0.004, KNOB_R + 0.001, 0.003, (kx, PANEL_FACE - 0.0015, kz), chrome, axis="Y", parent=root)
        knob_objs[zid] = knob
    zone_disp_objs = {}
    for zid, (fx, fz) in ZONE_DISPLAYS.items():
        x, z = panel_xz(fx, fz)
        zone_disp_objs[zid] = labelled_box(P + f"object.zone_display_{zid}", (0.022, 0.002, 0.024), (x, PANEL_FACE - 0.001, z), black_glass, zone_display[zid], parent=root, bevel=0.0)
    # zone glow rings and steam (hidden effect objects)
    zone_centres = {}
    for zid, fx, fy, diam in ZONES:
        x, y = glass_xy(fx, fy)
        zone_centres[zid] = (x, y, TOP + 0.006)
        ring = annulus(P + f"object.fx_zone_{zid}", diam / 2, diam / 2 - 0.018, 0.0006, (x, y, TOP + 0.0063), red_glow, parent=root)
        ring.hide_render = ring.hide_viewport = True
    fl = zone_centres["fl"]
    st = cylinder(P + "object.fx_steam_fl", 0.05, 0.18, (fl[0], fl[1], TOP + 0.006 + 0.17 + 0.09), steam, parent=root, vertices=20)
    st.hide_render = st.hide_viewport = True

    # ---- oven door (bottom hinge) with window and bar handle; storage drawer (slide)
    dp = (0.0, FRONT + 0.004, DOOR_Z0)
    door_piv = make_pivot(P + "oven_door.pivot.oven_door_hinge", dp, (1, 0, 0), "oven_door_hinge", "hinge", (0.0, 1.45), root)
    door = box(P + "oven_door.panel", (DOOR_W, DOOR_T, DOOR_H), (0, FRONT + DOOR_T / 2, DOOR_Z0 + DOOR_H / 2), steel, bevel=0.006, parent=door_piv)
    WIN_W, WIN_H = 0.46, 0.24
    cut_box(door, (WIN_W, DOOR_T + 0.02, WIN_H), (0, FRONT + DOOR_T / 2, DOOR_Z0 + DOOR_H * 0.48))
    box(P + "oven_door.window", (WIN_W + 0.02, 0.004, WIN_H + 0.02), (0, FRONT + 0.006, DOOR_Z0 + DOOR_H * 0.48), door_glass, bevel=0.0, parent=door_piv)
    box(P + "oven_door.window_inner", (WIN_W + 0.02, 0.004, WIN_H + 0.02), (0, FRONT + DOOR_T - 0.006, DOOR_Z0 + DOOR_H * 0.48), door_glass, bevel=0.0, parent=door_piv)
    box(P + "oven_door.trim", (DOOR_W, 0.002, 0.030), (0, FRONT - 0.001, DOOR_Z0 + DOOR_H - 0.015), steel_dark, bevel=0.0, parent=door_piv)
    hz = DOOR_Z0 + DOOR_H - 0.045
    handle = cylinder(P + "oven_door.handle", 0.014, DOOR_W - 0.06, (0, FRONT - 0.060, hz), steel, axis="X", parent=door_piv, vertices=32, bevel=0.0)
    for sx in (-1, 1):
        box(P + f"oven_door.handle_post_{'l' if sx < 0 else 'r'}", (0.024, 0.062, 0.026), (sx * (DOOR_W / 2 - 0.06), FRONT - 0.031, hz), steel, bevel=0.004, parent=door_piv)
    drp = make_pivot(P + "drawer.pivot.drawer_slide", (0.0, FRONT, BOT + 0.010 + DRAWER_H / 2), (0, -1, 0), "drawer_slide", "slide", (0.0, 0.30), root)
    drawer = box(P + "drawer.box", (DOOR_W - 0.01, 0.44, DRAWER_H - 0.01), (0, FRONT + 0.22, BOT + 0.010 + DRAWER_H / 2), steel_dark, bevel=0.004, parent=drp)
    cut_box(drawer, (DOOR_W - 0.04, 0.42, DRAWER_H), (0, FRONT + 0.23, BOT + 0.010 + DRAWER_H / 2 + 0.02))
    box(P + "drawer.front", (DOOR_W, 0.020, DRAWER_H), (0, FRONT + 0.010, BOT + 0.010 + DRAWER_H / 2), steel, bevel=0.005, parent=drp)
    box(P + "drawer.handle", (0.30, 0.012, 0.016), (0, FRONT - 0.006, BOT + 0.010 + DRAWER_H - 0.030), steel_dark, bevel=0.003, parent=drp)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(P + f"object.foot_{sx}_{sy}", 0.016, 0.020, (sx * (W / 2 - 0.06), sy * (D / 2 - 0.06), BOT - 0.010), rubber, parent=root, vertices=20)

    # ---- measure
    bpy.context.view_layer.update()
    measured = {"device_id": "induction_range", "bodies": {}, "joints": {}, "named_geoms": {}, "keys": {}, "knobs": {}}
    lo_all, hi_all = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            lo, hi = world_bbox(o)
            measured["bodies"][o.name] = {"bbox_min": lo, "bbox_max": hi, "parent": o.parent.name if o.parent else None}
            if o.name.startswith(P + "object."):
                lo_all = [min(x, y) for x, y in zip(lo_all, lo)]
                hi_all = [max(x, y) for x, y in zip(hi_all, hi)]
    measured["overall_bbox"] = {"min": lo_all, "max": hi_all, "size": [h - l for l, h in zip(lo_all, hi_all)]}
    pivots = [door_piv, drp, rp] + [o.parent for o in knob_objs.values()] + [o.parent for o in key_objs.values()]
    for piv in pivots:
        measured["joints"][piv["joint_name"]] = {"pivot_object": piv.name, "type": piv["joint_type"], "world_pivot": list(piv.matrix_world.translation),
                                                "world_axis": list(piv["joint_axis_world"]), "range": list(piv["joint_range"])}
    for kid, o in key_objs.items():
        measured["keys"][kid] = {"cap": o.name, "pivot_object": o.parent.name, "joint_name": o.parent["joint_name"], "face": face_bbox(o, "-Y"), "label": kid}
    for zid, o in knob_objs.items():
        lo, hi = world_bbox(o)
        measured["knobs"][zid] = {"knob": o.name, "pivot_object": o.parent.name, "joint_name": o.parent["joint_name"], "bbox_min": lo, "bbox_max": hi,
                                  "face_center": [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2], "normal": [0, -1, 0], "radius": KNOB_R}
    hlo, hhi = world_bbox(handle)
    measured["named_geoms"] = {
        "door_handle": {"center": [0.0, (hlo[1] + hhi[1]) / 2, (hlo[2] + hhi[2]) / 2], "axis": [1, 0, 0], "approach_dir": [0, -1, 0]},
        "drawer_handle": {"center": [0.0, FRONT - 0.012, BOT + 0.010 + DRAWER_H - 0.030], "normal": [0, -1, 0]},
        "rack_grip": {"center": rack_grip, "normal": [0, -1, 0]},
        "zones": {zid: list(c) for zid, c in zone_centres.items()},
        "cavity_place": {"center": [liner_c[0], liner_c[1], liner_c[2] - 0.10 + 0.004]},
        "oven_display": {"center": [ox, PANEL_FACE - 0.002, oz]}, "panel": {"y_face": PANEL_FACE, "z": PANEL_Z, "width": PANEL_W},
        "cooktop_z": TOP + 0.006,
    }
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    n_mesh = sum(1 for o in bpy.data.objects if o.type == "MESH")
    print(f"[build_induction_range] {n_mesh} meshes, {len(measured['joints'])} joints ({len(key_objs)} keys, {len(knob_objs)} knobs), "
          f"bbox size {[round(v, 3) for v in measured['overall_bbox']['size']]}; saved {a.out_blend}")


main()
