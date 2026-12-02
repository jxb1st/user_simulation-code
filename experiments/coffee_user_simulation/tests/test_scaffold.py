import math
import re

from userloop import cases, constants as C, prompts


def test_constants_match_the_spec():
    assert (C.TICK_S, C.POLL, C.WINDOW, C.LATENCY_TICKS, C.IDLE_TURNS, C.IDLE_TAIL, C.TAKEOVER_GAP) == (1.2, 2, 8, 2, 40, 30, 10)
    assert C.FRAMES_PER_TICK == round(C.TICK_S * C.FPS) == 36 and C.COMPOSITE == (2 * C.PANE_W + C.PAD, C.PANE_H + C.CAPTION_H) == (1042, 318)
    assert len(C.MOVES) == 7 and len(C.FLAGS) == 8 and C.USER_MODEL == C.ASSISTANT_MODEL == "gemini-3.8-flash"


def test_prompts_keep_ivg_section_order():
    sys_ = prompts.load("user_system")
    heads = re.findall(r"^== (.+?) ==$", sys_, re.M)                 # IVG's headings keep their parentheticals: compare prefixes
    assert [h.split(" (")[0] for h in heads[:4]] == ["YOUR PERSONA", "THE ORDER", "THE COFFEE BAR AND ITS RULES", "WHAT YOUR BODY CAN DO — THE ONLY ACTIONS THE WORLD ACCEPTS"]
    assert heads[-3:] == ["HOW TO REPLY", "IMPORTANT — WHAT YOUR MESSAGE TO THE ASSISTANT MAY NOT CONTAIN", "SAY ALMOST NOTHING"]
    assert "{persona}" in sys_ and "{rules}" in sys_ and "{forms}" in sys_ and "{state_map}" in sys_ and "{reply_block}" in sys_
    assert "supervisor" not in sys_.lower() and "kitchen" not in sys_.lower()
    a = prompts.load("assistant_system")
    assert re.findall(r"^== (.+?) ==$", a, re.M)[0] == "WHAT YOU RECEIVE EACH TURN" and "user_progress" in a and "cook_progress" not in a
    assert all(f in a for f in C.FLAGS)


def test_personas_are_the_ivg_trio_with_coffee_nouns():
    p = cases.load_personas()
    assert set(p) == {"baseline", "classic_novice", "classic_expert"}
    assert (p["baseline"]["skill"], p["baseline"]["trust"], p["baseline"]["speed"], p["baseline"]["alerting"], p["baseline"]["interruption"]) == ("medium", "medium", 2, 2, 2)
    assert (p["classic_novice"]["skill"], p["classic_novice"]["trust"]) == ("low", "high") and (p["classic_expert"]["skill"], p["classic_expert"]["trust"]) == ("high", "low")
    for v in p.values():
        assert v["card"].rstrip().endswith("never repeat the assistant's sentences or step lists back verbatim.")
        assert "kitchen" not in v["card"].lower() and "AXIS:" in v["card"] and v["assistant_block"]


def test_latte_case_loads_with_two_events_and_a_cap(needs_scenes):
    c = cases.load_case("latte_v1")
    assert c["program_id"] == "coffee_latte" and len(c["actions"]) >= 18 and "tamp the grounds firmly" in c["actions"]
    assert [e["err"] for e in c["events"]] == ["omit_subgoal", "mis_prep"] and c["events"][0]["after"] == "distribute the grounds"
    assert c["tref_ticks"] == math.ceil(c["tref_s"] / 1.2) and c["allowance_ticks"] == 20 and c["cap_ticks"] == 2 * (c["tref_ticks"] + 20)
