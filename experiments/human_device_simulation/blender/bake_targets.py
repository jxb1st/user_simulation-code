"""Apply compiled motion targets to the assembled scene and export the kinematic hand proxies.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/bake_targets.py -- \
      --scene-blend <scene.blend> --targets <run/targets> --rig-json … --controls-json … \
      --out-blend <run/scene_targets.blend> --proxies <run/proxies.npz> [--stills <dir> --still-times 3.4,4.6,6.0]

Channels written (owner = authored targets): IK_hand.R/L location + rotation (quaternion, world), finger phalanx
rotations (curl × per-phalanx max about the detected bend axis; thumb abduction about the proximal thumb's second
axis), LOOK_target location, root bone location (lean root offset), spine pitch distributed over the spine chain,
device pivots for kinematic / assisted / motor tracks (NaN = physics-owned → left at rest here).
Keyframes are placed at every control sample (fractional frames on the 30 fps timeline) so the IK solution at a
control sample equals the authored target. Proxies are read back by evaluating the rig at each control sample.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def keyframe_world_transform(obj, pos, quat_wxyz, frame):
    obj.rotation_mode = "QUATERNION"
    obj.matrix_world = Matrix.Translation(Vector(pos)) @ Quaternion(quat_wxyz).to_matrix().to_4x4()
    obj.keyframe_insert("location", frame=frame)
    obj.keyframe_insert("rotation_quaternion", frame=frame)


IPO_INT = {"CONSTANT": 0, "LINEAR": 1, "BEZIER": 2}      # Blender's BEZT_IPO_* values, for foreach_set on the enum


def set_interpolation(fc, interpolation):
    """Every key of the F-curve: one foreach_set instead of a Python loop (each kp.interpolation assignment recalculates the whole
    curve's handles, so the loop is O(keys²)); verified by reading one key back."""
    n = len(fc.keyframe_points)
    if n == 0:
        return
    fc.keyframe_points.foreach_set("interpolation", [IPO_INT[interpolation]] * n)
    if fc.keyframe_points[0].interpolation != interpolation or fc.keyframe_points[-1].interpolation != interpolation:
        raise RuntimeError(f"foreach_set interpolation did not take on {fc.data_path}[{fc.array_index}]: {fc.keyframe_points[0].interpolation}")


class Keys:
    """Dense keys written in bulk. Blender's keyframe_insert is O(keys) per call, so keying every control sample one by one is
    O(n²) and a 140 s prefix took 12 min (coffee_user_simulation, 2026-11-17). Here every channel's samples are collected, the
    channel is created by ONE keyframe_insert (so actions, slots and groups are what Blender makes of them), and the remaining
    keys are appended with keyframe_points.add + foreach_set; the result evaluates like the per-sample insertion (same frames,
    same values, LINEAR)."""

    def __init__(self):
        self.tracks = {}      # (owner id, data_path) → {"owner": struct, "frames": [...], "values": [[...], ...]}

    @staticmethod
    def _ident(owner):
        """A stable identity: Blender hands out a fresh Python wrapper for `rig.pose.bones[name]` on every access, so id(owner)
        would make every sample its own track (the 2026-11-17 diagnosis: thousands of one-sample channels)."""
        if isinstance(owner, bpy.types.ID):
            return (owner.name, "")
        return (owner.id_data.name, owner.path_from_id())

    def add(self, owner, data_path, frame, values):
        key = (self._ident(owner), data_path)
        tr = self.tracks.get(key)
        if tr is None:
            tr = self.tracks[key] = {"owner": owner, "path": data_path, "frames": [], "values": []}
        tr["frames"].append(float(frame)); tr["values"].append([float(v) for v in values])

    def write(self, interpolation="LINEAR"):
        t_w = time.perf_counter()
        n_tr = len(self.tracks)
        for tr in self.tracks.values():
            owner, path = tr["owner"], tr["path"]
            frames = np.asarray(tr["frames"], dtype=float); vals = np.asarray(tr["values"], dtype=float)
            n, dims = vals.shape
            # the property must hold the first sample when the channel is created
            dbg = os.environ.get("BAKE_TARGETS_DEBUG")
            if dbg:
                print(f"[bake_targets]   > {getattr(owner, 'name', owner)}.{path}: {n} samples × {dims}", flush=True)
            setattr(owner, path, vals[0].tolist() if dims > 1 else float(vals[0, 0]))
            t_i0 = time.perf_counter()
            owner.keyframe_insert(path, frame=frames[0])
            t_ins = time.perf_counter() - t_i0
            if dbg:
                print(f"[bake_targets]     inserted first key in {t_ins:.2f} s", flush=True)
            id_data = owner.id_data
            full_path = owner.path_from_id(path) if hasattr(owner, "path_from_id") and owner is not id_data else path
            action = id_data.animation_data.action
            t_ch = time.perf_counter()
            for i in range(dims):
                fc = action.fcurves.find(full_path, index=i)
                if fc is None:
                    raise RuntimeError(f"no fcurve for {id_data.name}.{full_path}[{i}] after keyframe_insert")
                # keyframe_insert semantics on a channel that may already hold keys (the scene's rest keys): a sample at an existing
                # frame replaces that key, every other sample is added; the merged list is written sorted in one go
                existing = {}
                for kp in fc.keyframe_points:
                    existing[round(float(kp.co[0]), 6)] = float(kp.co[1])
                for fr, v in zip(frames, vals[:, i]):
                    existing[round(float(fr), 6)] = float(v)
                merged = np.array(sorted(existing.items()), dtype=float)
                cur = len(fc.keyframe_points)
                if dbg:
                    print(f"[bake_targets]     [{i}] existing {cur} keys → merged {merged.shape[0]}; adding", flush=True)
                if merged.shape[0] > cur:
                    fc.keyframe_points.add(merged.shape[0] - cur)
                elif merged.shape[0] < cur:
                    raise RuntimeError(f"{id_data.name}.{full_path}[{i}]: {cur} keys present, {merged.shape[0]} after merging — cannot shrink in place")
                if dbg:
                    print(f"[bake_targets]     [{i}] added; foreach_set co", flush=True)
                fc.keyframe_points.foreach_set("co", merged.ravel())
                if dbg:
                    print(f"[bake_targets]     [{i}] co set; interpolation", flush=True)
                set_interpolation(fc, interpolation)
                if dbg:
                    print(f"[bake_targets]     [{i}] interpolation set; update", flush=True)
                fc.update()
                if dbg:
                    print(f"[bake_targets]     [{i}] done", flush=True)
            if time.perf_counter() - t_ch > 1.0:
                print(f"[bake_targets]   {id_data.name}.{full_path}: {n} keys × {dims} in {time.perf_counter() - t_ch:.1f} s (insert {t_ins:.2f} s)", flush=True)
        print(f"[bake_targets] wrote {n_tr} channels in {time.perf_counter() - t_w:.1f} s", flush=True)


def spine_axes(rig, bm, right_world):
    """Per spine bone: the world lateral axis expressed in the bone's rest-local frame (pitch axis)."""
    out = {}
    for name in bm["spine"]:
        m = (rig.matrix_world @ rig.pose.bones[name].bone.matrix_local).to_3x3()
        out[name] = (m.inverted() @ right_world).normalized()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-blend", required=True)
    ap.add_argument("--targets", required=True, help="prefix of targets.npz/.json")
    ap.add_argument("--rig-json", required=True)
    ap.add_argument("--controls-json", required=True)
    ap.add_argument("--scene-json", required=True, help="scene.json written by assemble_scene.py (pivot objects)")
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--proxies", required=True)
    ap.add_argument("--stills", default=None)
    ap.add_argument("--still-times", default="")
    ap.add_argument("--still-camera", default="cam.detail")
    a = parse_script_args(ap)

    bpy.ops.wm.open_mainfile(filepath=str(Path(a.scene_blend).resolve()))
    scene = bpy.context.scene
    fps = scene.render.fps
    z = np.load(Path(a.targets).with_suffix(".npz"))
    meta = json.loads(Path(a.targets).with_suffix(".json").read_text())
    bm = json.loads(Path(a.rig_json).read_text())
    controls = json.loads(Path(a.controls_json).read_text())
    rig = bpy.data.objects[bm["armature_object"]]
    hz = meta["meta"]["control_hz"]
    t = z["t"]
    n = len(t)
    n_frames = int(np.ceil(t[-1] * fps)) + 1
    scene.frame_start, scene.frame_end = 0, n_frames - 1

    hand = {s: bpy.data.objects[controls["arm"][s]["target"]] for s in ("L", "R")}
    look = bpy.data.objects[controls["head"]["target"]]
    root_pb = rig.pose.bones[bm["root"]]
    root_local = (rig.matrix_world @ root_pb.bone.matrix_local).to_3x3().inverted()
    facing = (rig.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
    right = facing.cross(Vector((0, 0, 1))).normalized()
    sp_axes = spine_axes(rig, bm, right)
    for name in bm["spine"]:
        rig.pose.bones[name].rotation_mode = "QUATERNION"
    for s in ("L", "R"):
        for chain in bm[s]["fingers"].values():
            for b in chain:
                rig.pose.bones[b].rotation_mode = "XYZ"

    # Device pivots for authored tracks (kinematic / assisted / motor). NaN samples are physics-owned and left alone
    # here (bake_run.py writes them from the measured state). Pivot objects come from scene.json (pivots_world).
    scene_info = json.loads(Path(a.scene_json).read_text())
    for key in z.files:
        if not key.startswith("dev."):
            continue
        part, track = key[4:], z[key]
        authored = ~np.isnan(track)
        if not np.any(authored & (np.nan_to_num(track) != 0.0)):
            continue
        info = scene_info["pivots_world"][part]
        piv = bpy.data.objects[info["pivot_object"]]
        rest = Matrix([list(piv["rest_basis"][i * 4:(i + 1) * 4]) for i in range(4)])
        piv.rotation_mode = "QUATERNION"
        keys = Keys()
        for k in np.flatnonzero(authored):
            v = float(track[k])
            delta = Matrix.Rotation(v, 4, "Z") if info["joint_type"] == "hinge" else Matrix.Translation((0.0, 0.0, v))
            piv.matrix_basis = rest @ delta
            f = float(t[k] * fps)
            keys.add(piv, "location", f, piv.location); keys.add(piv, "rotation_quaternion", f, piv.rotation_quaternion)
        keys.write()
        print(f"[bake_targets] device track {part}: {int(authored.sum())} authored samples → {piv.name}")

    # Props: keyed from the planned world pose (prop.<id>, derived from the grasping hand while attached; the attach/
    # detach events in targets.json record the ownership switches). Keys at every control sample, linear.
    for key in z.files:
        if not key.startswith("prop."):
            continue
        pid, track = key[5:], z[key]
        info = scene_info["props_world"][pid]
        obj = bpy.data.objects[info["object"]]
        obj.rotation_mode = "QUATERNION"
        keys = Keys()
        for k in range(n):
            f = float(t[k] * fps)
            obj.matrix_world = Matrix.Translation(Vector(track[k, :3])) @ Quaternion(track[k, 3:]).to_matrix().to_4x4()
            keys.add(obj, "location", f, obj.location); keys.add(obj, "rotation_quaternion", f, obj.rotation_quaternion)
        keys.write()
        moved = float(np.linalg.norm(track[-1, :3] - track[0, :3]))
        print(f"[bake_targets] prop {pid}: keyed {n} samples → {obj.name} (net displacement {moved:.3f} m)")

    curl_max = controls["finger_curl_max_rad"]
    bend = controls["finger_bend"]
    keys = Keys()
    t_c = time.perf_counter()
    for k in range(n):
        f = float(t[k] * fps)
        for side, pos_key, quat_key in (("R", "hand_R_pos", "hand_R_quat"), ("L", "hand_L_pos", "hand_L_quat")):
            h = hand[side]
            h.rotation_mode = "QUATERNION"
            h.matrix_world = Matrix.Translation(Vector(z[pos_key][k])) @ Quaternion(z[quat_key][k]).to_matrix().to_4x4()
            keys.add(h, "location", f, h.location); keys.add(h, "rotation_quaternion", f, h.rotation_quaternion)
        look.matrix_world = Matrix.Translation(Vector(z["look_pos"][k]))
        keys.add(look, "location", f, look.location)
        root_pb.location = root_local @ Vector(z["root_offset"][k])
        keys.add(root_pb, "location", f, root_pb.location)
        pitch = float(z["spine_pitch"][k]) / len(bm["spine"])
        for name in bm["spine"]:
            pb = rig.pose.bones[name]
            pb.rotation_quaternion = Quaternion(sp_axes[name], -pitch)
            keys.add(pb, "rotation_quaternion", f, pb.rotation_quaternion)
        for s, curl_key, abd_key in (("R", "curl_R", "thumb_abd_R"), ("L", "curl_L", "thumb_abd_L")):
            curls = z[curl_key][k]
            for fi, finger in enumerate(FINGERS):
                spec = bend[s]["thumb"] if finger == "thumb" else bend[s]["index"]
                axis_i = "XYZ".index(spec["axis"])
                for j, b in enumerate(bm[s]["fingers"][finger]):
                    pb = rig.pose.bones[b]
                    rot = [0.0, 0.0, 0.0]
                    rot[axis_i] = spec["sign"] * float(curls[fi]) * curl_max[finger][j]
                    if finger == "thumb" and j == 0:
                        # abduction (opposition sweep) about the proximal thumb's other in-plane axis
                        other = [i for i in range(3) if i != axis_i and i != 1][0] if axis_i != 1 else 0
                        rot[other] = -spec["sign"] * float(z[abd_key][k])
                    pb.rotation_euler = rot
                    keys.add(pb, "rotation_euler", f, rot)
    print(f"[bake_targets] body samples collected in {time.perf_counter() - t_c:.1f} s ({n} samples)", flush=True)
    keys.write()                                   # linear interpolation between control samples (keys are dense; avoids Bezier overshoot)

    # Detail camera: switch its follow/track constraints to the hand that is active in each step (0.3 s crossfade)
    det = bpy.data.objects.get("cam.detail")
    if det is not None and "follow_L" in det.constraints:
        step_events = sorted([e for e in meta["events"] if e.get("type") == "step" and e.get("hand") in ("left", "right")],
                             key=lambda e: e["t_start"])
        current = "R"
        switches = [(0.0, "R")]
        for e in step_events:
            side = "R" if e["hand"] == "right" else "L"
            if side != current:
                switches.append((e["t_start"], side))
                current = side
        fade = 0.3 * fps
        for i, (t_sw, side) in enumerate(switches):
            f = t_sw * fps
            for s in ("R", "L"):
                for cname in (f"follow_{s}", f"track_{s}"):
                    c = det.constraints[cname]
                    if i > 0:
                        c.influence = 1.0 if switches[i - 1][1] == s else 0.0
                        c.keyframe_insert("influence", frame=max(0.0, f - fade))
                    c.influence = 1.0 if side == s else 0.0
                    c.keyframe_insert("influence", frame=f)
        print(f"[bake_targets] detail camera follows: {[(round(t, 2), s) for t, s in switches]}")

    # Effect close-up (subject mode, 2026-10-19): key the camera's position and look empties from the compiler's track
    if det is not None and "follow_S" in det.constraints and "cam_pos" in z.files:
        cam_pos, cam_look = z["cam_pos"], z["cam_look"]
        for name, track in (("cam.detail.pos.S", cam_pos), ("cam.detail.look.S", cam_look)):
            e = bpy.data.objects[name]
            for k in range(n):
                e.location = Vector(track[k])
                e.keyframe_insert("location", frame=float(t[k] * fps))
            for fc in e.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
        moved = float(np.linalg.norm(np.diff(cam_pos, axis=0), axis=1).sum())
        print(f"[bake_targets] effect close-up camera: {n} samples keyed, path length {moved:.2f} m")

    # First-person gaze (2026-10-21): key the ego camera's look empty from the compiler's gaze stream (motion.ego_look_track)
    ego_look = bpy.data.objects.get("cam.ego.look")
    if ego_look is not None:
        if "ego_look" not in z.files:
            raise KeyError("the scene's cam.ego tracks cam.ego.look but targets.npz carries no ego_look stream; re-compile the sequence")
        track = z["ego_look"]
        for k in range(n):
            ego_look.location = Vector(track[k])
            ego_look.keyframe_insert("location", frame=float(t[k] * fps))
        for fc in ego_look.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        moved = float(np.linalg.norm(np.diff(track, axis=0), axis=1).sum())
        print(f"[bake_targets] first-person gaze: {n} samples keyed → cam.ego.look (path length {moved:.2f} m)")
    elif "ego_look" in z.files:
        print("[bake_targets] targets carry an ego_look stream but this scene has no cam.ego.look (built before 2026-10-21): "
              "cam.ego keeps its fixed pitch; rebuild the scene to track the gaze")

    # Proxies: evaluate the rig at every control sample
    tip_idx = bm["fingertip_bones"]
    names = {"index_tip": tip_idx["index.R"], "thumb_tip": tip_idx["thumb.R"], "middle_tip": tip_idx["middle.R"]}
    rec = {k: np.zeros((n, 3)) for k in ("index_tip", "thumb_tip", "middle_tip", "palm", "wrist_pos", "hand_target_pos",
                                        "index_tip_L", "wrist_pos_L", "index_dir", "index_dir_L")}
    rec["wrist_quat"] = np.zeros((n, 4))
    for k in range(n):
        f = float(t[k] * fps)
        scene.frame_set(int(np.floor(f)), subframe=float(f - np.floor(f)))
        for key, bname in names.items():
            rec[key][k] = rig.matrix_world @ rig.pose.bones[bname].tail
        ib = rig.pose.bones[names["index_tip"]]
        d = (rig.matrix_world @ ib.tail) - (rig.matrix_world @ ib.head)
        rec["index_dir"][k] = d.normalized()            # unit vector along the distal index phalanx (toward the tip)
        rec["palm"][k] = rig.matrix_world @ rig.pose.bones[bm["R"]["fingers"]["middle"][0]].head
        rec["wrist_pos"][k] = rig.matrix_world @ rig.pose.bones[bm["R"]["wrist"]].head
        rec["wrist_quat"][k] = (rig.matrix_world @ rig.pose.bones[bm["R"]["wrist"]].matrix).to_quaternion()
        rec["hand_target_pos"][k] = hand["R"].matrix_world.translation
        rec["index_tip_L"][k] = rig.matrix_world @ rig.pose.bones[tip_idx["index.L"]].tail
        ibl = rig.pose.bones[tip_idx["index.L"]]
        rec["index_dir_L"][k] = ((rig.matrix_world @ ibl.tail) - (rig.matrix_world @ ibl.head)).normalized()
        rec["wrist_pos_L"][k] = rig.matrix_world @ rig.pose.bones[bm["L"]["wrist"]].head
    np.savez(a.proxies, t=t, control_hz=hz, fps=fps, fingertip_goal=z["fingertip_R_goal"], hand_target_goal=z["hand_R_pos"],
             fingertip_goal_L=z["fingertip_L_goal"], hand_target_goal_L=z["hand_L_pos"], **rec)
    scene.frame_set(0)
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    err = np.linalg.norm(rec["index_tip"] - z["fingertip_R_goal"], axis=1)
    print(f"[bake_targets] {n} control samples, {n_frames} video frames; index tip vs goal: mean {err.mean()*1e3:.2f} mm, "
          f"max {err.max()*1e3:.2f} mm; saved {a.out_blend}, {a.proxies}")

    if a.stills and a.still_times:
        out = Path(a.stills)
        out.mkdir(parents=True, exist_ok=True)
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 24
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = True
        scene.render.resolution_x, scene.render.resolution_y = 640, 480
        scene.render.resolution_percentage = 100
        scene.camera = bpy.data.objects[a.still_camera]
        for ts in a.still_times.split(","):
            fr = float(ts) * fps
            scene.frame_set(int(np.floor(fr)), subframe=float(fr - np.floor(fr)))
            scene.render.filepath = str(out / f"{a.still_camera.replace('cam.', '')}_t{float(ts):05.2f}.png")
            bpy.ops.render.render(write_still=True)
            print(f"[bake_targets] still {scene.render.filepath}", flush=True)


main()
