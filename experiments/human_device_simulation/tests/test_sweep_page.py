"""The Parameter sweeps page: outcome lines from a command's record, clips with placeholders for values not recorded yet (no runs on disk)."""
from device_video import sweep_page as SP

TURN = {"text": "turn the dial to 2:25", "family": "turn", "status": "succeeded",
        "normalized": {"setting": "2:25", "joint_from_rad": 0.0, "joint_to_rad": 1.45, "regrips": 1}, "achieved": {"t_end_s": 25.2, "joint_rad": 1.45},
        "graph_changes": {"nodes": {"microwave_v2": {"set_time_s": [0, 145], "display": ["P100", "2:25"], "busy": [False, True]},
                                    "dial": {"joint": [0.0, 1.45]}, "display:main": {"text": ["P100", "2:25"]}, "left_hand": {"at": ["a", "b"]}},
                          "edges": {"added": [], "removed": [], "changed": []}}}
POUR = {"text": "pour 150 mL of milk from the milk carton into the jug", "family": "pour", "status": "succeeded",
        "normalized": {"substance": "milk", "asked": 150.0, "unit": "mL", "moved": 150.0}, "achieved": {"t_end_s": 10.8},
        "graph_changes": {"nodes": {"jug": {"total": [0.0, 150.0]}, "milk_carton": {"total": [1000.0, 850.0]}},
                          "edges": {"added": [{"type": "contains", "from": "jug", "to": "milk", "attrs": {"amount": 150.0, "unit": "mL"}}], "removed": [], "changed": []}}}
MOVE = {"text": "move the saucepan onto the front-left zone", "family": "move", "status": "succeeded",
        "normalized": {"grasp": "handle", "lift_m": 0.14, "place": "zone_fl"}, "achieved": {"t_end_s": 5.5, "distance_to_place_m": 0.0}, "graph_changes": None}


def test_outcome_lines_turn_gives_degrees_and_display_not_hands_or_busy():
    assert SP.outcome_lines(TURN) == ["dial 0° → 83°", "display P100 → 2:25", "set_time_s 0 → 145"]


def test_outcome_lines_pour_gives_amounts_with_units():
    assert SP.outcome_lines(POUR) == ["jug 0 → 150 mL", "milk_carton 1000 → 850 mL"]


def test_outcome_lines_without_graph_changes():
    assert SP.outcome_lines(MOVE) == ["→ zone_fl", "at the place"]


def test_section_marks_values_without_a_run():
    sweep = {"id": "dial_time", "title": "turn the dial to ⟨time⟩", "scene": "microwave_v2", "view": "detail", "slot": 1, "note": "",
             "command": "turn the dial to {v}", "items": [("sweep_dial_time_1", "0:30"), ("sweep_dial_time_3", "2:25")]}
    recs = {"sweep_dial_time_3": {"actions": [{"text": "press the Microwave key", "family": "press", "status": "succeeded"}, TURN]}}
    eps = {"sweep_dial_time_3_seed37": {"views": {"detail": {"src": "media/x/detail.mp4", "poster": "media/x/detail_poster.png"}}}}
    html = SP.section_html(sweep, recs, {"sweep_dial_time_3": "sweep_dial_time_3_seed37"}, eps)
    assert html.count('<figure class="sclip') == 2 and "novid" in html and "not recorded yet" in html
    assert 'data-src-detail="media/x/detail.mp4"' in html and "data-src-external" not in html
    assert "<b>2:25</b>" in html and "dial 0° → 83°" in html and 'data-view="detail"' in html
    assert '<span class="slot">time</span>' in html


def test_page_is_empty_without_runs(tmp_path):
    assert SP.page(tmp_path, {}, {}, "") == ("", None)


def test_outcome_lines_show_a_blank_display_as_a_dash():
    a = {"text": "turn the front-left knob to level 2", "family": "turn", "status": "succeeded", "normalized": {}, "achieved": {},
         "graph_changes": {"nodes": {"display:zone_fl": {"text": ["", "2"]}}, "edges": {"added": [], "removed": [], "changed": []}}}
    assert SP.outcome_lines(a) == ["display zone_fl — → 2"]


