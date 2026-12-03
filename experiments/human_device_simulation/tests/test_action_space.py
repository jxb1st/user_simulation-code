"""The model-facing action space and the session (ACTION_SPACE.md Sec. 9): one generated command list per device, the
feedback contract per command, the state line, and the equivalence of a session with a program (CPU only; built scenes)."""
import glob
from pathlib import Path

import pytest

from device_video.semantic.action_space import COMMANDS, UNAVAILABLE, all_templates, device_action_space, humanize, render_text, template_slots, write_space
from device_video.semantic.program import expand_program, initial_state_of, load_program, write_sequence
from device_video.semantic.session import Session

ROOT = Path(__file__).resolve().parents[1]
SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
SEMANTIC = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_induction_range" / "scene.json").exists(), reason="scenes not built")


@pytest.fixture(scope="module")
def spaces():
    out = {}
    for scene in ("microwave_v2", "coffee_machine", "induction_range", "printer", "microwave"):
        s = Session(scene)
        out[scene] = (s, s.space)
    return out


def _available(space):
    return {k for k, f in space["families"].items() if f["available"]}


@needs_scenes
def test_each_device_has_its_own_command_list(spaces):
    """Different assets expose different families and domains (IVG Table 16: one action list per environment)."""
    assert _available(spaces["microwave_v2"][1]) == {"press", "turn", "set", "open", "close", "move", "wait", "look_at"}
    assert _available(spaces["printer"][1]) == {"press", "open", "close", "move", "wait", "look_at"}          # no knob: turn and set are unavailable
    assert _available(spaces["induction_range"][1]) == {"press", "turn", "set", "move", "wait", "look_at"}   # every part is blocked at this stance
    assert _available(spaces["coffee_machine"][1]) >= {"press", "turn", "open", "close", "move", "pour", "add", "wait", "look_at", "read"}   # the station pours and reads; its own 17 primitives (minimal-actions re-cut)
    rng = spaces["induction_range"][1]["families"]
    assert rng["open"]["reason"] == "3 movable parts, none usable at this stance" and rng["open"]["slots"] == []
    assert [b.split(":")[0] for b in rng["open"]["blocked"]] == ["oven door", "storage drawer", "oven rack"] and "swings down" in rng["open"]["blocked"][0]
    assert rng["close"]["blocked"] == rng["open"]["blocked"]
    rs = dict(rng["set"]["slots"])
    assert "oven" in rs["<setting>"] and "25 °F" in rs["<setting>"] and "the oven" in rs["<control, zone or device>"]
    assert dict(rng["turn"]["slots"])["<setting>"].startswith("front-left zone knob, rear-left zone knob, front-right zone knob, rear-right zone knob: a level 0–9")
    mw = spaces["microwave_v2"][1]
    assert mw["references"]["keys_by_row"][-1] == ["Stop / Eco", "Select", "+30s / Start"]
    mt = dict(mw["families"]["turn"]["slots"])
    assert list(mt) == ["<knob or dial>", "<setting>", "<angle>"] and mt["<knob or dial>"] == "dial" and "Power Defrost" in mt["<setting>"]
    assert "inside the microwave" in dict(mw["families"]["move"]["slots"])["<place>"]
    assert [x[0] for x in mw["families"]["press"]["slots"]] == ["<key>", "<N>", "<seconds>"]
    assert mw["families"]["press"]["slots"][1] == ["<N>", "a count: twice, three times, 5 times"] and mw["families"]["press"]["slots"][0][1].startswith("Auto Cook, Healthy Cook")
    assert mw["families"]["look_at"]["slots"] == [["<thing>", "anything listed: a key, knob, part, place or object"]]
    assert dict(mw["families"]["open"]["slots"])["<part>"] == "microwave door (swings open to 83°)"
    assert spaces["printer"][1]["families"]["turn"]["slots"] == []                                   # unavailable: no slot lines
    for scene, (_, space) in spaces.items():                                                           # every <...> of every available family is explained, in order
        for f in space["families"].values():
            if f["available"]:
                assert [x[0] for x in f["slots"]] == template_slots(f["templates"]), (scene, f["templates"])
    coffee = spaces["coffee_machine"][1]
    assert "under the group head" in coffee["references"]["places"] and "on the portafilter" in coffee["references"]["places"]
    assert {p["name"] for p in coffee["references"]["parts"]} == {"steam wand", "drip tray", "water tank"}       # the hopper lid is a lift-off prop since plan 2 Task 4
    for scene, (_, space) in spaces.items():
        assert set(space["unavailable"]) == set(UNAVAILABLE)
        if "family_set" in space:                                     # the coffee machine's own set (minimal-actions re-cut): 17 primitives, `set` and `go_to` dropped
            assert len(space["families"]) == 26 and set(space["families"]) >= {"look_at", "read", "wait", "press", "turn", "open", "close", "move", "pour", "add"}
        else:
            assert set(space["families"]) == set(COMMANDS)
        assert space["rules"][0].startswith("Feet are fixed")


