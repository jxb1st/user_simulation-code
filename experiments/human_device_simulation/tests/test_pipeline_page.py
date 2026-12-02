"""The Pipeline page's scene-graph exhibits: the stage flow names the graph and the progress record, the two graph drawings, and the
per-command change table (needs no Blender and no run)."""
from device_video import pipeline_page as PP

G0 = {"t": 1.0, "nodes": {"microwave_v2": {"kind": "device", "attrs": {"mode": None, "running": False, "display": "18:00", "cycles_started": 0, "busy": False}},
                          "door": {"kind": "part", "attrs": {"joint": 0.0, "open": 0.0}},
                          "key_a": {"kind": "control", "attrs": {"joint": 0.0, "label": "A"}}, "key_b": {"kind": "control", "attrs": {"joint": 0.0, "label": "B"}},
                          "dial": {"kind": "control", "attrs": {"joint": 0.0, "label": "dial", "level": 0}},
                          "display:main": {"kind": "display", "attrs": {"text": "18:00"}}, "cavity_place": {"kind": "region", "attrs": {}},
                          "bowl": {"kind": "object", "attrs": {}}, "mug": {"kind": "object", "attrs": {"unit": "mL", "capacity": 300, "total": 120}},
                          "water": {"kind": "substance", "attrs": {"words": "water"}},
                          "left_hand": {"kind": "hand", "attrs": {"holds": None, "at": None}}, "right_hand": {"kind": "hand", "attrs": {"holds": None, "at": None}}},
      "edges": [{"type": "at", "from": "bowl", "to": "home", "attrs": {}}, {"type": "at", "from": "mug", "to": "home", "attrs": {}},
                {"type": "contains", "from": "mug", "to": "water", "attrs": {"amount": 120, "unit": "mL"}}]}
G1 = {"t": 20.0, "nodes": {**G0["nodes"], "microwave_v2": {"kind": "device", "attrs": {"mode": "microwave", "running": True, "display": "2:25", "cycles_started": 1, "busy": True}},
                           "dial": {"kind": "control", "attrs": {"joint": 1.45, "label": "dial", "level": 3}},
                           "left_hand": {"kind": "hand", "attrs": {"holds": None, "at": "key_b_face"}}},
      "edges": [{"type": "at", "from": "bowl", "to": "cavity_place", "attrs": {}}, {"type": "at", "from": "mug", "to": "home", "attrs": {}},
                {"type": "contains", "from": "mug", "to": "water", "attrs": {"amount": 120, "unit": "mL"}}]}
SEM = {"actions": [{"text": "open the door", "status": "succeeded", "graph_changes": {"nodes": {"door": {"joint": [0.0, -1.45], "open": [0.0, 1.0]}, "left_hand": {"at": [None, "door_handle"]}}, "edges": {"added": [], "removed": [], "changed": []}}},
                   {"text": "put the bowl inside", "status": "succeeded", "graph_changes": {"nodes": {"left_hand": {"at": ["door_handle", None]}},
                                                                                            "edges": {"added": [{"type": "at", "from": "bowl", "to": "cavity_place", "attrs": {}}], "removed": [{"type": "at", "from": "bowl", "to": "home", "attrs": {}}], "changed": []}}},
                   {"text": "pour water into the mug", "status": "rejected", "graph_changes": {"nodes": {}, "edges": {"added": [], "removed": [], "changed": [{"type": "contains", "from": "mug", "to": "water", "attrs": {"amount": [120, 200]}}]}}},
                   {"text": "press start", "status": "succeeded", "graph_changes": {"nodes": {"microwave_v2": {"running": [False, True], "mode": [None, "microwave"]}}, "edges": {"added": [], "removed": [], "changed": []}}}],
       "scene_graph": {"initial": G0, "final": G1},
       "progress": {"subgoals": [{"id": "loaded", "words": "bowl inside", "when": "once", "all": [{"edge": "at", "from": "bowl", "to": "cavity_place"}], "first_true": {"command": 2, "t_s": 9.0}, "holds_from": None, "true_at_end": True, "satisfied": True}],
                    "success": True, "n_satisfied": 1, "n_subgoals": 1, "t_ref_s": 20.0}}


def test_flow_is_the_semantic_pipeline_with_motion_as_an_afterthought():
    """The pipeline figure (user, 2026-10-28: the semantic pipeline is the point; rendering is not, and the "Page" card is gone): the
    scene card, five stage cards — Sentence, Read, Match, Check, Apply — in plain words, then one muted card for the motion and the
    cameras."""
    html = PP.flow_html()
    assert html.count('class="stage') == 7 and html.count('class="sname"') == 7
    for word in ("Scene", "Sentence", "Read", "Match", "Check", "Apply"):
        assert f"</i>{word}</div>" in html, word
    assert "</i>Page</div>" not in html and "this site" not in html and "<span>sentences</span>" not in html and "<span>videos</span>" not in html
    assert 'class="stage post"' in html and html.index('class="stage post"') > html.index("</i>Apply</div>") and "three cameras" in html
    for jargon in ("stops if", "MIG job", "H200", "scene graph", "IK bake", "proxies", "GPU chunks", "sub-goals", "compile", "regex"):
        assert jargon not in html
    assert "refused" in html


