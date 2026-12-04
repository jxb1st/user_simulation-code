"""Add IK and look/foot controls to the MPFB human rig and record the control layout.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/rig_ik.py -- \
      --blend <human_rig.blend> --rig-json <config/human_rig.json> --out-blend <human_rig_ik.blend> \
      --controls-json <config/human_controls.json>

Controls (world-space empties under the empty `Human.controls`):
  IK_hand.L/R      IK target for the arm chain (4 bones: upperarm01..lowerarm02); the wrist bone copies its rotation
  POLE_elbow.L/R   pole target behind/outside the elbow; pole_angle is solved numerically so the rest pose is unchanged
  LOOK_target      head DAMPED_TRACK target
  FOOT_lock.L/R    IK target for the leg chain (4 bones) with POLE_knee.L/R, keeping the feet planted when the root moves
Finger curl is NOT a driver: the motion layer sets phalanx rotations directly (bend axis/angles recorded here).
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


def new_empty(name, location, parent, size=0.04, display="SPHERE"):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = display
    e.empty_display_size = size
    bpy.context.scene.collection.objects.link(e)
    e.parent = parent
    e.matrix_parent_inverse = Matrix.Identity(4)
    e.location = Vector(location)
    return e


def bone_head_world(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].head


def bone_tail_world(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].tail


def solve_pole_angle(rig, ik_bone, pole_target, probe_bone):
    """Pick the pole_angle (deg, step 5) that keeps the mid-chain bone closest to its rest position."""
    con = next(c for c in rig.pose.bones[ik_bone].constraints if c.type == "IK")
    con.influence = 0.0
    bpy.context.view_layer.update()
    rest = bone_head_world(rig, probe_bone).copy()
    con.influence = 1.0
    best = (None, math.inf)
    for deg in range(-180, 180, 5):
        con.pole_angle = math.radians(deg)
        bpy.context.view_layer.update()
        err = (bone_head_world(rig, probe_bone) - rest).length
        if err < best[1]:
            best = (deg, err)
    con.pole_angle = math.radians(best[0])
    bpy.context.view_layer.update()
    return best


def add_arm_ik(rig, controls, side, bm):
    arm = bm[side]
    tip = arm["lowerarm"][1]                          # lowerarm02: chain tip, its tail = wrist head
    wrist = arm["wrist"]
    target = new_empty(f"IK_hand.{side}", bone_head_world(rig, wrist), controls)
    target.rotation_mode = "QUATERNION"
    # hand orientation control = the wrist bone's rest world orientation
    target.matrix_world = rig.matrix_world @ rig.pose.bones[wrist].matrix
    elbow = bone_head_world(rig, arm["lowerarm"][0])
    shoulder = bone_head_world(rig, arm["upperarm"][0])
    wrist_p = bone_head_world(rig, wrist)
    axis = (wrist_p - shoulder).normalized()
    mid = (shoulder + wrist_p) / 2
    away = (elbow - mid) - (elbow - mid).dot(axis) * axis
    if away.length < 1e-4:                            # straight arm in rest: push the pole backwards (+Y, behind the body)
        away = Vector((0.0, 1.0, 0.0))
    pole = new_empty(f"POLE_elbow.{side}", elbow + away.normalized() * 0.35, controls, size=0.03, display="PLAIN_AXES")
    con = rig.pose.bones[tip].constraints.new("IK")
    con.name = "IK_arm"
    con.target, con.pole_target = target, pole
    con.chain_count = 4
    con.use_tail = True
    con.iterations = 500
    best = solve_pole_angle(rig, tip, pole, arm["lowerarm"][0])
    rot = rig.pose.bones[wrist].constraints.new("COPY_ROTATION")
    rot.name = "COPY_ROT_hand"
    rot.target = target
    rot.target_space = rot.owner_space = "WORLD"
    return {"target": target.name, "pole": pole.name, "ik_bone": tip, "chain_count": 4,
            "pole_angle_deg": best[0], "pole_residual_m": round(best[1], 6), "wrist_copy_rotation": wrist}


def add_leg_ik(rig, controls, side, bm):
    leg = bm[side]
    tip = leg["lowerleg"][1]
    foot = leg["foot"]
    target = new_empty(f"FOOT_lock.{side}", bone_head_world(rig, foot), controls, size=0.03, display="CUBE")
    knee = bone_head_world(rig, leg["lowerleg"][0])
    pole = new_empty(f"POLE_knee.{side}", knee + Vector((0.0, -0.4, 0.0)), controls, size=0.03, display="PLAIN_AXES")
    con = rig.pose.bones[tip].constraints.new("IK")
    con.name = "IK_leg"
    con.target, con.pole_target = target, pole
    con.chain_count = 4
    con.use_tail = True
    con.iterations = 500
    best = solve_pole_angle(rig, tip, pole, leg["lowerleg"][0])
    return {"target": target.name, "pole": pole.name, "ik_bone": tip, "chain_count": 4,
            "pole_angle_deg": best[0], "pole_residual_m": round(best[1], 6)}


def add_head_track(rig, controls, bm, facing):
    head = bm["head"]
    pb = rig.pose.bones[head]
    look = new_empty("LOOK_target", bone_head_world(rig, head) + Vector(facing) * 1.5, controls, size=0.05, display="CONE")
    # choose the bone-local axis closest to the facing direction (head bone points up: Y)
    m = (rig.matrix_world @ pb.matrix).to_3x3()
    cands = {"TRACK_X": m.col[0], "TRACK_Y": m.col[1], "TRACK_Z": m.col[2],
             "TRACK_NEGATIVE_X": -m.col[0], "TRACK_NEGATIVE_Y": -m.col[1], "TRACK_NEGATIVE_Z": -m.col[2]}
    track = max(cands, key=lambda k: cands[k].normalized().dot(Vector(facing)))
    con = pb.constraints.new("DAMPED_TRACK")
    con.name = "LOOK"
    con.target = look
    con.track_axis = track
    con.influence = 0.6                                # partial: keep the neck natural
    return {"target": look.name, "bone": head, "track_axis": track, "influence": 0.6}


def finger_bend_axis(rig, bm):
    """Per side and finger: which local axis/sign of the proximal phalanx flexes the finger.
    Fingers: flexion = fingertip moves toward the wrist (closing the hand). Thumb: opposition = thumb tip moves toward
    the pinky MCP (finger5-1 head), which is what a grasp needs; detected separately for L and R (mirrored rigs)."""
    results = {}
    for side in ("L", "R"):
        wrist = bone_head_world(rig, bm[side]["wrist"])
        pinky_mcp = bone_head_world(rig, bm[side]["fingers"]["pinky"][0]).copy()
        results[side] = {}
        for finger_name in ("index", "thumb"):
            chain = bm[side]["fingers"][finger_name]
            pb = rig.pose.bones[chain[0]]
            tip_bone = chain[2]
            pb.rotation_mode = "XYZ"
            base = bone_tail_world(rig, tip_bone).copy()
            ref = pinky_mcp if finger_name == "thumb" else wrist
            best = None
            for axis_i, label in ((0, "X"), (2, "Z"), (1, "Y")):
                for sign in (1, -1):
                    pb.rotation_euler = (0.0, 0.0, 0.0)
                    pb.rotation_euler[axis_i] = sign * 0.8
                    bpy.context.view_layer.update()
                    tip = bone_tail_world(rig, tip_bone)
                    closer = (base - ref).length - (tip - ref).length    # positive = moved toward the reference
                    if best is None or closer > best[2]:
                        best = (label, sign, closer)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            bpy.context.view_layer.update()
            results[side][finger_name] = {"axis": best[0], "sign": best[1], "gain_m": round(best[2], 4),
                                          "metric": "thumb tip → pinky MCP" if finger_name == "thumb" else "tip → wrist"}
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--rig-json", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--controls-json", required=True)
    a = parse_script_args(ap)
    bpy.ops.wm.open_mainfile(filepath=str(Path(a.blend).resolve()))
    bm = json.loads(Path(a.rig_json).read_text())
    rig = bpy.data.objects[bm["armature_object"]]
    facing = {"-Y": (0.0, -1.0, 0.0), "+Y": (0.0, 1.0, 0.0)}[bm["facing_world"]]
    bpy.context.view_layer.update()
    controls = bpy.data.objects.new("Human.controls", None)
    bpy.context.scene.collection.objects.link(controls)
    out = {"armature_object": rig.name, "controls_root": controls.name, "facing_world": bm["facing_world"],
           "arm": {}, "leg": {}}
    for side in ("L", "R"):
        out["arm"][side] = add_arm_ik(rig, controls, side, bm)
        out["leg"][side] = add_leg_ik(rig, controls, side, bm)
    out["head"] = add_head_track(rig, controls, bm, facing)
    out["finger_bend"] = finger_bend_axis(rig, bm)
    out["finger_curl_max_rad"] = {"thumb": [0.5, 0.6, 0.6], "index": [1.2, 1.3, 0.9], "middle": [1.25, 1.35, 0.9],
                                  "ring": [1.25, 1.35, 0.9], "pinky": [1.2, 1.3, 0.9]}   # project defaults, tuned in M2
    # pose-mode rotation modes for direct finger control
    for side in ("L", "R"):
        for chain in bm[side]["fingers"].values():
            for b in chain:
                rig.pose.bones[b].rotation_mode = "XYZ"
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.controls_json).write_text(json.dumps(out, indent=1))
    print("[rig_ik] arm poles:", {s: (out["arm"][s]["pole_angle_deg"], out["arm"][s]["pole_residual_m"]) for s in "LR"})
    print("[rig_ik] leg poles:", {s: (out["leg"][s]["pole_angle_deg"], out["leg"][s]["pole_residual_m"]) for s in "LR"})
    print("[rig_ik] head track:", out["head"]["track_axis"], "finger bend:", out["finger_bend"])
    print(f"[rig_ik] saved {a.out_blend} and {a.controls_json}")


main()
