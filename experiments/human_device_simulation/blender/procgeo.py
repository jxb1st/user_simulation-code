"""Shared helpers for procedural device builders (bmesh primitives, booleans, pivots, materials, measuring).
Same conventions as build_printer.py: geometry centred on the object origin, pivots with `rest_basis`, local +Z = joint axis."""
import math

import bpy
from mathutils import Matrix, Vector


def principled(name, rgb, rough=0.45, metallic=0.0, coat=0.0, coat_rough=0.05, transmission=0.0, ior=1.45, alpha=1.0,
               emission=None, strength=3.0, specular=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = coat_rough
    b.inputs["Transmission Weight"].default_value = transmission
    b.inputs["IOR"].default_value = ior
    b.inputs["Alpha"].default_value = alpha
    if specular is not None:
        b.inputs["Specular IOR Level"].default_value = specular
    if emission:
        b.inputs["Emission Color"].default_value = (*emission, 1.0)
        b.inputs["Emission Strength"].default_value = strength
    if transmission > 0 or alpha < 1.0:
        m.surface_render_method = "DITHERED"
    return m


def image_node(m, path, non_color=False):
    img = bpy.data.images.load(path)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    img.pack()                                            # the blend carries the texture (scenes append the objects)
    tex = m.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Cubic"
    return tex


def label_material(name, image_path, base_rgb=(0.01, 0.01, 0.012), rough=0.22, coat=0.4):
    """Glossy plastic whose front shows a white-on-transparent label image (icon + text)."""
    m = principled(name, base_rgb, rough=rough, coat=coat)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = image_node(m, image_path)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*base_rgb, 1.0)
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tex.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    return m


