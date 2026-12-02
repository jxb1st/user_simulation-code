"""Render single CPU frames of a baked run to check new hand-object interactions before the GPU render.
Usage: python check_frames.py <run_id> [--visibility <fx object substring>] [--lens-mm <mm>] <step_id_substring>:<view>:<frac> [...]   (frac = position inside the step, 0-1)
--lens-mm overrides the view camera's lens (pose exploration; set HD_CHECK_DIR per lens, frames of one run share a folder).
With --visibility, every frame is also probed by blender/visibility_probe.py (the subject green, with / without the body; several
substrings joined by '+' make one subject, e.g. a fill and the cap riding on it) and the
ratio is printed and appended to chk_<run>/visibility.json.
Copies scene.blend/scene.json/manifest.json into $HD_CHECK_DIR (default outputs/human_device_simulation/checks; chk_<run>/run), renders each frame with blender/render_run.py --device CPU
(3 in parallel), prints the PNG paths."""
import json, os, shutil, subprocess, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

EXP = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation")
RUNS = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs")
S = Path(os.environ.get("HD_CHECK_DIR", "/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/checks"))
BLENDER = "/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender"
PY = "/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python"
argv = sys.argv[1:]
VIS = LENS = None
if "--visibility" in argv:
    i = argv.index("--visibility"); VIS = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
if "--lens-mm" in argv:
    i = argv.index("--lens-mm"); LENS = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
run_id = argv[0]
src = RUNS / run_id
meta = json.loads((src / "targets.json").read_text())
man = json.loads((src / "manifest.json").read_text())
fps = man["timing"]["fps"]
events = [e for e in meta["events"] if e.get("type") == "step"]
chk = S / f"chk_{run_id}" / "run"
chk.mkdir(parents=True, exist_ok=True)
for f in ("scene.json", "manifest.json"):
    if not (chk / f).exists() or (src / f).stat().st_mtime > (chk / f).stat().st_mtime:
        shutil.copy2(src / f, chk / f)
# the baked scene references the human's textures by paths relative to the run dir: save a copy with absolute paths, or the human renders pink
if not (chk / "scene.blend").exists() or (src / "scene.blend").stat().st_mtime > (chk / "scene.blend").stat().st_mtime:
    subprocess.check_call([BLENDER, "--background", "--disable-autoexec", str(src / "scene.blend"), "--python-expr",
                           f"import bpy; bpy.ops.file.make_paths_absolute(); bpy.ops.wm.save_as_mainfile(filepath={str(chk / 'scene.blend')!r}, copy=True)"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
prof = chk / "render_profile_preview.json"
prof.write_text(subprocess.check_output([PY, "-c", "from device_video.render import load_profile; import json; print(json.dumps(load_profile('preview')))"], cwd=EXP, env={**__import__("os").environ, "PYTHONPATH": str(EXP)}).decode())
jobs = []
for f in ("targets.json",):
    if (src / f).exists() and (not (chk / f).exists() or (src / f).stat().st_mtime > (chk / f).stat().st_mtime):
        shutil.copy2(src / f, chk / f)
for spec in argv[1:]:
    sub, view, frac = spec.split(":")
    ev = next((e for e in events if sub in e["id"]), None)
    if ev is None:
        sys.exit(f"no step containing {sub!r}; have {[e['id'] for e in events]}")
    t = ev["t_start"] + float(frac) * (ev["t_end"] - ev["t_start"])
    jobs.append((ev["id"], view, int(round(t * fps))))
env_lines = subprocess.check_output([PY, "-m", "device_video", "env"], cwd=EXP, env={**__import__("os").environ, "PYTHONPATH": str(EXP)}).decode()
env = dict(__import__("os").environ)
for l in env_lines.splitlines():
    if l.startswith("export "):
        k, v = l[7:].split("=", 1); env[k] = v.strip("'\"")

def render(job):
    sid, view, frame = job
    log = chk / f"chk_{view}_{frame}.log"
    png = chk / "frames" / "preview" / view / f"frame_{frame:06d}.png"
    if png.exists() and png.stat().st_mtime > (chk / "scene.blend").stat().st_mtime:
        code = 0                                                                     # rendered already from this bake: keep it
    else:
        cmd = [BLENDER, "--background", "--disable-autoexec", "--python-exit-code", "1", "--python", str(EXP / "blender" / "render_run.py"), "--",
               "--run-dir", str(chk), "--view", view, "--profile-json", str(prof), "--device", "CPU", "--frame-start", str(frame), "--frame-end", str(frame), "--allow-software-gl"] + (["--lens-mm", LENS] if LENS else [])
        with open(log, "w") as f:
            code = subprocess.call(cmd, cwd=EXP, env=env, stdout=f, stderr=subprocess.STDOUT)
    line = f"{sid} {view} frame {frame} exit {code} -> {png if png.exists() else 'MISSING (see ' + str(log) + ')'}"
    if VIS:
        out = chk / "visibility" / f"{view}_{frame}_{VIS}"
        vlog = chk / f"vis_{view}_{frame}.log"
        vcmd = [BLENDER, "--background", "--disable-autoexec", "--python-exit-code", "1", "--python", str(EXP / "blender" / "visibility_probe.py"), "--",
                "--run-dir", str(chk), "--frame", str(frame), "--view", view, "--out", str(out)]
        for subj in VIS.split("+"):                                                  # "fx_jug_fill+fx_jug_foam": a fill and the cap riding on it
            vcmd += ["--subject", subj]
        with open(vlog, "w") as f:
            vcode = subprocess.call(vcmd, cwd=EXP, env=env, stdout=f, stderr=subprocess.STDOUT)
        rep = Path(str(out) + ".meta.json")
        if vcode == 0 and rep.exists():
            sys.path.insert(0, str(EXP))
            from device_video.visibility import report as _report
            r = json.loads(rep.read_text())
            r.update(_report(r["with"], r["without"]))
            Path(str(out) + ".json").write_text(json.dumps(r, indent=1))
            line += f"; visibility={r['ratio']:.2f} ({r['visible_px']}/{r['unoccluded_px']} px{', ' + r['reason'] if r.get('reason') else ''})"
            rows_path = chk / "visibility.json"
            rows = json.loads(rows_path.read_text()) if rows_path.exists() else []
            rows.append({"run": run_id, "step": sid, "view": view, "frame": frame, "subject": VIS, **{k: r[k] for k in ("ratio", "visible_px", "unoccluded_px", "bbox", "reason")}})
            rows_path.write_text(json.dumps(rows, indent=1))
        else:
            line += f"; visibility FAILED (see {vlog})"
    return line

with ThreadPoolExecutor(3) as ex:
    for line in ex.map(render, jobs):
        print(line, flush=True)
