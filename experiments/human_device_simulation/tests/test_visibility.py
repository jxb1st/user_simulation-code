"""Visibility of an effect mesh in a check frame (coffee exemplar plan 1, Tasks 7–8): green-mask ratio with / without the body,
and the frame difference between neighbouring sweep values. Synthetic PNGs, no Blender."""
import numpy as np
import pytest
from PIL import Image

from device_video.visibility import frame_diff, green_mask, ratio, report


def _png(tmp_path, name, arr):
    p = tmp_path / name
    Image.fromarray(np.asarray(arr, dtype=np.uint8)).save(p)
    return p


def test_ratio_counts_green_pixels_with_and_without():
    w = np.zeros((10, 10), bool); w[2:6, 2:6] = True            # 16 visible
    wo = np.zeros((10, 10), bool); wo[2:8, 2:8] = True          # 36 unoccluded
    r = ratio(w, wo)
    assert (r["visible_px"], r["unoccluded_px"], r["ratio"], r["bbox"], r["reason"]) == (16, 36, pytest.approx(16 / 36), [2, 2, 7, 7], None)


def test_subject_out_of_view_reports_zero_with_a_reason():
    r = ratio(np.zeros((4, 4), bool), np.zeros((4, 4), bool))
    assert r["ratio"] == 0.0 and r["reason"] == "subject not in view" and r["bbox"] is None


def test_green_mask_from_png(tmp_path):
    arr = np.full((4, 4, 3), 120); arr[1, 1] = (0, 255, 0); arr[2, 2] = (30, 230, 40); arr[3, 3] = (0, 120, 0)
    assert green_mask(_png(tmp_path, "a.png", arr)).sum() == 2


def test_report_reads_both_pngs(tmp_path):
    a = np.full((4, 4, 3), 120); a[1, 1] = (0, 255, 0)
    b = a.copy(); b[2, 2] = (0, 255, 0)
    r = report(_png(tmp_path, "w.png", a), _png(tmp_path, "wo.png", b))
    assert r["ratio"] == 0.5 and r["visible_px"] == 1 and r["unoccluded_px"] == 2


def test_frame_diff_inside_bbox(tmp_path):
    a = np.full((10, 10, 3), 100); b = a.copy(); b[2:4, 2:4] = 200
    pa, pb = _png(tmp_path, "a.png", a), _png(tmp_path, "b.png", b)
    assert frame_diff(pa, pb, [2, 2, 3, 3]) == pytest.approx(100 / 255)
    assert frame_diff(pa, pb, None) == pytest.approx(4 * 100 / 255 / 100)


def test_frame_diff_rejects_mismatched_sizes(tmp_path):
    a = np.full((10, 10, 3), 100); b = np.full((8, 10, 3), 100)
    with pytest.raises(ValueError, match="size"):
        frame_diff(_png(tmp_path, "a.png", a), _png(tmp_path, "b.png", b), None)


def test_a_row_passes_only_when_the_subject_is_both_unoccluded_and_big_enough():
    """The bar is two-sided: ≥ 50 % of the subject visible past the body, and the subject itself ≥ MIN_PX pixels of the frame
    (a 14-px sliver of a fill peeking past the machine's pillar measured 1.00 and proved nothing)."""
    from device_video.visibility import MIN_PX, passes
    assert MIN_PX == 1000
    assert passes({"ratio": 1.0, "unoccluded_px": 671}) == (False, "subject too small (671 px < 1000)")
    assert passes({"ratio": 0.4, "unoccluded_px": 3000}) == (False, "occluded (0.40 < 0.50)")
    assert passes({"ratio": 0.8, "unoccluded_px": 3000}) == (True, None)
    assert passes({"ratio": 0.0, "unoccluded_px": 0, "reason": "subject not in view"}) == (False, "subject not in view")


