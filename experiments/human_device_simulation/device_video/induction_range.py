"""induction_range: the procedural freestanding induction range (blender/build_induction_range.py), v2 (2026-10-12).

Controls on the backguard panel: four cooktop zone KNOBS (hinge about +Y, turned by a pinch: assisted_grasp), twelve oven
MEMBRANE KEYS (1.5 mm tactile slide joints, contact_dynamics like microwave_v2), a 7-segment oven display and one-character
zone displays whose text follows the authored `display:` states of a sequence. Other moving parts: oven door (hinge), storage
drawer (slide), lower oven rack (slide). The v1 asset (2026-10-11) had a capacitive touch panel: 24 keys as anchors and only
the door and the drawer as parts; the user judged that too poor for a manipulation dataset.

PIL-side pieces: the cooktop print (zone rings), the panel print (knob scales, indicator words), the key-cap legends, the
display textures (idle states), and the YAML adapter generated from the measured JSON.

  python -m device_video.induction_range textures --out <dir>
  python -m device_video.induction_range yaml --measured <json> --out config/devices/induction_range.yaml
"""
import argparse
import json
import math
from pathlib import Path

FONT_REG = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-R.ttf"
FONT_MED = "/gpfs/scrubbed/jxb1st/envs/muse_glimmer/fonts/Ubuntu-M.ttf"

# Panel layout as fractions of the panel print (x: 0 = left edge, z: 0 = bottom edge). The panel is 0.740 x 0.148 m.
KNOBS = [("fl", 0.075, 0.42), ("rl", 0.185, 0.42), ("fr", 0.815, 0.42), ("rr", 0.925, 0.42)]      # zone knobs (front-left, ...)
ZONE_DISPLAYS = {"fl": (0.075, 0.83), "rl": (0.185, 0.83), "fr": (0.815, 0.83), "rr": (0.925, 0.83)}   # one-char level display above each knob
OVEN_DISPLAY = (0.50, 0.73)                                                                       # 4-digit oven display centre
# oven membrane keys: (id, cap legend, x fraction, z fraction); two rows of three on each side of the display
KEYS = [("bake", "Bake", 0.285, 0.73), ("quick_bake", "Quick\nBake", 0.345, 0.73), ("broil", "Broil", 0.405, 0.73),
        ("up", "+", 0.595, 0.73), ("timer", "Timer\nOn·Off", 0.655, 0.73), ("bake_time", "Bake\nTime", 0.715, 0.73),
        ("light", "Oven\nLight", 0.285, 0.27), ("self_clean", "Self\nClean", 0.345, 0.27), ("set_clock", "Set\nClock", 0.405, 0.27),
        ("down", "–", 0.595, 0.27), ("off", "OFF", 0.655, 0.27), ("start_time", "Start\nTime", 0.715, 0.27)]
INDICATORS = [("Preheat", 0.50, 0.46), ("Oven", 0.50, 0.32), ("Hot Surface", 0.50, 0.14)]
KNOB_LEVEL_DEG = 30.0                 # printed scale: Off at the top, level k at k x 30 deg clockwise (level 9 = 270 deg)
# cooktop zones: (id, x, y as fractions of the glass top (x right, y toward the back), diameter in metres)
ZONES = [("fl", 0.22, 0.30, 0.26), ("fr", 0.78, 0.30, 0.20), ("rl", 0.22, 0.72, 0.18), ("rr", 0.78, 0.72, 0.15)]
KEY_LEGENDS = {k: legend.replace("\n", " ") for k, legend, _, _ in KEYS}
ZONE_NAMES = {"fl": "front-left", "rl": "rear-left", "fr": "front-right", "rr": "rear-right"}

# Tactile-dome membrane keys, same contract as microwave_v2 (1.5 mm travel, activation 0.9 mm, penetration < 1 mm). The negative
# control shifts the fingertip 10 cm straight up: a sideways shift of 5 cm would land on the neighbouring key of the row (pitch 44 mm)
# and a smaller vertical shift on the other row (rows 68 mm apart).
MEMBRANE_PHYSICS = {"spring_n_per_m": 900.0, "damping_n_s_per_m": 3.0, "mass_kg": 0.004,
                    "min_travel_m": 0.0010, "activation_m": 0.0009, "max_penetration_m": 0.0010, "negative_offset_m": [0.0, 0.0, 0.10]}
