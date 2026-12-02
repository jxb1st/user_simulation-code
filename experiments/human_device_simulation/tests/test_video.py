import json

import numpy as np
import pytest
from PIL import Image

from device_video import video


def write_frames(d, n, w=128, h=72, moving=True):
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = (40, 40, 44)
        x = (i * 8) if moving else 16
        img[20:52, x:x + 24] = (230, 230, 240)
        Image.fromarray(img).save(d / f"frame_{i:06d}.png")


def test_list_frames_contiguous(tmp_path):
    write_frames(tmp_path, 5)
    assert video.list_frames(tmp_path) == [0, 1, 2, 3, 4]


def test_encode_rejects_frame_gap(tmp_path):
    write_frames(tmp_path, 3)
    (tmp_path / "frame_000001.png").unlink()
    with pytest.raises(ValueError, match="gap.*1"):
        video.encode_frames(tmp_path, tmp_path / "x.mp4")


def test_encode_rejects_empty_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        video.encode_frames(tmp_path, tmp_path / "x.mp4")


def test_encode_probe_decode_roundtrip(tmp_path):
    write_frames(tmp_path / "f", 12)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "clip.mp4", fps=30)
    info = video.probe(mp4)
    assert (info["codec"], info["width"], info["height"], info["pix_fmt"]) == ("h264", 128, 72, "yuv420p")
    assert info["frames"] == 12 and abs(info["fps"] - 30) < 1e-6 and abs(info["duration_s"] - 0.4) < 0.05
    video.decode_check(mp4)
    a = video.extract_frame(mp4, 0, tmp_path / "a.png")
    b = video.extract_frame(mp4, 11, tmp_path / "b.png")
    assert video.mean_abs_diff(a, b) > 1.0


def test_static_frames_have_no_motion(tmp_path):
    write_frames(tmp_path / "f", 6, moving=False)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "s.mp4")
    a = video.extract_frame(mp4, 0, tmp_path / "a.png")
    b = video.extract_frame(mp4, 5, tmp_path / "b.png")
    assert video.mean_abs_diff(a, b) < 0.5


def test_probe_requires_frame_count():
    with pytest.raises(KeyError):
        video._parse_probe_json(json.dumps({"streams": [{"codec_name": "h264", "width": 1, "height": 1,
                                                          "pix_fmt": "yuv420p", "r_frame_rate": "30/1"}]}))


def test_encode_rejects_leading_gap(tmp_path):
    write_frames(tmp_path, 8)
    for i in range(5):
        (tmp_path / f"frame_{i:06d}.png").unlink()
    with pytest.raises(ValueError, match="first frame.*5"):
        video.encode_frames(tmp_path, tmp_path / "x.mp4")          # expected_first defaults to 0


def test_encode_with_explicit_first_and_count(tmp_path):
    write_frames(tmp_path, 8)
    for i in range(5):
        (tmp_path / f"frame_{i:06d}.png").unlink()
    mp4 = video.encode_frames(tmp_path, tmp_path / "x.mp4", expected_first=5, expected_count=3)
    assert video.probe(mp4)["frames"] == 3
    with pytest.raises(ValueError, match="count"):
        video.encode_frames(tmp_path, tmp_path / "y.mp4", expected_first=5, expected_count=4)


def test_list_frames_prefix_honoured(tmp_path):
    for i in range(3):
        (tmp_path / f"ego_{i:06d}.png").write_bytes(b"x")
    assert video.list_frames(tmp_path, prefix="ego_") == [0, 1, 2]


def test_extract_frame_removes_stale_output(tmp_path):
    write_frames(tmp_path / "f", 3)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "c.mp4")
    stale = tmp_path / "out.png"
    stale.write_bytes(b"old")
    with pytest.raises(FileNotFoundError):
        video.extract_frame(mp4, 99, stale)
    assert not stale.exists()


def test_motion_score_detects_motion_that_returns_to_rest(tmp_path):
    # frames: square at x=16 for frames 0-3, moved for frames 4-7, back at x=16 for frames 8-11 → first == last
    d = tmp_path / "f"
    d.mkdir()
    for i in range(12):
        img = np.zeros((72, 128, 3), np.uint8)
        img[:] = (40, 40, 44)
        x = 60 if 4 <= i < 8 else 16
        img[20:52, x:x + 24] = (230, 230, 240)
        Image.fromarray(img).save(d / f"frame_{i:06d}.png")
    mp4 = video.encode_frames(d, tmp_path / "r.mp4")
    assert video.mean_abs_diff(video.extract_frame(mp4, 0, tmp_path / "a.png"), video.extract_frame(mp4, 11, tmp_path / "b.png")) < 0.5
    assert video.motion_score(mp4, 12, tmp_path / "probe") > 1.0


def test_motion_score_is_low_for_static_video(tmp_path):
    write_frames(tmp_path / "f", 8, moving=False)
    mp4 = video.encode_frames(tmp_path / "f", tmp_path / "s.mp4")
    assert video.motion_score(mp4, 8, tmp_path / "probe") < 0.5


def test_encode_view_rejects_profile_mismatch(tmp_path):
    from device_video import render as render_mod
    run_dir = tmp_path / "run"
    write_frames(run_dir / "frames" / "preview" / "external", 4)             # 128×72 frames
    (run_dir / "frames" / "preview" / "external" / "render_report.json").write_text(json.dumps({"profile": {"width": 128, "height": 72}, "trajectory_hash": "abc"}))
    prof = {"profile": "preview", "width": 960, "height": 540, "fps": 30}
    with pytest.raises(ValueError, match="profile"):
        render_mod.encode_view(run_dir, "external", 4, 30, prof, "abc")


def test_encode_view_rejects_stale_bake(tmp_path):
    from device_video import render as render_mod
    run_dir = tmp_path / "run"
    write_frames(run_dir / "frames" / "preview" / "external", 4)
    (run_dir / "frames" / "preview" / "external" / "render_report.json").write_text(json.dumps({"profile": {"width": 128, "height": 72}, "trajectory_hash": "old"}))
    prof = {"profile": "preview", "width": 128, "height": 72, "fps": 30}
    with pytest.raises(ValueError, match="trajectory"):
        render_mod.encode_view(run_dir, "external", 4, 30, prof, "new")
