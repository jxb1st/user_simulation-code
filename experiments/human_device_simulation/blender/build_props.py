"""Procedural graspable props: a ceramic bowl, a mug, a desk paper stack, the coffee station's props (origin at the bottom centre
of each; plan 2 Task 4 adds the tools, cleaning supplies, the glass cup, the sink basin and the hopper / lid / upper burr). Containers carry hidden child meshes `prop.<id>.fx_<name>` — fill levels, crema / foam caps, ice cubes, grounds, pucks
and pour streams — that bake_run shows as state effects (illustrative_effect); their names are listed in the measured JSON.

  blender --background --disable-autoexec --python-exit-code 1 --python blender/build_props.py -- \
      --out-blend <props.blend> --measured <props.measured.json>
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args  # noqa: E402


def mat(name, rgb, rough=0.35):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    return m


def new_obj(name, bm, material, smooth=True):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material)
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    return o


FX = []            # suffixes of the hidden prop-attached effect meshes, for the measured JSON


def fx_child(parent, suffix, bm, material):
    """A hidden child mesh of a prop: shown by bake_run during / after an effect (fill level, stream, cube)."""
    o = new_obj(f"{parent.name}.{suffix}", bm, material)
    o.parent = parent
    o.hide_render = o.hide_viewport = True
    FX.append(suffix)
    return o


def column(r, z0, z1, segments=40):
    return lathe([(0.0, z0), (r, z0), (r, z1), (0.0, z1)], segments)


FILL_HEIGHTS = {}   # fx id → full height (m) of a scalable fill column, for the measured JSON (fills) and the level events


def fill_column(parent, pid, r, z0, z1, material, suffix="fill"):
    """One scalable fill column fx_<pid>_<suffix> (continuous levels, 2026-10-19): the mesh spans z ∈ [0, z1 − z0] in its own frame
    and the object sits at z0 in the prop, so a Z scale of v / capacity grows the liquid from the inner bottom."""
    o = fx_child(parent, f"fx_{pid}_{suffix}", column(r, 0.0, z1 - z0), material)
    o.location = (0.0, 0.0, z0)
    o["height_m"] = z1 - z0
    FILL_HEIGHTS[f"fx_{pid}_{suffix}"] = round(z1 - z0, 4)
    return o


def stream(parent, pid, start, direction, length=0.06, r=0.004, material=None, suffix="pour"):
    """A thin pour stream from `start` along `direction` (prop frame), shown only while pouring."""
    d = Vector(direction).normalized()
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=r, radius2=r * 0.8, depth=length)
    rot = Vector((0, 0, 1)).rotation_difference(d).to_matrix()
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=rot, verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(start) + d * (length / 2), verts=bm.verts)
    return fx_child(parent, f"fx_{pid}_{suffix}", bm, material)


def glass_mat(name, rgb=(0.95, 0.97, 1.0), rough=0.02):
    """Clear glass without refraction: a Transparent BSDF (camera rays pass straight through, so the contents are seen where they
    are) with a faint constant glossy layer for highlights, and a Transparent BSDF for shadow rays so the inside is lit. Diagnosed 2026-10-19 (jobs 372752, 372821): with Principled / Glass transmission the revolved glass bent every camera ray
    like a solid rod — an emissive fill showed as streaks over the whole glass and the milk level was invisible; Cycles also treats
    a refractive surface as opaque to shadow rays, which left the inside black."""
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent"); tr.inputs["Color"].default_value = (*rgb, 1.0)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy"); gl.inputs["Roughness"].default_value = rough
    coat = nt.nodes.new("ShaderNodeMixShader")
    coat.inputs["Fac"].default_value = 0.06                      # a faint constant highlight layer: a Fresnel coat darkened the whole glass (job 372852)
    nt.links.new(tr.outputs["BSDF"], coat.inputs[1])
    nt.links.new(gl.outputs["BSDF"], coat.inputs[2])
    lp = nt.nodes.new("ShaderNodeLightPath"); shadow = nt.nodes.new("ShaderNodeBsdfTransparent"); mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs["Fac"])
    nt.links.new(coat.outputs["Shader"], mix.inputs[1])
    nt.links.new(shadow.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


def _mat_cached(name, rgb, rough=0.35, **kw):
    m = bpy.data.materials.get(name)
    if m is None:
        m = mat(name, rgb, rough)
        b = m.node_tree.nodes["Principled BSDF"]
        for k, v in kw.items():
            b.inputs[k].default_value = v
        if "Alpha" in kw:
            m.blend_method = "BLEND"
    return m


def liquids():
    return {"espresso": _mat_cached("prop.fx_espresso", (0.10, 0.045, 0.02), 0.45), "crema": _mat_cached("prop.fx_crema", (0.55, 0.33, 0.14), 0.7),
            "americano": _mat_cached("prop.fx_americano", (0.16, 0.08, 0.03), 0.4, Alpha=0.9), "milk": _mat_cached("prop.fx_milk", (0.96, 0.95, 0.90), 0.5),
            "foam": _mat_cached("prop.fx_foam", (0.98, 0.97, 0.93), 0.9), "water": _mat_cached("prop.fx_water", (0.70, 0.82, 0.92), 0.05, Alpha=0.85,          # plan 3 polish: light blue-grey, opaque enough to read in the clear glass cup
                                    **{"Emission Color": (0.70, 0.82, 0.92, 1.0), "Emission Strength": 0.08}),
            "ice": _mat_cached("prop.fx_ice", (0.90, 0.95, 1.0), 0.15, Alpha=0.7), "grounds": _mat_cached("prop.fx_grounds", (0.20, 0.11, 0.05), 0.95),
            "puck": _mat_cached("prop.fx_puck", (0.16, 0.09, 0.04), 0.9), "beans": _mat_cached("prop.fx_beans", (0.22, 0.12, 0.06), 0.75),
            "descaler": _mat_cached("prop.fx_descaler", (0.92, 0.82, 0.45), 0.1, Alpha=0.6), "tablet": _mat_cached("prop.fx_tablet", (0.95, 0.95, 0.97), 0.6)}


def foam_material(name="prop.fx_foam_textured"):
    """Milk foam (coffee_sim_realism Task 3): off-white, rough, with a fine noise bump so the surface reads as bubbles, not paint."""
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = mat(name, (0.98, 0.97, 0.93), 0.85)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Subsurface Weight"].default_value = 0.15
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 900.0
    nz.inputs["Detail"].default_value = 4.0
    nz.inputs["Roughness"].default_value = 0.7
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.0008
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    tint = nt.nodes.new("ShaderNodeMix")
    tint.data_type = "RGBA"
    tint.inputs[0].default_value = 0.12
    tint.inputs[6].default_value = (0.98, 0.97, 0.93, 1.0)
    tint.inputs[7].default_value = (0.90, 0.86, 0.78, 1.0)
    nz2 = nt.nodes.new("ShaderNodeTexNoise")
    nz2.inputs["Scale"].default_value = 300.0
    nt.links.new(tc.outputs["Object"], nz2.inputs["Vector"])
    nt.links.new(nz2.outputs["Fac"], tint.inputs[0])
    nt.links.new(tint.outputs[2], b.inputs["Base Color"])
    return m


def crema_material(name="prop.fx_crema_textured"):
    """The crema layer (coffee_sim_realism Task 4): the foam material in crema brown, a finer bump."""
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = foam_material(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    for n in nt.nodes:
        if n.bl_idname == "ShaderNodeMix":
            n.inputs[6].default_value = (0.55, 0.33, 0.14, 1.0)
            n.inputs[7].default_value = (0.42, 0.24, 0.10, 1.0)
        elif n.bl_idname == "ShaderNodeBump":
            n.inputs["Strength"].default_value = 0.2
    b.inputs["Roughness"].default_value = 0.6
    b.inputs["Subsurface Weight"].default_value = 0.0
    return m


def dome(r, z0, z1, segments=40):
    """A foam dome: a flat disc at z0 rising to a rounded top at z1 (coffee_sim_realism Task 3)."""
    h = z1 - z0
    return lathe([(0.0, z0), (r, z0), (r, z0 + 0.35 * h), (0.82 * r, z0 + 0.72 * h), (0.5 * r, z0 + 0.93 * h), (0.0, z1)], segments)


def lathe(profile_rz, segments=48):
    """Revolve a (r, z) polyline about Z (bmesh spin)."""
    bm = bmesh.new()
    verts = [bm.verts.new((r, 0.0, z)) for r, z in profile_rz]
    edges = [bm.edges.new((verts[i], verts[i + 1])) for i in range(len(verts) - 1)]
    bmesh.ops.spin(bm, geom=verts + edges, cent=(0, 0, 0), axis=(0, 0, 1), angle=2 * math.pi, steps=segments, use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    outward(bm)
    return bm


def outward(bm):
    """recalc_face_normals can leave a revolved hollow profile inside-out (2026-10-19: the glass refracted like a solid rod and its
    glossy coat reflected everywhere): the face farthest from the axis must point away from it, else every face is flipped."""
    bm.normal_update()
    f = max(bm.faces, key=lambda f: f.calc_center_median().xy.length)
    c = f.calc_center_median()
    if f.normal.x * c.x + f.normal.y * c.y < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()
        print("[lathe] normals were inside-out: flipped")


def bowl():
    prof = [(0.0, 0.0), (0.045, 0.0), (0.060, 0.003), (0.070, 0.012), (0.077, 0.030), (0.080, 0.050), (0.0805, 0.060),
            (0.0765, 0.060), (0.0760, 0.052), (0.0730, 0.032), (0.0660, 0.015), (0.0560, 0.008), (0.0, 0.008)]
    return new_obj("prop.bowl", lathe(prof), mat("prop.bowl", (0.92, 0.90, 0.86), 0.3))


def mug():
    prof = [(0.0, 0.0), (0.036, 0.0), (0.040, 0.004), (0.040, 0.094), (0.0385, 0.096), (0.0365, 0.094), (0.0355, 0.006), (0.0, 0.006)]
    o = new_obj("prop.mug", lathe(prof, 40), mat("prop.mug", (0.25, 0.45, 0.62), 0.3))
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=0.006, radius2=0.006, depth=0.001)
    bm.free()
    # handle: a torus segment (bmesh circle swept along a half ring) approximated by a bent cylinder of 7 segments
    bm = bmesh.new()
    pts = []
    for i in range(9):
        a = -math.pi / 2 + i * math.pi / 8
        pts.append(Vector((0.040 + 0.022 + 0.022 * math.cos(a), 0.0, 0.050 + 0.028 * math.sin(a))))
    prev = None
    for p in pts:
        ring = [bm.verts.new(p + Vector((0.0, 0.0055 * math.cos(t), 0.0055 * math.sin(t)))) for t in [k * math.pi / 5 for k in range(10)]]
        if prev:
            for k in range(10):
                bm.faces.new((prev[k], prev[(k + 1) % 10], ring[(k + 1) % 10], ring[k]))
        prev = ring
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    h = new_obj("prop.mug.handle", bm, o.data.materials[0])
    h.parent = o
    return o


def paper_stack():
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(0.210, 0.297, 0.012), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0, 0, 0.006), verts=bm.verts)
    return new_obj("prop.paper_stack_desk", bm, mat("prop.paper", (0.97, 0.97, 0.95), 0.85), smooth=False)


def portafilter():
    """54 mm bottomless portafilter: chrome basket holder (open underneath) and a black handle toward -Y. Origin: 14 mm under the ring
    (where the spouts of the earlier version reached), so the station's places are unchanged."""
    chrome = mat("prop.chrome", (0.75, 0.75, 0.76), 0.25)
    chrome.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    black = mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    z0 = 0.014                                                               # basket bottom (spouts reach down to z = 0)
    prof = [(0.0, z0), (0.028, z0), (0.034, z0 + 0.004), (0.034, z0 + 0.028), (0.031, z0 + 0.031), (0.027, z0 + 0.031),
            (0.027, z0 + 0.006), (0.0, z0 + 0.006)]
    body = new_obj("prop.portafilter", lathe(prof), chrome)
    ring = new_obj("prop.portafilter.basket_ring", lathe([(0.024, 0.004), (0.028, 0.004), (0.028, z0), (0.024, z0), (0.024, 0.004)]), chrome)   # naked basket
    ring.parent = body
    L = liquids()
    fill_column(body, "portafilter", 0.026, z0 + 0.006, z0 + 0.028, L["grounds"], suffix="grounds")   # 22 g ↔ the full heap: grind / tamp levels scale it
    fx_child(body, "fx_portafilter_puck", column(0.026, z0 + 0.006, z0 + 0.024), L["puck"])
    bm = bmesh.new()                                                         # handle: cylinder along -Y from the ring, rounded end
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.012, radius2=0.014, depth=0.105)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0, -0.034 - 0.0525, z0 + 0.016), verts=bm.verts)
    h = new_obj("prop.portafilter.handle", bm, black)
    h.parent = body
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.014)
    bmesh.ops.translate(bm, vec=(0, -0.034 - 0.105, z0 + 0.016), verts=bm.verts)
    e = new_obj("prop.portafilter.handle_end", bm, black)
    e.parent = body
    return body