@needs_scenes
def test_vocabulary_text_names_no_internal_ids(spaces):
    for scene, (s, space) in spaces.items():
        text = s.vocabulary()
        assert text == render_text(space)
        for bad in ("key_", "btn_", "cavity_place", "prop_home", "zone_fl", "_face", "paper_stack_desk", "robocasa"):
            assert bad not in text, (scene, bad)
        assert text.index("TASK REQUIREMENTS AND ENVIRONMENT RULES") < text.index("SEMANTIC ACTION VOCABULARY AND GROUNDING INSTRUCTIONS")
        assert "  task: none given for this session\n  rules:\n      1. Feet are fixed" in text and "  NOT AVAILABLE HERE" in text and "  REFERENCES" in text
    assert '"the key under Auto Cook"' in spaces["microwave_v2"][0].vocabulary()
    mw = spaces["microwave_v2"][0].vocabulary()
    assert "          press <key>  |  press <key> <N> times  |  hold <key> for <seconds> s\n          <key> — Auto Cook, Healthy Cook" in mw
    assert "\n          <N> — a count: twice, three times, 5 times\n          <seconds> — a hold time from 0.05 to 5 s" in mw
    assert "          open <part>  |  open <part> to <fraction>\n          <part> — microwave door (swings open to 83°)\n          <fraction> — how far: 50%, halfway, a quarter, 0.6, fully" in mw
    assert '"the front-left zone knob"' in spaces["induction_range"][0].vocabulary()


@needs_scenes
def test_feedback_contract(spaces):
    s = Session("microwave_v2")
    fb = s.step("make a latte")
    assert fb["status"] == "rejected" and fb["code"] == "unknown_command" and fb["commands"] == all_templates()
    fb = s.step("press the key")
    assert fb["code"] == "ambiguous_reference" and "Grill" in fb["candidates"] and "key_" not in fb["message"]
    fb = s.step("move the bowl inside the microwave")
    assert fb["code"] == "precondition_failed" and fb["message"] == "the microwave door is closed; open it first" and "candidates" not in fb
    fb = s.step("open the microwave door to 150%")
    assert fb["code"] == "unsupported_value"
    assert s.state_text().startswith("t 1.0 s · microwave door closed")
    fb = s.step("open the microwave door fully")
    assert fb["status"] == "ok" and fb["changes"]["microwave door"] == "closed → open 100%" and fb["elapsed_s"] > 0 and fb["hand"] == "left"
    fb = s.step("move the bowl inside the microwave")
    assert fb["status"] == "ok" and fb["changes"]["bowl"] == "on the counter → inside the microwave"
    fb = s.step("close the door I just opened")
    assert fb["status"] == "ok" and fb["changes"]["microwave door"] == "open 100% → closed"
    fb = s.step("press the Microwave key")
    assert fb["changes"] == {"display": '"18:00" → "P100"', "mode": "none → microwave"}
    fb = s.step("turn the dial to 1:30")
    assert fb["changes"]["display"] == '"P100" → "1:30"' and "cycle" in fb["changes"]
    fb = s.step("press the second key from the left in the bottom row")
    assert fb["message"].startswith("pressed Select")
    fb = s.step("press the +30s / Start key")
    assert fb["changes"]["cycle"] == "1:30 set, not started → running, 1:30 left"
    fb = s.step("wait 2 seconds")
    assert "running:" in fb["message"] and "fx_" not in fb["message"] and "[" not in fb["message"]
    assert "bowl inside the microwave" in s.state_text() and "hands empty" in s.state_text()
    assert len(s.feedback) == len(s.results) == len(s.commands) == 12