TRACE = {"actions": [
    {"text": "open the microwave door", "family": "open", "status": "succeeded", "args": {"ref": "the microwave door"},
     "grounded": {"target": {"phrase": "the microwave door", "entity": "door", "ok": True}}, "normalized": {"opening": 1.0},
     "steps": ["a02_look_door", "a03_reach_door", "a04_align_door", "a05_pull_door", "a06_release_door"], "t_start": 1.0, "t_end": 6.01, "feedback": "opened door"},
    {"text": "turn the dial to 2:25", "family": "turn", "status": "succeeded", "args": {"ref": "the dial", "to": "2:25"},
     "grounded": {"target": {"phrase": "the dial", "entity": "dial", "ok": True}}, "normalized": {"setting": "2:25", "joint_to_rad": 1.45, "regrips": 1},
     "steps": ["a20_look_dial", "a21_align_dial", "a22_turn_dial_1", "a23_regrip_dial_1", "a24_pinch_dial_1", "a25_turn_dial_2", "a26_release_dial"],
     "t_start": 20.85, "t_end": 25.23, "feedback": "turned dial"},
    {"text": "move the bowl back where it was", "family": "move", "status": "succeeded", "args": {"obj": "the bowl", "back": "back where it was"},
     "grounded": {"object": {"phrase": "the bowl", "entity": "bowl", "ok": True}, "place": {"phrase": "back where it was", "entity": "prop_home.bowl", "ok": True}},
     "normalized": {}, "steps": ["a44_left_back", "a45_look_bowl", "a46_move_bowl"], "t_start": 42.57, "t_end": 49.05, "feedback": "moved bowl"},
    {"text": "set the left knob to level 5", "family": "set", "status": "rejected", "args": {"ref": "the left knob", "value": "level 5"},
     "grounded": {"target": {"phrase": "the left knob", "entity": None, "ok": False, "reason": "ambiguous_reference", "candidates": ["knob_fl", "knob_rl"]}},
     "normalized": {}, "steps": [], "t_start": None, "t_end": None, "feedback": "ambiguous_reference: target 'the left knob': ambiguous_reference; candidates ['knob_fl', 'knob_rl']"},
    {"text": "open the oven door to 60%", "family": "open", "status": "rejected", "args": {"ref": "the oven door", "frac": "60%"},
     "grounded": {"target": {"phrase": "the oven door", "entity": "oven_door", "ok": True}}, "normalized": {}, "steps": [], "t_start": None, "t_end": None,
     "feedback": "precondition_failed: the oven door swings down 0.56 m into the person at this stance (fixed feet)"},
    {"text": "make coffee", "family": "?", "status": "rejected", "args": {}, "grounded": {}, "normalized": {}, "steps": [], "t_start": None, "t_end": None,
     "feedback": "unparsed: not an action sentence I know: 'make coffee'"}],
    "feedback": [
    {"status": "ok", "command": "open the microwave door", "message": "opened the microwave door to 100% with the left hand", "changes": {"microwave door": "closed → open 100%"}},
    {"status": "ok", "command": "turn the dial to 2:25", "message": "turned dial", "changes": {"dial": "0° → 83°", "display": '"P100" → "2:25"', "cycle": "not running → 2:25 set, not started"}},
    {"status": "ok", "command": "move the bowl back where it was", "message": "moved the bowl", "changes": {"bowl": "inside the microwave → on the counter"}},
    {"status": "rejected", "command": "set the left knob to level 5", "code": "ambiguous_reference", "message": "target 'the left knob': ambiguous_reference", "candidates": ["front-left zone knob", "rear-left zone knob"]},
    {"status": "rejected", "command": "open the oven door to 60%", "code": "precondition_failed", "message": "the oven door swings down 0.56 m into the person at this stance (fixed feet)"},
    {"status": "rejected", "command": "make coffee", "code": "unknown_command", "message": "not a command I know; use one of the listed forms"}],
    "progress": {"subgoals": [{"id": "open", "words": "door open", "when": "once", "all": [], "first_true": {"command": 1, "t_s": 6.0}, "holds_from": None, "true_at_end": True, "satisfied": True}],
                 "success": True, "n_satisfied": 1, "n_subgoals": 1, "t_ref_s": 50.0}}


