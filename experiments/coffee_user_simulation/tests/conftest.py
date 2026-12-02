"""Both experiments on sys.path (userloop imports device_video); `needs_scenes` skips tests that need the built coffee scene."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent                      # experiments/coffee_user_simulation
HDS = HERE.parent / "human_device_simulation"
for p in (str(HDS), str(HERE), str(HERE / "tests")):        # the tests dir itself: `from fakes import …`
    if p not in sys.path:
        sys.path.insert(0, p)


@pytest.fixture
def needs_scenes():
    from device_video.paths import load_project_config, outputs_dir
    scene = outputs_dir(load_project_config()) / "scenes" / "kitchen_coffee_machine" / "scene.json"
    if not scene.exists():
        pytest.skip("coffee scene not built")
    return scene
