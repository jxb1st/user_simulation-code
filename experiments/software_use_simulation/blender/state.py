"""The scene graph of the open Blender file (software_use_simulation design, Part 4): the same {"t", "nodes", "edges"} shape the
device simulation's sub-goal evaluator reads. Nodes: `blender` (kind device: the window and the session), one per object by name
(kind object), one per material (`material:<name>`). Works in the GUI (the server calls snapshot every tick) and in background mode:
    blender -b file.blend --python blender/state.py -- --out graph.json [--t 0]"""
import json
import math
import sys

try:
    import bpy
except ImportError:                                   # imported outside Blender for its constants only
    bpy = None

MOD_KEYS = {"SUBSURF": "subsurf", "SOLIDIFY": "solidify", "NODES": "nodes", "MIRROR": "mirror", "ARRAY": "array", "DISPLACE": "displace",
            "BEVEL": "bevel", "SHRINKWRAP": "shrinkwrap"}
NODE_FLAGS = {"GeometryNodeDistributePointsOnFaces": "has_distribute", "GeometryNodeInstanceOnPoints": "has_instance",
              "GeometryNodeObjectInfo": "has_object_info", "GeometryNodeRealizeInstances": "has_realize", "GeometryNodeJoinGeometry": "has_join",
              "GeometryNodeSetMaterial": "has_set_material"}


def _r(v):
    return round(float(v), 4)


def _vec(v):
    return {"x": _r(v[0]), "y": _r(v[1]), "z": _r(v[2])}


def modifier_attrs(m, index):
    d = {"name": m.name, "index": index, "type": m.type, "show_viewport": bool(m.show_viewport)}
    if m.type == "SUBSURF":
        d.update(levels=int(m.levels), render_levels=int(m.render_levels))
    elif m.type == "SOLIDIFY":
        d.update(thickness=_r(m.thickness), offset=_r(m.offset))
    elif m.type == "NODES":
        d.update(node_group=m.node_group.name if m.node_group else None)
    elif m.type == "DISPLACE":
        d.update(strength=_r(m.strength))
    elif m.type == "ARRAY":
        d.update(count=int(m.count))
    elif m.type == "BEVEL":
        d.update(width=_r(m.width), segments=int(m.segments))
    return d


def base_color_of(mat):
    if mat is None:
        return None
    if mat.use_nodes and mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                c = n.inputs["Base Color"].default_value
                return {"r": _r(c[0]), "g": _r(c[1]), "b": _r(c[2])}
    c = mat.diffuse_color
    return {"r": _r(c[0]), "g": _r(c[1]), "b": _r(c[2])}


def _fcurves(action):
    try:
        fcs = list(action.fcurves)                                     # single-slot actions (and the 4.x compatibility proxy)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    for layer in getattr(action, "layers", []):                        # Blender 4.4+ layered actions
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out


def keyframes_of(ob):
    """(sorted distinct keyframe frames of the location channels, z at the first location keyframe minus z at the last)."""
    ad = ob.animation_data
    frames, drop = set(), 0.0
    if ad and ad.action:
        for fc in _fcurves(ad.action):
            if fc.data_path != "location":
                continue
            pts = sorted((k.co[0], k.co[1]) for k in fc.keyframe_points)
            frames |= {int(round(f)) for f, _ in pts}
            if fc.array_index == 2 and len(pts) >= 2:
                drop = pts[0][1] - pts[-1][1]
    return sorted(frames), _r(drop)


def nodes_attrs(ob):
    d = {"n_nodes": 0, "n_links": 0, "node_types": []}
    d.update({flag: False for flag in NODE_FLAGS.values()})
    for m in ob.modifiers:
        if m.type == "NODES" and m.node_group:
            g = m.node_group
            d["n_nodes"], d["n_links"] = len(g.nodes), len(g.links)
            d["node_types"] = sorted({n.bl_idname for n in g.nodes})
            for n in g.nodes:
                if n.bl_idname in NODE_FLAGS:
                    d[NODE_FLAGS[n.bl_idname]] = True
            break
    return d


def instances_of(depsgraph):
    """Instances per original object (the parent that generates them), from the evaluated depsgraph."""
    out = {}
    for inst in depsgraph.object_instances:
        if inst.is_instance and inst.parent is not None:
            key = inst.parent.original.name
            out[key] = out.get(key, 0) + 1
    return out


