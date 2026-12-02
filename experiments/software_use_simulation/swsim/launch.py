"""Start Xvfb and the Blender GUI with blender/server.py inside a job (never on the login node), and stop them."""
import os
import subprocess
import time
from pathlib import Path

from swsim.paths import ASSETS_DIR, BLENDER_BIN, BLENDER_SCRIPTS

CONDA = Path("/gpfs/projects/embodied3d/jianxu/conda/envs")
XVFB = CONDA / "software_use/x86_64-conda-linux-gnu/sysroot/usr/bin/Xvfb"
XLIB = CONDA / "xvfb_libs/lib"                                   # libcrypto.so.10 for Xvfb only (never exported globally)
MESA_ENV = {"LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe", "__GLX_VENDOR_LIBRARY_NAME": "mesa",
            "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json", "LIBGL_DRIVERS_PATH": "/usr/lib64/dri"}


class Launcher:
    def __init__(self, out_dir, display=None, port=5555, width=1920, height=1080, fb_dir=None, threads=None):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        if display is None:
            display = f":{100 + port % 800}"                      # several jobs on one node: one X display per server port
        self.display, self.port, self.width, self.height = display, port, width, height
        self.fb_dir = Path(fb_dir or f"/dev/shm/jxb1st_swsim_{os.getpid()}")
        self.threads = threads or os.environ.get("SLURM_CPUS_PER_TASK", "2")
        self.xvfb = self.blender = None

    @property
    def fb(self):
        return self.fb_dir / "Xvfb_screen0"

    def start(self, start_file=None):
        self.fb_dir.mkdir(parents=True, exist_ok=True)
        xlog_path = self.out_dir / "xvfb.log"
        for attempt in range(6):                                   # a display number may be taken (a stale lock on the node): try the next ones
            xlog = open(xlog_path, "ab")
            self.xvfb = subprocess.Popen([str(XVFB), self.display, "-screen", "0", f"{self.width}x{self.height}x24", "-fbdir", str(self.fb_dir),
                                          "+extension", "GLX", "+render", "-noreset", "-nolisten", "tcp", "-fp", "built-ins"],
                                         env={**os.environ, "LD_LIBRARY_PATH": str(XLIB)}, stdout=xlog, stderr=xlog)
            for _ in range(60):
                if self.fb.exists() or self.xvfb.poll() is not None:
                    break
                time.sleep(0.2)
            if self.fb.exists():
                break
            taken = "already active" in xlog_path.read_text(errors="replace")
            if not taken or attempt == 5:
                raise RuntimeError("Xvfb did not start (no framebuffer file); see xvfb.log")
            self.display = f":{int(self.display[1:]) + 1}"
        env = {**os.environ, **MESA_ENV, "DISPLAY": self.display, "LP_NUM_THREADS": str(self.threads)}
        blog = open(self.out_dir / "blender.log", "ab")
        cmd = [str(BLENDER_BIN), "--factory-startup", "-noaudio", "--window-geometry", "0", "0", str(self.width), str(self.height),
               str(start_file or ASSETS_DIR / "blank_layout.blend"), "--python", str(BLENDER_SCRIPTS / "server.py"), "--",
               "--port", str(self.port), "--out", str(self.out_dir), "--fb", str(self.fb)]
        self.blender = subprocess.Popen(cmd, env=env, stdout=blog, stderr=blog)
        return self

    def alive(self):
        return self.blender is not None and self.blender.poll() is None

    def log_tail(self, n=25):
        try:
            return "".join((self.out_dir / "blender.log").read_text().splitlines(keepends=True)[-n:])
        except OSError:
            return ""

    def stop(self):
        for p in (self.blender, self.xvfb):
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
        try:
            for f in self.fb_dir.glob("*"):
                f.unlink()
            self.fb_dir.rmdir()
        except OSError:
            pass
