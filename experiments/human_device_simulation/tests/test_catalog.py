"""Catalogue builders that need no Blender and no run: schedule-based timeline, phases, grip chart."""
import re
from pathlib import Path

import pytest
import yaml

from device_video import catalog
from device_video.motion import load_sequence

CONFIG = Path(__file__).resolve().parents[1] / "config"


def _seq(name):
    seq = load_sequence(CONFIG / "sequences_legacy" / f"{name}.yaml")      # the hand-authored step lists kept for the schedule-only builders
    steps, effects, measured = catalog._seq_steps(seq)
    return seq, steps, effects, measured


def test_timeline_from_schedule_covers_every_step():
    seq, steps, effects, measured = _seq("microwave_use")
    total = max(s["t_end"] for s in steps)
    svg = catalog.timeline_svg(steps, effects, measured, total, run_id=None)
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert svg.count('class="tl-bar"') == len(steps) + len(effects)
    assert "data-seek" not in svg                      # no run: nothing to jump to
    assert all(f"<title>{s['id']} ·" in svg for s in steps)


def test_timeline_with_run_id_marks_bars_seekable():
    seq, steps, effects, measured = _seq("printer_use")
    svg = catalog.timeline_svg(steps, effects, measured, 40.0, run_id="printer_use_seed37")
    assert svg.count("data-seek=") == len(steps) + len(effects) == svg.count("data-end=")
    assert 'class="ph"' in svg and 'data-total="40.000"' in svg          # playhead + the time scale app.js uses
    assert re.search(r'stroke="#f2784b" stroke-width="2.5"', svg)   # the contact_dynamics press


def test_phases_follow_gaze_and_effects():
    seq, steps, effects, measured = _seq("microwave_use")
    ph = catalog.phases(steps, seq)
    labels = [p["label"] for p in ph]
    assert labels[0] == "settle" and "pull door" in labels and "push door" in labels and "rotate timer_knob" in labels
    assert "press start_button" in labels and any(l.startswith("wait ·") for l in labels)
    assert all(a["t1"] == b["t0"] for a, b in zip(ph, ph[1:]))      # contiguous
    assert ph[-1]["t1"] == max(s["t_end"] for s in steps)


def test_grip_svg_one_bar_per_finger():
    with open(CONFIG / "grips.yaml") as f:
        grips = yaml.safe_load(f)["grips"]
    svg = catalog.grip_svg(grips["index_point"])
    assert svg.count("<rect") == 5 and "index curl 0.0" in svg


def test_device_jobs_colour_every_movable_part(tmp_path):
    with open(CONFIG / "devices" / "microwave.yaml") as f:
        dev = yaml.safe_load(f)
    jobs, legend = catalog._device_jobs("microwave", dev, tmp_path)
    movable = [n for n, p in dev["parts"].items() if p.get("joint_name")]
    assert [row["part"] for row in legend][: len(movable)] == movable
    parts_job = jobs[0]
    assert set(parts_job["label_objects"]) >= set(movable)
    assert "dev.microwave.door.pivot.microjoint" in parts_job["pose"]


SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")


