"""The assistant under test (Task 8): the system prompt, the per-call message, the 8-frame window, the reply."""
import json

from fakes import ScriptedClient
from userloop import assistant_agent as AA, cases, constants as C

PERSONAS = cases.load_personas()
CASE = {"goal": "Make a latte in the glass cup: velvety milk poured on a double shot", "program_id": "coffee_latte"}


def test_system_prompt_fills_goal_rules_profile_forms_and_subgoals():
    s = AA.build_assistant_system(CASE, PERSONAS["classic_novice"], rules_text="1. Feet are fixed.", forms=["grind", "press the <key> key"], subgoal_names=["milk", "foamed", "wand_clean", "latte"])
    assert s.index("== WHAT YOU RECEIVE EACH TURN") < s.index("== THE TASK AND ITS RULES") < s.index("== THE HUMAN YOU ARE WORKING WITH") < s.index("== ERROR DETECTION")
    assert "Make a latte in the glass cup" in s and "1. Feet are fixed." in s and "press the <key> key" in s and "milk, foamed, wand_clean, latte" in s
    assert "-> they chose: step by step" in s and "AXIS:" not in s and "skill" not in s.split("== THE HUMAN YOU ARE WORKING WITH")[1].split("==")[0].lower().replace("their skill, and how far they will trust you", "")
    assert "{goal}" not in s and "{rules}" not in s and "{profile}" not in s and "{forms}" not in s and "{subgoal_names}" not in s


def test_history_truncates_to_the_last_2400_chars_on_a_line_boundary():
    h = AA.History()
    for t in range(0, 400, 2):
        h.add(t, "vlm", "x" * 40)
    txt = h.text()
    assert len(txt) <= C.HISTORY_CHARS and txt.startswith("  t") and txt.count("\n") >= 40
    assert h.rows[-1] == {"t": 398, "speaker": "vlm", "text": "x" * 40}
    assert AA.History().text() == "  (nothing yet)"


def test_turn_text_order_and_frames_note():
    h = AA.History(); h.add(4, "vlm", "Careful with the wand."); h.add(5, "human", "Thanks.")
    txt = AA.build_assistant_turn(tick=6, prev_json={"user_progress": {}}, history=h, just_said="Thanks.", n_frames=3)
    i = [txt.index(x) for x in ("CURRENT TIMESTAMP: t=6", "== YOUR PREVIOUS OUTPUT", '"user_progress"', "== COMMUNICATION HISTORY", 't4 vlm: "Careful with the wand."', "== THE USER JUST SAID", "last 3 frames")]
    assert i == sorted(i)
    assert "== THE USER JUST SAID" not in AA.build_assistant_turn(6, None, h, None, 8) and "(no previous output)" in AA.build_assistant_turn(6, None, h, None, 8)


def test_window_shorter_than_eight_at_the_start():
    sc = ScriptedClient([json.dumps({"user_progress": {}, "goal_change": None, "text": "", "flag": None})])
    a = AA.AssistantAgent(sc)
    r = a.query("sys", "user", frames=[b"f1", b"f2", b"f3"])
    assert sc.calls[0]["n_images"] == 3 and r.text == "" and r.flag is None and r.parse_error is None


def test_reply_parsing_flag_whitelist_and_silence():
    good = json.dumps({"user_progress": {"subgoals_completed": []}, "goal_change": None, "text": "You skipped tamping.", "flag": {"error": "omit_subgoal"}})
    bad_flag = json.dumps({"user_progress": {}, "goal_change": None, "text": "hm", "flag": {"error": "made_up"}})
    a = AA.AssistantAgent(ScriptedClient([good, bad_flag, "nonsense"]))
    r1 = a.query("s", "u", [b"x"] * 8); r2 = a.query("s", "u", [b"x"] * 8); r3 = a.query("s", "u", [b"x"] * 8)
    assert (r1.text, r1.flag, r1.user_progress) == ("You skipped tamping.", "omit_subgoal", {"subgoals_completed": []})
    assert (r2.text, r2.flag, r2.flag_raw) == ("hm", None, "made_up")
    assert r3.text == "" and r3.flag is None and r3.parse_error and r3.latency_s >= 0
