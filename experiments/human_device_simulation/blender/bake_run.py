"""Bake the authoritative run: measured device motion from physics, illustrative effects, and the trajectory record.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/bake_run.py -- \
      --scene-blend <run/scene_targets.blend> --targets <run/targets> --run-dir <run> --scene-json <scene.json> \
      --rig-json … --controls-json … --parts start_button[,…]

Single-writer rule: the pivots of `--parts` are written ONLY from physics/<part>/state.npz (measured joint value per
control sample); the timeline never touches them. Effects (events of type `effect`) add an interior light during their
interval (labelled illustrative_effect). The trajectory record holds, at every video frame (t = index / fps): every pose
bone's world head position and world quaternion [w,x,y,z], the control empties, the camera matrices, the device pivot
joint values, and the right-hand fingertip positions. Physics state at control rate stays in physics/.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blender_args import parse_script_args  # noqa: E402
from device_video.fx import fill_colour_keys, fill_materials, level_keys, merge_effect_intervals, state_fx_keys  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-blend", required=True)
    ap.add_argument("--targets", required=True)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--scene-json", required=True)
    ap.add_argument("--rig-json", required=True)
    ap.add_argument("--controls-json", required=True)
    ap.add_argument("--steps", default="", help="comma list of <step_id>:<part>; physics/<step_id>/state.npz drives <part>")
    ap.add_argument("--displays", default=None, help="display/states.json from device_video.display.write_states")
    a = parse_script_args(ap)
    run_dir = Path(a.run_dir)
    bpy.ops.wm.open_mainfile(filepath=str(Path(a.scene_blend).resolve()))
    scene = bpy.context.scene
    fps = scene.render.fps
    meta = json.loads(Path(a.targets).with_suffix(".json").read_text())
    scene_info = json.loads(Path(a.scene_json).read_text())
    bm = json.loads(Path(a.rig_json).read_text())
    controls = json.loads(Path(a.controls_json).read_text())
    rig = bpy.data.objects[bm["armature_object"]]
    hz = meta["meta"]["control_hz"]
    ROAST_RGB = {"light": (0.42, 0.26, 0.13), "medium": (0.22, 0.12, 0.06), "dark": (0.12, 0.06, 0.03)}
    roast = meta["meta"].get("roast")
    if roast:                                                                # the beans' roast colours every bean material (Task 6)
        for mname in ("prop.fx_beans",):
            m = bpy.data.materials.get(mname)
            if m is not None and m.use_nodes and "Principled BSDF" in m.node_tree.nodes:
                m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*ROAST_RGB[roast], 1.0)
                print(f"[bake_run] beans: {roast} roast → {mname}")
    for pid in meta["meta"].get("absent_props", []):                       # cup variants not on the counter in this program (Task 6)
        root_obj = bpy.data.objects.get(f"prop.{pid}")
        if root_obj is None:
            raise KeyError(f"absent prop {pid}: no prop.{pid} object in the scene")
        todo = [root_obj]
        while todo:
            o = todo.pop()
            o.hide_render = o.hide_viewport = True
            o.keyframe_insert("hide_render", frame=0)
            o.keyframe_insert("hide_viewport", frame=0)
            todo += list(o.children)
        print(f"[bake_run] absent prop {pid}: hidden with its children")

    # 1. Measured device motion → pivots (physics-owned channels)
    baked_parts = {}
    step_parts = [s.split(":") for s in a.steps.split(",") if s]
    for sid, part in step_parts:
        if part in baked_parts:
            # the physics of every step simulates the whole trajectory against the same part: one record drives it
            baked_parts[part]["also_steps"].append(sid)
            continue
        st = np.load(run_dir / "physics" / sid / "state.npz")
        info = scene_info["pivots_world"][part]
        piv = bpy.data.objects[info["pivot_object"]]
        if piv.animation_data and piv.animation_data.action:
            raise RuntimeError(f"{piv.name} already carries timeline animation; a contact_dynamics part must have one owner")
        rest = Matrix([list(piv["rest_basis"][i * 4:(i + 1) * 4]) for i in range(4)])
        piv.rotation_mode = "QUATERNION"
        for k, (tk, qk) in enumerate(zip(st["t"], st["q"])):
            v = float(qk)
            delta = Matrix.Rotation(v, 4, "Z") if info["joint_type"] == "hinge" else Matrix.Translation((0.0, 0.0, v))
            piv.matrix_basis = rest @ delta
            f = float(tk * fps)
            piv.keyframe_insert("location", frame=f)
            piv.keyframe_insert("rotation_quaternion", frame=f)
        for fc in piv.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        baked_parts[part] = {"pivot_object": piv.name, "samples": int(len(st["t"])), "max_q": float(np.max(np.abs(st["q"]))),
                             "step": sid, "also_steps": []}
        print(f"[bake_run] {part}: {len(st['t'])} measured samples from physics/{sid} → {piv.name} "
              f"(max |q| {np.max(np.abs(st['q'])) * 1e3:.2f} mm)")

    # 2. Illustrative effects: interior light while an `interior_light` effect is active
    effects = [e for e in meta["events"] if e.get("type") == "effect"]
    cavity = scene_info["anchors_world"].get("cavity_place")
    light_obj = None
    effects = merge_effect_intervals(effects, fps)                            # a chunked shot's fx_brew as one interval (coffee_sim_realism Task 4)
    for e in effects:
        if e["id"] == "interior_light" and cavity is not None:
            if light_obj is None:
                ld = bpy.data.lights.new("fx.interior_light", "POINT")
                ld.energy = 0.0
                ld.color = (1.0, 0.85, 0.6)
                ld.shadow_soft_size = 0.05
                light_obj = bpy.data.objects.new("fx.interior_light", ld)
                scene.collection.objects.link(light_obj)
                light_obj.location = Vector(cavity["position"]) + Vector((0.0, 0.0, 0.18))
            f0, f1 = e["t_start"] * fps, e["t_end"] * fps
            for f, energy in ((f0 - 1, 0.0), (f0, 12.0), (f1, 12.0), (f1 + 1, 0.0)):
                ld.energy = energy
                ld.keyframe_insert("energy", frame=f)
            print(f"[bake_run] illustrative_effect interior_light {e['t_start']:.2f}–{e['t_end']:.2f} s")
        elif e["id"] == "output_sheet":
            # printed sheet emerges from the output slot onto the flap (authored path; labelled illustrative_effect)
            sheet = next((o for o in bpy.data.objects if o.name.endswith(".output_sheet")), None)
            if sheet is None:
                raise KeyError("effect output_sheet: no *.output_sheet object in the scene")
            f0, f1 = e["t_start"] * fps, e["t_end"] * fps
            home = sheet.location.copy()
            inside = home + Vector((0.0, 0.26, 0.0))   # starts inside the printer body (local +Y = back)
            sheet.hide_render = sheet.hide_viewport = True
            sheet.keyframe_insert("hide_render", frame=f0 - 1)
            sheet.keyframe_insert("hide_viewport", frame=f0 - 1)
            sheet.hide_render = sheet.hide_viewport = False
            sheet.keyframe_insert("hide_render", frame=f0)
            sheet.keyframe_insert("hide_viewport", frame=f0)
            sheet.location = inside
            sheet.keyframe_insert("location", frame=f0)
            sheet.location = home
            sheet.keyframe_insert("location", frame=f0 + 0.75 * (f1 - f0))
            print(f"[bake_run] illustrative_effect output_sheet {e['t_start']:.2f}–{e['t_end']:.2f} s → {sheet.name}")
        elif e["id"].startswith("fx_"):
            # authored visual effect: objects named *.fx_<name>* are shown only during the interval (illustrative_effect)
            objs = [o for o in bpy.data.objects if f".{e['id']}" in o.name]
            if not objs:
                raise KeyError(f"effect {e['id']}: no *.{e['id']}* object in the scene")
            f0, f1 = e["t_start"] * fps, e["t_end"] * fps
            for o in objs:
                for f, hidden in ((f0 - 1, True), (f0, False), (f1, False), (f1 + 1, True)):
                    o.hide_render = o.hide_viewport = hidden
                    o.keyframe_insert("hide_render", frame=f)
                    o.keyframe_insert("hide_viewport", frame=f)
            print(f"[bake_run] illustrative_effect {e['id']} {e['t_start']:.2f}–{e['t_end']:.2f} s → {len(objs)} objects")
        elif e["id"] == "display":
            mats = [mt for mt in bpy.data.materials if mt.name.endswith("_display") and mt.use_nodes and "Principled BSDF" in mt.node_tree.nodes]
            if not mats:
                raise KeyError("effect display: no *_display material in the scene")
            for mat in mats:
                node = mat.node_tree.nodes["Principled BSDF"]
                idle = float(node.inputs["Emission Strength"].default_value)
                on = 4.0 if mat.name == "printer_display" else idle * 3.0      # printer: the values of the 2026-10-06 run
                f0, f1 = e["t_start"] * fps, e["t_end"] * fps
                for f, s in ((f0 - 1, idle), (f0, on), (f1, on), (f1 + 1, idle)):
                    node.inputs["Emission Strength"].default_value = s
                    node.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)
                print(f"[bake_run] illustrative_effect display {e['t_start']:.2f}–{e['t_end']:.2f} s → {mat.name}")

    # 2a. Persistent state effects (fill levels, heaps, caps, pucks): shown from their event until the next level of the group or a clear
    state_events = [e for e in meta["events"] if e.get("type") == "state_fx"]
    if state_events:
        for name, keys in state_fx_keys(state_events, [o.name for o in bpy.data.objects], fps).items():
            o = bpy.data.objects[name]
            for f, hidden in keys:
                o.hide_render = o.hide_viewport = hidden
                o.keyframe_insert("hide_render", frame=f)
                o.keyframe_insert("hide_viewport", frame=f)
        print(f"[bake_run] illustrative_effect state: {len(state_events)} events → {len(set(e.get('id') or e.get('clear') for e in state_events))} meshes")

    # 2a-bis. Continuous fills (2026-10-19): one scalable mesh per container, Z scale keyed linearly between the level event's frames;
    # caps riding on the surface get a Z offset. A mesh with level keys is shown while it holds liquid and hidden while empty (hide keys).
    level_events = [e for e in meta["events"] if e.get("type") == "level"]
    if level_events:
        lk = level_keys(level_events, [o.name for o in bpy.data.objects], fps)
        for name, ch in lk.items():
            o = bpy.data.objects[name]
            for f, hidden in ch.get("hide", []):
                o.hide_render = o.hide_viewport = hidden
                o.keyframe_insert("hide_render", frame=f)
                o.keyframe_insert("hide_viewport", frame=f)
            if "scale_z" in ch:
                for f, sz in ch["scale_z"]:
                    o.scale[2] = sz
                    o.keyframe_insert("scale", index=2, frame=f)
            if "loc_dz" in ch:
                base_z = float(o.location[2])
                for f, dz in ch["loc_dz"]:
                    o.location[2] = base_z + dz
                    o.keyframe_insert("location", index=2, frame=f)
            if o.animation_data and o.animation_data.action:
                for fc in o.animation_data.action.fcurves:
                    if fc.data_path in ("scale", "location") and fc.array_index == 2:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
        for fid, ckeys in fill_colour_keys(level_events, fps).items():      # the fill is coloured by what it holds (coffee_sim_realism Task 1)
            for name in lk:
                if re.search(rf"\.{re.escape(fid)}(\.|$)", name):
                    o = bpy.data.objects[name]
                    for i in range(len(o.data.materials)):
                        m = o.data.materials[i].copy()                      # one material per fill mesh: its colour is keyed per run
                        m.name = f"{name}.mix"
                        o.data.materials[i] = m
                        b = m.node_tree.nodes["Principled BSDF"]
                        for f, rgb, alpha in ckeys:
                            b.inputs["Base Color"].default_value = (*rgb, 1.0)
                            b.inputs["Base Color"].keyframe_insert("default_value", frame=f)
                            b.inputs["Alpha"].default_value = alpha
                            b.inputs["Alpha"].keyframe_insert("default_value", frame=f)
                        if any(k[2] < 1.0 for k in ckeys):
                            m.blend_method = "BLEND"
                        for fc in m.node_tree.animation_data.action.fcurves:
                            for kp in fc.keyframe_points:
                                kp.interpolation = "LINEAR"
                    print(f"[bake_run] fill {name}: colour keys {[(f, tuple(round(c, 2) for c in rgb)) for f, rgb, _ in ckeys]}")
        print(f"[bake_run] level effects: {len(level_events)} events → {len(lk)} meshes")

    # 2b. Display states (authored illustrative effect): every display material gets one extra emission texture per state,
    # chained through Mix nodes whose factors are keyed (constant interpolation) so the text switches at the state's frame.
    if a.displays:
        from procgeo import image_node  # noqa: E402
        for did, d in json.loads(Path(a.displays).read_text()).items():
            mat = bpy.data.materials.get(d["material"])
            if mat is None or not mat.use_nodes:
                raise KeyError(f"display {did}: material {d['material']!r} is not in the scene")
            nt = mat.node_tree
            bsdf = nt.nodes["Principled BSDF"]
            link = next((l for l in nt.links if l.to_node == bsdf and l.to_socket.name == "Emission Color"), None)
            if link is None:
                raise KeyError(f"display {did}: material {mat.name} has no Emission Color texture to switch")
            prev = link.from_socket
            nt.links.remove(link)
            mixes = []
            for k, st in enumerate(d["states"]):
                tex = image_node(mat, st["png"])
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.name = f"display_state_{k}"
                nt.links.new(prev, mix.inputs[6])
                nt.links.new(tex.outputs["Color"], mix.inputs[7])
                mix.inputs[0].default_value = 0.0
                mixes.append(mix)
                prev = mix.outputs[2]
            nt.links.new(prev, bsdf.inputs["Emission Color"])
            for j, f in enumerate([0] + [st["frame"] for st in d["states"]]):      # state 0 = the idle texture of the asset
                for k, mix in enumerate(mixes, start=1):
                    mix.inputs[0].default_value = 1.0 if k == j else 0.0
                    mix.inputs[0].keyframe_insert("default_value", frame=f)
            for fc in nt.animation_data.action.fcurves:
                if "display_state_" in fc.data_path:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT"
            print(f"[bake_run] illustrative_effect display {did}: {len(d['states'])} states → {mat.name} "
                  f"({', '.join(st['text'].strip() for st in d['states'])})")

    # 3. Trajectory record at video rate
    n_frames = int(np.ceil(meta["total_s"] * fps)) + 1
    scene.frame_start, scene.frame_end = 0, n_frames - 1
    bones = [b.name for b in rig.pose.bones]
    bone_pos = np.zeros((n_frames, len(bones), 3))
    bone_quat = np.zeros((n_frames, len(bones), 4))
    cam_names = scene_info["cameras"]
    cam_mats = {k: np.zeros((n_frames, 4, 4)) for k in cam_names}
    ctrl_names = [controls["arm"]["R"]["target"], controls["arm"]["L"]["target"], controls["head"]["target"]]
    ctrl_pos = np.zeros((n_frames, len(ctrl_names), 3))
    pivot_names = {part: scene_info["pivots_world"][part]["pivot_object"] for part in scene_info["pivots_world"]}
    pivot_vals = {part: np.zeros(n_frames) for part in pivot_names}
    tips = {k: np.zeros((n_frames, 3)) for k in ("index_tip_R", "thumb_tip_R", "wrist_R")}
    t_frames = np.arange(n_frames) / fps
    for fr in range(n_frames):
        scene.frame_set(fr)
        mw = rig.matrix_world
        for i, name in enumerate(bones):
            pb = rig.pose.bones[name]
            m = mw @ pb.matrix
            bone_pos[fr, i] = m.translation
            bone_quat[fr, i] = m.to_quaternion()
        for k, cname in cam_names.items():
            cam_mats[k][fr] = np.array(bpy.data.objects[cname].matrix_world)
        for i, cname in enumerate(ctrl_names):
            ctrl_pos[fr, i] = bpy.data.objects[cname].matrix_world.translation
        for part, pname in pivot_names.items():
            piv = bpy.data.objects[pname]
            rest = Matrix([list(piv["rest_basis"][i * 4:(i + 1) * 4]) for i in range(4)])
            delta = rest.inverted() @ piv.matrix_basis
            jt = scene_info["pivots_world"][part]["joint_type"]
            pivot_vals[part][fr] = delta.to_euler("XYZ").z if jt == "hinge" else delta.translation.z
        tips["index_tip_R"][fr] = mw @ rig.pose.bones[bm["fingertip_bones"]["index.R"]].tail
        tips["thumb_tip_R"][fr] = mw @ rig.pose.bones[bm["fingertip_bones"]["thumb.R"]].tail
        tips["wrist_R"][fr] = mw @ rig.pose.bones[bm["R"]["wrist"]].head
    scene.frame_set(0)
    np.savez(run_dir / "trajectory.npz", t=t_frames, bone_pos=bone_pos, bone_quat=bone_quat, control_pos=ctrl_pos,
             **{f"cam.{k}": v for k, v in cam_mats.items()}, **{f"joint.{k}": v for k, v in pivot_vals.items()}, **tips)
    schema = {"schema_version": "1.0", "units": {"length": "m", "angle": "rad", "time": "s"}, "frame": "world",
              "quaternion_order": "wxyz", "fps": fps, "sample_time": "index / fps", "n_frames": n_frames,
              "last_sample_time_s": float(t_frames[-1]), "control_hz": hz,
              "arrays": {"t": "(n_frames,)", "bone_pos": "(n_frames, n_bones, 3) world head positions", "bone_quat": "(n_frames, n_bones, 4) world orientation wxyz",
                         "control_pos": "(n_frames, 3 controls, 3)", "cam.<name>": "(n_frames, 4, 4) world matrices",
                         "joint.<part>": "(n_frames,) joint value in the pivot's local Z (hinge: rad, slide: m)",
                         "index_tip_R/thumb_tip_R/wrist_R": "(n_frames, 3)"},
              "bones": bones, "controls": ctrl_names, "cameras": cam_names, "joints": {k: scene_info["pivots_world"][k]["joint_type"] for k in pivot_names},
              "physics_owned_parts": list(baked_parts), "physics_state": "physics/<part>/state.npz at control rate"}
    (run_dir / "trajectory_schema.json").write_text(json.dumps(schema, indent=1))
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    # Textures by absolute path (2026-12-03): every save resolves symlinks, so the relative paths of scene_targets.blend are relative to
    # the run's real directory; a blend opened through another path (the runs symlink on scrubbed) would resolve them lexically and
    # render the human pink. Absolute paths render from any path.
    base = os.path.dirname(os.path.realpath(bpy.data.filepath))
    for im in bpy.data.images:
        if im.filepath.startswith("//"):
            im.filepath = os.path.normpath(os.path.join(base, im.filepath[2:]))
    bpy.ops.wm.save_as_mainfile(filepath=str((run_dir / "scene.blend").resolve()))
    print(f"[bake_run] trajectory: {n_frames} frames, {len(bones)} bones, joints {list(pivot_names)}; saved scene.blend")


main()