def test_subject_match_takes_the_part_but_not_its_effect_meshes_unless_an_effect_is_asked_for():
    """`steam_wand.` must select the wand's own meshes, never the (normally hidden) fx_steam_cone that hangs under it — the probe
    force-shows every subject, so a matched cone would add phantom pixels; an `fx_` subject still matches its own mesh."""
    from device_video.visibility import is_subject
    assert is_subject("dev.coffee_machine.steam_wand.tube", ["steam_wand."])
    assert is_subject("dev.coffee_machine.steam_wand.tip", ["steam_wand."])
    assert not is_subject("dev.coffee_machine.steam_wand.fx_steam_cone", ["steam_wand."])
    assert is_subject("prop.glass.fx_glass_fill", ["fx_glass_fill"])
    assert not is_subject("prop.glass.fx_glass_icecube1", ["fx_glass_fill"])
    assert not is_subject("prop.jug", ["steam_wand."])


def test_consecutive_level_chunks_of_one_fill_are_one_effect_probed_at_the_end():
    """An espresso shot fills the cup over five wait chunks, each with its own level event: the effect is probed once, after the
    last chunk (as a pour is probed after its hold, not at an intermediate level); a different subject in between breaks the run."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("visibility_report", "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/visibility_report.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    rows = [("a62_wait_2", "a62_wait_2", "fx_cup_fill", "level"), ("a63_wait_3", "a63_wait_3", "fx_cup_fill", "level"),
            ("a64_wait_4", "a64_wait_4", "fx_cup_fill", "level"), ("a69_pour_jug", "a70_right_back", "fx_cup_fill", "level"),
            ("a25_pull", "a27_back", "steam_wand.", "part"), ("a30_wait", "a30_wait", "fx_cup_fill", "level"), ("a31_wait", "a31_wait", "fx_cup_fill", "level")]
    assert m.collapse_runs(rows) == [("a62_wait_2 … a64_wait_4", "a64_wait_4", "fx_cup_fill", "level"), ("a69_pour_jug", "a70_right_back", "fx_cup_fill", "level"),
                                     ("a25_pull", "a27_back", "steam_wand.", "part"), ("a30_wait … a31_wait", "a31_wait", "fx_cup_fill", "level")]


def test_changed_fraction_counts_the_pixels_that_moved_not_the_mean_over_the_box(tmp_path):
    """Two levels of white milk differ only in the band between them: the mean over the subject's box dilutes it (30 vs 50 mL
    measured 0.020 < 8/255 although plain to the eye), so the pass rule is the fraction of box pixels that changed by > 8/255."""
    from device_video.visibility import CHANGED_FRACTION, changed_fraction
    assert CHANGED_FRACTION == 0.10
    a = np.full((100, 100, 3), 200, np.uint8); b = a.copy(); b[40:60, :, :] = 120          # a 20-row band changes by 80/255
    Image.fromarray(a).save(tmp_path / "a.png"); Image.fromarray(b).save(tmp_path / "b.png")
    assert changed_fraction(tmp_path / "a.png", tmp_path / "b.png", [0, 0, 99, 99]) == pytest.approx(0.20)
    assert changed_fraction(tmp_path / "a.png", tmp_path / "b.png", [0, 40, 99, 59]) == pytest.approx(1.0)
    b[40:60, :, :] = 196                                                                    # a 4/255 change does not count
    Image.fromarray(b).save(tmp_path / "c.png")
    assert changed_fraction(tmp_path / "a.png", tmp_path / "c.png", None) == 0.0


def _pair_pngs(tmp_path):
    a = np.full((20, 20, 3), 200, np.uint8); b = a.copy(); b[5:15, :, :] = 100          # half of the rows change
    Image.fromarray(a).save(tmp_path / "a.png"); Image.fromarray(b).save(tmp_path / "b.png")
    return str(tmp_path / "a.png"), str(tmp_path / "b.png")


def test_save_row_round_trips_and_appends(tmp_path):
    import json
    from tools import effect_diff
    p = tmp_path / "sub" / "effect_diff.json"
    r1 = {"set": "s", "pair": ["s_1_seed37", "s_2_seed37"], "view": "detail", "changed": 0.5, "diff": 0.5, "mean": 0.1, "threshold": 0.1, "ok": True}
    r2 = dict(r1, pair=["s_2_seed37", "s_3_seed37"], changed=0.02, diff=0.02, ok=False)
    effect_diff.save_row(p, r1)
    assert json.loads(p.read_text()) == [r1]
    effect_diff.save_row(p, r2)
    assert json.loads(p.read_text()) == [r1, r2]


def test_cli_save_writes_a_row_and_a_second_call_appends(tmp_path):
    import json, subprocess, sys
    a, b = _pair_pngs(tmp_path)
    tool = "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/effect_diff.py"
    out = tmp_path / "effect_diff.json"
    args = [sys.executable, tool, a, b, "--bbox", "0", "0", "19", "19", "--save", str(out), "--set", "s", "--pair", "s_1_seed37", "s_2_seed37"]
    assert subprocess.run(args).returncode == 0
    assert subprocess.run(args[:-3] + ["--pair", "s_2_seed37", "s_3_seed37"]).returncode == 0
    rows = json.loads(out.read_text())
    assert [r["pair"] for r in rows] == [["s_1_seed37", "s_2_seed37"], ["s_2_seed37", "s_3_seed37"]]
    r = rows[0]
    assert set(r) == {"set", "pair", "view", "changed", "diff", "mean", "threshold", "ok"}
    assert (r["set"], r["view"], r["ok"], r["threshold"]) == ("s", "detail", True, 0.10)
    assert r["changed"] == pytest.approx(0.5) and r["diff"] == r["changed"]


def test_cli_save_needs_set_and_pair_and_still_saves_a_failing_pair(tmp_path):
    import json, subprocess, sys
    a, b = _pair_pngs(tmp_path)
    tool = "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/effect_diff.py"
    out = tmp_path / "e.json"
    assert subprocess.run([sys.executable, tool, a, b, "--save", str(out)], capture_output=True).returncode == 2     # argparse error, nothing written
    assert not out.exists()
    r = subprocess.run([sys.executable, tool, a, a, "--save", str(out), "--set", "s", "--pair", "x", "y"])
    assert r.returncode == 1 and json.loads(out.read_text())[0]["ok"] is False


def test_pour_small_deck_place_and_grinder_cradle_are_probed():
    import importlib.util
    spec = importlib.util.spec_from_file_location("visibility_report", "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/visibility_report.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert m.fill_is_subject("fx_glass_fill", "deck_place")                    # plan 3: the glass is moved onto the top deck to be poured into
    assert m.fill_is_subject("fx_portafilter_grounds", "cradle_rest")          # grind / tamp
    assert not m.fill_is_subject("fx_hopper_fill", "cradle_rest")              # the hopper draining while the grinder runs is not the effect shown


def test_probe_step_stops_at_the_release_when_the_hand_goes_on_to_another_subject():
    """Plan 3 Task 3: the grind-size dial is turned, released, and the same hand goes straight to the grind-amount dial; its first
    retreat comes after that second turn, when the camera frames the other dial. The probe is the release before the next subject;
    a re-grip of the same dial (a two-turn sweep) still waits for the retreat."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("visibility_report", "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/visibility_report.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    st = lambda i, a, h, s: {"id": i, "action": a, "hand": h, "subject": s}
    steps = [st("a12_turn_size", "rotate", "left", "grind_size_grip"), st("a13_release_size", "release", "left", "grind_size_grip"),
             st("a14_look_amount", "look_at", None, "grind_amount_grip"), st("a15_align_amount", "pregrasp", "left", "grind_amount_grip"),
             st("a16_turn_amount", "rotate", "left", "grind_amount_grip"), st("a17_release_amount", "release", "left", "grind_amount_grip"),
             st("a18_left_back", "retreat", "left", None)]
    assert m.probe_step(steps, 0) == "a13_release_size"
    assert m.probe_step(steps, 4) == "a18_left_back"
    two_turns = [st("a05_turn_1", "rotate", "left", "grind_amount_grip"), st("a06_regrip", "release", "left", "grind_amount_grip"),
                 st("a07_pinch", "pregrasp", "left", "grind_amount_grip"), st("a08_turn_2", "rotate", "left", "grind_amount_grip"),
                 st("a09_release", "release", "left", "grind_amount_grip"), st("a10_left_back", "retreat", "left", None)]
    assert m.probe_step(two_turns, 0) == "a10_left_back"
    assert m.fill_is_subject("fx_portafilter_grounds", "tamp_on_basket")      # the tamp is probed on the basket at the portafilter's home


