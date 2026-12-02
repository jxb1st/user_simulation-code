"""FakeBlender: the server protocol in-process over a toy state machine on the fixture graphs, so the engine, the rollout and the
record run on the login node. The effects are the few the programs need; the real server is the truth."""
import copy
import json
import sys
from pathlib import Path

from swsim.agents import FakeAssistant, FakeUser                       # noqa: F401  (re-exported: the fakes live together)
from swsim.constants import TICK_S
from swsim.paths import BLENDER_SCRIPTS, EXP_DIR

if str(BLENDER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BLENDER_SCRIPTS))
import capture                                                          # noqa: E402
import numpy as np                                                      # noqa: E402

FIXTURES = EXP_DIR / "tests" / "fixtures"
FILE_TO_FIXTURE = {"donut_base_start.blend": "graph_blender_donut_base.json", "donut_materials_start.blend": "graph_blender_donut_materials.json",
                   "donut_fall_start.blend": "graph_blender_donut_fall.json", "donut_sprinkles_start.blend": "graph_blender_donut_sprinkles.json"}
PRIM_VERTS = {"torus": 576, "uv sphere": 482, "ico sphere": 42, "cube": 8, "plane": 4, "cylinder": 64, "circle": 32, "cone": 33, "monkey": 507, "grid": 100}
NODE_FLAG = {"GeometryNodeDistributePointsOnFaces": "has_distribute", "GeometryNodeInstanceOnPoints": "has_instance", "GeometryNodeObjectInfo": "has_object_info",
             "GeometryNodeRealizeInstances": "has_realize", "GeometryNodeJoinGeometry": "has_join", "GeometryNodeSetMaterial": "has_set_material"}


class FakeError(RuntimeError):
    pass


def _new_object(name, verts):
    return {"kind": "object", "attrs": {"type": "MESH", "verts": verts, "faces": verts, "location": {"x": 0.0, "y": 0.0, "z": 0.0},
                                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0}, "scale": {"x": 1.0, "y": 1.0, "z": 1.0}, "smooth": False, "selected": True,
                                        "active": True, "mode": "OBJECT", "modifiers": {}, "n_modifiers": 0, "modifier_types": [], "materials": [],
                                        "n_materials": 0, "material": None, "base_color": None, "keyframes": [], "n_keyframes": 0, "keyframe_z_drop": 0.0,
                                        "has_geometry_nodes": False, "nodes": {"n_nodes": 0, "n_links": 0, "node_types": [], "has_distribute": False,
                                                                                 "has_instance": False, "has_object_info": False, "has_realize": False,
                                                                                 "has_join": False, "has_set_material": False}, "instances": 0}}


