"""Render additions for the user loop (coffee_user_simulation plan, Task 3): frame-step rendering into a chosen directory, the loop
and demo profiles, and the pure frame-list helper render_run.py uses."""
import json
from pathlib import Path

import pytest

from device_video import render
from device_video.frames_util import frame_list


def test_frame_list_steps_through_the_range_inclusive():
    assert frame_list(0, 72, 36) == [0, 36, 72] and frame_list(10, 12, 1) == [10, 11, 12] and frame_list(0, 70, 36) == [0, 36]


def test_render_frames_builds_the_blender_args_and_returns_the_report(tmp_path, monkeypatch):
    calls = []

    def fake(args, log_path):
        calls.append(args)
        d = Path(args[args.index("--frames-dir") + 1]); d.mkdir(parents=True, exist_ok=True)
        (d / "render_report.json").write_text(json.dumps({"frames_rendered": 3, "frame_step": 36, "frames": [0, 36, 72]}))
    monkeypatch.setattr(render, "_blender_call", fake)
    monkeypatch.setattr(render, "_run_dir_ok", lambda run_id: tmp_path)
    rep = render.render_frames("r1", "loop", "ego", 0, 72, 36, tmp_path / "raw" / "ego")
    a = calls[0]
    assert a[a.index("--view") + 1] == "ego" and a[a.index("--frame-start") + 1] == "0" and a[a.index("--frame-end") + 1] == "72" and a[a.index("--frame-step") + 1] == "36"
    assert a[a.index("--frames-dir") + 1] == str(tmp_path / "raw" / "ego") and rep["frames"] == [0, 36, 72]
    assert "--resume" not in a                                      # prefix bakes change the trajectory hash: --resume would be refused (job 488627)


def test_render_frames_failure_names_the_view_and_range(tmp_path, monkeypatch):
    def boom(args, log_path):
        raise RuntimeError("boom")
    monkeypatch.setattr(render, "_blender_call", boom)
    monkeypatch.setattr(render, "_run_dir_ok", lambda run_id: tmp_path)
    with pytest.raises(RuntimeError, match=r"ego.*0.*72"):
        render.render_frames("r1", "loop", "ego", 0, 72, 36, tmp_path / "x")


def test_profiles_loop_and_demo():
    loop, demo = render.load_profile("loop"), render.load_profile("demo")
    assert (loop["width"], loop["height"], loop["samples"], loop["fps"], loop["profile"]) == (520, 292, 16, 30, "loop")
    assert (demo["width"], demo["height"], demo["samples"], demo["fps"], demo["profile"]) == (960, 540, 32, 15, "demo")
