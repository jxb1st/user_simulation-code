"""Assemble a production scene: room, support (counter/desk), device, human rig, lights, three cameras.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/assemble_scene.py -- \
      --resolved <scene_resolved.json> --out-blend <scene.blend> --scene-json <scene.json> [--still <png>]

Input is the JSON written by `device_video.scene.resolve_for_blender` (world transforms already composed).
Cameras: `cam.external` (fixed), `cam.ego` (CHILD_OF the head bone, offset near the eyes, tracking the gaze empty cam.ego.look), `cam.detail` (follows
IK_hand.R with an offset and tracks a point slightly ahead of the hand). Nothing is linked from library files: objects
are appended so the scene is self-contained.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402


def append_all_objects(blend_path):
    """Append every object of a .blend (with their data) and return the new objects."""
    before = set(bpy.data.objects)
    with bpy.data.libraries.load(str(blend_path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    new = [o for o in dst.objects if o is not None]
    for o in new:
        if o.name not in bpy.context.scene.collection.objects:
            bpy.context.scene.collection.objects.link(o)
    return [o for o in bpy.data.objects if o not in before]


def mat(name, rgb, rough=0.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    return m


def box(name, size, center, material):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=center)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(material)
    return o


def world_matrix(pos, quat_wxyz):
    return Matrix.Translation(Vector(pos)) @ Quaternion(quat_wxyz).to_matrix().to_4x4()


def add_area(name, spec):
    bpy.ops.object.light_add(type="AREA", location=spec["position_m"])
    l = bpy.context.active_object
    l.name = name
    l.data.energy = spec["energy_w"]
    l.data.size = spec["size_m"]
    d = Vector(spec["look_at_m"]) - Vector(spec["position_m"])
    l.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return l


def add_camera(name, lens):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.clip_start = 0.02
    cam = bpy.data.objects.new(name, cam_data)
    bpy.context.scene.collection.objects.link(cam)
    return cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resolved", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--scene-json", required=True)
    ap.add_argument("--still", default=None, help="render one still per camera into this directory (Cycles CPU, small)")
    a = parse_script_args(ap)
    r = json.loads(Path(a.resolved).read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = r["fps"]
    scene.frame_start, scene.frame_end = 0, 0
    scene.unit_settings.system = "METRIC"

    # Room and support
    room, sup = r["room"], r["support"]
    floor = box("env.floor", (room["floor_size_m"], room["floor_size_m"], 0.02), (0, 0, -0.01), mat("env.floor", room["floor_color"], 0.7))
    wall_y = sup["center_xy_m"][1] + sup["size_m"][1] / 2 + room["wall_distance_m"] * 0.0 + 0.0
    wall_y = sup["center_xy_m"][1] + sup["size_m"][1] / 2 + 0.01                     # wall directly behind the support
    box("env.wall_back", (room["floor_size_m"], 0.02, 2.7), (0, wall_y, 1.35), mat("env.wall", room["wall_color"], 0.8))
    box("env.wall_right", (0.02, room["floor_size_m"], 2.7), (room["floor_size_m"] / 2, 0, 1.35), bpy.data.materials["env.wall"])
    box("env.support", sup["size_m"], (sup["center_xy_m"][0], sup["center_xy_m"][1], sup["size_m"][2] / 2),
        mat("env.support", sup["color"], 0.45))
    if sup.get("splashback_color"):
        box("env.splashback", (sup["size_m"][0], 0.015, 0.55), (sup["center_xy_m"][0], wall_y - 0.02, sup["top_z_m"] + 0.275),
            mat("env.splashback", sup["splashback_color"], 0.25))

    # Device
    dev = r["device"]
    dev_objs = append_all_objects(dev["blend"])
    root = bpy.data.objects[dev["root_object"]]
    root.matrix_world = world_matrix(dev["world_pos"], dev["world_quat"])
    # Props (graspable objects) placed on the support
    prop_objs = {}
    if r.get("props"):
        append_all_objects(r["props_blend"])
        wanted = {p["object"] for p in r["props"]}
        unwanted = [o.name for o in bpy.data.objects if o.name.startswith("prop.") and o.parent is None and o.name not in wanted]
        for name in unwanted:                                          # unused props are dropped from this scene
            o = bpy.data.objects.get(name)
            if o is None:
                continue
            for child_name in [c.name for c in o.children]:
                c = bpy.data.objects.get(child_name)
                if c is not None:
                    bpy.data.objects.remove(c, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
        for p in r["props"]:
            o = bpy.data.objects[p["object"]]
            o.matrix_world = world_matrix(p["world_pos"], p["world_quat"])
            o["prop_id"], o["mass_kg"] = p["id"], p["mass_kg"]
            prop_objs[p["id"]] = o
    # Human
    hum = r["human"]
    hum_objs = append_all_objects(hum["blend"])
    rig = bpy.data.objects[hum["armature_object"]]
    controls = bpy.data.objects[hum["controls_root"]]
    # Move rig and its controls together: parent controls to a placement empty with the rig
    place = bpy.data.objects.new("Human.place", None)
    bpy.context.scene.collection.objects.link(place)
    for o in (rig, controls):
        o.parent = place
        o.matrix_parent_inverse = Matrix.Identity(4)
    place.matrix_world = world_matrix(hum["world_pos"], hum["world_quat"])
    bpy.context.view_layer.update()

    # Lights and world
    lights = r["lights"]
    for key in ("key", "fill", "rim"):
        if key in lights:
            add_area(f"light.{key}", lights[key])
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*lights["world"]["color"], 1.0)
    bg.inputs["Strength"].default_value = lights["world"]["strength"]

    # Cameras
    cams = r["cameras"]
    ext = add_camera("cam.external", cams["external"]["lens_mm"])
    ext.location = cams["external"]["position_m"]
    ext.rotation_euler = (Vector(cams["external"]["look_at_m"]) - ext.location).to_track_quat("-Z", "Y").to_euler()
    fixed = {}                                                          # other fixed cameras (2026-12-02: `front`, the how-to videos' tripod shot)
    for cname, spec in cams.items():
        if cname not in ("external", "ego", "detail") and "position_m" in spec:
            c = add_camera(f"cam.{cname}", spec["lens_mm"])
            c.location = spec["position_m"]
            c.rotation_euler = (Vector(spec["look_at_m"]) - c.location).to_track_quat("-Z", "Y").to_euler()
            fixed[cname] = c.name

    ego = add_camera("cam.ego", cams["ego"]["lens_mm"])
    head = rig.pose.bones[cams["ego"]["bone"]]
    head_mat = rig.matrix_world @ head.matrix                       # bone frame: Y along the bone (up), -Z/+Z face dir
    rig_json = json.loads(Path(hum["rig_json"]).read_text())
    controls_json = json.loads(Path(hum["controls_json"]).read_text())
    track_axis = controls_json["head"]["track_axis"]                 # e.g. TRACK_Z = the bone's +Z faces forward
    axis_map = {"TRACK_X": (1, 0, 0), "TRACK_Y": (0, 1, 0), "TRACK_Z": (0, 0, 1), "TRACK_NEGATIVE_X": (-1, 0, 0),
                "TRACK_NEGATIVE_Y": (0, -1, 0), "TRACK_NEGATIVE_Z": (0, 0, -1)}
    fwd_local = Vector(axis_map[track_axis])
    off = cams["ego"]["offset_local_m"]
    # camera placed at head origin + forward*off[1] + up*off[2] (up = bone Y), looking along forward with up = bone Y
    ego_pos = head_mat @ (fwd_local * off[1] + Vector((0, 1, 0)) * off[2] + Vector((1, 0, 0)) * off[0])
    fwd_world = (head_mat.to_3x3() @ fwd_local).normalized()
    up_world = (head_mat.to_3x3() @ Vector((0, 1, 0))).normalized()
    # First-person gaze (2026-10-21): the lens rides on the head (CHILD_OF) and the camera TRACKS cam.ego.look, an empty that
    # bake_targets.py keys per sample from the compiler's gaze stream (motion.ego_look_track: each step's subject, a carried prop per
    # sample). The rig's own head / LOOK_target are untouched, so the body motion and the trajectory hash do not depend on it.
    # rest_look_m: the world point the empty sits at when the scene is built (the rest ego matrix below, grounding.image_uv) and that
    # the stream holds before the first subject.
    if "pitch_deg" in cams["ego"] or "rest_look_m" not in cams["ego"]:
        raise KeyError("cameras.ego: the first-person camera tracks the gaze stream; give rest_look_m (world point it looks at before "
                       "the first subject) instead of pitch_deg")
    ego.matrix_world = Matrix.Translation(ego_pos) @ fwd_world.to_track_quat("-Z", "Y").to_matrix().to_4x4()
    con = ego.constraints.new("CHILD_OF")
    con.target, con.subtarget = rig, cams["ego"]["bone"]
    con.inverse_matrix = (rig.matrix_world @ head.matrix).inverted()
    ego_look = bpy.data.objects.new("cam.ego.look", None)
    bpy.context.scene.collection.objects.link(ego_look)
    ego_look.empty_display_size = 0.03
    ego_look.location = Vector(cams["ego"]["rest_look_m"])
    gaze = ego.constraints.new("TRACK_TO"); gaze.name = "gaze"; gaze.target = ego_look
    gaze.track_axis, gaze.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"

    # Detail camera: follows the ACTIVE hand. Two follow rigs (right / left, mirrored offset) each made of a position
    # empty (COPY_LOCATION with use_offset) and a look empty; the camera copies the active rig's position with a
    # keyframed influence (bake_targets.py switches it per step hand) and tracks the active look point.
    det = add_camera("cam.detail", cams["detail"]["lens_mm"])
    subject_mode = cams["detail"].get("mode") == "subject"
    hand = bpy.data.objects[controls_json["arm"]["R"]["target"]]          # the right hand target: scene.json records its rest pose below
    if subject_mode:
        # Effect close-up (2026-10-19): the camera copies the location of cam.detail.pos.S and tracks cam.detail.look.S; both
        # empties are keyed per sample by bake_targets.py from the compiler's subject track (motion.subject_track).
        pos_e = bpy.data.objects.new("cam.detail.pos.S", None)
        look_e = bpy.data.objects.new("cam.detail.look.S", None)
        for e in (pos_e, look_e):
            bpy.context.scene.collection.objects.link(e)
            e.empty_display_size = 0.03
        pos_e.location = Vector(cams["external"]["position_m"])
        look_e.location = Vector(cams["external"]["look_at_m"])
        c = det.constraints.new("COPY_LOCATION"); c.name = "follow_S"; c.target = pos_e
        tr = det.constraints.new("TRACK_TO"); tr.name = "track_S"; tr.target = look_e
        tr.track_axis, tr.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
        rigs = {"S": (pos_e, look_e)}
    else:
        hand = bpy.data.objects[cams["detail"]["follow"]]                  # the followed hand (IK_hand.R by config)
        off = Vector(cams["detail"]["offset_m"])
        loff = Vector(cams["detail"]["look_offset_m"])
        # optional per-hand offsets for the LEFT hand (offset_L_m / look_offset_L_m); default: the same offset for both
        # hands, i.e. the camera stays on the front-right side, where neither the body nor the microwave door (which
        # swings to -X) gets between the lens and the active hand
        off_L = Vector(cams["detail"].get("offset_L_m", off))
        loff_L = Vector(cams["detail"].get("look_offset_L_m", loff))
        rigs = {}
    for side, target_name, o, lo in (() if subject_mode else (("R", controls_json["arm"]["R"]["target"], off, loff),
                                                               ("L", controls_json["arm"]["L"]["target"], off_L, loff_L))):
        tgt = bpy.data.objects[target_name]
        pos_e = bpy.data.objects.new(f"cam.detail.pos.{side}", None)
        look_e = bpy.data.objects.new(f"cam.detail.look.{side}", None)
        for e, offset in ((pos_e, o), (look_e, lo)):
            bpy.context.scene.collection.objects.link(e)
            e.empty_display_size = 0.03
            e.location = offset                                        # use_offset adds the owner's own location
            c = e.constraints.new("COPY_LOCATION")
            c.target = tgt
            c.use_offset = True
        rigs[side] = (pos_e, look_e)
    for side, (pos_e, look_e) in ({} if subject_mode else rigs).items():
        c = det.constraints.new("COPY_LOCATION")
        c.name = f"follow_{side}"
        c.target = pos_e
        c.influence = 1.0 if side == "R" else 0.0
        t = det.constraints.new("TRACK_TO")
        t.name = f"track_{side}"
        t.target = look_e
        t.track_axis, t.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
        t.influence = 1.0 if side == "R" else 0.0
    look = rigs["S" if subject_mode else "R"][1]
    scene.camera = ext
    bpy.context.view_layer.update()

    # Pinch contact points (grips.yaml contact_point: pinch_center): pose the fingers with the grip's curl at rest, record the
    # midpoint of the index and thumb tips per hand (world), restore the rest pose. motion._contact_offset places THIS point on the
    # anchor instead of the straight index tip (which left a curled pinch 8-9 cm short of a knob, 2026-10-12).
    pinch_contacts = {"R": {}, "L": {}}
    bend, curl_max = controls_json["finger_bend"], controls_json["finger_curl_max_rad"]
    for gname, g in r.get("pinch_grips", {}).items():
        for s in ("R", "L"):
            saved = {}
            for finger in ("thumb", "index", "middle", "ring", "pinky"):
                spec = bend[s]["thumb"] if finger == "thumb" else bend[s]["index"]
                axis_i = "XYZ".index(spec["axis"])
                for j, b in enumerate(rig_json[s]["fingers"][finger]):
                    pb = rig.pose.bones[b]
                    saved[b] = (pb.rotation_mode, tuple(pb.rotation_euler), tuple(pb.rotation_quaternion))
                    pb.rotation_mode = "XYZ"
                    rot = [0.0, 0.0, 0.0]
                    rot[axis_i] = spec["sign"] * float(g["curl"].get(finger, 0.0)) * curl_max[finger][j]
                    if finger == "thumb" and j == 0:
                        other = [i for i in range(3) if i != axis_i and i != 1][0] if axis_i != 1 else 0
                        rot[other] = -spec["sign"] * float(g.get("thumb_abduction_rad", 0.0))
                    pb.rotation_euler = rot
            bpy.context.view_layer.update()
            tip = rig.matrix_world @ rig.pose.bones[rig_json["fingertip_bones"][f"index.{s}"]].tail
            thumb = rig.matrix_world @ rig.pose.bones[rig_json["fingertip_bones"][f"thumb.{s}"]].tail
            pinch_contacts[s][gname] = list((tip + thumb) / 2)
            for b, (mode, eul, quat) in saved.items():
                pb = rig.pose.bones[b]
                pb.rotation_mode = mode
                pb.rotation_euler = eul
                pb.rotation_quaternion = quat
            bpy.context.view_layer.update()
    if pinch_contacts["R"]:
        print(f"[assemble_scene] pinch contacts measured for {sorted(pinch_contacts['R'])} (both hands)")

    info = {"scene_id": r["scene_id"], "device_id": r["device_id"], "fps": r["fps"],
            "device_root": root.name, "device_world_matrix": [list(row) for row in root.matrix_world],
            "human_place": place.name, "human_world_matrix": [list(row) for row in place.matrix_world],
            "armature_object": rig.name, "controls_root": controls.name,
            "cameras": {"external": ext.name, "ego": ego.name, "detail": det.name, **fixed},
            "camera_config": cams,                                        # the scene yaml's cameras block (the compiler reads detail.mode)
            "ego_hide_objects": [n for n in cams["ego"].get("hide_objects", []) if n in bpy.data.objects],
            "props_world": {p["id"]: {"object": p["object"], "world_pos": list(prop_objs[p["id"]].matrix_world.translation),
                                      "world_quat": list(prop_objs[p["id"]].matrix_world.to_quaternion()),
                                      "grasps_world": p["grasps_world"], "bbox": p["bbox"], "mass_kg": p["mass_kg"],
                                      "place_contact": p["place_contact"], "variant_of": p.get("variant_of")} for p in r.get("props", [])},
            "ego_camera_world_matrix_rest": [list(row) for row in ego.matrix_world],
            "shoulder_R_world": list(rig.matrix_world @ rig.pose.bones[rig_json["R"]["upperarm"][0]].head),
            "hand_target_R_world_rest": list(hand.matrix_world.translation),
            "hand_target_R_quat_rest": list(hand.matrix_world.to_quaternion()),
            "hand_target_L_world_rest": list(bpy.data.objects[controls_json["arm"]["L"]["target"]].matrix_world.translation),
            "hand_target_L_quat_rest": list(bpy.data.objects[controls_json["arm"]["L"]["target"]].matrix_world.to_quaternion()),
            # fingertip / palm reference points at rest (world), used to convert fingertip goals into IK targets
            "fingertip_index_R_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["fingertip_bones"]["index.R"]].tail),
            "fingertip_thumb_R_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["fingertip_bones"]["thumb.R"]].tail),
            "wrist_R_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["R"]["wrist"]].head),
            # hand frame axes at rest (world): forward = wrist → middle-finger base, across = index base → pinky base
            "hand_R_forward_world_rest": list((rig.matrix_world @ rig.pose.bones[rig_json["R"]["fingers"]["middle"][0]].head
                                               - rig.matrix_world @ rig.pose.bones[rig_json["R"]["wrist"]].head).normalized()),
            "hand_R_across_world_rest": list((rig.matrix_world @ rig.pose.bones[rig_json["R"]["fingers"]["pinky"][0]].head
                                              - rig.matrix_world @ rig.pose.bones[rig_json["R"]["fingers"]["index"][0]].head).normalized()),
            "spine_base_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["spine"][-1]].head),
            # spine bones from the base up to the one that carries the clavicles: bake_targets.py pitches each by spine_pitch/N, and
            # motion.shoulder_estimate follows that chain
            "spine_chain_world_rest": [[list(rig.matrix_world @ rig.pose.bones[b].head), list(rig.matrix_world @ rig.pose.bones[b].tail)]
                                       for b in reversed(rig_json["spine"])],
            # left hand (mirror of the right-hand exports)
            "shoulder_L_world": list(rig.matrix_world @ rig.pose.bones[rig_json["L"]["upperarm"][0]].head),
            "arm_length_L_m": sum(rig_json["bone_lengths_m"][b] for b in rig_json["L"]["upperarm"] + rig_json["L"]["lowerarm"]),
            "fingertip_index_L_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["fingertip_bones"]["index.L"]].tail),
            "palm_L_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["L"]["fingers"]["middle"][0]].head),
            "hand_L_forward_world_rest": list((rig.matrix_world @ rig.pose.bones[rig_json["L"]["fingers"]["middle"][0]].head
                                               - rig.matrix_world @ rig.pose.bones[rig_json["L"]["wrist"]].head).normalized()),
            "hand_L_across_world_rest": list((rig.matrix_world @ rig.pose.bones[rig_json["L"]["fingers"]["pinky"][0]].head
                                              - rig.matrix_world @ rig.pose.bones[rig_json["L"]["fingers"]["index"][0]].head).normalized()),
            "device_bbox_world": {"min": list(root.matrix_world @ Vector(dev["bbox"]["min"])),
                                  "max": list(root.matrix_world @ Vector(dev["bbox"]["max"]))},
            "palm_R_world_rest": list(rig.matrix_world @ rig.pose.bones[rig_json["R"]["fingers"]["middle"][0]].head),
            "arm_length_R_m": sum(rig_json["bone_lengths_m"][b] for b in rig_json["R"]["upperarm"] + rig_json["R"]["lowerarm"]),
            "head_world_rest": list(rig.matrix_world @ head.head),
            "look_target_world_rest": list(bpy.data.objects[controls_json["head"]["target"]].matrix_world.translation),
            "pinch_contacts": pinch_contacts,
            "anchors_world": dev["anchors_world"], "pivots_world": dev["pivots_world"],
            "device_objects": sorted(o.name for o in dev_objs), "human_objects": sorted(o.name for o in hum_objs)}
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.scene_json).write_text(json.dumps(info, indent=1))
    print(f"[assemble_scene] saved {a.out_blend}; shoulder_R={[round(v, 3) for v in info['shoulder_R_world']]} "
          f"hand_R_rest={[round(v, 3) for v in info['hand_target_R_world_rest']]}")
    if a.still:
        out = Path(a.still)
        out.mkdir(parents=True, exist_ok=True)
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 24
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = True
        scene.render.resolution_percentage = 100
        for name, cam, res in (("external", ext, (640, 360)), ("ego", ego, (640, 360)), ("detail", det, (640, 480))):
            scene.camera = cam
            scene.render.resolution_x, scene.render.resolution_y = res
            scene.render.filepath = str(out / f"{name}.png")
            bpy.ops.render.render(write_still=True)
            print(f"[assemble_scene] still {scene.render.filepath}", flush=True)
        scene.camera = ext


main()
