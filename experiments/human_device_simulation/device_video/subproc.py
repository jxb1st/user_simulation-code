import json
import subprocess
import time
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