def test_section_refuses_a_run_whose_sentence_does_not_match_the_value():
    """Generated ids are positional (sweep_<set>_<k>): after a config edit without a re-bake the clip under a value must not be another value's run."""
    import pytest
    sweep = {"id": "dial_time", "title": "turn the dial to ⟨time⟩", "scene": "microwave_v2", "view": "detail", "slot": 1, "note": "", "generated": True,
             "command": "turn the dial to {v}", "items": [("sweep_dial_time_3", "2:25")]}
    stale = dict(TURN, text="turn the dial to 1:37")
    recs = {"sweep_dial_time_3": {"actions": [{"text": "press the Microwave key", "family": "press", "status": "succeeded"}, stale]}}
    with pytest.raises(ValueError, match="1:37"):
        SP.section_html(sweep, recs, {"sweep_dial_time_3": "sweep_dial_time_3_seed37"}, {})


def test_section_shows_the_neighbour_differences_when_given():
    sweep = {"id": "grind_mass", "title": "grind ⟨mass⟩ into the portafilter", "scene": "coffee_machine", "view": "detail", "slot": 0, "note": "",
             "command": "grind {v} into the portafilter", "items": [("sweep_grind_mass_1", "10 g"), ("sweep_grind_mass_2", "14 g"), ("sweep_grind_mass_3", "18 g")]}
    html = SP.section_html(sweep, {}, {}, {}, diffs=("detail", 0.1, [0.041, 0.052]))
    assert ('<p class="small sdiff">neighbour difference (effect close-up end frames; the share of the subject box whose pixels moved by more than '
            '8/255; bar 0.10): 0.041 below the bar · 0.052 below the bar</p>') in html        # the number is defined and its status shown (final review Important 1)
    assert html.index("sdiff") > html.index('class="sclips"')                     # under the row
    passing = SP.section_html(sweep, {}, {}, {}, diffs=("detail", 0.1, [0.265, 0.271]))
    assert "bar 0.10): 0.265 · 0.271</p>" in passing and "below" not in passing
    plain = SP.section_html(sweep, {}, {}, {})
    assert "neighbour difference" not in plain and "sdiff" not in plain
    micro = SP.section_html(dict(sweep, id="dial_time", scene="microwave_v2"), {}, {}, {}, diffs=("detail", 0.1, [0.041, 0.052]))
    assert "neighbour difference (hand close-up end frames;" in micro                 # the scene's words for the measured view, not a fixed label
    ext = SP.section_html(dict(sweep, view="external"), {}, {}, {}, diffs=("detail", 0.1, [0.041]))
    assert "neighbour difference (effect close-up end frames;" in ext                 # measured on the close-up even when the set shows another view


def test_view_buttons_name_the_effect_closeup_for_a_subject_mode_scene():
    base = {"title": "t ⟨v⟩", "view": "detail", "slot": 0, "note": "", "command": "x {v}", "items": [("sweep_x_1", "1")]}
    coffee = SP.section_html(dict(base, id="x", scene="coffee_machine"), {}, {}, {})
    micro = SP.section_html(dict(base, id="y", scene="microwave_v2"), {}, {}, {})
    assert 'data-view="detail" class="on">effect close-up</button>' in coffee and "hand close-up" not in coffee
    assert 'data-view="detail" class="on">hand close-up</button>' in micro


def test_effect_diffs_are_keyed_by_set_in_item_order(tmp_path):
    import json
    p = tmp_path / "effect_diff.json"
    p.write_text(json.dumps([{"set": "grind_mass", "pair": ["sweep_grind_mass_2_seed37", "sweep_grind_mass_3_seed37"], "view": "detail", "diff": 0.052, "threshold": 0.0314, "ok": True},
                             {"set": "grind_mass", "pair": ["sweep_grind_mass_1_seed37", "sweep_grind_mass_2_seed37"], "view": "detail", "diff": 0.041, "threshold": 0.0314, "ok": True}]))
    sweeps = [{"id": "grind_mass", "view": "detail", "items": [("sweep_grind_mass_1", "10 g"), ("sweep_grind_mass_2", "14 g"), ("sweep_grind_mass_3", "18 g")]},
              {"id": "dial_time", "view": "detail", "items": [("sweep_dial_time_1", "0:30")]}]
    assert SP.load_diffs(p, sweeps) == {"grind_mass": ("detail", 0.0314, [0.041, 0.052])}
    assert SP.load_diffs(tmp_path / "missing.json", sweeps) == {}


