"""Device descriptions: MJCF → plain JSON with world poses, consumed by blender/build_device.py (no scipy in Blender)."""
import json
from pathlib import Path

import numpy as np

from device_video import mjcf, transforms as T


def _l(a):
    return [float(x) for x in np.asarray(a).ravel()]


def _geom_dict(g, body_pos, body_quat, mesh_files):
    wpos, wquat = T.compose(body_pos, body_quat, g.pos, g.quat_wxyz)
    d = {"name": g.name, "type": g.type, "size": _l(g.size), "local_pos": _l(g.pos), "local_quat": _l(g.quat_wxyz),
         "world_pos": _l(wpos), "world_quat": _l(wquat), "material": g.material, "group": g.group}
    if g.type == "mesh":
        if g.mesh not in mesh_files:
            raise KeyError(f"geom {g.name!r} references unknown mesh {g.mesh!r}")
        d["mesh"] = g.mesh
        d["mesh_file"] = mesh_files[g.mesh]
    return d


def describe_mjcf(path) -> dict:
    path = Path(path).resolve()
    m = mjcf.load(path)
    root = path.parent
    mesh_files = {name: str((root / f).resolve()) for name, f in m.meshes.items()}
    for name, f in mesh_files.items():
        if not Path(f).exists():
            raise FileNotFoundError(f"mesh {name!r}: {f} does not exist")
    materials = {}
    for name, mat in m.materials.items():
        tex = m.textures.get(mat["texture"]) if mat["texture"] else None
        materials[name] = {"texture_file": str((root / tex).resolve()) if tex else None,
                           "rgba": [float(v) for v in mat["rgba"].split()] if mat["rgba"] else None}
    bodies = []
    for b in m.bodies:
        wpos, wquat = mjcf.world_pose(m, b.name)
        rot = T.quat_wxyz_to_matrix(wquat)
        joints = []
        for j in b.joints:
            joints.append({"name": j.name, "type": j.type, "local_axis": _l(j.axis), "local_pos": _l(j.pos),
                           "world_pivot": _l(wpos + rot @ j.pos), "world_axis": _l(rot @ j.axis / np.linalg.norm(j.axis)),
                           "range": _l(j.range) if j.range is not None else None, "limited": bool(j.limited)})
        bodies.append({"name": b.name, "parent": b.parent, "local_pos": _l(b.pos), "local_quat": _l(b.quat_wxyz),
                       "world_pos": _l(wpos), "world_quat": _l(wquat), "joints": joints,
                       "visual_geoms": [_geom_dict(g, wpos, wquat, mesh_files) for g in b.visual_geoms],
                       "collision_geoms": [_geom_dict(g, wpos, wquat, mesh_files) for g in b.collision_geoms],
                       "region_geoms": [_geom_dict(g, wpos, wquat, mesh_files) for g in b.region_geoms]})
    return {"source": str(path), "device_dir": str(root), "units": "m", "quaternion_order": "wxyz",
            "meshes": mesh_files, "materials": materials, "bodies": bodies}


def describe_main(mjcf_path, out) -> int:
    d = describe_mjcf(mjcf_path)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=1))
    nj = sum(len(b["joints"]) for b in d["bodies"])
    print(f"describe: {len(d['bodies'])} bodies, {nj} joints, {len(d['meshes'])} meshes → {out}")
    return 0
