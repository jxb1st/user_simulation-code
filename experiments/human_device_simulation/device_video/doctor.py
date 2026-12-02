"""Environment report: records what the machine actually has (never guesses from the hostname)."""
import glob
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from device_video.paths import blender_env, load_project_config, outputs_dir

VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")


def _run(cmd, timeout=60):
    """Return (returncode, stdout+stderr) or (None, reason) when the binary is missing or cannot run."""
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


def _tool_version(cmd, problems, label):
    rc, out = _run(cmd)
    if rc is None:
        problems.append(f"{label}: {out}")
        return None
    if rc != 0:
        problems.append(f"{label}: exit {rc} running {' '.join(cmd)}")
        return None
    return parse_first_version(out)


def collect(cfg):
    problems = []
    tools = cfg["tools"]
    rc, smi = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    gpus = parse_nvidia_smi_csv(smi) if rc == 0 else []
    blender = Path(tools["blender"])
    b_ver = _tool_version([str(blender), "--version"], problems, "blender") if blender.exists() else None
    if not blender.exists():
        problems.append(f"blender: {blender} does not exist")
    elif b_ver != tools["blender_version"]:
        problems.append(f"blender: expected {tools['blender_version']}, found {b_ver} at {blender}")
    f_ver = _tool_version([tools["ffmpeg"], "-version"], problems, "ffmpeg")
    e_rc, e_out = _run([tools["ffmpeg"], "-hide_banner", "-encoders"])
    libx264 = e_rc == 0 and "libx264" in e_out
    if f_ver is not None and not libx264:
        problems.append("ffmpeg: libx264 encoder not available")
    p_ver = _tool_version([tools["ffprobe"], "-version"], problems, "ffprobe")
    pk = _package_versions()
    for mod in ("mujoco", "numpy", "yaml", "PIL"):
        if pk[mod] is None:
            problems.append(f"python package missing: {mod}")
    env = blender_env(cfg)
    env_files_exist = {k: Path(v).exists() for k, v in env.items()}
    for k, ok in env_files_exist.items():
        if not ok:
            problems.append(f"blender_env {k}: file {env[k]} does not exist on this node")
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
        "egl_vendors": sorted(glob.glob("/usr/share/glvnd/egl_vendor.d/*.json")),
        "blender_env_required": env,
        "blender_env_files_exist": env_files_exist,
        "blender_env_current": {k: os.environ.get(k) for k in env},
        "nvidia_smi": "ok" if rc == 0 else f"not available ({(smi or '').strip()[:120]})",
        "gpus": gpus,
        "python": {"executable": sys.executable, "version": platform.python_version()},
        "packages": pk,
        "blender": {"path": str(blender), "exists": blender.exists(), "version": b_ver},
        "ffmpeg": {"path": tools["ffmpeg"], "version": f_ver, "libx264": libx264},
        "ffprobe": {"path": tools["ffprobe"], "version": p_ver},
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
          f"ffmpeg={rep['ffmpeg']['version']} mujoco={rep['packages']['mujoco']} "
          f"egl_env={rep['blender_env_current']}")
    for p in rep["problems"]:
        print(f"  PROBLEM: {p}")
    return 0
