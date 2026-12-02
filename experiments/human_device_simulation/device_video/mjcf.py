"""Minimal MJCF reader for device assets: bodies, joints, geoms, meshes, materials, with MuJoCo-verified kinematics.

Only what the device adapters need is parsed (RoboCasa/NVIDIA kitchen fixtures: nested bodies with pos/quat,
hinge/slide joints, mesh/box/cylinder geoms, default classes with childclass). Orientation attributes supported:
quat (w x y z), euler (per <compiler angle>), zaxis, axisangle. Anything else raises NotImplementedError.
"""
from dataclasses import dataclass, field
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation as R

from device_video import transforms as T


@dataclass
class Joint:
    name: str
    type: str
    axis: np.ndarray
    pos: np.ndarray
    range: np.ndarray | None
    limited: bool


@dataclass
class Geom:
    name: str | None
    type: str
    mesh: str | None
    material: str | None
    pos: np.ndarray
    quat_wxyz: np.ndarray
    size: np.ndarray
    group: int
    contype: int
    conaffinity: int
    klass: str | None


@dataclass
class Body:
    name: str
    parent: str | None
    pos: np.ndarray
    quat_wxyz: np.ndarray
    joints: list = field(default_factory=list)
    visual_geoms: list = field(default_factory=list)
    collision_geoms: list = field(default_factory=list)
    region_geoms: list = field(default_factory=list)


@dataclass
class MjcfModel:
    path: Path
    bodies: list
    meshes: dict
    textures: dict
    materials: dict

    def body(self, name):
        for b in self.bodies:
            if b.name == name:
                return b
        raise KeyError(f"{self.path}: no body named {name!r}; have {[b.name for b in self.bodies]}")


def _floats(text, n, what):
    vals = np.array([float(v) for v in text.split()], dtype=float)
    if vals.shape != (n,):
        raise ValueError(f"{what} must have {n} numbers, got {text!r}")
    return vals


def _orientation(el, angle_unit, eulerseq="xyz"):
    """Return a wxyz quaternion from an element's orientation attributes (MJCF default: identity)."""
    if el.get("quat") is not None:
        q = _floats(el.get("quat"), 4, "quat")
        return q / np.linalg.norm(q)
    if el.get("euler") is not None:
        e = _floats(el.get("euler"), 3, "euler")
        # MuJoCo eulerseq: lowercase letters = intrinsic rotations (scipy uppercase), uppercase = extrinsic (scipy lowercase)
        seq = "".join(c.upper() if c.islower() else c.lower() for c in eulerseq)
        return T.quat_scipy_to_wxyz(R.from_euler(seq, e, degrees=(angle_unit == "degree")).as_quat())
    if el.get("zaxis") is not None:
        z = _floats(el.get("zaxis"), 3, "zaxis")
        z = z / np.linalg.norm(z)
        rot, _ = R.align_vectors([z], [[0.0, 0.0, 1.0]])
        return T.quat_scipy_to_wxyz(rot.as_quat())
    if el.get("axisangle") is not None:
        aa = _floats(el.get("axisangle"), 4, "axisangle")
        ang = np.deg2rad(aa[3]) if angle_unit == "degree" else aa[3]
        return T.quat_scipy_to_wxyz(R.from_rotvec(aa[:3] / np.linalg.norm(aa[:3]) * ang).as_quat())
    if el.get("xyaxes") is not None:
        raise NotImplementedError("xyaxes orientation is not supported by device_video.mjcf")
    return np.array([1.0, 0.0, 0.0, 0.0])


def _collect_defaults(root):
    """class name -> {element tag -> {attr: value}}, with nested classes inheriting from their parent class."""
    classes = {}

    def walk(el, inherited):
        name = el.get("class", "main")
        merged = {tag: dict(attrs) for tag, attrs in inherited.items()}
        for child in el:
            if child.tag == "default":
                continue
            merged.setdefault(child.tag, {}).update(child.attrib)
        classes[name] = merged
        for child in el:
            if child.tag == "default":
                walk(child, merged)

    for d in root.findall("default"):
        walk(d, {})
    return classes


def _attr(el, tag, name, classes, klass, default=None):
    if el.get(name) is not None:
        return el.get(name)
    for c in (klass, "main"):
        if c and c in classes and name in classes[c].get(tag, {}):
            return classes[c][tag][name]
    return default


