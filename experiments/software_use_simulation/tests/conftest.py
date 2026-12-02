"""Both experiments on sys.path: swsim imports device_video (the device simulation's parser, procedures, sub-goals)."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent                      # experiments/software_use_simulation
HDS = HERE.parent / "human_device_simulation"
for p in (str(HDS), str(HERE), str(HERE / "tests"), str(HERE / "blender")):
    if p not in sys.path:
        sys.path.insert(0, p)

BLENDER = Path("/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender")


@pytest.fixture
def needs_blender():
    if not BLENDER.exists():
        pytest.skip("blender binary not found")
    return BLENDER
