"""The UI-step executor (design Part 3), inside the Blender GUI: resolves anchors on the live window, warps the cursor, pops menus,
runs operators and property sets with the right context override, one step per tick. Every failure is an exception with the reason:
the server turns it into the action's failure."""
import math
import os
import sys

import bpy
import bmesh
from bpy_extras import view3d_utils
from mathutils import Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capture                                    # noqa: E402
import state as state_mod                         # noqa: E402
from ui import ANCHORS, PRIMITIVE_PROPS           # noqa: E402

BRUSH_ASSET = {"inflate": "Inflate/Deflate", "grab": "Grab", "draw": "Draw", "smooth": "Smooth", "clay": "Clay", "clay strips": "Clay Strips",
               "crease": "Crease", "flatten": "Flatten/Contrast", "snake hook": "Snake Hook", "elastic deform": "Elastic Grab"}
LINK_PREF = {("GeometryNodeDistributePointsOnFaces", "GeometryNodeInstanceOnPoints"): ("Points", "Points"),
             ("GeometryNodeObjectInfo", "GeometryNodeInstanceOnPoints"): ("Geometry", "Instance"),
             ("NodeGroupInput", "GeometryNodeDistributePointsOnFaces"): ("Geometry", "Mesh"),
             ("GeometryNodeInstanceOnPoints", "NodeGroupOutput"): ("Instances", "Geometry"),
             ("GeometryNodeInstanceOnPoints", "GeometryNodeJoinGeometry"): ("Instances", "Geometry"),
             ("NodeGroupInput", "GeometryNodeJoinGeometry"): ("Geometry", "Geometry"),
             ("GeometryNodeJoinGeometry", "NodeGroupOutput"): ("Geometry", "Geometry"),
             ("GeometryNodeRealizeInstances", "NodeGroupOutput"): ("Geometry", "Geometry"),
             ("GeometryNodeInstanceOnPoints", "GeometryNodeRealizeInstances"): ("Instances", "Geometry"),
             ("GeometryNodeSetMaterial", "NodeGroupOutput"): ("Geometry", "Geometry")}
NODE_INPUTS = {"density": "Density", "density max": "Density Max", "density factor": "Density Factor", "seed": "Seed", "scale": "Scale",
               "rotation": "Rotation", "distance min": "Distance Min", "object": "Object", "selection": "Selection", "material": "Material"}
MOD_BY_TYPE = {v: k for k, v in state_mod.MOD_KEYS.items()}


class StepError(RuntimeError):
    """A UI step that cannot run here: the reason in words (no active object, wrong mode, no such tab, …)."""


