"""The Linea Classic S station (allen_espresso_room, 2026-12-03): the textures of blender/build_linea_classic.py and the generated
device adapter config/devices/linea_classic.yaml. A La Marzocco Linea Classic S 1-group EE (semi-automatic, plumbed in) with a
separate on-demand grinder, laid out after the official manual, the quick start guide and the product page; no manufacturer
accuracy claimed.

    python -m device_video.linea_classic textures --out <dir>
    python -m device_video.linea_classic yaml --measured <measured.json> --out config/devices/linea_classic.yaml
"""
import argparse
import json
import math
from pathlib import Path

from device_video.coffee_machine import BUTTON_PHYSICS, FONT_MED, FONT_REG, _r, _text, button_ring_image, knob_face_image

# the keys: id, printed label, cap radius (m). HOT WATER and BREW on the upper front band, T1 / T2 / T3 on the electronics box under
# the front left (the EE's programming keypad: T1 back, T2 forward, T3 enter)
BUTTONS = [("hot_water", "HOT WATER", 0.011), ("brew", "BREW", 0.012), ("t1", "T1", 0.005), ("t2", "T2", 0.005), ("t3", "T3", 0.005)]
BUTTON_IDS = [b[0] for b in BUTTONS]
BUTTON_LABELS = {k: lab for k, lab, _ in BUTTONS}
BUTTON_RADIUS = {k: r for k, _, r in BUTTONS}
# the upper band's print (fractions of the strip's width, left to right): the words under each control
BAND_PRINT = [(0.078, "HOT WATER"), (0.267, "BOILER · PUMP"), (0.5, "BREW"), (0.733, "COFFEE °C"), (0.944, "STEAM")]
DISPLAY = {"material": "linea_display", "size": [600, 260], "color": [255, 110, 40], "idle": "93.5", "default": True}   # the red-amber 7-segment readout
GAUGE_GOOD_RAD = 2.09          # the pump needle during a shot (9 bar on the inner scale): the same sweep as the Breville's effect profile
GAUGE_BOILER_RAD = 1.0         # the boiler needle once heated (1.3 bar on the outer scale), a state effect


def band_print_image(size=(2400, 160)):
    """Words printed under the upper band's controls (white on transparent)."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_MED, int(H * 0.30))
    for fx, label in BAND_PRINT:
        _text(d, (fx * W, H * 0.5), label, f, (250, 250, 250, 255))
    return im


def keypad_print_image(size=(700, 100)):
    """T1 / T2 / T3 over the keypad's keys, with their menu roles."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_MED, int(H * 0.42)); f2 = ImageFont.truetype(FONT_REG, int(H * 0.26))
    for fx, label, role in ((0.17, "T1", "back"), (0.5, "T2", "fwd"), (0.83, "T3", "enter")):
        _text(d, (fx * W, H * 0.32), label, f, (250, 250, 250, 255)); _text(d, (fx * W, H * 0.76), role, f2, (200, 200, 200, 255))
    return im


