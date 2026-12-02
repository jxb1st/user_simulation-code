# M0 Toolchain Preflight Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce, on the real Tillicum machines, a decodable rendered motion preview, a real MuJoCo state trace, a measured render-cost estimate, and the `device_video` CLI skeleton that every later stage builds on (spec Stage A, Gate A).

**Architecture:** A small Python package `device_video` (argparse CLI, run from the experiment directory) orchestrates subprocesses: Blender in `--background` mode runs scripts under `blender/`, MuJoCo steps in-process, FFmpeg/ffprobe encode and inspect. Every subprocess call is logged (command, exit code, elapsed) to `outputs/human_device_simulation/reports/commands.jsonl`. GPU work runs through one SLURM script; CPU work runs on the login node.

**Tech Stack:** Python 3.11 (conda env), mujoco 3.5.0, numpy, pyyaml, pillow, pytest; Blender 4.5.14 LTS (portable); FFmpeg 4.4 with libx264; SLURM (`embodied3d` / `gpu-h200`).

**Spec:** `experiments/human_device_simulation/human-device-simulation.md`, Sections 3, 4, 5, 6, 15 (and `claude_tasks/human_device_simulation/plans/2026-10-05-roadmap.md` for the directory mapping).

## Global Constraints

- Default stack is "Python + Blender + MuJoCo + FFmpeg + plain HTML/CSS/JavaScript"; no LLM API, RL, chatbot, database, web backend, ROS, or second simulator.
- "Run Blender scripts in Blender's Python environment and orchestration/physics in the project virtual environment. Exchange files between the processes."
- "Record actual values, not guesses based on the machine name." Missing metrics stay `null`/`not_run`, never zero or pass.
- "Prefer CPU simulation and a verified Blender rendering backend. GPU rendering is an optimization, not a prerequisite for the first frame. Detect EGL/display issues explicitly."
- "The preflight report must estimate storage and rendering cost from a short measured sample." Frame ranges must be resumable.
- Blender invocation pattern: `blender --background --disable-autoexec --python-exit-code 1 --python <script> -- <args>`.
- FFmpeg output: `-c:v libx264 -crf 18 -pix_fmt yuv420p -movflags +faststart`, constant 30 fps, frame files `frame_%06d.png` numbered to match the frame map.
- Units: meters, seconds, radians, right-handed, +Z up; quaternions `[w, x, y, z]`.
- CLAUDE.md: `python -m pip`; conda env under `/gpfs/projects/embodied3d/jianxu/conda/envs/`; large downloads under `/gpfs/scrubbed/jxb1st/`; SLURM scripts in `submit_jobs/`, logs in `slurm_logs/`; fail loudly, no silent fallbacks; no job submission without the user's go-ahead (given for this task: "帮我实现它").
- `STATUS.md` records only work that actually ran; a failed run stays failed.

## Review Focus

1. A frame directory with a gap (`frame_000000.png`, `frame_000002.png`) must make encoding fail with a message naming the gap, not produce a shorter video. → Task 6 test `test_encode_rejects_frame_gap`.
2. `ffprobe` JSON missing `nb_read_frames` or `duration` (a stream it could not count) must raise a `KeyError`-derived error, not report 0 frames. → Task 6 test `test_probe_requires_frame_count`.
3. `doctor` on the login node (no driver) must record `gpus: []` and `nvidia_smi: "not available"` and still exit 0; the compute-node run must list the H200. → Task 3 test `test_parse_nvidia_smi_empty`.
4. A site reference with a query string or fragment (`media/a.mp4?v=3`, `#methods`) must be resolved to the file path or skipped, never reported missing. → Task 7 test `test_references_strip_query_and_fragment`.
5. A renamed MuJoCo body or joint must raise a clear error from the physics preflight instead of indexing with `-1`. → Task 5 test `test_missing_name_raises`.

---

### Task 1: Experiment scaffold, config, CLI skeleton

**Files:**
- Create: `experiments/human_device_simulation/README.md`
- Create: `experiments/human_device_simulation/STATUS.md`
- Create: `experiments/human_device_simulation/requirements.txt`
- Create: `experiments/human_device_simulation/config/project.yaml`
- Create: `experiments/human_device_simulation/device_video/__init__.py`
- Create: `experiments/human_device_simulation/device_video/__main__.py`
- Create: `experiments/human_device_simulation/device_video/paths.py`
- Create: `experiments/human_device_simulation/device_video/cli.py`
- Create: `experiments/human_device_simulation/device_video/subproc.py`
- Create: `experiments/human_device_simulation/tests/__init__.py`
- Create: `experiments/human_device_simulation/tests/test_cli.py`
- Create: `claude_tasks/human_device_simulation/paperlog.md`, `readmelog.md`, `resultlog.md`

**Interfaces:**
- Produces: `paths.EXPERIMENT_DIR: Path`, `paths.REPO_ROOT: Path`, `paths.load_project_config() -> dict`, `paths.resolve(path_str: str) -> Path` (relative paths resolve against `EXPERIMENT_DIR`), `paths.outputs_dir(cfg) -> Path`, `paths.reports_dir(cfg) -> Path`.
- Produces: `subproc.run_logged(cmd: list[str], log_path: Path, cwd=None, env=None, check=True, timeout=None) -> subprocess.CompletedProcess` which appends `{"cmd", "cwd", "returncode", "elapsed_s", "started"}` to `log_path` (JSONL).
- Produces: `cli.main(argv=None) -> int`; subcommand `doctor --out PATH`; `preflight physics --out-dir DIR`; `preflight video --frames-dir DIR --out MP4 [--fps 30]`; `preflight report --preflight-dir DIR --out PATH`; `site check --site-dir DIR`; unimplemented subcommands (`assets`, `build`, `run`, `render`, `validate`, `package`, `serve`, `all`, `site build`) print `"<name>: not implemented yet (scheduled for <milestone>)"` to stderr and return 2.

- [ ] **Step 1: Write the failing CLI test**

```python
# tests/test_cli.py
import subprocess, sys
from pathlib import Path

EXP = Path(__file__).resolve().parent.parent

def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "device_video", *args], cwd=EXP,
                          capture_output=True, text=True)

def test_help_exits_zero():
    r = run_cli("--help")
    assert r.returncode == 0
    assert "doctor" in r.stdout and "preflight" in r.stdout

def test_unimplemented_command_exits_two_with_message():
    r = run_cli("render")
    assert r.returncode == 2
    assert "not implemented yet" in r.stderr and "render" in r.stderr

def test_project_config_loads():
    from device_video import paths
    cfg = paths.load_project_config()
    assert cfg["project"] == "human_device_simulation"
    assert cfg["quaternion_order"] == "wxyz"
    assert cfg["rates"] == {"physics_hz": 600, "control_hz": 100, "video_fps": 30}
    assert paths.outputs_dir(cfg).name == "human_device_simulation"
    assert paths.outputs_dir(cfg).parent.name == "outputs"
```

- [ ] **Step 2: Run the test to verify it fails**

Run (from the experiment dir, base python is fine for this task): `python3 -m pytest tests/test_cli.py -v`
Expected: FAIL (`No module named device_video`).

- [ ] **Step 3: Write the config**

```yaml
# config/project.yaml
project: human_device_simulation
spec: human-device-simulation.md
units: {length: m, time: s, angle: rad}
world_frame:
  handedness: right
  up: "+Z"
  device_front: "-Y"      # device fronts face -Y; the human stands at negative Y looking toward +Y
  human_right: "+X"
quaternion_order: wxyz
rates: {physics_hz: 600, control_hz: 100, video_fps: 30}
paths:
  outputs: ../../outputs/human_device_simulation
  results: ../../results/human_device_simulation
  assets_raw: /gpfs/scrubbed/jxb1st/human_device/assets/raw
  assets_processed: /gpfs/scrubbed/jxb1st/human_device/assets/processed
  tools: /gpfs/scrubbed/jxb1st/human_device/tools
tools:
  blender: /gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
  blender_version: "4.5.14"
  ffmpeg: /gpfs/projects/embodied3d/jianxu/conda/bin/ffmpeg
  ffprobe: /gpfs/projects/embodied3d/jianxu/conda/bin/ffprobe
  python: /gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
slurm:
  account: embodied3d
  partition: gpu-h200
  qos_short: debug
  qos_long: normal
```

