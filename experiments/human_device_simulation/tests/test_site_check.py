from device_video import site, video
from tests.test_video import write_frames

HTML = """<html><body><a href="#methods">x</a><a href="https://example.org/a.mp4">ext</a>
<video poster="media/p.png?v=2"><source src="media/a.mp4#t=1"></video>
<img src="media/missing.png"><script src="app.js"></script></body></html>"""


def test_references_strip_query_and_fragment():
    assert site.local_references(HTML) == ["media/p.png", "media/a.mp4", "media/missing.png", "app.js"]


def test_check_site_reports_missing_and_probes_video(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "index.html").write_text(HTML)
    (tmp_path / "media" / "p.png").write_bytes(b"x")
    (tmp_path / "app.js").write_text("")
    write_frames(tmp_path / "f", 4)
    video.encode_frames(tmp_path / "f", tmp_path / "media" / "a.mp4")
    rep = site.check_site(tmp_path)
    assert rep["ok"] is False and rep["missing"] == ["media/missing.png"]
    assert rep["videos"]["media/a.mp4"]["frames"] == 4


def test_check_site_passes_when_complete(tmp_path):
    (tmp_path / "media").mkdir()
    write_frames(tmp_path / "f", 4)
    video.encode_frames(tmp_path / "f", tmp_path / "media" / "a.mp4")
    video.extract_frame(tmp_path / "media" / "a.mp4", 0, tmp_path / "media" / "a_poster.png")
    site.write_preflight_page(tmp_path, "media/a.mp4", "media/a_poster.png", "Preflight")
    rep = site.check_site(tmp_path)
    assert rep["ok"] is True and rep["checked"] == 2 and site.check_main(tmp_path) == 0


def test_check_site_without_index(tmp_path):
    rep = site.check_site(tmp_path)
    assert rep["ok"] is False and rep["missing"] == ["index.html"]


def test_site_build_from_runs(tmp_path):
    import json
    from device_video import site
    # a fake baked+rendered run with tiny videos
    run = tmp_path / "runs" / "microwave_use_seed1"
    (run / "videos" / "preview").mkdir(parents=True)
    write_frames(tmp_path / "f", 6)
    for v in ("external", "ego", "detail"):
        mp4 = video.encode_frames(tmp_path / "f", run / "videos" / "preview" / f"{v}.mp4")
        video.extract_frame(mp4, 0, run / "videos" / "preview" / f"{v}_poster.png")
        (run / "videos" / "preview" / f"{v}.mp4.json").write_text(json.dumps({"ok": True, "probe": {"frames": 6, "fps": 30.0, "duration_s": 0.2, "width": 128, "height": 72},
                                                                              "trajectory_hash": "x" * 64,
                                                                              "render_report": {"engine": "CYCLES", "compute_device_type": "OPTIX", "seconds_per_frame_mean": 1.0}}))
    (run / "manifest.json").write_text(json.dumps({"run_id": "microwave_use_seed1", "sequence_id": "microwave_use", "seed": 1, "device_id": "microwave_robocasa_032",
                                                   "timing": {"total_s": 0.2, "fps": 30, "n_frames": 6, "control_hz": 100}, "cameras": ["external", "ego", "detail"],
                                                   "mechanisms": [{"step": "press", "mechanism": "contact_dynamics"}], "limitations": ["kinematic body"],
                                                   "status": "rendered_preview", "trajectory_hash": "x" * 64, "physics": {"press": {"part": "start_button", "pass": True, "checks": {"contact_seen": True}}},
                                                   "render": {"preview": {"external": {"ok": True, "engine": "CYCLES"}}}, "owner_review": "pending"}))
    with open(run / "events.jsonl", "w") as f:
        f.write(json.dumps({"source": "planned", "type": "step", "id": "press", "action": "press", "t_start": 0.05, "t_end": 0.15, "mechanism": "contact_dynamics"}) + "\n")
        f.write(json.dumps({"source": "measured", "type": "contact_start", "t": 0.08, "step": "press", "part": "start_button", "mechanism": "contact_dynamics"}) + "\n")
    out = tmp_path / "site"
    rep = site.build_site([run], out, profile="preview", title="Human / Device Operations")
    assert (out / "index.html").exists() and (out / "media" / "microwave_use_seed1" / "external.mp4").exists()
    assert (out / "data" / "microwave_use_seed1" / "manifest.json").exists() and (out / "data" / "microwave_use_seed1" / "events.jsonl").exists()
    index = (out / "index.html").read_text()
    assert "Rendered 3D simulation" in index and 'href="microwave.html"' in index and "<video" not in index   # overview: cards only
    # the device page holds the run's videos, each captioned with the task and the camera
    html = (out / "microwave.html").read_text()
    for view, label in (("external", "external camera"), ("ego", "first-person camera"), ("detail", "hand close-up camera")):
        assert f'src="media/microwave_use_seed1/{view}.mp4"' in html and f"<b>microwave_use</b> · {label}" in html
    assert html.count("<video") == 3 and 'id="task-microwave_use"' in html
    # the lean task block (user, 2026-10-28): title · duration · sub-goal verdict, goal, sentences, videos, keyframes — no contact chips,
    # no "starts with", no sub-goal strip, no phase chips, no timeline, no legend
    assert "key presses contact-tested" not in html and 'class="phases"' not in html and "lanes · gaze" not in html
    assert 'class="subgoals"' not in html and 'class="sgdef"' not in html and "starts with:" not in html and "hands:" not in html
    assert '<a href="microwave.html" class="on"><img src="catalog/stills/microwave.png"' in html and "<span>Overview</span>" in html   # tab strip
    for page in ("index.html", "microwave.html", "pipeline.html"):
        txt = (out / page).read_text()
        assert "Methods" not in txt and "Reproducibility" not in txt and "Downloads" not in txt and "window.EPISODES" not in txt
    # the Action families (semantic.html) and Execution layer (actions.html) pages were removed on 2026-10-28 (user)
    assert not (out / "semantic.html").exists() and not (out / "actions.html").exists()
    assert "actions.html" not in html and "semantic.html" not in html and "Execution layer" not in html
    assert "One block per task" not in html                              # the paragraph under "Tasks and videos" was removed on 2026-10-28 (user)
    chk = site.check_site(out)
    assert chk["ok"] is True and len(chk["videos"]) == 3
    assert rep["episodes"][0]["chapters"][0]["id"] == "press"