@needs_scenes
def test_loading_needs_the_door_open():
    s = Session("microwave")
    assert s.step("open the microwave door to 30%")["status"] == "ok"
    fb = s.step("move the bowl inside the microwave")
    assert fb["code"] == "precondition_failed" and "only 30% open" in fb["message"]
    assert s.step("open the microwave door to 85%")["status"] == "ok"
    assert s.step("move the bowl inside the microwave")["status"] == "ok"
    assert s.step("close the microwave door")["status"] == "ok"
    fb = s.step("move the bowl back where it was")
    assert fb["code"] == "precondition_failed" and "closed" in fb["message"]


@needs_scenes
def test_humanize_replaces_ids_with_names(spaces):
    g = spaces["coffee_machine"][0].graph
    assert humanize("moved portafilter to cradle_rest; device {'x': 1}", g) == "moved the portafilter to the grinder cradle"
    assert humanize("btn_two_cup is a key", g) == "2 CUP is a key"
    g = spaces["microwave_v2"][0].graph
    assert humanize("mug already occupies cavity_place", g) == "the mug already occupies the turntable"
    assert humanize("prop_home.bowl", g) == "the bowl's place on the counter"
    assert humanize("target 'the door fully': no entity named 'microwave door fully'; door is a part", g) == "target 'the door fully': no entity named 'microwave door fully'; the microwave door is a part"


@needs_scenes
def test_session_equals_program_expansion(tmp_path):
    """A program run through a session yields the sequence file the executor already baked (microwave_v2_cook)."""
    prog = load_program(ROOT / "config" / "programs" / "microwave_v2_cook.yaml")
    seq, results, graph, state, header = expand_program(prog)
    new = write_sequence(seq, header, tmp_path / "sequence.yaml").read_text()
    stored = SEMANTIC / "microwave_v2_cook" / "sequence.yaml"
    if stored.exists():
        assert new == stored.read_text()
    assert len(results) == 10 and all(r.status == "planned" for r in results) and seq["steps"][0]["id"] == "a01_settle" and seq["steps"][-1]["id"].endswith("_end")


COVERAGE_FILES = sorted(glob.glob(str(ROOT / "config" / "programs" / "space_*.yaml")))       # the coffee machine's coverage is its task corpus (below)


@needs_scenes
@pytest.mark.parametrize("f", COVERAGE_FILES)
def test_coverage_programs_use_every_available_family_and_are_all_accepted(f):
    """config/programs/space_<scene>.yaml: one command per available family of that device, written in the printed form."""
    assert len(COVERAGE_FILES) == 4 and not any(p.endswith("space_coffee_machine.yaml") for p in COVERAGE_FILES)
    prog = load_program(f)
    s = Session(prog["scene"])
    fbs = [s.step(a) for a in prog["actions"]]
    assert all(fb["status"] == "ok" for fb in fbs), [(fb["command"], fb.get("message")) for fb in fbs if fb["status"] != "ok"]
    used = {fb["family"] for fb in fbs}
    expected = _available(s.space) - {"look_at"}
    assert expected <= used, (prog["program_id"], expected - used)
    s.finish()
    seq, _ = s.sequence(prog["program_id"])
    assert 20 < s.ex.t < 150 and len(seq["steps"]) > 10