- [ ] **Step 4: Write `paths.py`, `subproc.py`, `cli.py`, `__main__.py`**

```python
# device_video/__init__.py
"""Human–device simulation video pipeline (spec: human-device-simulation.md)."""
__version__ = "0.1.0"
```

```python
# device_video/__main__.py
from device_video.cli import main
raise SystemExit(main())
```

```python
# device_video/paths.py
from pathlib import Path
import yaml

EXPERIMENT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = EXPERIMENT_DIR.parent.parent
CONFIG_DIR = EXPERIMENT_DIR / "config"


def load_project_config() -> dict:
    with open(CONFIG_DIR / "project.yaml") as f:
        return yaml.safe_load(f)


def resolve(path_str: str) -> Path:
    p = Path(path_str)
    return p.resolve() if p.is_absolute() else (EXPERIMENT_DIR / p).resolve()


def outputs_dir(cfg: dict) -> Path:
    return resolve(cfg["paths"]["outputs"])


def reports_dir(cfg: dict) -> Path:
    return outputs_dir(cfg) / "reports"
```

```python
# device_video/subproc.py
import json, subprocess, time
from datetime import datetime, timezone
from pathlib import Path


def run_logged(cmd, log_path, cwd=None, env=None, check=True, timeout=None, capture=False):
    """Run a subprocess and append one JSON line (cmd, cwd, exit code, elapsed) to log_path."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.monotonic()
    proc = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, timeout=timeout,
                          capture_output=capture, text=True)
    rec = {"started": started, "cmd": [str(c) for c in cmd], "cwd": str(cwd) if cwd else None,
           "returncode": proc.returncode, "elapsed_s": round(time.monotonic() - t0, 3)}
    with open(log_path, "a") as f:
        f.write(json.dumps(rec) + "\n")
    if check and proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    return proc
```

```python
# device_video/cli.py
import argparse, sys

NOT_YET = {"assets": "M1", "build": "M2", "run": "M2", "render": "M2", "validate": "M3",
           "package": "M6", "serve": "M6", "all": "M3"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="device_video",
                                description="Human–device simulation video pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="inspect the execution environment and write a JSON report")
    d.add_argument("--out", required=True)

    pf = sub.add_parser("preflight", help="Stage A toolchain tests")
    pfs = pf.add_subparsers(dest="stage", required=True)
    pp = pfs.add_parser("physics"); pp.add_argument("--out-dir", required=True)
    pv = pfs.add_parser("video")
    pv.add_argument("--frames-dir", required=True); pv.add_argument("--out", required=True)
    pv.add_argument("--fps", type=int, default=30)
    pr = pfs.add_parser("report")
    pr.add_argument("--preflight-dir", required=True); pr.add_argument("--out", required=True)

    s = sub.add_parser("site", help="static gallery build/check")
    ss = s.add_subparsers(dest="action", required=True)
    sc = ss.add_parser("check"); sc.add_argument("--site-dir", required=True)
    ss.add_parser("build")

    for name in NOT_YET:
        sub.add_parser(name, help=f"not implemented yet (scheduled for {NOT_YET[name]})")
    return p


def main(argv=None) -> int:
    args, _unknown = build_parser().parse_known_args(argv)
    if args.command in NOT_YET:
        print(f"{args.command}: not implemented yet (scheduled for {NOT_YET[args.command]})",
              file=sys.stderr)
        return 2
    if args.command == "site" and args.action == "build":
        print("site build: not implemented yet (scheduled for M6)", file=sys.stderr)
        return 2
    if args.command == "doctor":
        from device_video.doctor import main as doctor_main
        return doctor_main(args.out)
    if args.command == "preflight":
        from device_video import preflight
        if args.stage == "physics":
            return preflight.physics_main(args.out_dir)
        if args.stage == "video":
            return preflight.video_main(args.frames_dir, args.out, args.fps)
        if args.stage == "report":
            return preflight.report_main(args.preflight_dir, args.out)
    if args.command == "site" and args.action == "check":
        from device_video.site import check_main
        return check_main(args.site_dir)
    raise AssertionError(f"unhandled command {args!r}")
```

- [ ] **Step 5: Run the CLI tests**

Run: `python3 -m pytest tests/test_cli.py -v`
Expected: 3 PASS (base python has yaml? If `ModuleNotFoundError: yaml`, install the env from Task 2 first and run with `$PY`).

- [ ] **Step 6: Write README.md, STATUS.md, requirements.txt, task logs**

`README.md` (top, per CLAUDE.md): **What:** 3D content pipeline rendering a clothed, articulated human operating a microwave and a desktop printer (external, first-person, detail views; MuJoCo contact for selected device parts; static HTML gallery). **When:** started 2026-10-05. **Status:** in progress (M0). Then the folder listing and the run commands from this plan.

`STATUS.md` sections: `## Completed`, `## Commands actually run`, `## Current output paths`, `## Outstanding defects / blockers`, `## Next actions`, `## Review status` (`owner_review: pending`). Start with every section populated with "nothing yet" and the M0 plan path.

`requirements.txt`:
```text
mujoco==3.5.0
numpy
scipy
pyyaml
pillow
pytest
```

Task logs: `paperlog.md` (problem definition and the hybrid-mechanism design from the spec, dated 2026-10-05), `readmelog.md` (directory mapping, env/tool paths, commands), `resultlog.md` (empty dated header, "no results yet").

---

### Task 2: Environment and Blender installation scripts

**Files:**
- Create: `experiments/human_device_simulation/setup/install_env.sh`
- Create: `experiments/human_device_simulation/setup/install_blender.sh`
- Create: `experiments/human_device_simulation/requirements.lock.txt` (generated)

**Interfaces:**
- Produces: python at `/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`; Blender at `/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender`.

- [ ] **Step 1: Write `install_env.sh`**

```bash
#!/bin/bash
# Creates the project Python environment (CLAUDE.md: envs under the project conda path, python -m pip).
set -euo pipefail
ENV=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device
export CONDA_PKGS_DIRS=/gpfs/scrubbed/jxb1st/conda_pkgs
HERE=$(cd "$(dirname "$0")/.." && pwd)
if [ ! -x "$ENV/bin/python" ]; then
  conda create -y -p "$ENV" python=3.11
fi
"$ENV/bin/python" -m pip install --upgrade pip
"$ENV/bin/python" -m pip install -r "$HERE/requirements.txt"
"$ENV/bin/python" -m pip freeze > "$HERE/requirements.lock.txt"
"$ENV/bin/python" -c "import mujoco, numpy, yaml, PIL, scipy; print('mujoco', mujoco.__version__, 'numpy', numpy.__version__)"
```

- [ ] **Step 2: Write `install_blender.sh`**

```bash
#!/bin/bash
# Downloads and verifies the pinned portable Blender build into scrubbed storage (rerunnable).
set -euo pipefail
VER=4.5.14
MAJOR=4.5
TOOLS=/gpfs/scrubbed/jxb1st/human_device/tools
TARBALL=blender-$VER-linux-x64.tar.xz
BASE=https://download.blender.org/release/Blender$MAJOR
mkdir -p "$TOOLS" && cd "$TOOLS"
if [ ! -x "blender-$VER-linux-x64/blender" ]; then
  [ -f "$TARBALL" ] || curl -L --fail -o "$TARBALL" "$BASE/$TARBALL"
  curl -L --fail -o "blender-$VER.sha256" "$BASE/blender-$VER.sha256"
  grep "$TARBALL" "blender-$VER.sha256" | sha256sum -c -
  tar xf "$TARBALL"
fi
"./blender-$VER-linux-x64/blender" --version | head -1
```