def tamper():
    """Coffee tamper: chrome base disc, stem and a black knob. Origin: bottom of the base."""
    chrome = bpy.data.materials.get("prop.chrome") or mat("prop.chrome", (0.75, 0.75, 0.76), 0.25)
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    base = new_obj("prop.tamper", lathe([(0.0, 0.0), (0.0265, 0.0), (0.0265, 0.012), (0.010, 0.014), (0.010, 0.040), (0.0, 0.040)]), chrome)
    knob = new_obj("prop.tamper.knob", lathe([(0.0, 0.038), (0.014, 0.040), (0.021, 0.055), (0.021, 0.075), (0.016, 0.088), (0.0, 0.090)]), black)
    knob.parent = base
    return base


def jug():
    """Steel milk jug (~0.35 L) with a handle at +X and a pouring lip at -X. Origin: bottom centre."""
    steel = mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    steel.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    prof = [(0.0, 0.0), (0.038, 0.0), (0.042, 0.004), (0.040, 0.060), (0.044, 0.100), (0.0425, 0.100), (0.0385, 0.062), (0.0385, 0.006), (0.0, 0.006)]
    o = new_obj("prop.jug", lathe(prof, 40), steel)
    bm = bmesh.new()                                                         # handle: loop made of a rotated torus segment approximated by a bent box
    pts = [(0.044, 0.030), (0.062, 0.034), (0.068, 0.050), (0.062, 0.070), (0.044, 0.078)]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.004, radius2=0.004, depth=math.hypot(x1 - x0, z1 - z0) + 0.004)
        seg = [v for v in bm.verts if not v.tag]
        ang = math.atan2(x1 - x0, z1 - z0)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Y"), verts=seg)
        bmesh.ops.translate(bm, vec=((x0 + x1) / 2, 0, (z0 + z1) / 2), verts=seg)
        for v in seg:
            v.tag = True
    h = new_obj("prop.jug.handle", bm, steel)
    h.parent = o
    L = liquids()
    fill_column(o, "jug", 0.036, 0.006, 0.090, L["milk"])
    fx_child(o, "fx_jug_foam", column(0.036, 0.080, 0.096), foam_material())
    stream(o, "jug", (-0.040, 0.0, 0.100), (-1.0, 0.0, -1.2), material=L["milk"])
    return o


