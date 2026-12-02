"""The simulated user (Task 6): IVG's context in order, the reply contract, plan updates."""
import json

from fakes import ScriptedClient
from userloop import cases, prompts
from userloop import user_agent as UA

PERSONAS = cases.load_personas()
FORMS = ["grind", "tamp the grounds <pressure>", "press the <key> key"]
STEPS = ["milk: 150 mL of milk in the jug", "foamed: milk steamed until velvety"]
STAY_TEXT = "Stay in character. Output your reply JSON now."
CASE = {"goal": "Make a latte in the glass cup: velvety milk poured on a double shot", "program_id": "coffee_latte"}


def test_system_prompt_has_sections_persona_rules_forms_and_abilities_by_skill():
    base = UA.build_user_system(CASE, PERSONAS["baseline"], rules_text="1. Feet are fixed.", forms=FORMS, step_names=STEPS)
    assert base.index("== YOUR PERSONA") < base.index("== THE ORDER") < base.index("== THE COFFEE BAR AND ITS RULES") < base.index("== WHAT YOUR BODY CAN DO")
    assert "AXIS: YOUR SKILL AT THE COFFEE BAR — level 2 of 3" in base and "1. Feet are fixed." in base and "tamp the grounds <pressure>" in base and "milk: 150 mL" in base
    assert prompts.load("abilities_high").strip()[:40] in base and "DO NOT IMAGINE ANY ACTION" in base
    nov = UA.build_user_system(CASE, PERSONAS["classic_novice"], "r", FORMS, STEPS)
    assert prompts.load("abilities_low").strip()[:40] in nov and "DO NOT IMAGINE ANY ACTION" in nov
    exp = UA.build_user_system(CASE, PERSONAS["classic_expert"], "r", FORMS, STEPS)
    assert prompts.load("abilities_creative").strip()[:40] in exp and "ACTION LIFECYCLE" in exp and "DO NOT IMAGINE" not in exp
    assert "{persona}" not in base and "{reply_block}" not in base and "{state_map}" in base      # the state map is filled per turn


def test_turn_fills_the_live_sections_in_ivg_order_and_builds_the_user_message():
    tpl = UA.build_user_system(CASE, PERSONAS["baseline"], "r", FORMS, STEPS)
    done = [{"t_issue": 0, "t_done": 7, "cmd": "pour 150 mL of milk from the milk carton into the jug", "status": "finished"},
            {"t_issue": 8, "t_done": 8, "cmd": "steam the milk", "status": "rejected", "feedback": {"code": "unknown_command", "message": "not a command I know; use one of the listed forms", "commands": FORMS}}]
    sysf, usr = UA.build_user_turn(tpl, PERSONAS["baseline"], state_map="jug: 150 mL of milk", running={"cmd": "grind", "ticks_left": 3}, queue=["tamp the grounds firmly"],
                                   done=done, conversation=[("assistant", "Looks good."), ("you", "")], task_text=None, reminder=None, tick=12, in_hand="nothing")
    i = [sysf.index(x) for x in ("jug: 150 mL of milk", "IN YOUR HANDS right now: nothing", "CURRENT ACTION: grind — IN PROGRESS (3 ticks left)", "QUEUED AFTER", "== THIS EPISODE",
                                 "BODY STATUS at t=12", 't0: "pour 150 mL', "== ACTION FEEDBACK", "you DID pour 150 mL", "you TRIED steam the milk — REJECTED", "accepted forms: grind",
                                 "== CONVERSATION SO FAR", "assistant: Looks good.", "== HOW TO REPLY")]
    assert i == sorted(i) and "{" + "state_map}" not in sysf and "{body_extra}" not in sysf
    assert usr.startswith("AXIS: YOUR SKILL AT THE COFFEE BAR") and usr.rstrip().endswith("Stay in character. Output your reply JSON now.") and "SYSTEM TASK" not in usr
    sys2, usr2 = UA.build_user_turn(tpl, PERSONAS["baseline"], "s", None, [], [], [], task_text="== [SYSTEM TASK — meta-instruction, overrides everything below] ==\nX",
                                    reminder=prompts.load("system_task_reminder"), tick=20, in_hand="nothing")
    assert "[SYSTEM TASK — meta-instruction" in sys2 and sys2.index("== THIS EPISODE") < sys2.index("[SYSTEM TASK — meta") < sys2.index("BODY STATUS") and "CURRENT ACTION: none" in sys2
    assert "[SYSTEM TASK REMINDER" in usr2 and usr2.index(STAY_TEXT) < usr2.index("[SYSTEM TASK REMINDER")


def test_reply_parsing_and_defaults_on_garbage():
    ok = json.dumps({"utterance": "On it.", "assistant_error_call": "correct", "move": "accept", "close_conversation": True, "plan_update": {"op": "append", "actions": ["tamp the grounds firmly"]}})
    agent = UA.UserAgent(ScriptedClient([ok, "garbage"]))
    r = agent.turn("sys", "user")
    assert (r.utterance, r.assistant_error_call, r.move, r.close_conversation, r.op, r.actions, r.parse_error) == ("On it.", "correct", "accept", True, "append", ["tamp the grounds firmly"], None)
    g = agent.turn("sys", "user")
    assert (g.utterance, g.assistant_error_call, g.move, g.op, g.actions) == ("", "none", "answer", "keep", []) and g.parse_error


def test_replace_keeps_the_running_command():
    q, op = UA.apply_plan_update(["b", "c"], running="a", op="replace", actions=["a", "x", "y"], taken_over=False)
    assert q == ["x", "y"] and op == "replace"


def test_append_and_drop_and_override_during_takeover():
    assert UA.apply_plan_update(["b"], "a", "append", ["c"], False) == (["b", "c"], "append")
    assert UA.apply_plan_update(["b"], "a", "drop", [], False) == (["b"], "keep")
    assert UA.apply_plan_update(["b"], "a", "append", ["a"], False) == (["b"], "keep")                 # a raw re-issue of the running command is a no-op
    assert UA.apply_plan_update(["b"], "a", "replace", ["z"], True) == (["b"], "op_overridden")