def emissive_image_material(name, image_path, strength=4.0, base_rgb=(0.005, 0.006, 0.01)):
    """Dark glass with an emissive image (7-segment display)."""
    m = principled(name, base_rgb, rough=0.08, coat=0.5)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = image_node(m, image_path)
    nt.links.new(tex.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = strength
    return m


def alpha_mask_material(name, mask_path, rgb=(0.5, 0.5, 0.52), metallic=0.9, rough=0.4):
    """Perforated metal: the mask image (white = metal) drives Alpha."""
    m = principled(name, rgb, rough=rough, metallic=metallic, alpha=0.999)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = image_node(m, mask_path, non_color=True)
    nt.links.new(tex.outputs["Color"], b.inputs["Alpha"])
    m.surface_render_method = "DITHERED"
    return m


def set_parent_keep_world(obj, parent):
    bpy.context.view_layer.update()
    mw = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_world = mw
    bpy.context.view_layer.update()


def _new_mesh_object(name, bm_build, material, smooth_angle_deg=40):
    import bmesh
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bm_build(bm)
    bm.to_mesh(mesh)
    bm.free()
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    if material is not None:
        o.data.materials.append(material)
    for p in mesh.polygons:
        p.use_smooth = True
    if hasattr(mesh, "set_sharp_from_angle"):
        mesh.set_sharp_from_angle(angle=math.radians(smooth_angle_deg))
    return o


def _bevel(o, width, segments=3):
    if width:
        bmod = o.modifiers.new("bevel", "BEVEL")
        bmod.width = width
        bmod.segments = segments
        bmod.limit_method = "ANGLE"


def box(name, size, center, material, bevel=0.004, segments=3, parent=None, uv_tile=None):
    """Axis-aligned box. uv_tile = metres per texture tile: planar UVs from (x, z) for the ±Y faces, (y, z) for ±X, (x, y) for ±Z."""
    import bmesh

    def build(bm):
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        if uv_tile:
            uv = bm.loops.layers.uv.new("UVMap")
            bm.normal_update()
            for f in bm.faces:
                n = f.normal
                for l in f.loops:
                    c = l.vert.co
                    if abs(n.y) > 0.5:
                        l[uv].uv = (c.x / uv_tile, c.z / uv_tile)
                    elif abs(n.x) > 0.5:
                        l[uv].uv = (c.y / uv_tile, c.z / uv_tile)
                    else:
                        l[uv].uv = (c.x / uv_tile, c.y / uv_tile)

    o = _new_mesh_object(name, build, material)
    o.location = center
    _bevel(o, min(bevel, min(size) * 0.3) if bevel else 0, segments)
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def labelled_box(name, size, center, body_mat, label_mat, parent=None, bevel=0.0006, face="-Y"):
    """Box whose `face` (-Y by default) carries label_mat with the full image mapped onto it; other faces use body_mat."""
    import bmesh
    ax = {"-Y": (1, -1), "+Y": (1, 1), "+Z": (2, 1), "-Z": (2, -1), "+X": (0, 1), "-X": (0, -1)}[face]

    def build(bm):
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        uv = bm.loops.layers.uv.new("UVMap")
        bm.normal_update()
        for f in bm.faces:
            n = f.normal
            front = n[ax[0]] * ax[1] > 0.5
            f.material_index = 1 if front else 0
            for l in f.loops:
                c = l.vert.co
                if front:
                    if ax[0] == 1:
                        l[uv].uv = (c.x / size[0] + 0.5 if ax[1] < 0 else 0.5 - c.x / size[0], c.z / size[2] + 0.5)
                    elif ax[0] == 2:
                        l[uv].uv = (c.x / size[0] + 0.5, c.y / size[1] + 0.5)
                    else:
                        l[uv].uv = (c.y / size[1] + 0.5, c.z / size[2] + 0.5)
                else:
                    l[uv].uv = (0.0, 0.0)

    o = _new_mesh_object(name, build, body_mat)
    o.data.materials.append(label_mat)
    o.location = center
    _bevel(o, bevel, 2)
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def cylinder(name, radius, depth, center, material, axis="Z", parent=None, vertices=48, bevel=0.0, label_mat=None):
    """Cylinder along `axis`. With label_mat the end cap facing -axis... for axis Y the -Y cap carries the label (UV from x, z)."""
    import bmesh

    def build(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=vertices, radius1=radius, radius2=radius, depth=depth)
        if axis == "Y":
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts)
        elif axis == "X":
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"), verts=bm.verts)
        if label_mat is not None:
            uv = bm.loops.layers.uv.new("UVMap")
            bm.normal_update()
            for f in bm.faces:
                n = f.normal
                front = (n.y < -0.5) if axis == "Y" else (n.z > 0.5)
                f.material_index = 1 if front else 0
                for l in f.loops:
                    c = l.vert.co
                    l[uv].uv = (c.x / (2 * radius) + 0.5, (c.z if axis == "Y" else c.y) / (2 * radius) + 0.5) if front else (0.0, 0.0)

    o = _new_mesh_object(name, build, material)
    if label_mat is not None:
        o.data.materials.append(label_mat)
    o.location = center
    _bevel(o, bevel, 2)
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def annulus(name, r_outer, r_inner, depth, center, material, axis="Z", parent=None, vertices=64):
    import bmesh

    def build(bm):
        outer = bmesh.ops.create_circle(bm, cap_ends=False, segments=vertices, radius=r_outer)["verts"]
        inner = bmesh.ops.create_circle(bm, cap_ends=False, segments=vertices, radius=r_inner)["verts"]
        bmesh.ops.bridge_loops(bm, edges=[e for e in bm.edges])
        res = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
        verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=(0, 0, depth), verts=verts)
        bmesh.ops.translate(bm, vec=(0, 0, -depth / 2), verts=bm.verts)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        if axis == "Y":
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"), verts=bm.verts)

    o = _new_mesh_object(name, build, material)
    o.location = center
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def _apply_boolean(target, cutter):
    mod = target.modifiers.new("cut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    mod.solver = "EXACT"
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def cut_box(target, size, center, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=center, rotation=rotation)
    cutter = bpy.context.active_object
    cutter.scale = size
    bpy.ops.object.transform_apply(scale=True)
    _apply_boolean(target, cutter)


def cut_cylinder(target, radius, depth, center, axis="Z", vertices=48):
    rot = {"Z": (0, 0, 0), "Y": (math.radians(90), 0, 0), "X": (0, math.radians(90), 0)}[axis]
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, location=center, rotation=rot, vertices=vertices)
    _apply_boolean(target, bpy.context.active_object)