def test_trace_table_reads_matches_checks_and_changes_every_sentence():
    """The example's trace (user, 2026-10-28): one row per sentence with what the semantic pipeline made of it — the primitive and its
    arguments, each phrase and the scene thing it matched, the check, the state change in words, and the motion steps it became.
    A sentence with run times follows the videos like the task blocks' rows."""
    html = PP.trace_table(TRACE)
    head, rows = html.split("<tr")[1], html.split("<tr")[2:]
    for col in ("Sentence", "Read as", "Matched to", "Check", "Changed", "Motion steps"):
        assert f"<th>{col}</th>" in head, col
    assert len(rows) == 6
    r = rows[0]
    assert r.startswith(' class="ok tl-bar" data-seek="1.00" data-end="6.01">') and "open the microwave door" in r and 'title="sub-goal: door open">◆' in r
    assert "<b>open</b>(the microwave door)" in r and "the microwave door → <code>door</code>" in r
    assert '<td class="chk">ok</td>' in r and "microwave door: closed → open 100%" in r and "look · reach · align · pull · release" in r
    assert "<b>turn</b>(the dial, to 2:25)" in rows[1] and "look · align · turn · regrip · pinch · turn · release" in rows[1] and 'display: "P100" → "2:25"' in rows[1]
    assert "<b>move</b>(the bowl, back where it was)" in rows[2] and "the bowl → <code>bowl</code>" in rows[2] and "back where it was → <code>prop_home.bowl</code>" in rows[2]
    assert "left back · look · move" in rows[2]
    # refused sentences: the reason sits in the cell of the stage that stopped them, the later cells are empty
    r3 = rows[3]
    assert r3.startswith(' class="rej">') and "<b>set</b>(the left knob, to level 5)" in r3 and "data-seek" not in r3
    assert '<td class="why">the left knob → ? ambiguous: front-left zone knob or rear-left zone knob</td>' in r3
    assert r3.count("<td>—</td>") == 3                                                       # check, changed, steps
    r4 = rows[4]
    assert "the oven door → <code>oven_door</code>" in r4 and '<td class="why">refused: the oven door swings down 0.56 m into the person at this stance (fixed feet)</td>' in r4
    assert r4.count("<td>—</td>") == 2                                                       # changed, steps
    r5 = rows[5]
    assert '<td class="why">not a command I know; use one of the listed forms</td>' in r5 and r5.count("<td>—</td>") == 4   # match, check, changed, steps


def test_read_as_keeps_the_sentence_order_for_pour():
    a = {"family": "pour", "args": {"src": "the kettle", "dst": "the pot", "qty": "2/5 cup", "substance": "water"}}
    assert PP.read_as(a) == "<b>pour</b>(2/5 cup, of water, from the kettle, into the pot)"


def test_trace_table_can_keep_only_the_refused_sentences():
    html = PP.trace_table(TRACE, only="rejected")
    rows = html.split("<tr")[2:]
    assert len(rows) == 3 and all('class="rej"' in r for r in rows) and "open the microwave door" not in html


def test_graph_svg_draws_every_node_once_with_labelled_edges():
    svg = PP.graph_svg(G0)
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    for nid in ("microwave_v2", "door", "display:main", "cavity_place", "bowl", "mug", "water", "left_hand", "right_hand", "home"):
        assert svg.count(f">{nid}<") == 1, nid
    assert "3 controls" in svg and ">key_a<" not in svg                                    # controls at rest fold into one box
    assert svg.count('class="ge"') == 3 and ">at<" in svg and ">contains 120 mL<" in svg     # one labelled line per edge
    assert svg.count("<path d=\"M") == 3 and "<line" not in svg                                 # elbows through the column gap, never across a box
    assert 'display "18:00"' in svg and "running false" in svg and "capacity 300 mL" in svg and "total 120 mL" in svg


def test_graph_svg_highlights_what_differs_from_the_initial_graph():
    svg = PP.graph_svg(G1, against=G0)
    assert 'class="ga hot">running true<' in svg and 'class="ga hot">mode "microwave"<' in svg and 'class="ga">display "2:25"<' not in svg
    assert 'class="ge hot"' in svg and svg.count('class="ge hot"') == 1                     # the bowl's new at edge
    assert "dial joint 1.45 · level 3" in svg and ">key_a<" not in svg                       # a control that moved is listed by name


def test_changes_table_one_row_per_command_with_attrs_and_edges():
    html = PP.changes_table(SEM)
    rows = html.split("<tr")[2:]
    assert len(rows) == 4 and 'class="ok"' in rows[0] and 'class="rej"' in rows[2]
    assert "door.open 0 → 1" in rows[0] and "door.joint 0 → -1.45" in rows[0] and 'left_hand.at none → "door_handle"' in rows[0]
    assert "+ at(bowl, cavity_place)" in rows[1] and "− at(bowl, home)" in rows[1] and 'title="sub-goal: bowl inside">◆' in rows[1]
    assert "~ contains(mug, water) amount 120 → 200" in rows[2]
    assert "microwave_v2.running false → true" in rows[3] and 'microwave_v2.mode none → "microwave"' in rows[3] and "◆" not in rows[3]


def test_graph_block_puts_both_graphs_before_the_table():
    html = PP.graph_block(SEM)
    assert html.count("<svg") == 2 and "before the first command · 1.0 s" in html and "after the last command · 20.0 s" in html
    assert html.index("</svg>") < html.index('<table class="acttable changes">')
