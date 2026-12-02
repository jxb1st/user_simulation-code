"""coffee_machine: the procedural Breville/Sage Barista Express-style espresso machine (blender/build_coffee_machine.py).

PIL-side pieces (Blender's Python has no PIL): the panel print strip (words under the controls), the pressure-gauge face, the
dial rings, and the YAML adapter generated from the measured JSON.

  python -m device_video.coffee_machine textures --out <dir>
  python -m device_video.coffee_machine yaml --measured <json> --out config/devices/coffee_machine.yaml
"""
import argparse
import json
import math
from pathlib import Path

FONT_REG = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-R.ttf"
FONT_MED = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-M.ttf"

# front-panel controls, left -> right, with their x position as a fraction of the panel width (0 = left edge) and the word printed below
PANEL_CONTROLS = [
    ("power", "POWER", 0.07, "button_small"), ("grind_amount", "GRIND AMOUNT", 0.20, "dial"), ("filter_size", "FILTER SIZE", 0.33, "button"),
    ("gauge", "PRESSURE", 0.50, "gauge"), ("program", "PROGRAM", 0.67, "button"), ("one_cup", "1 CUP", 0.80, "button"), ("two_cup", "2 CUP", 0.93, "button"),
]
BUTTON_IDS = ["power", "filter_size", "program", "one_cup", "two_cup"]
SCALE_BUTTON_IDS = ["tare"]                      # the scale's key (station object, 2026-10-18): built like the panel keys, on the scale's front face


def _text(draw, xy, text, font, fill, anchor="mm"):
    draw.text(xy, text, font=font, fill=fill, anchor=anchor)


def panel_print_image(size=(2400, 360)):
    """Words printed on the brushed panel under each control (white-on-transparent), plus the small LED legends."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_MED, int(H * 0.105)); f2 = ImageFont.truetype(FONT_REG, int(H * 0.085))
    for kid, label, fx, kind in PANEL_CONTROLS:
        words = label.split(" ")
        if len(words) == 2 and len(label) > 6:                      # GRIND AMOUNT / FILTER SIZE on two lines, 1 CUP / 2 CUP on one
            _text(d, (fx * W, H * 0.73), words[0], f, (250, 250, 250, 255)); _text(d, (fx * W, H * 0.85), words[1], f, (250, 250, 250, 255))
        else:
            _text(d, (fx * W, H * 0.78), label, f, (250, 250, 250, 255))
    _text(d, (0.30 * W, H * 0.96), "SINGLE", f2, (200, 200, 200, 255)); _text(d, (0.36 * W, H * 0.96), "DOUBLE", f2, (200, 200, 200, 255))
    _text(d, (0.17 * W, H * 0.60), "LESS", f2, (200, 200, 200, 255)); _text(d, (0.23 * W, H * 0.60), "MORE", f2, (200, 200, 200, 255))
    _text(d, (0.555 * W, H * 0.96), "CLEAN ME", f2, (200, 200, 200, 255)); _text(d, (0.615 * W, H * 0.96), "HOT WATER", f2, (200, 200, 200, 255))
    return im


def gauge_face_image(size=512):
    """White pressure-gauge face: grey scale arc, red low/high zones, green espresso range (the "good" zone), no needle."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = size / 2; r = size * 0.47
    d.ellipse([c - r, c - r, c + r, c + r], fill=(245, 245, 242, 255), outline=(60, 60, 60, 255), width=int(size * 0.012))
    box = [c - r * 0.8, c - r * 0.8, c + r * 0.8, c + r * 0.8]
    d.arc(box, 150, 390, fill=(90, 90, 90, 255), width=int(size * 0.025))            # scale arc (240 deg sweep)
    d.arc(box, 150, 215, fill=(210, 60, 50, 255), width=int(size * 0.045))           # low (under-extracted)
    d.arc(box, 240, 300, fill=(60, 170, 90, 255), width=int(size * 0.045))           # espresso range
    d.arc(box, 325, 390, fill=(210, 60, 50, 255), width=int(size * 0.045))           # high (over-extracted)
    for k in range(13):
        a = math.radians(150 + k * 20)
        r0, r1 = r * 0.68, r * 0.76
        d.line([(c + r0 * math.cos(a), c + r0 * math.sin(a)), (c + r1 * math.cos(a), c + r1 * math.sin(a))], fill=(50, 50, 50, 255), width=int(size * 0.012))
    f = ImageFont.truetype(FONT_MED, int(size * 0.075)); f2 = ImageFont.truetype(FONT_REG, int(size * 0.05))
    _text(d, (c, c + r * 0.35), "ESPRESSO", f2, (70, 70, 70, 255)); _text(d, (c, c + r * 0.48), "RANGE", f2, (70, 70, 70, 255))
    _text(d, (c, c - r * 0.35), "PRESSURE", f, (40, 40, 40, 255))
    return im


