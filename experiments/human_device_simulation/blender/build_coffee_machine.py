"""Procedural Breville/Sage Barista Express-style espresso machine with an integrated grinder (coffee_machine). A documented
generic model laid out after the user's reference video; no manufacturer accuracy is claimed.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_coffee_machine.py -- \
      --textures <dir from `python -m device_video.coffee_machine textures`> --out-blend <coffee_machine.blend> --measured <json>

Device frame: metres, origin at the centre of the body's bounding box (shell), +Z up, front faces -Y, steam side +X.
  dev.coffee_machine.object                                root empty; static parts under object.*
  dev.coffee_machine.btn_<id>.pivot.btn_<id>_slide         round chrome buttons: slide, local +Z = world +Y, range [0, 0.002]
  dev.coffee_machine.grind_amount.pivot.grind_amount_turn  front dial: hinge about +Y
  dev.coffee_machine.grind_size.pivot.grind_size_turn      left-side dial: hinge about -X
  dev.coffee_machine.steam_dial.pivot.steam_dial_turn      right-side dial: hinge about +X
  dev.coffee_machine.gauge_needle.pivot.gauge_needle_turn  pressure needle: hinge about +Y (driven as an effect)
  dev.coffee_machine.steam_wand.pivot.steam_wand_swing     wand: hinge about +Z at the body's right-front corner (negative = swung out)
  dev.coffee_machine.drip_tray.pivot.drip_tray_slide       slide along -Y (positive = pulled out), range [0, 0.12]
  dev.coffee_machine.water_tank.pivot.water_tank_lift      slide along +Z (positive = lifted), range [0, 0.10]
  dev.coffee_machine.object.fx_grind* / fx_brew* / fx_steam*   hidden effect objects shown by bake_run during fx_* effects
  dev.coffee_machine.object.fx_led_*_on, steam_wand.fx_wand_milk  hidden state effects (lit CLEAN / DESCALE / POWER / FILTER lights, milk film on the wand)
  dev.coffee_machine.drip_tray.fx_tray_fill                hidden water column in the tray's basin (level effect; slides with the tray)
The hopper, its lid and the upper burr are props (blender/build_props.py); the device carries their seats (named_geoms hopper_seat,
burr_seat, hopper_fill = the seated hopper's rim) and the water tank the filter cartridge's seat (tank_filter_seat).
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
from procgeo import (principled, label_material, emissive_image_material, box, labelled_box, cylinder, annulus, cut_box,  # noqa: E402
                     cut_cylinder, new_empty, make_pivot, world_bbox, face_bbox, set_parent_keep_world, quad, steam_material)

def _tapered(name, r_top, r_bottom, depth, center, material, parent):
    """A vertical stream thicker at the top (coffee_sim_realism Task 4)."""
    import bmesh
    from procgeo import _new_mesh_object

    def build(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=r_bottom, radius2=r_top, depth=depth)

    o = _new_mesh_object(name, build, material)
    o.location = center
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def clear_glass(name, rgb=(0.95, 0.97, 1.0), rough=0.02):
    """build_props.glass_mat reproduced for the device (the two build scripts share no module): a Transparent BSDF (camera rays
    pass straight through, so the water level is seen where it is) + a constant 0.06 glossy layer for highlights, and a Transparent
    BSDF on shadow rays so the inside is lit. A refracting glass / transmission plastic hides the contents, a Fresnel coat darkens
    them (problem.md 2026-10-19)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent"); tr.inputs["Color"].default_value = (*rgb, 1.0)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy"); gl.inputs["Roughness"].default_value = rough
    coat = nt.nodes.new("ShaderNodeMixShader")
    coat.inputs["Fac"].default_value = 0.06
    nt.links.new(tr.outputs["BSDF"], coat.inputs[1])
    nt.links.new(gl.outputs["BSDF"], coat.inputs[2])
    lp = nt.nodes.new("ShaderNodeLightPath"); shadow = nt.nodes.new("ShaderNodeBsdfTransparent"); mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs["Fac"])
    nt.links.new(coat.outputs["Shader"], mix.inputs[1])
    nt.links.new(shadow.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


P = "dev.coffee_machine."
W, H, D = 0.310, 0.335, 0.330
FRONT, BACK, BOT, TOP = -D / 2, D / 2, -H / 2, H / 2
ALCOVE_Y = FRONT + 0.090                 # recessed face of the lower front (group head area)
ALCOVE_Z0, ALCOVE_Z1 = BOT + 0.050, 0.085
TRAY_H, TRAY_D = 0.046, 0.140
GRID_Z = BOT + TRAY_H + 0.003            # top of the drip grid
PANEL_Z = 0.125                          # control row height
GROUP_R, GROUP_LEN, GROUP_Z = 0.038, 0.035, 0.038
BTN_TRAVEL = 0.002
HOPPER_H = 0.140                         # height of the hopper prop (blender/build_props.py hopper(); tests/test_coffee_machine.py checks the two agree)
HOPPER_TWIST_RAD = 0.5                   # the hopper seats with a ± 0.5 rad twist, as the portafilter locks
PANEL_X = {"power": -0.120, "grind_amount": -0.084, "filter_size": -0.048, "gauge": 0.0, "program": 0.048, "one_cup": 0.084, "two_cup": 0.120}


def bottom_origin(o):
    """Move a mesh object's origin to the bottom of its geometry (so a Z scale grows it upward); the world pose is unchanged."""
    zmin = min(v.co.z for v in o.data.vertices)
    o.data.transform(Matrix.Translation((0.0, 0.0, -zmin)))
    o.location.z += zmin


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
    steel = principled("cm_brushed_steel", (0.62, 0.62, 0.63), rough=0.32, metallic=1.0)
    steel_dark = principled("cm_dark_steel", (0.35, 0.35, 0.36), rough=0.45, metallic=0.9)
    chrome = principled("cm_chrome", (0.85, 0.85, 0.86), rough=0.12, metallic=1.0)
    plastic = principled("cm_black_plastic", (0.03, 0.03, 0.03), rough=0.5)
    rubber = principled("cm_rubber", (0.04, 0.04, 0.04), rough=0.9)
    tank_plastic = clear_glass("cm_tank")      # refraction-free clear body (2026-10-20): the frosted transmission plastic hid the water level
    grounds = principled("cm_grounds", (0.20, 0.11, 0.05), rough=0.95)
    coffee = principled("cm_coffee", (0.30, 0.14, 0.05), rough=0.1, coat=0.3)
    steam = principled("cm_steam", (1.0, 1.0, 1.0), rough=1.0, alpha=0.18)
    red = principled("cm_red", (0.85, 0.08, 0.06), rough=0.4)
    water = principled("cm_water", (0.70, 0.82, 0.92), rough=0.05, alpha=0.85, emission=(0.70, 0.82, 0.92), strength=0.08)   # tank water (plan 3 polish):
    # light blue-grey, no transmission (a refracting column read pale behind the clear tank wall), a touch of emission like cm_tray_water
    led = principled("cm_led", (0.9, 0.9, 0.9), rough=0.3, emission=(1.0, 1.0, 1.0), strength=4.0)
    led_dark = principled("cm_led_dark", (0.10, 0.10, 0.10), rough=0.3)                 # an unlit panel light (plan 2: CLEAN / DESCALE are lit by effects)
    led_amber = principled("cm_led_amber", (1.0, 0.55, 0.10), rough=0.3, emission=(1.0, 0.55, 0.10), strength=6.0)
    milk_film = principled("cm_milk_film", (0.96, 0.95, 0.90), rough=0.5)
    tray_water = principled("cm_tray_water", (0.66, 0.74, 0.80), rough=0.15, emission=(0.66, 0.74, 0.80), strength=0.2)   # drip-tray water: opaque,
    # pale blue-grey and slightly emissive so it reads through the 5 mm grid slots in the basin's shadow (plan 3 Task 1 review; it keeps this
    # material when it fills from empty: device_video.fx.BUILT_MATERIAL_FILLS)
    ring_mat = label_material("coffee_machine_display", str(tex / "button_ring.png"), base_rgb=(0.85, 0.85, 0.86), rough=0.15, coat=0.0)
    ring_mat.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    rb = ring_mat.node_tree.nodes["Principled BSDF"]
    ring_tex = next(n for n in ring_mat.node_tree.nodes if n.type == "TEX_IMAGE")
    ring_mat.node_tree.links.new(ring_tex.outputs["Color"], rb.inputs["Emission Color"]); rb.inputs["Emission Strength"].default_value = 1.5
    panel_print = label_material("cm_panel_print", str(tex / "panel_print.png"), base_rgb=(0.62, 0.62, 0.63), rough=0.32, coat=0.0)
    panel_print.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    gauge_face = label_material("cm_gauge_face", str(tex / "gauge_face.png"), base_rgb=(0.95, 0.95, 0.94), rough=0.3, coat=0.0)
    knob_face = label_material("cm_knob_face", str(tex / "knob_face.png"), base_rgb=(0.03, 0.03, 0.03), rough=0.35, coat=0.3)
    ring_grind = label_material("cm_ring_grind_size", str(tex / "ring_grind_size.png"), base_rgb=(0.62, 0.62, 0.63), rough=0.32, coat=0.0)
    ring_steam = label_material("cm_ring_steam", str(tex / "ring_steam.png"), base_rgb=(0.62, 0.62, 0.63), rough=0.32, coat=0.0)
    for m in (ring_grind, ring_steam):
        m.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0

    root = new_empty(P + "object", Matrix.Identity(4), size=0.1)

    # ---- body: shell with the lower-front alcove and the drip-tray recess; chest overhang keeps the panel at the front
    shell = box(P + "object.shell", (W, D, H), (0, 0, 0), steel, bevel=0.022, segments=6, parent=root)
    box(P + "object.top_deck", (W - 0.030, 0.110, 0.004), (0.045, 0.085, TOP + 0.001), steel_dark, bevel=0.002, parent=root)   # cup-warming deck
    box(P + "object.chest_seam", (W - 0.004, 0.0015, 0.002), (0, FRONT - 0.0005, ALCOVE_Z1 + 0.001), steel_dark, bevel=0.0, parent=root)
    cut_box(shell, (W - 0.040, 0.090 + 0.02, ALCOVE_Z1 - ALCOVE_Z0), (0, FRONT + 0.090 / 2 - 0.01, (ALCOVE_Z0 + ALCOVE_Z1) / 2))   # alcove
    cut_box(shell, (W - 0.016, TRAY_D + 0.02, TRAY_H + 0.004), (0, FRONT + TRAY_D / 2 - 0.01, BOT + (TRAY_H + 0.004) / 2))      # tray recess
    cut_box(shell, (0.125, 0.095, 0.230), (W / 2 - 0.075, BACK - 0.040, BOT + 0.060 + 0.115))                                  # tank slot
    box(P + "object.alcove_back", (W - 0.044, 0.004, ALCOVE_Z1 - ALCOVE_Z0 - 0.004), (0, ALCOVE_Y - 0.002, (ALCOVE_Z0 + ALCOVE_Z1) / 2), steel_dark, bevel=0.0, parent=root)
    # panel print strip (words under the controls) and the row of controls
    labelled_box(P + "object.panel_print", (0.280, 0.0006, 0.042), (0, FRONT - 0.0002, PANEL_Z - 0.010), steel, panel_print, parent=root, bevel=0.0)
    for sx in (-1, 1):                                                                           # rim around the cup-warming deck
        box(P + f"object.tray_rim_{'l' if sx < 0 else 'r'}", (0.004, 0.110, 0.008), (0.045 + sx * 0.070, 0.085, TOP + 0.004), steel_dark, bevel=0.001, parent=root)
    box(P + "object.tray_rim_back", (0.144, 0.004, 0.008), (0.045, 0.140, TOP + 0.004), steel_dark, bevel=0.001, parent=root)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cylinder(P + f"object.foot_{sx}_{sy}", 0.010, 0.010, (sx * (W / 2 - 0.055), sy * (D / 2 - 0.075), BOT - 0.005), rubber, parent=root, vertices=20)
    cylinder(P + "object.cord", 0.0045, 0.06, (-W / 2 + 0.05, BACK + 0.03, BOT + 0.03), rubber, axis="Y", parent=root, vertices=12)

    # ---- buttons (round chrome caps with a lit ring, slide joints): the panel row, then the scale's TARE key
    btns = {}

    def push_button(kid, x, y_face, z, r):
        piv = make_pivot(P + f"btn_{kid}.pivot.btn_{kid}_slide", (x, y_face, z), (0, 1, 0), f"btn_{kid}_slide", "slide", (0.0, BTN_TRAVEL), root)
        cap = cylinder(P + f"btn_{kid}.cap", r, 0.008, (x, y_face - 0.004, z), chrome, axis="Y", parent=piv, vertices=48, bevel=0.0012, label_mat=ring_mat)
        annulus(P + f"object.btn_{kid}_bezel", r + 0.003, r + 0.0005, 0.003, (x, y_face - 0.0005, z), steel_dark, axis="Y", parent=root)
        btns[kid] = cap

    for kid in tman["buttons"]:
        push_button(kid, PANEL_X[kid], FRONT, PANEL_Z, 0.0075 if kid == "power" else 0.0125)
    for kid, dz in (("filter_size", -0.024),):                                                   # single / double LEDs (dark; plan 3 Task 1)
        for dx in (-0.006, 0.006):
            cylinder(P + f"object.led_{kid}_{'s' if dx < 0 else 'd'}", 0.0015, 0.001, (PANEL_X[kid] + dx, FRONT - 0.0005, PANEL_Z + dz), led_dark, axis="Y", parent=root, vertices=12)
    # plan 3 Task 1: the POWER light (a dark LED above the POWER key) and the FILTER light (over DOUBLE) are lit by hidden caps, state
    # effects fx_led_power_on (while the power is on) and fx_led_filter_on (while the double wall filter is selected)
    cylinder(P + "object.led_power", 0.0015, 0.001, (PANEL_X["power"], FRONT - 0.0005, PANEL_Z + 0.014), led_dark, axis="Y", parent=root, vertices=12)
    for fid, x, z in (("fx_led_power_on", PANEL_X["power"], PANEL_Z + 0.014), ("fx_led_filter_on", PANEL_X["filter_size"] + 0.006, PANEL_Z - 0.024)):
        lit = cylinder(P + f"object.{fid}", 0.0017, 0.001, (x, FRONT - 0.0012, z), led, axis="Y", parent=root, vertices=12)
        lit.hide_render = lit.hide_viewport = True
    # CLEAN ME and the second legend's light are dark; a hidden lit cap in front of each turns it on (plan 2 Task 4: the clean / descale
    # lights are state effects, fx_led_clean_on / fx_led_descale_on)
    cylinder(P + "object.led_clean", 0.0015, 0.001, (0.0155, FRONT - 0.0005, PANEL_Z - 0.024), led_dark, axis="Y", parent=root, vertices=12)
    cylinder(P + "object.led_hotwater", 0.0015, 0.001, (0.0322, FRONT - 0.0005, PANEL_Z - 0.024), led_dark, axis="Y", parent=root, vertices=12)
    for fid, x in (("fx_led_clean_on", 0.0155), ("fx_led_descale_on", 0.0322)):
        lit = cylinder(P + f"object.{fid}", 0.0017, 0.001, (x, FRONT - 0.0012, PANEL_Z - 0.024), led_amber, axis="Y", parent=root, vertices=12)
        lit.hide_render = lit.hide_viewport = True
    # coffee_manual_coverage batch 4: the STEAM / HOT WATER light (dark LED right of the legend lights; lit by a hidden cap, fx_led_steam_on,
    # once the thermocoil is up to temperature)
    cylinder(P + "object.led_steam", 0.0015, 0.001, (0.0489, FRONT - 0.0005, PANEL_Z - 0.024), led_dark, axis="Y", parent=root, vertices=12)
    lit = cylinder(P + "object.fx_led_steam_on", 0.0017, 0.001, (0.0489, FRONT - 0.0012, PANEL_Z - 0.024), led, axis="Y", parent=root, vertices=12)
    lit.hide_render = lit.hide_viewport = True

    # ---- pressure gauge: bezel, face, needle on a hinge (effect)
    gx = PANEL_X["gauge"]
    annulus(P + "object.gauge_bezel", 0.031, 0.027, 0.008, (gx, FRONT - 0.004, PANEL_Z), chrome, axis="Y", parent=root)
    cylinder(P + "object.gauge_face", 0.027, 0.002, (gx, FRONT - 0.001, PANEL_Z), steel_dark, axis="Y", parent=root, vertices=64, label_mat=gauge_face)
    ng = make_pivot(P + "gauge_needle.pivot.gauge_needle_turn", (gx, FRONT - 0.003, PANEL_Z), (0, 1, 0), "gauge_needle_turn", "hinge", (0.0, 2.4), root)
    # rest = pointing to the lower-left end of the scale (150 deg in the face image)
    ang = math.radians(150.0)
    nd = Vector((math.cos(ang), 0.0, -math.sin(ang)))                          # image y-down -> device -Z
    needle = box(P + "gauge_needle.needle", (0.0016, 0.0012, 0.022), (gx + nd.x * 0.011, FRONT - 0.0035, PANEL_Z + nd.z * 0.011), red, bevel=0.0)
    needle.rotation_euler = (0.0, math.atan2(nd.x, nd.z), 0.0)                  # box's +Z axis along nd (rotation about Y), set in world
    set_parent_keep_world(needle, ng)
    cylinder(P + "gauge_needle.hub", 0.0025, 0.002, (gx, FRONT - 0.0035, PANEL_Z), plastic, axis="Y", parent=ng, vertices=16)

    # ---- grind amount dial (front), grind size dial (left face), steam dial (right face)
    gax = PANEL_X["grind_amount"]
    gp = make_pivot(P + "grind_amount.pivot.grind_amount_turn", (gax, FRONT, PANEL_Z), (0, 1, 0), "grind_amount_turn", "hinge", (-2.4, 2.4), root)
    ga = cylinder(P + "grind_amount.knob", 0.014, 0.012, (gax, FRONT - 0.006, PANEL_Z), plastic, axis="Y", parent=gp, vertices=48, bevel=0.002, label_mat=knob_face)
    annulus(P + "object.grind_amount_bezel", 0.0175, 0.0145, 0.003, (gax, FRONT - 0.0005, PANEL_Z), steel_dark, axis="Y", parent=root)
    gsz = (-W / 2, 0.0, 0.085)
    labelled_box(P + "object.grind_size_ring", (0.0006, 0.085, 0.085), (gsz[0] - 0.0002, gsz[1], gsz[2]), steel, ring_grind, parent=root, bevel=0.0, face="-X")
    gsp = make_pivot(P + "grind_size.pivot.grind_size_turn", gsz, (-1, 0, 0), "grind_size_turn", "hinge", (-2.1, 2.1), root)
    gsk = cylinder(P + "grind_size.knob", 0.016, 0.014, (gsz[0] - 0.007, gsz[1], gsz[2]), plastic, axis="X", parent=gsp, vertices=48, bevel=0.002)
    box(P + "grind_size.pointer", (0.003, 0.002, 0.012), (gsz[0] - 0.0145, gsz[1], gsz[2] + 0.009), chrome, bevel=0.0, parent=gsp)
    stp = (W / 2, -0.030, 0.110)
    labelled_box(P + "object.steam_ring", (0.0006, 0.090, 0.090), (stp[0] + 0.0002, stp[1], stp[2]), steel, ring_steam, parent=root, bevel=0.0, face="+X")
    sdp = make_pivot(P + "steam_dial.pivot.steam_dial_turn", stp, (1, 0, 0), "steam_dial_turn", "hinge", (-1.5, 1.5), root)
    sdk = cylinder(P + "steam_dial.knob", 0.017, 0.016, (stp[0] + 0.008, stp[1], stp[2]), plastic, axis="X", parent=sdp, vertices=48, bevel=0.0025)
    box(P + "steam_dial.pointer", (0.003, 0.002, 0.013), (stp[0] + 0.0165, stp[1], stp[2] + 0.010), chrome, bevel=0.0, parent=sdp)

    # ---- grinder: the hopper seat on the top-left (the hopper, its lid and the upper burr are props since plan 2 Task 4: a part stays on the
    # device, while "clean the grinder" / "empty the hopper" take them off), outlet chute and cradle fork at the front-left of the alcove
    hx, hy = -0.075, -0.040        # hopper on the front half of the top (2026-10-18: 0.020 -> -0.040, the open lid's knob was 0.98 arm from the left shoulder)
    SEAT_H = 0.012                 # the seat ring the hopper's collar twists into
    THROAT_R, THROAT_D = 0.040, 0.020
    cut_cylinder(shell, THROAT_R, 2 * THROAT_D, (hx, hy, TOP), vertices=48)                     # the grinder throat under the hopper (holds the upper burr)
    annulus(P + "object.hopper_base", 0.062, THROAT_R, SEAT_H, (hx, hy, TOP + SEAT_H / 2), plastic, parent=root, vertices=64)
    cylinder(P + "object.throat_floor", THROAT_R - 0.001, 0.002, (hx, hy, TOP - THROAT_D + 0.001), steel_dark, parent=root, vertices=48)   # the lower burr's plate
    hopper_seat = (hx, hy, TOP + SEAT_H)                                       # hopper prop origin (bottom of its collar) when seated
    burr_seat = (hx, hy, TOP - THROAT_D + 0.002)                               # upper burr prop origin on the throat floor (its top stays under the seated hopper)
    hopper_rim = (hx, hy, TOP + SEAT_H + HOPPER_H)                             # the seated hopper's rim: the lid's seat and the pour-in point
    cx, cz = -0.095, ALCOVE_Z1 - 0.060
    box(P + "object.grinder_outlet", (0.052, 0.040, 0.050), (cx, ALCOVE_Y - 0.020, ALCOVE_Z1 - 0.025), steel_dark, bevel=0.003, parent=root)
    cylinder(P + "object.grinder_chute", 0.010, 0.012, (cx, ALCOVE_Y - 0.030, ALCOVE_Z1 - 0.056), plastic, parent=root, vertices=20)
    for sx in (-1, 1):                                                                           # cradle fork prongs
        box(P + f"object.cradle_prong_{'l' if sx < 0 else 'r'}", (0.010, 0.060, 0.012), (cx + sx * 0.040, ALCOVE_Y - 0.030, cz - 0.040), plastic, bevel=0.002, parent=root)
    box(P + "object.cradle_bar", (0.090, 0.010, 0.012), (cx, ALCOVE_Y - 0.004, cz - 0.040), plastic, bevel=0.002, parent=root)
    cradle_origin = (cx, ALCOVE_Y - 0.030, cz - 0.040 + 0.006 - 0.014)         # portafilter origin: ring (z0 = 0.014) rests on the prongs
    fxg = cylinder(P + "object.fx_grind_grounds", 0.026, 0.008, (cx, ALCOVE_Y - 0.030, cradle_origin[2] + 0.014 + 0.010), grounds, parent=root, vertices=32)
    fxg.hide_render = fxg.hide_viewport = True

    # ---- group head, hot water outlet, drip tray with grid, brew streams
    gy = ALCOVE_Y - GROUP_LEN / 2
    cylinder(P + "object.group_head", GROUP_R, GROUP_LEN, (0.0, gy, GROUP_Z), chrome, axis="Y", parent=root, vertices=64, bevel=0.003)
    annulus(P + "object.group_collar", GROUP_R + 0.006, GROUP_R, 0.010, (0.0, ALCOVE_Y - 0.005, GROUP_Z), steel_dark, axis="Y", parent=root)
    cylinder(P + "object.hot_water_outlet", 0.005, 0.040, (0.075, ALCOVE_Y - 0.030, ALCOVE_Z1 - 0.020), chrome, parent=root, vertices=16)
    hw_top, hw_bot = ALCOVE_Z1 - 0.040, GRID_Z
    fxw = cylinder(P + "object.fx_hot_water", 0.0025, hw_top - hw_bot, (0.075, ALCOVE_Y - 0.030, (hw_top + hw_bot) / 2), water, parent=root, vertices=12)
    fxw.hide_render = fxw.hide_viewport = True
    fxsp = cylinder(P + "object.fx_hot_water_splash", 0.014, 0.0015, (0.075, ALCOVE_Y - 0.030, hw_bot + 0.001), water, parent=root, vertices=24)   # coffee_sim_realism
    fxsp.hide_render = fxsp.hide_viewport = True                                                                                          # Task 4: the stream lands in a splash
    hot_water_place = (0.075, ALCOVE_Y - 0.030, GRID_Z)
    group_locked = (0.0, gy, GROUP_Z - GROUP_R - 0.045 + 0.0)                 # portafilter origin when locked (basket top = group bottom)
    cup_place = (0.0, gy - 0.006, GRID_Z)
    crema = principled("cm_crema_stream", (0.55, 0.33, 0.14), rough=0.5, coat=0.2)                      # coffee_sim_realism Task 4: the first centimetre
    for sx in (-1, 1):                                                                               # of each stream is crema-coloured and the
        side = 'l' if sx < 0 else 'r'                                                                # stream tapers toward the cup
        length = group_locked[2] - cup_place[2] - 0.062
        st = _tapered(P + f"object.fx_brew_stream_{side}", 0.0022, 0.0014, length, (sx * 0.010, gy - 0.006, (group_locked[2] + cup_place[2] + 0.062) / 2), coffee, root)
        st.hide_render = st.hide_viewport = True
        tip = cylinder(P + f"object.fx_brew_crema_{side}", 0.0024, 0.010, (sx * 0.010, gy - 0.006, group_locked[2] - 0.062 - 0.005), crema, parent=root, vertices=10)
        tip.hide_render = tip.hide_viewport = True
    tp = make_pivot(P + "drip_tray.pivot.drip_tray_slide", (0.0, FRONT, BOT + TRAY_H / 2), (0, -1, 0), "drip_tray_slide", "slide", (0.0, 0.12), root)
    tray = box(P + "drip_tray.tray", (W - 0.020, TRAY_D, TRAY_H), (0.0, FRONT + TRAY_D / 2, BOT + TRAY_H / 2), plastic, bevel=0.004, parent=tp)
    cut_box(tray, (W - 0.036, TRAY_D - 0.016, TRAY_H), (0.0, FRONT + TRAY_D / 2, BOT + TRAY_H / 2 + 0.010))
    grid = box(P + "drip_tray.grid", (W - 0.030, TRAY_D - 0.010, 0.003), (0.0, FRONT + TRAY_D / 2, GRID_Z - 0.0015), chrome, bevel=0.0, parent=tp)
    for k in range(9):
        cut_box(grid, (W - 0.060, 0.005, 0.01), (0.0, FRONT + 0.014 + k * 0.014, GRID_Z - 0.0015))
    box(P + "drip_tray.lip", (0.080, 0.006, 0.014), (0.0, FRONT - 0.003, BOT + TRAY_H - 0.009), plastic, bevel=0.002, parent=tp)
    box(P + "drip_tray.float", (0.010, 0.004, 0.010), (0.120, FRONT + 0.012, GRID_Z + 0.002), red, bevel=0.0, parent=tp)
    fxf = box(P + "drip_tray.fx_tray_full", (0.010, 0.004, 0.012), (0.120, FRONT + 0.012, GRID_Z + 0.014), red, bevel=0.0, parent=tp)   # batch 4: the Empty Me! float risen
    fxf.hide_render = fxf.hide_viewport = True
    # plan 3 Task 1: the tray's water, one column scaled per frame (level effect) in the basin (the cut above: floor at BOT + 0.010, inner
    # x ± 0.137, y FRONT + 0.008 … + 0.132); full height 0.035 (the inner depth under the grid) ↔ the 500 mL ledger cap
    TRAY_FILL_H = 0.035
    fxtr = box(P + "drip_tray.fx_tray_fill", (W - 0.040, TRAY_D - 0.020, TRAY_FILL_H), (0.0, FRONT + TRAY_D / 2, BOT + 0.0105 + TRAY_FILL_H / 2), tray_water,
               bevel=0.0)
    bottom_origin(fxtr)                    # before parenting: the tray pivot's local Z is world −Y, so `location.z` under it is not world Z
    set_parent_keep_world(fxtr, tp)        # (job 374312: parented first, the column sat 17.5 mm high and showed over the grid)
    fxtr.hide_render = fxtr.hide_viewport = True

    # ---- scale: a station object on the counter plane at the right of the machine, with a 7-segment display face and a TARE key
    sx0, sy0, s_front = 0.285, 0.055, 0.055 - 0.075                       # pan centre 0.285: the TARE key at 0.33 stays within the right arm's reach
    box(P + "object.scale_body", (0.150, 0.150, 0.014), (sx0, sy0, BOT + 0.007), plastic, bevel=0.003, parent=root)
    cylinder(P + "object.scale_pan", 0.060, 0.004, (sx0, sy0, BOT + 0.016), steel_dark, parent=root, vertices=64)
    scale_disp = emissive_image_material("coffee_scale_display", str(tex / "display_scale_idle.png"))
    scale_face_c = (sx0 - 0.030, s_front - 0.0004, BOT + 0.007)
    labelled_box(P + "object.scale_face", (0.050, 0.0006, 0.011), scale_face_c, plastic, scale_disp, parent=root, bevel=0.0)
    for kid in tman.get("scale_buttons", []):
        push_button(kid, sx0 + 0.045, s_front, BOT + 0.007, 0.0055)
    scale_place = (sx0, sy0, BOT + 0.018)
    deck_place = (0.045, 0.085, TOP + 0.003)
    deck_end_right_front = (0.151, 0.060, TOP + 0.003)                     # coffee_manual_coverage batch 1: the deck plate's right end outside the rail (it overhangs
    deck_end_right_back = (0.151, 0.135, TOP + 0.003)                      # the shell toward the scale): the spare 1 CUP basket in front, the Razor behind
    top_shelf = (0.085, -0.075, TOP)                                       # plan 2 Task 4: the free machine top right of the hopper, in front of the deck (the cloth's home)
    deck_end_left = (-0.061, 0.085, TOP + 0.003)                           # the deck's left end outside the rail (the cleaning disc's home; deck_place stays free)
    top_strip = (0.085, 0.0075, TOP)                                       # batch 5: the strip between the cloth and the deck's front edge (the cleaning tool lies there)

    # ---- steam wand (hinge at the right-front corner, swings forward when negative) with a steam cone effect
    wp = (W / 2 + 0.012, FRONT + 0.035, 0.070)                               # ball joint just outside the right wall, near the front
    wand_piv = make_pivot(P + "steam_wand.pivot.steam_wand_swing", wp, (0, 0, 1), "steam_wand_swing", "hinge", (-1.0, 0.0), root)
    box(P + "object.wand_mount", (0.016, 0.030, 0.030), (W / 2 + 0.004, wp[1], wp[2]), steel_dark, bevel=0.003, parent=root)
    import bmesh  # noqa: E402
    bm_ball = bpy.data.meshes.new(P + "steam_wand.ball"); bmb = bmesh.new(); bmesh.ops.create_uvsphere(bmb, u_segments=20, v_segments=12, radius=0.013)
    bmb.to_mesh(bm_ball); bmb.free(); ball = bpy.data.objects.new(P + "steam_wand.ball", bm_ball); bpy.context.scene.collection.objects.link(ball)
    ball.data.materials.append(chrome); ball.location = wp
    for pg in bm_ball.polygons: pg.use_smooth = True
    set_parent_keep_world(ball, wand_piv)
    cylinder(P + "steam_wand.stub", 0.006, 0.024, (wp[0] + 0.016, wp[1], wp[2]), chrome, axis="X", parent=wand_piv, vertices=16)
    tilt = math.radians(22.0)
    L = 0.185
    tube_c = (wp[0] + 0.028 + math.sin(tilt) * L / 2, wp[1], wp[2] - math.cos(tilt) * L / 2)
    tube = cylinder(P + "steam_wand.tube", 0.0055, L, tube_c, chrome, parent=wand_piv, vertices=16)
    tube.rotation_euler = (0.0, tilt, 0.0)
    grip_c = (wp[0] + 0.028 + math.sin(tilt) * 0.050, wp[1], wp[2] - math.cos(tilt) * 0.050)
    sleeve = cylinder(P + "steam_wand.grip", 0.0085, 0.045, grip_c, rubber, parent=wand_piv, vertices=20)
    sleeve.rotation_euler = (0.0, tilt, 0.0)
    tip = (wp[0] + 0.028 + math.sin(tilt) * L, wp[1], wp[2] - math.cos(tilt) * L)
    fxtip = cylinder(P + "steam_wand.fx_wand_tip", 0.004, 0.012, (tip[0] + math.sin(tilt) * 0.006, tip[1], tip[2] - math.cos(tilt) * 0.006), chrome, parent=wand_piv, vertices=12)
    fxtip.hide_render = fxtip.hide_viewport = True                            # coffee_manual_coverage batch 5: the tip is a state effect, shown while screwed on
    steam_wisp = steam_material("cm_steam_wisp")                             # coffee_sim_realism Task 2 (2026-12-02): two crossed wisp quads rising
    for k, yaw in enumerate((0.0, math.pi / 2)):                               # from the tip replace the translucent cone (fx_steam_cone)
        w = quad(P + f"steam_wand.fx_steam_wisp_{k}", 0.09, 0.24, (tip[0] + math.sin(tilt) * 0.004, tip[1], tip[2] - math.cos(tilt) * 0.004), steam_wisp, yaw_rad=yaw, parent=wand_piv)
        w.hide_render = w.hide_viewport = True
    fxm = cylinder(P + "steam_wand.fx_wand_milk", 0.0068, 0.030, (tip[0] - math.sin(tilt) * 0.012, tip[1], tip[2] + math.cos(tilt) * 0.012), milk_film,
                   parent=wand_piv, vertices=16)                                # dried milk film on the last 3 cm of the tube (state effect, wiped off)
    fxm.rotation_euler = (0.0, tilt, 0.0)
    fxm.hide_render = fxm.hide_viewport = True

    # ---- water tank at the back (lifts out) with a lid handle
    tk = (W / 2 - 0.075, BACK - 0.040, BOT + 0.060 + 0.110)
    tkp = make_pivot(P + "water_tank.pivot.water_tank_lift", (tk[0], tk[1], BOT + 0.060), (0, 0, 1), "water_tank_lift", "slide", (0.0, 0.10), root)
    box(P + "water_tank.body", (0.118, 0.088, 0.220), tk, tank_plastic, bevel=0.006, parent=tkp)
    box(P + "water_tank.lid", (0.122, 0.046, 0.010), (tk[0], tk[1] - 0.023, tk[2] + 0.115), plastic, bevel=0.003, parent=tkp)    # front half; the back half is the filler
    handle = box(P + "water_tank.handle", (0.060, 0.012, 0.022), (tk[0], tk[1] - 0.023, tk[2] + 0.131), plastic, bevel=0.004, parent=tkp)
    fxt = box(P + "water_tank.fx_tank_fill", (0.108, 0.078, 0.180), (tk[0], tk[1], tk[2] - 0.110 + 0.004 + 0.090), water, bevel=0.0, parent=tkp)   # water level: one column scaled per frame
    bottom_origin(fxt)
    fxt.hide_render = fxt.hide_viewport = True
    tank_fill = (tk[0], tk[1] + 0.022, tk[2] + 0.112)
    tank_holder_seat = (tk[0], tk[1] - 0.012, tk[2] - 0.110 + 0.004)            # the filter holder's origin on the tank floor, front half (tank closed; batch 3)
    tank_filter_seat = (tk[0], tk[1] - 0.012, tk[2] - 0.110 + 0.004 + 0.004)    # the filter cartridge's origin inside the holder (its floor is 4 mm thick)

    # ---- measure
    bpy.context.view_layer.update()
    measured = {"device_id": "coffee_machine", "bodies": {}, "joints": {}, "named_geoms": {}, "keys": {}}
    lo_all, hi_all = [math.inf] * 3, [-math.inf] * 3
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_render:
            lo, hi = world_bbox(o)
            measured["bodies"][o.name] = {"bbox_min": lo, "bbox_max": hi, "parent": o.parent.name if o.parent else None}
            if o.name.startswith(P + "object.") and ".cord" not in o.name:
                lo_all = [min(x, y) for x, y in zip(lo_all, lo)]
                hi_all = [max(x, y) for x, y in zip(hi_all, hi)]
    measured["overall_bbox"] = {"min": lo_all, "max": hi_all, "size": [h - l for l, h in zip(lo_all, hi_all)]}
    pivots = [gp, gsp, sdp, ng, wand_piv, tp, tkp] + [btns[k].parent for k in btns]
    for piv in pivots:
        measured["joints"][piv["joint_name"]] = {"pivot_object": piv.name, "type": piv["joint_type"], "world_pivot": list(piv.matrix_world.translation),
                                                "world_axis": list(piv["joint_axis_world"]), "range": list(piv["joint_range"])}
    for kid, o in btns.items():
        measured["keys"][kid] = {"cap": o.name, "pivot_object": o.parent.name, "joint_name": o.parent["joint_name"], "face": face_bbox(o, "-Y"), "label": kid}
    # wand tip when swung out by -0.6 rad (where the jug goes)
    swing = -0.6
    rel = Vector(tip) - Vector(wp)
    tip_out = Vector(wp) + Matrix.Rotation(swing, 3, "Z") @ rel
    glo, ghi = world_bbox(sleeve)
    measured["fills"] = {"fx_tank_fill": 0.180, "fx_tray_fill": TRAY_FILL_H}                     # full heights of the scalable fill columns (the hopper's is the prop's)
    measured["fx"] = {o.name.rsplit(".", 1)[1]: o.name for o in bpy.data.objects if o.type == "MESH" and ".fx_" in o.name}   # hidden effect meshes by id
    tlo, thi = world_bbox(fxtr)                                       # the tray water column as built (tests/test_coffee_machine.py checks it sits in the basin
    taxis = fxtr.matrix_world.to_3x3().col[2]                         # under the grid, origin at its bottom, scaling along world +Z)
    measured["fill_geoms"] = {"fx_tray_fill": {"bbox_min": tlo, "bbox_max": thi, "origin": list(fxtr.matrix_world.translation),
                                               "scale_axis_world": [taxis.x, taxis.y, taxis.z]}}
    measured["named_geoms"] = {
        "cradle_rest": {"center": list(cradle_origin), "note": "portafilter origin resting in the cradle fork, handle toward -Y"},
        "group_locked": {"center": list(group_locked), "note": "portafilter origin locked under the group head, handle toward -Y"},
        "cup_place": {"center": list(cup_place)},
        "jug_place": {"center": [tip_out.x, tip_out.y, BOT], "wand_swing_rad": swing, "note": "jug origin on the counter under the swung-out wand tip"},
        "wand_tip_rest": {"center": list(tip)}, "wand_grip": {"center": [(glo[0] + ghi[0]) / 2, (glo[1] + ghi[1]) / 2, (glo[2] + ghi[2]) / 2]},
        "grind_amount_face": {"center": [gax, world_bbox(ga)[0][1], PANEL_Z], "normal": [0, -1, 0], "radius": 0.014},
        "grind_size_face": {"center": [world_bbox(gsk)[0][0], gsz[1], gsz[2]], "normal": [-1, 0, 0], "radius": 0.016},
        "steam_dial_face": {"center": [world_bbox(sdk)[1][0], stp[1], stp[2]], "normal": [1, 0, 0], "radius": 0.017},
        "tray_lip": {"center": [0.0, FRONT - 0.006, BOT + TRAY_H - 0.009], "normal": [0, -1, 0]},
        "tank_handle": {"center": [tk[0], tk[1] - 0.023, tk[2] + 0.142], "axis": [0, 0, 1]},
        "hopper_seat": {"center": list(hopper_seat), "twist_rad": HOPPER_TWIST_RAD, "note": "hopper prop origin seated on the grinder; it seats / unseats with a twist"},
        "burr_seat": {"center": list(burr_seat), "note": "upper burr prop origin in the grinder throat (reachable only with the hopper off)"},
        "tank_filter_seat": {"center": list(tank_filter_seat), "note": "filter cartridge origin inside the filter holder in the tank (tank closed)"},
        "tank_holder_seat": {"center": list(tank_holder_seat), "note": "filter holder origin on the tank floor (tank closed; batch 3)"},
        "top_shelf": {"center": list(top_shelf), "note": "prop origin on the machine top, front-right (free of the hopper and the deck)"},
        "deck_end_left": {"center": list(deck_end_left), "note": "prop origin on the cup-warming deck's left end, outside the rail"},
        "top_strip": {"center": list(top_strip), "note": "prop origin on the machine top between the cloth's spot and the deck (the cleaning tool; batch 5)"},
        "hot_water_place": {"center": list(hot_water_place), "note": "cup / glass origin on the grid under the hot-water outlet"},
        "scale_place": {"center": list(scale_place), "note": "prop origin on the scale pan"},
        "deck_place": {"center": list(deck_place), "note": "prop origin on the cup-warming deck"},
        "deck_end_right_front": {"center": list(deck_end_right_front), "note": "prop origin on the deck plate's right end outside the rail, front (the spare basket)"},
        "deck_end_right_back": {"center": list(deck_end_right_back), "note": "prop origin on the deck plate's right end outside the rail, back (the Razor)"},
        "hopper_fill": {"center": list(hopper_rim), "note": "the seated hopper's rim: where beans are poured in (lid off) and where the lid sits"},
        "tank_fill": {"center": list(tank_fill), "note": "the open back half of the tank top"},
        "scale_face": {"center": list(scale_face_c), "normal": [0, -1, 0]},
        "gauge": {"center": [gx, FRONT - 0.003, PANEL_Z], "needle_good_rad": 2.09},
        "alcove": {"y_face": ALCOVE_Y, "z0": ALCOVE_Z0, "z1": ALCOVE_Z1}, "grid_z": GRID_Z,
    }
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    n_mesh = sum(1 for o in bpy.data.objects if o.type == "MESH")
    print(f"[build_coffee_machine] {n_mesh} meshes, {len(measured['joints'])} joints, bbox size {[round(v, 3) for v in measured['overall_bbox']['size']]}; saved {a.out_blend}")


main()
