"""Gate C rig tests: reach / grasp / press / release poses with measurements and review renders, both hands.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/test_rig.py -- \
      --blend <human_rig_ik.blend> --rig-json <config/human_rig.json> --controls-json <config/human_controls.json> \
      --out-dir <outputs/.../rig_tests> [--engine CYCLES --device CPU --samples 16] [--no-render] [--sides R,L]

Writes <out-dir>/rig_tests.json (machine results only; human/agent review notes belong in rig_tests_review.json,
which this script never writes). Checks per pose: wrist-to-target error, elbow on the pole side AND a minimum elbow
flexion (no straight-arm stretch), bone-length drift, planted-foot displacement (one pose translates the root to make
the foot lock do real work), clothing-follow ratio (fails when no clothing vertex is near the wrist). Thresholds from
spec 13.1: wrist ≤ 5 mm, foot ≤ 10 mm.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402

THRESH = {"wrist_error_m": 0.005, "foot_displacement_m": 0.010, "bone_length_drift_m": 0.001,
          "clothing_follow_ratio": (0.5, 1.5), "clothing_wrist_distance_m": 0.10, "elbow_min_flexion_deg": 12.0}


def head_w(rig, b):
    return rig.matrix_world @ rig.pose.bones[b].head


def tail_w(rig, b):
    return rig.matrix_world @ rig.pose.bones[b].tail


def set_curl(rig, bm, controls, side, curls):
    """curls: {finger: 0..1}; rotates the three phalanges about the side-specific detected bend axis."""
    bend = controls["finger_bend"][side]
    for finger, chain in bm[side]["fingers"].items():
        c = curls.get(finger, 0.0)
        spec = bend["thumb"] if finger == "thumb" else bend["index"]
        axis_i = "XYZ".index(spec["axis"])
        for k, b in enumerate(chain):
            pb = rig.pose.bones[b]
            pb.rotation_mode = "XYZ"
            rot = [0.0, 0.0, 0.0]
            rot[axis_i] = spec["sign"] * c * controls["finger_curl_max_rad"][finger][k]
            pb.rotation_euler = rot


def clothing_probe(rig, bm, side):
    """(mesh name, vertex index) of clothing vertices within 6 cm of the wrist in the rest pose."""
    wrist = head_w(rig, bm[side]["wrist"])
    deps = bpy.context.evaluated_depsgraph_get()
    picked = []
    for name in bm["clothes"]:
        ev = bpy.data.objects[name].evaluated_get(deps)
        for v in ev.data.vertices:
            if ((ev.matrix_world @ v.co) - wrist).length < 0.06:
                picked.append((name, v.index))
    return picked


def clothing_positions(picked):
    deps = bpy.context.evaluated_depsgraph_get()
    return [bpy.data.objects[n].evaluated_get(deps).matrix_world @ bpy.data.objects[n].evaluated_get(deps).data.vertices[i].co
            for n, i in picked]


def bone_lengths(rig):
    return {b.name: (rig.matrix_world @ b.tail - rig.matrix_world @ b.head).length for b in rig.pose.bones}


def elbow_flexion_deg(rig, bm, side):
    s, e, w = head_w(rig, bm[side]["upperarm"][0]), head_w(rig, bm[side]["lowerarm"][0]), head_w(rig, bm[side]["wrist"])
    a, b = (s - e), (w - e)
    cosang = max(-1.0, min(1.0, a.dot(b) / (a.length * b.length)))
    return 180.0 - math.degrees(math.acos(cosang))         # 0 = straight arm


def measure(rig, bm, controls, side, target, rest, picked):
    bpy.context.view_layer.update()
    wrist = head_w(rig, bm[side]["wrist"])
    shoulder = head_w(rig, bm[side]["upperarm"][0])
    elbow = head_w(rig, bm[side]["lowerarm"][0])
    pole = bpy.data.objects[controls["arm"][side]["pole"]].matrix_world.translation
    axis = (wrist - shoulder)
    axis = axis.normalized() if axis.length > 1e-6 else Vector((0, 0, 1))
    mid = (shoulder + wrist) / 2
    elbow_off = (elbow - mid) - (elbow - mid).dot(axis) * axis
    pole_off = (pole - mid) - (pole - mid).dot(axis) * axis
    lengths = bone_lengths(rig)
    drift = max(abs(lengths[k] - rest["lengths"][k]) for k in lengths)
    feet = max((head_w(rig, bm[s]["foot"]) - rest["feet"][s]).length for s in ("L", "R"))
    cloth = clothing_positions(picked)
    moved = [(p - r).length for p, r in zip(cloth, rest["cloth"])]
    wrist_move = (wrist - rest["wrist"]).length
    ratio = (sum(moved) / len(moved) / wrist_move) if (moved and wrist_move > 0.01) else None
    far = max((p - wrist).length for p in cloth) if cloth else None
    flex = elbow_flexion_deg(rig, bm, side)
    pole_side = (elbow_off.normalized().dot(pole_off.normalized())
                 if elbow_off.length > 1e-4 and pole_off.length > 1e-4 else None)
    m = {"wrist_error_m": round((wrist - target).length, 5), "elbow_pole_side": round(pole_side, 3) if pole_side is not None else None,
         "elbow_flexion_deg": round(flex, 2), "bone_length_drift_m": round(drift, 6), "foot_displacement_m": round(feet, 5),
         "clothing_follow_ratio": round(ratio, 3) if ratio is not None else None,
         "clothing_wrist_distance_m": round(far, 4) if far is not None else None,
         "clothing_probe_vertices": len(picked), "arm_reach_m": round((wrist - shoulder).length, 4)}
    checks = {"wrist": m["wrist_error_m"] <= THRESH["wrist_error_m"],
              "elbow_pole_side": pole_side is not None and pole_side > 0,
              "elbow_flexion": flex >= THRESH["elbow_min_flexion_deg"],
              "bone_length": m["bone_length_drift_m"] <= THRESH["bone_length_drift_m"],
              "feet": m["foot_displacement_m"] <= THRESH["foot_displacement_m"],
              "clothing": (wrist_move <= 0.01) or (ratio is not None and far is not None and
                                                   THRESH["clothing_follow_ratio"][0] <= ratio <= THRESH["clothing_follow_ratio"][1]
                                                   and far <= THRESH["clothing_wrist_distance_m"])}
    if not picked:
        checks["clothing"] = False                            # no clothing near the wrist = cannot verify = fail
    m["checks"] = checks
    m["pass"] = all(checks.values())
    return m


def setup_render(scene, a):
    scene.render.engine = a.engine
    scene.render.resolution_x, scene.render.resolution_y = 480, 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if a.engine == "CYCLES":
        scene.cycles.samples = a.samples
        scene.cycles.use_denoising = True
        scene.cycles.device = a.device
    else:
        scene.eevee.taa_render_samples = a.samples
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.35, 0.37, 0.4, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.8
    bpy.ops.object.light_add(type="AREA", location=(-1.2, -2.2, 2.6))
    k = bpy.context.active_object
    k.data.energy, k.data.size = 500, 2.5
    k.rotation_euler = (math.radians(50), 0, math.radians(-25))
    bpy.ops.object.light_add(type="SUN", location=(0, 0, 5))
    s = bpy.context.active_object
    s.data.energy = 1.2
    s.rotation_euler = (math.radians(35), math.radians(-20), math.radians(40))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.lens = 50
    scene.camera = cam
    return cam


def aim(cam, loc, target):
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--rig-json", required=True)
    ap.add_argument("--controls-json", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engine", default="CYCLES", choices=["CYCLES", "BLENDER_EEVEE_NEXT"])
    ap.add_argument("--device", default="CPU", choices=["CPU", "GPU"])
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--sides", default="R,L")
    a = parse_script_args(ap)
    bpy.ops.wm.open_mainfile(filepath=str(Path(a.blend).resolve()))
    bm = json.loads(Path(a.rig_json).read_text())
    controls = json.loads(Path(a.controls_json).read_text())
    rig = bpy.data.objects[bm["armature_object"]]
    facing = Vector({"-Y": (0, -1, 0), "+Y": (0, 1, 0)}[bm["facing_world"]])
    right = facing.cross(Vector((0, 0, 1)))                   # subject's right = forward × up
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bpy.context.view_layer.update()
    rest = {"lengths": bone_lengths(rig), "feet": {s: head_w(rig, bm[s]["foot"]).copy() for s in ("L", "R")}}
    root_pb = rig.pose.bones[bm["root"]]
    look = bpy.data.objects[controls["head"]["target"]]
    cam = None if a.no_render else setup_render(bpy.context.scene, a)
    results = {}
    for side in a.sides.split(","):
        lateral = right if side == "R" else -right
        target_obj = bpy.data.objects[controls["arm"][side]["target"]]
        rest_side = dict(rest, wrist=head_w(rig, bm[side]["wrist"]).copy())
        picked = clothing_probe(rig, bm, side)
        rest_side["cloth"] = clothing_positions(picked)
        shoulder = head_w(rig, bm[side]["upperarm"][0]).copy()
        rest_target = target_obj.matrix_world.translation.copy()
        rest_quat = target_obj.matrix_world.to_quaternion()
        fwd_rest = (tail_w(rig, bm[side]["wrist"]) - head_w(rig, bm[side]["wrist"])).normalized()
        reach_quat = fwd_rest.rotation_difference(facing) @ rest_quat
        grasp_curl = {"thumb": 0.7, "index": 0.8, "middle": 0.85, "ring": 0.9, "pinky": 0.9}
        press_curl = {"thumb": 0.5, "index": 0.0, "middle": 0.9, "ring": 0.95, "pinky": 1.0}
        poses = {
            "neutral": {"target": rest_target, "quat": rest_quat, "curl": {}, "root": Vector((0, 0, 0))},
            "reach_forward": {"target": shoulder + facing * 0.45 + Vector((0, 0, -0.05)), "quat": reach_quat, "curl": {}, "root": Vector((0, 0, 0))},
            "reach_down": {"target": shoulder + facing * 0.32 + Vector((0, 0, -0.38)), "quat": reach_quat, "curl": {}, "root": Vector((0, 0, 0))},
            "reach_side_up": {"target": shoulder + facing * 0.35 + lateral * 0.12 + Vector((0, 0, 0.12)), "quat": reach_quat, "curl": {}, "root": Vector((0, 0, 0))},
            "grasp": {"target": shoulder + facing * 0.45 + Vector((0, 0, -0.05)), "quat": reach_quat, "curl": grasp_curl, "root": Vector((0, 0, 0))},
            "press": {"target": shoulder + facing * 0.45, "quat": reach_quat, "curl": press_curl, "root": Vector((0, 0, 0))},
            "lean": {"target": shoulder + facing * 0.50 + Vector((0, 0, -0.10)), "quat": reach_quat, "curl": press_curl,
                     "root": facing * 0.05 - Vector((0, 0, 0.04))},   # pelvis moved: the foot locks must hold the feet
            "release": {"target": shoulder + facing * 0.40 + Vector((0, 0, -0.05)), "quat": reach_quat, "curl": {}, "root": Vector((0, 0, 0))},
        }
        for name, p in poses.items():
            # pose-bone location is expressed in the bone's rest frame: convert the world offset
            root_pb.location = (rig.matrix_world @ root_pb.bone.matrix_local).to_3x3().inverted() @ p["root"]
            target_obj.matrix_world = Matrix.Translation(p["target"]) @ p["quat"].to_matrix().to_4x4()
            look.matrix_world = Matrix.Translation(p["target"] + facing * 0.2)
            set_curl(rig, bm, controls, side, p["curl"])
            bpy.context.view_layer.update()
            key = f"{side}.{name}"
            results[key] = measure(rig, bm, controls, side, p["target"], rest_side, picked)
            results[key]["target_m"] = [round(v, 4) for v in p["target"]]
            results[key]["root_offset_m"] = [round(v, 4) for v in p["root"]]
            print(f"[test_rig] {key}: " + ", ".join(f"{k}={v}" for k, v in results[key].items() if k not in ("checks", "target_m", "root_offset_m")), flush=True)
            if cam is not None:
                scene = bpy.context.scene
                centre = Vector((0, 0, 0.95))
                for view, loc in (("front", centre + facing * 3.2 + Vector((0, 0, 0.3))),
                                  ("three_quarter", centre + facing * 2.6 + lateral * 1.8 + Vector((0, 0, 0.5)))):
                    aim(cam, loc, centre)
                    scene.render.filepath = str(out / f"{key}_{view}.png")
                    bpy.ops.render.render(write_still=True)
                if name in ("grasp", "press", "reach_forward"):
                    wrist = head_w(rig, bm[side]["wrist"])
                    aim(cam, wrist + facing * 0.45 + lateral * 0.25 + Vector((0, 0, 0.15)), wrist + facing * 0.05)
                    scene.render.resolution_x, scene.render.resolution_y = 640, 480
                    scene.render.filepath = str(out / f"{key}_hand.png")
                    bpy.ops.render.render(write_still=True)
                    scene.render.resolution_x, scene.render.resolution_y = 480, 640
        # reset this side
        root_pb.location = (0, 0, 0)
        target_obj.matrix_world = Matrix.Translation(rest_target) @ rest_quat.to_matrix().to_4x4()
        set_curl(rig, bm, controls, side, {})
        bpy.context.view_layer.update()
    summary = {"thresholds": THRESH, "sides": a.sides.split(","), "poses": results,
               "pass": all(r["pass"] for r in results.values()),
               "note": "machine checks only; visual review notes live in rig_tests_review.json"}
    (out / "rig_tests.json").write_text(json.dumps(summary, indent=1))
    print(f"[test_rig] pass={summary['pass']} → {out / 'rig_tests.json'}")


main()