- [ ] **Step 3: Run both scripts and record the versions**

Run: `bash setup/install_env.sh` then `bash setup/install_blender.sh`.
Expected: `mujoco 3.5.0 numpy 2.x`; `Blender 4.5.14`. If the `.sha256` file name differs on the server, list `$BASE/` with curl and correct the script before proceeding (do not skip verification).

- [ ] **Step 4: Run the Task 1 tests with the new interpreter**

Run: `PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python; $PY -m pytest tests -v`
Expected: all PASS.

- [ ] **Step 5: Check Blender starts headless on the login node**

Run: `$BLENDER --background --disable-autoexec --python-exit-code 1 --python-expr "import bpy; print('BPY_OK', bpy.app.version_string)"`
Expected: prints `BPY_OK 4.5.14`, exit 0. Record the line in STATUS.md "Commands actually run".

---

### Task 3: `doctor` environment report

**Files:**
- Create: `experiments/human_device_simulation/device_video/doctor.py`
- Create: `experiments/human_device_simulation/tests/test_doctor.py`

**Interfaces:**
- Produces: `doctor.collect(cfg: dict) -> dict` with keys `hostname, timestamp, os, cpu_count, mem_total_gb, disk_free_gb: {outputs, assets_raw}, display, egl_libs: [str], nvidia_smi: str, gpus: [{name, memory_total_mib, driver}], python: {executable, version}, packages: {mujoco, numpy, scipy, PIL, yaml}, blender: {path, exists, version}, ffmpeg: {path, version, libx264}, ffprobe: {path, version}, browsers: [str], problems: [str]`.
- Produces: `doctor.parse_nvidia_smi_csv(text: str) -> list[dict]`, `doctor.parse_first_version(text: str) -> str | None` (first `\d+\.\d+(\.\d+)?` token), `doctor.main(out_path: str) -> int` (writes JSON, prints problems, returns 0 even with problems; returns 1 only if the report cannot be written).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_doctor.py
from device_video import doctor

def test_parse_nvidia_smi_csv():
    text = "NVIDIA H200, 143771 MiB, 610.57.04\n"
    gpus = doctor.parse_nvidia_smi_csv(text)
    assert gpus == [{"name": "NVIDIA H200", "memory_total_mib": 143771, "driver": "610.57.04"}]

def test_parse_nvidia_smi_empty():
    assert doctor.parse_nvidia_smi_csv("") == []
    assert doctor.parse_nvidia_smi_csv("NVIDIA-SMI has failed because it couldn't communicate") == []

def test_parse_first_version():
    assert doctor.parse_first_version("Blender 4.5.14\n\tbuild date: 2026") == "4.5.14"
    assert doctor.parse_first_version("ffmpeg version 4.4 Copyright") == "4.4"
    assert doctor.parse_first_version("") is None

def test_collect_runs_on_this_machine(tmp_path):
    from device_video.paths import load_project_config
    rep = doctor.collect(load_project_config())
    assert rep["cpu_count"] >= 1 and rep["mem_total_gb"] > 1
    assert isinstance(rep["gpus"], list)
    assert rep["ffmpeg"]["libx264"] is True
    assert rep["packages"]["mujoco"] == "3.5.0"
    assert doctor.main(str(tmp_path / "r.json")) == 0 and (tmp_path / "r.json").exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$PY -m pytest tests/test_doctor.py -v` → FAIL (`No module named device_video.doctor`).

- [ ] **Step 3: Implement `doctor.py`**

```python
# device_video/doctor.py
import glob, json, os, platform, re, shutil, socket, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from device_video.paths import load_project_config, resolve, outputs_dir

VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")


def _run(cmd, timeout=60):
    """Return (returncode, stdout+stderr) or (None, reason) when the binary is missing."""
    if shutil.which(cmd[0]) is None and not Path(cmd[0]).exists():
        return None, f"{cmd[0]}: not found"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"{cmd[0]}: {e}"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def parse_first_version(text):
    m = VERSION_RE.search(text or "")
    return m.group(0) if m else None


def parse_nvidia_smi_csv(text):
    gpus = []
    for line in (text or "").splitlines():
        parts = [s.strip() for s in line.split(",")]
        if len(parts) != 3 or not parts[1].endswith("MiB"):
            continue
        gpus.append({"name": parts[0], "memory_total_mib": int(parts[1].split()[0]), "driver": parts[2]})
    return gpus


def _mem_total_gb():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024 / 1024, 1)
    raise RuntimeError("MemTotal not found in /proc/meminfo")


def _disk_free_gb(path):
    p = Path(path)
    while not p.exists():
        p = p.parent
    return round(shutil.disk_usage(p).free / 1e9, 1)


def _package_versions():
    out = {}
    for mod in ("mujoco", "numpy", "scipy", "PIL", "yaml"):
        try:
            m = __import__(mod)
            out[mod] = getattr(m, "__version__", "present")
        except ImportError:
            out[mod] = None
    return out


def collect(cfg):
    problems = []
    tools = cfg["tools"]
    rc, smi = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    gpus = parse_nvidia_smi_csv(smi) if rc == 0 else []
    blender = Path(tools["blender"])
    b_rc, b_out = _run([str(blender), "--version"]) if blender.exists() else (None, "missing")
    b_ver = parse_first_version(b_out) if b_rc == 0 else None
    if b_ver != tools["blender_version"]:
        problems.append(f"blender: expected {tools['blender_version']}, found {b_ver} at {blender}")
    f_rc, f_out = _run([tools["ffmpeg"], "-version"])
    e_rc, e_out = _run([tools["ffmpeg"], "-hide_banner", "-encoders"])
    libx264 = e_rc == 0 and "libx264" in e_out
    if not libx264:
        problems.append("ffmpeg: libx264 encoder not available")
    p_rc, p_out = _run([tools["ffprobe"], "-version"])
    pk = _package_versions()
    for mod in ("mujoco", "numpy", "yaml", "PIL"):
        if pk[mod] is None:
            problems.append(f"python package missing: {mod}")
    return {
        "hostname": socket.gethostname(),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "mem_total_gb": _mem_total_gb(),
        "disk_free_gb": {"outputs": _disk_free_gb(outputs_dir(cfg)),
                         "assets_raw": _disk_free_gb(cfg["paths"]["assets_raw"])},
        "display": os.environ.get("DISPLAY"),
        "egl_libs": sorted(glob.glob("/usr/lib64/libEGL*")),
        "nvidia_smi": "ok" if rc == 0 else f"not available ({(smi or '').strip()[:120]})",
        "gpus": gpus,
        "python": {"executable": sys.executable, "version": platform.python_version()},
        "packages": pk,
        "blender": {"path": str(blender), "exists": blender.exists(), "version": b_ver},
        "ffmpeg": {"path": tools["ffmpeg"], "version": parse_first_version(f_out) if f_rc == 0 else None,
                   "libx264": libx264},
        "ffprobe": {"path": tools["ffprobe"], "version": parse_first_version(p_out) if p_rc == 0 else None},
        "browsers": [b for b in ("firefox", "chromium", "chromium-browser", "google-chrome") if shutil.which(b)],
        "problems": problems,
    }


def main(out_path):
    cfg = load_project_config()
    rep = collect(cfg)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2))
    print(f"doctor: wrote {out}")
    print(f"  host={rep['hostname']} gpus={[g['name'] for g in rep['gpus']]} blender={rep['blender']['version']} "
          f"ffmpeg={rep['ffmpeg']['version']} mujoco={rep['packages']['mujoco']}")
    for p in rep["problems"]:
        print(f"  PROBLEM: {p}")
    return 0