@pytest.mark.skipif(not (SCENES / "kitchen_microwave_v2" / "scene.json").exists(), reason="scenes not built")
def test_phases_and_timeline_in_words_with_the_scene():
    """With the scene graph the pages name things: phases, bar labels and tooltips say "open the microwave door", not a05_pull_door."""
    seq = load_sequence(Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic/space_microwave_v2/sequence.yaml"))
    steps, effects, measured = catalog._seq_steps(seq)
    graph = catalog._graph_for(seq)
    labels = [p["label"] for p in catalog.phases(steps, seq, graph)]
    assert labels == ["stand still", "open the microwave door", "move the bowl → inside the microwave", "close the microwave door", "press Microwave",
                      "turn dial", "press +30s / Start", "wait · display, light, turntable", "press Stop / Eco", "turn dial", "open the microwave door",
                      "close the microwave door"]
    svg = catalog.timeline_svg(steps, effects, measured, max(s["t_end"] for s in steps), "space_microwave_v2_seed37", seq, graph)
    assert ">move the bowl → inside the microwave</text>" in svg and "<title>open the microwave door · left hand · " in svg and "assisted grasp</title>" in svg
    assert "<title>turntable · effect</title>" in svg and "a05_pull_door" not in svg and "key_microwave" not in svg and "cavity_place" not in svg
    measured = [{"type": "button_activated", "t": 20.3, "part": "key_microwave", "source": "measured"}, {"type": "contact_end", "t": 20.6, "part": "key_microwave", "source": "measured"}]
    svg = catalog.timeline_svg(steps, effects, measured, 50.0, "space_microwave_v2_seed37", seq, graph)
    assert "<title>key activated @ 20.30 s · Microwave · measured in MuJoCo</title>" in svg and "finger leaves the key @ 20.60 s" in svg and "key_microwave" not in svg
    key = catalog._legend_html()
    assert "contact-tested press" in key and "gaze: where the head looks" in key and "pick_place" not in key


PROGRESS = {"subgoals": [{"id": "ice", "words": "ice in the glass", "when": "once", "all": [{"edge": "contains", "from": "glass", "to": "ice", "min": 75}],
                          "first_true": {"command": 1, "t_s": 12.2}, "holds_from": None, "true_at_end": True, "satisfied": True},
                         {"id": "done", "words": "glass on the counter", "when": "end", "all": [{"edge": "at", "from": "glass", "to": "home"}, {"node": "coffee_machine", "attr": "busy", "is": False}],
                          "first_true": {"command": 0, "t_s": 1.0}, "holds_from": {"command": 17, "t_s": 118.9}, "true_at_end": True, "satisfied": True},
                         {"id": "milk", "words": "milk in the cup", "when": "end", "all": [{"edge": "contains", "from": "cup", "to": "milk", "min": 100}],
                          "first_true": None, "holds_from": None, "true_at_end": False, "satisfied": False}],
            "success": False, "n_satisfied": 2, "n_subgoals": 3, "t_ref_s": 129.3}


def test_subgoal_strip_shows_satisfying_command():
    html = catalog._subgoal_strip(PROGRESS, "coffee_iced_americano_seed37")
    assert html.count('class="sg ok tl-bar"') == 2 and 'class="sg no"' in html
    assert '✓ ice in the glass <i>#1 · 12.2 s</i>' in html and 'data-seek="12.20"' in html and '#17 · 118.9 s' in html and "✗ milk in the cup" in html
    assert "data-seek" not in catalog._subgoal_strip(PROGRESS, None) and catalog._subgoal_strip(None, "x") == '<p class="small nosg">no sub-goals (coverage program)</p>'


def test_task_block_header_counts_subgoals(tmp_path):
    seq, steps, effects, measured = _seq("printer_use")
    block = catalog._task_block("printer_use", seq, ("g", "f"), None, None, None, tmp_path, progress=PROGRESS)
    assert "not done · 2/3 sub-goals" in block and 'class="subgoals"' not in block and 'class="sgdef"' not in block   # lean block (2026-10-28)
    assert 'class="phases"' not in block and 'class="keyframes"' not in block and "hands:" not in block
    plain = catalog._task_block("printer_use", seq, ("g", "f"), None, None, None, tmp_path)
    assert "sub-goals" not in plain


def test_action_table_marks_the_rows_that_satisfied_a_subgoal():
    sem = {"actions": [{"text": f"c{i}", "status": "succeeded", "family": "move"} for i in range(1, 18)], "progress": PROGRESS}
    rows = catalog._action_table(sem).split("<tr")[1:]                 # no header row, no status column (lean block, 2026-10-28)
    assert len(rows) == 17 and rows[0].count("<td") == 1 and "succeeded" not in rows[0]
    assert 'title="sub-goal: ice in the glass">◆' in rows[0] and 'title="sub-goal: glass on the counter">◆' in rows[16] and "◆" not in rows[1]


def test_subgoal_strip_says_from_the_start_for_a_condition_that_never_flipped():
    prog = {"subgoals": [{"id": "idle", "words": "not running", "when": "end", "all": [{"node": "microwave_v2", "attr": "running", "is": False}],
                          "first_true": {"command": 0, "t_s": 1.0}, "holds_from": {"command": 0, "t_s": 1.0}, "true_at_end": True, "satisfied": True}],
            "success": True, "n_satisfied": 1, "n_subgoals": 1, "t_ref_s": 9.0}
    html = catalog._subgoal_strip(prog, "run")
    assert "✓ not running <i>from the start</i>" in html and "#0" not in html and "data-seek" not in html


def test_subgoal_strip_lists_the_conditions():
    """Under the chips, a collapsed table names every sub-goal's atoms (the exact conditions over the scene graph); the chip's tooltip carries them too."""
    html = catalog._subgoal_strip(PROGRESS, "run")
    assert html.count('<details class="sgdef">') == 1 and html.index("<details") > html.rindex('class="sg ') and '<div class="actwrap"><table class="sgtable">' in html
    assert "contains(glass, ice) ≥ 75" in html and "at(glass, home) ∧ coffee_machine.busy = false" in html and "contains(cup, milk) ≥ 100" in html
    assert 'title="ice · milestone · contains(glass, ice) ≥ 75"' in html and 'title="milk · holds at the end · contains(cup, milk) ≥ 100"' in html
    assert "<details" not in catalog._subgoal_strip(None, "x")


def test_sweep_programs_are_not_tasks():
    assert catalog._is_sweep("sweep_dial_time_1") and catalog._is_sweep("fam_open_037") and not catalog._is_sweep("microwave_v2_cook")


COVERAGE_ROWS = [{"row": 1, "id": "latte", "program_id": "coffee_latte", "tier": "drink", "rendered": "R", "n_actions": 12, "procedures": ["steam_until"],
                  "primitives": ["grind", "tamp", "pour"], "accepted": 12, "n_subgoals": 3, "subgoals_ok": 3, "run_s": 80.5},
                 {"row": 2, "id": "descale", "program_id": "coffee_descale", "tier": "maintenance", "rendered": "C", "n_actions": 7, "procedures": ["descale"],
                  "primitives": ["open", "pour", "wait"], "accepted": 6, "n_subgoals": 2, "subgoals_ok": 1, "run_s": 41.0}]


def test_coverage_doc_refuses_a_stale_sentence_count(tmp_path, monkeypatch):
    """`_coverage_doc` (plan 3 Task 6 deferred minor): a coverage json whose sentence count differs from the program's actions is as stale as
    a changed R / C mark — the page must not show yesterday's numbers next to today's program."""
    import json
    (tmp_path / "semantic").mkdir()
    doc = {"device": "coffee_machine", "rows": [{"program_id": "coffee_latte", "rendered": "R", "n_actions": 12}]}
    (tmp_path / "semantic" / "coffee_coverage.json").write_text(json.dumps(doc))
    monkeypatch.setattr("device_video.paths.outputs_dir", lambda cfg: tmp_path)
    corpus = {"coffee_latte": {"corpus": {"rendered": True}, "actions": [{"text": "x"}] * 12}}
    assert catalog._coverage_doc("coffee_machine", corpus) == doc
    corpus["coffee_latte"]["actions"].append({"text": "y"})
    with pytest.raises(ValueError, match="coffee_latte"):
        catalog._coverage_doc("coffee_machine", corpus)


def test_view_labels_name_the_effect_closeup_camera_for_a_subject_mode_scene():
    assert catalog.view_labels({"cameras": {"detail": {"mode": "subject"}}})["detail"] == "effect close-up camera"
    assert catalog.view_labels({"cameras": {"detail": {"mode": "hand"}}}) == {"external": "external camera", "ego": "first-person camera", "detail": "hand close-up camera"}
    assert catalog.view_labels({"cameras": {"external": {}, "ego": {}, "detail": {}}})["detail"] == "hand close-up camera"



def test_primitive_clip_programs_are_not_tasks():
    """prim_<family> programs (config/primitive_clips.yaml) are shown on the Action space page, never as device tasks."""
    assert catalog._is_sweep("prim_grind") and catalog._is_sweep("prim_look_at")


def test_coffee_page_has_no_task_corpus_table():
    """The coffee page's task corpus table (minimal-actions plan Task 8) was deleted at the user's request on 2026-10-28; `_coverage_doc`
    (the coverage json the Action space page reads) stays."""
    from device_video import catalog
    assert not hasattr(catalog, "_coverage_table_html") and not hasattr(catalog, "_corpus_block_html") and hasattr(catalog, "_coverage_doc")


def test_action_table_rows_follow_and_seek_the_videos():
    """Each sentence row carries the sentence's start / end time of the recorded run (user, 2026-10-28: the text above the videos
    should show where the playback is): the page script highlights the row whose interval holds the playhead and seeks the videos on
    a click (`.tl-bar[data-seek][data-end]`). A record without times gets plain rows."""
    sem = {"actions": [{"text": "grind into the portafilter", "status": "succeeded", "t_start": 9.8, "t_end": 31.18},
                       {"text": "tamp the grounds", "status": "succeeded"}]}
    rows = catalog._action_table(sem).split("<tr")[1:]
    assert rows[0].startswith(' class="ok tl-bar" data-seek="9.80" data-end="31.18">') and "data-seek" not in rows[1] and 'class="ok">' in rows[1]