@needs_scenes
def test_coffee_coverage_comes_from_the_corpus_family_matrix(spaces):
    """The coffee machine (minimal-actions plan Task 8): its 40 corpus programs use every one of its 17 primitives; the matrix rows are the
    space's families in set order."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from coffee_coverage import family_matrix
    m = family_matrix()
    fams = spaces["coffee_machine"][1]["families"]
    assert list(m) == list(fams) and len(m) == 26
    assert all(len(ids) >= 1 for ids in m.values()) and {"press", "move", "pour", "add", "wait", "read", "grind"} <= set(m)


@needs_scenes
def test_space_page_coffee_section_is_primitives_only(spaces):
    """The coffee section of the Action space page after the user's cuts of 2026-10-28: the primitives (the commands, with the clips)
    and the model's text block — no alias section, no procedure library (procedures are a corpus-writing device, not part of the
    model-facing action space), no matrices, no diversity table, no explanatory paragraph."""
    import json
    from device_video import space_page
    from device_video.paths import load_project_config, outputs_dir
    space = spaces["coffee_machine"][1]
    doc = json.loads((outputs_dir(load_project_config()) / "semantic" / "coffee_coverage.json").read_text())
    html = space_page.set_section_html("coffee_machine", space, doc)
    assert "Three layers" not in html
    assert "<h3>Primitives</h3>" in html and html.count('class="cmd"') == 26 and '<details class="vocab">' in html
    assert "26 primitives (19 coffee + 7 generic)" in html and "aliases" not in html and "procedures" not in html
    assert "<h3>Aliases</h3>" not in html and "<h3>Procedures</h3>" not in html and '<details class="proc">' not in html
    assert "× task" not in html and '<table class="fmatrix">' not in html and "<h3>Diversity</h3>" not in html and "entropy" not in html


@needs_scenes
def test_space_page_commands_from_the_generated_records(spaces, tmp_path):
    """The Action space page is built from the stored action-space records: command rows only for available families,
    unavailable ones named with their reason, no internal id in the model-facing text, and the tab thumbnail."""
    from device_video import catalog, space_page
    recs = {scene: space for scene, (_, space) in spaces.items()}
    cmds = space_page.commands_html(recs["printer"])
    assert cmds.count('class="cmd"') == 6 and "Not on this device: turn" in cmds
    assert cmds.count('class="cph"') == 10 and '<div class="cph"><b>&lt;N&gt;</b> a count: twice, three times, 5 times</div>' in cmds
    rng_cmds = space_page.commands_html(recs["induction_range"])
    assert "open / close (3 movable parts, none usable at this stance: oven door: the oven door swings down" in rng_cmds
    assert "Not on this device: turn / set" not in rng_cmds and "Not on this device: open / close" in rng_cmds
    for bad in ("key_", "btn_", "cavity_place", "prop_home"):
        assert bad not in cmds
    v = space_page.vocab_html(recs["microwave_v2"], "Heat the bowl for 1:30")
    assert v.count('class="vl vh"') == 3 + 4 and '<b>press</b> — push a key' in v and '<b>go to</b> — feet are fixed' in v and "task: Heat the bowl for 1:30" in v
    assert v.count('class="vl vb"') == len(recs["microwave_v2"]["rules"]) and "1. Feet are fixed" in v and "&lt;key&gt;" in v
    assert 'style="--i:10"><b>&lt;N&gt;</b> — a count: twice, three times, 5 times' in v and v.count("<b>&lt;") == 15
    v = space_page.vocab_html(recs["induction_range"])
    assert '<b>open / close</b> — 3 movable parts, none usable at this stance' in v and 'style="--i:10">oven door: the oven door swings down' in v
    assert catalog._is_sweep("space_printer") and not catalog._is_sweep("printer_use")
    space_page.tab_png(tmp_path / "space.png", recs)
    assert (tmp_path / "space.png").stat().st_size > 500


@needs_scenes
def test_prompt_follows_the_paper_skeleton():
    """Session.prompt = IVG App. J.5 sections 1–4 around our block, state line, queue, feedback and conversation."""
    s = Session("microwave_v2")
    p = s.prompt("Heat the bowl for 1:30", queue=["open the microwave door", "move the bowl inside the microwave"])
    heads = ["1. ROLE AND TASK", "2. PERSONA AND ENVIRONMENT", "TASK REQUIREMENTS AND ENVIRONMENT RULES",
             "SEMANTIC ACTION VOCABULARY AND GROUNDING INSTRUCTIONS", "3. CURRENT PRIVATE STATE", "4. RESPONSE"]
    assert [p.index(h) for h in heads] == sorted(p.index(h) for h in heads)
    assert "  task: Heat the bowl for 1:30" in p and "  persona: none given" in p
    assert "  state: t 1.0 s · microwave door closed" in p and "      1. open the microwave door\n      2. move the bowl inside the microwave" in p
    assert "  past actions and feedback:\n      none yet" in p and "  conversation with the assistant:\n      none yet" in p
    s.step("move the bowl inside the microwave"); s.step("open the microwave door"); s.step("press the key")
    p = s.prompt("Heat the bowl for 1:30", persona="in a hurry, trusts the assistant", conversation=[("assistant", "Open the door first.")])
    assert "  persona: in a hurry, trusts the assistant" in p and "      assistant: Open the door first." in p and "      empty" in p
    assert "1. rejected (precondition_failed)  move the bowl inside the microwave  →  the microwave door is closed; open it first" in p
    assert "2. ok  open the microwave door  →  microwave door closed → open 100%" in p
    assert "3. rejected (ambiguous_reference)  press the key  →" in p and "candidates: " in p
    for bad in ("key_", "btn_", "cavity_place", "prop_home"):
        assert bad not in p



@needs_scenes
def test_grounding_blocks_on_the_space_page(tmp_path):
    """The Action space page shows the grounding model's calls per coverage run (one collapsible line per referring expression
    with the exact prompt and answer) and the prompt template with its placeholders bold."""
    import json
    from device_video import space_page
    from device_video.semantic.program import ground_eval

    class Client:
        model = "fake-grounder"

        def complete(self, prompt):
            return '{"entity": "door", "candidates": [], "reason": "the only part"}'

    ground_eval(programs=["fam_open_037"], client=Client(), out_dir=tmp_path / "sem", results_dir=tmp_path / "res", date="2026-10-17", cache_dir=tmp_path / "cache")
    grec = space_page.grounding_record({"sequence": str(tmp_path / "sem" / "fam_open_037" / "sequence.yaml")})
    html = space_page.grounding_html(grec)
    assert html.count('<details class="gcall">') == 2 and html.count("= rules") == 2 and "≠" not in html
    assert "fake-grounder resolved the 2 referring expressions of this run: 2 agree" in html and "3/3 commands end in the same status" in html
    assert html.count("Answer with JSON only") == 2 and "the microwave door" in html and 'class="vl vh">Expression:' in html
    assert "<b>microwave door</b> <span class=\"mono small\">door</span>" in html and "command: <b>open the microwave door" in html
    t = space_page.template_html()
    assert "<b>{phrase}</b>" in t and "<b>{entities}</b>" in t and "{{" not in t and "id or null" in t and "<b>{" + '"' not in t
    with pytest.raises(FileNotFoundError, match="ground-eval"):
        space_page.grounding_record({"sequence": str(tmp_path / "nothing" / "sequence.yaml")})


@needs_scenes
def test_pour_and_add_in_the_text_block_and_on_the_page(spaces):
    """The coffee station's text block lists the containers with their contents under REFERENCES, the pour / add rows carry their three
    slots, the family meanings no longer say "not in this executor", and the page shows one command row per family of the station's own set (35 + the generic ten)."""
    from device_video import space_page
    from device_video.semantic.families import FAMILIES
    coffee = spaces["coffee_machine"][1]
    text = render_text(coffee)
    assert "      containers: " in text and "the cup (empty)" in text and "the hopper (60 g of beans)" in text and "the milk carton (1000 mL of milk)" in text
    assert "a container by its name (\"the jug\", \"the hopper\", \"the water tank\")" in text
    assert "      pour — " in text and "          <pourqty> — an amount with its unit" in text and "          <substance> — beans, grounds, water, milk, ice" in text
    assert "          also: dose the portafilter from the dosing cup" in text                      # an alias is listed under its primitive
    assert "not in this executor" not in FAMILIES["pour"][1] and "not in this executor" not in FAMILIES["add"][1]
    assert space_page.commands_html(coffee).count('class="cmd"') == 26
    for bad in ("key_", "btn_", "cavity_place", "prop_home", "_fill", "fx_"):
        assert bad not in text