def gauge_face_image(size=512):
    """White two-scale gauge face: the outer arc the steam boiler (0–3 bar, green 1–1.5), the inner arc the pump (0–16 bar, green 8–10)."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = size / 2; r = size * 0.47
    d.ellipse([c - r, c - r, c + r, c + r], fill=(245, 245, 242, 255), outline=(60, 60, 60, 255), width=int(size * 0.012))
    outer = [c - r * 0.82, c - r * 0.82, c + r * 0.82, c + r * 0.82]
    inner = [c - r * 0.52, c - r * 0.52, c + r * 0.52, c + r * 0.52]
    d.arc(outer, 150, 390, fill=(90, 90, 90, 255), width=int(size * 0.022))
    d.arc(outer, 230, 270, fill=(60, 170, 90, 255), width=int(size * 0.04))          # boiler 1–1.5 bar
    d.arc(inner, 150, 390, fill=(90, 90, 90, 255), width=int(size * 0.02))
    d.arc(inner, 270, 300, fill=(60, 170, 90, 255), width=int(size * 0.035))         # pump 8–10 bar
    for k in range(13):
        a = math.radians(150 + k * 20)
        for r0, r1 in ((r * 0.74, r * 0.80), (r * 0.46, r * 0.50)):
            d.line([(c + r0 * math.cos(a), c + r0 * math.sin(a)), (c + r1 * math.cos(a), c + r1 * math.sin(a))], fill=(50, 50, 50, 255), width=int(size * 0.01))
    f = ImageFont.truetype(FONT_MED, int(size * 0.06)); f2 = ImageFont.truetype(FONT_REG, int(size * 0.045))
    for k, label in ((0, "0"), (4, "1"), (8, "2"), (12, "3")):
        a = math.radians(150 + k * 20)
        _text(d, (c + r * 0.90 * math.cos(a), c + r * 0.90 * math.sin(a)), label, f2, (60, 60, 60, 255))
    for k, label in ((0, "0"), (6, "8"), (12, "16")):
        a = math.radians(150 + k * 20)
        _text(d, (c + r * 0.38 * math.cos(a), c + r * 0.38 * math.sin(a)), label, f2, (60, 60, 60, 255))
    _text(d, (c, c + r * 0.62), "bar", f2, (70, 70, 70, 255))
    _text(d, (c, c - r * 0.18), "BOILER", f, (40, 40, 40, 255)); _text(d, (c, c + r * 0.12), "PUMP", f2, (40, 40, 40, 255))
    return im


def ring_image(kind, size=512):
    """Marks around a front-facing knob: the steam valve (CLOSED … OPEN over a half turn) or the main switch (0 / 1)."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    c = size / 2; f = ImageFont.truetype(FONT_REG, int(size * 0.075))
    if kind == "steam":
        marks = ((0, "CLOSED"), (-90, "OPEN"))        # the pointer rests at the top (closed) and turns counter-clockwise to open
    elif kind == "main":
        marks = ((-35, "1"), (35, "0"))               # the pointer rests on "1"; "0" is a clockwise turn of 70°
    else:
        raise KeyError(kind)
    for a_deg, label in marks:
        a = math.radians(a_deg)
        _text(d, (c + size * 0.42 * math.sin(a), c - size * 0.42 * math.cos(a)), label, f, (235, 235, 235, 255))
        d.line([(c + size * 0.30 * math.sin(a), c - size * 0.30 * math.cos(a)), (c + size * 0.35 * math.sin(a), c - size * 0.35 * math.cos(a))], fill=(230, 230, 230, 255), width=5)
    return im