```

- [ ] **Step 4: Run tests**

Run: `$PY -m pytest tests/test_doctor.py -v` → 4 PASS.

- [ ] **Step 5: Run doctor on the login node**

Run: `$PY -m device_video doctor --out ../../outputs/human_device_simulation/preflight/preflight_login_node.json`
Expected: exit 0, `gpus=[]`, blender 4.5.14, ffmpeg 4.4, no PROBLEM lines. Record in STATUS.md.

---

### Task 4: Blender preflight render script and the SLURM preflight job

**Files:**
- Create: `experiments/human_device_simulation/blender/preflight_render.py`
- Create: `experiments/human_device_simulation/blender/blender_args.py` (shared `parse_script_args()` helper for scripts run inside Blender)
- Create: `submit_jobs/human_device_simulation_preflight.slurm`

**Interfaces:**
- Produces: `blender/preflight_render.py -- --out-dir DIR --engine {BLENDER_EEVEE_NEXT,CYCLES} --device {CPU,GPU} --frames N --width W --height H --samples S` writing `DIR/frames/frame_%06d.png` and `DIR/render_report.json` with `{engine, device, compute_device_type, compute_devices, gpu_renderer, blender_version, width, height, samples, frames, seconds_per_frame_mean, seconds_per_frame_list, first_frame_s}`.
- Produces: `blender_args.parse_script_args(parser) -> Namespace` (parses only the argv after `--`).

- [ ] **Step 1: Write `blender_args.py`**

```python
# blender/blender_args.py
import sys


def script_argv():
    """Arguments after the first '--' (Blender keeps its own options before it)."""
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def parse_script_args(parser):
    return parser.parse_args(script_argv())
```

- [ ] **Step 2: Write `preflight_render.py`**

```python
# blender/preflight_render.py — builds a trivial animated scene and renders it headless.
import argparse, json, math, sys, time
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_args import parse_script_args


def build_scene(frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, frames - 1
    scene.render.fps = 30

    bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
    floor = bpy.context.active_object
    m = bpy.data.materials.new("floor"); m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.62, 0.62, 0.64, 1)
    floor.data.materials.append(m)

    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(-1.0, 0, 0.3))
    cube = bpy.context.active_object
    cm = bpy.data.materials.new("cube"); cm.use_nodes = True
    cm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.20, 0.55, 0.45, 1)
    cube.data.materials.append(cm)
    cube.keyframe_insert("location", frame=0)
    cube.keyframe_insert("rotation_euler", frame=0)
    cube.location = (1.0, 0, 0.3)
    cube.rotation_euler = (0, 0, math.pi)
    cube.keyframe_insert("location", frame=frames - 1)
    cube.keyframe_insert("rotation_euler", frame=frames - 1)

    bpy.ops.object.light_add(type="SUN", location=(2, -2, 4))
    sun = bpy.context.active_object; sun.data.energy = 3.0; sun.rotation_euler = (0.7, 0.2, 0.6)
    bpy.ops.object.light_add(type="AREA", location=(-1.5, -2.5, 3))
    area = bpy.context.active_object; area.data.energy = 400; area.data.size = 2
    area.rotation_euler = (0.6, -0.3, -0.4)

    bpy.ops.object.camera_add(location=(0, -4.5, 2.2), rotation=(1.15, 0, 0))
    scene.camera = bpy.context.active_object
    return scene


def configure_engine(scene, a):
    scene.render.engine = a.engine
    scene.render.resolution_x, scene.render.resolution_y = a.width, a.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    info = {"engine": a.engine, "device": a.device, "compute_device_type": None, "compute_devices": []}
    if a.engine == "CYCLES":
        scene.cycles.samples = a.samples
        scene.cycles.use_denoising = True
        if a.device == "GPU":
            prefs = bpy.context.preferences.addons["cycles"].preferences
            chosen = None
            for dev_type in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = dev_type
                except TypeError:
                    continue
                (prefs.refresh_devices if hasattr(prefs, "refresh_devices") else prefs.get_devices)()
                if any(d.type == dev_type for d in prefs.devices):
                    chosen = dev_type
                    break
            if chosen is None:
                raise RuntimeError("Cycles GPU requested but no OPTIX/CUDA device was found")
            for d in prefs.devices:
                d.use = d.type == chosen
            scene.cycles.device = "GPU"
            info["compute_device_type"] = chosen
            info["compute_devices"] = [d.name for d in prefs.devices if d.use]
        else:
            scene.cycles.device = "CPU"
    else:
        scene.eevee.taa_render_samples = a.samples
    return info


def gpu_renderer_name():
    try:
        import gpu
        return gpu.platform.renderer_get()
    except Exception as e:  # no GPU context (e.g. Cycles-only CPU run)
        return f"unavailable: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--engine", choices=["BLENDER_EEVEE_NEXT", "CYCLES"], required=True)
    ap.add_argument("--device", choices=["CPU", "GPU"], default="GPU")
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=540)
    ap.add_argument("--samples", type=int, default=16)
    a = parse_script_args(ap)

    out = Path(a.out_dir); frames_dir = out / "frames"; frames_dir.mkdir(parents=True, exist_ok=True)
    scene = build_scene(a.frames)
    info = configure_engine(scene, a)
    times = []
    for f in range(a.frames):
        scene.frame_set(f)
        scene.render.filepath = str(frames_dir / f"frame_{f:06d}")
        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        times.append(round(time.perf_counter() - t0, 3))
        print(f"[preflight_render] frame {f + 1}/{a.frames} {times[-1]:.2f}s", flush=True)
    report = dict(info, blender_version=bpy.app.version_string, gpu_renderer=gpu_renderer_name(),
                  width=a.width, height=a.height, samples=a.samples, frames=a.frames,
                  first_frame_s=times[0], seconds_per_frame_mean=round(sum(times[1:]) / max(1, len(times) - 1), 3),
                  seconds_per_frame_list=times)
    (out / "render_report.json").write_text(json.dumps(report, indent=2))
    print("[preflight_render] wrote", out / "render_report.json")


main()
```

- [ ] **Step 3: Smoke-test the script on the login node with Cycles CPU (2 tiny frames)**

Run:
```bash
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/preflight_render.py -- \
  --out-dir ../../outputs/human_device_simulation/preflight/cycles_cpu_login --engine CYCLES --device CPU \
  --frames 2 --width 320 --height 180 --samples 8
```
Expected: two PNGs and `render_report.json`; exit 0. Also try `--engine BLENDER_EEVEE_NEXT` on the login node and record the exact failure text (no display, no driver) in STATUS.md; this is the explicit EGL/display detection the spec asks for.

- [ ] **Step 4: Write the SLURM job**

```bash
#!/bin/bash
# Stage A preflight on a GPU node: doctor, EEVEE headless attempt, Cycles GPU, encode, physics trace.
#SBATCH --job-name=human_device_simulation_preflight
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200
#SBATCH --qos=debug
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=00:50:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
set -uo pipefail
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
BLENDER=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
OUT=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/preflight
mkdir -p "$OUT"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
$PY -m device_video doctor --out "$OUT/preflight_compute_node.json"

render() {  # name engine device frames samples
  local name=$1 engine=$2 device=$3 frames=$4 samples=$5
  echo "=== render $name ==="
  $BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/preflight_render.py -- \
    --out-dir "$OUT/$name" --engine "$engine" --device "$device" --frames "$frames" \
    --width 960 --height 540 --samples "$samples" > "$OUT/$name.log" 2>&1
  echo "$?" > "$OUT/$name.exit"
  echo "exit=$(cat "$OUT/$name.exit")"; tail -3 "$OUT/$name.log"
}
render eevee_gpu  BLENDER_EEVEE_NEXT GPU 60 16
render cycles_gpu CYCLES            GPU 10 64

