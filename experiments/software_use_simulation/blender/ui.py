"""UI programs (design Part 3): a parsed sentence (swsim.actions.Parsed) + the scene graph + the program's names map → a list of
UIStep, one whole tick each: warp (the cursor travels to an anchor), menu (a real pop-up), op / set / mode (the change), sculpt
(one stroke per tick), hold (nothing). Pure Python: no bpy here; blender/exec.py runs the steps inside the GUI."""
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ANCHORS_FILE = HERE.parent / "config" / "ui_anchors.yaml"
TICK_S = 1.2

_doc = yaml.safe_load(ANCHORS_FILE.read_text())
ANCHORS = _doc["anchors"]
DYNAMIC = tuple(_doc["dynamic"])

PRIMITIVE_OPS = {"torus": "mesh.primitive_torus_add", "uv sphere": "mesh.primitive_uv_sphere_add", "ico sphere": "mesh.primitive_ico_sphere_add",
                 "cube": "mesh.primitive_cube_add", "plane": "mesh.primitive_plane_add", "cylinder": "mesh.primitive_cylinder_add",
                 "circle": "mesh.primitive_circle_add", "cone": "mesh.primitive_cone_add", "monkey": "mesh.primitive_monkey_add", "grid": "mesh.primitive_grid_add"}
MODIFIER_TYPES = {"subdivision surface": "SUBSURF", "subdivision": "SUBSURF", "solidify": "SOLIDIFY", "geometry nodes": "NODES", "mirror": "MIRROR",
                  "array": "ARRAY", "displace": "DISPLACE", "bevel": "BEVEL", "shrinkwrap": "SHRINKWRAP"}
MODIFIER_PROPS = {"thickness": "thickness", "offset": "offset", "levels": "levels", "levels viewport": "levels", "viewport levels": "levels",
                  "levels render": "render_levels", "render levels": "render_levels", "count": "count", "width": "width", "segments": "segments",
                  "strength": "strength"}
PRIMITIVE_PROPS = {"major radius": "major_radius", "minor radius": "minor_radius", "major segments": "major_segments", "minor segments": "minor_segments",
                   "radius": "radius", "size": "size", "segments": "segments", "ring count": "ring_count", "rings": "ring_count", "depth": "depth",
                   "subdivisions": "subdivisions", "vertices": "vertices"}
MODES = {"object": "OBJECT", "edit": "EDIT", "sculpt": "SCULPT", "weight paint": "WEIGHT_PAINT", "vertex paint": "VERTEX_PAINT"}
SHADING = {"solid": "SOLID", "wireframe": "WIREFRAME", "material preview": "MATERIAL", "material": "MATERIAL", "rendered": "RENDERED"}
WORKSPACES = {"uv editing": "UV Editing", "geometry nodes": "Geometry Nodes", "texture paint": "Texture Paint"}
NODE_IDS = {"distribute points on faces": "GeometryNodeDistributePointsOnFaces", "instance on points": "GeometryNodeInstanceOnPoints",
            "object info": "GeometryNodeObjectInfo", "realize instances": "GeometryNodeRealizeInstances", "join geometry": "GeometryNodeJoinGeometry",
            "random value": "FunctionNodeRandomValue", "set material": "GeometryNodeSetMaterial", "collection info": "GeometryNodeCollectionInfo",
            "group input": "NodeGroupInput", "group output": "NodeGroupOutput"}
COLORS = {"red": (0.8, 0.05, 0.05), "orange": (0.9, 0.45, 0.05), "yellow": (0.9, 0.8, 0.1), "green": (0.1, 0.6, 0.15), "blue": (0.1, 0.3, 0.85),
          "purple": (0.5, 0.15, 0.7), "pink": (0.9, 0.4, 0.6), "brown": (0.45, 0.25, 0.1), "white": (0.9, 0.9, 0.9), "black": (0.02, 0.02, 0.02),
          "gray": (0.5, 0.5, 0.5), "grey": (0.5, 0.5, 0.5), "beige": (0.85, 0.75, 0.55), "chocolate": (0.3, 0.15, 0.05), "cream": (0.95, 0.9, 0.75)}
