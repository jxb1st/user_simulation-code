import subprocess
import sys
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
    r = run_cli("validate")
    assert r.returncode == 2
    assert "not implemented yet" in r.stderr and "validate" in r.stderr


def test_project_config_loads():
    from device_video import paths
    cfg = paths.load_project_config()
    assert cfg["project"] == "human_device_simulation"
    assert cfg["quaternion_order"] == "wxyz"
    assert cfg["rates"] == {"physics_hz": 600, "control_hz": 100, "video_fps": 30}
    assert paths.outputs_dir(cfg).name == "human_device_simulation"
    assert paths.outputs_dir(cfg).parent.name == "outputs"


def test_unknown_flag_rejected():
    r = run_cli("doctor", "--out", "/dev/null", "--typo")
    assert r.returncode == 2 and "unrecognized" in r.stderr


def test_env_command_prints_exports():
    r = run_cli("env")
    assert r.returncode == 0
    assert "export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json" in r.stdout
