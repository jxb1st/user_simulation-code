"""scan_reach.py <run_id> ...: per step and hand, the realized wrist error (proxies vs targets) and the shoulder distance at the authored lean."""
import json, sys
import numpy as np
sys.path.insert(0, "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation")
from device_video.motion import shoulder_estimate
root = "/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/"
for rid in sys.argv[1:]:
    d = root + rid + "/"
    z = np.load(d + "targets.npz"); px = np.load(d + "proxies.npz"); ev = json.load(open(d + "targets.json"))["events"]
    si = json.load(open(d + "scene.json")) if __import__("os").path.exists(d + "scene.json") else None
    if si is None:
        sc = json.load(open(d + "manifest.json")).get("scene_id", "kitchen_coffee_machine") if __import__("os").path.exists(d + "manifest.json") else "kitchen_coffee_machine"
        si = json.load(open(f"/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/{sc}/scene.json"))
    chk = json.load(open(d + "proxies_check.json")) if __import__("os").path.exists(d + "proxies_check.json") else {}
    t = z["t"]; arm = si["arm_length_R_m"]
    errs = {"R": np.linalg.norm(px["wrist_pos"] - z["hand_R_pos"], axis=1) * 1000, "L": np.linalg.norm(px["wrist_pos_L"] - z["hand_L_pos"], axis=1) * 1000}
    print(f"== {rid}: proxies ok={chk.get('ok')} R max {errs['R'].max():.1f} mm, L max {errs['L'].max():.1f} mm, {len(t)} samples")
    for e in ev:
        if e.get("type") != "step" or e.get("hand") not in ("left", "right"): continue
        side = "L" if e["hand"] == "left" else "R"
        m = (t >= e["t_start"]) & (t <= e["t_end"])
        if not m.any(): continue
        idx = np.where(m)[0]; werr = errs[side][idx].max()
        dist = max(np.linalg.norm(z[f"hand_{side}_pos"][i] - shoulder_estimate(si, z["root_offset"][i], z["spine_pitch"][i], side)) for i in idx[::10])
        if werr > 3 or dist > 0.88 * arm:
            print(f"   {e['id']:28s} {e['action']:10s} {side} wrist_err={werr:5.1f} mm  d={dist:.3f} ({dist/arm:.2f} arm) max_pitch={z['spine_pitch'][idx].max():.2f}")