def test_effect_diffs_are_pinned_to_the_saved_format(tmp_path):
    """load_diffs reads exactly what `tools/effect_diff.py --save` writes (plan 3 Task 4): pair = the two run ids of neighbouring values,
    view = the view the end frames were taken from (one per set); a value, a path, an unknown view or a set measured on two views is a
    mistake, not another accepted format."""
    import json
    import pytest
    sweeps = [{"id": "grind_mass", "view": "external", "items": [("sweep_grind_mass_1", "10 g"), ("sweep_grind_mass_2", "14 g"), ("sweep_grind_mass_3", "18 g")]}]
    row = {"set": "grind_mass", "pair": ["sweep_grind_mass_1_seed37", "sweep_grind_mass_2_seed37"], "view": "detail", "changed": 0.041, "diff": 0.041,
           "mean": 0.02, "threshold": 0.1, "ok": False}
    row2 = dict(row, pair=["sweep_grind_mass_2_seed37", "sweep_grind_mass_3_seed37"], diff=0.052)
    p = tmp_path / "effect_diff.json"
    p.write_text(json.dumps([row, row2]))
    assert SP.load_diffs(p, sweeps) == {"grind_mass": ("detail", 0.1, [0.041, 0.052])}      # the measured view and bar, not the set's default view
    for bad in ([dict(row, pair=["10 g", "14 g"])], [dict(row, pair=["runs/sweep_grind_mass_1_seed37/frames/x.png", "sweep_grind_mass_2_seed37"])],
                [dict(row, view="closeup")], [row, dict(row2, view="external")], [row, dict(row2, threshold=0.05)]):
        p.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            SP.load_diffs(p, sweeps)


def test_page_drops_a_stale_run_record_and_says_so(tmp_path, capsys):
    """Minimal-actions plan Task 8: a recorded sweep run whose sentences no longer match the current set (config/sweeps.yaml rewritten in
    primitives, the run not re-baked) is dropped from the page with a message — its value reads "not recorded yet" — instead of crashing the
    build (an IndexError at the slot) or wearing a label it did not earn."""
    import json
    run_dir = tmp_path / "sweep_steam_time_2_seed37"; run_dir.mkdir()
    rec = {"program_id": "sweep_steam_time_2", "device": "coffee_machine", "feedback": [],
           "actions": [{"text": "lock the portafilter into the group head", "family": "lock", "status": "succeeded"},
                       {"text": "pour 150 mL of milk from the milk carton into the jug", "family": "pour", "status": "succeeded"},
                       {"text": "steam the milk for 8 seconds", "family": "steam", "status": "succeeded"}]}
    (run_dir / "semantic.json").write_text(json.dumps(rec))
    runs = {"sweep_steam_time_2": (run_dir, {"run_id": "sweep_steam_time_2_seed37"}, {"scene": "coffee_machine"})}
    html, tab = SP.page(tmp_path, runs, {}, "")
    out = capsys.readouterr().out
    assert "sweep_steam_time_2" in out and "not shown" in out
    assert "<b>8 seconds</b>" in html and html.count("not recorded yet") >= 1 and "steam the milk for 8 seconds" not in html
    assert 'class="tiles"' not in html and 'class="lead"' not in html   # the lead paragraph and the tiles were removed on 2026-10-28 (user)


def test_effect_diffs_superseded_rows_do_not_count_as_a_second_view(tmp_path):
    """A set re-measured on another view appends newer rows (grind_mass, 2026-10-22: the close-up rows of the re-baked set were superseded by
    first-person end frames): the last row of every pair wins and only those rows are checked for one view and one bar; a genuine mix among
    the effective rows still raises."""
    import json
    import pytest
    sweeps = [{"id": "grind_mass", "view": "detail", "items": [("sweep_grind_mass_1", "10 g"), ("sweep_grind_mass_2", "14 g"), ("sweep_grind_mass_3", "18 g")]}]
    old1 = {"set": "grind_mass", "pair": ["sweep_grind_mass_1_seed37", "sweep_grind_mass_2_seed37"], "view": "detail", "diff": 0.014, "threshold": 0.1, "ok": False}
    old2 = dict(old1, pair=["sweep_grind_mass_2_seed37", "sweep_grind_mass_3_seed37"], diff=0.036)
    new1 = dict(old1, view="ego", diff=0.257, ok=True)
    new2 = dict(old2, view="ego", diff=0.237, ok=True)
    p = tmp_path / "effect_diff.json"
    p.write_text(json.dumps([old1, old2, new1, new2]))
    assert SP.load_diffs(p, sweeps) == {"grind_mass": ("ego", 0.1, [0.257, 0.237])}
    p.write_text(json.dumps([old1, old2, new1]))                                            # pair 2–3 still stands on detail: two views
    with pytest.raises(ValueError, match="two views"):
        SP.load_diffs(p, sweeps)