def dial_ring_image(kind, size=512):
    """Printed ring around a dial: grind size numbers 1-16, steam OFF/STEAM/HOT WATER, or grind amount LESS/MORE ticks."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = size / 2; f = ImageFont.truetype(FONT_REG, int(size * 0.07)); f2 = ImageFont.truetype(FONT_MED, int(size * 0.075))
    if kind == "grind_size":
        for k in range(16):
            a = math.radians(-120 + k * 240 / 15)
            r0, r1 = size * 0.36, size * 0.40
            d.line([(c + r0 * math.sin(a), c - r0 * math.cos(a)), (c + r1 * math.sin(a), c - r1 * math.cos(a))], fill=(230, 230, 230, 255), width=4)
            if k % 3 == 0 or k == 15:
                _text(d, (c + size * 0.455 * math.sin(a), c - size * 0.455 * math.cos(a)), str(k + 1), f, (235, 235, 235, 255))
        _text(d, (c, c + size * 0.46), "GRIND SIZE", f2, (235, 235, 235, 255))
    elif kind == "steam":
        for a_deg, label in ((-80, "OFF"), (0, "STEAM"), (80, "HOT WATER")):
            a = math.radians(a_deg)
            _text(d, (c + size * 0.44 * math.sin(a), c - size * 0.44 * math.cos(a)), label, f, (235, 235, 235, 255))
            d.line([(c + size * 0.33 * math.sin(a), c - size * 0.33 * math.cos(a)), (c + size * 0.37 * math.sin(a), c - size * 0.37 * math.cos(a))], fill=(230, 230, 230, 255), width=5)
    else:
        raise KeyError(kind)
    return im


def knob_face_image(size=256, pointer=True):
    """Dark knob cap with a white pointer line (so a turned dial reads on video)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if pointer:
        d.rounded_rectangle([size * 0.47, size * 0.08, size * 0.53, size * 0.42], radius=size * 0.03, fill=(240, 240, 240, 255))
    return im


