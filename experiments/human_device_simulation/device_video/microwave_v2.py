"""microwave_v2: the procedural Samsung-style convection microwave (blender/build_microwave.py).

This module holds the parts that need PIL (Blender's Python has none): the key layout shared with the builder, the label /
icon textures for the membrane keys, the 7-segment display texture, and the YAML adapter generated from the measured JSON.

  python -m device_video.microwave_v2 textures --out <dir>          # PNG textures consumed by build_microwave.py
  python -m device_video.microwave_v2 yaml --measured <json> --out config/devices/microwave_v2.yaml
"""
import argparse
import json
import math
from pathlib import Path

FONT_REG = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-R.ttf"
FONT_BOLD = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-M.ttf"

# 3 columns x 6 rows of membrane preset keys (row-major, top row first): (key id, label, icon)
KEY_GRID = [
    ("auto_cook", "Auto Cook", "pot"), ("healthy_cook", "Healthy Cook", "leaf"), ("kids_menu", "Kids Menu", "smile"),
    ("dough_proof", "Dough Proof", "bread"), ("keep_warm", "Keep Warm", "steam"), ("veggie", "Veggie", "carrot"),
    ("power_defrost", "Power Defrost", "snow"), ("popcorn", "Popcorn", "popcorn"), ("beverage", "Beverage", "cup"),
    ("convection", "Convection", "fan"), ("grill", "Grill", "grill"), ("microwave", "Microwave", "waves"),
    ("mw_grill", "MW + Grill", "waves_grill"), ("mw_conv", "MW + Conv", "waves_fan"), ("clock", "Clock", "clock"),
    ("power_level", "Power Level", "bars"), ("kitchen_timer", "Kitchen Timer", "timer"), ("preheat", "Preheat", "thermo"),
]
# keys around the dial: (id, label, icon)
BOTTOM_KEYS = [("stop_eco", "Stop / Eco", "stop"), ("start_30s", "+30s / Start", "play")]
DIAL_LABEL = "Select"


# ---------------------------------------------------------------- icons (simple line glyphs, white on transparent)