def cup():
    """Small white espresso cup (demitasse, 0.065 tall) with a handle at +X. Origin: bottom centre."""
    white = mat("prop.cup", (0.93, 0.92, 0.90), 0.3)
    prof = [(0.0, 0.0), (0.022, 0.0), (0.025, 0.003), (0.031, 0.062), (0.0315, 0.065), (0.0295, 0.065), (0.0285, 0.060), (0.0225, 0.006), (0.0, 0.006)]
    o = new_obj("prop.cup", lathe(prof, 36), white)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.004, radius2=0.004, depth=0.030)
    bmesh.ops.translate(bm, vec=(0.040, 0, 0.034), verts=bm.verts)
    for dz, L in ((0.049, 0.016), (0.019, 0.016)):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.004, radius2=0.004, depth=L)
        vs = res["verts"]
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=vs)
        bmesh.ops.translate(bm, vec=(0.033, 0, dz), verts=vs)
    h = new_obj("prop.cup.handle", bm, white)
    h.parent = o
    L = liquids()
    fill_column(o, "cup", 0.026, 0.006, 0.056, L["espresso"])
    fx_child(o, "fx_cup_crema", column(0.0265, 0.050, 0.058), crema_material())
    fx_child(o, "fx_cup_milk", column(0.0265, 0.050, 0.058), L["milk"])              # the milk film on a latte (the fill below is beige: fx.fill_colour)
    fx_child(o, "fx_cup_foam_thick", dome(0.0265, 0.050, 0.070), foam_material())     # a cappuccino's dome, 1.2 cm over the fill (coffee_sim_realism Task 3)
    stream(o, "cup", (-0.030, 0.0, 0.062), (-1.0, 0.0, -1.2), r=0.003, material=L["espresso"])
    return o


def bean_bag():
    """Kraft coffee bag, open top rolled over, a printed roast-date patch on the front (-Y). Origin: bottom centre."""
    kraft = _mat_cached("prop.kraft", (0.72, 0.58, 0.40), 0.8)
    ink = _mat_cached("prop.ink", (0.12, 0.10, 0.09), 0.6)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.10, 0.06, 0.17), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.085), verts=bm.verts)
    o = new_obj("prop.bean_bag", bm, kraft, smooth=False)
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=0.013, radius2=0.013, depth=0.104)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.178), verts=bm.verts)
    roll = new_obj("prop.bean_bag.roll", bm, kraft); roll.parent = o
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.06, 0.002, 0.03), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, -0.031, 0.10), verts=bm.verts)
    lab = new_obj("prop.bean_bag.label", bm, ink, smooth=False); lab.parent = o
    stream(o, "bean_bag", (-0.050, 0.0, 0.185), (-1.0, 0.0, -1.0), r=0.007, material=liquids()["beans"])
    return o


def dosing_cup():
    """Steel single-dose cup (60 mm, 60 mm tall). Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0), (0.029, 0.0), (0.030, 0.002), (0.030, 0.060), (0.0285, 0.060), (0.0285, 0.003), (0.0, 0.003)]
    o = new_obj("prop.dosing_cup", lathe(prof, 40), steel)
    L = liquids()
    fill_column(o, "dosing_cup", 0.027, 0.003, 0.033, L["grounds"], suffix="grounds")   # plan 3 Task 1: 25 g (the ledger cap) ↔ 30 mm, scaled by the grind / dose levels
    stream(o, "dosing_cup", (-0.030, 0.0, 0.060), (-1.0, 0.0, -1.2), r=0.006, material=L["grounds"])
    return o


def glass():
    """Double-wall glass (300 mL, 120 mm tall). Origin: bottom centre."""
    g = glass_mat("prop.glass")                                   # clear glass, shadow rays pass: the level inside is lit and reads against the scene
    prof = [(0.0, 0.0), (0.036, 0.0), (0.038, 0.004), (0.038, 0.120), (0.034, 0.120), (0.033, 0.015), (0.0, 0.015)]
    o = new_obj("prop.glass", lathe(prof, 40), g)
    L = liquids()
    fill_column(o, "glass", 0.031, 0.015, 0.105, L["americano"])
    for k, (dx, dy, dz) in enumerate(((0.010, 0.006, 0.027), (-0.009, -0.007, 0.049), (0.004, -0.010, 0.071)), 1):
        bm = bmesh.new(); bmesh.ops.create_cube(bm, size=0.024); bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(20 * k), 3, "Z"), verts=bm.verts)
        bmesh.ops.translate(bm, vec=(dx, dy, dz), verts=bm.verts)
        fx_child(o, f"fx_glass_icecube{k}", bm, L["ice"])
    return o


def ice_bucket():
    """Steel ice bucket with a handle at +X; full of ice at the start (fx_ice_bucket_fill_1). Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0), (0.060, 0.0), (0.065, 0.005), (0.065, 0.130), (0.062, 0.130), (0.062, 0.006), (0.0, 0.006)]
    o = new_obj("prop.ice_bucket", lathe(prof, 48), steel)
    bm = bmesh.new()
    pts = [(0.065, 0.060), (0.088, 0.066), (0.094, 0.090), (0.088, 0.114), (0.065, 0.120)]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.005, radius2=0.005, depth=math.hypot(x1 - x0, z1 - z0) + 0.005)
        vs = res["verts"]
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.atan2(x1 - x0, z1 - z0), 3, "Y"), verts=vs)
        bmesh.ops.translate(bm, vec=((x0 + x1) / 2, 0, (z0 + z1) / 2), verts=vs)
    h = new_obj("prop.ice_bucket.handle", bm, steel); h.parent = o
    fx_child(o, "fx_ice_bucket_fill_1", column(0.058, 0.006, 0.100), liquids()["ice"])
    return o