for name in eevee_gpu cycles_gpu; do
  if [ "$(cat "$OUT/$name.exit")" = "0" ]; then
    $PY -m device_video preflight video --frames-dir "$OUT/$name/frames" --out "$OUT/$name/preview.mp4" --fps 30
  fi
done
$PY -m device_video preflight physics --out-dir "$OUT/physics"
echo PREFLIGHT_DONE
```

- [ ] **Step 5: Submit after Tasks 5 and 6 exist** (the job calls `preflight video` and `preflight physics`). Record the job ID in STATUS.md, then monitor with `squeue -u jxb1st` and the log in `slurm_logs/`.

Expected: `preflight_compute_node.json` lists one H200; `eevee_gpu.exit` is 0 (headless EGL works) or non-zero with the error captured in `eevee_gpu.log`; `cycles_gpu.exit` is 0 with `compute_device_type` OPTIX or CUDA; `preview.mp4` exists for each engine that rendered.

---

### Task 5: MuJoCo state-trace preflight (spring button, positive and negative control)

**Files:**
- Create: `experiments/human_device_simulation/device_video/physics.py`
- Create: `experiments/human_device_simulation/device_video/preflight.py` (physics_main; video_main and report_main are added in Tasks 6 and 8)
- Create: `experiments/human_device_simulation/tests/test_physics_preflight.py`

**Interfaces:**
- Produces: `physics.require_id(model, obj_type, name) -> int` (raises `KeyError` with the name when `mj_name2id` returns -1).
- Produces: `physics.run_button_test(x_offset_m=0.0, physics_hz=600, control_hz=100, duration_s=1.6, z_start_m=0.030, z_press_m=0.008) -> dict[str, np.ndarray]` with arrays `time, button_q, button_qd, fingertip_z, ncon` sampled at every control step (copies, not views).
- Produces: `physics.button_contact_test(out_dir: Path) -> dict` running positive (`x_offset_m=0.0`) and negative (`x_offset_m=0.06`) cases, saving `positive.npz`, `negative.npz`, `model.xml`, `summary.json`, returning the summary dict with `pass: bool`.
- Produces: `preflight.physics_main(out_dir: str) -> int` (0 if `pass`, 1 otherwise).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_physics_preflight.py
import numpy as np, pytest, mujoco
from device_video import physics

def test_positive_press_moves_button():
    arr = physics.run_button_test()
    assert arr["button_q"].min() <= -0.002          # at least 2 mm of 4 mm travel
    assert arr["ncon"].max() >= 1

def test_negative_control_button_static():
    arr = physics.run_button_test(x_offset_m=0.06)
    assert np.abs(arr["button_q"]).max() < 1e-4
    assert arr["ncon"].max() == 0

def test_button_returns_after_release():
    arr = physics.run_button_test()
    assert abs(arr["button_q"][-1]) < 2e-4 and arr["ncon"][-1] == 0

def test_control_rate_timestamps():
    arr = physics.run_button_test(duration_s=0.5)
    dt = np.diff(arr["time"])
    assert np.allclose(dt, 0.01, atol=1e-6) and len(arr["time"]) == 50

def test_missing_name_raises():
    model = mujoco.MjModel.from_xml_string(physics.BUTTON_TEST_XML)
    with pytest.raises(KeyError, match="no_such_body"):
        physics.require_id(model, mujoco.mjtObj.mjOBJ_BODY, "no_such_body")

def test_button_contact_test_writes_evidence(tmp_path):
    summary = physics.button_contact_test(tmp_path)
    assert summary["pass"] is True
    for name in ("positive.npz", "negative.npz", "model.xml", "summary.json"):
        assert (tmp_path / name).exists()
    assert summary["positive"]["min_button_q_m"] <= -0.002
    assert summary["negative"]["max_abs_button_q_m"] < 1e-4
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$PY -m pytest tests/test_physics_preflight.py -v` → FAIL (`No module named device_video.physics`).

- [ ] **Step 3: Implement `physics.py`**

```python
# device_video/physics.py — M0: spring-button contact test (positive + negative control).
import json
from pathlib import Path
import numpy as np
import mujoco

BUTTON_TEST_XML = """
<mujoco model="button_contact_test">
  <option timestep="0.0016666667" gravity="0 0 -9.81"/>
  <worldbody>
    <body name="panel" pos="0 0 0">
      <geom name="panel_geom" type="box" size="0.05 0.05 0.01" pos="0 0 -0.01" rgba="0.3 0.3 0.3 1"/>
      <body name="button" pos="0 0 0">
        <joint name="button_slide" type="slide" axis="0 0 1" range="-0.004 0" limited="true"
               stiffness="400" damping="2" springref="0"/>
        <geom name="button_geom" type="cylinder" size="0.008 0.002" pos="0 0 0.002" mass="0.01"
              rgba="0.8 0.1 0.1 1"/>
      </body>
    </body>
    <body name="fingertip" mocap="true" pos="0 0 0.03">
      <geom name="fingertip_geom" type="sphere" size="0.007" rgba="0.9 0.7 0.6 1"/>
    </body>
  </worldbody>
</mujoco>
"""
# Geometry: button top surface at z = 0.004 m; fingertip radius 0.007 m touches it at z = 0.011 m.
# z_press_m = 0.008 commands 3 mm beyond first contact, so the button should travel about 3 mm.


def require_id(model, obj_type, name):
    i = mujoco.mj_name2id(model, obj_type, name)
    if i < 0:
        raise KeyError(f"MuJoCo model has no {obj_type} named {name!r}")
    return i


def smooth_step(u):
    u = float(np.clip(u, 0.0, 1.0))
    return 0.5 - 0.5 * np.cos(np.pi * u)


def fingertip_height(t, z_start, z_press, t_down=0.5, t_hold=0.3, t_up=0.5):
    if t < t_down:
        return z_start + (z_press - z_start) * smooth_step(t / t_down)
    if t < t_down + t_hold:
        return z_press
    if t < t_down + t_hold + t_up:
        return z_press + (z_start - z_press) * smooth_step((t - t_down - t_hold) / t_up)
    return z_start


def run_button_test(x_offset_m=0.0, physics_hz=600, control_hz=100, duration_s=1.6,
                    z_start_m=0.030, z_press_m=0.008):
    if physics_hz % control_hz:
        raise ValueError("physics_hz must be a multiple of control_hz")
    model = mujoco.MjModel.from_xml_string(BUTTON_TEST_XML)
    model.opt.timestep = 1.0 / physics_hz
    data = mujoco.MjData(model)
    jid = require_id(model, mujoco.mjtObj.mjOBJ_JOINT, "button_slide")
    qadr, dadr = model.jnt_qposadr[jid], model.jnt_dofadr[jid]
    mocap_id = model.body_mocapid[require_id(model, mujoco.mjtObj.mjOBJ_BODY, "fingertip")]
    steps = physics_hz // control_hz
    rec = {k: [] for k in ("time", "button_q", "button_qd", "fingertip_z", "ncon")}
    for c in range(int(round(duration_s * control_hz))):
        t = c / control_hz
        z = fingertip_height(t, z_start_m, z_press_m)
        data.mocap_pos[mocap_id] = (x_offset_m, 0.0, z)
        for _ in range(steps):
            mujoco.mj_step(model, data)
        rec["time"].append(float(data.time))            # float() copies; never keep views
        rec["button_q"].append(float(data.qpos[qadr]))
        rec["button_qd"].append(float(data.qvel[dadr]))
        rec["fingertip_z"].append(float(data.mocap_pos[mocap_id][2]))
        rec["ncon"].append(int(data.ncon))
    return {k: np.asarray(v) for k, v in rec.items()}


def _summarize(arr):
    return {"samples": int(len(arr["time"])), "min_button_q_m": float(arr["button_q"].min()),
            "max_abs_button_q_m": float(np.abs(arr["button_q"]).max()),
            "final_button_q_m": float(arr["button_q"][-1]), "max_ncon": int(arr["ncon"].max()),
            "final_ncon": int(arr["ncon"][-1])}


def button_contact_test(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    params = {"physics_hz": 600, "control_hz": 100, "duration_s": 1.6, "z_start_m": 0.030,
              "z_press_m": 0.008, "negative_x_offset_m": 0.06, "spring_stiffness_n_per_m": 400,
              "damping_n_s_per_m": 2, "button_mass_kg": 0.01, "button_range_m": [-0.004, 0.0]}
    pos = run_button_test(0.0); neg = run_button_test(params["negative_x_offset_m"])
    np.savez(out / "positive.npz", **pos); np.savez(out / "negative.npz", **neg)
    (out / "model.xml").write_text(BUTTON_TEST_XML)
    s_pos, s_neg = _summarize(pos), _summarize(neg)
    checks = {"positive_travel_ge_2mm": s_pos["min_button_q_m"] <= -0.002,
              "positive_contact_seen": s_pos["max_ncon"] >= 1,
              "positive_returns_after_release": abs(s_pos["final_button_q_m"]) < 2e-4 and s_pos["final_ncon"] == 0,
              "negative_no_motion": s_neg["max_abs_button_q_m"] < 1e-4,
              "negative_no_contact": s_neg["max_ncon"] == 0}
    summary = {"test": "spring_button_contact", "mechanism": "contact_dynamics (kinematic mocap fingertip)",
               "mujoco_version": mujoco.__version__, "params": params, "positive": s_pos, "negative": s_neg,
               "checks": checks, "pass": all(checks.values())}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
```

