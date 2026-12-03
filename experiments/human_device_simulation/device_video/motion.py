"""Sequence compiler: action primitives → 100 Hz control targets for the IK rig (both hands), fingers, gaze, torso
lean, device joint tracks and prop poses, with explicit channel ownership, attachment events and planned events
(spec Stage D).

Targets are the *authored* side of the single-writer rule: during a `contact_dynamics` step the device joint track is
NaN (owner = physics) and the fingertip goal is what drives the MuJoCo proxy; during `assisted_grasp` steps the part or
prop follows the authored track/hand and the attachment is recorded. Nothing here touches Blender.
"""
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml
from scipy.spatial.transform import Rotation as R, Slerp

from device_video import display as display_mod
from device_video import fx as fx_mod, scene as scene_mod, transforms as T
from device_video.paths import CONFIG_DIR, resolve

OWNER_NONE, OWNER_KINEMATIC, OWNER_ASSISTED, OWNER_PHYSICS, OWNER_MOTOR, OWNER_EFFECT = 0, 1, 2, 3, 4, 5
MECHANISM_CODE = {"kinematic": OWNER_KINEMATIC, "assisted_grasp": OWNER_ASSISTED, "contact_dynamics": OWNER_PHYSICS,
                  "device_motor": OWNER_MOTOR, "illustrative_effect": OWNER_EFFECT}
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
HANDS = {"right": "R", "left": "L"}
REACH_FRACTION = 0.93            # usable fraction of the straight-arm length (keeps a bent elbow). 2026-10-18: shoulder_estimate now
                                 # follows the rig's distributed spine pitch (the old single-pivot model overshot by up to 7 cm, which
                                 # is why 0.92 -> 0.90 on 2026-10-11 and the lean limits grew); Blender's IK reaches 0.94 of the arm
                                 # with no error, 0.93 keeps the elbow bent (~45°)
MAX_PITCH, MAX_DROP, MAX_SHIFT = 0.45, 0.13, 0.12   # lean limits: torso pitch (rad), root drop = knee bend (m), forward shift (m).
# MAX_SHIFT 0.05 -> 0.12 on 2026-10-11: the induction range's far-right touch keys were 4 mm beyond the IK's reach with the shoulder
# estimate at its limit; a 12 cm hip shift forward (feet fixed) is a normal reach posture.
# MAX_DROP 0.08 -> 0.13 on 2026-10-09: the microwave_v2 panel keys at 0.94 m need a 13 cm knee bend from the stance that clears the
# door sweep (reach scan in claude_tasks/human_device_simulation/findings.md); earlier runs are baked and unaffected.
ATTACH_PROXIMITY_M = 0.02
IK_REACH_FRACTION = 0.94         # what Blender's IK reaches with no error (see REACH_FRACTION): the bound of _check_reach, which checks samples
                                 # moved after their lean was planned at REACH_FRACTION (a twist), so a 1-2 mm overshoot of the plan is no refusal


class OutOfReach(ValueError):
    """A target the arm cannot reach: the lean solver finds no lean that brings it within reach, or the hand misses a prop's grasp
    pose when attaching (the IK miss of a target at the reach limit). reach_error catches only this."""
LOCK_TWIST_RAD = {"group_locked": 0.8}  # seat → the yaw a prop is turned by when it locks in (the pick_place twist of a lock, −it to unlock):
                                         # the one table the lock path (semantic.families._move_prop) and a start state at the seat (seated_quat) use
LOCK_LIFT_M = 0.015                      # plan 3 Task 1 review (Important 3): a lock comes in this far under the seat and rises into it; an unlock
                                         # drops this far out of it (the lock / unlock carry used to rise 8 cm up through the group head)
LOCK_PULL_OUT_M = 0.12                   # … and goes straight in / out along the seat's −Y line over this distance at that low height: the ruling's
                                         # ≥ 10 cm, and the portafilter's basket rim (0.034 behind its origin) then clears the machine's front
                                         # (device bbox min y 0.127, the alcove's 2 cm pillars) before it turns sideways toward home
INSIDE_HAND_FRONT_M = 0.10               # the `inside` carry (to / from a place inside the device bbox) moves the hand sideways this far in front
                                         # of the device front (bbox min y) …
INSIDE_FRONT_CLEAR_M = 0.01              # … unless, on a device in PROP_PLANNED_INSIDE_DEVICES, that leaves the carried prop less than this in front
                                         # of the front below the device's top (plan 3 Task 2 fix, reviewer probe rev1fix: the portafilter, held
                                         # 0.206 m behind the wrist by its handle, slid sideways at origin y 0.233 — behind the alcove's back wall
                                         # and through its right pillar — to and from hot_water_place, and likewise to cradle_rest / scale_place):
                                         # then the carry is planned for the prop (`_inside_prop_path`), its bbox this far in front while it moves
                                         # sideways
PROP_PLANNED_INSIDE_DEVICES = ("coffee_machine", "linea_classic")   # device_id. Not the induction range (its zones are on the open cooktop: the saucepan's
                                         # body passes over the glass, 0.08 m up) nor the printer (paper_stack_desk → paper_stack_place): their
                                         # hand-planned carries also leave the prop behind the device front, but their published runs must compile
                                         # byte-identically (ruling, plan 3 Task 2). The microwave cavity's carries (mug, bowl) clear it as planned
PALM_CONTACT_GRIPS = ("handle_wrap", "open_palm", "bar_hook", "bar_grip", "knob_grip", "palm_wrap")   # palm_wrap: plan 2 Task 4 (the cloth)


def seated_quat(anchor, anchor_world, home_quat):
    """A prop's orientation (wxyz) when a program's start state puts it at `anchor` (plan 3 Task 1): at a lock seat its home orientation
    turned by the lock twist about the vertical (the portafilter locked in starts at +0.8 rad, as a lock move leaves it); at a twist seat
    (an anchor with `twist_rad`, the hopper seat) the seat's own rotation; elsewhere its home orientation."""
    if anchor in LOCK_TWIST_RAD:
        rz = R.from_rotvec([0.0, 0.0, LOCK_TWIST_RAD[anchor]])
        return np.asarray(T.quat_scipy_to_wxyz((rz * _rot(home_quat)).as_quat()), float)
    if "twist_rad" in anchor_world:
        return np.asarray(anchor_world["rotation_wxyz"], float)
    return np.asarray(home_quat, float)


def min_jerk(u):
    u = np.clip(np.asarray(u, dtype=float), 0.0, 1.0)
    return 10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5


@dataclass
class Targets:
    t: np.ndarray
    hand_R_pos: np.ndarray
    hand_R_quat: np.ndarray
    hand_L_pos: np.ndarray
    hand_L_quat: np.ndarray
    curl_R: np.ndarray
    thumb_abd_R: np.ndarray
    curl_L: np.ndarray
    thumb_abd_L: np.ndarray
    look_pos: np.ndarray
    root_offset: np.ndarray
    spine_pitch: np.ndarray
    fingertip_R_goal: np.ndarray
    fingertip_L_goal: np.ndarray
    contact_goal_R: np.ndarray
    contact_goal_L: np.ndarray
    device_tracks: dict
    prop_tracks: dict
    ownership: dict
    events: list
    total_s: float
    meta: dict = field(default_factory=dict)
    cam_pos: np.ndarray = None          # effect close-up camera track (subject mode), (N, 3) world, or None
    cam_look: np.ndarray = None
    ego_look: np.ndarray = None         # first-person gaze stream (the point cam.ego looks at), (N, 3) world, or None

    ARRAYS = ("t", "hand_R_pos", "hand_R_quat", "hand_L_pos", "hand_L_quat", "curl_R", "thumb_abd_R", "curl_L",
              "thumb_abd_L", "look_pos", "root_offset", "spine_pitch", "fingertip_R_goal", "fingertip_L_goal",
              "contact_goal_R", "contact_goal_L")

    def save(self, prefix):
        prefix = Path(prefix)
        prefix.parent.mkdir(parents=True, exist_ok=True)
        arrays = {k: getattr(self, k) for k in self.ARRAYS}
        arrays.update({f"dev.{k}": v for k, v in self.device_tracks.items()})
        arrays.update({f"prop.{k}": v for k, v in self.prop_tracks.items()})
        arrays.update({f"own.{k}": v for k, v in self.ownership.items()})
        if self.cam_pos is not None:
            arrays["cam_pos"], arrays["cam_look"] = self.cam_pos, self.cam_look
        if self.ego_look is not None:
            arrays["ego_look"] = self.ego_look
        np.savez(prefix.with_suffix(".npz"), **arrays)
        prefix.with_suffix(".json").write_text(json.dumps({"events": self.events, "total_s": self.total_s,
                                                           "meta": self.meta}, indent=1))
        schema = {"quaternion_order": "wxyz", "units": {"pos": "m", "angle": "rad", "time": "s"}, "frame": "world",
                  "sample_time": "index / control_hz", "control_hz": self.meta.get("control_hz"),
                  "arrays": {k: {"shape": list(v.shape), "dtype": str(v.dtype)} for k, v in arrays.items()},
                  "prop_tracks": "prop.<id>: (N, 7) planned world pose [x y z w qx qy qz] (bottom-centre origin)",
                  "nan_means": "channel owned by physics for that sample (device tracks)",
                  "ownership_codes": {"none": 0, "kinematic": 1, "assisted_grasp": 2, "contact_dynamics": 3,
                                      "device_motor": 4, "illustrative_effect": 5}}
        Path(str(prefix) + "_schema.json").write_text(json.dumps(schema, indent=1))

    @classmethod
    def load(cls, prefix):
        prefix = Path(prefix)
        z = np.load(prefix.with_suffix(".npz"))
        meta = json.loads(prefix.with_suffix(".json").read_text())
        kw = {k: z[k] for k in cls.ARRAYS}
        return cls(**kw, device_tracks={k[4:]: z[k] for k in z.files if k.startswith("dev.")},
                   prop_tracks={k[5:]: z[k] for k in z.files if k.startswith("prop.")},
                   ownership={k[4:]: z[k] for k in z.files if k.startswith("own.")}, events=meta["events"],
                   total_s=meta["total_s"], meta=meta["meta"],
                   cam_pos=z["cam_pos"] if "cam_pos" in z.files else None, cam_look=z["cam_look"] if "cam_look" in z.files else None,
                   ego_look=z["ego_look"] if "ego_look" in z.files else None)


def load_sequence(name_or_path):
    """A sequence YAML by path, or by name under config/sequences_legacy (the hand-authored step lists kept for tests and the
    gate sequence; every published task is a program under config/programs, expanded by device_video.semantic)."""
    p = Path(name_or_path)
    if not p.exists():
        for folder in ("sequences", "sequences_legacy"):
            cand = CONFIG_DIR / folder / f"{name_or_path}.yaml"
            if cand.exists():
                p = cand
                break
        else:
            raise FileNotFoundError(f"no sequence {name_or_path!r}: not a path and not under config/sequences_legacy/")
    with open(p) as f:
        return yaml.safe_load(f)


def load_inputs(sequence_name, scene_dir):
    seq = load_sequence(sequence_name)
    scene_info = json.loads((Path(scene_dir) / "scene.json").read_text())
    return (seq, *scene_inputs(seq["scene"], scene_info))


_SCENE_INPUTS = {}


def scene_inputs(scene_name, scene_info):
    """What compile_sequence needs besides the sequence: the scene info with the scene's usable arm fraction (human.reach_fraction,
    the value its runs were validated with), the device, the rig, the controls and the grips (all but the scene info cached per scene)."""
    if scene_name not in _SCENE_INPUTS:
        sc, device = scene_mod.load(scene_name)
        from device_video.paths import load_project_config
        cfg = load_project_config()
        rig = json.loads(resolve(cfg["assets"]["human_rig_json"]).read_text())
        controls = json.loads(resolve(cfg["assets"]["human_controls_json"]).read_text())
        with open(CONFIG_DIR / "grips.yaml") as f:
            grips = yaml.safe_load(f)["grips"]
        _SCENE_INPUTS[scene_name] = (float(sc["human"].get("reach_fraction", REACH_FRACTION)), device, rig, controls, grips)
    fraction, device, rig, controls, grips = _SCENE_INPUTS[scene_name]
    scene_info["reach_fraction"] = fraction
    return scene_info, device, rig, controls, grips