def scoop():
    """Ice scoop: a bowl (r 25 mm) with a handle along +X. Origin: bottom of the bowl."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0)] + [(0.025 * math.sin(a), 0.025 - 0.025 * math.cos(a)) for a in [math.radians(x) for x in range(15, 91, 15)]] + \
           [(0.023, 0.025), (0.0, 0.004)]
    o = new_obj("prop.scoop", lathe(prof, 32), steel)
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, segments=14, radius1=0.006, radius2=0.007, depth=0.120)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=bm.verts); bmesh.ops.translate(bm, vec=(0.085, 0, 0.022), verts=bm.verts)
    h = new_obj("prop.scoop.handle", bm, steel); h.parent = o
    fx_child(o, "fx_scoop_ice", column(0.020, 0.006, 0.030, 24), liquids()["ice"])
    return o


def milk_carton():
    """One-litre milk carton with a gable top, pour spout at -X. Origin: bottom centre."""
    white = _mat_cached("prop.carton", (0.93, 0.95, 0.97), 0.5)
    blue = _mat_cached("prop.carton_blue", (0.25, 0.45, 0.75), 0.5)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.070, 0.070, 0.190), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.095), verts=bm.verts)
    o = new_obj("prop.milk_carton", bm, white, smooth=False)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.070, 0.030, 0.025), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.2025), verts=bm.verts)
    top = new_obj("prop.milk_carton.gable", bm, white, smooth=False); top.parent = o
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.002, 0.050, 0.060), verts=bm.verts); bmesh.ops.translate(bm, vec=(-0.036, 0, 0.100), verts=bm.verts)
    lab = new_obj("prop.milk_carton.label", bm, blue, smooth=False); lab.parent = o
    stream(o, "milk_carton", (-0.036, 0.0, 0.212), (-1.0, 0.0, -1.0), r=0.005, material=liquids()["milk"])
    return o


def water_pitcher():
    """Glass water pitcher (1.5 L) with a handle at +X and a lip at -X; water level shown by fills. Origin: bottom centre."""
    g = glass_mat("prop.pitcher_glass")
    prof = [(0.0, 0.0), (0.060, 0.0), (0.065, 0.005), (0.065, 0.200), (0.062, 0.200), (0.062, 0.006), (0.0, 0.006)]
    o = new_obj("prop.water_pitcher", lathe(prof, 48), g)
    bm = bmesh.new()
    pts = [(0.065, 0.080), (0.088, 0.088), (0.094, 0.120), (0.088, 0.152), (0.065, 0.160)]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.006, radius2=0.006, depth=math.hypot(x1 - x0, z1 - z0) + 0.006)
        vs = res["verts"]
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.atan2(x1 - x0, z1 - z0), 3, "Y"), verts=vs)
        bmesh.ops.translate(bm, vec=((x0 + x1) / 2, 0, (z0 + z1) / 2), verts=vs)
    h = new_obj("prop.water_pitcher.handle", bm, g); h.parent = o
    L = liquids()
    fill_column(o, "water_pitcher", 0.060, 0.006, 0.180, L["water"])
    stream(o, "water_pitcher", (-0.065, 0.0, 0.200), (-1.0, 0.0, -1.2), r=0.006, material=L["water"])
    return o


def knock_box():
    """Knock box: an open bin with a rubber bar across the top; a knocked-out puck lands inside (fx_knock_box_puck). Origin: bottom centre."""
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    rubber = _mat_cached("prop.rubber", (0.05, 0.05, 0.05), 0.9)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.160, 0.140, 0.100), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.050), verts=bm.verts)
    o = new_obj("prop.knock_box", bm, black, smooth=False)
    # hollow: an inner cube subtracted would need a boolean; a dark inset face reads as open from the cameras
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.140, 0.120, 0.002), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.101), verts=bm.verts)
    inset = new_obj("prop.knock_box.inset", bm, rubber, smooth=False); inset.parent = o
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=0.012, radius2=0.012, depth=0.150)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts); bmesh.ops.translate(bm, vec=(0, 0, 0.100), verts=bm.verts)
    bar = new_obj("prop.knock_box.bar", bm, rubber); bar.parent = o
    fx_child(o, "fx_knock_box_puck", column(0.027, 0.102, 0.120), liquids()["puck"])
    return o


def saucepan():
    """Stainless saucepan (d 0.18, 0.09 tall) with a long handle toward -Y. Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    steel.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    prof = [(0.0, 0.0), (0.086, 0.0), (0.090, 0.004), (0.090, 0.088), (0.095, 0.092), (0.0925, 0.092), (0.0875, 0.088), (0.0875, 0.006), (0.0, 0.006)]
    o = new_obj("prop.saucepan", lathe(prof, 48), steel)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=0.011, radius2=0.013, depth=0.17)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0, -0.09 - 0.085, 0.075), verts=bm.verts)
    h = new_obj("prop.saucepan.handle", bm, black)
    h.parent = o
    return o


def stockpot():
    """Stainless stockpot (d 0.24, 0.16 tall) with two loop handles at +X/-X. Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0), (0.116, 0.0), (0.120, 0.004), (0.120, 0.158), (0.126, 0.162), (0.1235, 0.162), (0.1175, 0.158), (0.1175, 0.006), (0.0, 0.006)]
    o = new_obj("prop.stockpot", lathe(prof, 56), steel)
    for sx in (-1, 1):
        bm = bmesh.new()
        pts = [(0.120, 0.120), (0.150, 0.125), (0.158, 0.140), (0.150, 0.152), (0.120, 0.150)]
        for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
            res = bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.005, radius2=0.005, depth=math.hypot(x1 - x0, z1 - z0) + 0.006)
            seg = res["verts"]
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.atan2(x1 - x0, z1 - z0), 3, "Y"), verts=seg)
            bmesh.ops.translate(bm, vec=(sx * (x0 + x1) / 2, 0, (z0 + z1) / 2), verts=seg)
        h = new_obj(f"prop.stockpot.handle_{'l' if sx < 0 else 'r'}", bm, steel)
        h.parent = o
    return o


# ---- plan 2 Task 4 (2026-10-20): tools, cleaning supplies, the glass cup, the sink, and the hopper / lid / upper burr as props
def _box(sx, sy, sz, cx=0.0, cy=0.0, cz=None):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(cx, cy, sz / 2 if cz is None else cz), verts=bm.verts)
    return bm


def _child(parent, name, bm, material, smooth=True):
    o = new_obj(f"{parent.name}.{name}", bm, material, smooth)
    o.parent = parent
    return o


def cloth():
    """Folded microfibre cloth, 12 × 12 cm, 12 mm thick (palm_wrap from above). Origin: bottom centre."""
    blue = _mat_cached("prop.cloth", (0.20, 0.42, 0.72), 0.95)
    o = new_obj("prop.cloth", _box(0.12, 0.12, 0.012), blue, smooth=False)
    _child(o, "fold", _box(0.118, 0.004, 0.003, 0.0, -0.030, 0.0125), _mat_cached("prop.cloth_fold", (0.16, 0.35, 0.62), 0.95), smooth=False)   # a fold line
    return o


def cleaning_disc():
    """Blind basket for backflushing (cleaning disc): a shallow steel cup with a rim lip, r 31 mm. Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0), (0.026, 0.0), (0.028, 0.002), (0.028, 0.019), (0.031, 0.020), (0.031, 0.023), (0.0265, 0.023), (0.0265, 0.0025), (0.0, 0.0025)]
    return new_obj("prop.cleaning_disc", lathe(prof, 40), steel)


def tablet_tub():
    """Small tub of cleaning tablets (white, blue lid), r 22 mm. Origin: bottom centre."""
    white = _mat_cached("prop.tub", (0.94, 0.94, 0.95), 0.4)
    blue = _mat_cached("prop.tub_lid", (0.15, 0.35, 0.75), 0.4)
    o = new_obj("prop.tablet_tub", lathe([(0.0, 0.0), (0.021, 0.0), (0.022, 0.002), (0.022, 0.055), (0.0, 0.055)], 32), white)
    _child(o, "lid", lathe([(0.0, 0.055), (0.0225, 0.055), (0.0225, 0.066), (0.0, 0.066)], 32), blue)
    _child(o, "label", lathe([(0.0222, 0.018), (0.0225, 0.018), (0.0225, 0.040), (0.0222, 0.040)], 32), blue)
    stream(o, "tablet_tub", (-0.022, 0.0, 0.066), (-1.0, 0.0, -1.2), length=0.03, r=0.006, material=liquids()["tablet"])   # a tablet dropping out
    return o


def descaler():
    """Descaler bottle (slim, 500 mL): translucent body, shoulder, long neck with a cap; pours from the neck. Origin: bottom centre."""
    body = _mat_cached("prop.descaler_bottle", (0.95, 0.80, 0.35), 0.25)
    cap = _mat_cached("prop.descaler_cap", (0.85, 0.25, 0.10), 0.4)
    prof = [(0.0, 0.0), (0.020, 0.0), (0.022, 0.004), (0.022, 0.120), (0.018, 0.135), (0.012, 0.145), (0.012, 0.185), (0.0, 0.185)]   # slim (r 22 mm): the counter is full
    o = new_obj("prop.descaler", lathe(prof, 36), body)
    _child(o, "cap", lathe([(0.0, 0.185), (0.013, 0.185), (0.013, 0.200), (0.0, 0.200)], 24), cap)
    stream(o, "descaler", (-0.012, 0.0, 0.200), (-1.0, 0.0, -1.2), r=0.004, material=liquids()["descaler"])
    return o