```python
# device_video/preflight.py (initial content; video_main/report_main added later)
import json
from pathlib import Path
from device_video import physics


def physics_main(out_dir):
    summary = physics.button_contact_test(out_dir)
    print(json.dumps({"pass": summary["pass"], "checks": summary["checks"],
                      "positive_min_q_mm": round(summary["positive"]["min_button_q_m"] * 1e3, 3),
                      "negative_max_abs_q_mm": round(summary["negative"]["max_abs_button_q_m"] * 1e3, 4)}, indent=2))
    return 0 if summary["pass"] else 1
```

- [ ] **Step 4: Run tests**

Run: `$PY -m pytest tests/test_physics_preflight.py -v` → 6 PASS. If `test_positive_press_moves_button` fails because the button travels less than 2 mm, inspect `button_q` and `ncon`: the likely cause is the mocap sphere stopping at the limit of its own penetration (MuJoCo soft contacts); increase `z_press_m` depth to 0.006 only if contact is visible and document the change in `params`. Do not loosen the 2 mm criterion.

- [ ] **Step 5: Run the preflight on the login node**

Run: `$PY -m device_video preflight physics --out-dir ../../outputs/human_device_simulation/preflight/physics_login_node`
Expected: `"pass": true`. Record the min travel and the negative max in STATUS.md.

---

### Task 6: FFmpeg encode / probe / motion check

**Files:**
- Create: `experiments/human_device_simulation/device_video/video.py`
- Modify: `experiments/human_device_simulation/device_video/preflight.py` (add `video_main`)
- Create: `experiments/human_device_simulation/tests/test_video.py`

**Interfaces:**
- Produces: `video.list_frames(frames_dir, prefix="frame_", suffix=".png") -> list[int]` (sorted frame numbers; raises `ValueError` naming the first gap if non-contiguous; `FileNotFoundError` if empty).
- Produces: `video.encode_frames(frames_dir, out_path, fps=30, crf=18, ffmpeg=None) -> Path`.
- Produces: `video.probe(path, ffprobe=None) -> dict` with `codec, width, height, pix_fmt, fps, frames, duration_s`; raises `KeyError` if `nb_read_frames` or `duration` is absent.
- Produces: `video.decode_check(path, ffmpeg=None) -> None` (raises `CalledProcessError`), `video.extract_frame(path, time_s, out_png, ffmpeg=None) -> Path`, `video.mean_abs_diff(png_a, png_b) -> float` (0–255 scale).
- Produces: `preflight.video_main(frames_dir, out, fps) -> int` writing `<out>`, `<out>.json` (`probe`, `motion_mean_abs_diff`, `poster`), `<out stem>_poster.png`; returns 1 if `frames < 2` or motion `< 1.0`.
- Tool paths default to `config/project.yaml` `tools.ffmpeg` / `tools.ffprobe`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_video.py
import json, subprocess, pytest, numpy as np
from PIL import Image
from device_video import video

def write_frames(d, n, w=128, h=72, moving=True):
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        img = np.zeros((h, w, 3), np.uint8); img[:] = (40, 40, 44)
        x = (i * 8) if moving else 16
        img[20:52, x:x + 24] = (230, 230, 240)
        Image.fromarray(img).save(d / f"frame_{i:06d}.png")

def test_list_frames_contiguous(tmp_path):
    write_frames(tmp_path, 5)
    assert video.list_frames(tmp_path) == [0, 1, 2, 3, 4]

def test_encode_rejects_frame_gap(tmp_path):
    write_frames(tmp_path, 3); (tmp_path / "frame_000001.png").unlink()
    with pytest.raises(ValueError, match="gap.*1"):
        video.encode_frames(tmp_path, tmp_path / "x.mp4")

def test_encode_rejects_empty_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        video.encode_frames(tmp_path, tmp_path / "x.mp4")

def test_encode_probe_decode_roundtrip(tmp_path):
    write_frames(tmp_path / "f", 12)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "clip.mp4", fps=30)
    info = video.probe(mp4)
    assert (info["codec"], info["width"], info["height"], info["pix_fmt"]) == ("h264", 128, 72, "yuv420p")
    assert info["frames"] == 12 and abs(info["fps"] - 30) < 1e-6 and abs(info["duration_s"] - 0.4) < 0.05
    video.decode_check(mp4)
    a = video.extract_frame(mp4, 0.0, tmp_path / "a.png"); b = video.extract_frame(mp4, 11 / 30, tmp_path / "b.png")
    assert video.mean_abs_diff(a, b) > 1.0

def test_static_frames_have_no_motion(tmp_path):
    write_frames(tmp_path / "f", 6, moving=False)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "s.mp4")
    a = video.extract_frame(mp4, 0.0, tmp_path / "a.png"); b = video.extract_frame(mp4, 5 / 30, tmp_path / "b.png")
    assert video.mean_abs_diff(a, b) < 0.5

def test_probe_requires_frame_count():
    with pytest.raises(KeyError):
        video._parse_probe_json(json.dumps({"streams": [{"codec_name": "h264", "width": 1, "height": 1,
                                                          "pix_fmt": "yuv420p", "r_frame_rate": "30/1"}]}))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$PY -m pytest tests/test_video.py -v` → FAIL (`No module named device_video.video`).

- [ ] **Step 3: Implement `video.py`**

```python
# device_video/video.py — FFmpeg encode, ffprobe inspection, decode and motion checks.
import json, re, subprocess
from pathlib import Path
import numpy as np
from PIL import Image
from device_video.paths import load_project_config

_FRAME_RE = re.compile(r"^frame_(\d{6})\.png$")


def _tool(name, override):
    return override or load_project_config()["tools"][name]


def list_frames(frames_dir, prefix="frame_", suffix=".png"):
    frames_dir = Path(frames_dir)
    nums = sorted(int(m.group(1)) for p in frames_dir.glob(f"{prefix}*{suffix}")
                  if (m := _FRAME_RE.match(p.name)))
    if not nums:
        raise FileNotFoundError(f"no {prefix}NNNNNN{suffix} files in {frames_dir}")
    for prev, cur in zip(nums, nums[1:]):
        if cur != prev + 1:
            raise ValueError(f"frame gap in {frames_dir}: frame {prev + 1} missing (between {prev} and {cur})")
    return nums