def button_ring_image(size=256):
    """Lit white ring on a chrome button face."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse([size * 0.06, size * 0.06, size * 0.94, size * 0.94], outline=(255, 255, 255, 255), width=int(size * 0.07))
    return im


def write_textures(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    panel_print_image().save(out / "panel_print.png")
    gauge_face_image().save(out / "gauge_face.png")
    dial_ring_image("grind_size").save(out / "ring_grind_size.png")
    dial_ring_image("steam").save(out / "ring_steam.png")
    knob_face_image().save(out / "knob_face.png")
    button_ring_image().save(out / "button_ring.png")
    from device_video.display import seven_segment_image
    seven_segment_image("0.0", size=(600, 260), on=(90, 170, 255, 255)).save(out / "display_scale_idle.png")
    (out / "textures.json").write_text(json.dumps({"buttons": BUTTON_IDS, "scale_buttons": SCALE_BUTTON_IDS, "controls": PANEL_CONTROLS, "font": FONT_REG}, indent=1))
    print(f"[coffee_machine] panel print, gauge face, 2 dial rings, knob face, button ring, scale display -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="coffee_machine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("textures"); t.add_argument("--out", required=True)
    y = sub.add_parser("yaml"); y.add_argument("--measured", required=True); y.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "textures":
        write_textures(a.out)
    else:
        write_yaml(a.measured, a.out)


BUTTON_PHYSICS = {"spring_n_per_m": 800.0, "damping_n_s_per_m": 3.0, "mass_kg": 0.006,          # 2 mm chrome push buttons
                  "min_travel_m": 0.0014, "activation_m": 0.0012, "max_penetration_m": 0.0012,   # project assumptions (spec 13.1)
                  "negative_offset_m": [0.0, 0.0, 0.05]}       # negative control shifted UP: the buttons sit 36 mm apart in a row
BUTTON_LABELS = {k: lab for k, lab, _, _ in PANEL_CONTROLS}
BUTTON_LABELS["tare"] = "TARE"
SCALE_DISPLAY = {"material": "coffee_scale_display", "size": [600, 260], "color": [90, 170, 255], "idle": "0.0", "default": True}


def _r(v, n=5):
    return [round(float(x), n) for x in v] if isinstance(v, (list, tuple)) else round(float(v), n)


def write_yaml(measured_path, out_path):
    """config/devices/coffee_machine.yaml from the measured JSON written by build_coffee_machine.py (no hand-typed numbers)."""
    import yaml
    m = json.loads(Path(measured_path).read_text())
    P = "dev.coffee_machine."
    bodies, ng, J = m["bodies"], m["named_geoms"], m["joints"]
    def objs(prefix):
        return sorted(n for n in bodies if n.startswith(P + prefix))
    fx = m["fx"]                                                   # hidden effect meshes by id (not in `bodies`, which lists the rendered ones)
    def fx_objs(prefix):
        objects = sorted(name for fid, name in fx.items() if fid.startswith(prefix))
        if not objects:
            raise KeyError(f"no hidden effect mesh {prefix}* in the measured JSON; have {sorted(fx)}")
        return objects
    def hinge(name, joint, mech, **extra):
        j = J[joint]
        return {"blender_objects": objs(name + "."), "pivot_object": j["pivot_object"], "joint_name": joint, "joint_type": "hinge",
                "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_rad": _r(j["range"]),
                "mechanism_default": mech, **extra}
    def slide(name, joint, mech, **extra):
        j = J[joint]
        return {"blender_objects": objs(name + "."), "pivot_object": j["pivot_object"], "joint_name": joint, "joint_type": "slide",
                "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_m": _r(j["range"]),
                "mechanism_default": mech, **extra}
    parts = {"body": {"blender_objects": objs("object."), "joint": None}}
    for kid, k in m["keys"].items():
        j = J[k["joint_name"]]
        parts[f"btn_{kid}"] = {"blender_objects": [k["cap"]], "pivot_object": k["pivot_object"], "joint_name": k["joint_name"], "joint_type": "slide",
                               "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_m": _r(j["range"]),
                               "face_bbox": {"min": _r(k["face"]["min"]), "max": _r(k["face"]["max"])}, "face_normal_world": _r(k["face"]["normal"]),
                               "label": BUTTON_LABELS[kid], "physics": dict(BUTTON_PHYSICS), "mechanism_default": "contact_dynamics"}
    parts["body"]["display_pos_m"] = _r(ng["scale_face"]["center"])
    parts["grind_amount"] = hinge("grind_amount", "grind_amount_turn", "assisted_grasp")
    parts["grind_size"] = hinge("grind_size", "grind_size_turn", "assisted_grasp")
    parts["steam_dial"] = hinge("steam_dial", "steam_dial_turn", "assisted_grasp")
    parts["gauge_needle"] = hinge("gauge_needle", "gauge_needle_turn", "illustrative_effect",
                                  effect_profile={"to": _r(ng["gauge"]["needle_good_rad"]), "ramp_s": 2.0, "mechanism": "illustrative_effect"})
    parts["steam_wand"] = hinge("steam_wand", "steam_wand_swing", "assisted_grasp")
    parts["drip_tray"] = slide("drip_tray", "drip_tray_slide", "assisted_grasp")
    parts["water_tank"] = slide("water_tank", "water_tank_lift", "assisted_grasp")
    anchors = {}
    for kid, k in m["keys"].items():
        anchors[f"btn_{kid}_face"] = {"parent_part": "body", "position_m": _r(k["face"]["face_center"]), "normal_world": _r(k["face"]["normal"]),
                                      "approach_distance_m": 0.06, "grip_template": "index_point"}
    for a, g, grip in (("grind_amount_grip", "grind_amount_face", "pinch"), ("grind_size_grip", "grind_size_face", "pinch_side"),
                       ("steam_dial_grip", "steam_dial_face", "pinch_side")):
        anchors[a] = {"parent_part": "body", "position_m": _r(ng[g]["center"]), "normal_world": _r(ng[g]["normal"]), "approach_distance_m": 0.06,
                      "grip_template": grip}
    anchors["wand_grip"] = {"parent_part": "steam_wand", "position_m": _r(ng["wand_grip"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                            "approach_distance_m": 0.06, "grip_template": "pinch"}
    anchors["wand_tip_seat"] = {"parent_part": "steam_wand", "position_m": _r(ng["wand_tip_rest"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                                "approach_distance_m": 0.06, "grip_template": "pinch", "note": "the wand's tip: the cleaning tool works here (batch 5)"}
    anchors["gauge_face"] = {"parent_part": "body", "position_m": _r(ng["gauge"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                             "note": "the pressure gauge's face: a camera subject (backflush), not a hand target"}       # plan 3 Task 1
    anchors["tray_lip"] = {"parent_part": "drip_tray", "position_m": _r(ng["tray_lip"]["center"]), "approach_dir_world": _r(ng["tray_lip"]["normal"]),
                           "approach_distance_m": 0.08, "grip_template": "bar_hook"}
    anchors["tank_handle"] = {"parent_part": "water_tank", "position_m": _r(ng["tank_handle"]["center"]), "approach_dir_world": [0.0, 0.0, 1.0],
                              "handle_axis_world": _r(ng["tank_handle"]["axis"]), "approach_distance_m": 0.08, "grip_template": "knob_grip"}
    bb = m["overall_bbox"]
    for a in ("cradle_rest", "group_locked", "cup_place", "hot_water_place", "scale_place", "deck_place", "hopper_fill", "tank_fill", "burr_seat", "top_shelf", "deck_end_left",
              "deck_end_right_front", "deck_end_right_back", "top_strip"):
        anchors[a] = {"parent_part": "body", "position_m": _r(ng[a]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    # plan 2 Task 4: the hopper, its lid and the upper burr are props seated on the device. The hopper's home is its seat (it seats and
    # unseats with a twist of ± twist_rad, as the portafilter locks); hopper_fill (the pour-in point) is the seated hopper's rim, a place
    # on the hopper. tank_filter_seat is on the tank floor: as a hand anchor it follows the tank (parent_part water_tank), but the old
    # cartridge's home (scene.prop_home_pose) is placed once at the tank-closed pose and does not follow the tank; the cartridge is
    # picked from above only while the tank is slid out (CoffeeMachineLogic.check_move).
    anchors["hopper_seat"] = {"parent_part": "body", "position_m": _r(ng["hopper_seat"]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0],
                              "twist_rad": _r(ng["hopper_seat"]["twist_rad"])}
    anchors["hopper_fill"]["on_object"] = "hopper"
    anchors["tank_filter_seat"] = {"parent_part": "water_tank", "position_m": _r(ng["tank_filter_seat"]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    anchors["tank_holder_seat"] = {"parent_part": "water_tank", "position_m": _r(ng["tank_holder_seat"]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    anchors["tank_filter_seat"]["on_object"] = "filter_holder"             # batch 3: the cartridge seat is a place in the holder (the holder is its substrate, not an occupant)
    jp = ng["jug_place"]["center"]
    anchors["jug_place"] = {"parent_part": "body", "position_m": _r([jp[0], jp[1], bb["min"][2]]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0],
                            "note": f"under the wand tip swung to {ng['jug_place']['wand_swing_rad']} rad"}
    doc = {
        "device_id": "coffee_machine",
        "source_asset": "procedural (blender/build_coffee_machine.py): generic Breville/Sage Barista Express-style espresso machine with grinder, laid out after the user's reference video; no manufacturer accuracy claimed",
        "scene_blend": str(Path(measured_path).with_name("coffee_machine.blend")), "measured_json": str(Path(measured_path)),
        "generated_by": "python -m device_video.coffee_machine yaml (do not edit numbers by hand)",
        "units": "meters", "frame": {"front": "-Y", "up": "+Z", "steam_side": "+X"},
        "bbox": {"min": _r(bb["min"]), "max": _r(bb["max"])}, "placement": {"bottom_offset_m": _r(-bb["min"][2])},
        "parts": parts, "anchors": anchors,
        "displays": {"scale": dict(SCALE_DISPLAY)},
        "fills": {k: float(v) for k, v in m.get("fills", {}).items()},
        "illustrative_effects": {"fx_grind": {"blender_objects": fx_objs("fx_grind"), "note": "grounds appear in the cradle basket while grinding"},
                                 "fx_brew": {"blender_objects": fx_objs("fx_brew"), "note": "two espresso streams from the spouts; the gauge needle rises (effect_profile)"},
                                 "fx_steam": {"blender_objects": fx_objs("fx_steam"), "note": "steam cone at the wand tip"},
                                 "fx_hot_water": {"blender_objects": fx_objs("fx_hot_water"), "note": "water stream from the hot-water outlet"},
                                 "fx_tank_fill": {"blender_objects": fx_objs("fx_tank_fill"), "note": "water level in the tank, one column scaled per frame (level effect)"},
                                 "fx_wand_milk": {"blender_objects": fx_objs("fx_wand_milk"), "note": "dried milk film on the wand tip after steaming (state effect; wiping clears it)"},
                                 "fx_led_clean_on": {"blender_objects": fx_objs("fx_led_clean_on"), "note": "the CLEAN ME light lit (state effect)"},
                                 "fx_led_descale_on": {"blender_objects": fx_objs("fx_led_descale_on"), "note": "the descale light lit (state effect)"},
                                 "fx_led_power_on": {"blender_objects": fx_objs("fx_led_power_on"), "note": "the POWER light lit while the machine is on (state effect)"},
                                 "fx_led_filter_on": {"blender_objects": fx_objs("fx_led_filter_on"), "note": "the FILTER SIZE light lit while the double wall filter is selected (state effect)"},
                                 "fx_led_steam_on": {"blender_objects": fx_objs("fx_led_steam_on"), "note": "the STEAM / HOT WATER light lit once the steam or hot water is up to temperature (state effect; batch 4)"},
                                 "fx_tray_full": {"blender_objects": fx_objs("fx_tray_full"), "note": "the Empty Me! float risen while the drip tray holds 150 mL or more (state effect; batch 4)"},
                                 "fx_wand_tip": {"blender_objects": fx_objs("fx_wand_tip"), "note": "the steam wand's tip, shown while screwed on (state effect; batch 5)"},
                                 "fx_tray_fill": {"blender_objects": fx_objs("fx_tray_fill"), "note": "water level in the drip tray's basin, one column scaled per frame (level effect; slides with the tray)"},
                                 "display": {"note": "button rings (material coffee_machine_display) brighten; the scale display (coffee_scale_display) shows grams"}},
        "catalog": {"open_pose": {"steam_wand": -0.6, "drip_tray": 0.05}, "view_dir": [0.9, -1.2, 0.55], "parts_view_dir": [0.35, -1.0, 0.3], "marker_r": 2.2,
                    "views": [{"id": "front", "view_dir": [0.05, -1.0, 0.15], "caption": "front: grinder outlet and cradle, panel, group head, drip tray"},
                              {"id": "left", "view_dir": [-1.2, -0.8, 0.4], "caption": "left side: grind size dial, hopper seat"},
                              {"id": "right", "view_dir": [1.2, -0.8, 0.35], "open": True, "caption": "right side: steam dial, wand swung out"},
                              {"id": "scale", "view_dir": [0.6, -1.0, 0.7], "size": [900, 675], "pad": 1.1, "caption": "scale: pan, display, TARE key",
                               "include": [P + "object.scale_", P + "btn_tare"]},
                              {"id": "panel", "view_dir": [0.0, -1.0, 0.05], "size": [1200, 450], "pad": 1.03, "caption": "panel: POWER, GRIND AMOUNT, FILTER SIZE, gauge, PROGRAM, 1 CUP, 2 CUP",
                               "include": [P + "btn_", P + "object.panel_print", P + "object.gauge", P + "gauge_needle", P + "grind_amount", P + "object.grind_amount_bezel", P + "object.led"]}]},
    }
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    header = ("# coffee_machine device adapter - GENERATED from the measured JSON by `python -m device_video.coffee_machine yaml`.\n"
              "# Device frame: metres, origin at the shell bbox centre, +Z up, front faces -Y, steam side +X. Buttons: 2 mm chrome push buttons\n"
              "# (slide +Y, face normal -Y); dials: hinges; steam wand: hinge about +Z (negative = swung out); drip tray / water tank: slides.\n")
    out.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=140))
    print(f"[coffee_machine] wrote {out}: {len(parts)} parts, {len(anchors)} anchors")


if __name__ == "__main__":
    main()