class Executor:
    def __init__(self, fb_path, frames_dir):
        self.fb_path = fb_path
        self.frames_dir = frames_dir
        self.cursor = None                    # (x, y) window pixels, origin top-left
        self.last_add = None                  # {"object", "op", "params"} of the last add-primitive, for the redo panel
        self.sculpt_strokes = 0
        self.menu = None
        self.log = []

    # ---- the window
    @property
    def win(self):
        return bpy.context.window_manager.windows[0]

    @property
    def H(self):
        return self.win.height

    def area(self, type_):
        hits = [a for a in self.win.screen.areas if a.type == type_]
        if type_ == "DOPESHEET_EDITOR":                              # the Animation workspace has a Dope Sheet and a Timeline: the timeline carries the play controls and the End field
            hits.sort(key=lambda a: 0 if getattr(a.spaces.active, "mode", "") == "TIMELINE" else 1)
        if hits:
            return hits[0]
        raise StepError(f"no {type_.replace('_', ' ').lower()} editor in the {self.win.workspace.name} workspace: switch workspace first")

    @staticmethod
    def region(area, type_="WINDOW"):
        for r in area.regions:
            if r.type == type_:
                return r
        raise StepError(f"no {type_} region in the {area.type} editor")

    def ctx(self, area_type="VIEW_3D"):
        a = self.area(area_type)
        return bpy.context.temp_override(window=self.win, area=a, region=self.region(a, "WINDOW"), screen=self.win.screen)

    def _rect(self, area_type, region_type):
        if area_type == "WINDOW":
            return 0, 0, self.win.width, self.H
        a = self.area(area_type)
        r = self.region(a, region_type or "WINDOW")
        return r.x, self.H - (r.y + r.height), r.width, r.height

    def resolve(self, anchor):
        """(x, y) window pixels (origin top-left) of an anchor id."""
        spec = ANCHORS.get(anchor)
        if spec is not None:
            x0, y0, w, h = self._rect(spec["area"], spec.get("region"))
            x = x0 + (spec["fx"] * w if "fx" in spec else (spec["dx"] if spec["dx"] >= 0 else w + spec["dx"]))
            y = y0 + (spec["fy"] * h if "fy" in spec else spec["dy"])
            return int(x), int(y)
        kind, _, rest = anchor.partition(":")
        if kind == "object":
            a = self.area("VIEW_3D")
            r = self.region(a, "WINDOW")
            rv3d = a.spaces.active.region_3d
            ob = self.obj(rest)
            p = view3d_utils.location_3d_to_region_2d(r, rv3d, ob.matrix_world.translation)
            if p is None:
                return int(r.x + r.width / 2), int(self.H - (r.y + r.height / 2))
            return int(r.x + p.x), int(self.H - (r.y + p.y))
        if kind == "brush":
            a = self.area("VIEW_3D")
            r = self.region(a, "ASSET_SHELF")
            idx = int(rest)
            return int(r.x + 30 + 60 * idx), int(self.H - (r.y + r.height) + 40)
        if kind == "outliner":
            x0, y0, w, h = self._rect("OUTLINER", "WINDOW")
            names = sorted((o.name for o in bpy.data.objects), key=str.lower)
            idx = names.index(rest) if rest in names else 0
            return int(x0 + 90), int(min(y0 + 54 + 21 * idx, y0 + h - 10))
        if kind == "timeline":
            frame = int(rest.split(":")[-1])
            a = self.area("DOPESHEET_EDITOR")
            r = self.region(a, "WINDOW")
            rx, _ = r.view2d.view_to_region(frame, 0, clip=False)
            return int(r.x + min(max(rx, 0), r.width - 1)), int(self.H - (r.y + r.height) + 20)
        if kind == "node":
            a = self.area("NODE_EDITOR")
            r = self.region(a, "WINDOW")
            node = self.node(None, rest)
            rx, ry = r.view2d.view_to_region(node.location.x + node.width / 2, node.location.y - 20, clip=False)
            return int(r.x + min(max(rx, 0), r.width - 1)), int(self.H - (r.y + min(max(ry, 0), r.height - 1)))
        raise StepError(f"unknown anchor {anchor!r}")

    def warp(self, anchor):
        x, y = self.resolve(anchor)
        self.win.cursor_warp(x, self.H - 1 - y)
        self.cursor = (x, y)
        self.menu = None                                           # moving away closes a pop-up (verified on the spike)
        return f"cursor to {anchor}"

    def close_menu(self):
        """After the item of an open pop-up has done its work the cursor goes back to the middle of the viewport, which closes the
        menu (a small nudge does not: Blender keeps a pop-up open while the mouse stays near it)."""
        if self.menu is None:
            return
        try:
            self.warp("viewport:center")
        except StepError:                                           # no 3D viewport in this workspace: the window's centre
            x, y = self.win.width // 2, self.H // 2
            self.win.cursor_warp(x, self.H - 1 - y)
            self.cursor = (x, y)
            self.menu = None

    # ---- helpers
    @staticmethod
    def obj(name):
        if name is None:
            ob = bpy.context.view_layer.objects.active
            if ob is None:
                raise StepError("no active object")
            return ob
        ob = bpy.data.objects.get(name)
        if ob is None:
            raise StepError(f"no object {name!r} (objects: {', '.join(sorted(o.name for o in bpy.data.objects))})")
        return ob

    def select_only(self, ob):
        vl = bpy.context.view_layer
        if vl.objects.active and vl.objects.active.mode != "OBJECT":
            with self.ctx():
                bpy.ops.object.mode_set(mode="OBJECT")
        for o in vl.objects:
            o.select_set(False)
        ob.select_set(True)
        vl.objects.active = ob

    def mode(self):
        ob = bpy.context.view_layer.objects.active
        return ob.mode if ob else "OBJECT"

    def need_mode(self, mode, what):
        if self.mode() != mode:
            raise StepError(f"{what} needs {mode.lower()} mode (now {self.mode().lower()} mode)")

    @staticmethod
    def modifier(ob, type_):
        for m in ob.modifiers:
            if m.type == type_:
                return m
        raise StepError(f"{ob.name} has no {type_.lower()} modifier (it has: {', '.join(m.type.lower() for m in ob.modifiers) or 'none'})")

    def node_group(self, ob_name):
        ob = self.obj(ob_name)
        for m in ob.modifiers:
            if m.type == "NODES" and m.node_group:
                return m.node_group
        raise StepError(f"{ob.name} has no geometry nodes modifier with a node tree")

    def node(self, ob_name, idname):
        g = self.node_group(ob_name)
        for n in g.nodes:
            if n.bl_idname == idname:
                return n
        raise StepError(f"no {idname} node in {g.name} (nodes: {', '.join(n.bl_idname for n in g.nodes)})")

    # ---- steps
    def run(self, step):
        """One tick of a step; returns a feedback string."""
        kind = step["kind"]
        if kind == "warp":
            return self.warp(step["anchor"])
        if kind == "hold":
            return "waiting"
        if kind == "menu":
            return self.call_menu(step["name"])
        if kind in ("mode", "sculpt", "op", "set"):
            fb = (self.set_mode(step["name"], step["args"].get("object")) if kind == "mode" else
                  self.sculpt_stroke(step["name"], step["args"].get("object")) if kind == "sculpt" else
                  self.op(step["name"], dict(step["args"])) if kind == "op" else self.set(step["name"], dict(step["args"])))
            self.close_menu()
            return fb
        raise StepError(f"unknown step kind {kind!r}")

    def call_menu(self, name):
        area = "PROPERTIES" if name.startswith("OBJECT_MT_modifier") else "NODE_EDITOR" if name.startswith("NODE_MT") else "VIEW_3D"
        with self.ctx(area):
            bpy.ops.wm.call_menu(name=name)
        self.menu = name
        return f"menu {name}"

    def set_mode(self, mode, ob_name):
        ob = self.obj(ob_name)
        if mode != "OBJECT" and ob.type != "MESH":
            raise StepError(f"{ob.name} is a {ob.type.lower()}: only a mesh has {mode.lower()} mode")
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        with self.ctx():
            bpy.ops.object.mode_set(mode=mode)
        return f"{ob.name} in {mode.lower()} mode"

    # ---- operators
    def op(self, name, a):
        if name.startswith("mesh.primitive_"):
            if self.mode() != "OBJECT":
                with self.ctx():
                    bpy.ops.object.mode_set(mode="OBJECT")
            params = {k: v for k, v in a.items() if k != "primitive"}
            with self.ctx():
                getattr(bpy.ops.mesh, name.split(".", 1)[1])(**params)
            ob = bpy.context.view_layer.objects.active
            self.last_add = {"object": ob.name, "op": name, "params": params}
            return f"added {ob.name}"
        if name == "object.select_all":
            with self.ctx():
                (bpy.ops.mesh.select_all if self.mode() == "EDIT" else bpy.ops.object.select_all)(action=a["action"])
            return f"{a['action'].lower()} all"
        if name == "select":
            self.select_only(self.obj(a["object"]))
            return f"{a['object']} selected and active"
        if name == "deselect":
            self.obj(a["object"]).select_set(False)
            return f"{a['object']} deselected"
        if name == "delete_selection":
            with self.ctx():
                if self.mode() == "EDIT":
                    bpy.ops.mesh.delete(type="VERT")
                else:
                    bpy.ops.object.delete()
            return "deleted the selection"
        if name == "delete_object":
            self.select_only(self.obj(a["object"]))
            with self.ctx():
                bpy.ops.object.delete()
            return f"deleted {a['object']}"
        if name in ("transform.translate", "transform.rotate", "transform.resize"):
            if a.get("object"):
                self.select_only(self.obj(a["object"]))
            elif self.mode() != "EDIT":
                raise StepError("moving the selection needs edit mode (or name the object)")
            with self.ctx():
                if name == "transform.translate":
                    bpy.ops.transform.translate(value=tuple(a["value"]))
                elif name == "transform.rotate":
                    bpy.ops.transform.rotate(value=math.radians(float(a["value"])), orient_axis=a["axis"])
                else:
                    bpy.ops.transform.resize(value=tuple(a["value"]))
            return f"{name.split('.')[1]} {a['value']}"
        if name == "extrude":
            self.need_mode("EDIT", "extrude")
            with self.ctx():
                bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": tuple(a["value"])})
            return f"extruded {a['value']}"
        if name == "duplicate":
            if a.get("object"):
                self.select_only(self.obj(a["object"]))
                with self.ctx():
                    bpy.ops.object.duplicate()
                return f"duplicated: {bpy.context.view_layer.objects.active.name}"
            self.need_mode("EDIT", "duplicating the selection")
            with self.ctx():
                bpy.ops.mesh.duplicate()
            return "duplicated the selected vertices"
        if name == "mesh.separate":
            self.need_mode("EDIT", "separate")
            before = {o.name for o in bpy.data.objects}
            with self.ctx():
                bpy.ops.mesh.separate(type=a.get("type", "SELECTED"))
            new = sorted({o.name for o in bpy.data.objects} - before)
            return f"separated into {', '.join(new) or 'nothing'}"
        if name in ("object.shade_smooth", "object.shade_flat"):
            self.select_only(self.obj(a.get("object")))
            with self.ctx():
                getattr(bpy.ops.object, name.split(".")[1])()
            return f"{a.get('object')} shaded {name.split('_')[-1]}"
        if name == "object.modifier_add":
            ob = self.obj(a.get("object"))
            if ob.type != "MESH":
                raise StepError(f"{ob.name} is a {ob.type.lower()}: modifiers go on meshes")
            self.select_only(ob)
            with self.ctx():
                bpy.ops.object.modifier_add(type=a["type"])
            mod = ob.modifiers[-1]
            if a["type"] == "NODES":
                mod.node_group = self.new_node_group()
            return f"{mod.name} modifier on {ob.name}"
        if name in ("object.modifier_apply", "object.modifier_move_up", "object.modifier_move_down"):
            ob = self.obj(a.get("object"))
            self.select_only(ob)
            mod = self.modifier(ob, a["type"])
            mod_name = mod.name
            try:
                with self.ctx("PROPERTIES"):
                    getattr(bpy.ops.object, name.split(".")[1])(modifier=mod_name)
            except UnicodeDecodeError:                      # Blender 4.5's apply report carries a non-UTF-8 byte; the result is checked below
                pass
            if name == "object.modifier_apply" and mod_name in [m.name for m in ob.modifiers]:
                raise StepError(f"{mod_name} could not be applied")
            return f"{name.split('_', 1)[1]} {mod_name}"
        if name == "material.new":
            ob = self.obj(a.get("object"))
            if ob.type != "MESH":
                raise StepError(f"{ob.name} is a {ob.type.lower()}: materials go on meshes")
            self.select_only(ob)
            mat = bpy.data.materials.new(a.get("name") or "Material")
            mat.use_nodes = True
            empty = next((s for s in ob.material_slots if s.material is None), None)
            if empty is not None:
                empty.material = mat
            else:
                ob.data.materials.append(mat)
            return f"material {mat.name} on {ob.name}"
        if name == "keyframe_insert":
            ob = self.obj(a.get("object"))
            self.select_only(ob)
            ob.keyframe_insert(data_path=a.get("path", "location"), frame=bpy.context.scene.frame_current)
            return f"keyframe for {ob.name} at frame {bpy.context.scene.frame_current}"
        if name == "screen.animation_play":
            with self.ctx("DOPESHEET_EDITOR"):
                if not self.win.screen.is_animation_playing:
                    bpy.ops.screen.animation_play()
            return "playing"
        if name == "screen.animation_cancel":
            with self.ctx("DOPESHEET_EDITOR"):
                if self.win.screen.is_animation_playing:
                    bpy.ops.screen.animation_cancel(restore_frame=False)
            return "stopped"
        if name == "node.add":
            g = self.node_group(a.get("object"))
            node = g.nodes.new(a["type"])
            k = len([n for n in g.nodes if n.bl_idname not in ("NodeGroupInput", "NodeGroupOutput")])
            node.location = (-250 + 190 * (k - 1), -160 if k % 2 else 60)
            return f"{node.name} node"
        if name == "node.link":
            g = self.node_group(a.get("object"))
            src, dst = self.node(a.get("object"), a["src"]), self.node(a.get("object"), a["dst"])
            pref = LINK_PREF.get((a["src"], a["dst"]))
            out_s = in_s = None
            if pref:
                out_s = next((s for s in src.outputs if s.name == pref[0]), None)
                in_s = next((s for s in dst.inputs if s.name == pref[1] and (not s.is_linked or dst.bl_idname != "GeometryNodeJoinGeometry")), None)
                if dst.bl_idname == "GeometryNodeJoinGeometry":
                    in_s = dst.inputs[0]
            if out_s is None or in_s is None:
                for o in src.outputs:
                    for i in dst.inputs:
                        if i.type == o.type and (not i.is_linked or i.is_multi_input):
                            out_s, in_s = o, i
                            break
                    if out_s is not None:
                        break
            if out_s is None or in_s is None:
                raise StepError(f"no matching sockets between {src.name} and {dst.name}")
            g.links.new(out_s, in_s)
            return f"{src.name}.{out_s.name} → {dst.name}.{in_s.name}"
        if name == "read":
            return self.read(a)
        if name == "view3d.orbit":
            rv3d = self.area("VIEW_3D").spaces.active.region_3d
            ang = math.radians(float(a["degrees"]))
            d = a["direction"]
            if d in ("left", "right"):
                q = Quaternion((0.0, 0.0, 1.0), ang if d == "left" else -ang)
            else:
                axis = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
                q = Quaternion(axis, ang if d == "up" else -ang)
            rv3d.view_rotation = (q @ rv3d.view_rotation).normalized()
            return f"orbited {a['degrees']}° {d}"
        if name == "view3d.zoom":
            rv3d = self.area("VIEW_3D").spaces.active.region_3d
            f = 0.8 ** int(a.get("steps", 1))
            rv3d.view_distance *= f if a["direction"] == "in" else 1.0 / f
            return f"zoomed {a['direction']}"
        if name == "view3d.frame":
            with self.ctx():
                if a.get("object"):
                    self.select_only(self.obj(a["object"]))
                    bpy.ops.view3d.view_selected()
                else:
                    bpy.ops.view3d.view_all()
            return "framed"
        if name == "box_select_half":
            ob = self.obj(a.get("object"))
            if ob.mode != "EDIT":
                raise StepError(f"selecting the {a['half']} half of {ob.name} needs edit mode on it")
            bm = bmesh.from_edit_mesh(ob.data)
            zs = [v.co.z for v in bm.verts]
            zc = sum(zs) / len(zs)
            top = a["half"] in ("top", "upper")
            n = 0
            for v in bm.verts:
                v.select = (v.co.z > zc) if top else (v.co.z < zc)
                n += v.select
            bm.select_mode = {"VERT"}
            bm.select_flush_mode()
            bmesh.update_edit_mesh(ob.data)
            return f"{n} vertices of the {a['half']} half selected"
        if name == "ed.undo":
            with self.ctx():
                if not bpy.ops.ed.undo.poll():
                    raise StepError("nothing to undo")
                bpy.ops.ed.undo()
            return "undone"
        raise StepError(f"unknown operation {name!r}")

    def new_node_group(self):
        g = bpy.data.node_groups.new("Geometry Nodes", "GeometryNodeTree")
        g.is_modifier = True
        g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        gi, go = g.nodes.new("NodeGroupInput"), g.nodes.new("NodeGroupOutput")
        gi.location, go.location = (-450, 0), (450, 0)
        g.links.new(gi.outputs[0], go.inputs[0])
        return g

    def read(self, a):
        if a.get("target") == "modifier":
            mod = self.modifier(self.obj(None), a["type"])
            prop = a["property"].replace(" ", "_")
            if not hasattr(mod, prop):
                raise StepError(f"{mod.name} has no setting {a['property']!r}")
            return f"{mod.name} {a['property']} = {getattr(mod, prop)}"
        ob = self.obj(a.get("object"))
        words = a["property"].lower()
        if words.startswith("location"):
            return f"{ob.name} location = {tuple(round(v, 3) for v in ob.location)}"
        if words.startswith("scale"):
            return f"{ob.name} scale = {tuple(round(v, 3) for v in ob.scale)}"
        if words.startswith("rotation"):
            return f"{ob.name} rotation = {tuple(round(math.degrees(v), 1) for v in ob.rotation_euler)}°"
        if words in ("name",):
            return f"name = {ob.name}"
        if words in ("vertices", "verts", "vertex count"):
            return f"{ob.name} has {len(ob.data.vertices) if ob.type == 'MESH' else 0} vertices"
        raise StepError(f"cannot read {a['property']!r} of {ob.name}")

    def sculpt_stroke(self, brush, ob_name):
        ob = self.obj(ob_name)
        if ob.mode != "SCULPT":
            self.set_mode("SCULPT", ob.name)
        ident = BRUSH_ASSET.get(brush)
        if ident is None:
            raise StepError(f"no brush {brush!r}")
        a = self.area("VIEW_3D")
        r = self.region(a, "WINDOW")
        rv3d = a.spaces.active.region_3d
        with self.ctx():
            try:
                bpy.ops.brush.asset_activate(asset_library_type="ESSENTIALS", asset_library_identifier="",
                                             relative_asset_identifier=f"brushes/essentials_sculpt.blend/Brush/{ident}")
            except Exception as e:                                  # the stroke still runs with the current brush
                self.log.append(f"brush {ident}: {e}")
        c = view3d_utils.location_3d_to_region_2d(r, rv3d, ob.matrix_world.translation) or Vector((r.width / 2, r.height / 2))
        pts = []
        n = 12
        for i in range(n):
            x = c.x - 120 + 240 * i / (n - 1)
            y = c.y + 40 * math.sin(i / (n - 1) * math.pi) + 30 * (self.sculpt_strokes % 3 - 1)
            pts.append({"name": "", "location": (0.0, 0.0, 0.0), "mouse": (x, y), "mouse_event": (x, y), "is_start": i == 0,
                        "pressure": 1.0, "size": 60, "time": float(i) / n, "x_tilt": 0.0, "y_tilt": 0.0})
        for drop in ((), ("x_tilt", "y_tilt"), ("x_tilt", "y_tilt", "time", "is_start")):   # the stroke element's keys differ between versions
            try:
                with self.ctx():
                    bpy.ops.sculpt.brush_stroke(stroke=[{k: v for k, v in p.items() if k not in drop} for p in pts], mode="NORMAL")
                break
            except TypeError as e:
                if "unrecognized" not in str(e) or drop == ("x_tilt", "y_tilt", "time", "is_start"):
                    raise StepError(f"sculpt stroke: {e}") from None
        last = pts[-1]["mouse"]
        self.cursor = (int(r.x + last[0]), int(self.H - (r.y + last[1])))
        self.sculpt_strokes += 1
        return f"{brush} stroke {self.sculpt_strokes}"

    # ---- property sets
    def set(self, name, a):
        if name == "window.workspace":
            ws = bpy.data.workspaces.get(a["value"])
            if ws is None:
                raise StepError(f"no workspace {a['value']!r} (workspaces: {', '.join(w.name for w in bpy.data.workspaces)})")
            self.win.workspace = ws
            return f"workspace {ws.name}"
        if name == "view3d.shading":
            self.area("VIEW_3D").spaces.active.shading.type = a["value"]
            return f"viewport shading {a['value'].lower()}"
        if name == "props.context":
            try:
                self.area("PROPERTIES").spaces.active.context = a["value"]
            except TypeError:
                raise StepError(f"the {a['value'].lower()} tab is not available for the active object") from None
            return f"properties tab {a['value'].lower()}"
        if name == "tool_settings.use_proportional_edit":
            bpy.context.scene.tool_settings.use_proportional_edit = bool(a["value"])
            return f"proportional editing {'on' if a['value'] else 'off'}"
        if name == "tool_settings.proportional_size":
            bpy.context.scene.tool_settings.proportional_size = float(a["value"])
            return f"proportional size {a['value']}"
        if name == "modifier":
            ob = self.obj(a.get("object"))
            mod = self.modifier(ob, a["type"])
            try:
                setattr(mod, a["property"], a["value"])
            except (TypeError, AttributeError) as e:
                raise StepError(f"{mod.name}.{a['property']} = {a['value']!r}: {e}") from None
            return f"{mod.name} {a['property']} = {getattr(mod, a['property'])}"
        if name == "material.base_color":
            ob = self.obj(a.get("object"))
            mat = next((s.material for s in ob.material_slots if s.material), None)
            if mat is None:
                raise StepError(f"{ob.name} has no material yet")
            mat.use_nodes = True
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                raise StepError(f"material {mat.name} has no Principled BSDF")
            r, g, b = a["rgb"]
            bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
            mat.diffuse_color = (r, g, b, 1.0)
            return f"{mat.name} base colour {a['rgb']}"
        if name == "material.name":
            ob = self.obj(a.get("object"))
            mat = next((s.material for s in ob.material_slots if s.material), None)
            if mat is None:
                raise StepError(f"{ob.name} has no material yet")
            mat.name = a["name"]
            return f"material renamed to {mat.name}"
        if name == "object.name":
            ob = self.obj(a.get("object"))
            ob.name = a["name"]
            return f"renamed to {ob.name}"
        if name == "scene.frame_current":
            bpy.context.scene.frame_set(int(a["value"]))
            return f"frame {a['value']}"
        if name == "scene.frame_end":
            bpy.context.scene.frame_end = int(a["value"])
            return f"end frame {a['value']}"
        if name == "node.input":
            node = self.node(a.get("object"), a["node"])
            key = NODE_INPUTS.get(str(a["property"]).lower(), str(a["property"]).title())
            sock = next((s for s in node.inputs if s.name.lower() == key.lower()), None)
            if sock is None:
                raise StepError(f"{node.name} has no input {a['property']!r} (inputs: {', '.join(s.name for s in node.inputs)})")
            v = a["value"]
            if sock.type == "OBJECT":
                sock.default_value = self.obj(v)
            elif sock.type == "VECTOR" and not isinstance(v, (list, tuple)):
                sock.default_value = (float(v), float(v), float(v))
            else:
                sock.default_value = v
            return f"{node.name} {sock.name} = {v}"
        if name == "object.property":
            return self.set_object_property(a)
        raise StepError(f"unknown property {name!r}")

    def set_object_property(self, a):
        ob = self.obj(a.get("object"))
        prop, value = a["property"], a["value"]
        if self.last_add and self.last_add["object"] == ob.name and prop in PRIMITIVE_PROPS:   # the operator's redo panel
            params = dict(self.last_add["params"])
            params[PRIMITIVE_PROPS[prop]] = value
            keep = ob.name
            self.select_only(ob)
            with self.ctx():
                bpy.ops.object.delete()
                getattr(bpy.ops.mesh, self.last_add["op"].split(".", 1)[1])(**params)
            new = bpy.context.view_layer.objects.active
            new.name = keep
            self.last_add = {"object": keep, "op": self.last_add["op"], "params": params}
            return f"{keep} re-added with {PRIMITIVE_PROPS[prop]} = {value}"
        words = prop.split()
        field, comp = words[0], (words[1] if len(words) > 1 else None)
        if field in ("location", "scale", "rotation"):
            vec = ob.location if field == "location" else ob.scale if field == "scale" else ob.rotation_euler
            val = math.radians(float(value)) if field == "rotation" else float(value)
            if comp in ("x", "y", "z"):
                setattr(vec, comp, val)
            else:
                vec[:] = (val, val, val)
            return f"{ob.name} {prop} = {value}"
        raise StepError(f"cannot set {prop!r} of {ob.name} (location / rotation / scale, or a setting of a just-added primitive)")

    # ---- observation
    def extra(self):
        return {"sculpt_strokes": self.sculpt_strokes, "menu": self.menu}

    def capture(self, path):
        return capture.capture_frame(self.fb_path, path, self.cursor)
