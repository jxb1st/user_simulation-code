"""Build the production human with MPFB (clothed generic adult, skin, eyes, eyebrows, default finger rig).

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_human.py -- \
      --out-blend <human_rig.blend> --rig-json <config/human_rig.json> [--skin young_caucasian_male]
      [--clothes male_casualsuit02,shoes05] [--gender 0.85 --age 0.5 --height 0.55]

Everything comes from the MPFB user data dir (MakeHuman CC0 packs). Bone names are written to --rig-json from the
armature actually created, never typed by hand.
"""
import argparse
import json
import os
import sys
from importlib import import_module
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402

MPFB = "bl_ext.user_default.mpfb"
HS = import_module(f"{MPFB}.services.humanservice").HumanService
TS = import_module(f"{MPFB}.services.targetservice").TargetService
LS = import_module(f"{MPFB}.services.locationservice").LocationService
RS = import_module(f"{MPFB}.services.rigservice").RigService


def asset_path(data_root, kind, name, suffix):
    p = Path(data_root) / kind / name / f"{name}{suffix}"
    if not p.exists():
        cands = sorted((Path(data_root) / kind / name).glob(f"*{suffix}"))
        if not cands:
            raise FileNotFoundError(f"{kind}/{name}: no *{suffix} under {Path(data_root) / kind / name}")
        p = cands[0]
    return str(p)


def bone_map(rig):
    names = {b.name for b in rig.data.bones}

    def need(n):
        if n not in names:
            raise KeyError(f"rig has no bone {n!r}")
        return n

    def side(s):
        return {
            "clavicle": need(f"clavicle.{s}"), "shoulder": need(f"shoulder01.{s}"),
            "upperarm": [need(f"upperarm01.{s}"), need(f"upperarm02.{s}")],
            "lowerarm": [need(f"lowerarm01.{s}"), need(f"lowerarm02.{s}")], "wrist": need(f"wrist.{s}"),
            "fingers": {fn: [need(f"finger{i}-{k}.{s}") for k in (1, 2, 3)]
                        for i, fn in enumerate(("thumb", "index", "middle", "ring", "pinky"), start=1)},
            "upperleg": [need(f"upperleg01.{s}"), need(f"upperleg02.{s}")],
            "lowerleg": [need(f"lowerleg01.{s}"), need(f"lowerleg02.{s}")], "foot": need(f"foot.{s}"),
            "toes": sorted(n for n in names if n.startswith("toe") and n.endswith(f".{s}")),
        }

    spine = sorted(n for n in names if n.startswith("spine"))
    neck = sorted(n for n in names if n.startswith("neck"))
    return {"rig": "mpfb_default", "armature_object": rig.name, "bone_count": len(names),
            "root": need("root"), "pelvis": [need("pelvis.L"), need("pelvis.R")], "spine": spine, "neck": neck,
            "head": need("head"), "L": side("L"), "R": side("R"),
            "fingertip_bones": {f"{fn}.{s}": f"finger{i}-3.{s}" for s in ("L", "R")
                                for i, fn in enumerate(("thumb", "index", "middle", "ring", "pinky"), start=1)},
            "bone_lengths_m": {b.name: round(b.length, 6) for b in rig.data.bones}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--rig-json", required=True)
    ap.add_argument("--skin", default="young_caucasian_male")
    ap.add_argument("--eyes", default="high-poly")
    ap.add_argument("--eyebrows", default="eyebrow001")
    ap.add_argument("--eyelashes", default="eyelashes01")
    ap.add_argument("--clothes", default="male_casualsuit02,shoes05")
    ap.add_argument("--gender", type=float, default=0.85)
    ap.add_argument("--age", type=float, default=0.5)
    ap.add_argument("--height", type=float, default=0.55)
    ap.add_argument("--muscle", type=float, default=0.5)
    ap.add_argument("--weight", type=float, default=0.5)
    a = parse_script_args(ap)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    data_root = LS.get_user_data()
    macro = TS.get_default_macro_info_dict()
    macro.update({"gender": a.gender, "age": a.age, "height": a.height, "muscle": a.muscle, "weight": a.weight})
    basemesh = HS.create_human(mask_helpers=True, detailed_helpers=True, extra_vertex_groups=True,
                               feet_on_ground=True, scale=0.1, macro_detail_dict=macro)
    basemesh.name = "Human"
    print(f"[build_human] base mesh {len(basemesh.data.vertices)} verts, height {basemesh.dimensions.z:.3f} m")

    # Rig first: MPFB binds (weights + armature modifier) every asset equipped while a rig exists.
    rig = HS.add_builtin_rig(basemesh, "default", import_weights=True)
    rig.name = "Human.rig"

    HS.set_character_skin(asset_path(data_root, "skins", a.skin, ".mhmat"), basemesh, skin_type="ENHANCED_SSS")
    HS.add_mhclo_asset(asset_path(data_root, "eyes", a.eyes, ".mhclo"), basemesh, asset_type="Eyes",
                       subdiv_levels=0, material_type="PROCEDURAL_EYES")
    HS.add_mhclo_asset(asset_path(data_root, "eyebrows", a.eyebrows, ".mhclo"), basemesh, asset_type="Eyebrows",
                       subdiv_levels=0, material_type="MAKESKIN")
    HS.add_mhclo_asset(asset_path(data_root, "eyelashes", a.eyelashes, ".mhclo"), basemesh, asset_type="Eyelashes",
                       subdiv_levels=0, material_type="MAKESKIN")
    equipped = []
    for name in [c for c in a.clothes.split(",") if c]:
        obj = HS.add_mhclo_asset(asset_path(data_root, "clothes", name, ".mhclo"), basemesh, asset_type="Clothes",
                                 subdiv_levels=1, material_type="MAKESKIN")
        equipped.append(obj.name)
        print(f"[build_human] equipped {name} → {obj.name}")

    # Any asset still unbound gets the armature modifier explicitly (weights come from MPFB's fitting).
    for o in bpy.data.objects:
        if o.type == "MESH" and not any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers):
            RS.ensure_armature_modifier(o, rig)
            print(f"[build_human] added armature modifier to {o.name}")
    bm = bone_map(rig)
    bm["clothes"] = equipped
    bm["skin"], bm["eyes"], bm["eyebrows"], bm["eyelashes"] = a.skin, a.eyes, a.eyebrows, a.eyelashes
    bm["macro"] = {k: macro[k] for k in ("gender", "age", "height", "muscle", "weight", "proportions")}
    bm["height_m"] = round(basemesh.dimensions.z, 4)
    bm["facing_world"] = "-Y"      # MakeHuman/MPFB convention, verified on the 2026-10-05 turnaround (face toward -Y)
    # every mesh that should deform must carry an armature modifier pointing at the rig
    missing = [o.name for o in bpy.data.objects if o.type == "MESH" and not any(
        m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    if missing:
        raise RuntimeError(f"meshes without an armature modifier: {missing}")
    bm["deforming_meshes"] = [o.name for o in bpy.data.objects if o.type == "MESH"]

    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.rig_json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.rig_json).write_text(json.dumps(bm, indent=1))
    print(f"[build_human] rig {rig.name}: {bm['bone_count']} bones; saved {a.out_blend} and {a.rig_json}")


main()
