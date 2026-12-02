import bpy, sys, json
from mathutils import Vector
frames = [int(x) for x in sys.argv[sys.argv.index("--") + 1:]]
sc = bpy.context.scene
cam = bpy.data.objects["cam.detail"]
for f in frames:
    sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    c = cam.evaluated_get(dg).matrix_world
    pos = c.translation; fwd = -(c.to_3x3() @ Vector((0, 0, 1)))
    near = []
    for o in bpy.data.objects:
        if o.type != "MESH" or o.hide_render: continue
        oe = o.evaluated_get(dg); bb = [oe.matrix_world @ Vector(v) for v in oe.bound_box]
        cx = sum(bb, Vector()) / 8; r = max((v - cx).length for v in bb)
        d = (cx - pos).length
        if d - r < 0.12 and o.name != "cam.detail": near.append((o.name, round(d, 3), round(r, 3)))
    hands = {n: [round(v, 3) for v in bpy.data.objects[n].evaluated_get(dg).matrix_world.translation] for n in ("IK_hand.R", "IK_hand.L") if n in bpy.data.objects}
    print("CAM", json.dumps({"frame": f, "cam_pos": [round(v, 3) for v in pos], "cam_fwd": [round(v, 3) for v in fwd], "hands": hands, "near": sorted(near, key=lambda x: x[1])[:6]}))