UI_WORDS = {"properties panel": "props:tab:OBJECT", "properties editor": "props:tab:OBJECT", "outliner": "outliner:top", "timeline": "timeline:play",
            "viewport": "viewport:center", "add menu": "header:add", "modifier panel": "props:tab:MODIFIER", "material panel": "props:tab:MATERIAL",
            "node editor": "node_editor:center"}
BRUSH_TILES = {"draw": 0, "clay": 2, "clay strips": 3, "inflate": 6, "crease": 8, "smooth": 9, "flatten": 10, "grab": 15, "elastic deform": 16, "snake hook": 17}
WORD_COUNTS = {"once": 1, "twice": 2, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
SELECTION = ("selection", "selected", "selected object", "selected objects", "selected vertices", "it")


@dataclass
class UIStep:
    kind: str                      # warp | menu | op | set | mode | sculpt | hold
    anchor: str = None             # warp: the anchor id (ANCHORS or a dynamic prefix)
    name: str = None               # menu: menu id · op: operator / executor id · set: property spec · mode: the mode · sculpt: the brush
    args: dict = field(default_factory=dict)
    ticks: int = 1

    def as_dict(self):
        return {"kind": self.kind, "anchor": self.anchor, "name": self.name, "args": dict(self.args), "ticks": int(self.ticks)}

    @classmethod
    def from_dict(cls, d):
        return cls(kind=d["kind"], anchor=d.get("anchor"), name=d.get("name"), args=dict(d.get("args") or {}), ticks=int(d.get("ticks", 1)))


def anchor_known(anchor):
    return anchor in ANCHORS or anchor.startswith(DYNAMIC)


def ticks_of(steps):
    return sum(int(s.ticks) for s in steps)


# ---- values
def _strip_article(ref):
    r = " ".join(str(ref).strip().lower().split())
    for a in ("the ", "an ", "a "):
        if r.startswith(a):
            return r[len(a):]
    return r


def parse_amount(text):
    """("2 m") → (2.0, "m"); degrees → "deg"; "50 %" → (0.5, "%"); a bare number → (x, None); "2x" → (2.0, "x"). cm / mm become m."""
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*(m|cm|mm|degrees?|°|%|x)?\s*$", str(text))
    if not m:
        raise ValueError(f"not an amount: {text!r}")
    v, unit = float(m.group(1)), m.group(2)
    if unit in ("degrees", "degree", "°"):
        return v, "deg"
    if unit == "%":
        return v / 100.0, "%"
    if unit == "cm":
        return v / 100.0, "m"
    if unit == "mm":
        return v / 1000.0, "m"
    return v, unit


def parse_value(text):
    t = str(text).strip().lower()
    if t in ("on", "true", "yes"):
        return True
    if t in ("off", "false", "no"):
        return False
    if re.match(r"^-?\d+$", t):
        return int(t)
    try:
        return parse_amount(t)[0]
    except ValueError:
        return str(text).strip()


def parse_duration(text):
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(s|sec|seconds?|min(?:utes?)?)\s*$", str(text))
    if not m:
        raise ValueError(f"not a duration: {text!r}")
    v = float(m.group(1))
    return v * 60.0 if m.group(2).startswith("min") else v


def parse_count(text):
    if text is None:
        return 1
    t = str(text).strip().lower()
    if t.isdigit():
        return int(t)
    if t in WORD_COUNTS:
        return WORD_COUNTS[t]
    m = re.match(r"^(\w+) times$", t)
    if m and (m.group(1).isdigit() or m.group(1) in WORD_COUNTS):
        return int(m.group(1)) if m.group(1).isdigit() else WORD_COUNTS[m.group(1)]
    raise ValueError(f"not a count: {text!r}")


def axis_index(axis):
    return "xyz".index(str(axis).strip().lower())


def color_rgb(text):
    t = str(text).strip().lower()
    if t in COLORS:
        return COLORS[t]
    m = re.match(r"^#([0-9a-f]{6})$", t)
    if m:
        h = m.group(1)
        return tuple(round(int(h[i:i + 2], 16) / 255.0, 3) for i in (0, 2, 4))
    raise ValueError(f"not a colour: {text!r}")


def _objects(graph):
    return [n for n, v in graph["nodes"].items() if v["kind"] == "object"]


def bind_object(ref, graph, names):
    """The Blender object a reference means, or None for the selection; KeyError (naming the objects and roles) when nothing fits."""
    r = _strip_article(ref)
    if r in SELECTION:
        return None
    objs = _objects(graph)
    low = {n.lower(): n for n in objs}
    if r in ("active object", "active"):
        active = graph["nodes"]["blender"]["attrs"].get("active")
        if active is None:
            raise KeyError("no active object")
        return active
    for role, name in (names or {}).items():
        if r == role.lower() and name in objs:
            return name
    if r in low:
        return low[r]
    base = [n for n in objs if n.lower().split(".")[0] == r]
    if len(base) == 1:
        return base[0]
    if len(base) > 1:
        raise KeyError(f"{ref!r} is ambiguous: {', '.join(sorted(base))}; say the full name or the role")
    by_type = {"camera": "CAMERA", "light": "LIGHT", "lamp": "LIGHT", "sun": "LIGHT"}
    if r in by_type:
        hits = [n for n in objs if graph["nodes"][n]["attrs"]["type"] == by_type[r]]
        if len(hits) == 1:
            return hits[0]
    raise KeyError(f"no object {ref!r}; objects: {', '.join(sorted(objs))}; roles: {', '.join(f'{k} = {v}' for k, v in (names or {}).items()) or 'none'}")


# ---- the plans
def _vec(axis, value):
    v = [0.0, 0.0, 0.0]
    v[axis_index(axis)] = float(value)
    return v


def _obj_anchor(name):
    return f"object:{name}" if name else "viewport:center"


def _active(graph):
    return graph["nodes"]["blender"]["attrs"].get("active")


def _props(tab, *steps):
    return [UIStep("warp", anchor=f"props:tab:{tab}"), UIStep("set", name="props.context", args={"value": tab}), *steps]


def _select_first(name, graph):
    """Two steps that make `name` the active object when it is not yet: the cursor goes to its outliner row and clicks it (the
    properties editor shows the active object's tabs)."""
    if name and _active(graph) != name:
        return [UIStep("warp", anchor=f"outliner:{name}"), UIStep("op", name="select", args={"object": name})]
    return []


def plan(parsed, graph, names):
    """UIStep list of a parsed sentence on this graph. KeyError: unknown family, or a reference that does not bind."""
    a = dict(parsed.args)
    fam = parsed.family
    bind = lambda key="object": bind_object(a[key], graph, names) if a.get(key) else None   # noqa: E731
    W, S, M = (lambda anc: UIStep("warp", anchor=anc)), (lambda n, **kw: UIStep("set", name=n, args=kw)), (lambda n: UIStep("menu", name=n))
    O = lambda n, **kw: UIStep("op", name=n, args=kw)                                        # noqa: E731

    if fam == "look_at":
        r = _strip_article(a["object"])
        if r in UI_WORDS:
            return [W(UI_WORDS[r])]
        return [W(_obj_anchor(bind()))]
    if fam == "wait":
        return [W("viewport:center"), UIStep("hold", ticks=max(1, math.ceil(parse_duration(a["dur"]) / TICK_S - 1e-9)))]
    if fam == "read":
        r = _strip_article(a["object"])
        if r.endswith("modifier"):
            return _props("MODIFIER", O("read", target="modifier", type=MODIFIER_TYPES.get(r.replace(" modifier", ""), r), property=a["property"]))
        return _props("OBJECT", O("read", target="object", object=bind(), property=a["property"]))
    if fam == "switch_workspace":
        ws = WORKSPACES.get(a["workspace"].lower(), a["workspace"].title())
        return [W(f"workspace:{ws}"), S("window.workspace", value=ws)]
    if fam == "set_shading":
        key = SHADING[a["shading"].lower()]
        return [W(f"shading:{key}"), S("view3d.shading", value=key)]
    if fam == "orbit_view":
        deg = parse_amount(a["amount"])[0]
        direction = a.get("leftright") or a.get("updown")
        return [W("viewport:center"), O("view3d.orbit", degrees=deg, direction=direction)]
    if fam == "zoom_view":
        return [W("viewport:center"), O("view3d.zoom", direction=a["inout"], steps=parse_count(a.get("count")))]
    if fam == "frame_view":
        return [W("viewport:center"), O("view3d.frame", object=bind())]
    if fam == "select":
        if not a.get("object"):
            return [W("viewport:center"), O("object.select_all", action="SELECT")]
        name = bind()
        return [W(f"outliner:{name}"), O("select", object=name)]
    if fam == "deselect":
        if not a.get("object"):
            return [W("viewport:center"), O("object.select_all", action="DESELECT")]
        name = bind()
        return [W(f"outliner:{name}"), O("deselect", object=name)]
    if fam == "set_mode":
        return [W("header:mode"), UIStep("mode", name=MODES[a["mode"].lower()], args={"object": _active(graph)})]
    if fam == "select_half":
        return [W("tool:select_box"), O("box_select_half", object=bind() or _active(graph), half=a["half"])]
    if fam == "add_primitive":
        prim = a["primitive"].lower()
        params = {}
        if a.get("property"):
            key = PRIMITIVE_PROPS.get(a["property"].lower())
            if key is None:
                raise KeyError(f"no such setting of a {prim}: {a['property']!r}; settings: {', '.join(PRIMITIVE_PROPS)}")
            params[key] = parse_value(a["value"])
        return [W("header:add"), M("VIEW3D_MT_add"), O(PRIMITIVE_OPS[prim], primitive=prim, **params)]
    if fam == "delete":
        if not a.get("object"):
            return [W("viewport:center"), O("delete_selection")]
        name = bind()
        return [W(f"outliner:{name}"), O("delete_object", object=name)]
    if fam == "move":
        name = bind()
        v, _ = parse_amount(a["amount"])
        return [W(_obj_anchor(name)), O("transform.translate", value=_vec(a["axis"], v), object=name)]
    if fam == "rotate":
        name = bind()
        return [W(_obj_anchor(name)), O("transform.rotate", value=parse_amount(a["amount"])[0], axis=a["axis"].upper(), object=name)]
    if fam == "scale":
        name = bind()
        f = parse_amount(a["amount"])[0]
        value = _vec(a["axis"], f) if a.get("axis") else [f, f, f]
        if a.get("axis"):
            value = [x if x else 1.0 for x in value]
        return [W(_obj_anchor(name)), O("transform.resize", value=value, object=name)]
    if fam == "extrude":
        return [W("viewport:center"), O("extrude", value=_vec(a["axis"], parse_amount(a["amount"])[0]))]
    if fam == "duplicate":
        name = bind()
        return [W(_obj_anchor(name)), O("duplicate", object=name)]
    if fam == "separate":
        return [W("viewport:center"), M("VIEW3D_MT_edit_mesh"), O("mesh.separate", type="SELECTED")]
    if fam == "shade":
        name = bind()
        op = "object.shade_smooth" if a["smoothflat"].lower() == "smooth" else "object.shade_flat"
        return [W(_obj_anchor(name)), M("VIEW3D_MT_object_context_menu"), O(op, object=name)]
    if fam == "proportional":
        steps = [W("header:proportional"), S("tool_settings.use_proportional_edit", value=a["on_off"].lower() == "on")]
        if a.get("amount"):
            steps.append(S("tool_settings.proportional_size", value=parse_amount(a["amount"])[0]))
        return steps
    if fam == "add_modifier":
        name = bind() or _active(graph)
        return _select_first(name, graph) + _props("MODIFIER", W("props:add_modifier"), M("OBJECT_MT_modifier_add"),
                                                   O("object.modifier_add", type=MODIFIER_TYPES[a["modifier"].lower()], object=name))
    if fam == "set_modifier":
        prop = MODIFIER_PROPS.get(a["property"].lower())
        if prop is None:
            raise KeyError(f"no such modifier setting {a['property']!r}; settings: {', '.join(MODIFIER_PROPS)}")
        return _props("MODIFIER", W("props:field"), S("modifier", object=_active(graph), type=MODIFIER_TYPES[a["modifier"].lower()], property=prop, value=parse_value(a["value"])))
    if fam == "apply_modifier":
        return _props("MODIFIER", W("props:field"), O("object.modifier_apply", type=MODIFIER_TYPES[a["modifier"].lower()], object=_active(graph)))
    if fam == "move_modifier":
        op = "object.modifier_move_up" if a["updown"].lower() == "up" else "object.modifier_move_down"
        return _props("MODIFIER", W("props:field"), O(op, type=MODIFIER_TYPES[a["modifier"].lower()], object=_active(graph)))
    if fam == "sculpt":
        brush = a["brush"].lower()
        n = parse_count(a.get("count"))
        name = bind() or _active(graph)
        steps = [] if graph["nodes"]["blender"]["attrs"].get("mode") == "SCULPT" else [W("header:mode"), UIStep("mode", name="SCULPT", args={"object": name})]
        return steps + [W(f"brush:{BRUSH_TILES[brush]}"), UIStep("sculpt", name=brush, args={"object": name, "strokes": n}, ticks=n)]
    if fam == "new_material":
        name = bind()
        return _select_first(name, graph) + _props("MATERIAL", W("props:new_material"), O("material.new", object=name, name=a.get("name")))
    if fam == "set_color":
        name = bind()
        return _select_first(name, graph) + _props("MATERIAL", W("props:base_color"), S("material.base_color", object=name, rgb=list(color_rgb(a["color"]))))
    if fam == "rename":
        name = bind()
        if "material of" in parsed.text.lower():
            return _select_first(name, graph) + _props("MATERIAL", S("material.name", object=name, name=a["name"]))
        return [W(f"outliner:{name}"), S("object.name", object=name, name=a["name"])]
    if fam == "go_to_frame":
        n = int(a["frame"])
        return [W(f"timeline:frame:{n}"), S("scene.frame_current", value=n)]
    if fam == "keyframe":
        name = bind()
        return [W(_obj_anchor(name)), O("keyframe_insert", object=name, path="location")]
    if fam == "set_end_frame":
        return [W("timeline:end"), S("scene.frame_end", value=int(a["frame"]))]
    if fam == "playback":
        if parsed.text.lower().startswith("play"):
            return [W("timeline:play"), O("screen.animation_play")]
        return [W("timeline:play"), O("screen.animation_cancel")]
    if fam == "add_node":
        return [W("node_editor:add"), M("NODE_MT_add"), O("node.add", type=NODE_IDS[a["node"].lower()], object=_active(graph))]
    if fam == "connect_nodes":
        src, dst = NODE_IDS[a["node"].lower()], NODE_IDS[a["node2"].lower()]
        return [W(f"node:{src}"), O("node.link", src=src, dst=dst, object=_active(graph))]
    if fam == "set_node":
        node = NODE_IDS[a["node"].lower()]
        return [W(f"node:{node}"), S("node.input", node=node, property=a["property"], value=parse_value(a["value"]), object=_active(graph))]
    if fam == "set_instance":
        name = bind()
        return [W("node:GeometryNodeObjectInfo"), S("node.input", node="GeometryNodeObjectInfo", property="object", value=name, object=_active(graph))]
    if fam == "set_property":
        name = bind()
        return _select_first(name, graph) + _props("OBJECT", W("props:field"), S("object.property", object=name, property=a["property"].lower(), value=parse_value(a["value"])))
    if fam == "undo":
        return [W("viewport:center"), O("ed.undo")]
    raise KeyError(f"no UI program for family {fam!r}")
