"""Visibility probe (coffee exemplar, 2026-10-19): render one frame of a baked run twice with flat emission materials (Cycles,
1 sample, no bounces, Standard view transform: Workbench needs a GL context the MIG nodes do not have) — the subject mesh(es)
pure green, everything else grey, transparent containers hidden in both — once as is and once with the human
rig and every prop attached to a hand at that frame hidden; write <out>_with.png, <out>_without.png and <out>.meta.json. The
ratio is computed by the caller with device_video.visibility.report (Blender's Python has no PIL). CPU, a second or two per frame.
Usage: blender -b --python blender/visibility_probe.py -- --run-dir <chk or run dir> --frame F --view detail --subject fx_jug_fill --out <prefix>
(--subject may be given several times: every object whose name contains one of them is a subject; --cam-pos x y z --cam-look x y z
replaces the baked camera with a fixed pose — tools/pose_explorer.py uses it to measure candidate poses)."""
import argparse
import json
import sys
from pathlib import Path

import bpy

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
sys.path.insert(0, str(EXP / "blender"))
from blender_args import parse_script_args  # noqa: E402
from device_video.visibility import is_subject  # noqa: E402

CAMERAS = {"external": "cam.external", "ego": "cam.ego", "detail": "cam.detail"}


def attached_props(targets_json, t):
    """Prop ids held by a hand at time t (attach / detach events of the compiled sequence)."""
    held = {}
    for e in sorted(targets_json["events"], key=lambda e: float(e.get("t", e.get("t_start", 0.0)))):
        if "prop" not in e:                                          # part attach / detach events name a part, not a prop
            continue
        if e.get("type") == "attach" and float(e["t"]) <= t:
            held[e["prop"]] = True
        elif e.get("type") == "detach" and float(e["t"]) <= t:
            held.pop(e["prop"], None)
    return sorted(held)


def is_transparent(o):
    for slot in o.material_slots:
        m = slot.material
        if m is None or not m.use_nodes:
            continue
        for n in m.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                if n.inputs["Alpha"].default_value < 0.99 or n.inputs["Transmission Weight"].default_value > 0.0:
                    return True
            elif n.type in ("BSDF_TRANSPARENT", "BSDF_GLASS", "BSDF_REFRACTION"):      # build_props.glass_mat: transparent + glossy coat
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--frame", type=int, required=True)
    ap.add_argument("--view", default="detail", choices=sorted(CAMERAS))
    ap.add_argument("--subject", action="append", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=540)
    ap.add_argument("--cam-pos", type=float, nargs=3, help="override the view's camera: world position (pose exploration)")
    ap.add_argument("--cam-look", type=float, nargs=3, help="… and the point it looks at")
    a = parse_script_args(ap)
    run_dir = Path(a.run_dir)
    bpy.ops.wm.open_mainfile(filepath=str((run_dir / "scene.blend").resolve()))
    scene = bpy.context.scene
    scene.camera = bpy.data.objects[CAMERAS[a.view]]
    if a.cam_pos:                                                    # a fixed pose instead of the baked track
        from mathutils import Matrix, Vector
        cam = scene.camera
        cam.animation_data_clear(); cam.constraints.clear(); cam.parent = None
        pos, look = Vector(a.cam_pos), Vector(a.cam_look)
        cam.matrix_world = Matrix.Translation(pos) @ (look - pos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    scene_info = json.loads((run_dir / "scene.json").read_text())
    targets = json.loads((run_dir / "targets.json").read_text()) if (run_dir / "targets.json").exists() else None
    fps = scene.render.fps
    t = a.frame / fps

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = scene.cycles.diffuse_bounces = scene.cycles.glossy_bounces = scene.cycles.transmission_bounces = 0
    scene.cycles.filter_width = 0.01
    scene.render.resolution_x, scene.render.resolution_y = a.width, a.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.dither_intensity = 0.0
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure, scene.view_settings.gamma = 0.0, 1.0
    if scene.world is None:
        scene.world = bpy.data.worlds.new("probe_world")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (0.0, 0.0, 0.0, 1.0); bg.inputs[1].default_value = 1.0      # black world: grey objects stand out, green is the subject

    def emission(name, rgb):
        m = bpy.data.materials.new(name); m.use_nodes = True
        nt = m.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        out, em = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (*rgb, 1.0); em.inputs["Strength"].default_value = 1.0
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
        return m

    grey, green = emission("probe_grey", (0.5, 0.5, 0.5)), emission("probe_green", (0.0, 1.0, 0.0))
    subjects = [o for o in bpy.data.objects if o.type == "MESH" and is_subject(o.name, a.subject)]
    if not subjects:
        sys.exit(f"no mesh object contains {a.subject!r}")
    hidden_transparent = []
    for o in bpy.data.objects:                                       # decide transparency from the original materials first
        if o.type == "MESH" and o not in subjects and is_transparent(o):
            o.hide_render = True
            hidden_transparent.append(o.name)
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        m = green if o in subjects else grey
        if o.data.materials:
            for i in range(len(o.data.materials)):
                o.data.materials[i] = m
        else:
            o.data.materials.append(m)
    for o in subjects:
        if o.animation_data and o.animation_data.action:              # keep scale / location keys, drop any hide keys
            for fc in list(o.animation_data.action.fcurves):
                if fc.data_path in ("hide_render", "hide_viewport"):
                    o.animation_data.action.fcurves.remove(fc)
        o.hide_render = o.hide_viewport = False
    scene.frame_set(a.frame)
    for o in subjects:                                               # diagnostic: what the subject is at this frame
        slots = [(sl.material.name if sl.material else None, sl.link) for sl in o.material_slots]
        print(f"[visibility_probe] subject {o.name}: hide_render={o.hide_render} visible={o.visible_get()} scale={tuple(round(v, 3) for v in o.scale)} "
              f"loc={tuple(round(v, 3) for v in o.matrix_world.translation)} slots={slots} parent={o.parent.name if o.parent else None}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out) + "_with.png"
    bpy.ops.render.render(write_still=True)

    rig = scene_info.get("armature_object", "")
    held = attached_props(targets, t) if targets else []
    hidden = []
    for o in bpy.data.objects:
        body = o.name.startswith(("Human", "IK_", "cam.")) or o.name == rig or (o.parent is not None and o.parent.name == rig)
        tool = any(o.name == f"prop.{pid}" or o.name.startswith(f"prop.{pid}.") for pid in held)
        if (body or tool) and o not in subjects:
            if not o.hide_render:
                hidden.append(o.name)
            o.hide_render = True
    scene.render.filepath = str(out) + "_without.png"
    bpy.ops.render.render(write_still=True)

    r = {"frame": a.frame, "view": a.view, "subjects": [o.name for o in subjects], "held_props": held,
         "hidden_for_without": len(hidden), "transparent_hidden": hidden_transparent,
         "with": str(out) + "_with.png", "without": str(out) + "_without.png"}
    Path(str(out) + ".meta.json").write_text(json.dumps(r, indent=1))
    print(f"[visibility_probe] frame {a.frame} {a.view} {a.subject}: rendered with / without ({len(hidden)} objects hidden; held {held})")


main()