def _fake_rendered_run(tmp_path, rid, clip_traj=None, stages_inputs=None, clip_key=True):
    """A baked + rendered run of one tiny clip per view: manifest trajectory x…, inputs i…; the clips' mp4.json carry clip_traj (default the
    manifest's), stages.json carries stages_inputs (default the manifest's)."""
    import json
    run = tmp_path / "runs" / rid
    (run / "videos" / "preview").mkdir(parents=True)
    write_frames(tmp_path / f"f_{rid}", 6)
    for v in ("external", "ego", "detail"):
        video.encode_frames(tmp_path / f"f_{rid}", run / "videos" / "preview" / f"{v}.mp4")
        meta = {"ok": True, "probe": {"frames": 6, "fps": 30.0, "duration_s": 0.2, "width": 128, "height": 72}, "render_report": {}}
        if clip_key:
            meta["trajectory_hash"] = clip_traj or "x" * 64
        (run / "videos" / "preview" / f"{v}.mp4.json").write_text(json.dumps(meta))
    (run / "manifest.json").write_text(json.dumps({"run_id": rid, "sequence_id": "microwave_use", "seed": 1, "device_id": "microwave_robocasa_032",
                                                   "timing": {"total_s": 0.2, "fps": 30, "n_frames": 6, "control_hz": 100}, "cameras": ["external", "ego", "detail"],
                                                   "status": "rendered_preview", "trajectory_hash": "x" * 64, "inputs_hash": "i" * 64}))
    (run / "stages.json").write_text(json.dumps({"inputs_hash": stages_inputs or "i" * 64, "bake_run": True}))
    (run / "events.jsonl").write_text("")
    return run


def test_episode_publishes_no_clip_from_another_bake(tmp_path):
    """Plan 3 Review Focus 1 (final review Important 2): a clip encoded from another trajectory, or a run whose last bake attempt (stages.json)
    used other inputs than its manifest (a failed re-bake), publishes no video — the page then shows the run as not rendered and the publish
    gate stops — instead of a stale clip; a clip without a trajectory hash is refused."""
    import pytest
    from device_video import site
    out = tmp_path / "site"
    ep = site._episode(_fake_rendered_run(tmp_path, "fresh"), out, "preview")
    assert set(ep["views"]) == {"external", "ego", "detail"} and ep["complete"]
    ep = site._episode(_fake_rendered_run(tmp_path, "old_clips", clip_traj="y" * 64), out, "preview")
    assert ep["views"] == {} and not ep["complete"] and not (out / "media" / "old_clips" / "external.mp4").exists()
    ep = site._episode(_fake_rendered_run(tmp_path, "failed_rebake", stages_inputs="j" * 64), out, "preview")
    assert ep["views"] == {} and not ep["complete"] and not (out / "media" / "failed_rebake" / "external.mp4").exists()
    with pytest.raises(ValueError, match="trajectory"):
        site._episode(_fake_rendered_run(tmp_path, "no_hash", clip_key=False), out, "preview")