def reach_error(steps, scene_name, scene_info, initial_at=None):
    """Compile `steps` on their own (the hands from rest, the props at their homes or at `initial_at`) and return the executor's
    out-of-reach message, or None when every target is within reach: a plan-time reach check with the compile as the authority."""
    seq = {"sequence_id": "reach_probe", "seed": 1, "scene": scene_name, "control_hz": 100, "settle_s": 0.15,
           "steps": [dict(s) for s in steps], "initial_at": dict(initial_at or {})}
    try:
        compile_sequence(seq, *scene_inputs(scene_name, scene_info))
    except OutOfReach as e:
        return str(e)
    except Exception as e:                                                   # a compile fault is a bug, never a refusal
        raise RuntimeError(f"reach probe of step(s) {[s['id'] for s in steps]} failed: {e}") from e
    return None


# ---------------------------------------------------------------- geometry helpers

def _human_axes(scene_info):
    m = np.asarray(scene_info["human_world_matrix"], dtype=float)
    facing = m[:3, :3] @ np.array([0.0, -1.0, 0.0])          # MPFB faces -Y in its own frame
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(facing, up)
    return facing / np.linalg.norm(facing), up, right / np.linalg.norm(right)


def shoulder_estimate(scene_info, root_offset, spine_pitch, side="R"):
    """Shoulder position for a torso lean. blender/bake_targets.py spreads spine_pitch evenly over the N spine bones, so bone i pivots
    by i*pitch/N about the lateral axis at its own head and the shoulder (carried by the top bone) travels far less than a single
    pivot at the spine base would move it: 7 cm less at 0.43 rad on the MPFB rig (2026-10-18, measured in Blender)."""
    facing, up, right = _human_axes(scene_info)
    try:
        chain = scene_info["spine_chain_world_rest"]        # [[head, tail], ...] from the spine base up to the bone that carries the clavicles
    except KeyError:
        raise KeyError("scene.json has no spine_chain_world_rest: rebuild the scene (python -m device_video build --scene <scene>) with the "
                       "current blender/assemble_scene.py") from None
    shoulder = np.asarray(scene_info[f"shoulder_{side}_world"], dtype=float)
    n = len(chain)
    pos = np.asarray(chain[0][0], dtype=float)
    for i, (head, tail) in enumerate(chain):
        rot = R.from_rotvec(right * (-float(spine_pitch) * (i + 1) / n))
        seg = (np.asarray(tail, float) - np.asarray(head, float)) if i < n - 1 else (shoulder - np.asarray(head, float))
        pos = pos + rot.apply(seg)
    return pos + np.asarray(root_offset, dtype=float)


def _rot(q):
    return R.from_quat(T.quat_wxyz_to_scipy(q))


def _hand_frame(scene_info, side):
    """Local (hand-target frame) forward/palm axes and contact-point offsets, from the rest pose."""
    q_rest = np.asarray(scene_info[f"hand_target_{side}_quat_rest"], dtype=float)
    rot_rest = _rot(q_rest)
    fwd = np.asarray(scene_info[f"hand_{side}_forward_world_rest"], dtype=float)
    across = np.asarray(scene_info[f"hand_{side}_across_world_rest"], dtype=float)
    palm = np.cross(fwd, across)
    palm /= np.linalg.norm(palm)
    origin = np.asarray(scene_info[f"hand_target_{side}_world_rest"], dtype=float)
    tip = np.asarray(scene_info[f"fingertip_index_{side}_world_rest"]) - origin
    palm_c = np.asarray(scene_info[f"palm_{side}_world_rest"]) - origin + palm * 0.015   # just in front of the palm skin
    # measured pinch centres per grip (assemble_scene poses the grip's curl at rest): the contact point of pinch grips
    pinch_local = {g: rot_rest.inv().apply(np.asarray(p, float) - origin) for g, p in scene_info.get("pinch_contacts", {}).get(side, {}).items()}
    return {"fwd_local": rot_rest.inv().apply(fwd), "palm_local": rot_rest.inv().apply(palm),
            "tip_local": rot_rest.inv().apply(tip), "palm_point_local": rot_rest.inv().apply(palm_c),
            "pinch_local": pinch_local, "q_rest": q_rest, "pos_rest": origin}


def _orientation_from_spec(spec, anchor, scene_info):
    facing, up, right = _human_axes(scene_info)
    n = np.asarray(anchor.get("normal", anchor.get("approach_dir", -facing)), dtype=float)
    appr = np.asarray(anchor.get("approach_dir", n), dtype=float)
    table = {"-normal": -n, "normal": n, "up": up, "down": -up, "left": -right, "right": right,
             "-approach_dir": -appr, "approach_dir": appr, "handle_axis_down": -np.asarray(anchor.get("handle_axis", up), dtype=float),
             "handle_axis_up": np.asarray(anchor.get("handle_axis", up), dtype=float), "facing": facing}
    f = table[spec["forward"]]
    p = table[spec["palm"]]
    f = f / np.linalg.norm(f)
    p = p - np.dot(p, f) * f
    if np.linalg.norm(p) < 1e-6:
        raise ValueError(f"grip orientation {spec} is degenerate for anchor {anchor.get('name')}")
    return f, p / np.linalg.norm(p)


def _hand_quat_for(f_world, p_world, frame):
    rot, _ = R.align_vectors([f_world, p_world], [frame["fwd_local"], frame["palm_local"]])
    return T.quat_scipy_to_wxyz(rot.as_quat())


def _contact_offset(frame, grip_name):
    if grip_name in frame["pinch_local"]:
        return frame["pinch_local"][grip_name]
    return frame["palm_point_local"] if grip_name in PALM_CONTACT_GRIPS else frame["tip_local"]


def _ik_pos_from_contact(goal, quat, frame, grip_name):
    return np.asarray(goal, dtype=float) - _rot(quat).apply(_contact_offset(frame, grip_name))


def _point_from_ik(pos, quat, offset_local):
    return np.asarray(pos, dtype=float) + _rot(quat).apply(offset_local)


def anchor_on_part(scene_info, anchor_name, part_name, q):
    """Anchor (position/directions) moved with its part's joint at value q (hinge: rad about the pivot axis; slide: m)."""
    a = scene_info["anchors_world"][anchor_name]
    piv = scene_info["pivots_world"][part_name]
    pivot, axis = np.asarray(piv["pivot"], float), np.asarray(piv["axis"], float)
    out = {"name": anchor_name}
    if piv["joint_type"] == "hinge":
        rot = R.from_rotvec(axis * float(q))
        out["position"] = (pivot + rot.apply(np.asarray(a["position"], float) - pivot)).tolist()
        for key in ("normal", "approach_dir", "handle_axis"):
            if key in a:
                out[key] = rot.apply(np.asarray(a[key], float)).tolist()
        out["rotation"] = T.quat_scipy_to_wxyz(rot.as_quat()).tolist()
    else:
        out["position"] = (np.asarray(a["position"], float) + axis * float(q)).tolist()
        for key in ("normal", "approach_dir", "handle_axis"):
            if key in a:
                out[key] = list(a[key])
        out["rotation"] = [1.0, 0.0, 0.0, 0.0]
    for key in ("grip_template", "parent_part", "approach_distance_m"):
        if key in a:
            out[key] = a[key]
    return out


def _solve_lean(scene_info, target_pos, side):
    """Smallest torso lean (spine pitch, root drop/shift) that brings the IK target within reach; ValueError if none."""
    facing, up, right = _human_axes(scene_info)
    arm_len = float(scene_info[f"arm_length_{side}_m"])
    fraction = float(scene_info.get("reach_fraction", REACH_FRACTION))
    limit = fraction * arm_len
    best = None
    for drop in np.arange(0.0, MAX_DROP + 1e-9, 0.01):
        for shift in np.arange(0.0, MAX_SHIFT + 1e-9, 0.01):
            for pitch in np.arange(0.0, MAX_PITCH + 1e-9, 0.01):
                root = facing * shift - up * drop
                d = np.linalg.norm(np.asarray(target_pos) - shoulder_estimate(scene_info, root, pitch, side))
                if d <= limit:
                    return root, float(pitch), float(d)
                if best is None or d < best:
                    best = d
    raise OutOfReach(f"target {np.round(target_pos, 3).tolist()} is out of reach of the {side} arm: best shoulder distance "
                     f"{best:.3f} m > {limit:.3f} m (= {fraction} × arm {arm_len:.3f} m) even with the maximum lean")


def _slerp(q0, q1, u):
    q1 = np.asarray(q1, float)
    if np.dot(q0, q1) < 0:
        q1 = -q1
    s = Slerp([0.0, 1.0], R.from_quat([T.quat_wxyz_to_scipy(q0), T.quat_wxyz_to_scipy(q1)]))
    return np.array([T.quat_scipy_to_wxyz(r.as_quat()) for r in s(np.clip(u, 0, 1))])


def _segment_path(waypoints, n):
    """Positions along a polyline with min-jerk timing per segment (time ∝ segment length)."""
    wps = [np.asarray(w, float) for w in waypoints]
    lengths = np.array([np.linalg.norm(b - a) for a, b in zip(wps, wps[1:])])
    if lengths.sum() < 1e-9:
        return np.tile(wps[0], (n, 1))
    cum = np.concatenate([[0.0], np.cumsum(lengths)]) / lengths.sum()
    u = np.linspace(0, 1, n)
    out = np.zeros((n, 3))
    for i, (a, b) in enumerate(zip(wps, wps[1:])):
        mask = (u >= cum[i]) & (u <= cum[i + 1] + 1e-12)
        local = (u[mask] - cum[i]) / max(1e-9, cum[i + 1] - cum[i])
        out[mask] = a + (b - a) * min_jerk(local)[:, None]
    return out


# ---------------------------------------------------------------- held-prop sub-motions (use_tool / handle_prop)
# Each takes (params, n samples spanning motion_s, motion_s) and returns (offsets (n, 3) of the prop's contact point from the motion
# centre, yaw (n,) in rad about world Z through it); the offsets are zero at both ends, so the motion starts and ends at the centre.

def _motion_stroke(p, n, motion_s):
    """`strokes` back-and-forth passes (out to +length_m/2 and back to -length_m/2 each) along the world `axis`, centred."""
    axis = np.asarray(p["axis"], float)
    if np.linalg.norm(axis) < 1e-9 or int(p["strokes"]) < 1:
        raise ValueError(f"stroke needs a non-zero axis and strokes >= 1 (got {p})")
    h = axis / np.linalg.norm(axis) * float(p["length_m"]) / 2
    return _segment_path([np.zeros(3)] + [h, -h] * int(p["strokes"]) + [np.zeros(3)], n), np.zeros(n)


def _motion_circle(p, n, motion_s, ramp=0.15):
    """stir / swirl: `turns` horizontal circles of radius_m about the centre; the radius eases in and out over the first and last
    `ramp` of the motion so the path starts and ends at the centre."""
    u = np.linspace(0.0, 1.0, n)
    rho = float(p["radius_m"]) * min_jerk(u / ramp) * min_jerk((1.0 - u) / ramp)
    th = 2 * np.pi * float(p["turns"]) * min_jerk(u)
    return np.stack([rho * np.cos(th), rho * np.sin(th), np.zeros(n)], axis=1), np.zeros(n)


def press_ramp_s(p, motion_s):
    """press_down's descent (= its ascent) time: the two split what hold_s leaves of motion_s."""
    hold = float(p["hold_s"])
    ramp = (motion_s - hold) / 2
    if ramp <= 0:
        raise ValueError(f"press_down motion_s {motion_s} leaves no time to move around hold_s {hold}")
    return ramp


def _motion_press_down(p, n, motion_s):
    """Down by depth_m, hold hold_s, back up; the descent and the ascent split the rest of motion_s (press_ramp_s)."""
    ramp = press_ramp_s(p, motion_s)
    t = np.linspace(0.0, motion_s, n)
    z = -float(p["depth_m"]) * min_jerk(t / ramp) * min_jerk((motion_s - t) / ramp)
    return np.stack([np.zeros(n), np.zeros(n), z], axis=1), np.zeros(n)


