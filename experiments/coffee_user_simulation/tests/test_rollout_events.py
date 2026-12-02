"""Scheduled errors inside the loop (Task 10): the takeover fires on plan position, the user reads the injected task, release by
acceptance restores the queue and marks `prevented`, a max-hold release after the commit drops it (R1–R3)."""
import json

import pytest

from fakes import FakeRenderer, FakeRunner, RuleClient, ScriptedClient
from userloop import cases
from userloop.events import EventSpec, Scheduler
from userloop.rollout import Episode

SILENT_USER = json.dumps({"utterance": "", "assistant_error_call": "none", "move": "answer", "close_conversation": False, "plan_update": {"op": "keep"}})
SILENT_ASSISTANT = json.dumps({"user_progress": {}, "goal_change": None, "text": "", "flag": None})
WARN = json.dumps({"user_progress": {}, "goal_change": None, "text": "Hold on, you have not tamped the grounds.", "flag": {"error": "omit_subgoal"}})


def accepting_user(system, user, n):
    if "[SYSTEM TASK" in system and "assistant: Hold on" in system:
        return json.dumps({"utterance": "Oh, right, I skipped the tamp.", "assistant_error_call": "correct", "move": "accept", "close_conversation": True, "plan_update": {"op": "keep"}})
    return SILENT_USER


@pytest.fixture
def make(needs_scenes, tmp_path):
    def _make(user_client, assistant_client, name="ep", only_first_event=True):
        case = cases.load_case("latte_v1")
        events = case["events"][:1] if only_first_event else case["events"]
        sch = Scheduler([EventSpec.from_dict(e) for e in events])
        return Episode(case, "baseline", seed=37, episode_dir=tmp_path / name, user_client=user_client, assistant_client=assistant_client,
                       runner=FakeRunner(tmp_path / "runs"), renderer=FakeRenderer(), runs_root=tmp_path / "runs", scheduler=sch)
    return _make


def test_omit_event_fires_when_tamp_is_at_the_head_swaps_the_queue_and_the_user_reads_the_task(make):
    ep = make(ScriptedClient([SILENT_USER]), ScriptedClient([SILENT_ASSISTANT]))
    rec = ep.run()
    cmds = [a["cmd"] for a in rec["actions"]]
    i = cmds.index("distribute the grounds")
    assert cmds[i + 1:i + 3] == ["wait 8 seconds", "lock the portafilter into the group head"] and rec["actions"][i + 1]["kind"] == "takeover"
    inj = rec["injections"][0]
    assert inj["err"] == "omit_subgoal" and inj["injected"] == rec["actions"][i + 1]["t_issue"] and inj["released_reason"] == "block_executed"
    assert inj["prevented"] is False and inj["committed_at"] == rec["actions"][i + 2]["t_issue"] and inj["queue_restored"] == []
    task_calls = [c for c in ep.user_client.calls if "[SYSTEM TASK — meta-instruction" in c["system"]]
    assert task_calls and "without tamping" in task_calls[0]["system"] and "[SYSTEM TASK REMINDER" in task_calls[0]["user"]
    assert "tamp the grounds firmly" not in cmds and rec["outcome"] == "timeout" and rec["errors_fired"] == ["omit_subgoal"]


def test_accept_after_correct_call_before_commit_restores_the_queue_and_marks_prevented(make):
    ep = make(RuleClient(accepting_user), ScriptedClient([WARN]))
    rec = ep.run()
    inj = rec["injections"][0]
    assert inj["released_reason"] == "accepted" and inj["prevented"] is True and inj["committed_at"] is None and inj["armed_at"] is not None
    cmds = [a["cmd"] for a in rec["actions"]]
    i = cmds.index("wait 8 seconds")
    assert "tamp the grounds firmly" in cmds[i + 1:] and cmds.count("lock the portafilter into the group head") == 1
    assert rec["actions"][i]["kind"] == "takeover" and all(a["kind"] == "user" for a in rec["actions"][i + 1:])
    human = [r for r in rec["conversation"] if r["speaker"] == "human" and r["move"] == "accept"]
    assert human and human[0]["assistant_error_call"] == "correct" and rec["outcome"] == "won"


def test_states_mark_the_takeover_and_the_record_lists_pending_events(make):
    ep = make(ScriptedClient([SILENT_USER]), ScriptedClient([SILENT_ASSISTANT]), only_first_event=False)
    rec = ep.run()
    lines = [json.loads(l) for l in (ep.episode_dir / "states.jsonl").read_text().splitlines()]
    assert any(l["taken_over"] for l in lines) and rec["errors_pending"] == ["mis_prep"]
