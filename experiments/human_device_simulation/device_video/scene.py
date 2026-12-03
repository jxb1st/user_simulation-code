"""Scene configuration: device and human placement, anchors in world coordinates (pure Python, no bpy)."""
from pathlib import Path

import numpy as np
import yaml
from scipy.spatial.transform import Rotation as R

from device_video import transforms as T
from device_video.paths import CONFIG_DIR


def load(name_or_path):
    """Load a scene YAML (by name under config/scenes or by path) and its device adapter."""
    p = Path(name_or_path)
    if not p.exists():
        p = CONFIG_DIR / "scenes" / f"{name_or_path}.yaml"
    with open(p) as f:
        sc = yaml.safe_load(f)
    with open(CONFIG_DIR / "devices" / f"{sc['device']}.yaml") as f:
        dev = yaml.safe_load(f)
    return sc, dev


def yaw_quat(yaw_rad):
    return T.quat_scipy_to_wxyz(R.from_euler("z", yaw_rad).as_quat())


def rotate(quat_wxyz, v):
    return T.quat_wxyz_to_matrix(quat_wxyz) @ np.asarray(v, dtype=float)


def device_world_transform(sc, dev):
    x, y = sc["device_pose"]["position_xy_m"]
    base = 0.0 if sc["device_pose"].get("on_floor") else sc["support"]["top_z_m"]     # a range stands on the floor; the counter is for props
    z = base + dev["placement"]["bottom_offset_m"]
    return np.array([x, y, z], dtype=float), yaw_quat(sc["device_pose"]["yaw_rad"])


def human_world_transform(sc):
    x, y = sc["human"]["stand_position_m"]
    return np.array([x, y, 0.0], dtype=float), yaw_quat(sc["human"]["yaw_rad"])


def anchor_world(sc, dev, anchor_name):
    """Anchor position and directions in world coordinates for the device at its scene pose (zero joint configuration)."""
    if anchor_name not in dev["anchors"]:
        raise KeyError(f"device {dev['device_id']!r} has no anchor {anchor_name!r}; have {sorted(dev['anchors'])}")
    a = dev["anchors"][anchor_name]
    dpos, dquat = device_world_transform(sc, dev)
    out = {"name": anchor_name, "parent_part": a["parent_part"],
           "position": dpos + rotate(dquat, a["position_m"]),
           "grip_template": a.get("grip_template"), "approach_distance_m": a.get("approach_distance_m")}
    for key in ("normal_world", "approach_dir_world", "handle_axis_world"):
        if key in a:
            out[key.replace("_world", "")] = rotate(dquat, a[key])
    if "normal" in out and "approach_dir" not in out:
        out["approach_dir"] = out["normal"]
    if "rotation_wxyz" in a:
        _, q = T.compose(np.zeros(3), dquat, np.zeros(3), np.asarray(a["rotation_wxyz"], float))
        out["rotation_wxyz"] = q
    for key in ("on_object", "twist_rad"):                      # a place on a prop (the hopper's rim); the seat's twist (plan 2 Task 4)
        if key in a:
            out[key] = a[key]
    return out


def _l(a):
    return [float(x) for x in np.asarray(a, dtype=float).ravel()]