def new_empty(name, matrix, parent=None, size=0.05, display="PLAIN_AXES"):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = display
    e.empty_display_size = size
    bpy.context.scene.collection.objects.link(e)
    e.matrix_world = matrix
    if parent is not None:
        set_parent_keep_world(e, parent)
    return e


def pivot_matrix(pivot, axis):
    z = Vector(axis).normalized()
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(z)
    return Matrix.Translation(Vector(pivot)) @ rot.to_matrix().to_4x4()


def make_pivot(name, center, axis_world, joint_name, joint_type, joint_range, parent):
    piv = new_empty(name, pivot_matrix(center, axis_world), parent=parent, size=0.04, display="ARROWS")
    piv["joint_name"], piv["joint_type"] = joint_name, joint_type
    piv["joint_range"] = list(joint_range)
    piv["joint_axis_world"] = list(axis_world)
    piv["rest_basis"] = [v for row in piv.matrix_basis for v in row]
    return piv


def world_bbox(obj):
    bpy.context.view_layer.update()
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def face_bbox(obj, normal_axis="-Y"):
    """The key body's bounding box (MuJoCo needs its thickness), the outward normal of the touched face and that face's centre."""
    lo, hi = world_bbox(obj)
    i = {"X": 0, "Y": 1, "Z": 2}[normal_axis[1]]
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    centre[i] = lo[i] if normal_axis[0] == "-" else hi[i]
    return {"min": list(lo), "max": list(hi), "face_center": centre,
            "normal": [(-1.0 if normal_axis[0] == "-" else 1.0) if k == i else 0.0 for k in range(3)]}


def quad(name, width, height, center, material, yaw_rad=0.0, parent=None):
    """A vertical quad (local XZ plane, normal ±Y) `width` × `height`, its bottom centre at world `center`, turned `yaw_rad` about Z;
    its Generated texture coordinates run 0 → 1 up its height (coffee_sim_realism Task 2: the steam wisps)."""
    import bmesh

    def build(bm):
        v = [bm.verts.new((x, 0.0, z)) for x, z in ((-width / 2, 0.0), (width / 2, 0.0), (width / 2, height), (-width / 2, height))]
        bm.faces.new(v)

    o = _new_mesh_object(name, build, material, smooth_angle_deg=0)
    o.location = center
    o.rotation_euler = (0.0, 0.0, yaw_rad)
    if parent is not None:
        set_parent_keep_world(o, parent)
    return o


def steam_material(name, rise_per_frame=0.012, scale=5.0, opacity=0.7):
    """Wisps of steam (coffee_sim_realism Task 2): white, roughness 1, alpha = noise (scrolled upward by a driver on `frame`) × a hump
    over the quad's height (nothing at the foot and the top edge), capped at `opacity`; no shadow. A transparent plane: no volume,
    no render cost to speak of."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    b.inputs["Roughness"].default_value = 1.0
    b.inputs["Specular IOR Level"].default_value = 0.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 3.0
    nz.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.40
    ramp.color_ramp.elements[1].position = 0.62
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    fade = nt.nodes.new("ShaderNodeValToRGB")
    fade.color_ramp.elements[0].position, fade.color_ramp.elements[0].color = 0.0, (0.0, 0.0, 0.0, 1.0)
    fade.color_ramp.elements[1].position, fade.color_ramp.elements[1].color = 1.0, (0.0, 0.0, 0.0, 1.0)
    for pos in (0.12, 0.55):
        e = fade.color_ramp.elements.new(pos)
        e.color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(sep.outputs["Z"], fade.inputs["Fac"])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    nt.links.new(fade.outputs["Color"], mul.inputs[1])
    cap = nt.nodes.new("ShaderNodeMath")
    cap.operation = "MULTIPLY"
    cap.inputs[1].default_value = opacity
    nt.links.new(mul.outputs["Value"], cap.inputs[0])
    nt.links.new(cap.outputs["Value"], b.inputs["Alpha"])
    m.surface_render_method = "DITHERED"
    if hasattr(m, "use_transparent_shadow"):
        m.use_transparent_shadow = True
    fc = mp.inputs["Location"].driver_add("default_value", 2)                # the noise rises with the frame
    fc.driver.expression = f"-frame * {rise_per_frame}"
    return m
