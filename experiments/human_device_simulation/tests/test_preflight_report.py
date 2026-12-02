import json

from device_video import preflight


def test_estimate_render_scales_with_pixels():
    e = preflight.estimate_render(2.0, 960 * 540, 1920 * 1080, 8100)
    assert abs(e["seconds_per_frame_scaled"] - 8.0) < 1e-9
    assert abs(e["device_hours"] - 8.0 * 8100 / 3600) < 1e-9


def test_build_report_marks_missing_as_not_run(tmp_path):
    (tmp_path / "physics").mkdir()
    (tmp_path / "physics" / "summary.json").write_text(json.dumps({"pass": True, "checks": {}}))
    rep = preflight.build_report(tmp_path)
    assert rep["physics"]["pass"] is True
    assert rep["renders"]["eevee_gpu"]["status"] == "not_run"
    assert rep["gate_a"] is False     # no decodable preview yet


def _render_dir(tmp_path, name, exit_code="0", renderer="NVIDIA H200/PCIe/SSE2", frames=5, spf=0.2, device="GPU"):
    d = tmp_path / name
    d.mkdir()
    d.joinpath("render_report.json").write_text(json.dumps({
        "engine": "BLENDER_EEVEE_NEXT", "device": device, "gpu_renderer": renderer, "width": 960, "height": 540,
        "frames": frames, "seconds_per_frame_mean": spf, "first_frame_s": 1.0, "seconds_per_frame_list": [spf] * frames}))
    d.joinpath("preview.mp4.json").write_text(json.dumps({"ok": True, "probe": {"frames": frames}}))
    (tmp_path / f"{name}.exit").write_text(exit_code)
    (tmp_path / "physics").mkdir(exist_ok=True)
    (tmp_path / "physics" / "summary.json").write_text(json.dumps({"pass": True, "checks": {}}))


def test_report_marks_failed_when_exit_nonzero(tmp_path):
    _render_dir(tmp_path, "eevee_gpu", exit_code="1")
    rep = preflight.build_report(tmp_path)
    assert rep["renders"]["eevee_gpu"]["status"].startswith("failed")
    assert rep["gate_a"] is False


def test_report_flags_software_gl(tmp_path):
    _render_dir(tmp_path, "eevee_gpu", renderer="llvmpipe (LLVM 21.1.8, 256 bits)")
    rep = preflight.build_report(tmp_path)
    assert rep["renders"]["eevee_gpu"]["status"] == "software_gl"
    assert rep["headline_estimate"] is None          # a software run never becomes the headline
    assert rep["gate_a"] is False                    # Gate A needs a decodable preview from an accelerated or declared-CPU run


def test_report_headline_from_accelerated_run(tmp_path):
    _render_dir(tmp_path, "eevee_gpu")
    rep = preflight.build_report(tmp_path)
    assert rep["headline_estimate"]["run"] == "eevee_gpu"
    assert abs(rep["headline_estimate"]["device_hours"] - 0.2 * 4 * 8100 / 3600) < 1e-9
    assert rep["gate_a"] is True


def test_estimate_insufficient_sample(tmp_path):
    _render_dir(tmp_path, "eevee_gpu", frames=1, spf=0.0)
    rep = preflight.build_report(tmp_path)
    assert rep["renders"]["eevee_gpu"]["final_estimate"] == {"status": "insufficient_sample"}


def test_video_checks_flag_mismatches():
    info = {"frames": 10, "fps": 30.0, "duration_s": 10 / 30, "width": 128, "height": 72}
    ok = preflight.video_checks(info, n_png=10, fps=30, width=128, height=72)
    assert all(ok.values()) and set(ok) == {"frame_count", "fps", "duration", "dimensions"}
    bad = preflight.video_checks(info, n_png=12, fps=25, width=128, height=70)
    assert bad == {"frame_count": False, "fps": False, "duration": False, "dimensions": False}
