"""pose_explorer.py --run-dir <dir with scene.blend/scene.json/targets.json> --frame F --subject <substr> --subject-pos x y z
                    --offsets "x,y,z;x,y,z;…" [--look-offset x y z] [--out <dir>]
Measures candidate effect close-up poses for one subject at one frame: for every offset the probe renders the subject
with and without the body from camera = subject_pos + offset looking at subject_pos + look_offset, and prints
`offset → unoccluded_px ratio` (plus bbox). CPU Blender renders: run inside a job, a few seconds per candidate.
The avoid box of the scene yaml is NOT applied: give offsets whose camera is outside the person's box."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
from device_video.visibility import report  # noqa: E402

BLENDER = "/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--frame", type=int, required=True)
    ap.add_argument("--subject", action="append", required=True)
    ap.add_argument("--subject-pos", type=float, nargs=3, required=True)
    ap.add_argument("--offsets", required=True)
    ap.add_argument("--look-offset", type=float, nargs=3, default=[0.0, 0.0, 0.03])
    ap.add_argument("--view", default="detail")
    ap.add_argument("--out")
    a = ap.parse_args()
    out = Path(a.out) if a.out else Path(a.run_dir) / "pose_explorer"
    out.mkdir(parents=True, exist_ok=True)
    sp = a.subject_pos
    look = [sp[i] + a.look_offset[i] for i in range(3)]
    rows = []
    for k, off in enumerate(o for o in a.offsets.split(";") if o.strip()):
        off = [float(v) for v in off.split(",")]
        pos = [sp[i] + off[i] for i in range(3)]
        prefix = out / f"cand{k}"
        cmd = [BLENDER, "--background", "--disable-autoexec", "--python-exit-code", "1", "--python", str(EXP / "blender" / "visibility_probe.py"), "--",
               "--run-dir", a.run_dir, "--frame", str(a.frame), "--view", a.view, "--out", str(prefix),
               "--cam-pos", *map(str, pos), "--cam-look", *map(str, look)]
        for s in a.subject:
            cmd += ["--subject", s]
        res = subprocess.run(cmd, capture_output=True, text=True)
        (out / f"cand{k}.log").write_text(res.stdout + res.stderr)
        if res.returncode != 0:
            print(f"cand{k} offset={off}: probe failed (see {out}/cand{k}.log)", flush=True)
            continue
        r = report(str(prefix) + "_with.png", str(prefix) + "_without.png")
        r.update({"offset": off, "cam_pos": pos})
        rows.append(r)
        print(f"cand{k} offset={off} → unoccluded_px={r['unoccluded_px']} visible_px={r['visible_px']} ratio={r['ratio']:.2f} bbox={r['bbox']}", flush=True)
    (out / "rows.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