def _icon(draw, kind, cx, cy, r, col, w):
    """Draw a simple glyph centred on (cx, cy) with radius r in a PIL ImageDraw."""
    from PIL import ImageDraw  # noqa: F401
    L = lambda pts: draw.line(pts, fill=col, width=w, joint="curve")
    E = lambda box: draw.ellipse(box, outline=col, width=w)
    if kind == "pot":
        L([(cx - r, cy - r * 0.2), (cx + r, cy - r * 0.2)]); draw.arc([cx - r * 0.8, cy - r * 0.6, cx + r * 0.8, cy + r * 0.9], 0, 180, fill=col, width=w)
    elif kind == "leaf":
        draw.arc([cx - r, cy - r, cx + r, cy + r], 200, 340, fill=col, width=w); draw.arc([cx - r, cy - r, cx + r, cy + r], 20, 160, fill=col, width=w)
        L([(cx - r * 0.7, cy + r * 0.7), (cx + r * 0.7, cy - r * 0.7)])
    elif kind == "smile":
        E([cx - r, cy - r, cx + r, cy + r]); draw.arc([cx - r * 0.55, cy - r * 0.4, cx + r * 0.55, cy + r * 0.6], 20, 160, fill=col, width=w)
        draw.ellipse([cx - r * 0.45, cy - r * 0.45, cx - r * 0.25, cy - r * 0.25], fill=col); draw.ellipse([cx + r * 0.25, cy - r * 0.45, cx + r * 0.45, cy - r * 0.25], fill=col)
    elif kind == "bread":
        draw.arc([cx - r, cy - r, cx + r, cy + r * 0.6], 180, 360, fill=col, width=w); L([(cx - r, cy - r * 0.2), (cx - r, cy + r * 0.8), (cx + r, cy + r * 0.8), (cx + r, cy - r * 0.2)])
    elif kind == "steam":
        for dx in (-r * 0.5, 0, r * 0.5):
            L([(cx + dx, cy + r * 0.2), (cx + dx - r * 0.2, cy - r * 0.2), (cx + dx + r * 0.2, cy - r * 0.6), (cx + dx, cy - r)])
        L([(cx - r, cy + r * 0.6), (cx + r, cy + r * 0.6)])
    elif kind == "carrot":
        L([(cx - r * 0.8, cy + r * 0.9), (cx + r * 0.5, cy - r * 0.4)]); L([(cx - r * 0.8, cy + r * 0.9), (cx + r * 0.1, cy - r * 0.8)]); L([(cx + r * 0.1, cy - r * 0.8), (cx + r * 0.5, cy - r * 0.4)])
        L([(cx + r * 0.3, cy - r * 0.6), (cx + r * 0.9, cy - r * 1.0)]); L([(cx + r * 0.3, cy - r * 0.6), (cx + r * 0.5, cy - r * 1.1)])
    elif kind == "snow":
        for a in range(0, 180, 60):
            dx, dy = r * math.cos(math.radians(a)), r * math.sin(math.radians(a))
            L([(cx - dx, cy - dy), (cx + dx, cy + dy)])
    elif kind == "popcorn":
        for dx, dy in ((-r * 0.5, -r * 0.3), (r * 0.5, -r * 0.3), (0, -r * 0.8)):
            E([cx + dx - r * 0.35, cy + dy - r * 0.35, cx + dx + r * 0.35, cy + dy + r * 0.35])
        L([(cx - r * 0.8, cy), (cx - r * 0.6, cy + r), (cx + r * 0.6, cy + r), (cx + r * 0.8, cy)])
    elif kind == "cup":
        L([(cx - r * 0.7, cy - r * 0.6), (cx - r * 0.5, cy + r * 0.8), (cx + r * 0.5, cy + r * 0.8), (cx + r * 0.7, cy - r * 0.6), (cx - r * 0.7, cy - r * 0.6)])
        draw.arc([cx + r * 0.5, cy - r * 0.4, cx + r * 1.1, cy + r * 0.4], 270, 90, fill=col, width=w)
    elif kind == "fan":
        E([cx - r * 0.25, cy - r * 0.25, cx + r * 0.25, cy + r * 0.25])
        for a in (90, 210, 330):
            draw.pieslice([cx - r, cy - r, cx + r, cy + r], a - 25, a + 25, outline=col, width=w)
    elif kind == "grill":
        for k in range(3):
            y = cy - r * 0.6 + k * r * 0.6
            L([(cx - r, y), (cx + r, y)])
    elif kind == "waves":
        for k in range(3):
            y = cy - r * 0.6 + k * r * 0.6
            L([(cx - r + i * r / 4, y + (r * 0.18 if i % 2 else -r * 0.18)) for i in range(9)])
    elif kind == "waves_grill":
        _icon(draw, "waves", cx, cy - r * 0.35, r * 0.7, col, w); L([(cx - r, cy + r * 0.6), (cx + r, cy + r * 0.6)]); L([(cx - r, cy + r * 0.95), (cx + r, cy + r * 0.95)])
    elif kind == "waves_fan":
        _icon(draw, "waves", cx - r * 0.35, cy, r * 0.6, col, w); _icon(draw, "fan", cx + r * 0.55, cy, r * 0.45, col, max(1, w - 1))
    elif kind == "clock":
        E([cx - r, cy - r, cx + r, cy + r]); L([(cx, cy - r * 0.6), (cx, cy), (cx + r * 0.45, cy + r * 0.3)])
    elif kind == "bars":
        for k in range(4):
            h = r * 0.4 + k * r * 0.4
            draw.rectangle([cx - r + k * r * 0.55, cy + r * 0.8 - h, cx - r + k * r * 0.55 + r * 0.35, cy + r * 0.8], outline=col, width=w)
    elif kind == "timer":
        E([cx - r, cy - r * 0.7, cx + r, cy + r * 1.1]); L([(cx - r * 0.3, cy - r * 1.0), (cx + r * 0.3, cy - r * 1.0)]); L([(cx, cy - r * 0.7), (cx, cy - r * 1.0)]); L([(cx, cy + r * 0.2), (cx + r * 0.4, cy - r * 0.2)])
    elif kind == "thermo":
        L([(cx, cy - r), (cx, cy + r * 0.3)]); E([cx - r * 0.4, cy + r * 0.2, cx + r * 0.4, cy + r * 1.0]); draw.ellipse([cx - r * 0.2, cy + r * 0.4, cx + r * 0.2, cy + r * 0.8], fill=col)
    elif kind == "stop":
        E([cx - r, cy - r, cx + r, cy + r]); draw.rectangle([cx - r * 0.4, cy - r * 0.4, cx + r * 0.4, cy + r * 0.4], fill=col)
    elif kind == "play":
        draw.polygon([(cx - r * 0.6, cy - r), (cx - r * 0.6, cy + r), (cx + r, cy)], outline=col, width=w)
    else:
        raise KeyError(f"unknown icon {kind!r}")


