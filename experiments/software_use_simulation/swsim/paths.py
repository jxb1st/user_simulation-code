from pathlib import Path

EXP_DIR = Path(__file__).resolve().parent.parent                 # experiments/software_use_simulation
CONFIG_DIR = EXP_DIR / "config"
ASSETS_DIR = EXP_DIR / "assets"
BLENDER_SCRIPTS = EXP_DIR / "blender"
HDS_DIR = EXP_DIR.parent / "human_device_simulation"
PROJECT_ROOT = EXP_DIR.parent.parent
BLENDER_BIN = Path("/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender")


def outputs_dir():
    return PROJECT_ROOT / "outputs" / "software_use_simulation"
