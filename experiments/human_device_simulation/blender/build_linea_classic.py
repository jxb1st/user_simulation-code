"""Procedural La Marzocco Linea Classic S 1-group EE-style espresso station (linea_classic; allen_espresso_room, 2026-12-03): the
machine (plumbed in, no grinder, no tank) and a separate on-demand grinder standing right of it, laid out after the official manual,
the quick start guide and the product page (1 group: 49 × 58.5 × 44.4 cm, 41 kg); no manufacturer accuracy is claimed.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_linea_classic.py -- \
      --textures <dir from `python -m device_video.linea_classic textures`> --out-blend <linea_classic.blend> --measured <json>

Device frame: metres, origin at the centre of the machine body's bounding box (shell), +Z up, front faces -Y, steam side +X.
  dev.linea_classic.object                                 root empty; static parts under object.* (the grinder's column included)
  dev.linea_classic.btn_<id>.pivot.btn_<id>_slide          round chrome keys: slide, local +Z = world +Y, range [0, 0.002]
                                                           (hot_water, brew on the upper band; t1, t2, t3 on the electronics box, lower left)
  dev.linea_classic.steam_knob.pivot.steam_knob_turn       front-facing half-turn steam valve: hinge about -Y, range [0, 1.6]
  dev.linea_classic.main_switch.pivot.main_switch_turn     front-facing rotary main switch (0 / 1): hinge about -Y, range [0, 1.1]
  dev.linea_classic.grind_size.pivot.grind_size_turn       the grinder's adjustment collar: hinge about +Z, range [-2.1, 2.1]
  dev.linea_classic.gauge_needle.pivot.gauge_needle_turn   the pump needle: hinge about +Y (driven as an effect)
  dev.linea_classic.steam_wand.pivot.steam_wand_swing      wand: hinge about +Z at the body's right-front, range [-1, 0] (negative = swung out)
  dev.linea_classic.drip_tray.pivot.drip_tray_slide        slide along -Y (positive = pulled out), range [0, 0.12]
  dev.linea_classic.drain_grill.pivot.drain_grill_lift     the tray's grill: slide along +Z (positive = lifted off), range [0, 0.04]
  dev.linea_classic.object.fx_grind* / fx_brew* / fx_hot_water*, steam_wand.fx_steam_wisp_*   hidden effect objects (bake_run shows them)
  dev.linea_classic.object.fx_led_brew_on / fx_gauge_boiler_up, steam_wand.fx_wand_milk / fx_wand_tip   hidden state effects
  dev.linea_classic.drip_tray.fx_tray_fill                 hidden water column in the tray's basin (level effect; slides with the tray)
The hopper, its lid and the upper burr are props (blender/build_props.py) seated on the grinder (named_geoms hopper_seat, burr_seat,
hopper_fill = the seated hopper's rim). Every pivot stores `rest_basis`; a joint value v is applied as matrix_basis = rest @ delta(v).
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
from procgeo import (principled, label_material, emissive_image_material, box, labelled_box, cylinder, annulus, cut_box,  # noqa: E402
                     cut_cylinder, new_empty, make_pivot, world_bbox, face_bbox, set_parent_keep_world, quad, steam_material, _new_mesh_object)

P = "dev.linea_classic."
W, D, H = 0.49, 0.52, 0.444                 # the body (the real 58.5 cm depth includes the tray lip and the group)
FRONT, BACK, BOT, TOP = -D / 2, D / 2, -H / 2, H / 2
TRAY_W, TRAY_D, TRAY_H, TRAY_X = 0.38, 0.15, 0.045, 0.02   # the drip tray (right of the keypad's strip)
GRID_Z = BOT + TRAY_H + 0.003               # top of the drain grill
ALCOVE_Z0, ALCOVE_Z1 = BOT + TRAY_H + 0.006, BOT + 0.265   # the lower front recess holding the group head and the hot water wand
ALCOVE_DEPTH = 0.11
ALCOVE_Y = FRONT + ALCOVE_DEPTH
PANEL_Z = TOP - 0.075                       # the upper band's control row
GROUP_R, GROUP_LEN = 0.040, 0.085
GROUP_Z = ALCOVE_Z0 + 0.155                 # group bottom 11.5 cm over the grill (the tall-cups clearance: the 11 cm takeaway cup fits)
BTN_TRAVEL = 0.002
X = {"hot_water": -0.19, "gauge": -0.105, "brew": 0.0, "display": 0.105, "steam": 0.20}
KEYPAD = {"t1": -0.232, "t2": -0.210, "t3": -0.188}
KEYPAD_Z = BOT + 0.030
MAIN_SW = (-W / 2 + 0.045, FRONT, BOT + 0.11)
MAIN_SWEEP = 1.22                           # the main switch turns 70° from "1" (rest, 0 rad) to "0" (-1.22 rad: clockwise for the viewer)
HOPPER_H = 0.140                            # build_props.hopper(): the seat assumes this height (as the Breville's)
HOPPER_TWIST_RAD = 0.5
GX, GY, GW, GD, GH = 0.365, -0.16, 0.17, 0.24, 0.36        # the grinder column, right of the machine and forward (reach)
GTOP = BOT + GH
WAND_TILT = math.radians(15.0)
WAND_L = 0.235


def bottom_origin(o):
    lo, hi = world_bbox(o)
    c = Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]))
    o.data.transform(Matrix.Translation(-(c - o.matrix_world.translation)))
    o.location = c


def _tapered(name, r_top, r_bottom, depth, center, material, parent):
    import bmesh

    def build(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=r_bottom, radius2=r_top, depth=depth)

    o = _new_mesh_object(name, build, material)
    o.location = center
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def needle(name, centre, angle_deg, length, material, parent):
    """A gauge needle box from the hub along `angle_deg` on the face image's convention (y down → device -Z)."""
    a = math.radians(angle_deg)
    nd = Vector((math.cos(a), 0.0, -math.sin(a)))
    n = box(name, (0.0016, 0.0012, length), (centre[0] + nd.x * length / 2, centre[1], centre[2] + nd.z * length / 2), material, bevel=0.0)
    n.rotation_euler = (0.0, math.atan2(nd.x, nd.z), 0.0)
    set_parent_keep_world(n, parent)
    return n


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
    steel = principled("lc_brushed_steel", (0.64, 0.64, 0.65), rough=0.30, metallic=1.0)
    steel_dark = principled("lc_dark_steel", (0.33, 0.33, 0.34), rough=0.45, metallic=0.9)
    chrome = principled("lc_chrome", (0.85, 0.85, 0.86), rough=0.12, metallic=1.0)
    plastic = principled("lc_black_plastic", (0.03, 0.03, 0.03), rough=0.5)
    rubber = principled("lc_rubber", (0.04, 0.04, 0.04), rough=0.9)
    grounds = principled("lc_grounds", (0.20, 0.11, 0.05), rough=0.95)
    coffee = principled("lc_coffee", (0.30, 0.14, 0.05), rough=0.1, coat=0.3)
    crema = principled("lc_crema_stream", (0.55, 0.33, 0.14), rough=0.5, coat=0.2)
    red = principled("lc_red", (0.85, 0.08, 0.06), rough=0.4)
    blue = principled("lc_blue", (0.10, 0.25, 0.70), rough=0.4)
    water = principled("lc_water", (0.70, 0.82, 0.92), rough=0.05, alpha=0.85, emission=(0.70, 0.82, 0.92), strength=0.08)
    led = principled("lc_led", (0.9, 0.9, 0.9), rough=0.3, emission=(1.0, 1.0, 1.0), strength=4.0)
    led_dark = principled("lc_led_dark", (0.10, 0.10, 0.10), rough=0.3)
    milk_film = principled("lc_milk_film", (0.96, 0.95, 0.90), rough=0.5)
    tray_water = principled("lc_tray_water", (0.66, 0.74, 0.80), rough=0.15, emission=(0.66, 0.74, 0.80), strength=0.2)
    ring_mat = label_material("linea_classic_display", str(tex / "button_ring.png"), base_rgb=(0.85, 0.85, 0.86), rough=0.15, coat=0.0)
    ring_mat.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    rb = ring_mat.node_tree.nodes["Principled BSDF"]
    ring_tex = next(n for n in ring_mat.node_tree.nodes if n.type == "TEX_IMAGE")
    ring_mat.node_tree.links.new(ring_tex.outputs["Color"], rb.inputs["Emission Color"]); rb.inputs["Emission Strength"].default_value = 1.5
    band_print = label_material("lc_band_print", str(tex / "band_print.png"), base_rgb=(0.64, 0.64, 0.65), rough=0.30, coat=0.0)
    keypad_print = label_material("lc_keypad_print", str(tex / "keypad_print.png"), base_rgb=(0.33, 0.33, 0.34), rough=0.45, coat=0.0)
    gauge_face = label_material("lc_gauge_face", str(tex / "gauge_face.png"), base_rgb=(0.95, 0.95, 0.94), rough=0.3, coat=0.0)
    knob_face = label_material("lc_knob_face", str(tex / "knob_face.png"), base_rgb=(0.03, 0.03, 0.03), rough=0.35, coat=0.3)
    knob_plain = label_material("lc_knob_plain", str(tex / "knob_plain.png"), base_rgb=(0.03, 0.03, 0.03), rough=0.35, coat=0.3)
    ring_steam = label_material("lc_ring_steam", str(tex / "ring_steam.png"), base_rgb=(0.64, 0.64, 0.65), rough=0.30, coat=0.0)
    ring_main = label_material("lc_ring_main", str(tex / "ring_main.png"), base_rgb=(0.64, 0.64, 0.65), rough=0.30, coat=0.0)
    for mt in (band_print, ring_steam, ring_main):
        mt.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    display_mat = emissive_image_material("linea_display", str(tex / "display_idle.png"))

    root = new_empty(P + "object", Matrix.Identity(4), size=0.1)

    # ---- body: shell with the lower-front alcove (group head, hot water wand) and the drip-tray recess; the upper band stays at the front
    shell = box(P + "object.shell", (W, D, H), (0, 0, 0), steel, bevel=0.010, segments=6, parent=root)
    cut_box(shell, (W - 0.040, ALCOVE_DEPTH + 0.02, ALCOVE_Z1 - ALCOVE_Z0), (0, FRONT + ALCOVE_DEPTH / 2 - 0.01, (ALCOVE_Z0 + ALCOVE_Z1) / 2))   # alcove
    cut_box(shell, (TRAY_W + 0.020, TRAY_D + 0.02, TRAY_H + 0.004), (TRAY_X, FRONT + TRAY_D / 2 - 0.01, BOT + (TRAY_H + 0.004) / 2))             # tray recess
    box(P + "object.alcove_back", (W - 0.044, 0.004, ALCOVE_Z1 - ALCOVE_Z0 - 0.004), (0, ALCOVE_Y - 0.002, (ALCOVE_Z0 + ALCOVE_Z1) / 2), steel_dark, bevel=0.0, parent=root)
    box(P + "object.alcove_floor", (W - 0.044, ALCOVE_DEPTH, 0.004), (0, FRONT + ALCOVE_DEPTH / 2, ALCOVE_Z0 - 0.002), steel_dark, bevel=0.0, parent=root)
    box(P + "object.band_seam", (W - 0.004, 0.0015, 0.002), (0, FRONT - 0.0005, ALCOVE_Z1 + 0.001), steel_dark, bevel=0.0, parent=root)
    labelled_box(P + "object.band_print", (0.45, 0.0006, 0.030), (0, FRONT - 0.0002, PANEL_Z - 0.040), steel, band_print, parent=root, bevel=0.0)
    labelled_box(P + "object.keypad_print", (0.070, 0.0006, 0.010), (-0.210, FRONT - 0.0002, KEYPAD_Z + 0.012), steel_dark, keypad_print, parent=root, bevel=0.0)
    box(P + "object.keypad_box", (0.075, 0.004, 0.030), (-0.210, FRONT + 0.0015, KEYPAD_Z + 0.004), steel_dark, bevel=0.001, parent=root)   # the electronics box's front
    # the cup tray on top: a plate with rails on three sides (the front open for the cups)
    box(P + "object.top_deck", (W - 0.040, D - 0.060, 0.003), (0.0, 0.010, TOP + 0.0015), steel_dark, bevel=0.001, parent=root)
    for sx in (-1, 1):
        box(P + f"object.deck_rail_{'l' if sx < 0 else 'r'}", (0.006, D - 0.060, 0.012), (sx * (W / 2 - 0.023), 0.010, TOP + 0.006), steel_dark, bevel=0.001, parent=root)
    box(P + "object.deck_rail_back", (W - 0.040, 0.006, 0.012), (0.0, 0.010 + (D - 0.060) / 2, TOP + 0.006), steel_dark, bevel=0.001, parent=root)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(P + f"object.foot_{sx}_{sy}", 0.014, 0.012, (sx * (W / 2 - 0.050), sy * (D / 2 - 0.060), BOT - 0.006), rubber, parent=root, vertices=20)
    cylinder(P + "object.cord", 0.0045, 0.06, (-W / 2 + 0.05, BACK + 0.03, BOT + 0.03), rubber, axis="Y", parent=root, vertices=12)
    cylinder(P + "object.water_line", 0.004, 0.06, (0.10, BACK + 0.03, BOT + 0.02), plastic, axis="Y", parent=root, vertices=12)       # plumbed in: the braided hose
    cylinder(P + "object.drain_line", 0.006, 0.06, (TRAY_X, BACK + 0.03, BOT + 0.01), rubber, axis="Y", parent=root, vertices=12)

    # ---- keys (round chrome caps with a lit ring, slide joints): HOT WATER and BREW on the band, T1 / T2 / T3 on the electronics box
    btns = {}

    def push_button(kid, x, y_face, z, r):
        piv = make_pivot(P + f"btn_{kid}.pivot.btn_{kid}_slide", (x, y_face, z), (0, 1, 0), f"btn_{kid}_slide", "slide", (0.0, BTN_TRAVEL), root)
        cap = cylinder(P + f"btn_{kid}.cap", r, 0.008, (x, y_face - 0.004, z), chrome, axis="Y", parent=piv, vertices=48, bevel=0.0012, label_mat=ring_mat)
        annulus(P + f"object.btn_{kid}_bezel", r + 0.003, r + 0.0005, 0.003, (x, y_face - 0.0005, z), steel_dark, axis="Y", parent=root)
        btns[kid] = cap

    for kid in ("hot_water", "brew"):
        push_button(kid, X[kid], FRONT, PANEL_Z, tman["radius"][kid])
    for kid, x in KEYPAD.items():
        push_button(kid, x, FRONT, KEYPAD_Z, tman["radius"][kid])
    # the BREW switch's light (dark LED over the key; lit by the hidden cap fx_led_brew_on once the machine is heated)
    cylinder(P + "object.led_brew", 0.0018, 0.001, (X["brew"], FRONT - 0.0005, PANEL_Z + 0.022), led_dark, axis="Y", parent=root, vertices=12)
    lit = cylinder(P + "object.fx_led_brew_on", 0.0020, 0.001, (X["brew"], FRONT - 0.0012, PANEL_Z + 0.022), led, axis="Y", parent=root, vertices=12)
    lit.hide_render = lit.hide_viewport = True

    # ---- the two-scale pressure gauge: bezel, face, the pump needle on a hinge (effect), the boiler needle at rest and (hidden) at 1.3 bar
    gx = X["gauge"]
    annulus(P + "object.gauge_bezel", 0.031, 0.027, 0.008, (gx, FRONT - 0.004, PANEL_Z), chrome, axis="Y", parent=root)
    cylinder(P + "object.gauge_face", 0.027, 0.002, (gx, FRONT - 0.001, PANEL_Z), steel_dark, axis="Y", parent=root, vertices=64, label_mat=gauge_face)
    ng = make_pivot(P + "gauge_needle.pivot.gauge_needle_turn", (gx, FRONT - 0.003, PANEL_Z), (0, 1, 0), "gauge_needle_turn", "hinge", (0.0, 2.4), root)
    needle(P + "gauge_needle.needle", (gx, FRONT - 0.0035, PANEL_Z), 150.0, 0.014, red, ng)                         # inner scale: the pump
    cylinder(P + "gauge_needle.hub", 0.0025, 0.002, (gx, FRONT - 0.0035, PANEL_Z), plastic, axis="Y", parent=ng, vertices=16)
    needle(P + "object.gauge_boiler_needle", (gx, FRONT - 0.0030, PANEL_Z), 150.0, 0.022, blue, root)              # outer scale: the boiler, at rest
    up = needle(P + "object.fx_gauge_boiler_up", (gx, FRONT - 0.0030, PANEL_Z), 150.0 + math.degrees(1.0), 0.022, blue, root)   # … and heated (state effect)
    up.hide_render = up.hide_viewport = True

    # ---- the display (7-segment readout) in a dark bezel
    dx = X["display"]
    box(P + "object.display_bezel", (0.085, 0.004, 0.038), (dx, FRONT + 0.0015, PANEL_Z), plastic, bevel=0.001, parent=root)
    disp = labelled_box(P + "object.display", (0.075, 0.0006, 0.028), (dx, FRONT - 0.0008, PANEL_Z), plastic, display_mat, parent=root, bevel=0.0)
    display_face_c = (dx, FRONT - 0.0011, PANEL_Z)

    # ---- the steam knob (half-turn valve, front-facing) and the main switch (rotary 0 / 1, lower left)
    stp = (X["steam"], FRONT, PANEL_Z)
    labelled_box(P + "object.steam_ring", (0.070, 0.0006, 0.070), (stp[0], FRONT - 0.0002, stp[2]), steel, ring_steam, parent=root, bevel=0.0)
    skp = make_pivot(P + "steam_knob.pivot.steam_knob_turn", stp, (0, -1, 0), "steam_knob_turn", "hinge", (0.0, 1.6), root)
    skk = cylinder(P + "steam_knob.knob", 0.018, 0.016, (stp[0], FRONT - 0.008, stp[2]), plastic, axis="Y", parent=skp, vertices=48, bevel=0.0025, label_mat=knob_face)
    box(P + "steam_knob.pointer", (0.003, 0.002, 0.013), (stp[0], FRONT - 0.0165, stp[2] + 0.010), chrome, bevel=0.0, parent=skp)
    labelled_box(P + "object.main_ring", (0.050, 0.0006, 0.050), (MAIN_SW[0], FRONT - 0.0002, MAIN_SW[2]), steel, ring_main, parent=root, bevel=0.0)
    msp = make_pivot(P + "main_switch.pivot.main_switch_turn", MAIN_SW, (0, -1, 0), "main_switch_turn", "hinge", (-MAIN_SWEEP, 0.0), root)   # rest = "1"
    msk = cylinder(P + "main_switch.knob", 0.013, 0.012, (MAIN_SW[0], FRONT - 0.006, MAIN_SW[2]), plastic, axis="Y", parent=msp, vertices=48, bevel=0.002, label_mat=knob_plain)
    ma = math.radians(-35.0)                                                 # the pointer on the "1" mark at rest (ring_image: "1" left, "0" right)
    mp = box(P + "main_switch.pointer", (0.003, 0.002, 0.010), (MAIN_SW[0] + 0.007 * math.sin(ma), FRONT - 0.0125, MAIN_SW[2] + 0.007 * math.cos(ma)), chrome, bevel=0.0)
    mp.rotation_euler = (0.0, ma, 0.0)
    set_parent_keep_world(mp, msp)

    # ---- group head (saturated group: a chrome cylinder from the alcove back) with the brew streams; the hot water wand on the left
    gy = ALCOVE_Y - GROUP_LEN / 2
    cylinder(P + "object.group_head", GROUP_R, GROUP_LEN, (0.0, gy, GROUP_Z), chrome, axis="Y", parent=root, vertices=64, bevel=0.003)
    annulus(P + "object.group_collar", GROUP_R + 0.008, GROUP_R, 0.012, (0.0, ALCOVE_Y - 0.006, GROUP_Z), steel_dark, axis="Y", parent=root)
    cylinder(P + "object.group_screen", GROUP_R - 0.006, 0.003, (0.0, gy - 0.010, GROUP_Z - GROUP_R - 0.0005), steel_dark, parent=root, vertices=48)   # the shower screen
    group_locked = (0.0, gy, GROUP_Z - GROUP_R - 0.045)                   # portafilter origin when locked (basket top = group bottom)
    cup_place = (0.0, gy - 0.006, GRID_Z)
    for sx in (-1, 1):
        side = 'l' if sx < 0 else 'r'
        length = group_locked[2] - cup_place[2] - 0.062
        st = _tapered(P + f"object.fx_brew_stream_{side}", 0.0022, 0.0014, length, (sx * 0.010, gy - 0.006, (group_locked[2] + cup_place[2] + 0.062) / 2), coffee, root)
        st.hide_render = st.hide_viewport = True
        tip = cylinder(P + f"object.fx_brew_crema_{side}", 0.0024, 0.010, (sx * 0.010, gy - 0.006, group_locked[2] - 0.062 - 0.005), crema, parent=root, vertices=10)
        tip.hide_render = tip.hide_viewport = True
    hwx, hwy = -0.145, FRONT + 0.050
    hw_top, hw_tip = ALCOVE_Z1, ALCOVE_Z0 + 0.115                       # the nozzle 11.5 cm over the grill: the latte mug and the soak tub fit under it
    cylinder(P + "object.hot_water_wand", 0.005, hw_top - hw_tip, (hwx, hwy, (hw_top + hw_tip) / 2), chrome, parent=root, vertices=16)
    cylinder(P + "object.hot_water_nozzle", 0.007, 0.012, (hwx, hwy, hw_tip + 0.006), chrome, parent=root, vertices=16)
    fxw = cylinder(P + "object.fx_hot_water", 0.0025, hw_tip - GRID_Z, (hwx, hwy, (hw_tip + GRID_Z) / 2), water, parent=root, vertices=12)
    fxw.hide_render = fxw.hide_viewport = True
    fxsp = cylinder(P + "object.fx_hot_water_splash", 0.014, 0.0015, (hwx, hwy, GRID_Z + 0.001), water, parent=root, vertices=24)
    fxsp.hide_render = fxsp.hide_viewport = True
    hot_water_place = (hwx, hwy, GRID_Z)

    # ---- drip tray (slides out) with its basin and water column; the drain grill lifts off (its own joint)
    tp = make_pivot(P + "drip_tray.pivot.drip_tray_slide", (TRAY_X, FRONT, BOT + TRAY_H / 2), (0, -1, 0), "drip_tray_slide", "slide", (0.0, 0.12), root)
    tray = box(P + "drip_tray.tray", (TRAY_W, TRAY_D, TRAY_H), (TRAY_X, FRONT + TRAY_D / 2, BOT + TRAY_H / 2), steel_dark, bevel=0.003, parent=tp)
    cut_box(tray, (TRAY_W - 0.016, TRAY_D - 0.016, TRAY_H), (TRAY_X, FRONT + TRAY_D / 2, BOT + TRAY_H / 2 + 0.010))
    box(P + "drip_tray.lip", (0.080, 0.006, 0.014), (TRAY_X, FRONT - 0.003, BOT + TRAY_H - 0.009), steel_dark, bevel=0.002, parent=tp)
    TRAY_FILL_H = 0.030
    fxtr = box(P + "drip_tray.fx_tray_fill", (TRAY_W - 0.020, TRAY_D - 0.020, TRAY_FILL_H), (TRAY_X, FRONT + TRAY_D / 2, BOT + 0.0105 + TRAY_FILL_H / 2), tray_water, bevel=0.0)
    bottom_origin(fxtr)
    set_parent_keep_world(fxtr, tp)
    fxtr.hide_render = fxtr.hide_viewport = True
    gp = make_pivot(P + "drain_grill.pivot.drain_grill_lift", (TRAY_X, FRONT + TRAY_D / 2, GRID_Z), (0, 0, 1), "drain_grill_lift", "slide", (0.0, 0.04), root)
    grill = box(P + "drain_grill.grill", (TRAY_W - 0.010, TRAY_D - 0.010, 0.003), (TRAY_X, FRONT + TRAY_D / 2, GRID_Z - 0.0015), chrome, bevel=0.0, parent=gp)
    for k in range(9):
        cut_box(grill, (TRAY_W - 0.040, 0.005, 0.01), (TRAY_X, FRONT + 0.014 + k * 0.014, GRID_Z - 0.0015))
    cylinder(P + "drain_grill.handle", 0.008, 0.022, (TRAY_X, FRONT + 0.014, GRID_Z + 0.011), chrome, parent=gp, vertices=24, bevel=0.002)   # a vertical knob at the
    grill_handle = (TRAY_X, FRONT + 0.014, GRID_Z + 0.022)                                                                                  # grill's front: lifted by it
    drain_well = (TRAY_X, FRONT + 0.040, BOT + 0.004)                     # the recess floor in front, reachable with the tray slid out
    tray_lip = (TRAY_X, FRONT - 0.006, BOT + TRAY_H - 0.009)

    # ---- places on the machine top (the cup tray)
    deck_place = (0.0, -0.10, TOP + 0.003)
    top_shelf = (0.16, -0.17, TOP + 0.003)                                # the cloth's home (front right)
    deck_end_left = (-0.16, -0.17, TOP + 0.003)
    top_strip = (0.0, 0.05, TOP + 0.003)

    # ---- steam wand (ball joint on the right front, hangs down leaning outward, swings forward when negative) with the steam effects
    wp = (W / 2 - 0.055, FRONT - 0.012, PANEL_Z - 0.075)
    wand_piv = make_pivot(P + "steam_wand.pivot.steam_wand_swing", wp, (0, 0, 1), "steam_wand_swing", "hinge", (-1.0, 0.0), root)
    box(P + "object.wand_mount", (0.030, 0.016, 0.030), (wp[0], FRONT + 0.006, wp[2]), steel_dark, bevel=0.003, parent=root)
    import bmesh  # noqa: E402
    bm_ball = bpy.data.meshes.new(P + "steam_wand.ball"); bmb = bmesh.new(); bmesh.ops.create_uvsphere(bmb, u_segments=20, v_segments=12, radius=0.013)
    bmb.to_mesh(bm_ball); bmb.free(); ball = bpy.data.objects.new(P + "steam_wand.ball", bm_ball); bpy.context.scene.collection.objects.link(ball)
    ball.data.materials.append(chrome); ball.location = wp
    for pg in bm_ball.polygons: pg.use_smooth = True
    set_parent_keep_world(ball, wand_piv)
    tube_c = (wp[0] + math.sin(WAND_TILT) * WAND_L / 2, wp[1], wp[2] - math.cos(WAND_TILT) * WAND_L / 2)
    tube = cylinder(P + "steam_wand.tube", 0.0055, WAND_L, tube_c, chrome, parent=wand_piv, vertices=16)
    tube.rotation_euler = (0.0, WAND_TILT, 0.0)
    grip_c = (wp[0] + math.sin(WAND_TILT) * 0.050, wp[1], wp[2] - math.cos(WAND_TILT) * 0.050)
    sleeve = cylinder(P + "steam_wand.grip", 0.0085, 0.045, grip_c, rubber, parent=wand_piv, vertices=20)
    sleeve.rotation_euler = (0.0, WAND_TILT, 0.0)
    tip = (wp[0] + math.sin(WAND_TILT) * WAND_L, wp[1], wp[2] - math.cos(WAND_TILT) * WAND_L)
    fxtip = cylinder(P + "steam_wand.fx_wand_tip", 0.004, 0.012, (tip[0] + math.sin(WAND_TILT) * 0.006, tip[1], tip[2] - math.cos(WAND_TILT) * 0.006), chrome, parent=wand_piv, vertices=12)
    fxtip.hide_render = fxtip.hide_viewport = True
    steam_wisp = steam_material("lc_steam_wisp")
    for k, yaw in enumerate((0.0, math.pi / 2)):
        w = quad(P + f"steam_wand.fx_steam_wisp_{k}", 0.09, 0.24, (tip[0] + math.sin(WAND_TILT) * 0.004, tip[1], tip[2] - math.cos(WAND_TILT) * 0.004), steam_wisp, yaw_rad=yaw, parent=wand_piv)
        w.hide_render = w.hide_viewport = True
    fxm = cylinder(P + "steam_wand.fx_wand_milk", 0.0068, 0.030, (tip[0] - math.sin(WAND_TILT) * 0.012, tip[1], tip[2] + math.cos(WAND_TILT) * 0.012), milk_film,
                   parent=wand_piv, vertices=16)
    fxm.rotation_euler = (0.0, WAND_TILT, 0.0)
    fxm.hide_render = fxm.hide_viewport = True

    # ---- the grinder: a column right of the machine with the hopper seat (hopper / lid / burr are props), the adjustment collar, the chute and the fork
    box(P + "object.grinder_body", (GW, GD, GH), (GX, GY, BOT + GH / 2), steel_dark, bevel=0.006, parent=root)
    box(P + "object.grinder_base", (GW + 0.02, GD + 0.02, 0.012), (GX, GY, BOT + 0.006), plastic, bevel=0.003, parent=root)
    SEAT_H = 0.012
    THROAT_R, THROAT_D = 0.040, 0.020
    gbody = bpy.data.objects[P + "object.grinder_body"]
    cut_cylinder(gbody, THROAT_R, 2 * THROAT_D, (GX, GY, GTOP), vertices=48)
    annulus(P + "object.hopper_base", 0.062, THROAT_R, SEAT_H, (GX, GY, GTOP + SEAT_H / 2), plastic, parent=root, vertices=64)
    cylinder(P + "object.throat_floor", THROAT_R - 0.001, 0.002, (GX, GY, GTOP - THROAT_D + 0.001), steel_dark, parent=root, vertices=48)
    hopper_seat = (GX, GY, GTOP + SEAT_H)
    burr_seat = (GX, GY, GTOP - THROAT_D + 0.002)
    hopper_rim = (GX, GY, GTOP + SEAT_H + HOPPER_H)
    gsz = (GX, GY, GTOP - 0.016)
    gsp = make_pivot(P + "grind_size.pivot.grind_size_turn", gsz, (0, 0, 1), "grind_size_turn", "hinge", (-2.1, 2.1), root)
    annulus(P + "grind_size.collar", 0.080, 0.062, 0.016, gsz, plastic, parent=gsp, vertices=64)
    tab = box(P + "grind_size.tab", (0.012, 0.030, 0.012), (GX, GY - 0.080 - 0.012, gsz[2]), plastic, bevel=0.002, parent=gsp)
    labelled_box(P + "object.grind_print", (0.060, 0.0006, 0.012), (GX, GY - GD / 2 - 0.0002, GTOP - 0.045), steel_dark, keypad_print, parent=root, bevel=0.0)
    out_box = box(P + "object.grinder_outlet", (0.050, 0.040, 0.050), (GX, GY - GD / 2 - 0.020, BOT + 0.155), steel_dark, bevel=0.003, parent=root)
    cylinder(P + "object.grinder_chute", 0.010, 0.012, (GX, GY - GD / 2 - 0.030, BOT + 0.124), plastic, parent=root, vertices=20)
    fz = BOT + 0.075
    for sx in (-1, 1):
        box(P + f"object.fork_prong_{'l' if sx < 0 else 'r'}", (0.010, 0.060, 0.012), (GX + sx * 0.040, GY - GD / 2 - 0.030, fz), plastic, bevel=0.002, parent=root)
    box(P + "object.fork_bar", (0.090, 0.010, 0.012), (GX, GY - GD / 2 - 0.004, fz), plastic, bevel=0.002, parent=root)
    cradle_origin = (GX, GY - GD / 2 - 0.030, fz + 0.006 - 0.014)         # portafilter origin: its ring (z0 = 0.014) rests on the prongs
    fxg = cylinder(P + "object.fx_grind_grounds", 0.026, 0.008, (GX, GY - GD / 2 - 0.030, cradle_origin[2] + 0.014 + 0.010), grounds, parent=root, vertices=32)
    fxg.hide_render = fxg.hide_viewport = True

    # ---- measure
    bpy.context.view_layer.update()
    measured = {"device_id": "linea_classic", "bodies": {}, "joints": {}, "named_geoms": {}, "keys": {}}
    lo_all, hi_all = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            lo, hi = world_bbox(o)
            measured["bodies"][o.name] = {"bbox_min": lo, "bbox_max": hi, "parent": o.parent.name if o.parent else None}
            # the station's bbox is the machine's (the executor pulls props clear of its front): the grinder, its fork and the lines stay out
            if o.name.startswith(P + "object.") and not any(s in o.name for s in (".cord", ".water_line", ".drain_line", ".grinder_", ".hopper_base",
                                                                                   ".throat_floor", ".fork_", ".fx_grind", ".grind_print")):
                lo_all = [min(x, y) for x, y in zip(lo_all, lo)]
                hi_all = [max(x, y) for x, y in zip(hi_all, hi)]
    measured["overall_bbox"] = {"min": lo_all, "max": hi_all, "size": [h - l for l, h in zip(lo_all, hi_all)]}
    pivots = [skp, msp, gsp, ng, wand_piv, tp, gp] + [btns[k].parent for k in btns]
    for piv in pivots:
        measured["joints"][piv["joint_name"]] = {"pivot_object": piv.name, "type": piv["joint_type"], "world_pivot": list(piv.matrix_world.translation),
                                                "world_axis": list(piv["joint_axis_world"]), "range": list(piv["joint_range"])}
    for kid, o in btns.items():
        measured["keys"][kid] = {"cap": o.name, "pivot_object": o.parent.name, "joint_name": o.parent["joint_name"], "face": face_bbox(o, "-Y"), "label": kid}
    swing = -0.6
    rel = Vector(tip) - Vector(wp)
    tip_out = Vector(wp) + Matrix.Rotation(swing, 3, "Z") @ rel
    glo, ghi = world_bbox(sleeve)
    measured["fills"] = {"fx_tray_fill": TRAY_FILL_H}
    measured["fx"] = {o.name.rsplit(".", 1)[1]: o.name for o in bpy.data.objects if o.type == "MESH" and ".fx_" in o.name}
    tlo, thi = world_bbox(fxtr)
    taxis = fxtr.matrix_world.to_3x3().col[2]
    measured["fill_geoms"] = {"fx_tray_fill": {"bbox_min": tlo, "bbox_max": thi, "origin": list(fxtr.matrix_world.translation),
                                               "scale_axis_world": [taxis.x, taxis.y, taxis.z]}}
    measured["named_geoms"] = {
        "cradle_rest": {"center": list(cradle_origin), "note": "portafilter origin resting in the grinder's fork, handle toward -Y"},
        "group_locked": {"center": list(group_locked), "note": "portafilter origin locked under the group head, handle toward -Y"},
        "cup_place": {"center": list(cup_place)},
        "jug_place": {"center": [tip_out.x, tip_out.y, BOT], "wand_swing_rad": swing, "note": "jug origin on the counter under the swung-out wand tip"},
        "wand_tip_rest": {"center": list(tip)}, "wand_grip": {"center": [(glo[0] + ghi[0]) / 2, (glo[1] + ghi[1]) / 2, (glo[2] + ghi[2]) / 2]},
        "steam_knob_face": {"center": [stp[0], world_bbox(skk)[0][1], stp[2]], "normal": [0, -1, 0], "radius": 0.018},
        "main_switch_face": {"center": [MAIN_SW[0], world_bbox(msk)[0][1], MAIN_SW[2]], "normal": [0, -1, 0], "radius": 0.013},
        "grind_size_face": {"center": [GX, world_bbox(tab)[0][1], gsz[2]], "normal": [0, -1, 0], "radius": 0.008},
        "tray_lip": {"center": list(tray_lip), "normal": [0, -1, 0]},
        "grill_handle": {"center": list(grill_handle), "axis": [1, 0, 0]},
        "hopper_seat": {"center": list(hopper_seat), "twist_rad": HOPPER_TWIST_RAD, "note": "hopper prop origin seated on the grinder; it seats / unseats with a twist"},
        "burr_seat": {"center": list(burr_seat), "note": "upper burr prop origin in the grinder throat (reachable only with the hopper off)"},
        "hopper_fill": {"center": list(hopper_rim), "note": "the seated hopper's rim: where beans are poured in (lid off) and where the lid sits"},
        "top_shelf": {"center": list(top_shelf), "note": "prop origin on the cup tray, front right (the cloth's home)"},
        "deck_place": {"center": list(deck_place), "note": "prop origin on the cup tray, front centre"},
        "deck_end_left": {"center": list(deck_end_left), "note": "prop origin on the cup tray, front left"},
        "top_strip": {"center": list(top_strip), "note": "prop origin on the cup tray behind the front row"},
        "hot_water_place": {"center": list(hot_water_place), "note": "cup / jug origin on the grill under the hot water wand"},
        "drain_well": {"center": list(drain_well), "note": "the tray recess floor, exposed with the tray slid out: the drain well the cloth wipes"},
        "display_face": {"center": list(display_face_c), "normal": [0, -1, 0]},
        "gauge": {"center": [gx, FRONT - 0.003, PANEL_Z], "needle_good_rad": 2.09, "boiler_up_rad": 1.0},
        "alcove": {"y_face": ALCOVE_Y, "z0": ALCOVE_Z0, "z1": ALCOVE_Z1}, "grid_z": GRID_Z,
    }
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    n_mesh = sum(1 for o in bpy.data.objects if o.type == "MESH")
    print(f"[build_linea_classic] {n_mesh} meshes, {len(measured['joints'])} joints, bbox size {[round(v, 3) for v in measured['overall_bbox']['size']]}; saved {a.out_blend}")


main()