def write_textures(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    band_print_image().save(out / "band_print.png")
    keypad_print_image().save(out / "keypad_print.png")
    gauge_face_image().save(out / "gauge_face.png")
    ring_image("steam").save(out / "ring_steam.png")
    ring_image("main").save(out / "ring_main.png")
    knob_face_image().save(out / "knob_face.png")
    knob_face_image(pointer=False).save(out / "knob_plain.png")
    button_ring_image().save(out / "button_ring.png")
    from device_video.display import seven_segment_image
    seven_segment_image(DISPLAY["idle"], size=tuple(DISPLAY["size"]), on=(*DISPLAY["color"], 255)).save(out / "display_idle.png")
    (out / "textures.json").write_text(json.dumps({"buttons": BUTTON_IDS, "labels": BUTTON_LABELS, "radius": BUTTON_RADIUS, "font": FONT_REG}, indent=1))
    print(f"[linea_classic] band print, keypad print, gauge face, 2 rings, knob face, button ring, display -> {out}")


def write_yaml(measured_path, out_path):
    """config/devices/linea_classic.yaml from the measured JSON written by build_linea_classic.py (no hand-typed numbers)."""
    import yaml
    m = json.loads(Path(measured_path).read_text())
    P = "dev.linea_classic."
    bodies, ng, J = m["bodies"], m["named_geoms"], m["joints"]

    def objs(prefix):
        return sorted(n for n in bodies if n.startswith(P + prefix))
    fx = m["fx"]

    def fx_objs(prefix):
        objects = sorted(name for fid, name in fx.items() if fid.startswith(prefix))
        if not objects:
            raise KeyError(f"no hidden effect mesh {prefix}* in the measured JSON; have {sorted(fx)}")
        return objects

    def joint(name, jname, jtype, mech, **extra):
        j = J[jname]
        rng = {"joint_range_rad": _r(j["range"])} if jtype == "hinge" else {"joint_range_m": _r(j["range"])}
        return {"blender_objects": objs(name + "."), "pivot_object": j["pivot_object"], "joint_name": jname, "joint_type": jtype,
                "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), **rng, "mechanism_default": mech, **extra}

    parts = {"body": {"blender_objects": objs("object."), "joint": None, "display_pos_m": _r(ng["display_face"]["center"])}}
    for kid, k in m["keys"].items():
        j = J[k["joint_name"]]
        parts[f"btn_{kid}"] = {"blender_objects": [k["cap"]], "pivot_object": k["pivot_object"], "joint_name": k["joint_name"], "joint_type": "slide",
                               "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_m": _r(j["range"]),
                               "face_bbox": {"min": _r(k["face"]["min"]), "max": _r(k["face"]["max"])}, "face_normal_world": _r(k["face"]["normal"]),
                               "label": BUTTON_LABELS[kid], "physics": dict(BUTTON_PHYSICS), "mechanism_default": "contact_dynamics"}
    parts["steam_knob"] = joint("steam_knob", "steam_knob_turn", "hinge", "assisted_grasp")
    parts["main_switch"] = joint("main_switch", "main_switch_turn", "hinge", "assisted_grasp")
    parts["grind_size"] = joint("grind_size", "grind_size_turn", "hinge", "assisted_grasp")
    parts["gauge_needle"] = joint("gauge_needle", "gauge_needle_turn", "hinge", "illustrative_effect",
                                  effect_profile={"to": _r(ng["gauge"]["needle_good_rad"]), "ramp_s": 2.0, "mechanism": "illustrative_effect"})
    parts["steam_wand"] = joint("steam_wand", "steam_wand_swing", "hinge", "assisted_grasp")
    parts["drip_tray"] = joint("drip_tray", "drip_tray_slide", "slide", "assisted_grasp")
    parts["drain_grill"] = joint("drain_grill", "drain_grill_lift", "slide", "assisted_grasp")
    anchors = {}
    for kid, k in m["keys"].items():
        anchors[f"btn_{kid}_face"] = {"parent_part": "body", "position_m": _r(k["face"]["face_center"]), "normal_world": _r(k["face"]["normal"]),
                                      "approach_distance_m": 0.06, "grip_template": "index_point"}
    for a, g, grip, part in (("steam_knob_grip", "steam_knob_face", "pinch", "steam_knob"), ("main_switch_grip", "main_switch_face", "pinch", "main_switch"),
                             ("grind_size_grip", "grind_size_face", "pinch_side", "grind_size")):
        anchors[a] = {"parent_part": part, "position_m": _r(ng[g]["center"]), "normal_world": _r(ng[g]["normal"]), "approach_distance_m": 0.06,
                      "grip_template": grip}        # on the part: the collar's tab moves with the joint, so a reach after a turn finds it (bake 560713)
    anchors["wand_grip"] = {"parent_part": "steam_wand", "position_m": _r(ng["wand_grip"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                            "approach_distance_m": 0.06, "grip_template": "pinch"}
    anchors["wand_tip_seat"] = {"parent_part": "steam_wand", "position_m": _r(ng["wand_tip_rest"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                                "approach_distance_m": 0.06, "grip_template": "pinch", "note": "the wand's tip: the cleaning tool works here"}
    anchors["gauge_face"] = {"parent_part": "body", "position_m": _r(ng["gauge"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                             "note": "the two-scale pressure gauge's face: a camera subject, not a hand target"}
    anchors["display_face"] = {"parent_part": "body", "position_m": _r(ng["display_face"]["center"]), "normal_world": [0.0, -1.0, 0.0],
                               "note": "the digital display: a camera subject (the temperature, OFF, the menu), not a hand target"}
    anchors["tray_lip"] = {"parent_part": "drip_tray", "position_m": _r(ng["tray_lip"]["center"]), "approach_dir_world": _r(ng["tray_lip"]["normal"]),
                           "approach_distance_m": 0.08, "grip_template": "bar_hook"}
    anchors["grill_handle"] = {"parent_part": "drain_grill", "position_m": _r(ng["grill_handle"]["center"]), "approach_dir_world": [0.0, 0.0, 1.0],
                               "handle_axis_world": [0.0, 0.0, 1.0], "approach_distance_m": 0.08, "grip_template": "knob_grip"}   # a vertical knob, like the tank handle
    bb = m["overall_bbox"]
    for a in ("cradle_rest", "group_locked", "cup_place", "hot_water_place", "deck_place", "hopper_fill", "burr_seat", "top_shelf", "deck_end_left",
              "top_strip", "drain_well"):
        anchors[a] = {"parent_part": "body", "position_m": _r(ng[a]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    anchors["hopper_seat"] = {"parent_part": "body", "position_m": _r(ng["hopper_seat"]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0],
                              "twist_rad": _r(ng["hopper_seat"]["twist_rad"])}
    anchors["hopper_fill"]["on_object"] = "hopper"
    jp = ng["jug_place"]["center"]
    anchors["jug_place"] = {"parent_part": "body", "position_m": _r([jp[0], jp[1], bb["min"][2]]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0],
                            "note": f"under the wand tip swung to {ng['jug_place']['wand_swing_rad']} rad"}
    doc = {
        "device_id": "linea_classic",
        "source_asset": "procedural (blender/build_linea_classic.py): a La Marzocco Linea Classic S 1-group EE-style espresso machine (plumbed in, no grinder, "
                        "brew switch, hot water key, half-turn steam knob, main switch, T1/T2/T3 keypad, 7-segment display, two-scale gauge) with a separate "
                        "on-demand grinder, laid out after the official manual and product page; no manufacturer accuracy claimed (allen_espresso_room, 2026-12-03)",
        "scene_blend": str(Path(measured_path).with_name("linea_classic.blend")), "measured_json": str(Path(measured_path)),
        "generated_by": "python -m device_video.linea_classic yaml (do not edit numbers by hand)",
        "units": "meters", "frame": {"front": "-Y", "up": "+Z", "steam_side": "+X"},
        "bbox": {"min": _r(bb["min"]), "max": _r(bb["max"])}, "placement": {"bottom_offset_m": _r(-bb["min"][2])},
        "parts": parts, "anchors": anchors,
        "displays": {"display": dict(DISPLAY)},
        "fills": {k: float(v) for k, v in m.get("fills", {}).items()},
        "illustrative_effects": {"fx_grind": {"blender_objects": fx_objs("fx_grind"), "note": "grounds appear in the basket under the grinder's chute while grinding"},
                                 "fx_brew": {"blender_objects": fx_objs("fx_brew"), "note": "two espresso streams from the spouts; the pump needle rises (effect_profile)"},
                                 "fx_steam": {"blender_objects": fx_objs("fx_steam"), "note": "steam wisps at the wand tip"},
                                 "fx_hot_water": {"blender_objects": fx_objs("fx_hot_water"), "note": "water stream from the hot water wand"},
                                 "fx_wand_milk": {"blender_objects": fx_objs("fx_wand_milk"), "note": "dried milk film on the wand tip after steaming (state effect; wiping clears it)"},
                                 "fx_wand_tip": {"blender_objects": fx_objs("fx_wand_tip"), "note": "the steam wand's tip, shown while screwed on (state effect)"},
                                 "fx_led_brew_on": {"blender_objects": fx_objs("fx_led_brew_on"), "note": "the BREW switch's light, lit once the machine is heated (state effect)"},
                                 "fx_gauge_boiler_up": {"blender_objects": fx_objs("fx_gauge_boiler_up"), "note": "the boiler needle at 1.3 bar while heated (state effect)"},
                                 "fx_tray_fill": {"blender_objects": fx_objs("fx_tray_fill"), "note": "water level in the drip tray's basin, one column scaled per frame (level effect)"},
                                 "display": {"note": "button rings (material linea_classic_display) brighten; the display (linea_display) shows the temperature or the menu"}},
        "catalog": {"open_pose": {"steam_wand": -0.6, "drip_tray": 0.05}, "view_dir": [0.9, -1.2, 0.55], "parts_view_dir": [0.35, -1.0, 0.3], "marker_r": 2.2,
                    "views": [{"id": "front", "view_dir": [0.05, -1.0, 0.15], "caption": "front: hot water wand, group head, drip tray and grill, the upper band, the grinder"},
                              {"id": "left", "view_dir": [-1.2, -0.8, 0.4], "caption": "left side: hot water key, gauge, main switch, keypad"},
                              {"id": "right", "view_dir": [1.2, -0.8, 0.35], "open": True, "caption": "right side: steam knob, wand swung out, the grinder's fork"},
                              {"id": "panel", "view_dir": [0.0, -1.0, 0.05], "size": [1200, 450], "pad": 1.03, "caption": "upper band: HOT WATER, gauge, BREW, display, steam knob",
                               "include": [P + "btn_hot_water", P + "btn_brew", P + "object.band_print", P + "object.gauge", P + "gauge_needle", P + "object.display",
                                           P + "steam_knob", P + "object.steam_ring", P + "object.led"]}]},
    }
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    header = ("# linea_classic device adapter - GENERATED from the measured JSON by `python -m device_video.linea_classic yaml`.\n"
              "# Device frame: metres, origin at the shell bbox centre, +Z up, front faces -Y, steam side +X. Keys: 2 mm chrome push buttons (slide +Y,\n"
              "# face normal -Y); steam knob / main switch / grind collar: hinges; steam wand: hinge about +Z (negative = swung out); drip tray: slide -Y;\n"
              "# drain grill: slide +Z (lifted off). The grinder stands right of the machine as part of the station (its hopper, lid and burr are props).\n")
    out.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=140))
    print(f"[linea_classic] wrote {out}: {len(parts)} parts, {len(anchors)} anchors")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="linea_classic")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("textures"); t.add_argument("--out", required=True)
    y = sub.add_parser("yaml"); y.add_argument("--measured", required=True); y.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "textures":
        write_textures(a.out)
    else:
        write_yaml(a.measured, a.out)


if __name__ == "__main__":
    main()
