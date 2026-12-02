import bpy, sys, json
argv = sys.argv[sys.argv.index("--") + 1:]
times = [float(x) for x in argv]
sc = bpy.context.scene; fps = sc.render.fps
rig = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]
out = []
for tt in times:
    f = int(round(tt * fps)); sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    b = rig.pose.bones["shoulder01.R"]; sh = rig.matrix_world @ b.tail
    wr = rig.matrix_world @ rig.pose.bones["hand.R"].head if "hand.R" in rig.pose.bones else None
    rootb = rig.pose.bones["root"] if "root" in rig.pose.bones else None
    spine = {n: round(rig.pose.bones[n].rotation_euler.x, 3) for n in ("spine05","spine04","spine03","spine02","spine01") if n in rig.pose.bones}
    out.append({"t": tt, "frame": f, "shoulder": [round(v, 4) for v in sh], "wrist": [round(v, 4) for v in wr] if wr else None,
                "root_loc": [round(v, 4) for v in rootb.location] if rootb else None, "spine_rx": spine})
print("PROBE " + json.dumps(out))