def _motion_twist(p, n, motion_s):
    """Turn by angle_rad about world Z through the centre; the prop is still turned at the end of the motion."""
    return np.zeros((n, 3)), float(p["angle_rad"]) * min_jerk(np.linspace(0.0, 1.0, n))


def _motion_tap(p, n, motion_s):
    """`taps` lifts by lift_m and back down onto the surface."""
    up = np.array([0.0, 0.0, float(p["lift_m"])])
    return _segment_path([np.zeros(3)] + [up, np.zeros(3)] * int(p["taps"]), n), np.zeros(n)


WRAP_GRIPS = ("handle_wrap", "bar_grip", "bar_hook", "knob_grip", "palm_wrap")   # grips whose fingers wrap what they hold


def wrap_curl_scale(grasp):
    """How much more (a thin handle) or less (a wide body) than the template the fingers curl for a wrap grip: 1.25 − 10·radius_m in
    [0.8, 1.2] (4 mm → 1.2, 20 mm → 1.05, 38 mm → 0.87); 1.0 without a radius or for a non-wrap grip (coffee_sim_realism Task 7)."""
    if not grasp or grasp.get("radius_m") is None or grasp.get("grip_template") not in WRAP_GRIPS:
        return 1.0
    return float(np.clip(1.25 - 10.0 * float(grasp["radius_m"]), 0.8, 1.2))


def grip_curl(grips, name, grasp=None):
    """(curl per finger in [0, 1], thumb abduction) of grip template `name`, the curl scaled by the grasp's radius for wrap grips."""
    g = grips[name]
    curl = np.array([g["curl"][f] for f in FINGERS], float) * (wrap_curl_scale(grasp) if name in WRAP_GRIPS else 1.0)
    return np.clip(curl, 0.0, 1.0), float(g["thumb_abduction_rad"])


SUB_MOTIONS = {"stroke": _motion_stroke, "stir": _motion_circle, "press_down": _motion_press_down, "twist": _motion_twist,
               "swirl": _motion_circle, "tap": _motion_tap}


# ---------------------------------------------------------------- compiler

CAM_BLEND_S = 0.5


def subject_track(steps, anchor_pos, cfg, t, hand_side=None):
    """The effect close-up camera (2026-10-19): per step the pose for its `subject` anchor — `cfg["poses"][anchor]`, else
    `cfg["default"][subject_kind]` — as (offset_m, look_offset_m) from the subject's position, the x offset on the acting
    hand's own side (+x for the right hand, mirrored for the left; cfg["avoid"] keeps the lens out of the body); held over the step, min-jerk blend over
    CAM_BLEND_S at a change; a step without a subject keeps the previous pose; before the first subject the first pose holds;
    of several subjects starting at one time (an overlap look_at and the step it runs alongside) the last one is used.
    anchor_pos: {anchor: (3,)} or a callable(step) -> (3,). Returns (cam_pos (n, 3), cam_look (n, 3))."""
    resolve = anchor_pos if callable(anchor_pos) else (lambda step: np.asarray(anchor_pos[step["subject"]], float))
    poses, defaults, avoid = cfg.get("poses") or {}, cfg.get("default") or {}, cfg.get("avoid")

    def inside(pc):                                              # the body's box: x range at the counter front, any y behind y_max
        return bool(avoid) and avoid["x"][0] <= pc[0] <= avoid["x"][1] and pc[1] <= avoid["y_max"]

    keyed = []                                                   # (t_start, pos, look) at every change
    for s in steps:
        sub = s.get("subject")
        if not sub:
            continue
        spec = poses.get(sub) or defaults.get(s.get("subject_kind"))
        if spec is None:
            raise KeyError(f"camera pose: no pose for subject {sub!r} and no default for kind {s.get('subject_kind')!r}")
        p = np.asarray(resolve(s), float)
        off, loff = np.asarray(spec["offset_m"], float).copy(), np.asarray(spec["look_offset_m"], float).copy()
        side = s.get("hand") or hand_side or "right"
        sign = -1.0 if side == "left" else 1.0                   # the x offset on the acting hand's own (outer) side
        cam = p + off * [sign, 1, 1]
        if inside(cam):                                          # … unless that puts it in the body: then the other side …
            cam = p + off * [-sign, 1, 1]
            if inside(cam):                                      # … and if both sides are in the body, out past the box edge on the free side
                m = float(avoid.get("margin_m", 0.05))
                cam[0] = (avoid["x"][0] - m) if side == "right" else (avoid["x"][1] + m)
        keyed.append((float(s["t_start"]), cam, p + loff * [sign, 1, 1]))
    n = len(t)
    pos, look = np.zeros((n, 3)), np.zeros((n, 3))
    if not keyed:
        return pos, look
    keyed.sort(key=lambda k: k[0])
    last_at = {}                                                 # an overlap look_at shares its t_start with the normal step after it:
    for k in keyed:                                              # the last subject at a start wins, so the boundary blends once, with no jump
        last_at[round(k[0], 6)] = k
    keyed = list(last_at.values())
    cur_p, cur_l = keyed[0][1], keyed[0][2]
    pos[:], look[:] = cur_p, cur_l
    for t0, p1, l1 in keyed[1:]:
        if np.allclose(p1, cur_p) and np.allclose(l1, cur_l):
            continue
        i0 = int(np.searchsorted(t, t0 - 1e-9))
        i1 = int(np.searchsorted(t, t0 + CAM_BLEND_S - 1e-9))
        i1 = max(i1, i0 + 1)
        u = min_jerk(np.linspace(0.0, 1.0, i1 - i0 + 1))[:, None] if i1 < n else min_jerk(np.linspace(0.0, 1.0, n - i0))[:, None]
        seg = slice(i0, i0 + len(u))
        pos[seg] = cur_p + (p1 - cur_p) * u
        look[seg] = cur_l + (l1 - cur_l) * u
        pos[i0 + len(u):], look[i0 + len(u):] = p1, l1
        cur_p, cur_l = p1, l1
    return pos, look


def ego_look_track(steps, resolve, t, rest=None, fallback=None):
    """The first-person gaze (2026-10-21): per sample the point the ego camera looks at, (n, 3) world. Each step with a
    `subject` keys its span: `resolve(step)` gives the subject's position, static (3,) for an anchor or per sample (n, 3) for a
    prop that moves with the hand (the jug being swirled, the cup being carried). Of several subjects starting at one time
    (the overlap look_at glance and the hand step) the last one wins. A step without a subject holds the point where the
    previous one ended (the completion stays in view); a change blends over CAM_BLEND_S (min-jerk) from the point held just
    before it. Before the first subject the stream is `rest` (the scene's `cameras.ego.rest_look_m`), or `fallback` (the
    body's gaze stream `look_pos`) when the scene has no rest point; a sequence without any subject returns `fallback`."""
    n = len(t)
    keyed = {}
    for s in steps:
        if s.get("subject"):
            keyed[round(float(s["t_start"]), 6)] = s                   # the last subject at a start wins
    if not keyed:
        if fallback is None:
            raise ValueError("ego gaze: no step carries a subject and no fallback gaze stream was given")
        return np.array(fallback, float, copy=True)
    if rest is None and fallback is None:
        raise ValueError("ego gaze: give a rest point or the body's gaze stream for the samples before the first subject")
    out = np.array(fallback, float, copy=True) if rest is None else np.tile(np.asarray(rest, float), (n, 1))
    for t0 in sorted(keyed):
        s = keyed[t0]
        p = np.asarray(resolve(s), float)
        i0 = int(np.searchsorted(t, t0 - 1e-9))
        i1 = min(n, int(np.searchsorted(t, float(s["t_end"]) - 1e-9)) + 1)
        if i0 >= n:
            continue
        held = out[i0].copy()                                          # where the gaze was going to be at the start without this step
        if p.ndim == 1:
            out[i0:] = p                                               # held past the step's end until the next subject
        else:
            out[i0:i1] = p[i0:i1]
            out[i1:] = p[i1 - 1]                                       # a moving prop stays where it ended
        j1 = min(n, int(np.searchsorted(t, t0 + CAM_BLEND_S - 1e-9)) + 1)
        u = min_jerk(np.linspace(0.0, 1.0, j1 - i0))[:, None] if j1 - i0 > 1 else np.ones((j1 - i0, 1))
        out[i0:j1] = held + (out[i0:j1] - held) * u
    return out


def _schedule(seq):
    """Assign [t_start, t_end] to every step; `overlap: true` steps run alongside the next normal step."""
    settle = float(seq.get("settle_s", 0.0))
    steps, cursor, pending = [], 0.0, []
    for s in seq["steps"]:
        dur = float(s.get("duration_s", 0.0)) + float(s.get("hold_s", 0.0))
        if s.get("overlap"):
            pending.append((s, dur))
            continue
        if s["action"] in ("reach", "pregrasp"):
            dur += settle
        t0, t1 = cursor, cursor + dur
        for ps, pdur in pending:
            if ps.get("hand") and ps.get("hand") == s.get("hand"):
                raise ValueError(f"steps {ps['id']!r} and {s['id']!r} overlap on the same hand")
            steps.append({**ps, "t_start": t0, "t_end": t0 + pdur, "settle_s": 0.0})
        pending.clear()
        steps.append({**s, "t_start": t0, "t_end": t1, "settle_s": settle if s["action"] in ("reach", "pregrasp") else 0.0})
        cursor = t1
    if pending:
        raise ValueError(f"overlap steps {[p[0]['id'] for p in pending]} have no following step to overlap with")
    # pairwise: no two steps of the same hand may overlap in time, adjacent or not
    by_hand = {}
    for s in steps:
        if s.get("hand"):
            by_hand.setdefault(s["hand"], []).append(s)
    for hand, hs in by_hand.items():
        hs = sorted(hs, key=lambda s: s["t_start"])
        for a, b in zip(hs, hs[1:]):
            if b["t_start"] < a["t_end"] - 1e-9:
                raise ValueError(f"steps {a['id']!r} and {b['id']!r} overlap on the same hand ({hand})")
    return steps, cursor


