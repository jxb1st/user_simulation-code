from device_video import doctor


def test_parse_nvidia_smi_csv():
    text = "NVIDIA H200, 143771 MiB, 610.57.04\n"
    gpus = doctor.parse_nvidia_smi_csv(text)
    assert gpus == [{"name": "NVIDIA H200", "memory_total_mib": 143771, "driver": "610.57.04"}]


def test_parse_nvidia_smi_empty():
    assert doctor.parse_nvidia_smi_csv("") == []
    assert doctor.parse_nvidia_smi_csv("NVIDIA-SMI has failed because it couldn't communicate") == []


def test_parse_first_version():
    assert doctor.parse_first_version("Blender 4.5.14\n\tbuild date: 2026") == "4.5.14"
    assert doctor.parse_first_version("ffmpeg version 4.4 Copyright") == "4.4"
    assert doctor.parse_first_version("") is None


def test_collect_runs_on_this_machine(tmp_path):
    from device_video.paths import load_project_config
    rep = doctor.collect(load_project_config())
    assert rep["cpu_count"] >= 1 and rep["mem_total_gb"] > 1
    assert isinstance(rep["gpus"], list)
    assert rep["ffmpeg"]["libx264"] is True
    assert rep["packages"]["mujoco"] == "3.5.0"
    assert doctor.main(str(tmp_path / "r.json")) == 0 and (tmp_path / "r.json").exists()


def test_missing_tool_is_a_problem():
    from device_video.paths import load_project_config
    cfg = load_project_config()
    cfg["tools"]["ffprobe"] = "/nonexistent/ffprobe"
    rep = doctor.collect(cfg)
    assert any("ffprobe" in p for p in rep["problems"])


def test_egl_facts_recorded():
    from device_video.paths import load_project_config
    rep = doctor.collect(load_project_config())
    assert "/usr/share/glvnd/egl_vendor.d/10_nvidia.json" in rep["egl_vendors"]
    assert rep["blender_env_files_exist"] == {"__EGL_VENDOR_LIBRARY_FILENAMES": True}
    assert "__EGL_VENDOR_LIBRARY_FILENAMES" in rep["blender_env_current"]
