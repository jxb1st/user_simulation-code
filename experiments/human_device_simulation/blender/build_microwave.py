"""Procedural Samsung-style 28 L convection countertop microwave (microwave_v2). A documented generic model: the layout
follows the user's reference video (glossy black front, left door with a vertical handle bar, right control panel with an LED
display, a 3 x 6 grid of membrane keys, a jog dial with Stop/Eco and +30s/Start). No manufacturer accuracy is claimed.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_microwave.py -- \
      --textures <dir from `python -m device_video.microwave_v2 textures`> --out-blend <microwave_v2.blend> --measured <json>

Device frame: metres, origin at the centre of the body's bounding box, +Z up, front faces -Y, hinge side -X.
  dev.microwave_v2.object                         root empty
  dev.microwave_v2.object.<part>                  static parts (shell, front plate, display, feet, vents, cavity liner, ...)
  dev.microwave_v2.door.pivot.door_hinge          hinge, local +Z = world +Z, range [-1.65, 0] (negative = open)
  dev.microwave_v2.door.<part>                    frame, glasses, screen, seal, hooks, handle
  dev.microwave_v2.key_<id>.pivot.key_<id>_slide  slide, local +Z = world +Y (pressed = positive), range [0, 0.0015]
  dev.microwave_v2.key_<id>.cap                   membrane key cap (label texture on the front face)
  dev.microwave_v2.dial.pivot.dial_turn           hinge, local +Z = world +Y, free turning
  dev.microwave_v2.dial_select.pivot.dial_select_slide   slide on the dial axis (child of the dial pivot), range [0, 0.0015]
  dev.microwave_v2.turntable.pivot.turntable_turn hinge, local +Z = world +Z (device_motor)
Every pivot stores `rest_basis`; a joint value v is applied as matrix_basis = rest @ delta(v) in the pivot's local frame.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector, Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402
from procgeo import (principled, label_material, emissive_image_material, alpha_mask_material, box, labelled_box, cylinder,  # noqa: E402
                     annulus, cut_box, cut_cylinder, new_empty, make_pivot, world_bbox, face_bbox)

P = "dev.microwave_v2."
W, H, D = 0.517, 0.310, 0.475                       # outer body
FRONT, BACK, BOT, TOP = -D / 2, D / 2, -H / 2, H / 2
DOOR_W, DOOR_H, DOOR_T = 0.365, 0.286, 0.036
DOOR_X0 = -W / 2 + 0.010                            # door left edge
DOOR_CX = DOOR_X0 + DOOR_W / 2
PANEL_W = 0.130
PANEL_CX = W / 2 - 0.006 - PANEL_W / 2
CAV_W, CAV_H, CAV_D = 0.330, 0.228, 0.327
CAV_CX, CAV_CZ = DOOR_CX, 0.0
CAV_Y0 = FRONT + 0.040                              # cavity front (behind the door)
CAV_CY = CAV_Y0 + CAV_D / 2
KEY_W, KEY_H, KEY_T = 0.036, 0.024, 0.0024
KEY_PITCH_X, KEY_PITCH_Z = 0.041, 0.030
KEY_TRAVEL = 0.0015                                 # tactile-dome membrane key: 1.5 mm travel (0.8 mm left no room for the
                                                    # soft-contact penetration of the fingertip proxy, measured 0.78 mm)
KEY_TOP_Z = 0.066
DIAL_R, DIAL_Z = 0.019, -0.121
DISPLAY_Z = 0.112


def key_layout(key_ids):
    """Key id -> (x, z) centre of the 3 x 6 grid (row-major from the top)."""
    out = {}
    for i, kid in enumerate(key_ids):
        r, c = divmod(i, 3)
        out[kid] = (PANEL_CX + (c - 1) * KEY_PITCH_X, KEY_TOP_Z - r * KEY_PITCH_Z)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--textures", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--measured", required=True)
    a = parse_script_args(ap)
    tex = Path(a.textures)
    tman = json.loads((tex / "textures.json").read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # ---- materials
    gloss = principled("mw2_gloss_black", (0.010, 0.010, 0.012), rough=0.12, coat=0.6, coat_rough=0.03)
    matte = principled("mw2_matte_dark", (0.075, 0.075, 0.078), rough=0.55)
    rubber = principled("mw2_rubber", (0.03, 0.03, 0.03), rough=0.9)
    enamel = principled("mw2_enamel", (0.74, 0.74, 0.72), rough=0.33, specular=0.6)
    dark_metal = principled("mw2_dark_metal", (0.25, 0.25, 0.26), rough=0.45, metallic=0.8)
    glass = principled("mw2_glass", (0.95, 1.0, 0.97), rough=0.03, transmission=1.0, ior=1.5)
    tinted = principled("mw2_tinted_glass", (0.06, 0.06, 0.07), rough=0.04, transmission=0.72, ior=1.5, coat=0.3)
    mica = principled("mw2_mica", (0.72, 0.62, 0.42), rough=0.65)
    screen = alpha_mask_material("mw2_screen", str(tex / "perforation.png"), rgb=(0.62, 0.62, 0.64), metallic=0.7, rough=0.5)
    display_mat = emissive_image_material("microwave_v2_display", str(tex / "display_1800.png"), strength=3.0)
    dial_label = label_material("mw2_dial_label", str(tex / "dial.png"))
    key_mats = {kid: label_material(f"mw2_key_{kid}", str(tex / f"key_{kid}.png")) for kid in tman["keys"] + tman["bottom_keys"]}

    root = new_empty(P + "object", Matrix.Identity(4), size=0.1)

    # ---- body shell with the door opening and the cavity
    shell = box(P + "object.shell", (W, D - 0.004, H), (0, 0.002, 0), matte, bevel=0.006, parent=root)
    cut_box(shell, (DOOR_W + 0.004, 0.060, DOOR_H + 0.004), (DOOR_CX, FRONT + 0.016, 0))          # door recess (front 40 mm)
    cut_box(shell, (CAV_W, CAV_D + 0.02, CAV_H), (CAV_CX, CAV_CY - 0.01, CAV_CZ))                 # cavity hole
    for k in range(9):                                                                           # left-side louvres
        cut_box(shell, (0.02, 0.006, 0.070), (-W / 2 + 0.0, BACK - 0.060 - k * 0.012, 0.045))
    for k in range(14):                                                                          # rear vents (two bands)
        cut_box(shell, (0.006, 0.02, 0.060), (-W / 2 + 0.055 + k * 0.012, BACK, 0.080))
        cut_box(shell, (0.006, 0.02, 0.060), (-W / 2 + 0.055 + k * 0.012, BACK, -0.040))
    plate = box(P + "object.front_plate", (W - 0.004, 0.004, H - 0.004), (0, FRONT + 0.002, 0), gloss, bevel=0.002, parent=root)
    cut_box(plate, (DOOR_W + 0.004, 0.02, DOOR_H + 0.004), (DOOR_CX, FRONT, 0))
    # cavity liner (enamel, open at the front) sits inside the hole, 0.5 mm clear of the shell
    liner = box(P + "object.cavity_liner", (CAV_W - 0.001, CAV_D - 0.001, CAV_H - 0.001), (CAV_CX, CAV_CY + 0.0005, CAV_CZ), enamel,
                bevel=0.012, segments=4, parent=root)
    cut_box(liner, (CAV_W - 0.016, CAV_D - 0.016, CAV_H - 0.016), (CAV_CX, CAV_CY - 0.030, CAV_CZ))   # hollow, front open
    cav_floor = CAV_CZ - CAV_H / 2 + 0.008
    cav_right = CAV_CX + CAV_W / 2 - 0.008
    cav_top = CAV_CZ + CAV_H / 2 - 0.008
    cav_back = CAV_CY + CAV_D / 2 - 0.008
    # mica waveguide cover on the right wall, lamp grille top-right-front, convection fan grille on the back wall, grill tubes
    box(P + "object.mica_cover", (0.003, 0.100, 0.110), (cav_right - 0.001, CAV_CY + 0.02, CAV_CZ + 0.01), mica, bevel=0.0, parent=root)
    grille = box(P + "object.lamp_grille", (0.004, 0.046, 0.030), (cav_right - 0.0015, CAV_Y0 + 0.055, cav_top - 0.035), matte, bevel=0.0, parent=root)
    for k in range(4):
        cut_box(grille, (0.02, 0.036, 0.003), (cav_right - 0.0015, CAV_Y0 + 0.055, cav_top - 0.035 - 0.010 + k * 0.0065))
    fan = cylinder(P + "object.fan_grille", 0.080, 0.004, (CAV_CX, cav_back - 0.001, CAV_CZ), matte, axis="Y", parent=root)
    for r in (0.030, 0.046, 0.062):                                                             # concentric slot rings
        cut_cylinder(fan, r + 0.004, 0.02, (CAV_CX, cav_back - 0.001, CAV_CZ), axis="Y")
        annulus(P + f"object.fan_hub_{int(r * 1000)}", r, r - 0.012 if r > 0.03 else 0.001, 0.004, (CAV_CX, cav_back - 0.001, CAV_CZ), matte, axis="Y", parent=root)
    for sy in (-0.045, 0.045):
        cylinder(P + f"object.grill_tube_{'a' if sy < 0 else 'b'}", 0.005, CAV_W - 0.03, (CAV_CX, CAV_CY + sy, cav_top - 0.012), dark_metal, axis="X", parent=root)
    cylinder(P + "object.motor_shaft", 0.006, 0.012, (CAV_CX, CAV_CY, cav_floor + 0.004), dark_metal, parent=root, vertices=24)

    # ---- turntable: coupler + roller ring + glass plate on a hinge about +Z
    tt_pivot = make_pivot(P + "turntable.pivot.turntable_turn", (CAV_CX, CAV_CY, cav_floor), (0, 0, 1), "turntable_turn", "hinge",
                          (-62.83, 62.83), root)
    coupler = cylinder(P + "turntable.coupler", 0.014, 0.010, (CAV_CX, CAV_CY, cav_floor + 0.012), matte, parent=tt_pivot, vertices=24)
    for k in range(3):
        ang = math.radians(90 + k * 120)
        arm = box(P + f"turntable.coupler_arm_{k}", (0.030, 0.008, 0.006), (CAV_CX + 0.015 * math.cos(ang), CAV_CY + 0.015 * math.sin(ang), cav_floor + 0.012),
                  matte, bevel=0.001, parent=tt_pivot)
        arm.rotation_euler = (0, 0, ang)
    ring = annulus(P + "turntable.roller_ring", 0.108, 0.098, 0.004, (CAV_CX, CAV_CY, cav_floor + 0.006), matte, parent=tt_pivot)
    for k in range(3):
        ang = math.radians(30 + k * 120)
        wheel = cylinder(P + f"turntable.wheel_{k}", 0.008, 0.008, (CAV_CX + 0.103 * math.cos(ang), CAV_CY + 0.103 * math.sin(ang), cav_floor + 0.008),
                         rubber, axis="Y", parent=tt_pivot, vertices=24)
        wheel.rotation_euler = (0, 0, ang + math.pi / 2)
    plate_z = cav_floor + 0.017
    tt_plate = cylinder(P + "turntable.plate", 0.159, 0.006, (CAV_CX, CAV_CY, plate_z), glass, parent=tt_pivot, vertices=96, bevel=0.002)
    plate_top = plate_z + 0.003

    # ---- door on a hinge at the left edge
    hinge_pos = (DOOR_X0 + 0.008, FRONT + 0.010, 0.0)
    door_pivot = make_pivot(P + "door.pivot.door_hinge", hinge_pos, (0, 0, 1), "door_hinge", "hinge", (-1.65, 0.0), root)
    frame = box(P + "door.frame", (DOOR_W, DOOR_T, DOOR_H), (DOOR_CX, FRONT + DOOR_T / 2, 0), gloss, bevel=0.005, parent=door_pivot)
    WIN_W, WIN_H = 0.255, 0.190
    cut_box(frame, (WIN_W, DOOR_T + 0.02, WIN_H), (DOOR_CX - 0.015, FRONT + DOOR_T / 2, 0.004))
    box(P + "door.glass_outer", (WIN_W + 0.016, 0.003, WIN_H + 0.016), (DOOR_CX - 0.015, FRONT + 0.0035, 0.004), tinted, bevel=0.0, parent=door_pivot)
    box(P + "door.screen", (WIN_W + 0.010, 0.0008, WIN_H + 0.010), (DOOR_CX - 0.015, FRONT + 0.011, 0.004), screen, bevel=0.0, parent=door_pivot, uv_tile=0.0366)
    box(P + "door.glass_inner", (WIN_W + 0.016, 0.003, WIN_H + 0.016), (DOOR_CX - 0.015, FRONT + DOOR_T - 0.004, 0.004), glass, bevel=0.0, parent=door_pivot)
    seal = box(P + "door.seal", (DOOR_W - 0.030, 0.006, DOOR_H - 0.030), (DOOR_CX, FRONT + DOOR_T + 0.003, 0), matte, bevel=0.002, parent=door_pivot)
    cut_box(seal, (WIN_W + 0.030, 0.03, WIN_H + 0.030), (DOOR_CX - 0.015, FRONT + DOOR_T + 0.003, 0.004))
    for k, z in enumerate((0.075, -0.075)):                                                       # latch hooks (right inner edge)
        box(P + f"door.hook_{k}", (0.010, 0.022, 0.014), (DOOR_X0 + DOOR_W - 0.030, FRONT + DOOR_T + 0.011, z), dark_metal, bevel=0.001, parent=door_pivot)
    handle_x = DOOR_X0 + DOOR_W - 0.034
    HANDLE_L, HANDLE_OFF = 0.230, 0.030
    handle = box(P + "door.handle", (0.020, 0.022, HANDLE_L), (handle_x, FRONT - HANDLE_OFF - 0.011, 0.0), matte, bevel=0.006, segments=4, parent=door_pivot)
    for k, z in enumerate((0.085, -0.085)):
        box(P + f"door.handle_post_{k}", (0.016, HANDLE_OFF + 0.002, 0.020), (handle_x, FRONT - HANDLE_OFF / 2, z), matte, bevel=0.003, parent=door_pivot)

    # ---- control panel: display, 3 x 6 membrane keys, dial with select cap, Stop/Eco and +30s/Start keys
    display = labelled_box(P + "object.display", (0.098, 0.003, 0.044), (PANEL_CX, FRONT - 0.0005 + 0.0015, DISPLAY_Z), gloss, display_mat,
                           parent=root, bevel=0.0008)
    for k in range(7):                                                                           # printed separator lines
        box(P + f"object.panel_line_{k}", (PANEL_W - 0.016, 0.0004, 0.0006), (PANEL_CX, FRONT - 0.0002, KEY_TOP_Z + KEY_PITCH_Z / 2 - k * KEY_PITCH_Z), dark_metal,
            bevel=0.0, parent=root)
    layout = key_layout(tman["keys"])
    key_objs = {}
    for kid, (kx, kz) in layout.items():
        key_objs[kid] = _membrane_key(kid, kx, kz, (KEY_W, KEY_H), gloss, key_mats[kid], root)
    for kid, kx in (("stop_eco", PANEL_CX - 0.046), ("start_30s", PANEL_CX + 0.046)):
        key_objs[kid] = _membrane_key(kid, kx, DIAL_Z, (0.030, 0.024), gloss, key_mats[kid], root)
    dial_pivot = make_pivot(P + "dial.pivot.dial_turn", (PANEL_CX, FRONT, DIAL_Z), (0, 1, 0), "dial_turn", "hinge", (-6.2832, 6.2832), root)
    dial = cylinder(P + "dial.knob", DIAL_R, 0.010, (PANEL_CX, FRONT - 0.005, DIAL_Z), gloss, axis="Y", parent=dial_pivot, vertices=64, bevel=0.0015,
                    label_mat=dial_label)
    sel_pivot = make_pivot(P + "dial_select.pivot.dial_select_slide", (PANEL_CX, FRONT - 0.010, DIAL_Z), (0, 1, 0), "dial_select_slide", "slide",
                           (0.0, KEY_TRAVEL), dial_pivot)
    sel = cylinder(P + "dial_select.cap", 0.0105, 0.0024, (PANEL_CX, FRONT - 0.010 - 0.0012 + 0.0004, DIAL_Z), gloss, axis="Y", parent=sel_pivot,
                   vertices=48, bevel=0.0006)
    # ---- feet, cord
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(P + f"object.foot_{sx}_{sy}", 0.013, 0.008, (sx * (W / 2 - 0.035), sy * (D / 2 - 0.045), BOT - 0.004), rubber, parent=root, vertices=24)
    cylinder(P + "object.cord_a", 0.0045, 0.050, (-W / 2 + 0.06, BACK + 0.025, BOT + 0.040), rubber, axis="Y", parent=root, vertices=16)
    cylinder(P + "object.cord_b", 0.0045, 0.045, (-W / 2 + 0.06, BACK + 0.050, BOT + 0.018), rubber, axis="Z", parent=root, vertices=16)

    # ---- measure
    bpy.context.view_layer.update()
    measured = {"device_id": "microwave_v2", "bodies": {}, "joints": {}, "named_geoms": {}, "keys": {}}
    lo_all, hi_all = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            lo, hi = world_bbox(o)
            measured["bodies"][o.name] = {"bbox_min": lo, "bbox_max": hi, "parent": o.parent.name if o.parent else None}
            if o.name.startswith(P + "object.") and not o.name.startswith(P + "object.cord"):
                lo_all = [min(x, y) for x, y in zip(lo_all, lo)]
                hi_all = [max(x, y) for x, y in zip(hi_all, hi)]
    measured["overall_bbox"] = {"min": lo_all, "max": hi_all, "size": [h - l for l, h in zip(lo_all, hi_all)]}
    for piv in [door_pivot, dial_pivot, sel_pivot, tt_pivot] + [key_objs[k].parent for k in key_objs]:
        measured["joints"][piv["joint_name"]] = {"pivot_object": piv.name, "type": piv["joint_type"],
                                                "world_pivot": list(piv.matrix_world.translation),
                                                "world_axis": list(piv["joint_axis_world"]), "range": list(piv["joint_range"]),
                                                "parent_pivot": piv.parent.name if piv.parent is not None and piv.parent is not root else None}
    for kid, o in key_objs.items():
        measured["keys"][kid] = {"cap": o.name, "pivot_object": o.parent.name, "joint_name": o.parent["joint_name"],
                                 "face": face_bbox(o, "-Y"), "label": kid}
    hlo, hhi = world_bbox(handle)
    dlo, dhi = world_bbox(dial)
    slo, shi = world_bbox(sel)
    llo, lhi = world_bbox(liner)
    measured["named_geoms"] = {
        "door_handle": {"center": [(hlo[0] + hhi[0]) / 2, (hlo[1] + hhi[1]) / 2, (hlo[2] + hhi[2]) / 2], "size": [hhi[i] - hlo[i] for i in range(3)],
                        "axis": [0, 0, 1], "approach_dir": [0, -1, 0]},
        "door_window_center": {"center": [DOOR_CX - 0.015, FRONT, 0.004]},
        "dial_face": {"center": [PANEL_CX, dlo[1], DIAL_Z], "radius": DIAL_R, "normal": [0, -1, 0], "bbox_min": dlo, "bbox_max": dhi},
        "dial_select_face": face_bbox(sel, "-Y"),
        "display": {"center": [PANEL_CX, FRONT - 0.0005, DISPLAY_Z], "size": [0.098, 0.0, 0.044]},
        "turntable_top": {"center": [CAV_CX, CAV_CY, plate_top], "radius": 0.159},
        "cavity": {"min": [llo[0] + 0.008, CAV_Y0, llo[2] + 0.008], "max": [lhi[0] - 0.008, lhi[1] - 0.008, lhi[2] - 0.008]},
        "door": {"width": DOOR_W, "height": DOOR_H, "thickness": DOOR_T, "left_edge_x": DOOR_X0, "hinge": list(hinge_pos)},
        "panel": {"center_x": PANEL_CX, "width": PANEL_W},
    }
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    n_mesh = sum(1 for o in bpy.data.objects if o.type == "MESH")
    print(f"[build_microwave] {n_mesh} meshes, {len(measured['joints'])} joints, bbox size {[round(v, 3) for v in measured['overall_bbox']['size']]}; saved {a.out_blend}")


def _membrane_key(kid, kx, kz, size, body_mat, label_mat, root):
    piv = make_pivot(P + f"key_{kid}.pivot.key_{kid}_slide", (kx, FRONT, kz), (0, 1, 0), f"key_{kid}_slide", "slide", (0.0, KEY_TRAVEL), root)
    cap = labelled_box(P + f"key_{kid}.cap", (size[0], KEY_T, size[1]), (kx, FRONT - 0.0004 + KEY_T / 2, kz), body_mat, label_mat, parent=piv)
    return cap


main()