DISPLAY_COLOR = [240, 210, 40]


def _text(draw, xy, text, font, fill, anchor="mm"):
    for k, line in enumerate(text.split("\n")):
        draw.text((xy[0], xy[1] + (k - (text.count("\n")) / 2) * font.size * 1.05), line, font=font, fill=fill, anchor=anchor)


def panel_print_image(size=(3000, 600)):
    """Printed on the black glass panel (white on transparent): the knob scales (Off + levels 1-9), indicator words."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    fs = ImageFont.truetype(FONT_REG, int(H * 0.06)); fk = ImageFont.truetype(FONT_MED, int(H * 0.065))
    px_per_m = W / 0.740
    for zid, fx, fz in KNOBS:
        cx, cy = fx * W, (1 - fz) * H
        r_tick, r_label = 0.025 * px_per_m, 0.031 * px_per_m
        for k in range(0, 10):
            ang = math.radians(k * KNOB_LEVEL_DEG)                            # clockwise from the top
            dx, dy = math.sin(ang), -math.cos(ang)
            d.line([(cx + dx * r_tick, cy + dy * r_tick), (cx + dx * (r_tick + 12), cy + dy * (r_tick + 12))], fill=(230, 230, 230, 255), width=4)
            d.text((cx + dx * r_label, cy + dy * r_label), "Off" if k == 0 else str(k), font=fk, fill=(235, 235, 235, 255), anchor="mm")
        _text(d, (cx, cy + 0.052 * px_per_m), ZONE_NAMES[zid], fs, (190, 190, 190, 255))
    for word, fx, fz in INDICATORS:
        _text(d, (fx * W, (1 - fz) * H), word, fs, (200, 200, 200, 255))
        d.ellipse([fx * W - W * 0.032, (1 - fz) * H - 5, fx * W - W * 0.032 + 10, (1 - fz) * H + 5], fill=(120, 120, 120, 255))
    return im


def key_label_image(label, size=(360, 240), fg=(236, 236, 236, 255)):
    """Key-cap legend, white on transparent (the cap's black plastic shows through)."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    big = label in ("+", "–")
    font = ImageFont.truetype(FONT_MED, int(H * (0.42 if big else 0.20)))
    col = (255, 140, 40, 255) if label == "OFF" else fg
    _text(d, (W / 2, H / 2), label, font, col)
    return im


def oven_display_image(text="12:00", size=(600, 220), on=(240, 210, 40, 255)):
    """Idle display textures; the per-run states use the same renderer (device_video.display)."""
    from device_video.display import seven_segment_image
    return seven_segment_image(text, size=size, on=on)


def cooktop_print_image(size=(1600, 1200)):
    """Printed zone rings on the black glass top (thin grey double rings + a centre mark), plus the "INDUCTION" word."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    im = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT_REG, int(H * 0.03))
    for zid, fx, fy, diam in ZONES:
        cx, cy = fx * W, (1 - fy) * H
        r = diam / 2 / 0.70 * W                                  # the glass top is 0.70 m wide in x (see the builder)
        for rr in (r, r * 0.55):
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(160, 160, 160, 255), width=4)
        d.line([(cx - r * 0.08, cy), (cx + r * 0.08, cy)], fill=(160, 160, 160, 255), width=4)
        d.line([(cx, cy - r * 0.08), (cx, cy + r * 0.08)], fill=(160, 160, 160, 255), width=4)
    d.text((W * 0.5, H * 0.95), "INDUCTION", font=f, fill=(170, 170, 170, 255), anchor="mm")
    return im


def write_textures(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    panel_print_image().save(out / "panel_print.png")
    cooktop_print_image().save(out / "cooktop_print.png")
    for kid, legend, _, _ in KEYS:
        key_label_image(legend).save(out / f"key_{kid}.png")
    oven_display_image("12:00").save(out / "oven_1200.png")
    oven_display_image("", size=(220, 220)).save(out / "zone_off.png")
    (out / "textures.json").write_text(json.dumps({"keys": [k for k, _, _, _ in KEYS], "knobs": [z for z, _, _ in KNOBS],
                                                   "zones": [z for z, _, _, _ in ZONES], "font": FONT_REG}, indent=1))
    print(f"[induction_range] panel print, cooktop print, {len(KEYS)} key legends, oven display, zone display -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="induction_range")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("textures"); t.add_argument("--out", required=True)
    y = sub.add_parser("yaml"); y.add_argument("--measured", required=True); y.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "textures":
        write_textures(a.out)
    else:
        write_yaml(a.measured, a.out)


def _r(v, n=5):
    return [round(float(x), n) for x in v] if isinstance(v, (list, tuple)) else round(float(v), n)


def write_yaml(measured_path, out_path):
    """config/devices/induction_range.yaml from the measured JSON (no hand-typed numbers)."""
    import yaml
    m = json.loads(Path(measured_path).read_text())
    P = "dev.induction_range."
    bodies, ng, J = m["bodies"], m["named_geoms"], m["joints"]

    def objs(prefix):
        return sorted(n for n in bodies if n.startswith(P + prefix))

    def joint(name, jtype):
        j = J[name]
        d = {"pivot_object": j["pivot_object"], "joint_name": name, "joint_type": jtype, "joint_axis_world": _r(j["world_axis"]),
             "joint_pivot_m": _r(j["world_pivot"])}
        d["joint_range_rad" if jtype == "hinge" else "joint_range_m"] = _r(j["range"])
        return d

    parts = {"body": {"blender_objects": objs("object."), "joint": None},
             "oven_door": {"blender_objects": objs("oven_door."), **joint("oven_door_hinge", "hinge"), "open_angle_rad": 1.2, "mechanism_default": "assisted_grasp"},
             "drawer": {"blender_objects": objs("drawer."), **joint("drawer_slide", "slide"), "mechanism_default": "assisted_grasp"},
             "rack": {"blender_objects": objs("rack."), **joint("rack_slide", "slide"), "mechanism_default": "assisted_grasp"}}
    for zid, k in m["knobs"].items():
        parts[f"knob_{zid}"] = {"blender_objects": objs(f"knob_{zid}."), **joint(f"knob_{zid}_turn", "hinge"),
                                "bbox": {"min": _r(k["bbox_min"]), "max": _r(k["bbox_max"])}, "label": f"{ZONE_NAMES[zid]} zone",
                                "level_deg": KNOB_LEVEL_DEG, "mechanism_default": "assisted_grasp"}
    for kid, k in m["keys"].items():
        parts[f"key_{kid}"] = {"blender_objects": [k["cap"]], **joint(k["joint_name"], "slide"),
                               "face_bbox": {"min": _r(k["face"]["min"]), "max": _r(k["face"]["max"])}, "face_normal_world": _r(k["face"]["normal"]),
                               "label": KEY_LEGENDS[kid], "physics": {kk: (list(v) if isinstance(v, list) else v) for kk, v in MEMBRANE_PHYSICS.items()},
                               "mechanism_default": "contact_dynamics"}
    anchors = {}
    for zid, k in m["knobs"].items():
        anchors[f"knob_{zid}_grip"] = {"parent_part": f"knob_{zid}", "position_m": _r(k["face_center"]), "normal_world": _r(k["normal"]),
                                       "approach_distance_m": 0.06, "grip_template": "pinch_side"}
    for kid, k in m["keys"].items():
        anchors[f"key_{kid}_face"] = {"parent_part": "body", "position_m": _r(k["face"]["face_center"]), "normal_world": _r(k["face"]["normal"]),
                                      "approach_distance_m": 0.06, "grip_template": "index_point", "label": KEY_LEGENDS[kid]}
    h = ng["door_handle"]
    anchors["door_handle"] = {"parent_part": "oven_door", "position_m": _r(h["center"]), "handle_axis_world": _r(h["axis"]), "approach_dir_world": _r(h["approach_dir"]),
                              "approach_distance_m": 0.08, "grip_template": "handle_wrap"}
    d = ng["drawer_handle"]
    anchors["drawer_handle"] = {"parent_part": "drawer", "position_m": _r(d["center"]), "approach_dir_world": _r(d["normal"]), "approach_distance_m": 0.08, "grip_template": "bar_hook"}
    g = ng["rack_grip"]
    anchors["rack_grip"] = {"parent_part": "rack", "position_m": _r(g["center"]), "normal_world": _r(g["normal"]), "approach_distance_m": 0.06, "grip_template": "pinch_side"}
    for zid, c in ng["zones"].items():
        anchors[f"zone_{zid}"] = {"parent_part": "body", "position_m": _r(c), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    anchors["cavity_place"] = {"parent_part": "body", "position_m": _r(ng["cavity_place"]["center"]), "rotation_wxyz": [1.0, 0.0, 0.0, 0.0]}
    displays = {"oven": {"material": "induction_range_display", "size": [600, 220], "color": DISPLAY_COLOR, "idle": "12:00", "default": True}}
    for zid in m["knobs"]:
        displays[f"zone_{zid}"] = {"material": f"induction_range_display_zone_{zid}", "size": [220, 220], "color": DISPLAY_COLOR, "idle": ""}
    bb = m["overall_bbox"]
    doc = {
        "device_id": "induction_range",
        "source_asset": "procedural (blender/build_induction_range.py): generic 30-inch freestanding induction range with knob-and-keypad controls laid out after the user's reference video; no manufacturer accuracy claimed",
        "scene_blend": str(Path(measured_path).with_name("induction_range.blend")), "measured_json": str(Path(measured_path)),
        "generated_by": "python -m device_video.induction_range yaml (do not edit numbers by hand)",
        "units": "meters", "frame": {"front": "-Y", "up": "+Z", "hinge_side": "bottom"},
        "bbox": {"min": _r(bb["min"]), "max": _r(bb["max"])}, "placement": {"bottom_offset_m": _r(-bb["min"][2]), "stands_on_floor": True},
        "parts": parts, "anchors": anchors, "displays": displays,
        "illustrative_effects": {**{f"fx_zone_{z}": {"blender_objects": objs(f"object.fx_zone_{z}"), "note": "red glow ring under a pot"} for z in ng["zones"]},
                                 "fx_steam_fl": {"blender_objects": objs("object.fx_steam_fl"), "note": "steam over the front-left zone"},
                                 "display": {"note": "oven display (material induction_range_display) brightened; the oven and zone display texts follow the authored `display:` states"},
                                 "interior_light": {"note": "oven lamp (bake_run point light at cavity_place)"}},
        "catalog": {"open_pose": {"oven_door": 1.2, "drawer": 0.2, "rack": 0.16, "knob_fl": 2.1}, "view_dir": [0.9, -1.3, 0.5], "parts_view_dir": [0.6, -1.2, 0.35], "marker_r": 2.2,
                    "views": [{"id": "front", "view_dir": [0.05, -1.0, 0.25], "caption": "front: cooktop, control panel, oven door, drawer"},
                              {"id": "panel", "view_dir": [0.0, -1.0, 0.25], "size": [1600, 400], "pad": 1.02, "caption": "control panel: four zone knobs with level displays, twelve oven keys, oven display",
                               "include": [P + "object.panel", P + "object.oven_display", P + "object.zone_display", P + "object.backguard", P + "object.knob_bezel", P + "knob_", P + "key_"]},
                              {"id": "cooktop", "view_dir": [0.1, -0.6, 1.0], "pad": 1.02, "caption": "cooktop: four printed zones (front-left glowing)",
                               "include": [P + "object.cooktop_glass", P + "object.cooktop_trim", P + "object.fx_zone_fl", P + "object.backguard", P + "object.panel",
                                           P + "object.oven_display", P + "object.zone_display", P + "object.knob_bezel", P + "knob_", P + "key_"]}]},
    }
    out = Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    header = ("# induction_range device adapter - GENERATED from the measured JSON by `python -m device_video.induction_range yaml`.\n"
              "# Device frame: metres, origin at the body bbox centre, +Z up, front faces -Y. Zone knobs: hinges about +Y on the panel (positive =\n"
              "# clockwise for the user, Off at the top, one level per 30 deg); oven keys: 1.5 mm membrane slide joints pressed toward +Y (face\n"
              "# normal -Y); oven door: hinge about +X at its bottom edge (positive = open); drawer and lower rack: slides toward -Y.\n")
    out.write_text(header + yaml.safe_dump(doc, sort_keys=False, width=140))
    print(f"[induction_range] wrote {out}: {len(parts)} parts, {len(anchors)} anchors, {len(displays)} displays")


if __name__ == "__main__":
    main()