def _vr():
    import importlib.util
    spec = importlib.util.spec_from_file_location("visibility_report", "/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/tools/visibility_report.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def test_the_dosing_cup_grind_is_probed_on_the_scale_not_in_the_cradle():
    """Plan 3 polish ruling: bean_to_cup grinds into the dosing cup standing at the grinder cradle (a22–a23), but the cup's rim sits flush
    under the grinder housing there — no camera pose sees the grounds, so the cradle is out of the visibility set; the fill is probed when
    the camera frames the cup on the scale (or at home), not at the cradle and not when it frames another container."""
    m = _vr()
    assert not m.fill_is_subject("fx_dosing_cup_grounds", "cradle_rest")
    assert m.fill_is_subject("fx_dosing_cup_grounds", "scale_place")
    assert m.fill_is_subject("fx_dosing_cup_grounds", "prop_home.dosing_cup")
    assert not m.fill_is_subject("fx_dosing_cup_grounds", "cup_place")


def test_probe_step_without_a_release_before_the_next_subject_waits_for_lift_off():
    """Plan 3 polish: when the same hand goes on to another subject before any release, the probe is not the step itself (the
    hand still on the subject) but the old after-lift-off search: the next retreat of that hand, else its next release."""
    m = _vr()
    st = lambda i, a, h, s: {"id": i, "action": a, "hand": h, "subject": s}
    steps = [st("a05_pour_jug", "pour", "right", "cup_place"), st("a06_move_jug", "pick_place", "right", "prop_home.jug"),
             st("a07_look", "look_at", None, "cup_place"), st("a08_right_back", "retreat", "right", None)]
    assert m.probe_step(steps, 0) == "a08_right_back"
    no_retreat = [st("a05_pour_jug", "pour", "right", "cup_place"), st("a06_move_jug", "pick_place", "right", "prop_home.jug"),
                  st("a07_release_jug", "release", "right", "prop_home.jug"), st("a08_end", "idle", None, None)]
    assert m.probe_step(no_retreat, 0) == "a07_release_jug"
    alone = [st("a05_pour_jug", "pour", "right", "cup_place"), st("a06_move_jug", "pick_place", "right", "prop_home.jug")]
    assert m.probe_step(alone, 0) == "a05_pour_jug"                       # nothing after lift-off: the step itself


def test_the_gauge_needle_is_probed_where_the_camera_frames_the_gauge():
    """Plan 3 polish: backflush's visible effect is the pressure needle (an `effect` event, no fill): its idle chunks framed at
    `gauge_face` give one `effect` row on the needle's meshes; the needle moving during a shot framed at the cup gives none."""
    m = _vr()
    assert m.PART_OBJECTS["gauge_needle"] == "gauge_needle."
    assert m.effect_is_subject("gauge_needle", "gauge_face")
    assert not m.effect_is_subject("gauge_needle", "cup_place")
    assert not m.effect_is_subject("display", "gauge_face")
    rows = [("a12_backflush_1", "a12_backflush_1", "gauge_needle.", "effect"), ("a13_backflush_1_2", "a13_backflush_1_2", "gauge_needle.", "effect"),
            ("a20_backflush_2", "a20_backflush_2", "gauge_needle.", "effect")]
    assert m.collapse_runs(rows) == [("a12_backflush_1 … a20_backflush_2", "a20_backflush_2", "gauge_needle.", "effect")]


def test_effect_diff_saves_the_measured_view(tmp_path):
    """A set measured on the first-person end frames (grind_mass, 2026-10-21: the close-up holds the empty cradle after `move the portafilter
    back where it was`) records view "ego"; without --view the row keeps "detail"."""
    import json, subprocess, sys
    from pathlib import Path
    import numpy as np
    from PIL import Image
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    Image.fromarray(np.zeros((20, 20, 3), np.uint8)).save(a)
    Image.fromarray(np.full((20, 20, 3), 200, np.uint8)).save(b)
    tool = Path(__file__).resolve().parents[1] / "tools" / "effect_diff.py"
    out = tmp_path / "rows.json"
    for view, extra in (("detail", []), ("ego", ["--view", "ego"])):
        subprocess.run([sys.executable, str(tool), str(a), str(b), "--bbox", "0", "0", "20", "20", "--save", str(out), "--set", "s", "--pair", "r1", "r2", *extra], check=True)
    rows = json.loads(out.read_text())
    assert [r["view"] for r in rows] == ["detail", "ego"] and all(r["ok"] for r in rows)
