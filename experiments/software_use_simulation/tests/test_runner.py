"""Task 6/7: the runner — an episode on the fake server writes record, states and frames; the clip runner cuts one clip per family."""
import shutil

import pytest

from swsim import clips, runner
from swsim.fakes import FakeBlender


def test_run_episode_on_the_fake(tmp_path):
    rec = runner.run_episode("blender_donut_materials", tmp_path / "ep", client=FakeBlender(), encode=False)
    assert rec["outcome"] == "done" and (tmp_path / "ep" / "record.json").exists() and (tmp_path / "ep" / "frames" / "frame_00001.png").exists()
    assert rec["subgoals"]["success"] is True


def test_run_clip_on_the_fake(tmp_path):
    spec = next(c for c in clips.clip_specs() if c.id == "add_modifier")
    info = runner.run_clip(spec, tmp_path / "clips", client=FakeBlender(), encode=False)
    assert info["ok"] and info["ticks"] in (5 + spec.tail, 7 + spec.tail) and (tmp_path / "clips" / "add_modifier" / "frames" / "frame_00001.png").exists()
    assert (tmp_path / "clips" / "add_modifier" / "poster.png").exists()


def test_run_clip_reports_a_failure(tmp_path):
    spec = next(c for c in clips.clip_specs() if c.id == "extrude")
    spec.before = []                                       # extrude without edit mode fails on the fake too
    info = runner.run_clip(spec, tmp_path / "clips", client=FakeBlender(), encode=False)
    assert not info["ok"] and "edit mode" in info["error"]


@pytest.mark.skipif(not shutil.which("ffmpeg") and not __import__("os").path.exists(clips.FFMPEG), reason="no ffmpeg")
def test_encode_makes_an_mp4(tmp_path):
    import numpy as np
    import capture
    d = tmp_path / "frames"; d.mkdir()
    for k in range(1, 4):
        capture.write_png(str(d / f"frame_{k:05d}.png"), np.full((32, 48, 3), 40 * k, dtype=np.uint8))
    out = runner.encode_mp4(d, tmp_path / "x.mp4")
    assert out.exists() and out.stat().st_size > 100