def wdt_tool():
    """WDT (distribution) tool standing on its needles: six steel needles under a wooden handle with a black cap. Origin: needle tips."""
    wood = _mat_cached("prop.wood", (0.55, 0.36, 0.20), 0.6)
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    o = new_obj("prop.wdt_tool", lathe([(0.0, 0.030), (0.009, 0.030), (0.010, 0.040), (0.010, 0.100), (0.0, 0.100)], 24), wood)
    _child(o, "cap", lathe([(0.0, 0.100), (0.0102, 0.100), (0.0102, 0.108), (0.0, 0.110)], 24), black)
    bm = bmesh.new()
    for k in range(6):
        a = 2 * math.pi * k / 6
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.0005, radius2=0.0005, depth=0.032)
        bmesh.ops.translate(bm, vec=(0.005 * math.cos(a), 0.005 * math.sin(a), 0.016), verts=res["verts"])
    _child(o, "needles", bm, steel, smooth=False)
    return o


def filter_cartridge(pid, rgb):
    """Water filter cartridge (charcoal mesh body, blue cap with a pull tab), r 19 mm, 95 mm tall. Origin: bottom centre."""
    body = _mat_cached(f"prop.{pid}", rgb, 0.8)
    blue = _mat_cached("prop.filter_cap", (0.15, 0.35, 0.70), 0.4)
    o = new_obj(f"prop.{pid}", lathe([(0.0, 0.0), (0.017, 0.0), (0.019, 0.004), (0.019, 0.070), (0.0, 0.070)], 32), body)
    _child(o, "cap", lathe([(0.0, 0.070), (0.019, 0.070), (0.019, 0.083), (0.0, 0.083)], 32), blue)
    _child(o, "tab", _box(0.004, 0.026, 0.012, 0.0, 0.0, 0.089), blue, smooth=False)
    return o


def grinder_brush():
    """Grinder brush lying on the counter: wooden handle along +X, a bristle head at -X. Origin: bottom, at the head–handle joint."""
    wood = _mat_cached("prop.wood", (0.55, 0.36, 0.20), 0.6)
    bristle = _mat_cached("prop.bristle", (0.10, 0.08, 0.07), 0.9)
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=0.0065, radius2=0.0055, depth=0.075)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0.0375, 0.0, 0.0065), verts=bm.verts)
    o = new_obj("prop.grinder_brush", bm, wood)
    _child(o, "ferrule", _box(0.010, 0.016, 0.012, -0.005, 0.0, 0.0065), bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30), smooth=False)
    _child(o, "bristles", _box(0.025, 0.020, 0.016, -0.0225, 0.0, 0.008), bristle, smooth=False)
    return o


def latte_mug():
    """Ceramic latte mug (r 42 mm, 95 mm; a cup variant, coffee_sim_realism Task 6) with a handle at +X. Origin: bottom centre."""
    white = mat("prop.latte_mug", (0.94, 0.93, 0.90), 0.3)
    prof = [(0.0, 0.0), (0.037, 0.0), (0.040, 0.004), (0.042, 0.092), (0.0425, 0.095), (0.0395, 0.095), (0.038, 0.090), (0.0365, 0.006), (0.0, 0.006)]
    o = new_obj("prop.latte_mug", lathe(prof, 40), white)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.005, radius2=0.005, depth=0.046)
    bmesh.ops.translate(bm, vec=(0.060, 0, 0.048), verts=bm.verts)
    for dz, L in ((0.070, 0.022), (0.026, 0.022)):
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.005, radius2=0.005, depth=L)
        vs = res["verts"]
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=vs)
        bmesh.ops.translate(bm, vec=(0.050, 0, dz), verts=vs)
    h = new_obj("prop.latte_mug.handle", bm, white)
    h.parent = o
    L = liquids()
    fill_column(o, "latte_mug", 0.0365, 0.006, 0.086, L["espresso"])
    fx_child(o, "fx_latte_mug_crema", column(0.037, 0.080, 0.088), crema_material())
    fx_child(o, "fx_latte_mug_milk", column(0.037, 0.080, 0.088), L["milk"])
    fx_child(o, "fx_latte_mug_foam_thick", dome(0.037, 0.080, 0.102), foam_material())
    stream(o, "latte_mug", (-0.041, 0.0, 0.092), (-1.0, 0.0, -1.2), r=0.004, material=L["espresso"])
    return o


def takeaway_cup():
    """Paper takeaway cup (r 32 → 45 mm, 110 mm; a cup variant, coffee_sim_realism Task 6) with a brown sleeve. Origin: bottom centre."""
    paper = mat("prop.takeaway_cup", (0.93, 0.90, 0.85), 0.6)
    sleeve = mat("prop.takeaway_cup.sleeve", (0.45, 0.30, 0.18), 0.8)
    prof = [(0.0, 0.0), (0.030, 0.0), (0.032, 0.003), (0.0445, 0.108), (0.0455, 0.110), (0.0435, 0.110), (0.0425, 0.106), (0.0305, 0.006), (0.0, 0.006)]
    o = new_obj("prop.takeaway_cup", lathe(prof, 40), paper)
    sl = new_obj("prop.takeaway_cup.sleeve", lathe([(0.0355, 0.030), (0.0375, 0.030), (0.0425, 0.072), (0.0405, 0.072), (0.0355, 0.030)], 40), sleeve)
    sl.parent = o
    L = liquids()
    fill_column(o, "takeaway_cup", 0.0300, 0.006, 0.100, L["espresso"])
    fx_child(o, "fx_takeaway_cup_crema", column(0.040, 0.096, 0.104), crema_material())
    fx_child(o, "fx_takeaway_cup_milk", column(0.040, 0.096, 0.104), L["milk"])
    fx_child(o, "fx_takeaway_cup_foam_thick", dome(0.040, 0.096, 0.118), foam_material())
    stream(o, "takeaway_cup", (-0.044, 0.0, 0.108), (-1.0, 0.0, -1.2), r=0.004, material=L["espresso"])
    return o


def glass_cup():
    """Tall clear glass cup (r 35 mm, 120 mm; latte / americano): refraction-free glass, one scalable fill, crema / milk caps and a
    rosetta decal riding on the surface, a pour stream at -X. Origin: bottom centre."""
    g = glass_mat("prop.glass_cup")
    prof = [(0.0, 0.0), (0.032, 0.0), (0.035, 0.004), (0.035, 0.120), (0.032, 0.120), (0.031, 0.012), (0.0, 0.012)]
    o = new_obj("prop.glass_cup", lathe(prof, 40), g)
    L = liquids()
    fill_column(o, "glass_cup", 0.0295, 0.012, 0.110, L["espresso"])
    fx_child(o, "fx_glass_cup_crema", column(0.0298, 0.105, 0.113), crema_material())
    fx_child(o, "fx_glass_cup_milk", column(0.0298, 0.105, 0.114), L["milk"])            # the milk film on a latte
    fx_child(o, "fx_glass_cup_foam_thick", dome(0.0298, 0.105, 0.128), foam_material())  # a cappuccino's dome (coffee_sim_realism Task 3)
    bm = bmesh.new()                                                         # rosetta: a white leaf (flattened disc) with a stem on the surface
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.016, radius2=0.016, depth=0.001)
    bmesh.ops.scale(bm, vec=(0.75, 1.0, 1.0), verts=bm.verts)
    res = bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=(0.002, 0.024, 0.001), verts=res["verts"])
    bmesh.ops.translate(bm, vec=(0.0, -0.010, 0.0), verts=res["verts"])
    bmesh.ops.translate(bm, vec=(0.0, 0.0, 0.1146), verts=bm.verts)
    fx_child(o, "fx_glass_cup_rosetta", bm, foam_material())
    stream(o, "glass_cup", (-0.035, 0.0, 0.120), (-1.0, 0.0, -1.2), r=0.004, material=L["espresso"])
    return o