def encode_frames(frames_dir, out_path, fps=30, crf=18, ffmpeg=None):
    nums = list_frames(frames_dir)
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_tool("ffmpeg", ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
           "-framerate", str(fps), "-start_number", str(nums[0]), "-i", str(Path(frames_dir) / "frame_%06d.png"),
           "-frames:v", str(len(nums)), "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, check=True)
    return out_path


def _parse_probe_json(text):
    s = json.loads(text)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"codec": s["codec_name"], "width": int(s["width"]), "height": int(s["height"]),
            "pix_fmt": s["pix_fmt"], "fps": float(num) / float(den),
            "frames": int(s["nb_read_frames"]), "duration_s": float(s["duration"])}


def probe(path, ffprobe=None):
    cmd = [_tool("ffprobe", ffprobe), "-v", "error", "-select_streams", "v:0", "-count_frames",
           "-show_entries", "stream=codec_name,width,height,pix_fmt,r_frame_rate,nb_read_frames,duration",
           "-of", "json", str(path)]
    return _parse_probe_json(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)


def decode_check(path, ffmpeg=None):
    subprocess.run([_tool("ffmpeg", ffmpeg), "-v", "error", "-i", str(path), "-f", "null", "-"], check=True)


def extract_frame(path, time_s, out_png, ffmpeg=None):
    out_png = Path(out_png)
    subprocess.run([_tool("ffmpeg", ffmpeg), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{time_s:.4f}",
                    "-i", str(path), "-frames:v", "1", str(out_png)], check=True)
    return out_png


def mean_abs_diff(png_a, png_b):
    a = np.asarray(Image.open(png_a).convert("RGB"), dtype=np.float32)
    b = np.asarray(Image.open(png_b).convert("RGB"), dtype=np.float32)
    if a.shape != b.shape:
        raise ValueError(f"frame size mismatch {a.shape} vs {b.shape}")
    return float(np.abs(a - b).mean())
```

Add to `preflight.py`:

```python
from device_video import video