class _Compiler:
    def __init__(self, seq, scene_info, device, rig, controls, grips):
        self.seq, self.scene, self.device, self.grips = seq, scene_info, device, grips
        self.hz = int(seq.get("control_hz", 100))
        self.steps, self.total = _schedule(seq)
        self.n = int(round(self.total * self.hz)) + 1
        self.t = np.arange(self.n) / self.hz
        n = self.n
        self.frames = {s: _hand_frame(scene_info, s) for s in ("L", "R")}
        for s in ("L", "R"):
            missing = [g for g, spec in grips.items() if spec.get("contact_point") == "pinch_center" and g not in self.frames[s]["pinch_local"]]
            if missing:
                raise KeyError(f"scene.json carries no measured pinch contact for grips {missing}; rebuild the scene (python -m device_video build --scene …)")
        self.hand_pos = {s: np.tile(self.frames[s]["pos_rest"], (n, 1)) for s in ("L", "R")}
        self.hand_quat = {s: np.tile(self.frames[s]["q_rest"], (n, 1)) for s in ("L", "R")}
        self.curl = {s: np.zeros((n, 5)) for s in ("L", "R")}
        self.abd = {s: np.zeros(n) for s in ("L", "R")}
        self.grip_name = {s: ["open"] * n for s in ("L", "R")}
        self.look = np.tile(np.asarray(scene_info["look_target_world_rest"], float), (n, 1))
        self.root = {s: np.zeros((n, 3)) for s in ("L", "R")}
        self.pitch = {s: np.zeros(n) for s in ("L", "R")}
        self.tracks = {name: np.zeros(n) for name, part in device["parts"].items() if part.get("joint_type")}
        self.props = {}
        for pid, p in scene_info.get("props_world", {}).items():
            self.props[pid] = np.tile(np.concatenate([p["world_pos"], p["world_quat"]]), (n, 1))
        for pid, anchor in (seq.get("initial_at") or {}).items():            # a program's initial state: the prop starts at this place
            a = scene_info["anchors_world"][anchor]
            self.props[pid][:, :3] = np.asarray(a["position"], float)
            self.props[pid][:, 3:] = seated_quat(anchor, a, self.props[pid][0, 3:])   # … turned as that seat holds it (locked in: +0.8 rad)
        self.own = {"hand_R": np.full(n, OWNER_KINEMATIC, dtype=np.int8), "hand_L": np.full(n, OWNER_KINEMATIC, dtype=np.int8),
                    "look": np.full(n, OWNER_KINEMATIC, dtype=np.int8), "lean": np.full(n, OWNER_KINEMATIC, dtype=np.int8)}
        self.own.update({f"device.{name}": np.zeros(n, dtype=np.int8) for name in self.tracks})
        self.own.update({f"prop.{pid}": np.zeros(n, dtype=np.int8) for pid in self.props})
        self.attached = {}                       # prop id -> {"side", "offset_pos", "offset_quat"}
        self.active_grasp = {"L": None, "R": None}   # the grasp each hand holds a prop by (its radius scales the wrap grip's curl; Task 7)
        self.events = []

    # ---- helpers
    def idx(self, time_s):
        return int(round(time_s * self.hz))

    def grip_vec(self, name, grasp=None):
        return grip_curl(self.grips, name, grasp)

    def anchor(self, name):
        """Anchor in its current world pose (follows the part's current track value if the anchor sits on a jointed part)."""
        if name in self.scene["anchors_world"]:
            a = self.scene["anchors_world"][name]
            part = a.get("parent_part")
            if part in self.tracks and part in self.scene["pivots_world"]:
                return anchor_on_part(self.scene, name, part, self._current_track(part))
            return dict(a, name=name)
        raise KeyError(f"unknown anchor {name!r}; have {sorted(self.scene['anchors_world'])}")

    def _current_track(self, part):
        v = self.tracks[part][self._cursor] if hasattr(self, "_cursor") else 0.0
        return 0.0 if np.isnan(v) else float(v)

    def prop_grasp(self, prop_id, grasp_name):
        p = self.scene["props_world"][prop_id]
        g = p["grasps_world"][grasp_name]
        pose = self.props[prop_id][self._cursor]
        # the grasp point moves with the prop's current planned pose
        rest_pos, rest_quat = np.asarray(p["world_pos"], float), np.asarray(p["world_quat"], float)
        local = _rot(rest_quat).inv().apply(np.asarray(g["position"], float) - rest_pos)
        pos = pose[:3] + _rot(pose[3:]).apply(local)
        # … and so do its approach direction and handle axis (plan 3 Task 1 debug: the locked-in portafilter, turned +0.8 rad, was
        # gripped along its home handle axis, the bar_grip's fingers 46° off the handle); a prop at its rest orientation keeps them as built
        appr, axis = g["approach_dir"], g.get("handle_axis")
        rel = _rot(pose[3:]) * _rot(rest_quat).inv()
        if rel.magnitude() > 1e-9:
            appr = rel.apply(np.asarray(appr, float)).tolist()
            axis = None if axis is None else rel.apply(np.asarray(axis, float)).tolist()
        return {"name": f"{prop_id}.{grasp_name}", "position": pos.tolist(), "approach_dir": appr,
                "handle_axis": axis, "grip_template": g["grip_template"]}

    def geom_grip(self, grip_name, anchor):
        """The grip that defines hand orientation and contact point: the named grip if it has an orientation,
        else the anchor's grip template, else index_point. (Curl may still come from an 'open'/'relaxed' grip.)"""
        if "orientation" in self.grips[grip_name]:
            return grip_name
        tpl = anchor.get("grip_template")
        if tpl and "orientation" in self.grips.get(tpl, {}):
            return tpl
        return "index_point"

    def hand_goal(self, side, anchor, grip_name, contact_goal):
        geom = self.geom_grip(grip_name, anchor)
        g = self.grips[geom]
        f_w, p_w = _orientation_from_spec(g["orientation"], {k: v for k, v in anchor.items() if v is not None}, self.scene)
        quat = _hand_quat_for(f_w, p_w, self.frames[side])
        pos = _ik_pos_from_contact(contact_goal, quat, self.frames[side], geom)
        return pos, quat

    def fill_from(self, side, i, pos=None, quat=None, c=None, ab=None, grip=None, rt=None, pt=None):
        if pos is not None:
            self.hand_pos[side][i:] = pos
        if quat is not None:
            self.hand_quat[side][i:] = quat
        if c is not None:
            self.curl[side][i:] = c
        if ab is not None:
            self.abd[side][i:] = ab
        if grip is not None:
            for k in range(i, self.n):
                self.grip_name[side][k] = grip
        if rt is not None:
            self.root[side][i:] = rt
        if pt is not None:
            self.pitch[side][i:] = pt

    def move_hand(self, side, i0, i1, pos_goal, quat_goal, grip_name, root_goal, pitch_goal, path=None, grasp=None):
        """Min-jerk transition of the hand channels over [i0, i1]; `path` overrides the straight line. The finger curl of a wrap grip
        follows the grasp's radius (`grasp`, else the hand's active grasp while it holds a prop; coffee_sim_realism Task 7)."""
        p0, q0 = self.hand_pos[side][i0].copy(), self.hand_quat[side][i0].copy()
        c0, ab0 = self.curl[side][i0].copy(), self.abd[side][i0]
        r0, pt0 = self.root[side][i0].copy(), self.pitch[side][i0]
        c_goal, ab_goal = self.grip_vec(grip_name, grasp if grasp is not None else self.active_grasp.get(side))
        k = np.arange(i0, i1 + 1)
        u = min_jerk((k - i0) / max(1, i1 - i0))
        self.hand_pos[side][k] = path if path is not None else p0 + (pos_goal - p0) * u[:, None]
        self.hand_quat[side][k] = _slerp(q0, quat_goal, u)
        self.curl[side][k] = c0 + (c_goal - c0) * u[:, None]
        self.abd[side][k] = ab0 + (ab_goal - ab0) * u
        self.root[side][k] = r0 + (root_goal - r0) * u[:, None]
        self.pitch[side][k] = pt0 + (pitch_goal - pt0) * u
        for kk in k:
            self.grip_name[side][kk] = grip_name
        self.fill_from(side, i1 + 1, pos=pos_goal, quat=quat_goal, c=c_goal, ab=ab_goal, grip=grip_name, rt=root_goal, pt=pitch_goal)

    def lean_for(self, side, pos_goal):
        return _solve_lean(self.scene, pos_goal, side)

    def _lean_for_twist(self, side, j0, j1, i_m, i_p, locking, root_p, pitch_p):
        """The lean was planned for the grasp and the place; a twist swings the hand about the prop on the way (plan 3 Task 1 debug:
        the hopper out of its seat, 0.96 arms). When a twisted sample over [j0, i_p] is beyond the planned reach (reach_fraction x
        arm), the lean its farthest sample jw needs is blended in from the twist's start to jw (both are at most a fifth of the carry apart),
        held to the twist's end j1 and, for an unlock, blended out again toward the place's lean by the end of the carry (i_m); a lock
        keeps it to the release. Returns the lean of the place / release."""
        limit = float(self.scene.get("reach_fraction", REACH_FRACTION)) * float(self.scene[f"arm_length_{side}_m"])
        d = np.array([np.linalg.norm(self.hand_pos[side][j] - shoulder_estimate(self.scene, self.root[side][j], self.pitch[side][j], side))
                      for j in range(j0, i_p + 1)])
        if d.max() <= limit:
            return root_p, pitch_p
        jw = j0 + int(d.argmax())
        root_w, pitch_w, _ = self.lean_for(side, self.hand_pos[side][jw])
        for j in range(j0, i_p + 1):
            w = min_jerk(np.clip((j - j0) / max(1, jw - j0), 0.0, 1.0))
            if not locking and j > j1:
                w = 1.0 - min_jerk(np.clip((j - j1) / max(1, i_m - j1), 0.0, 1.0))
            self.root[side][j] = self.root[side][j] + (root_w - self.root[side][j]) * w
            self.pitch[side][j] = self.pitch[side][j] + (pitch_w - self.pitch[side][j]) * w
        if locking:
            self.fill_from(side, i_p + 1, rt=root_w, pt=pitch_w)
            return root_w, pitch_w
        return root_p, pitch_p

    def _check_reach(self, side, j0, j1, what):
        """OutOfReach when a hand target over samples [j0, j1] lies beyond what Blender's IK reaches (IK_REACH_FRACTION x arm) from the
        shoulder of the lean planned at that sample: the samples a motion moves after its lean was solved (a pick_place twist; plan 3
        Task 1 debug: end_of_day's unlock put the right wrist 1.07 arms out, compile passed and Blender's IK missed by 3.55 cm, job 374229)."""
        limit = IK_REACH_FRACTION * float(self.scene[f"arm_length_{side}_m"])
        for j in range(j0, j1 + 1):
            d = float(np.linalg.norm(self.hand_pos[side][j] - shoulder_estimate(self.scene, self.root[side][j], self.pitch[side][j], side)))
            if d > limit + 1e-9:
                raise OutOfReach(f"{what} takes the {side} hand target {np.round(self.hand_pos[side][j], 3).tolist()} {d:.3f} m from the "
                                 f"shoulder at t {self.t[j]:.2f} s > {limit:.3f} m")

    def mark(self, channel, i0, i1, code):
        self.own[channel][i0:i1 + 1] = code

    # ---- actions
    def act_idle(self, s, i0, i1, ev):
        if s.get("look"):
            self.look_to(self.anchor(s["look"])["position"], i0, min(i1, i0 + self.idx(0.6)))
        for eff in s.get("effects", []):
            prof = self.device["parts"].get(eff, {}).get("effect_profile") if eff in self.tracks else None
            if eff == "turntable" and "turntable" in self.tracks:
                k = np.arange(i0, i1 + 1)
                base = self._current_track("turntable")
                self.tracks["turntable"][i0:i1 + 1] = base + (k - i0) / self.hz * (2 * np.pi / 10.0)
                self.tracks["turntable"][i1 + 1:] = self.tracks["turntable"][i1]
                self.mark("device.turntable", i0, i1, OWNER_MOTOR)
                self.events.append({"type": "effect", "id": "turntable", "mechanism": "device_motor", "t_start": s["t_start"], "t_end": s["t_end"]})
            elif prof is not None:
                # a jointed part driven as an effect (e.g. a gauge needle): ramp to `to` over ramp_s, hold, ramp back at the end
                k = np.arange(i0, i1 + 1)
                base = self._current_track(eff); to = float(prof["to"]); ramp = max(1, self.idx(float(prof.get("ramp_s", 1.0))))
                u_up = min_jerk(np.clip((k - i0) / ramp, 0, 1)); u_down = min_jerk(np.clip((i1 - k) / ramp, 0, 1))
                self.tracks[eff][i0:i1 + 1] = base + (to - base) * np.minimum(u_up, u_down)
                self.tracks[eff][i1 + 1:] = base
                mech = prof.get("mechanism", "illustrative_effect")
                self.mark(f"device.{eff}", i0, i1, MECHANISM_CODE[mech])
                self.events.append({"type": "effect", "id": eff, "mechanism": mech, "t_start": s["t_start"], "t_end": s["t_end"]})
            else:
                self.events.append({"type": "effect", "id": eff, "mechanism": "illustrative_effect", "t_start": s["t_start"], "t_end": s["t_end"]})

    def look_to(self, target, i0, i1):
        lk0, lk1 = self.look[i0].copy(), np.asarray(target, float)
        k = np.arange(i0, i1 + 1)
        u = min_jerk((k - i0) / max(1, i1 - i0))
        self.look[k] = lk0 + (lk1 - lk0) * u[:, None]
        self.look[i1 + 1:] = lk1

    def act_look_at(self, s, i0, i1, ev):
        self.look_to(self.anchor(s["target"])["position"], i0, i1)

    def act_reach_like(self, s, i0, i1, ev):
        side = HANDS[s["hand"]]
        anchor = self.anchor(s["target"]) if "target" in s else self.prop_grasp(s["prop"], s["grasp"])
        grip = s.get("grip", anchor.get("grip_template", "open"))
        normal = np.asarray(anchor.get("normal", anchor.get("approach_dir")), float)
        face = np.asarray(anchor["position"], float)
        if s["action"] == "press":
            contact_goal = face - normal * float(s["depth_m"])
        else:
            contact_goal = face + normal * float(s.get("standoff_m", 0.0))
        pos_goal, quat_goal = self.hand_goal(side, anchor, grip, contact_goal)
        root_goal, pitch_goal, d = self.lean_for(side, pos_goal)
        i_move = self.idx(s["t_start"] + float(s["duration_s"]))
        self.move_hand(side, i0, i_move, pos_goal, quat_goal, grip, root_goal, pitch_goal)
        ev.update({"shoulder_distance_m": round(float(d), 4), "lean_pitch_rad": round(pitch_goal, 4),
                   "contact_goal": np.round(contact_goal, 5).tolist(), "grip": grip})
        if s["action"] == "press":
            part = s.get("device_part")                    # None = capacitive touch key: a kinematic touch on the glass, no simulated part
            if s.get("mechanism") == "contact_dynamics" and part is None:
                raise KeyError(f"step {s['id']!r}: a contact_dynamics press needs device_part")
            if part is not None:                           # the simulated key owns its track during the press (physics writes it)
                self.tracks[part][i0:i1 + 1] = np.nan
                self.mark(f"device.{part}", i0, i1, OWNER_PHYSICS)
            tips = np.array([_point_from_ik(self.hand_pos[side][j], self.hand_quat[side][j], _contact_offset(self.frames[side], grip))
                             for j in range(i0, i_move + 1)])
            depth = (face - tips) @ normal
            hit = np.argmax(depth > 0) if np.any(depth > 0) else None
            ev.update({"t_hold_start": s["t_start"] + float(s["duration_s"]),
                       "t_contact_expected": (s["t_start"] + hit / self.hz) if hit is not None else None,
                       "device_part": part, "touch": part is None, "depth_m": float(s["depth_m"])})

    def act_retreat(self, s, i0, i1, ev):
        side = HANDS[s["hand"]]
        fr = self.frames[side]
        self.move_hand(side, i0, i1, fr["pos_rest"], fr["q_rest"], s.get("grip", "relaxed"), np.zeros(3), 0.0)

    def act_part_motion(self, s, i0, i1, ev):
        """pull / push / rotate: the part's joint follows an authored min-jerk track; the hand holds the anchor."""
        side = HANDS[s["hand"]]
        part, anchor_name = s["part"], s["anchor"]
        grip = s.get("grip", "handle_wrap")
        q_from = self._current_track(part)
        q_to = float(s["to"])
        k = np.arange(i0, i1 + 1)
        u = min_jerk((k - i0) / max(1, i1 - i0))
        qs = q_from + (q_to - q_from) * u
        self.tracks[part][i0:i1 + 1] = qs
        self.tracks[part][i1 + 1:] = q_to
        self.mark(f"device.{part}", i0, i1, MECHANISM_CODE[s.get("mechanism", "assisted_grasp")])
        a0 = anchor_on_part(self.scene, anchor_name, part, q_from)
        pos0, quat0 = self.hand_goal(side, a0, grip, np.asarray(a0["position"], float))
        # proximity: the hand must already hold the anchor (a pregrasp brought it there)
        if np.linalg.norm(self.hand_pos[side][i0] - pos0) > ATTACH_PROXIMITY_M:
            raise ValueError(f"step {s['id']!r}: hand is {np.linalg.norm(self.hand_pos[side][i0] - pos0):.3f} m from the "
                             f"{anchor_name} grasp pose (proximity rule: pregrasp first)")
        c_goal, ab_goal = self.grip_vec(grip)
        axis = np.asarray(self.scene["pivots_world"][part]["axis"], float)
        hinge = self.scene["pivots_world"][part]["joint_type"] == "hinge"
        pitches, roots = [], []
        for j, qv in zip(k, qs):
            a = anchor_on_part(self.scene, anchor_name, part, float(qv))
            quat = (T.quat_scipy_to_wxyz((R.from_rotvec(axis * (float(qv) - q_from)) * _rot(quat0)).as_quat()) if hinge else quat0)
            pos = _ik_pos_from_contact(np.asarray(a["position"], float), quat, self.frames[side], grip)
            self.hand_pos[side][j], self.hand_quat[side][j] = pos, quat
            self.curl[side][j], self.abd[side][j] = c_goal, ab_goal
            self.grip_name[side][j] = grip
            root_goal, pitch_goal, _ = self.lean_for(side, pos)
            roots.append(root_goal)
            pitches.append(pitch_goal)
        self.root[side][k] = np.array(roots)
        self.pitch[side][k] = np.array(pitches)
        self.fill_from(side, i1 + 1, pos=self.hand_pos[side][i1], quat=self.hand_quat[side][i1], c=c_goal, ab=ab_goal, grip=grip,
                       rt=roots[-1], pt=pitches[-1])
        self.events.append({"type": "attach", "t": s["t_start"], "hand": s["hand"], "part": part, "anchor": anchor_name,
                            "mechanism": "assisted_grasp", "joint_from": q_from})
        self.events.append({"type": "detach", "t": s["t_end"], "hand": s["hand"], "part": part, "anchor": anchor_name,
                            "mechanism": "assisted_grasp", "joint_to": q_to})
        ev.update({"part": part, "joint_from": q_from, "joint_to": q_to, "grip": grip})

    def _attach_prop(self, side, prop_id, grasp_name, t, i):
        self.active_grasp[side] = self.prop_grasp(prop_id, grasp_name)        # Task 7: the wrap grip's curl follows this grasp's radius
        g = self.prop_grasp(prop_id, grasp_name)
        pos_goal, quat_goal = self.hand_goal(side, g, g["grip_template"], np.asarray(g["position"], float))
        if np.linalg.norm(self.hand_pos[side][i] - pos_goal) > ATTACH_PROXIMITY_M:
            raise OutOfReach(f"attach {prop_id}.{grasp_name}: hand is {np.linalg.norm(self.hand_pos[side][i] - pos_goal):.3f} m "
                             "from the grasp pose (proximity rule)")
        hand_rot = _rot(self.hand_quat[side][i])
        pose = self.props[prop_id][i]
        off_pos = hand_rot.inv().apply(pose[:3] - self.hand_pos[side][i])
        off_quat = T.quat_scipy_to_wxyz((hand_rot.inv() * _rot(pose[3:])).as_quat())
        self.attached[prop_id] = {"side": side, "offset_pos": off_pos, "offset_quat": off_quat}
        self.events.append({"type": "attach", "t": t, "hand": "right" if side == "R" else "left", "prop": prop_id,
                            "grasp": grasp_name, "mechanism": "assisted_grasp", "object_pose": pose.round(6).tolist(),
                            "offset_in_hand": {"pos": off_pos.round(6).tolist(), "quat": np.round(off_quat, 6).tolist()}})

    def _detach_prop(self, prop_id, t, i):
        if prop_id in self.attached:
            self.active_grasp[self.attached[prop_id]["side"]] = None
        self.attached.pop(prop_id, None)
        self.props[prop_id][i + 1:] = self.props[prop_id][i]
        self.events.append({"type": "detach", "t": t, "prop": prop_id, "mechanism": "assisted_grasp",
                            "object_pose": self.props[prop_id][i].round(6).tolist()})

    def _follow_props(self, i0, i1):
        """Attached props follow their hand over [i0, i1]."""
        for pid, a in self.attached.items():
            side = a["side"]
            for j in range(i0, i1 + 1):
                hr = _rot(self.hand_quat[side][j])
                self.props[pid][j, :3] = self.hand_pos[side][j] + hr.apply(a["offset_pos"])
                self.props[pid][j, 3:] = T.quat_scipy_to_wxyz((hr * _rot(a["offset_quat"])).as_quat())
            self.own[f"prop.{pid}"][i0:i1 + 1] = OWNER_ASSISTED

    def act_attach(self, s, i0, i1, ev):
        self._attach_prop(HANDS[s["hand"]], s["prop"], s["grasp"], s["t_start"], i0)

    def act_pick_place(self, s, i0, i1, ev):
        side = HANDS[s["hand"]]
        prop_id, grasp_name = s["prop"], s["grasp"]
        g = self.prop_grasp(prop_id, grasp_name)
        grip = g["grip_template"]
        dur = float(s["duration_s"])
        f_reach, f_grasp, f_move, f_place, f_rel = display_mod.PICK_PLACE_FRACS
        i_r = self.idx(s["t_start"] + dur * f_reach)
        i_g = self.idx(s["t_start"] + dur * (f_reach + f_grasp))
        i_m = self.idx(s["t_start"] + dur * (f_reach + f_grasp + f_move))
        i_p = self.idx(s["t_start"] + dur * (f_reach + f_grasp + f_move + f_place))
        appr = np.asarray(g["approach_dir"], float)
        appr /= np.linalg.norm(appr)
        contact = np.asarray(g["position"], float)
        # reach (standoff 0.06 along the approach direction) with open fingers, then close in (pregrasp) and attach
        pos_s, quat_s = self.hand_goal(side, g, "open", contact + appr * 0.06)
        root_s, pitch_s, _ = self.lean_for(side, pos_s)
        self.move_hand(side, i0, i_r, pos_s, quat_s, "open", root_s, pitch_s)
        pos_g, quat_g = self.hand_goal(side, g, grip, contact)
        root_g, pitch_g, _ = self.lean_for(side, pos_g)
        self.move_hand(side, i_r, i_g, pos_g, quat_g, grip, root_g, pitch_g, grasp=g)
        self._attach_prop(side, prop_id, grasp_name, self.t[i_g], i_g)
        # transport: lift, (go to the device front if the place point is inside the device), enter, lower
        place_anchor = self.anchor(s["place"])
        place = np.asarray(place_anchor["position"], float)
        if s.get("on_object"):                                                   # a place on a prop follows the prop where it stands at the grasp (the
            c = s["on_object"]                                                   # glass carried to the drip tray takes its soaking place with it)
            place = place + (self.props[c][i_g][:3] - np.asarray(self.scene["props_world"][c]["world_pos"], float))
        lift = float(s.get("lift_m", 0.08))
        pose_g = self.props[prop_id][i_g]
        off = self.attached[prop_id]
        hand_at_place = place - _rot(quat_g).apply(off["offset_pos"])          # hand pose that puts the prop origin on `place`
        hand_at_grasp = self.hand_pos[side][i_g].copy()
        up = np.array([0.0, 0.0, 1.0])
        bb = self.scene.get("device_bbox_world")

        def in_device(p):
            return bool(bb) and all(bb["min"][d] - 0.01 <= p[d] <= bb["max"][d] + 0.01 for d in range(3))

        inside = in_device(place)
        from_inside = in_device(pose_g[:3])
        lift_in = min(lift, 0.08)
        twist = float(s.get("twist_rad", 0.0))
        n_move = i_m - i_g + 1
        n_w = max(2, int(round(0.2 * (i_m - i_g))))                              # the twist's samples (last / first fifth of the carry)
        seat_to = s["place"] if s["place"] in LOCK_TWIST_RAD else None
        seat_from = self._lock_seat_at(pose_g[:3])
        if seat_to or seat_from:
            path = self._lock_path(s, prop_id, seat_to, seat_from, twist, pose_g[:3], place, hand_at_grasp, lift, bb, n_move, n_w)
        elif ((inside or from_inside) and self.device["device_id"] in PROP_PLANNED_INSIDE_DEVICES
              and self._hand_plan_leaves_prop_inside(prop_id, pose_g, place, hand_at_grasp, inside, from_inside, lift, lift_in, twist, bb)):
            path = self._inside_prop_path(prop_id, pose_g, place, hand_at_grasp, inside, from_inside, lift, lift_in, twist, bb, n_move)
        else:
            wps = [hand_at_grasp]
            if from_inside:                                   # leave the cavity straight out through the door opening first
                front_y = bb["min"][1] - INSIDE_HAND_FRONT_M
                wps += [hand_at_grasp + up * lift_in, np.array([hand_at_grasp[0], front_y, hand_at_grasp[2] + lift_in])]
            else:
                wps.append(hand_at_grasp + up * lift)
            if inside:
                front_y = bb["min"][1] - INSIDE_HAND_FRONT_M
                wps += [np.array([hand_at_place[0], front_y, hand_at_place[2] + lift_in]),
                        np.array([hand_at_place[0], hand_at_place[1], hand_at_place[2] + lift_in])]
            else:
                wps.append(hand_at_place + up * lift)
            wps.append(hand_at_place)
            path = _segment_path(wps, n_move)
        self.move_hand(side, i_g, i_m, hand_at_place, quat_g, grip, root_g, pitch_g, path=path)
        # lean for the far end of the transport: where the hand ends once a twist has turned it about the prop origin (= `place`)
        hand_end = hand_at_place if abs(twist) <= 1e-6 else place + R.from_rotvec([0.0, 0.0, twist]).apply(hand_at_place - place)
        root_p, pitch_p, _ = self.lean_for(side, hand_end)
        k = np.arange(i_g, i_m + 1)
        u = min_jerk((k - i_g) / max(1, i_m - i_g))
        self.root[side][k] = root_g + (root_p - root_g) * u[:, None]
        self.pitch[side][k] = pitch_g + (pitch_p - pitch_g) * u
        self.fill_from(side, i_m + 1, rt=root_p, pt=pitch_p)
        if abs(twist) > 1e-6:                                                    # the lock twist: the prop turns about the vertical through its own origin
                                                                                 # (the hand sweeps around it) over the last fifth of the carry when locking,
            j0, j1 = (i_m - n_w, i_m) if twist > 0 else (i_g, i_g + n_w)         # the first fifth when unlocking, and the turn stays: the prop is set
            for j in range(j0, self.n):                                          # down at its grasp yaw + twist (the locked-in portafilter, +0.8, at its
                th = twist * min_jerk(np.clip((j - j0) / max(1, j1 - j0), 0.0, 1.0))   # home yaw 0; until plan 3 Task 1 the unlock was undone over
                rz = R.from_rotvec([0.0, 0.0, th])
                hr = _rot(self.hand_quat[side][j])
                origin = self.hand_pos[side][j] + hr.apply(off["offset_pos"])
                self.hand_pos[side][j] = origin + rz.apply(self.hand_pos[side][j] - origin)
                self.hand_quat[side][j] = T.quat_scipy_to_wxyz((rz * hr).as_quat())   # the carry, a workaround for a start pose without the twist)
            root_p, pitch_p = self._lean_for_twist(side, j0, j1, i_m, i_p, twist > 0, root_p, pitch_p)
            self._check_reach(side, i_g if (seat_to or seat_from) else j0, i_p, f"the {twist:+.2f} rad twist of {prop_id}")   # a lock: its whole new path
        self._follow_props(i_g, i_p)                                             # hold during the place phase too
        carries = list(s.get("carries") or [])
        self._carry_along(prop_id, carries, i_g, i_p)                            # props resting on it ride along (the disc in the basket)
        self._detach_prop(prop_id, self.t[i_p], i_p)
        for pid in carries:
            self.props[pid][i_p + 1:] = self.props[pid][i_p]
        # release: open the fingers and back off along the approach direction
        quat_end = self.hand_quat[side][i_p]
        self._cursor = i_p
        g_end = self.prop_grasp(prop_id, grasp_name)                             # the grasp as the prop stands placed (a twist turned its handle)
        self._cursor = i0
        pos_rel, quat_rel = self.hand_goal(side, g_end, "open", np.asarray(self.props[prop_id][i_p][:3]) + _rot(quat_end).apply(
            _rot(self.hand_quat[side][i_g]).inv().apply(contact - pose_g[:3])) + appr * 0.05)
        self.move_hand(side, i_p, i1, pos_rel, quat_rel, "open", root_p, pitch_p)
        ev.update({"prop": prop_id, "grasp": grasp_name, "place": s["place"], "t_attach": float(self.t[i_g]), "t_detach": float(self.t[i_p]),
                   "lift_m": lift, "via_device_front": bool(inside), "twist_rad": twist})
        if carries:
            ev["carries"] = carries

    def _lock_seat_at(self, pos):
        """The lock seat (LOCK_TWIST_RAD) a prop origin at `pos` sits in (within 5 mm), else None."""
        for a in LOCK_TWIST_RAD:
            if a in self.scene["anchors_world"] and np.linalg.norm(np.asarray(pos, float) - np.asarray(self.anchor(a)["position"], float)) < 0.005:
                return a
        return None

    def _lock_path(self, s, prop_id, seat_to, seat_from, twist, origin_g, place, hand_at_grasp, lift, bb, n_move, n_w):
        """The hand path of a lock into / an unlock out of a lock seat (plan 3 Task 1 review, Important 3; the `inside` branch carried the
        portafilter 8 cm up through the group head). Planned for the prop origin, the hand keeping its grasp offset (a twist turns the
        hand about the origin and leaves the origin's path as is). Lock: lift off its spot, across to LOCK_PULL_OUT_M in front of the seat
        and LOCK_LIFT_M under it, straight in along −Y, up LOCK_LIFT_M into the seat, then held for the twist (the last n_w samples).
        Unlock: held at the seat for the twist (the first n_w samples), down LOCK_LIFT_M, straight out LOCK_PULL_OUT_M, then across to over
        the place and down, as any carry. Either way it is never above the seat within LOCK_PULL_OUT_M of it."""
        if seat_to and seat_from:
            raise ValueError(f"step {s['id']}: {prop_id} moves from lock seat {seat_from} into lock seat {seat_to}")
        want = LOCK_TWIST_RAD[seat_to] if seat_to else -LOCK_TWIST_RAD[seat_from]
        if abs(twist - want) > 1e-6:
            raise ValueError(f"step {s['id']}: {'a lock into ' + seat_to if seat_to else 'an unlock out of ' + seat_from} twists by "
                             f"{want:+.2f} rad (LOCK_TWIST_RAD), the step has twist_rad {twist:+.2f}")
        up = np.array([0.0, 0.0, 1.0])
        seat = np.asarray(place if seat_to else origin_g, float)
        low = seat - up * LOCK_LIFT_M
        out = low - np.array([0.0, LOCK_PULL_OUT_M, 0.0])
        rim = float(self.scene["props_world"][prop_id]["bbox"]["max"][1])
        if out[1] + rim > bb["min"][1]:
            raise ValueError(f"step {s['id']}: pulled {LOCK_PULL_OUT_M} m out of {seat_to or seat_from}, {prop_id}'s back rim (y "
                             f"{out[1] + rim:.3f}) is still inside the device front (y {bb['min'][1]:.3f})")
        far = np.asarray(origin_g if seat_to else place, float)                  # the other end of the carry: lifted off / set down as usual
        hi = far + up * lift
        across = np.array([far[0], out[1], max(out[2], hi[2])])                 # sideways in front of the machine
        o_wps = [origin_g, hi, across, out, low, seat] if seat_to else [origin_g, low, out, across, hi, place]
        o_path = _segment_path(o_wps, n_move - n_w)
        hold = np.tile(o_wps[-1] if seat_to else o_wps[0], (n_w, 1))
        return (np.vstack([o_path, hold]) if seat_to else np.vstack([hold, o_path])) + (hand_at_grasp - np.asarray(origin_g, float))

    def _carried_extent(self, prop_id, quat, twist):
        """(How far the prop's bbox reaches along +Y from its origin, how far it hangs below it) over a carry that starts at `quat`
        (wxyz) and turns it by `twist` about the vertical (sampled: a turned box reaches further in between)."""
        bb = self.scene["props_world"][prop_id]["bbox"]
        corners = np.array([[x, y, z] for x in (bb["min"][0], bb["max"][0]) for y in (bb["min"][1], bb["max"][1])
                            for z in (bb["min"][2], bb["max"][2])], float)
        pts = np.vstack([(R.from_rotvec([0.0, 0.0, twist * k / 8]) * _rot(quat)).apply(corners) for k in range(9)])
        return float(pts[:, 1].max()), float(-pts[:, 2].min())

    def _hand_plan_leaves_prop_inside(self, prop_id, pose_g, place, hand_at_grasp, inside, from_inside, lift, lift_in, twist, bb):
        """Would the hand-planned `inside` carry (the hand INSIDE_HAND_FRONT_M in front of the device front while it moves sideways)
        leave the carried prop less than INSIDE_FRONT_CLEAR_M in front of that front, below the device's top? True for a prop held far
        out along +Y from the wrist at counter height (the portafilter by its handle: its basket rim 0.24 m ahead of the wrist); False
        for a prop that clears the front as planned (the cups held by their side) or passes above the device (the grinder hopper),
        which keeps those carries byte-identical."""
        reach_y, below = self._carried_extent(prop_id, pose_g[3:], twist)
        rim_y = bb["min"][1] - INSIDE_HAND_FRONT_M + float(pose_g[1] - hand_at_grasp[1]) + reach_y   # the prop's far rim on the sideways leg
        z_leg = min(float(pose_g[2]) + (lift_in if from_inside else lift), float(place[2]) + (lift_in if inside else lift))
        return rim_y > bb["min"][1] - INSIDE_FRONT_CLEAR_M and z_leg - below < bb["max"][2]

    def _inside_prop_path(self, prop_id, pose_g, place, hand_at_grasp, inside, from_inside, lift, lift_in, twist, bb, n_move):
        """The hand path of a carry to / from a place inside the device, planned for the PROP origin (as `_lock_path`; the hand keeps
        its grasp offset, a twist turns it about the origin): into / out of the device straight along +Y / -Y on the place's (start's)
        vertical line, lift_in above it, and sideways only at y_out, where the prop's bbox is INSIDE_FRONT_CLEAR_M in front of the
        device front. From an outside spot it lifts by `lift` and, if not yet in front of y_out, first goes straight out to it; to an
        outside spot it comes across in front of y_out at the spot's lifted height, straight in over the spot if needed, and lowers."""
        up = np.array([0.0, 0.0, 1.0])
        o_g = np.asarray(pose_g[:3], float)
        place = np.asarray(place, float)
        y_out = bb["min"][1] - INSIDE_FRONT_CLEAR_M - self._carried_extent(prop_id, pose_g[3:], twist)[0]
        for what, p, is_in in (("start", o_g, from_inside), ("place", place, inside)):
            if is_in and p[1] <= y_out:
                raise ValueError(f"{prop_id}: the {what} {np.round(p, 3).tolist()} is inside the device bbox but not behind the "
                                 f"carry's front line y {y_out:.3f} (device front {bb['min'][1]:.3f})")
        if from_inside:                                                           # straight out, lift_in up
            o_wps = [o_g, o_g + up * lift_in, np.array([o_g[0], y_out, o_g[2] + lift_in])]
        else:                                                                     # lifted off its spot, straight out to y_out if not yet there
            hi = o_g + up * lift
            o_wps = [o_g, hi] + ([np.array([hi[0], y_out, hi[2]])] if hi[1] > y_out else [])
        if inside:                                                                # across in front, straight in lift_in up, lowered
            o_wps += [np.array([place[0], y_out, place[2] + lift_in]), np.array([place[0], place[1], place[2] + lift_in]), place]
        else:                                                                     # across in front, straight in over the spot if needed, lowered
            hi = place + up * lift
            o_wps += ([np.array([hi[0], y_out, hi[2]])] if hi[1] > y_out else []) + [hi, place]
        return _segment_path(o_wps, n_move) + (hand_at_grasp - o_g)

    def _carry_along(self, carrier, carried, i0, i1):
        """pick_place `carries`: each carried prop keeps its pose relative to the carrier at sample i0 (the grasp) rigidly over [i0, i1]
        (lift, carry, twist, set-down); it is owned as an assisted grasp meanwhile and stays where the carrier leaves it."""
        c0 = self.props[carrier][i0]
        rc0 = _rot(c0[3:])
        for pid in carried:
            if pid not in self.props or pid == carrier:
                raise ValueError(f"pick_place of {carrier}: cannot carry {pid!r}")
            p0 = self.props[pid][i0]
            rel_pos, rel_rot = rc0.inv().apply(p0[:3] - c0[:3]), rc0.inv() * _rot(p0[3:])
            for j in range(i0, i1 + 1):
                rc = _rot(self.props[carrier][j][3:])
                self.props[pid][j, :3] = self.props[carrier][j][:3] + rc.apply(rel_pos)
                self.props[pid][j, 3:] = T.quat_scipy_to_wxyz((rc * rel_rot).as_quat())
            self.own[f"prop.{pid}"][i0:i1 + 1] = OWNER_ASSISTED
            self.events.append({"type": "carry", "t": float(self.t[i0]), "t_end": float(self.t[i1]), "prop": pid, "carrier": carrier,
                                "mechanism": "assisted_grasp", "offset": {"pos": rel_pos.round(6).tolist()}})

    def _pick_up(self, side, prop_id, grasp_name, i0, i_r, i_g):
        """Reach the prop's grasp with open fingers (0.06 m out along its approach) over [i0, i_r], close in over [i_r, i_g] and attach
        (pour / use_tool / handle_prop). Returns what the carry and the set-down need: grasp, grip, hand pose and lean at the grasp, the
        prop pose it was picked from and its offset in the hand."""
        g = self.prop_grasp(prop_id, grasp_name)
        grip = g["grip_template"]
        appr = np.asarray(g["approach_dir"], float); appr /= np.linalg.norm(appr)
        contact = np.asarray(g["position"], float)
        pos_s, quat_s = self.hand_goal(side, g, "open", contact + appr * 0.06)
        root_s, pitch_s, _ = self.lean_for(side, pos_s)
        self.move_hand(side, i0, i_r, pos_s, quat_s, "open", root_s, pitch_s)
        pos_g, quat_g = self.hand_goal(side, g, grip, contact)
        root_g, pitch_g, _ = self.lean_for(side, pos_g)
        self.move_hand(side, i_r, i_g, pos_g, quat_g, grip, root_g, pitch_g, grasp=g)
        self._attach_prop(side, prop_id, grasp_name, self.t[i_g], i_g)
        return {"g": g, "grip": grip, "appr": appr, "contact": contact, "quat": quat_g, "root": root_g, "pitch": pitch_g, "i_g": i_g,
                "hand": self.hand_pos[side][i_g].copy(), "pose": self.props[prop_id][i_g].copy(), "off": self.attached[prop_id]}

    def _set_down(self, side, prop_id, pk, i_b, i_p, i1):
        """Hold the prop at the hand pose it was picked with over [i_b, i_p] (the carry back brought it there), put it down at exactly
        its pick pose, detach, then open the fingers and back off 0.05 m along the approach until i1."""
        self.move_hand(side, i_b, i_p, pk["hand"], pk["quat"], pk["grip"], pk["root"], pk["pitch"])
        self._follow_props(pk["i_g"], i_p)
        self.props[prop_id][i_p] = pk["pose"]
        self._detach_prop(prop_id, self.t[i_p], i_p)
        pos_rel, quat_rel = self.hand_goal(side, pk["g"], "open", pk["contact"] + pk["appr"] * 0.05)
        self.move_hand(side, i_p, i1, pos_rel, quat_rel, "open", pk["root"], pk["pitch"])

    def _yaw_held(self, side, off, j0, yaw):
        """Turn hand samples j0, j0+1, ... by yaw[k] about the vertical through the held prop's origin (the prop follows the hand)."""
        for k, th in enumerate(yaw):
            j = j0 + k
            rz = R.from_rotvec([0.0, 0.0, float(th)])
            hr = _rot(self.hand_quat[side][j])
            origin = self.hand_pos[side][j] + hr.apply(off["offset_pos"])
            self.hand_pos[side][j] = origin + rz.apply(self.hand_pos[side][j] - origin)
            self.hand_quat[side][j] = T.quat_scipy_to_wxyz((rz * hr).as_quat())

    def _held_motion(self, s, i0, i1, ev, kinds, carry):
        """use_tool / handle_prop: phases display.TOOL_PHASES around motion_s (r reach, g grasp, m carry, w motion, b back, p place, then
        release). With `carry` the prop's contact point (its origin, the bottom centre) is lifted lift_m and carried to the motion centre
        = the anchor + params.shift_xy_m (horizontal, default 0) + params.above_m (vertical, default 0.02 m) and back; params.tilt_rotvec
        (a world rotation vector, default none) tilts the held tool about its contact point over the carry, holds the tilt through the
        motion and untilts it on the way back (the grinder brush, handle up, into the throat). Without `carry` the hand holds the prop
        still where it stands over the carry / back time. A press_down's level entries run over its descent + hold (ev t_level1)."""
        if s["motion"] not in kinds:
            raise ValueError(f"motion {s['motion']!r} is not one of {kinds} for {s['action']}")
        P, motion_s = display_mod.TOOL_PHASES, float(s["motion_s"])
        if abs(float(s["duration_s"]) - (sum(P.values()) + motion_s)) > 0.01:
            raise ValueError(f"duration_s {s['duration_s']} != sum(TOOL_PHASES) + motion_s = {sum(P.values()) + motion_s:.3f}")
        t, idx = float(s["t_start"]), {}
        for name, dur in (("r", P["reach"]), ("g", P["grasp"]), ("m", P["carry"]), ("w", motion_s), ("b", P["back"]), ("p", P["place"])):
            t += dur
            idx[name] = self.idx(t)
        side, prop_id, up = HANDS[s["hand"]], s["prop"], np.array([0.0, 0.0, 1.0])
        pk = self._pick_up(side, prop_id, s["grasp"], i0, idx["r"], idx["g"])
        offs, yaw = SUB_MOTIONS[s["motion"]](s["params"], idx["w"] - idx["m"] + 1, motion_s)
        hand_c, lift, quat_w = pk["hand"], 0.0, pk["quat"]
        p = s["params"]
        if carry:
            dx, dy = (float(v) for v in p.get("shift_xy_m", (0.0, 0.0)))
            centre = np.asarray(self.anchor(s["anchor"])["position"], float) + np.array([dx, dy, float(p.get("above_m", 0.02))])
            if "tilt_rotvec" in p:                                               # the tool tilted about its contact point at the work
                quat_w = T.quat_scipy_to_wxyz((R.from_rotvec(np.asarray(p["tilt_rotvec"], float)) * _rot(pk["quat"])).as_quat())
            hand_c, lift = centre - _rot(quat_w).apply(pk["off"]["offset_pos"]), float(s["lift_m"])
        elif "tilt_rotvec" in p or "shift_xy_m" in p:
            raise NotImplementedError(f"step {s['id']!r}: tilt_rotvec / shift_xy_m need a carry (use_tool), not {s['action']}")
        # one lean for the whole motion: the one its farthest point from the unleaned shoulder needs
        far = np.argmax(np.linalg.norm(hand_c + offs - shoulder_estimate(self.scene, np.zeros(3), 0.0, side), axis=1))
        root_c, pitch_c, _ = self.lean_for(side, hand_c + offs[far])
        path = _segment_path([pk["hand"], pk["hand"] + up * lift, hand_c + up * lift, hand_c], idx["m"] - idx["g"] + 1)
        self.move_hand(side, idx["g"], idx["m"], hand_c, quat_w, pk["grip"], root_c, pitch_c, path=path)
        self.move_hand(side, idx["m"], idx["w"], hand_c, quat_w, pk["grip"], root_c, pitch_c, path=hand_c + offs)
        path = _segment_path([hand_c, hand_c + up * lift, pk["hand"] + up * lift, pk["hand"]], idx["b"] - idx["w"] + 1)
        self.move_hand(side, idx["w"], idx["b"], pk["hand"], pk["quat"], pk["grip"], pk["root"], pk["pitch"], path=path)
        if np.any(yaw):                                                          # a twist is undone on the way back
            back = yaw[-1] * (1.0 - min_jerk(np.linspace(0.0, 1.0, idx["b"] - idx["w"] + 1)))
            self._yaw_held(side, pk["off"], idx["m"], np.concatenate([yaw, back[1:]]))
        self._set_down(side, prop_id, pk, idx["b"], idx["p"], i1)
        ev.update({"prop": prop_id, "grasp": s["grasp"], "motion": s["motion"], "params": dict(s["params"]), "motion_s": motion_s,
                   "t_attach": float(self.t[idx["g"]]), "t_detach": float(self.t[idx["p"]]),
                   "t_motion0": float(self.t[idx["m"]]), "t_motion1": float(self.t[idx["w"]])})
        if s["motion"] == "press_down":                                          # the press ends where the ascent begins
            ev["t_level1"] = float(self.t[idx["m"]]) + motion_s - press_ramp_s(p, motion_s)

    def act_use_tool(self, s, i0, i1, ev):
        """Pick a tool (as pour), carry its contact point over the anchor, run the sub-motion there for motion_s (stroke / stir /
        press_down / twist: SUB_MOTIONS), carry it back and set it down where it was picked (_held_motion). A twist is undone on the
        way back: a twist that stays (the lock) is pick_place twist_rad, so end_twist_rad other than 0 is refused.
        Fields: hand, prop, grasp, anchor, motion, params, motion_s, duration_s (= sum(TOOL_PHASES) + motion_s), lift_m, [end_twist_rad]."""
        if float(s.get("end_twist_rad", 0.0)) != 0.0:
            raise NotImplementedError(f"step {s['id']!r}: use_tool always untwists (end_twist_rad 0); a twist that stays is pick_place twist_rad")
        self._held_motion(s, i0, i1, ev, ("stroke", "stir", "press_down", "twist"), carry=True)
        ev["anchor"] = s["anchor"]

    def act_handle_prop(self, s, i0, i1, ev):
        """Pick a prop where it stands, run the sub-motion in place for motion_s (swirl / tap / twist: SUB_MOTIONS) and set it down at the same
        pose; the carry / back budget of TOOL_PHASES is spent holding the prop still (_held_motion without carry).
        Fields: hand, prop, grasp, motion, params, motion_s, duration_s (= sum(TOOL_PHASES) + motion_s)."""
        self._held_motion(s, i0, i1, ev, ("swirl", "tap", "twist"), carry=False)   # twist: the filter holder's date ring (2026-12-02)

    def act_pour(self, s, i0, i1, ev):
        """Pick the prop up (as pick_place), lift, [dip the scoop in the bucket,] carry it over the destination so its lip is above the
        rim, tilt it tilt_deg (default 70°) about the horizontal axis through the hand, hold while the stream effect shows, tilt back, carry it
        back and set it down where it was. Fields: prop, grasp, over (anchor), over_z (rim height), lip_m (half width → lip offset), pour_s,
        dip, tilt_deg."""
        side = HANDS[s["hand"]]
        prop_id, grasp_name = s["prop"], s["grasp"]
        T_reach, T_grasp, T_carry, T_dip, T_tilt, T_back, T_place, T_rel = (display_mod.POUR_PHASES[k] for k in ("reach", "grasp", "carry", "dip", "tilt", "back", "place", "release"))
        pour_s = float(s["pour_s"])
        dip = s.get("dip")
        t = float(s["t_start"])
        times = {}
        for name, dur in (("r", T_reach), ("g", T_grasp), ("d1", T_dip / 2 if dip else 0.0), ("d2", T_dip / 2 if dip else 0.0), ("m", T_carry),
                          ("t", T_tilt), ("h", pour_s), ("u", T_tilt), ("b", T_back), ("p", T_place)):
            t += dur
            times[name] = t
        idx = {k: self.idx(v) for k, v in times.items()}
        idx["r"], idx["g"] = max(idx["r"], i0 + 1), max(idx["g"], i0 + 2)
        # pick (as pick_place): reach with open fingers, close in, attach
        pk = self._pick_up(side, prop_id, grasp_name, i0, idx["r"], idx["g"])
        grip, quat_g, root_g, pitch_g = pk["grip"], pk["quat"], pk["root"], pk["pitch"]
        off, pose_g, hand_at_grasp = pk["off"], pk["pose"], pk["hand"]
        up = np.array([0.0, 0.0, 1.0])
        lift = float(s.get("lift_m", 0.12))

        def hand_for_origin(origin, quat):
            return np.asarray(origin, float) - _rot(quat).apply(off["offset_pos"])

        cur_i, cur_hand = idx["g"], hand_at_grasp
        if dip:                                                                     # the scoop dips into the bucket and comes up loaded
            dip_pos = np.asarray(self.anchor(dip)["position"], float)
            hand_dip = hand_for_origin(dip_pos, quat_g)
            path = _segment_path([cur_hand, cur_hand + up * lift, hand_dip + up * 0.08], idx["d1"] - cur_i + 1)
            self.move_hand(side, cur_i, idx["d1"], hand_dip + up * 0.08, quat_g, grip, root_g, pitch_g, path=path)
            self.move_hand(side, idx["d1"], idx["d2"], hand_dip, quat_g, grip, root_g, pitch_g)
            cur_i, cur_hand = idx["d2"], hand_dip
        # the pour pose: after a tilt_deg tilt about the hand, the prop's lip (its -X top edge in the prop frame: lip_m out, lip_h up) must sit
        # just above the destination's rim; solve the hand position from that lip point, so tall and short vessels both pour into the target
        over = np.asarray(self.anchor(s["over"])["position"], float)
        lip_point = pose_g[:3] + _rot(pose_g[3:]).apply(np.array([-float(s.get("lip_m", 0.04)), 0.0, float(s.get("lip_h", 0.1))]))
        lip_rel = lip_point - hand_at_grasp                                          # rigid: the lip in the hand's frame
        lip_dir = lip_point - pose_g[:3]; lip_dir[2] = 0.0
        lip_dir = lip_dir / (np.linalg.norm(lip_dir) or 1.0)
        axis = np.cross(up, lip_dir)                                                 # horizontal, perpendicular to the lip direction
        tilt = R.from_rotvec(axis * math.radians(float(s.get("tilt_deg", 70.0))))
        target_lip = over + up * (float(s.get("over_z", 0.0)) + 0.04)
        hand_pour = target_lip - tilt.apply(lip_rel)
        root_p, pitch_p, _ = self.lean_for(side, hand_pour)
        path = _segment_path([cur_hand, cur_hand + up * lift, hand_pour + up * 0.05, hand_pour], idx["m"] - cur_i + 1)
        self.move_hand(side, cur_i, idx["m"], hand_pour, quat_g, grip, root_p, pitch_p, path=path)
        quat_tilt = T.quat_scipy_to_wxyz((tilt * _rot(quat_g)).as_quat())
        self.move_hand(side, idx["m"], idx["t"], hand_pour, quat_tilt, grip, root_p, pitch_p)
        self.move_hand(side, idx["t"], idx["h"], hand_pour, quat_tilt, grip, root_p, pitch_p)
        fx = s.get("fx")
        if fx:
            t_fx0 = self.t[idx["d2"]] if dip else self.t[idx["t"]]
            self.events.append({"type": "effect", "id": fx, "mechanism": "illustrative_effect", "t_start": float(t_fx0), "t_end": float(self.t[idx["u"]])})
        self.move_hand(side, idx["h"], idx["u"], hand_pour, quat_g, grip, root_p, pitch_p)
        # back to where it was picked up
        path = _segment_path([hand_pour, hand_pour + up * 0.05, hand_at_grasp + up * lift, hand_at_grasp], idx["b"] - idx["u"] + 1)
        self.move_hand(side, idx["u"], idx["b"], hand_at_grasp, quat_g, grip, root_g, pitch_g, path=path)
        self._set_down(side, prop_id, pk, idx["b"], idx["p"], i1)                  # exactly the pose it was picked from
        ev.update({"prop": prop_id, "grasp": grasp_name, "over": s["over"], "dip": dip, "t_attach": float(self.t[idx["g"]]), "t_detach": float(self.t[idx["p"]]),
                   "pour_s": pour_s, "amount": s.get("amount"), "unit": s.get("unit"), "substance": s.get("substance"),
                   "t_pour0": float(self.t[idx["t"]]), "t_pour1": float(self.t[idx["h"]])})

    # ---- main
    def compile(self):
        actions = {"idle": self.act_idle, "look_at": self.act_look_at, "reach": self.act_reach_like, "pregrasp": self.act_reach_like,
                   "press": self.act_reach_like, "release": self.act_reach_like, "retreat": self.act_retreat, "pour": self.act_pour,
                   "pull": self.act_part_motion, "push": self.act_part_motion, "rotate": self.act_part_motion,
                   "attach": self.act_attach, "pick_place": self.act_pick_place, "use_tool": self.act_use_tool,
                   "handle_prop": self.act_handle_prop}
        for s in self.steps:
            i0, i1 = self.idx(s["t_start"]), self.idx(s["t_end"])
            self._cursor = i0
            ev = {"type": "step", "id": s["id"], "action": s["action"], "t_start": s["t_start"], "t_end": s["t_end"],
                  "mechanism": s.get("mechanism", "kinematic"), "hand": s.get("hand"), "target": s.get("target"),
                  "settle_s": float(s.get("settle_s", 0.0))}
            if s.get("subject"):                                               # the effect close-up's subject (subject-camera scenes)
                ev["subject"], ev["subject_kind"] = s["subject"], s.get("subject_kind")
            if s["action"] not in actions:
                raise NotImplementedError(f"action {s['action']!r}")
            try:
                actions[s["action"]](s, i0, i1, ev)
            except ValueError as e:
                raise (OutOfReach if isinstance(e, OutOfReach) else ValueError)(f"step {s['id']} ({s['action']}): {e}") from e
            for fx in s.get("state_fx", []):                                   # persistent state effects switch at the step's end (device_video.fx)
                if fx.startswith("-"):
                    self.events.append({"type": "state_fx", "clear": fx[1:], "t": s["t_end"], "mechanism": "illustrative_effect"})
                else:
                    self.events.append({"type": "state_fx", "id": fx, "group": fx_mod.group_of(fx), "t": s["t_end"], "mechanism": "illustrative_effect"})
            for lv in s.get("level", []):                                       # continuous fills: linear between t0 and t1 (device_video.fx.level_keys), over a pour's hold /
                                                                                 # a tool's motion (a press_down's descent + hold: the tamp's column stops sinking as the tamper lifts)
                t0, t1 = (ev["t_pour0"], ev["t_pour1"]) if "t_pour0" in ev else (ev["t_motion0"], ev.get("t_level1", ev["t_motion1"])) if "t_motion0" in ev else (s["t_start"], s["t_end"])
                self.events.append({"type": "level", "id": lv["id"], "t0": float(t0), "t1": float(t1), "v0": float(lv["v0"]), "v1": float(lv["v1"]),
                                    "capacity": float(lv["capacity"]), "height_m": float(lv["height_m"]), "carries": list(lv.get("carries", [])),
                                    "substance": lv.get("substance"), "mix": dict(lv.get("mix") or {}),   # the fill's colour (fx.fill_colour_keys)
                                    "mechanism": "illustrative_effect"})
            if s["action"] not in ("pick_place", "pour"):
                self._follow_props(i0, i1)
            self.events.append(ev)
        # authored display states (`display:` per step) → `display` events, switched by bake_run (illustrative_effect)
        self.events += display_mod.display_events(self.steps, self.device, self.total)
        # props attached at the end of the sequence keep following their hand
        if self.attached:
            self._follow_props(self.idx(self.steps[-1]["t_end"]), self.n - 1)
        for side in ("L", "R"):
            for i in range(1, self.n):
                if np.dot(self.hand_quat[side][i], self.hand_quat[side][i - 1]) < 0:
                    self.hand_quat[side][i] = -self.hand_quat[side][i]
        # torso: one body — take the larger lean of the two arms at every sample
        pitch = np.maximum(self.pitch["L"], self.pitch["R"])
        root = np.where((self.pitch["L"] >= self.pitch["R"])[:, None], self.root["L"], self.root["R"])
        tips = {s: np.array([_point_from_ik(self.hand_pos[s][i], self.hand_quat[s][i], self.frames[s]["tip_local"]) for i in range(self.n)])
                for s in ("L", "R")}
        contacts = {s: np.array([_point_from_ik(self.hand_pos[s][i], self.hand_quat[s][i], _contact_offset(self.frames[s], self.grip_name[s][i]))
                                 for i in range(self.n)]) for s in ("L", "R")}
        self.events.sort(key=lambda e: (e.get("t_start", e.get("t", 0.0)), e.get("id", e["type"])))
        cam_cfg = (self.scene.get("camera_config") or {}).get("detail") or {}
        cam_pos = cam_look = None
        if cam_cfg.get("mode") == "subject":                       # effect close-up: frame each step's subject (device_video.motion.subject_track)
            cam_pos, cam_look = subject_track(self.steps, self._subject_pos, cam_cfg, self.t)
        ego_cfg = (self.scene.get("camera_config") or {}).get("ego") or {}
        ego_look = ego_look_track(self.steps, self._ego_subject_pos, self.t, rest=ego_cfg.get("rest_look_m"), fallback=self.look)
        meta = {"sequence_id": self.seq["sequence_id"], "seed": self.seq.get("seed"), "control_hz": self.hz, "absent_props": list(self.seq.get("absent_props") or []), "roast": self.seq.get("roast"),
                "scene_id": self.scene["scene_id"], "device_id": self.device["device_id"],
                "arm_length_R_m": float(self.scene["arm_length_R_m"]), "arm_length_L_m": float(self.scene.get("arm_length_L_m", 0.0)),
                "reach_fraction": float(self.scene.get("reach_fraction", REACH_FRACTION)),
                "hand_frame": {s: {k: ({g: np.asarray(o).round(6).tolist() for g, o in v.items()} if isinstance(v, dict) else np.asarray(v).round(6).tolist())
                                   for k, v in self.frames[s].items()} for s in ("L", "R")}}
        return Targets(t=self.t, hand_R_pos=self.hand_pos["R"], hand_R_quat=self.hand_quat["R"], hand_L_pos=self.hand_pos["L"],
                       hand_L_quat=self.hand_quat["L"], curl_R=self.curl["R"], thumb_abd_R=self.abd["R"], curl_L=self.curl["L"],
                       thumb_abd_L=self.abd["L"], look_pos=self.look, root_offset=root, spine_pitch=pitch,
                       fingertip_R_goal=tips["R"], fingertip_L_goal=tips["L"], contact_goal_R=contacts["R"], contact_goal_L=contacts["L"],
                       device_tracks=self.tracks, prop_tracks=self.props, ownership=self.own, events=self.events,
                       total_s=float(self.total), meta=meta, cam_pos=cam_pos, cam_look=cam_look, ego_look=ego_look)

    def _ego_subject_pos(self, step):
        """What the first-person gaze follows in a step: the carried prop of a pick_place and a `prop_home.<pid>` subject per
        sample (n, 3) from the planned prop track; any other subject static (3,) at the step's start (motion.ego_look_track)."""
        name = step["subject"]
        pid = step.get("prop") if step.get("action") == "pick_place" else (name[10:] if name.startswith("prop_home.") else None)
        if pid is not None and pid in self.props:
            return np.asarray(self.props[pid][:, :3], float)
        return self._subject_pos(step)

    def _subject_pos(self, step):
        """World position of a step's subject at the step's start: a scene anchor moved with its part, or a prop's planned pose."""
        name = step["subject"]
        self._cursor = self.idx(step["t_start"])
        if name.startswith("prop_home.") and name[10:] in self.props:
            return np.asarray(self.props[name[10:]][self._cursor, :3], float)
        return np.asarray(self.anchor(name)["position"], float)


def compile_sequence(seq, scene_info, device, rig, controls, grips) -> Targets:
    return _Compiler(seq, scene_info, device, rig, controls, grips).compile()


def compile_main(sequence_name, scene_dir, out_prefix) -> int:
    inputs = load_inputs(sequence_name, scene_dir)
    tg = compile_sequence(*inputs)
    tg.save(out_prefix)
    steps = [e for e in tg.events if e["type"] == "step"]
    print(f"compiled {tg.meta['sequence_id']}: {tg.total_s:.2f} s, {len(tg.t)} samples, {len(steps)} steps → {out_prefix}.npz")
    for e in steps:
        extra = f" lean={e['lean_pitch_rad']:.2f} rad d={e['shoulder_distance_m']:.3f} m" if "lean_pitch_rad" in e else ""
        print(f"  {e['t_start']:6.2f}–{e['t_end']:6.2f} s {e['id']:<10} {e['action']:<10} {e['mechanism']}{extra}")
    return 0