def resolve_for_blender(sc, dev):
    """Everything blender/assemble_scene.py needs, as plain JSON (world transforms already composed)."""
    from device_video.paths import EXPERIMENT_DIR, load_project_config, resolve
    cfg = load_project_config()
    dpos, dquat = device_world_transform(sc, dev)
    hpos, hquat = human_world_transform(sc)
    anchors = {}
    for name in dev["anchors"]:
        a = anchor_world(sc, dev, name)
        anchors[name] = {k: (_l(v) if isinstance(v, np.ndarray) else v) for k, v in a.items()}
    pivots = {}
    for pname, part in dev["parts"].items():
        if part.get("joint_type"):
            p = part_world_pivot(sc, dev, pname)
            pivots[pname] = {"pivot": _l(p["pivot"]), "axis": _l(p["axis"]), "joint_type": p["joint_type"],
                             "pivot_object": p["pivot_object"], "range": p["range"],
                             "blender_objects": part["blender_objects"]}
    rig_json = resolve(cfg["assets"]["human_rig_json"])
    controls_json = resolve(cfg["assets"]["human_controls_json"])
    props_cfg = yaml.safe_load((CONFIG_DIR / "props.yaml").read_text())
    grips_cfg = yaml.safe_load((CONFIG_DIR / "grips.yaml").read_text())["grips"]
    # grips whose contact point is the pinch centre: the assembler poses the curl at rest and measures the index/thumb midpoint
    pinch_grips = {g: {"curl": spec["curl"], "thumb_abduction_rad": float(spec.get("thumb_abduction_rad", 0.0))}
                   for g, spec in grips_cfg.items() if spec.get("contact_point") == "pinch_center"}
    props = []
    for placement in sc.get("props", []):
        spec = props_cfg["props"][placement["id"]]
        ppos, pquat = prop_home_pose(sc, dev, placement)
        grasps = {}
        for gname, g in spec.get("grasps", {}).items():               # a prop without `grasps` (the sink) is a place, never picked up
            gw = {"position": _l(ppos + rotate(pquat, g["position_m"])), "grip_template": g["grip_template"],
                  "approach_dir": _l(rotate(pquat, g["approach_dir"]))}
            if "handle_axis" in g:
                gw["handle_axis"] = _l(rotate(pquat, g["handle_axis"]))
            if "radius_m" in g:
                gw["radius_m"] = float(g["radius_m"])                      # the handle / body radius: the wrap grip's curl (Task 7)
            grasps[gname] = gw
        props.append({"id": placement["id"], "object": spec["object"], "world_pos": _l(ppos), "world_quat": _l(pquat),
                      "mass_kg": spec["mass_kg"], "bbox": spec["bbox"], "grasps_world": grasps,
                      "place_contact": spec.get("place_contact", "bottom_centre"), "variant_of": placement.get("variant_of")})
        # the prop's starting spot is a place anchor too (put it back where it came from)
        anchors[f"prop_home.{placement['id']}"] = {"name": f"prop_home.{placement['id']}", "parent_part": None,
                                                   "position": _l(ppos), "rotation_wxyz": _l(pquat), "grip_template": None,
                                                   "approach_distance_m": None}
    # scene-level place anchors in world coordinates (e.g. "tamp on the basket of the portafilter resting at its home spot")
    for name, a in sc.get("anchors", {}).items():
        anchors[name] = {"name": name, "parent_part": None, "position": _l(a["position_m"]),
                         "rotation_wxyz": _l(a.get("rotation_wxyz", [1.0, 0.0, 0.0, 0.0])), "grip_template": None, "approach_distance_m": None}
    return {"scene_id": sc["scene_id"], "device_id": dev["device_id"], "fps": sc["render"]["fps"],
            "props_blend": props_cfg["props_blend"], "props": props, "pinch_grips": pinch_grips,
            "device": {"blend": dev["scene_blend"], "root_object": f"dev.{sc['device']}.object",
                       "world_pos": _l(dpos), "world_quat": _l(dquat), "anchors_world": anchors,
                       "pivots_world": pivots, "bbox": dev["bbox"], "frame": dev["frame"]},
            "human": {"blend": cfg["assets"]["human_rig_ik_blend"], "world_pos": _l(hpos), "world_quat": _l(hquat),
                      "armature_object": "Human.rig", "controls_root": "Human.controls",
                      "rig_json": str(rig_json), "controls_json": str(controls_json)},
            "support": sc["support"], "room": sc["room"], "lights": sc["lights"], "cameras": sc["cameras"],
            "experiment_dir": str(EXPERIMENT_DIR)}


def prop_home_pose(sc, dev, placement):
    """World position and orientation of a prop's home: on the counter top at `position_xy_m` turned by `yaw_rad`, or — `at_anchor:
    <device anchor>` (plan 2 Task 4: the hopper on its seat, the lid on the hopper's rim, the burr in the throat, the filter cartridge
    in the tank) — the anchor's world pose. An unknown anchor is a KeyError; both forms at once are refused."""
    if "at_anchor" in placement:
        if "position_xy_m" in placement or "yaw_rad" in placement:
            raise ValueError(f"prop {placement['id']!r}: give either at_anchor or position_xy_m / yaw_rad, not both")
        if placement["at_anchor"] in sc.get("anchors", {}):               # a scene-level place (the basket seat on the portafilter at its home)
            a = dict(sc["anchors"][placement["at_anchor"]])
            a = {"position": np.asarray(a["position_m"], float), "rotation_wxyz": np.asarray(a.get("rotation_wxyz", [1.0, 0.0, 0.0, 0.0]), float)}
        else:
            a = anchor_world(sc, dev, placement["at_anchor"])
        if "rotation_wxyz" not in a:
            raise ValueError(f"prop {placement['id']!r}: anchor {placement['at_anchor']!r} is a hand anchor (no rotation_wxyz), not a place")
        return np.asarray(a["position"], float), np.asarray(a["rotation_wxyz"], float)
    ppos = np.array([placement["position_xy_m"][0], placement["position_xy_m"][1], sc["support"]["top_z_m"]], float)
    return ppos, yaw_quat(placement.get("yaw_rad", 0.0))


def part_world_pivot(sc, dev, part_name):
    """World pivot position and axis of a jointed part (zero configuration)."""
    part = dev["parts"][part_name]
    if part.get("joint_type") is None:
        raise ValueError(f"part {part_name!r} has no joint")
    dpos, dquat = device_world_transform(sc, dev)
    return {"pivot": dpos + rotate(dquat, part["joint_pivot_m"]), "axis": rotate(dquat, part["joint_axis_world"]),
            "joint_type": part["joint_type"], "pivot_object": part["pivot_object"],
            "range": part.get("joint_range_rad") or part.get("joint_range_m")}
