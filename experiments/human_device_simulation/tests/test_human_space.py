"""The human asset's action space (user, 2026-11-03): config/human_actions.yaml, the examples cut from the published runs, and the
Human section of the Action space page."""
import json

from device_video import human_space as HS

EXECUTOR_ACTIONS = {"idle", "look_at", "reach", "pregrasp", "retreat", "release", "press", "pull", "push", "rotate", "pick_place",
                    "pour", "use_tool", "handle_prop"}          # motion.py: one act_<id> each (attach is internal to pick_place)


def test_config_lists_every_executor_action_once_with_args_meaning_mechanism_and_view():
    acts = HS.load_actions()
    ids = [a["id"] for a in acts["primitives"]]
    assert set(ids) == EXECUTOR_ACTIONS and len(ids) == len(set(ids))
    for a in acts["primitives"]:
        assert a["group"] in HS.GROUP_COLORS, a["id"]
        assert a["mechanism"] in ("kinematic", "assisted_grasp", "contact_dynamics") and a["view"] in ("external", "ego", "detail")
        assert a["args"] and all(len(x) == 1 for x in a["args"]) and "→" in a["meaning"]
    assert HS.signature(next(a for a in acts["primitives"] if a["id"] == "reach")) == "reach(hand, target, grip, standoff_m)"
    assert acts["asset"]["hands"] == 2 and any("feet fixed" in f for f in acts["asset"]["facts"])


def _run(tmp_path, rid, pid, device, steps):
    d = tmp_path / rid; d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"run_id": rid, "sequence_id": pid, "device_id": device}))
    lines = [json.dumps({"source": "planned", "type": "step", "id": sid, "action": act, "t_start": t0, "t_end": t1, "hand": "right", "target": "x"}) for sid, act, t0, t1 in steps]
    lines.append(json.dumps({"type": "contact", "t": 1.0}))
    (d / "events.jsonl").write_text("\n".join(lines) + "\n")
    return d, json.loads((d / "manifest.json").read_text())


def test_examples_take_a_median_duration_step_of_each_action_from_the_coffee_runs_first(tmp_path):
    runs = {"mw": _run(tmp_path, "mw_seed37", "mw", "microwave_v2", [("a1", "press", 1.0, 3.0), ("a2", "reach", 0.0, 1.0)]),
            "cf": _run(tmp_path, "cf_seed37", "cf", "coffee_machine", [("b1", "press", 5.0, 5.4), ("b2", "press", 6.0, 6.9), ("b3", "press", 7.0, 17.0)])}
    ex = HS.examples(HS.load_actions(), runs)
    assert ex["press"] == {"run_id": "cf_seed37", "pid": "cf", "step": "b2", "t0": 6.0, "t1": 6.9, "n_steps": 4, "n_runs": 2}   # not the 10 s outlier, not the microwave
    assert ex["reach"]["run_id"] == "mw_seed37" and ex["reach"]["n_steps"] == 1 and ex["pour"] is None


def test_section_has_the_facts_one_row_and_one_clip_per_primitive(tmp_path):
    acts = HS.load_actions()
    runs = {"cf": _run(tmp_path, "cf_seed37", "cf", "coffee_machine", [("b2", "press", 6.0, 6.9)])}
    eps = {"cf_seed37": {"views": {"external": {"src": "media/cf_seed37/external.mp4"},
                                   "detail": {"src": "media/cf_seed37/detail.mp4", "poster": "media/cf_seed37/detail_poster.png"}}}}
    html = HS.section_html(acts, HS.examples(acts, runs), eps)
    assert html.startswith('<section class="dspace" id="space-human">') and "<h2>Human" in html and "2 hands" in html and "feet fixed" in html
    assert "<h3>Primitives</h3>" in html and html.count('class="cmd"') == 14 and "reach(hand, target, grip, standoff_m)" in html
    assert html.count("<figure class=\"hclip") == 14 and html.count('class="hclip novid"') == 13
    assert 'src="media/cf_seed37/detail.mp4#t=6.00,6.90"' in html and 'poster="media/cf_seed37/detail_poster.png"' in html
    assert "<b>press</b>" in html and "cf · b2 · 6.0–6.9 s" in html and "1 step in 1 run" in html
    assert "<p" not in html                                                   # no prose: facts, rows, clips
