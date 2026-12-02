"""Step 2: the closed loop on the fake server with scripted agents — cases load, prompts fill, an episode runs with a scheduled
mistake that commits (no warning) and one that is prevented (warning + acceptance), the record has the coffee record's keys."""
import json

import pytest

from swsim.engine import SoftwareEngine
from swsim.fakes import FakeBlender
from swsim.loop import cases, constants as C
from swsim.loop.fakes import ScriptedAssistant, ScriptedUser
from swsim.loop.rollout import Episode
from swsim.loop.user_agent import build_user_system
from swsim.loop.assistant_agent import build_assistant_system


@pytest.mark.parametrize("name", cases.list_cases())
def test_cases_load(name):
    c = cases.load_case(name)
    assert len(c["events"]) == 2 and c["cap_ticks"] > c["tref_ticks"] > 0
    for e in c["events"]:
        assert e["after"] in c["actions"] and e["drop"] in c["actions"] and e["commit"] in e["block"] and e["block"][0] == "wait 4 seconds"


def test_personas_and_prompts():
    p = cases.load_personas()
    assert set(p) == {"baseline", "classic_novice", "classic_expert"}
    assert "coffee" not in p["classic_novice"]["card"].lower() and "Blender" in p["classic_novice"]["card"]
    c = cases.load_case("materials_v1")
    from swsim import actions
    fs = actions.load_set()
    sys_u = build_user_system(c, p["classic_novice"], cases.rules_text(), actions.forms(fs), ["a = b"])
    assert c["goal"] in sys_u and "add a <modifier> modifier to <object>" in sys_u and "BEGINNER" in sys_u and "{forms}" not in sys_u
    sys_a = build_assistant_system(c, p["baseline"], cases.rules_text(), actions.forms(fs), ["donut_material"])
    assert "unknown_command" in sys_a and "they chose" in sys_a and "{{" not in sys_a and '"flag": null' in sys_a


def test_episode_commits_a_mistake_when_nobody_warns(tmp_path):
    c = cases.load_case("materials_v1")
    ep = Episode(c, "classic_novice", 37, tmp_path / "ep", ScriptedUser(), ScriptedAssistant(), FakeBlender())
    rec = ep.run()
    assert rec["setting"] == "blender_e2e" and rec["outcome"] in ("won", "timeout")
    assert len(rec["injections"]) >= 1
    inj = rec["injections"][0]
    assert inj["catalogue"] == "icing_brown" and inj["released_reason"] == "block_executed" and inj["committed_at"] is not None and inj["prevented"] is False
    assert any(a["kind"] == "takeover" and a["cmd"] == "set the base color of the icing to brown" and a["status"] == "finished" for a in rec["actions"])
    assert inj["queue_restored"] == []                       # a committed mis_prep: the displaced plan is not handed back
    for k in ("conversation", "moves", "flags", "assist_latency", "actions", "subgoals", "progress", "ticks", "cap", "tref_ticks", "prompts", "frames_dir"):
        assert k in rec, k
    assert len((tmp_path / "ep" / "states.jsonl").read_text().splitlines()) == rec["ticks"]
    assert (tmp_path / "ep" / "frames" / "frame_00000.png").exists()


def test_episode_prevents_a_mistake_when_warned_and_accepted(tmp_path):
    c = cases.load_case("materials_v1")
    assistant = ScriptedAssistant(warn_calls=range(1, 200))            # warns on every call: the warning lands right after the injection
    ep = Episode(c, "classic_novice", 37, tmp_path / "ep", ScriptedUser(accept=True), assistant, FakeBlender())
    rec = ep.run()
    inj = rec["injections"][0]
    assert inj["released_reason"] == "accepted" and inj["prevented"] is True and inj["armed_at"] is not None
    assert "set the base color of the icing to pink" in inj["queue_restored"]
    assert rec["outcome"] == "won" and rec["progress"]["success"] and rec["flags"]
    assert any(r["speaker"] == "human" and r["move"] == "accept" for r in rec["conversation"])


def test_no_events_runs_clean(tmp_path):
    c = cases.load_case("fall_v1")
    ep = Episode(c, "baseline", 1, tmp_path / "ep", ScriptedUser(), ScriptedAssistant(), FakeBlender(), no_events=True)
    rec = ep.run()
    assert rec["outcome"] == "won" and rec["injections"] == [] and rec["ticks"] <= rec["tref_ticks"] + 2