def video_main(frames_dir, out, fps):
    out = Path(out)
    mp4 = video.encode_frames(frames_dir, out, fps=fps)
    info = video.probe(mp4)
    video.decode_check(mp4)
    last_t = max(0.0, (info["frames"] - 1) / info["fps"])
    first = video.extract_frame(mp4, 0.0, out.with_name(out.stem + "_first.png"))
    last = video.extract_frame(mp4, last_t, out.with_name(out.stem + "_last.png"))
    motion = video.mean_abs_diff(first, last)
    poster = video.extract_frame(mp4, last_t / 2, out.with_name(out.stem + "_poster.png"))
    rep = {"video": str(mp4), "probe": info, "motion_mean_abs_diff": round(motion, 3), "poster": str(poster),
           "ok": info["frames"] >= 2 and motion >= 1.0}
    out.with_suffix(".mp4.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return 0 if rep["ok"] else 1
```

- [ ] **Step 4: Run tests**

Run: `$PY -m pytest tests/test_video.py -v` → 6 PASS.

- [ ] **Step 5: Encode the login-node Cycles CPU frames from Task 4 Step 3** (only 2 frames; this is a plumbing check, the real preview comes from the SLURM job)

Run: `$PY -m device_video preflight video --frames-dir ../../outputs/human_device_simulation/preflight/cycles_cpu_login/frames --out ../../outputs/human_device_simulation/preflight/cycles_cpu_login/preview.mp4`
Expected: exit 0, `frames: 2`, motion > 1.

---

### Task 7: Static page reference check and the preflight playback page

**Files:**
- Create: `experiments/human_device_simulation/device_video/site.py`
- Create: `experiments/human_device_simulation/tests/test_site_check.py`

**Interfaces:**
- Produces: `site.local_references(html_text: str) -> list[str]` (paths from `src`, `href`, `poster`, `data-src`; external URLs, `#…`, `mailto:` skipped; query/fragment stripped).
- Produces: `site.check_site(site_dir) -> dict` `{ok, checked, missing: [str], videos: {rel: probe-dict | error-str}}`.
- Produces: `site.write_preflight_page(page_dir, video_rel, poster_rel, title) -> Path` (minimal page with a native `<video controls playsinline preload="metadata">`).
- Produces: `site.check_main(site_dir) -> int` (prints the report; 0 iff `ok`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_site_check.py
from pathlib import Path
from device_video import site, video
from tests.test_video import write_frames

HTML = """<html><body><a href="#methods">x</a><a href="https://example.org/a.mp4">ext</a>
<video poster="media/p.png?v=2"><source src="media/a.mp4#t=1"></video>
<img src="media/missing.png"><script src="app.js"></script></body></html>"""

def test_references_strip_query_and_fragment():
    assert site.local_references(HTML) == ["media/p.png", "media/a.mp4", "media/missing.png", "app.js"]

def test_check_site_reports_missing_and_probes_video(tmp_path):
    (tmp_path / "media").mkdir(); (tmp_path / "index.html").write_text(HTML)
    (tmp_path / "media" / "p.png").write_bytes(b"x"); (tmp_path / "app.js").write_text("")
    write_frames(tmp_path / "f", 4); video.encode_frames(tmp_path / "f", tmp_path / "media" / "a.mp4")
    rep = site.check_site(tmp_path)
    assert rep["ok"] is False and rep["missing"] == ["media/missing.png"]
    assert rep["videos"]["media/a.mp4"]["frames"] == 4

def test_check_site_passes_when_complete(tmp_path):
    (tmp_path / "media").mkdir(); write_frames(tmp_path / "f", 4)
    video.encode_frames(tmp_path / "f", tmp_path / "media" / "a.mp4")
    video.extract_frame(tmp_path / "media" / "a.mp4", 0.0, tmp_path / "media" / "a_poster.png")
    site.write_preflight_page(tmp_path, "media/a.mp4", "media/a_poster.png", "Preflight")
    rep = site.check_site(tmp_path)
    assert rep["ok"] is True and rep["checked"] == 2 and site.check_main(tmp_path) == 0

def test_check_site_without_index(tmp_path):
    rep = site.check_site(tmp_path)
    assert rep["ok"] is False and rep["missing"] == ["index.html"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `$PY -m pytest tests/test_site_check.py -v` → FAIL (`No module named device_video.site`).

- [ ] **Step 3: Implement `site.py`**

```python
# device_video/site.py — M0: static page reference check and the preflight playback page.
import html, json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from device_video import video

_REF_ATTRS = {"src", "href", "poster", "data-src"}


class _RefCollector(HTMLParser):
    def __init__(self):
        super().__init__(); self.refs = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in _REF_ATTRS and v:
                self.refs.append(v)


def local_references(html_text):
    p = _RefCollector(); p.feed(html_text)
    out = []
    for r in p.refs:
        u = urlparse(r)
        if u.scheme or u.netloc or r.startswith("#"):
            continue
        if u.path:
            out.append(u.path)
    return out


def check_site(site_dir):
    site_dir = Path(site_dir); index = site_dir / "index.html"
    if not index.exists():
        return {"ok": False, "checked": 0, "missing": ["index.html"], "videos": {}}
    refs = local_references(index.read_text())
    missing = [r for r in refs if not (site_dir / r).exists()]
    videos = {}
    for r in refs:
        if r.endswith(".mp4") and (site_dir / r).exists():
            try:
                videos[r] = video.probe(site_dir / r)
            except Exception as e:  # recorded, not hidden
                videos[r] = f"probe failed: {e}"
                missing.append(r)
    return {"ok": not missing, "checked": len(refs), "missing": missing, "videos": videos}


def write_preflight_page(page_dir, video_rel, poster_rel, title):
    page_dir = Path(page_dir); page_dir.mkdir(parents=True, exist_ok=True)
    t = html.escape(title)
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{t}</title>
<style>body{{margin:0;background:#101413;color:#e6ebe8;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:24px 16px}}video{{width:100%;background:#000;border-radius:8px}}
p{{color:#9fb0a8}}</style></head><body><main><h1>{t}</h1>
<p>Rendered 3D simulation preview (Stage A toolchain test). Playback is paused by default.</p>
<video controls playsinline preload="metadata" poster="{html.escape(poster_rel)}">
<source src="{html.escape(video_rel)}" type="video/mp4">Your browser cannot play this MP4.</video>
</main></body></html>"""
    index = page_dir / "index.html"; index.write_text(doc)
    return index


def check_main(site_dir):
    rep = check_site(site_dir)
    print(json.dumps(rep, indent=2))
    return 0 if rep["ok"] else 1
```

- [ ] **Step 4: Run tests**

Run: `$PY -m pytest tests/test_site_check.py -v` → 4 PASS. Then the whole suite: `$PY -m pytest tests -v` → all PASS.

---

### Task 8: Run the GPU preflight, aggregate Gate A, record everything

**Files:**
- Modify: `experiments/human_device_simulation/device_video/preflight.py` (add `report_main`)
- Create: `experiments/human_device_simulation/tests/test_preflight_report.py`
- Modify: `experiments/human_device_simulation/STATUS.md`, `README.md`
- Modify: `claude_tasks/human_device_simulation/{readmelog,resultlog,paperlog}.md`, `problem.md` (if anything surprising happened)
- Output: `outputs/human_device_simulation/reports/preflight.json`, `outputs/human_device_simulation/preflight/page/index.html`

**Interfaces:**
- Produces: `preflight.estimate_render(seconds_per_frame_sample, sample_pixels, target_pixels, total_frames) -> dict` `{seconds_per_frame_scaled, gpu_hours}` using linear pixel scaling (documented as a rough estimate).
- Produces: `preflight.build_report(preflight_dir: Path) -> dict` and `preflight.report_main(preflight_dir, out) -> int` (0 iff Gate A holds: at least one engine rendered ≥ 2 frames whose preview `ok` is true, and physics `pass` is true).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_preflight_report.py
import json
from device_video import preflight

def test_estimate_render_scales_with_pixels():
    e = preflight.estimate_render(2.0, 960 * 540, 1920 * 1080, 8100)
    assert abs(e["seconds_per_frame_scaled"] - 8.0) < 1e-9
    assert abs(e["gpu_hours"] - 8.0 * 8100 / 3600) < 1e-9

def test_build_report_marks_missing_as_not_run(tmp_path):
    (tmp_path / "physics").mkdir()
    (tmp_path / "physics" / "summary.json").write_text(json.dumps({"pass": True, "checks": {}}))
    rep = preflight.build_report(tmp_path)
    assert rep["physics"]["pass"] is True
    assert rep["renders"]["eevee_gpu"]["status"] == "not_run"
    assert rep["gate_a"] is False     # no decodable preview yet
```

- [ ] **Step 2: Run the test to verify it fails** → FAIL (`no attribute estimate_render`).

- [ ] **Step 3: Implement the report**

```python
# add to device_video/preflight.py
FINAL_FRAMES = 2 * 3 * 45 * 30          # two devices, three views, ~45 s at 30 fps
FINAL_PIXELS = 1920 * 1080


def estimate_render(seconds_per_frame_sample, sample_pixels, target_pixels, total_frames):
    spf = seconds_per_frame_sample * target_pixels / sample_pixels
    return {"seconds_per_frame_scaled": spf, "gpu_hours": spf * total_frames / 3600,
            "note": "linear pixel scaling from a short measured sample; not a promise"}


def _load_json(p):
    return json.loads(Path(p).read_text()) if Path(p).exists() else None


def build_report(preflight_dir):
    d = Path(preflight_dir)
    renders = {}
    for name in ("eevee_gpu", "cycles_gpu", "cycles_cpu_login"):
        rr = _load_json(d / name / "render_report.json")
        pv = _load_json(d / name / "preview.mp4.json")
        exit_file = d / f"{name}.exit"
        if rr is None:
            status = "not_run" if not exit_file.exists() else f"failed (exit {exit_file.read_text().strip()})"
            renders[name] = {"status": status, "log": str(d / f"{name}.log") if (d / f"{name}.log").exists() else None}
            continue
        est = estimate_render(rr["seconds_per_frame_mean"], rr["width"] * rr["height"], FINAL_PIXELS, FINAL_FRAMES)
        renders[name] = {"status": "ok", "render": rr, "preview": pv, "final_estimate": est}
    physics = _load_json(d / "physics" / "summary.json") or _load_json(d / "physics_login_node" / "summary.json")
    decodable = any(r.get("preview", {}) and r["preview"].get("ok") for r in renders.values() if r["status"] == "ok")
    return {"schema_version": "1.0", "doctor_login": _load_json(d / "preflight_login_node.json"),
            "doctor_compute": _load_json(d / "preflight_compute_node.json"), "renders": renders,
            "physics": physics if physics else {"pass": None, "status": "not_run"},
            "browser_playback": "pending (no browser on the cluster; user verifies the served page)",
            "gate_a": bool(decodable and physics and physics.get("pass") is True)}


def report_main(preflight_dir, out):
    rep = build_report(preflight_dir)
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2))
    print(f"gate_a={rep['gate_a']}  renders=" + ", ".join(f"{k}:{v['status']}" for k, v in rep["renders"].items()))
    return 0 if rep["gate_a"] else 1
```

- [ ] **Step 4: Run the tests** → `$PY -m pytest tests -v` all PASS.

- [ ] **Step 5: Submit the GPU preflight job and monitor it**

Run from the repo root: `sbatch submit_jobs/human_device_simulation_preflight.slurm` → record the job ID; `squeue -u jxb1st`; when finished `tail -40 slurm_logs/human_device_simulation_preflight-<id>.out` and `cat outputs/human_device_simulation/preflight/*.exit`.
If EEVEE failed, read `eevee_gpu.log`, record the exact error, and keep Cycles as the production engine for now (decision recorded in the roadmap and STATUS.md). If Cycles GPU also failed, fix the device-selection code and resubmit; do not proceed on CPU estimates alone.

- [ ] **Step 6: Build the playback page and the Gate A report**

```bash
PRE=../../outputs/human_device_simulation/preflight
best=eevee_gpu; [ -f $PRE/eevee_gpu/preview.mp4 ] || best=cycles_gpu
mkdir -p $PRE/page/media && cp $PRE/$best/preview.mp4 $PRE/page/media/ && cp $PRE/$best/preview_poster.png $PRE/page/media/
$PY -c "from device_video.site import write_preflight_page; write_preflight_page('$PRE/page','media/preview.mp4','media/preview_poster.png','Human / Device Operations — preflight')"
$PY -m device_video site check --site-dir $PRE/page
$PY -m device_video preflight report --preflight-dir $PRE --out ../../outputs/human_device_simulation/reports/preflight.json
```
Expected: `site check` ok with one probed video; `gate_a=True`. Serve for the user with `python3 -m http.server <random high port> --directory <abs path to page>` (problem.md: random port, absolute `--directory`) and note the URL in STATUS.md with `browser_playback: pending`.

- [ ] **Step 7: Record** in `STATUS.md` (completed stages, commands run, output paths, defects, next actions), `README.md` (status line, commands), `readmelog.md` (env/tool paths, SLURM job pattern, how to rerun), `resultlog.md` (measured seconds per frame per engine, estimated GPU hours, physics travel numbers), `problem.md` (any cluster surprise). State the measured values, never predicted ones.