def test_space_page_head_is_the_grounding_prompt_only():
    """The Action space page opens on the grounding-prompt heading (closed): the lead paragraph (2026-10-27) and the statistics tiles
    (devices, family slots, commands issued, accepted, succeeded, presses, videos; 2026-10-28) were removed by the user."""
    from device_video import space_page
    h = space_page.head_html("gemini-3.8-flash")
    assert h.startswith("<h2>The grounding prompt</h2><details class=\"vocab\"><summary>") and "gemini-3.8-flash" in h
    assert 'class="tiles"' not in h and 'class="lead"' not in h
    assert not hasattr(space_page, "device_count")


def test_coverage_sections_fold_by_default_and_the_grounding_prompt_is_closed():
    """Action space page (user, 2026-10-27): everything but the coffee machine's section is hidden until clicked — each coverage-run
    device folds under its header, the grounding prompt starts closed; the own-set section (set_section_html) stays a plain open section."""
    from device_video import space_page
    f = space_page.fold_html('<div class="dhead"><h2>Printer</h2></div>', "<h3>Commands</h3>")
    assert f.startswith('<details class="devfold"><summary><div class="dhead"><h2>Printer</h2></div>') and f.endswith("<h3>Commands</h3></details>")
    assert " open" not in f and 'class="fold"' in f
    g = space_page.grounding_prompt_html("gemini-3.8-flash")
    assert g.startswith('<details class="vocab"><summary>The template every grounding call fills') and "gemini-3.8-flash" in g and " open" not in g[:60]