def sink():
    """Counter-top sink basin 0.30 × 0.24 × 0.12 m, open top, grey steel, with a drain; `fx_sink_water` is a puddle on its floor. Not
    graspable (no grasps): the place "the sink". Origin: bottom centre."""
    grey = _mat_cached("prop.sink", (0.55, 0.56, 0.57), 0.35, Metallic=0.6)
    sx, sy, h, t_wall, t_floor = 0.30, 0.24, 0.12, 0.012, 0.010
    o = new_obj("prop.sink", _box(sx, sy, t_floor), grey, smooth=False)
    for name, (bx, by, cx, cy) in {"wall_front": (sx, t_wall, 0.0, -(sy - t_wall) / 2), "wall_back": (sx, t_wall, 0.0, (sy - t_wall) / 2),
                                   "wall_left": (t_wall, sy - 2 * t_wall, -(sx - t_wall) / 2, 0.0), "wall_right": (t_wall, sy - 2 * t_wall, (sx - t_wall) / 2, 0.0)}.items():
        _child(o, name, _box(bx, by, h, cx, cy), grey, smooth=False)
    drain = bmesh.new(); bmesh.ops.create_cone(drain, cap_ends=True, segments=24, radius1=0.020, radius2=0.020, depth=0.001)
    bmesh.ops.translate(drain, vec=(0.0, 0.0, t_floor + 0.0005), verts=drain.verts)
    _child(o, "drain", drain, _mat_cached("prop.drain", (0.10, 0.10, 0.10), 0.5))
    fx_child(o, "fx_sink_water", _box(sx - 2 * t_wall - 0.02, sy - 2 * t_wall - 0.02, 0.004, 0.0, 0.0, t_floor + 0.002), liquids()["water"])
    return o


HOPPER_H = 0.140                  # the device's hopper seat assumes this height (build_coffee_machine.HOPPER_H; tests/test_coffee_machine.py)


def hopper():
    """Bean hopper (r 60 mm, 140 mm): a black twist collar at the bottom (it seats on the grinder with a ± 0.5 rad twist), a clear body
    (refraction-free glass_mat, so the beans read) with a floor, one scalable bean column, a pour stream at -X for emptying it.
    Origin: bottom centre of the collar."""
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    g = glass_mat("prop.hopper_clear")
    prof = [(0.0, 0.022), (0.060, 0.022), (0.060, HOPPER_H), (0.057, HOPPER_H), (0.057, 0.025), (0.0, 0.025)]
    o = new_obj("prop.hopper", lathe(prof, 56), g)
    _child(o, "collar", lathe([(0.030, 0.0), (0.064, 0.0), (0.064, 0.022), (0.030, 0.022), (0.030, 0.0)], 56), black)
    for k in range(4):                                                       # grip lugs on the collar
        a = math.pi / 4 + k * math.pi / 2
        lug = _box(0.006, 0.014, 0.016, 0.0, 0.0, 0.011)
        bmesh.ops.translate(lug, vec=(0.066, 0.0, 0.0), verts=lug.verts)
        bmesh.ops.rotate(lug, cent=(0, 0, 0), matrix=Matrix.Rotation(a, 3, "Z"), verts=lug.verts)
        _child(o, f"lug{k}", lug, black, smooth=False)
    L = liquids()
    fill_column(o, "hopper", 0.0555, 0.025, 0.135, L["beans"])
    stream(o, "hopper", (-0.058, 0.0, HOPPER_H), (-1.0, 0.0, -1.0), r=0.007, material=L["beans"])
    return o


def hopper_lid():
    """Lift-off hopper lid: a black disc r 62 mm with a knob on top. Origin: bottom centre (it rests on the hopper's rim)."""
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    o = new_obj("prop.hopper_lid", lathe([(0.0, 0.0), (0.062, 0.0), (0.062, 0.007), (0.058, 0.010), (0.0, 0.010)], 56), black)
    _child(o, "knob", lathe([(0.0, 0.010), (0.012, 0.010), (0.012, 0.019), (0.009, 0.022), (0.0, 0.022)], 24), black)
    return o


def burr():
    """Upper burr: a steel burr ring (r 30 mm) in a black carrier with two lift tabs, 25 mm tall; `fx_burr_grounds` is the dust ring
    of old grounds on it (shown while the grinder is dirty). Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    o = new_obj("prop.burr", lathe([(0.012, 0.0), (0.028, 0.0), (0.028, 0.018), (0.012, 0.012), (0.012, 0.0)], 40), steel)
    _child(o, "carrier", lathe([(0.026, 0.016), (0.030, 0.016), (0.030, 0.025), (0.026, 0.025), (0.026, 0.016)], 40), black)
    for sy in (-1, 1):                                                       # lift tabs at ±Y, inside the 25 mm height (the pinch is at +X)
        _child(o, f"tab_{'f' if sy < 0 else 'b'}", _box(0.010, 0.006, 0.006, 0.0, sy * 0.033, 0.022), black, smooth=False)
    fx_child(o, "fx_burr_grounds", lathe([(0.013, 0.012), (0.026, 0.017), (0.026, 0.020), (0.013, 0.015), (0.013, 0.012)], 40), liquids()["grounds"])
    return o


BASKET_R = 0.0265                 # outer radius: nests inside the portafilter's basket holder (its inner wall is at r 27 mm)


def basket(pid, h, dual):
    """A filter basket (coffee_manual_coverage batch 1): a thin steel cup, r 26.5 mm, `h` tall (1 cup 20 mm, 2 cup 24 mm) that sits in the
    portafilter's holder; a dual-wall basket carries a darker second floor. Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    prof = [(0.0, 0.0), (BASKET_R - 0.004, 0.0), (BASKET_R, 0.003), (BASKET_R, h), (BASKET_R - 0.001, h), (BASKET_R - 0.001, 0.002), (0.0, 0.002)]
    o = new_obj(f"prop.{pid}", lathe(prof, 40), steel)
    if dual:
        dark = _mat_cached("prop.basket_dual", (0.42, 0.42, 0.44), 0.5)
        _child(o, "inner", lathe([(0.0, 0.002), (BASKET_R - 0.003, 0.002), (BASKET_R - 0.003, 0.006), (0.0, 0.006)], 40), dark)
    return o


def razor():
    """The Razor dose trimmer: a steel disc (r 28 mm) whose two shoulders rest on the basket rim, a straight blade under it, a black knob on
    top to hold it by. Origin: the blade's underside (the disc's bottom is 10 mm up)."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    o = new_obj("prop.razor", lathe([(0.0, 0.010), (0.028, 0.010), (0.028, 0.014), (0.0, 0.014)], 40), steel)
    _child(o, "blade", _box(0.050, 0.003, 0.010, 0.0, 0.0, 0.0), steel, smooth=False)
    for sx in (-1, 1):
        _child(o, f"shoulder_{'l' if sx < 0 else 'r'}", _box(0.008, 0.014, 0.004, sx * 0.028, 0.0, 0.012), steel, smooth=False)
    _child(o, "knob", lathe([(0.0, 0.014), (0.008, 0.014), (0.009, 0.030), (0.0, 0.032)], 24), black)
    return o


def dosing_funnel():
    """Dosing funnel: a short black ring that sits on the portafilter's rim (outer r 40 mm, inner r 30 mm, 30 mm tall). Origin: bottom centre."""
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    prof = [(0.030, 0.0), (0.040, 0.0), (0.040, 0.030), (0.0335, 0.030), (0.030, 0.004), (0.030, 0.0)]
    return new_obj("prop.dosing_funnel", lathe(prof, 40), black)


