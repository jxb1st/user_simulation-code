"""cam_variant.py <run_id> <offR x,y,z> <lookR x,y,z> <frame> ...: copy chk_<run>/run to chk_<run>/cam, move the right-hand detail
camera empties to the given offsets, render those frames with the detail camera (CPU)."""
import json, os, shutil, subprocess, sys
from pathlib import Path
EXP = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation")
S = Path(os.environ.get("HD_CHECK_DIR", "/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/checks")); BLENDER = "/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender"
PY = "/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python"
run_id, off, look = sys.argv[1], sys.argv[2], sys.argv[3]; frames = sys.argv[4:]
src = S / f"chk_{run_id}" / "run"; dst = S / f"chk_{run_id}" / "cam"; dst.mkdir(exist_ok=True)
for f in ("scene.json", "manifest.json", "render_profile_preview.json"):
    p = src / f if (src / f).exists() else src.parent / f
    shutil.copy(p, dst / f)
subprocess.check_call([BLENDER, "--background", "--disable-autoexec", str(src / "scene.blend"), "--python-expr",
    f"import bpy; bpy.data.objects['cam.detail.pos.R'].location = ({off}); bpy.data.objects['cam.detail.look.R'].location = ({look}); "
    f"bpy.ops.wm.save_as_mainfile(filepath={str(dst / 'scene.blend')!r}, copy=True)"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
env_lines = subprocess.check_output([PY, "-m", "device_video", "env"], cwd=EXP, env={**os.environ, "PYTHONPATH": str(EXP)}).decode()
env = dict(os.environ)
for l in env_lines.splitlines():
    if l.startswith("export "):
        k, v = l[7:].split("=", 1); env[k] = v.strip("'\"")
prof = dst / "render_profile_preview.json"
from concurrent.futures import ThreadPoolExecutor
def render(frame):
    cmd = [BLENDER, "--background", "--disable-autoexec", "--python-exit-code", "1", "--python", str(EXP / "blender" / "render_run.py"), "--",
           "--run-dir", str(dst), "--view", "detail", "--profile-json", str(prof), "--device", "CPU", "--frame-start", frame, "--frame-end", frame, "--allow-software-gl"]
    with open(dst / f"chk_detail_{frame}.log", "w") as f:
        code = subprocess.call(cmd, cwd=EXP, env=env, stdout=f, stderr=subprocess.STDOUT)
    return f"frame {frame} exit {code} -> {dst / 'frames' / 'preview' / 'detail' / f'frame_{int(frame):06d}.png'}"
with ThreadPoolExecutor(3) as ex:
    for line in ex.map(render, frames): print(line, flush=True)
