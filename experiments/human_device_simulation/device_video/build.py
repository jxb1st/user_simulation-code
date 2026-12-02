"""`build`: resolve a scene config to JSON and assemble the production scene in Blender (subprocess, logged)."""
import json
import os
from pathlib import Path

from device_video import scene as scene_mod
from device_video.paths import EXPERIMENT_DIR, blender_env, load_project_config, outputs_dir, reports_dir
from device_video.subproc import run_logged


def blender_cmd(cfg, script, script_args):
    return [cfg["tools"]["blender"], "--background", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(EXPERIMENT_DIR / "blender" / script), "--", *script_args]


def build_main(scene_name, out_dir=None, still=False):
    cfg = load_project_config()
    sc, dev = scene_mod.load(scene_name)
    out = Path(out_dir) if out_dir else outputs_dir(cfg) / "scenes" / sc["scene_id"]
    out.mkdir(parents=True, exist_ok=True)
    resolved = out / "scene_resolved.json"
    resolved.write_text(json.dumps(scene_mod.resolve_for_blender(sc, dev), indent=1))
    blend = out / f"{sc['scene_id']}.blend"
    scene_json = out / "scene.json"
    args = ["--resolved", str(resolved), "--out-blend", str(blend), "--scene-json", str(scene_json)]
    if still:
        args += ["--still", str(out / "stills")]
    env = {**os.environ, **blender_env(cfg)}
    log = reports_dir(cfg) / "commands.jsonl"
    proc = run_logged(blender_cmd(cfg, "assemble_scene.py", args), log, cwd=EXPERIMENT_DIR, env=env, check=False,
                      capture=True)
    (out / "assemble.log").write_text((proc.stdout or "") + (proc.stderr or ""))
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout or "").splitlines()[-15:])
        print(f"build failed (exit {proc.returncode}); log: {out / 'assemble.log'}\n{tail}")
        return proc.returncode
    info = json.loads(scene_json.read_text())
    print(f"build: {blend} ; cameras {info['cameras']} ; hand_R rest {[round(v, 3) for v in info['hand_target_R_world_rest']]}")
    return 0