def filter_holder():
    """The water filter holder (coffee_manual_coverage batch 3): a short white cup (r 24 mm, 30 mm tall, 4 mm floor) the cartridge seats
    in, with a black date dial ring around its top and a pointer nub. Origin: bottom centre."""
    white = _mat_cached("prop.holder", (0.92, 0.92, 0.93), 0.45)
    black = bpy.data.materials.get("prop.black_plastic") or mat("prop.black_plastic", (0.03, 0.03, 0.03), 0.45)
    o = new_obj("prop.filter_holder", lathe([(0.0, 0.0), (0.022, 0.0), (0.024, 0.002), (0.024, 0.030), (0.022, 0.030), (0.022, 0.004), (0.0, 0.004)], 36), white)
    _child(o, "dial", lathe([(0.024, 0.020), (0.0275, 0.020), (0.0275, 0.027), (0.024, 0.027)], 36), black)
    _child(o, "pointer", _box(0.004, 0.003, 0.004, 0.0, -0.0285, 0.0235), black, smooth=False)
    return o


def cleaning_tool():
    """The machine's cleaning tool (coffee_manual_coverage batch 5): a flat steel bar lying along +X with a pin at its -X end and a spanner
    notch at the +X end; it unscrews the wand tip and clears its holes. Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    o = new_obj("prop.cleaning_tool", _box(0.070, 0.016, 0.004, 0.0, 0.0, 0.0), steel, smooth=False)
    pin = bmesh.new(); bmesh.ops.create_cone(pin, cap_ends=True, segments=8, radius1=0.0008, radius2=0.0004, depth=0.014)
    bmesh.ops.rotate(pin, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(-90), 3, "Y"), verts=pin.verts)
    bmesh.ops.translate(pin, vec=(-0.042, 0.0, 0.002), verts=pin.verts)
    _child(o, "pin", pin, steel, smooth=False)
    for sy in (-1, 1):
        _child(o, f"jaw_{'l' if sy < 0 else 'r'}", _box(0.012, 0.004, 0.004, 0.041, sy * 0.006, 0.0), steel, smooth=False)
    return o


# ---- allen_espresso_room (2026-12-03): the Linea Classic S station's blind filter, the espresso cleaning powder and the soaking container
def blind_filter():
    """The blind (blank) filter basket for backflushing: the 2-cup basket's size with a solid dark floor, no holes; the cleaning powder
    dosed into it shows as a pale pile (state effect fx_blind_filter_powder). Origin: bottom centre."""
    steel = bpy.data.materials.get("prop.steel") or mat("prop.steel", (0.70, 0.70, 0.71), 0.30)
    h = 0.024
    prof = [(0.0, 0.0), (BASKET_R - 0.004, 0.0), (BASKET_R, 0.003), (BASKET_R, h), (BASKET_R - 0.001, h), (BASKET_R - 0.001, 0.002), (0.0, 0.002)]
    o = new_obj("prop.blind_filter", lathe(prof, 40), steel)
    dark = _mat_cached("prop.blind_floor", (0.12, 0.12, 0.13), 0.7)
    _child(o, "floor", lathe([(0.0, 0.002), (BASKET_R - 0.0015, 0.002), (BASKET_R - 0.0015, 0.0075), (0.0, 0.0075)], 40), dark)
    powder = _mat_cached("prop.fx_powder", (0.93, 0.93, 0.89), 0.9)
    fx_child(o, "fx_blind_filter_powder", column(BASKET_R - 0.004, 0.0075, 0.0115), powder)
    return o


def detergent():
    """A tub of espresso cleaning powder (white, red lid), r 35 mm, 90 mm tall; a powder stream when tipped. Origin: bottom centre."""
    white = _mat_cached("prop.tub", (0.94, 0.94, 0.95), 0.4)
    red = _mat_cached("prop.tub_lid_red", (0.75, 0.12, 0.10), 0.4)
    o = new_obj("prop.detergent", lathe([(0.0, 0.0), (0.034, 0.0), (0.035, 0.002), (0.035, 0.078), (0.0, 0.078)], 32), white)
    _child(o, "lid", lathe([(0.0, 0.078), (0.036, 0.078), (0.036, 0.090), (0.0, 0.090)], 32), red)
    _child(o, "label", lathe([(0.0352, 0.020), (0.0355, 0.020), (0.0355, 0.060), (0.0352, 0.060)], 32), red)
    powder = _mat_cached("prop.fx_powder", (0.93, 0.93, 0.89), 0.9)
    stream(o, "detergent", (-0.035, 0.0, 0.090), (-1.0, 0.0, -1.2), length=0.03, r=0.005, material=powder)
    return o


def soak_tub():
    """A heat-resistant soaking container (grey plastic, r 70 mm, 75 mm tall) with a water fill column and a pour stream. Origin: bottom centre."""
    grey = _mat_cached("prop.soak_tub", (0.62, 0.64, 0.66), 0.35)
    prof = [(0.0, 0.0), (0.065, 0.0), (0.069, 0.004), (0.070, 0.075), (0.0675, 0.075), (0.0665, 0.006), (0.0, 0.006)]
    o = new_obj("prop.soak_tub", lathe(prof, 48), grey)
    L = liquids()
    fill_column(o, "soak_tub", 0.065, 0.006, 0.070, L["water"])
    stream(o, "soak_tub", (-0.069, 0.0, 0.073), (-1.0, 0.0, -1.2), r=0.005, material=L["water"])
    return o


def bbox(o):
    pts = [ob.matrix_world @ Vector(c) for ob in [o] + list(o.children) for c in ob.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def bbox_visible(o):
    pts = [ob.matrix_world @ Vector(c) for ob in [o] + [c for c in o.children if not c.hide_render] for c in ob.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


NEW_GRASPS = {"blind_filter": {"rim": [0.0265, 0.0, 0.022]}, "detergent": {"body": [0.035, 0.0, 0.045]}, "soak_tub": {"rim": [0.070, 0.0, 0.070]},   # allen_espresso_room
              "cloth": {"top": [0.0, 0.0, 0.012]}, "cleaning_disc": {"rim": [0.031, 0.0, 0.021]}, "tablet_tub": {"body": [0.022, 0.0, 0.035]},
              "descaler": {"neck": [0.012, 0.0, 0.165]}, "wdt_tool": {"handle": [0.010, 0.0, 0.075]}, "filter_cartridge": {"top": [0.0, 0.0, 0.089]},
              "filter_cartridge_new": {"top": [0.0, 0.0, 0.089]}, "grinder_brush": {"handle": [0.045, 0.0, 0.013]}, "glass_cup": {"side": [0.035, 0.0, 0.060]},
              "hopper": {"collar": [0.0, -0.061, 0.050]}, "hopper_lid": {"knob": [0.0, 0.0, 0.016]}, "burr": {"ring": [0.030, 0.0, 0.021]},
              "basket_single_1": {"rim": [BASKET_R, 0.0, 0.018]}, "basket_single_2": {"rim": [BASKET_R, 0.0, 0.022]},   # coffee_manual_coverage batch 1
              "basket_dual_1": {"rim": [BASKET_R, 0.0, 0.018]}, "basket_dual_2": {"rim": [BASKET_R, 0.0, 0.022]},
              "razor": {"knob": [0.0, 0.0, 0.028]}, "dosing_funnel": {"rim": [0.040, 0.0, 0.028]},
              "filter_holder": {"rim": [0.024, 0.0, 0.028]}, "cleaning_tool": {"handle": [0.010, 0.0, 0.004]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--measured", required=True)
    a = parse_script_args(ap)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    props = {"bowl": bowl(), "mug": mug(), "paper_stack_desk": paper_stack(), "portafilter": portafilter(), "tamper": tamper(), "jug": jug(), "cup": cup(), "saucepan": saucepan(), "stockpot": stockpot(),
             "bean_bag": bean_bag(), "dosing_cup": dosing_cup(), "glass": glass(), "ice_bucket": ice_bucket(), "scoop": scoop(), "milk_carton": milk_carton(),
             "water_pitcher": water_pitcher(), "knock_box": knock_box(),
             "cloth": cloth(), "cleaning_disc": cleaning_disc(), "tablet_tub": tablet_tub(), "descaler": descaler(), "wdt_tool": wdt_tool(),
             "filter_cartridge": filter_cartridge("filter_cartridge", (0.45, 0.42, 0.36)), "filter_cartridge_new": filter_cartridge("filter_cartridge_new", (0.93, 0.93, 0.92)),
             "grinder_brush": grinder_brush(), "glass_cup": glass_cup(), "sink": sink(), "hopper": hopper(), "hopper_lid": hopper_lid(), "burr": burr(),
             "basket_single_1": basket("basket_single_1", 0.020, False), "basket_single_2": basket("basket_single_2", 0.024, False),
             "basket_dual_1": basket("basket_dual_1", 0.020, True), "basket_dual_2": basket("basket_dual_2", 0.024, True),
             "razor": razor(), "dosing_funnel": dosing_funnel(), "filter_holder": filter_holder(), "cleaning_tool": cleaning_tool(),
             "latte_mug": latte_mug(), "takeaway_cup": takeaway_cup(),
             "blind_filter": blind_filter(), "detergent": detergent(), "soak_tub": soak_tub()}      # allen_espresso_room (2026-12-03)
    for k, m in (("bowl", 0.35), ("mug", 0.3), ("paper_stack_desk", 0.5), ("portafilter", 0.45), ("tamper", 0.25), ("jug", 0.30), ("cup", 0.12), ("saucepan", 0.9), ("stockpot", 1.4),
                 ("bean_bag", 0.30), ("dosing_cup", 0.12), ("glass", 0.25), ("ice_bucket", 0.60), ("scoop", 0.08), ("milk_carton", 1.05), ("water_pitcher", 0.55), ("knock_box", 1.20),
                 ("cloth", 0.05), ("cleaning_disc", 0.04), ("tablet_tub", 0.12), ("descaler", 0.55), ("wdt_tool", 0.03), ("filter_cartridge", 0.06), ("filter_cartridge_new", 0.05),
                 ("grinder_brush", 0.03), ("glass_cup", 0.20), ("sink", 6.0), ("hopper", 0.25), ("hopper_lid", 0.05), ("burr", 0.08),
                 ("basket_single_1", 0.03), ("basket_single_2", 0.035), ("basket_dual_1", 0.035), ("basket_dual_2", 0.04), ("razor", 0.05), ("dosing_funnel", 0.06), ("filter_holder", 0.04), ("cleaning_tool", 0.03), ("latte_mug", 0.30), ("takeaway_cup", 0.05), ("blind_filter", 0.04), ("detergent", 0.45), ("soak_tub", 0.25)):
        props[k]["mass_kg"] = m
    bpy.context.view_layer.update()
    measured = {}
    for k, o in props.items():
        lo, hi = bbox_visible(o)                                         # hidden effect meshes do not count toward the prop's extent
        measured[k] = {"object": o.name, "bbox_min": lo, "bbox_max": hi, "origin": "bottom centre", "mass_kg": o["mass_kg"]}
    measured["bowl"]["grasp"] = {"rim_pinch_points": [[0.078, 0.0, 0.055], [-0.078, 0.0, 0.055]], "rim_radius_m": 0.078,
                                 "rim_height_m": 0.058, "two_hand_rim_points": [[0.0, 0.078, 0.055], [0.0, -0.078, 0.055]]}
    measured["mug"]["grasp"] = {"handle_centre": [0.062, 0.0, 0.050], "handle_axis": [0, 1, 0], "body_radius_m": 0.040}
    measured["paper_stack_desk"]["grasp"] = {"front_edge_pinch": [0.0, -0.1485, 0.012], "side_edges": [[0.105, 0.0, 0.012], [-0.105, 0.0, 0.012]]}
    measured["portafilter"]["grasp"] = {"handle_centre": [0.0, -0.034 - 0.060, 0.030], "handle_axis_to_basket": [0, 1, 0], "basket_top_z": 0.045, "basket_radius_m": 0.034}
    measured["tamper"]["grasp"] = {"knob_centre": [0.0, 0.0, 0.070], "base_radius_m": 0.0265}
    measured["jug"]["grasp"] = {"handle_centre": [0.066, 0.0, 0.052], "handle_axis": [0, 0, 1], "body_radius_m": 0.042, "rim_z": 0.100}
    measured["cup"]["grasp"] = {"handle_centre": [0.040, 0.0, 0.034], "handle_axis": [0, 0, 1], "rim_z": 0.065}
    measured["saucepan"]["grasp"] = {"handle_centre": [0.0, -0.09 - 0.11, 0.075], "handle_axis_to_pan": [0, 1, 0], "rim_z": 0.092, "radius_m": 0.09}
    measured["stockpot"]["grasp"] = {"handle_centre_r": [0.150, 0.0, 0.138], "handle_axis": [0, 1, 0], "rim_z": 0.162, "radius_m": 0.12}
    measured["bean_bag"]["grasp"] = {"body_side": [0.050, 0.0, 0.090], "spout": [-0.050, 0.0, 0.185]}
    measured["dosing_cup"]["grasp"] = {"rim": [0.030, 0.0, 0.050], "rim_z": 0.060, "radius_m": 0.030}
    measured["glass"]["grasp"] = {"body_side": [0.038, 0.0, 0.060], "rim_z": 0.120, "radius_m": 0.038}
    measured["ice_bucket"]["grasp"] = {"handle_centre": [0.090, 0.0, 0.090], "handle_axis": [0, 0, 1], "rim_z": 0.130, "radius_m": 0.065}
    measured["scoop"]["grasp"] = {"handle_centre": [0.100, 0.0, 0.022], "handle_axis": [1, 0, 0], "bowl_radius_m": 0.025}
    measured["milk_carton"]["grasp"] = {"body_side": [0.035, 0.0, 0.095], "spout": [-0.036, 0.0, 0.212]}
    measured["water_pitcher"]["grasp"] = {"handle_centre": [0.090, 0.0, 0.120], "handle_axis": [0, 0, 1], "rim_z": 0.200, "radius_m": 0.065}
    measured["knock_box"]["grasp"] = {"rim": [0.080, 0.0, 0.095], "bar_z": 0.100}
    for k, g in NEW_GRASPS.items():                                     # plan 2 Task 4 (config/props.yaml carries the same points)
        measured[k]["grasp"] = g
    measured["fx_objects"] = sorted(FX)
    measured["fills"] = dict(FILL_HEIGHTS)
    Path(a.out_blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backup copies (quota, 2026-12-03)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.out_blend).resolve()))
    Path(a.measured).write_text(json.dumps(measured, indent=1))
    print("[build_props] " + ", ".join(f"{k}: {[round(h - l, 3) for l, h in zip(v['bbox_min'], v['bbox_max'])]}" for k, v in measured.items() if isinstance(v, dict) and "bbox_min" in v)
          + f"; {len(FX)} effect meshes")


main()