def key_label_image(label, icon, size=(360, 260), fg=(236, 236, 236, 255), bg=(0, 0, 0, 0), icon_col=None, accent=None):
    """Icon above a label, white on transparent (the key's glossy black shows through)."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, bg)
    d = ImageDraw.Draw(im)
    _icon(d, icon, W / 2, H * 0.36, H * 0.19, icon_col or accent or fg, 7)
    font = ImageFont.truetype(FONT_REG, int(H * 0.16))
    if " / " in label:                              # "Stop / Eco", "+30s / Start": one function per line
        text_lines = label.split(" / ")
    elif len(label) > 11 and len(label.split(" ")) >= 2:   # two short lines keep the text inside the key
        words = label.split(" "); mid = len(words) // 2
        text_lines = [" ".join(words[:mid]), " ".join(words[mid:])]
    else:
        text_lines = [label]
    y = H * 0.62
    for t in text_lines:
        tw = d.textlength(t, font=font)
        d.text(((W - tw) / 2, y), t, font=font, fill=fg)
        y += H * 0.17
    return im


def seven_segment_image(text, size=(600, 260), on=(90, 170, 255, 255), off=(0, 0, 0, 0)):
    """Blue 7-segment digits with a colon, like the reference display ("18:00"); renderer shared in device_video.display."""
    from device_video.display import seven_segment_image as _seg
    return _seg(text, size=size, on=on, off=off)


def dial_label_image(size=(400, 400)):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    font = ImageFont.truetype(FONT_REG, int(size[1] * 0.14))
    tw = d.textlength(DIAL_LABEL, font=font)
    d.text(((size[0] - tw) / 2, size[1] * 0.42), DIAL_LABEL, font=font, fill=(236, 236, 236, 255))
    for a in range(0, 360, 30):                                       # tick marks around the rim
        r0, r1 = size[0] * 0.42, size[0] * 0.47
        d.line([(size[0] / 2 + r0 * math.cos(math.radians(a)), size[1] / 2 + r0 * math.sin(math.radians(a))),
                (size[0] / 2 + r1 * math.cos(math.radians(a)), size[1] / 2 + r1 * math.sin(math.radians(a)))], fill=(200, 200, 200, 255), width=5)
    return im


def perforation_mask(size=512, pitch=28, hole=13):
    """Tileable perforated-screen mask (white = metal, black = hole), used for the door screen."""
    from PIL import Image, ImageDraw
    im = Image.new("L", (size, size), 255); d = ImageDraw.Draw(im)
    for row, y in enumerate(range(0, size, pitch)):
        off = pitch // 2 if row % 2 else 0
        for x in range(-pitch, size + pitch, pitch):
            d.ellipse([x + off - hole / 2, y - hole / 2, x + off + hole / 2, y + hole / 2], fill=0)
    return im


def write_textures(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    for kid, label, icon in KEY_GRID:
        key_label_image(label, icon).save(out / f"key_{kid}.png")
    key_label_image("Stop / Eco", "stop", icon_col=(235, 70, 60, 255)).save(out / "key_stop_eco.png")
    key_label_image("+30s / Start", "play").save(out / "key_start_30s.png")
    dial_label_image().save(out / "dial.png")
    seven_segment_image("18:00").save(out / "display_1800.png")
    seven_segment_image(" 2:25").save(out / "display_225.png")
    seven_segment_image("HEAt").save(out / "display_heat.png")
    perforation_mask().save(out / "perforation.png")
    manifest = {"keys": [k for k, _, _ in KEY_GRID], "bottom_keys": [k for k, _, _ in BOTTOM_KEYS], "font": FONT_REG}
    (out / "textures.json").write_text(json.dumps(manifest, indent=1))
    print(f"[microwave_v2] {len(KEY_GRID) + 2} key textures, dial, 3 display states, perforation mask -> {out}")


# ---------------------------------------------------------------- device adapter YAML from the measured geometry

# Tactile-dome membrane keys, 1.5 mm travel: activation at 0.9 mm, >= 1.0 mm travel required, soft-contact penetration < 1.0 mm
# (below the travel, spec 13.1). Project assumptions; the first attempt with 0.8 mm travel measured 0.78 mm penetration = the
# fingertip proxy's surplus push once the key hit its limit, so the travel was raised, not the threshold.
# Negative control: the whole fingertip path shifted 5 cm LEFT and 10 cm DOWN. The default 5 cm sideways shift put the dial pinch (index
# and thumb 2.6 cm either side of the dial since the measured pinch contact, 2026-10-12) onto the Stop/Eco key 4.6 cm left of the dial;
# a plain 10 cm drop put the "Microwave" key press (grid row 3, exactly 10 cm above +30s/Start) onto the Start key. With the diagonal
# shift every press, pinch and dial-select touch of the four tasks lands between or below the keys (checked key by key, 2026-10-12).
MEMBRANE_PHYSICS = {"spring_n_per_m": 900.0, "damping_n_s_per_m": 3.0, "mass_kg": 0.004,
                    "min_travel_m": 0.0010, "activation_m": 0.0009, "max_penetration_m": 0.0010, "negative_offset_m": [-0.05, 0.0, -0.10]}
KEY_LABELS = {k: lab for k, lab, _ in KEY_GRID + BOTTOM_KEYS}


def _r(v, n=5):
    return [round(float(x), n) for x in v] if isinstance(v, (list, tuple)) else round(float(v), n)


def write_yaml(measured_path, out_path):
    """config/devices/microwave_v2.yaml: every number comes from the measured JSON written by build_microwave.py."""
    import yaml
    m = json.loads(Path(measured_path).read_text())
    P = "dev.microwave_v2."
    bodies = m["bodies"]
    ng = m["named_geoms"]
    def objs(prefix):
        return sorted(n for n in bodies if n.startswith(P + prefix))
    bb = m["overall_bbox"]
    parts = {"body": {"blender_objects": objs("object."), "joint": None}}
    j = m["joints"]["door_hinge"]
    parts["door"] = {"blender_objects": objs("door."), "pivot_object": j["pivot_object"], "joint_name": "door_hinge", "joint_type": "hinge",
                     "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_rad": _r(j["range"]),
                     "open_angle_rad": -1.45, "mechanism_default": "assisted_grasp"}
    for kid, k in m["keys"].items():
        j = m["joints"][k["joint_name"]]
        parts[f"key_{kid}"] = {"blender_objects": [k["cap"]], "pivot_object": k["pivot_object"], "joint_name": k["joint_name"],
                               "joint_type": "slide", "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]),
                               "joint_range_m": _r(j["range"]), "face_bbox": {"min": _r(k["face"]["min"]), "max": _r(k["face"]["max"])},
                               "face_normal_world": _r(k["face"]["normal"]), "label": KEY_LABELS[kid],
                               "physics": dict(MEMBRANE_PHYSICS), "mechanism_default": "contact_dynamics"}
    j = m["joints"]["dial_turn"]
    parts["dial"] = {"blender_objects": objs("dial.") , "pivot_object": j["pivot_object"], "joint_name": "dial_turn", "joint_type": "hinge",
                     "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]), "joint_range_rad": _r(j["range"]),
                     "bbox": {"min": _r(ng["dial_face"]["bbox_min"]), "max": _r(ng["dial_face"]["bbox_max"])}, "mechanism_default": "assisted_grasp"}
    j = m["joints"]["dial_select_slide"]
    f = ng["dial_select_face"]
    parts["dial_select"] = {"blender_objects": objs("dial_select."), "pivot_object": j["pivot_object"], "joint_name": "dial_select_slide",
                            "joint_type": "slide", "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]),
                            "joint_range_m": _r(j["range"]), "parent_part": "dial", "face_bbox": {"min": _r(f["min"]), "max": _r(f["max"])},
                            "face_normal_world": _r(f["normal"]), "label": DIAL_LABEL, "physics": dict(MEMBRANE_PHYSICS),
                            "mechanism_default": "contact_dynamics"}
    j = m["joints"]["turntable_turn"]
    parts["turntable"] = {"blender_objects": objs("turntable."), "pivot_object": j["pivot_object"], "joint_name": "turntable_turn",
                          "joint_type": "hinge", "joint_axis_world": _r(j["world_axis"]), "joint_pivot_m": _r(j["world_pivot"]),
                          "joint_range_rad": _r(j["range"]), "top_surface_z_m": _r(ng["turntable_top"]["center"][2]),
                          "radius_m": _r(ng["turntable_top"]["radius"]), "mechanism_default": "device_motor"}
    anchors = {}
    h = ng["door_handle"]
    anchors["door_handle"] = {"parent_part": "door", "position_m": _r(h["center"]), "handle_axis_world": _r(h["axis"]),
                              "approach_dir_world": _r(h["approach_dir"]), "approach_distance_m": 0.08, "grip_template": "handle_wrap"}
    for kid, k in m["keys"].items():
        anchors[f"key_{kid}_face"] = {"parent_part": "body", "position_m": _r(k["face"]["face_center"]),
                                      "normal_world": _r(k["face"]["normal"]), "approach_distance_m": 0.06, "grip_template": "index_point"}
    anchors["dial_grip"] = {"parent_part": "body", "position_m": _r(ng["dial_face"]["center"]), "normal_world": _r(ng["dial_face"]["normal"]),
                            "approach_distance_m": 0.06, "grip_template": "pinch"}
    anchors["dial_select_face"] = {"parent_part": "body", "position_m": _r(f["face_center"]),
                                   "normal_world": _r(f["normal"]), "approach_distance_m": 0.06, "grip_template": "index_point"}
    c = ng["turntable_top"]["center"]
    anchors["cavity_place"] = {"parent_part": "body", "position_m": _r(c), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    anchors["cavity_place_right"] = {"parent_part": "body", "position_m": _r([c[0] + 0.095, c[1], c[2]]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    doc = {
        "device_id": "microwave_v2",
        "source_asset": "procedural (blender/build_microwave.py): generic Samsung MC28-class convection microwave laid out after the user's reference video; no manufacturer accuracy claimed",
        "scene_blend": str(Path(measured_path).with_name("microwave_v2.blend")),
        "measured_json": str(Path(measured_path)),
        "generated_by": "python -m device_video.microwave_v2 yaml (do not edit numbers by hand)",
        "units": "meters", "frame": {"front": "-Y", "up": "+Z", "hinge_side": "-X"},
        "bbox": {"min": _r(bb["min"]), "max": _r(bb["max"])},
        "placement": {"bottom_offset_m": _r(-bb["min"][2])},
        "parts": parts,
        "cavity": {"min": _r(ng["cavity"]["min"]), "max": _r(ng["cavity"]["max"])},
        "anchors": anchors,
        "displays": {"main": {"material": "microwave_v2_display", "size": [600, 260], "color": [90, 170, 255], "idle": "18:00", "default": True}},
        "illustrative_effects": {"display": {"blender_objects": [P + "object.display"],
                                             "note": "emissive 7-segment texture: the text follows the authored `display:` states of the sequence (bake_run), brightened during a cycle"},
                                 "interior_light": {"note": "point light in the cavity during the cycle (bake_run), labelled illustrative_effect"}},
        "catalog": {"open_pose": {"door": -1.1}, "view_dir": [1.0, -1.3, 0.7], "parts_view_dir": [0.45, -1.0, 0.32], "marker_r": 1.7,
                    "views": [{"id": "front", "view_dir": [0.6, -1.2, 0.45], "caption": "closed, three-quarter front"},
                              {"id": "interior", "view_dir": [-0.2, -1.0, 0.25], "open": True, "pad": 1.0, "caption": "door open: turntable, roller ring, lamp grille, mica cover"},
                              {"id": "panel", "view_dir": [0.0, -1.0, 0.0], "size": [600, 900], "pad": 1.04, "caption": "control panel: display, 18 preset keys, dial, Stop/Eco, +30s/Start",
                               "include": [P + "key_", P + "dial", P + "object.display", P + "object.panel_line"]}]},
    }
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    header = ("# microwave_v2 device adapter - GENERATED from the measured JSON by `python -m device_video.microwave_v2 yaml`.\n"
              "# Device frame: metres, origin at the body bbox centre, +Z up, front faces -Y, hinge on -X. Keys: 1.5 mm tactile membrane\n"
              "# slide joints pressed toward +Y (face normal -Y); dial: hinge about +Y with a Select key on its axis; door: hinge about +Z.\n")
    out.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=140))
    print(f"[microwave_v2] wrote {out}: {len(parts)} parts, {len(anchors)} anchors")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="microwave_v2")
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