class FakeBlender:
    def __init__(self, frames_dir=None, graph0=None):
        self.frames_dir = Path(frames_dir) if frames_dir else None
        self.graph0 = graph0
        self.g = None
        self.tick = 0
        self.queue = []
        self.last_add = None
        self._kz = {}

    # ---- protocol
    def call(self, cmd, **kw):
        fn = getattr(self, f"c_{cmd}", None)
        if fn is None:
            return {"ok": False, "error": f"unknown command {cmd!r}"}
        return fn(**kw)

    def c_hello(self):
        return {"ok": True, "blender": "fake", "window": [1920, 1080], "workspace": "Layout", "areas": []}

    def c_reset(self, file, frames_dir=None):
        if self.graph0 is not None:
            g = self.graph0
        else:
            fx = FILE_TO_FIXTURE.get(Path(file).name)
            if fx is None:
                return {"ok": False, "error": f"no such file {file}"}
            g = json.loads((FIXTURES / fx).read_text())
        self.g = copy.deepcopy(g)
        self.g["t"] = 0.0
        self.tick, self.queue, self.last_add, self._kz = 0, [], None, {}
        if frames_dir:
            self.frames_dir = Path(frames_dir)
        frame = None
        if self.frames_dir:
            self.frames_dir.mkdir(parents=True, exist_ok=True)
            frame = str(self.frames_dir / "frame_00000.png")
            capture.write_png(frame, np.full((2, 2, 3), 60, dtype=np.uint8))
        return {"ok": True, "graph": copy.deepcopy(self.g), "tick": 0, "frame": frame}

    def c_issue(self, steps, action=None):
        if not steps:
            return {"ok": False, "error": "issue needs a non-empty list of steps"}
        for i, s in enumerate(steps):
            self.queue.append({"action": action, "index": i, "step": s, "left": int(s.get("ticks", 1))})
        return {"ok": True, "ticks": sum(int(s.get("ticks", 1)) for s in steps), "queue": len(self.queue)}

    def c_tick(self):
        done = []
        if self.queue:
            item = self.queue[0]
            try:
                fb = self.apply(item["step"])
                item["left"] -= 1
                if item["left"] <= 0:
                    self.queue.pop(0)
                    done.append({"action": item["action"], "index": item["index"], "ok": True, "feedback": fb, "step": item["step"]})
            except FakeError as e:
                self.queue = [q for q in self.queue if q["action"] != item["action"]]
                done.append({"action": item["action"], "index": item["index"], "ok": False, "error": str(e), "step": item["step"]})
        self.tick += 1
        self.g["t"] = round(self.tick * TICK_S, 4)
        frame = None
        if self.frames_dir:
            self.frames_dir.mkdir(parents=True, exist_ok=True)
            frame = str(self.frames_dir / f"frame_{self.tick:05d}.png")
            capture.write_png(frame, np.full((2, 2, 3), 60, dtype=np.uint8))
        running = None
        if self.queue:
            q = self.queue[0]
            running = {"action": q["action"], "index": q["index"], "ticks_left": q["left"], "kind": q["step"]["kind"]}
        return {"ok": True, "tick": self.tick, "t": self.g["t"], "frame": frame, "mean": 60.0, "graph": copy.deepcopy(self.g), "running": running,
                "done": done, "queue": sum(q["left"] for q in self.queue)}

    def c_state(self):
        return {"ok": True, "graph": copy.deepcopy(self.g), "tick": self.tick}

    def c_save(self, path):
        return {"ok": True, "path": path}

    def c_quit(self):
        return {"ok": True}

    # ---- the toy state machine
    @property
    def dev(self):
        return self.g["nodes"]["blender"]["attrs"]

    def obj(self, name):
        if name is None:
            name = self.dev.get("active")
            if name is None:
                raise FakeError("no active object")
        n = self.g["nodes"].get(name)
        if n is None or n["kind"] != "object":
            raise FakeError(f"no object {name!r}")
        return name, n["attrs"]

    def apply(self, step):
        kind, name, a = step["kind"], step.get("name"), step.get("args") or {}
        if kind in ("warp", "hold"):
            return "ok"
        if kind == "menu":
            self.dev["menu"] = name
            return f"menu {name}"
        if kind == "mode":
            on, o = self.obj(a.get("object"))
            if name != "OBJECT" and o["type"] != "MESH":
                raise FakeError(f"{on} is a {o['type'].lower()}: only a mesh has {name.lower()} mode")
            self.dev["mode"] = name
            o["mode"] = name
            return f"{on} in {name.lower()} mode"
        if kind == "sculpt":
            self.dev["sculpt_strokes"] = self.dev.get("sculpt_strokes", 0) + 1
            return f"{name} stroke"
        if kind == "op":
            return self.op(name, a)
        if kind == "set":
            return self.set(name, a)
        raise FakeError(f"unknown step kind {kind!r}")

    def _unique(self, base):
        name, k = base, 0
        while name in self.g["nodes"]:
            k += 1
            name = f"{base}.{k:03d}"
        return name

    def op(self, name, a):
        nodes = self.g["nodes"]
        if name.startswith("mesh.primitive_"):
            prim = a.get("primitive", "torus")
            base = {"uv sphere": "Sphere", "ico sphere": "Icosphere", "monkey": "Suzanne"}.get(prim, prim.title())
            n = self._unique(base)
            verts = PRIM_VERTS.get(prim, 100)
            if prim == "torus" and ("major_segments" in a or "minor_segments" in a):
                verts = int(a.get("major_segments", 48)) * int(a.get("minor_segments", 12))
            nodes[n] = _new_object(n, verts)
            self.dev["active"], self.dev["selected"], self.dev["n_objects"] = n, [n], self.dev.get("n_objects", 0) + 1
            self.last_add = {"object": n, "params": {k: v for k, v in a.items() if k != "primitive"}, "prim": prim}
            return f"added {n}"
        if name == "select":
            on, _ = self.obj(a["object"])
            self.dev["active"], self.dev["selected"] = on, [on]
            return f"{on} selected and active"
        if name == "object.select_all":
            self.dev["selected"] = [k for k, v in nodes.items() if v["kind"] == "object"] if a.get("action") == "SELECT" else []
            return a.get("action", "").lower()
        if name == "deselect":
            self.dev["selected"] = [s for s in self.dev.get("selected", []) if s != a["object"]]
            return "deselected"
        if name in ("delete_object", "delete_selection"):
            targets = [a["object"]] if name == "delete_object" else list(self.dev.get("selected", []))
            for t in targets:
                nodes.pop(t, None)
            self.dev["n_objects"] = len([v for v in nodes.values() if v["kind"] == "object"])
            if self.dev.get("active") in targets:
                self.dev["active"] = None
            return f"deleted {', '.join(targets)}"
        if name == "transform.translate":
            on, o = self.obj(a.get("object"))
            for k, dv in zip("xyz", a["value"]):
                o["location"][k] = round(o["location"][k] + float(dv), 4)
            return f"moved {on}"
        if name == "transform.resize":
            on, o = self.obj(a.get("object"))
            for k, f in zip("xyz", a["value"]):
                o["scale"][k] = round(o["scale"][k] * float(f), 4)
            return f"scaled {on}"
        if name == "transform.rotate":
            on, o = self.obj(a.get("object"))
            o["rotation"][a["axis"].lower()] = round(o["rotation"][a["axis"].lower()] + float(a["value"]), 2)
            return f"rotated {on}"
        if name == "extrude":
            if self.dev.get("mode") != "EDIT":
                raise FakeError("extrude needs edit mode")
            on, o = self.obj(None)
            o["verts"] += 100
            return "extruded"
        if name == "duplicate":
            if a.get("object"):
                on, o = self.obj(a["object"])
                n = self._unique(on)
                nodes[n] = copy.deepcopy(nodes[on])
                self.dev["active"] = n
                return f"duplicated: {n}"
            if self.dev.get("mode") != "EDIT":
                raise FakeError("duplicating the selection needs edit mode")
            return "duplicated the selected vertices"
        if name == "mesh.separate":
            if self.dev.get("mode") != "EDIT":
                raise FakeError("separate needs edit mode")
            on, o = self.obj(None)
            n = self._unique(on)
            nodes[n] = copy.deepcopy(nodes[on])
            nodes[n]["attrs"]["verts"] = o["verts"] // 2
            nodes[n]["attrs"]["modifiers"], nodes[n]["attrs"]["n_modifiers"], nodes[n]["attrs"]["modifier_types"] = {}, 0, []
            self.dev["n_objects"] = self.dev.get("n_objects", 0) + 1
            return f"separated into {n}"
        if name in ("object.shade_smooth", "object.shade_flat"):
            on, o = self.obj(a.get("object"))
            o["smooth"] = name.endswith("smooth")
            return f"{on} shaded"
        if name == "object.modifier_add":
            on, o = self.obj(a.get("object"))
            if o["type"] != "MESH":
                raise FakeError(f"{on} is a {o['type'].lower()}: modifiers go on meshes")
            key = {"SUBSURF": "subsurf", "SOLIDIFY": "solidify", "NODES": "nodes"}.get(a["type"], a["type"].lower())
            m = {"name": key.title(), "index": o["n_modifiers"], "type": a["type"], "show_viewport": True}
            if a["type"] == "SUBSURF":
                m.update(levels=1, render_levels=2)
            elif a["type"] == "SOLIDIFY":
                m.update(thickness=0.01, offset=-1.0)
            elif a["type"] == "NODES":
                m.update(node_group="Geometry Nodes")
                o["has_geometry_nodes"] = True
                o["nodes"].update(n_nodes=2, n_links=1)
            o["modifiers"].setdefault(key, m)
            o["modifier_types"].append(key)
            o["n_modifiers"] += 1
            self.dev["active"] = on
            return f"{m['name']} modifier on {on}"
        if name == "object.modifier_apply":
            on, o = self.obj(a.get("object"))
            key = {"SUBSURF": "subsurf", "SOLIDIFY": "solidify", "NODES": "nodes"}.get(a["type"], a["type"].lower())
            if key not in o["modifiers"]:
                raise FakeError(f"{on} has no {key} modifier")
            o["modifiers"].pop(key)
            o["modifier_types"].remove(key)
            o["n_modifiers"] -= 1
            return f"applied {key}"
        if name == "material.new":
            on, o = self.obj(a.get("object"))
            if o["type"] != "MESH":
                raise FakeError(f"{on} is a {o['type'].lower()}: materials go on meshes")
            mname = a.get("name") or self._unique("Material")
            nodes[f"material:{mname}"] = {"kind": "material", "attrs": {"base_color": {"r": 0.8, "g": 0.8, "b": 0.8}, "users": 1}}
            o["materials"].append(mname)
            o["n_materials"] = len(o["materials"])
            o["material"] = o["materials"][0]
            o["base_color"] = {"r": 0.8, "g": 0.8, "b": 0.8}
            self.dev["n_materials"] = len([v for v in nodes.values() if v["kind"] == "material"])
            return f"material {mname} on {on}"
        if name == "keyframe_insert":
            on, o = self.obj(a.get("object"))
            f = int(self.dev.get("frame", 1))
            if f not in o["keyframes"]:
                o["keyframes"] = sorted(o["keyframes"] + [f])
            self._kz.setdefault(on, {})[f] = o["location"]["z"]
            o["n_keyframes"] = len(o["keyframes"])
            kz = self._kz[on]
            o["keyframe_z_drop"] = round(kz[min(kz)] - kz[max(kz)], 4) if len(kz) >= 2 else 0.0
            return f"keyframe for {on} at {f}"
        if name == "screen.animation_play":
            self.dev["playing"] = True
            return "playing"
        if name == "screen.animation_cancel":
            self.dev["playing"] = False
            return "stopped"
        if name == "node.add":
            on, o = self.obj(a.get("object"))
            if not o["has_geometry_nodes"]:
                raise FakeError(f"{on} has no geometry nodes modifier with a node tree")
            o["nodes"]["n_nodes"] += 1
            o["nodes"]["node_types"] = sorted(set(o["nodes"]["node_types"]) | {a["type"]})
            if a["type"] in NODE_FLAG:
                o["nodes"][NODE_FLAG[a["type"]]] = True
            return f"{a['type']} node"
        if name == "node.link":
            on, o = self.obj(a.get("object"))
            for t in (a["src"], a["dst"]):
                if t not in o["nodes"]["node_types"] and t not in ("NodeGroupInput", "NodeGroupOutput"):
                    raise FakeError(f"no {t} node")
            o["nodes"]["n_links"] += 1
            return f"{a['src']} → {a['dst']}"
        if name in ("read", "view3d.orbit", "view3d.zoom", "view3d.frame", "box_select_half", "ed.undo"):
            if name == "box_select_half" and self.dev.get("mode") != "EDIT":
                raise FakeError("selecting a half needs edit mode")
            return name
        raise FakeError(f"unknown operation {name!r}")

    def set(self, name, a):
        nodes = self.g["nodes"]
        if name == "window.workspace":
            self.dev["workspace"] = a["value"]
            return f"workspace {a['value']}"
        if name == "view3d.shading":
            self.dev["shading"] = a["value"]
            return f"shading {a['value']}"
        if name in ("props.context", "tool_settings.use_proportional_edit", "tool_settings.proportional_size"):
            if name == "tool_settings.use_proportional_edit":
                self.dev["proportional"] = bool(a["value"])
            return name
        if name == "modifier":
            on, o = self.obj(a.get("object"))
            key = {"SUBSURF": "subsurf", "SOLIDIFY": "solidify", "NODES": "nodes"}.get(a["type"], a["type"].lower())
            if key not in o["modifiers"]:
                raise FakeError(f"{on} has no {key} modifier")
            o["modifiers"][key][a["property"]] = a["value"]
            return f"{key} {a['property']} = {a['value']}"
        if name == "material.base_color":
            on, o = self.obj(a.get("object"))
            if not o["material"]:
                raise FakeError(f"{on} has no material yet")
            r, g, b = a["rgb"]
            o["base_color"] = {"r": r, "g": g, "b": b}
            nodes[f"material:{o['material']}"]["attrs"]["base_color"] = {"r": r, "g": g, "b": b}
            return "colour set"
        if name == "material.name":
            on, o = self.obj(a.get("object"))
            if not o["material"]:
                raise FakeError(f"{on} has no material yet")
            old = o["material"]
            nodes[f"material:{a['name']}"] = nodes.pop(f"material:{old}")
            o["materials"] = [a["name"] if m == old else m for m in o["materials"]]
            o["material"] = o["materials"][0]
            return f"material renamed to {a['name']}"
        if name == "object.name":
            on, o = self.obj(a.get("object"))
            nodes[a["name"]] = nodes.pop(on)
            if self.dev.get("active") == on:
                self.dev["active"] = a["name"]
            self.dev["selected"] = [a["name"] if s == on else s for s in self.dev.get("selected", [])]
            return f"renamed to {a['name']}"
        if name == "scene.frame_current":
            self.dev["frame"] = int(a["value"])
            return f"frame {a['value']}"
        if name == "scene.frame_end":
            self.dev["frame_end"] = int(a["value"])
            return f"end frame {a['value']}"
        if name == "node.input":
            on, o = self.obj(a.get("object"))
            if a["node"] not in o["nodes"]["node_types"]:
                raise FakeError(f"no {a['node']} node")
            if str(a["property"]).lower() == "object":
                o["instances"] = 50
            return f"{a['node']} {a['property']} = {a['value']}"
        if name == "object.property":
            on, o = self.obj(a.get("object"))
            prop, value = a["property"], a["value"]
            if self.last_add and self.last_add["object"] == on and prop in ("major segments", "minor segments", "major radius", "minor radius", "radius", "size"):
                self.last_add["params"][prop.replace(" ", "_")] = value
                if self.last_add["prim"] == "torus":
                    p = self.last_add["params"]
                    o["verts"] = int(p.get("major_segments", 48)) * int(p.get("minor_segments", 12))
                return f"{on} re-added with {prop} = {value}"
            words = prop.split()
            if words[0] in ("location", "scale", "rotation"):
                vec = o[words[0]]
                if len(words) > 1:
                    vec[words[1]] = float(value)
                else:
                    for k in "xyz":
                        vec[k] = float(value)
                return f"{on} {prop} = {value}"
            raise FakeError(f"cannot set {prop!r} of {on}")
        raise FakeError(f"unknown property {name!r}")