def test_space_page_refuses_a_record_missing_a_family(tmp_path):
    """A stored record written before a family existed (pour and add predate 2026-10-18 on the other scenes) is refused with the
    command that refreshes it, instead of a KeyError deep in the tab thumbnail."""
    import json
    from device_video import space_page
    rec = {"scene": "microwave_v2", "device": "microwave_v2",
           "families": {f: {"available": True} for f in space_page.FAMILY_COLORS if f not in ("pour", "add")}}
    p = tmp_path / "microwave_v2.json"
    p.write_text(json.dumps(rec))
    with pytest.raises(ValueError, match=r"pour, add.*semantic space --scene microwave_v2"):
        space_page._space_of({"program_id": "space_microwave_v2", "action_space": str(p)})


@needs_scenes
@pytest.mark.parametrize("pid", ["coffee_iced_americano", "microwave_v2_cook"])
def test_turn1_prompt_is_byte_identical_after_the_state_line_reads_the_graph(pid):
    prog = load_program(ROOT / "config" / "programs" / f"{pid}.yaml")
    s = Session(prog["scene"], prog.get("seed", 37), initial_state=initial_state_of(prog))        # start_state (the corpus iced americano starts with the glass on the deck)
    assert s.prompt(prog.get("goal"), queue=prog["actions"]) == (SEMANTIC / pid / "prompt_turn1.txt").read_text()


@needs_scenes
def test_coffee_space_lists_its_own_families_and_others_keep_the_generic_ten():
    s = Session("coffee_machine")
    fams = list(s.space["families"])
    assert len(fams) == 26 and fams[:2] == ["look_at", "read"] and "grind" in fams and s.space["family_set"] == "coffee_machine"
    assert [a["id"] for a in s.space["aliases"]][:2] == ["power", "select_filter"]
    assert any("grind" in t for t in s.space["families"]["grind"]["templates"])
    p = Session("microwave_v2")
    assert len(p.space["families"]) == 10 and "family_set" not in p.space


@needs_scenes
def test_space_page_accepts_a_device_with_its_own_set(tmp_path):
    from device_video import space_page
    s = Session("coffee_machine"); md, js = write_space(s.space, tmp_path)
    assert space_page._space_of({"action_space": str(js)})["family_set"] == "coffee_machine"


@needs_scenes
def test_rejection_lists_the_forms_of_the_devices_own_set():
    fb = Session("coffee_machine").step("frobnicate the widget")
    assert fb["status"] == "rejected" and any("grind" in t for t in fb["commands"])
    assert Session("microwave_v2").step("frobnicate the widget")["commands"] == all_templates()


def test_matrix_marks_rendered_and_cpu_only_tasks():
    """The coffee section's family × task matrix (plan 3 Task 6): ● a rendered task uses the family, ○ a CPU-only one."""
    from device_video import space_page
    html = space_page.matrix_html({"grind": ["coffee_latte"], "stop": ["coffee_program_shot"]}, rendered={"coffee_latte"})
    rows = html.split("<tbody>")[1].split("</tbody>")[0].split("<tr")[1:]
    assert len(rows) == 2 and "grind" in rows[0] and "stop" in rows[1]
    assert rows[0].count("●") == 1 and "○" not in rows[0] and rows[1].count("○") == 1 and "●" not in rows[1]


def test_matrix_names_the_sweep_sets_of_a_family_no_task_uses():
    from device_video import space_page
    html = space_page.matrix_html({"grind": ["latte"], "open": [], "close": []}, rendered=set(), tasks=["latte"], sweeps={"wand_angle": ["open", "wait"]})
    rows = html.split("<tbody>")[1].split("</tbody>")[0].split("<tr")[1:]
    assert "sweeps only: wand angle" in rows[1] and "sweeps only" not in rows[2] and "no corpus task" in rows[2]


def test_repeated_slot_text_is_listed_once():
    from device_video import space_page
    long = "a named thing of the scene: " + "x" * 200
    space = {"families": {f"f{i}": {"available": True, "templates": [f"do <ref> {i}"], "slots": [["<ref>", long]], "meaning": "m"} for i in range(4)}}
    space["families"]["g"] = {"available": True, "templates": ["g <qty>"], "slots": [["<qty>", "an amount"]], "meaning": "m"}
    short, refs = space_page.collapse_repeated_slots(space)
    assert refs == {"<ref>": long} and all(f["slots"][0][1] != long for k, f in short["families"].items())
    assert short["families"]["g"]["slots"] == [["<qty>", "an amount"]] and space["families"]["f0"]["slots"][0][1] == long    # the record is not changed