def object_attrs(ob, view_layer, active, instances):
    mesh = ob.type == "MESH"
    mats = [s.material.name for s in ob.material_slots if s.material]
    first = next((s.material for s in ob.material_slots if s.material), None)
    frames, drop = keyframes_of(ob)
    mods = {}
    for i, m in enumerate(ob.modifiers):
        key = MOD_KEYS.get(m.type, m.type.lower())
        if key not in mods:                                            # the first modifier of each type is the addressable one
            mods[key] = modifier_attrs(m, i)
    try:
        selected = bool(ob.select_get(view_layer=view_layer))
    except Exception:
        selected = False
    return {
        "type": ob.type, "verts": len(ob.data.vertices) if mesh else 0, "faces": len(ob.data.polygons) if mesh else 0,
        "location": _vec(ob.location), "rotation": {k: _r(math.degrees(v)) for k, v in zip("xyz", ob.rotation_euler)}, "scale": _vec(ob.scale),
        "smooth": bool(mesh and ob.data.polygons and all(p.use_smooth for p in ob.data.polygons)),
        "selected": selected, "active": ob == active, "mode": ob.mode,
        "modifiers": mods, "n_modifiers": len(ob.modifiers), "modifier_types": [MOD_KEYS.get(m.type, m.type.lower()) for m in ob.modifiers],
        "materials": mats, "n_materials": len(mats), "material": first.name if first else None, "base_color": base_color_of(first),
        "keyframes": frames, "n_keyframes": len(frames), "keyframe_z_drop": drop,
        "has_geometry_nodes": any(m.type == "NODES" for m in ob.modifiers), "nodes": nodes_attrs(ob), "instances": int(instances.get(ob.name, 0)),
    }


def device_attrs(extra):
    wm = bpy.context.window_manager
    win = wm.windows[0] if wm and len(wm.windows) else None
    workspace = win.workspace.name if win else None
    shading, screen_playing = None, False
    if win:
        for a in win.screen.areas:
            if a.type == "VIEW_3D":
                shading = a.spaces.active.shading.type
                break
        screen_playing = bool(win.screen.is_animation_playing)
    vl = bpy.context.view_layer
    active = vl.objects.active
    scene = bpy.context.scene
    d = {"workspace": workspace, "shading": shading, "mode": active.mode if active else "OBJECT", "frame": int(scene.frame_current),
         "frame_start": int(scene.frame_start), "frame_end": int(scene.frame_end), "active": active.name if active else None,
         "selected": [o.name for o in vl.objects if o.select_get(view_layer=vl)], "n_objects": len(bpy.data.objects),
         "n_materials": len(bpy.data.materials), "proportional": bool(scene.tool_settings.use_proportional_edit), "playing": screen_playing,
         "sculpt_strokes": 0, "menu": None, "file": bpy.data.filepath.rsplit("/", 1)[-1] if bpy.data.filepath else None}
    d.update(extra or {})
    return d


def snapshot(t=0.0, extra=None):
    """{"t", "nodes", "edges": []} of the current file."""
    vl = bpy.context.view_layer
    active = vl.objects.active
    dg = bpy.context.evaluated_depsgraph_get()
    inst = instances_of(dg)
    nodes = {"blender": {"kind": "device", "attrs": device_attrs(extra)}}
    for ob in bpy.data.objects:
        nodes[ob.name] = {"kind": "object", "attrs": object_attrs(ob, vl, active, inst)}
    for mat in bpy.data.materials:
        nodes[f"material:{mat.name}"] = {"kind": "material", "attrs": {"base_color": base_color_of(mat), "users": int(mat.users)}}
    return {"t": round(float(t), 4), "nodes": nodes, "edges": []}


def _cli():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out, t = None, 0.0
    i = 0
    while i < len(argv):
        if argv[i] == "--out":
            out = argv[i + 1]; i += 2
        elif argv[i] == "--t":
            t = float(argv[i + 1]); i += 2
        else:
            raise SystemExit(f"unknown argument {argv[i]!r}")
    if out is None:
        raise SystemExit("--out is required")
    g = snapshot(t)
    with open(out, "w") as f:
        json.dump(g, f, indent=1, sort_keys=True)
    print(f"graph: {len(g['nodes'])} nodes -> {out}")


if __name__ == "__main__" and bpy is not None:
    _cli()
