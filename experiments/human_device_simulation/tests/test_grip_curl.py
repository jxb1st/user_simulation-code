"""coffee_sim_realism Task 7 (2026-12-02): the fingers close by what they hold — a thin handle curls them more than a wide body."""
import json
from pathlib import Path

import numpy as np
import pytest

from device_video import motion

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists(), reason="scene not built")


def test_wrap_curl_scale_by_radius():
    thin = motion.wrap_curl_scale({"grip_template": "handle_wrap", "radius_m": 0.004})
    wide = motion.wrap_curl_scale({"grip_template": "handle_wrap", "radius_m": 0.038})
    assert thin > 1.0 > wide and 0.8 <= wide < thin <= 1.2
    assert motion.wrap_curl_scale({"grip_template": "handle_wrap"}) == 1.0                  # no radius given: the template as is
    assert motion.wrap_curl_scale({"grip_template": "pinch", "radius_m": 0.004}) == 1.0      # a pinch does not wrap


def test_grip_curl_scales_wrap_templates_and_stays_in_range():
    grips = {"handle_wrap": {"curl": {"thumb": 0.6, "index": 0.75, "middle": 0.8, "ring": 0.85, "pinky": 0.85}, "thumb_abduction_rad": 0.7}}
    base, _ = motion.grip_curl(grips, "handle_wrap", None)
    thin, _ = motion.grip_curl(grips, "handle_wrap", {"grip_template": "handle_wrap", "radius_m": 0.004})
    wide, _ = motion.grip_curl(grips, "handle_wrap", {"grip_template": "handle_wrap", "radius_m": 0.038})
    assert np.all(thin >= base) and np.all(wide <= base) and thin.max() <= 1.0 and wide.min() >= 0.0


@needs_scenes
def test_the_scene_carries_the_grasp_radii():
    info = json.loads(SCENE.read_text())
    assert info["props_world"]["cup"]["grasps_world"]["handle"]["radius_m"] == pytest.approx(0.004)
    assert info["props_world"]["glass"]["grasps_world"]["body"]["radius_m"] == pytest.approx(0.038)