def _parse_geom(el, classes, klass, angle_unit, eulerseq="xyz"):
    gtype = _attr(el, "geom", "type", classes, klass, "sphere")
    size_txt = _attr(el, "geom", "size", classes, klass, "0")
    return Geom(name=el.get("name"), type=gtype, mesh=_attr(el, "geom", "mesh", classes, klass),
                material=_attr(el, "geom", "material", classes, klass),
                pos=_floats(_attr(el, "geom", "pos", classes, klass, "0 0 0"), 3, "geom pos"),
                quat_wxyz=_orientation(el, angle_unit, eulerseq),
                size=np.array([float(v) for v in size_txt.split()], dtype=float),
                group=int(_attr(el, "geom", "group", classes, klass, "0")),
                contype=int(_attr(el, "geom", "contype", classes, klass, "1")),
                conaffinity=int(_attr(el, "geom", "conaffinity", classes, klass, "1")), klass=klass)


def _parse_joint(el, classes, klass, angle_unit):
    jtype = _attr(el, "joint", "type", classes, klass, "hinge")
    rng = el.get("range") or (classes.get(klass or "", {}).get("joint", {}).get("range"))
    limited_txt = _attr(el, "joint", "limited", classes, klass, "auto")
    limited = (limited_txt == "true") if limited_txt in ("true", "false") else rng is not None
    rng_v = _floats(rng, 2, "joint range") if rng is not None else None
    if rng_v is not None and jtype == "hinge" and angle_unit == "degree":
        rng_v = np.deg2rad(rng_v)
    return Joint(name=el.get("name", ""), type=jtype,
                 axis=_floats(_attr(el, "joint", "axis", classes, klass, "0 0 1"), 3, "joint axis"),
                 pos=_floats(_attr(el, "joint", "pos", classes, klass, "0 0 0"), 3, "joint pos"),
                 range=rng_v, limited=limited)


def load(path) -> MjcfModel:
    path = Path(path)
    root = ET.parse(path).getroot()
    compiler = root.find("compiler")
    angle_unit = compiler.get("angle", "degree") if compiler is not None else "degree"
    eulerseq = compiler.get("eulerseq", "xyz") if compiler is not None else "xyz"
    for tag in ("include", "frame"):
        if root.iter(tag) and next(root.iter(tag), None) is not None:
            raise NotImplementedError(f"{path}: <{tag}> elements are not supported by device_video.mjcf")
    classes = _collect_defaults(root)
    meshes, textures, materials = {}, {}, {}
    asset = root.find("asset")
    if asset is not None:
        for m in asset.findall("mesh"):
            for attr in ("scale", "refpos", "refquat"):
                if m.get(attr) is not None:
                    raise NotImplementedError(f"{path}: <mesh {attr}=...> is not supported (mesh {m.get('name')!r}); "
                                              "import would not match MuJoCo")
            meshes[m.get("name", Path(m.get("file")).stem)] = m.get("file")
        for t in asset.findall("texture"):
            textures[t.get("name")] = t.get("file")
        for mat in asset.findall("material"):
            materials[mat.get("name")] = {"texture": mat.get("texture"), "rgba": mat.get("rgba")}
    bodies = []

    def walk(el, parent_name, klass):
        klass = el.get("childclass", klass)
        for child in el:
            if child.tag != "body":
                continue
            name = child.get("name") or f"body_{len(bodies) + 1}"
            b = Body(name=name, parent=parent_name, pos=_floats(child.get("pos", "0 0 0"), 3, "body pos"),
                     quat_wxyz=_orientation(child, angle_unit, eulerseq))
            bodies.append(b)
            body_klass = child.get("childclass", klass)
            for g in child.findall("geom"):
                geom = _parse_geom(g, classes, g.get("class", body_klass), angle_unit, eulerseq)
                if geom.contype or geom.conaffinity:
                    b.collision_geoms.append(geom)
                elif geom.type == "mesh":
                    b.visual_geoms.append(geom)
                else:
                    b.region_geoms.append(geom)
            for j in child.findall("joint"):
                b.joints.append(_parse_joint(j, classes, j.get("class", body_klass), angle_unit))
            walk(child, name, body_klass)

    worldbody = root.find("worldbody")
    if worldbody is None:
        raise ValueError(f"{path}: no <worldbody>")
    walk(worldbody, None, None)
    return MjcfModel(path=path, bodies=bodies, meshes=meshes, textures=textures, materials=materials)


def world_pose(model: MjcfModel, body_name: str):
    """World (pos, quat_wxyz) of a body in the zero configuration, composing the parent chain."""
    chain = []
    b = model.body(body_name)
    while b is not None:
        chain.append(b)
        b = model.body(b.parent) if b.parent is not None else None
    pos, quat = np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0])
    for b in reversed(chain):
        pos, quat = T.compose(pos, quat, b.pos, b.quat_wxyz)
    return pos, quat


def joint_world(model: MjcfModel, body_name: str, joint_index: int = 0):
    """World pivot position and axis direction of a joint in the zero configuration."""
    b = model.body(body_name)
    j = b.joints[joint_index]
    pos, quat = world_pose(model, body_name)
    rot = T.quat_wxyz_to_matrix(quat)
    return pos + rot @ j.pos, rot @ j.axis
