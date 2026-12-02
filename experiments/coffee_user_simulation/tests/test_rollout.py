"""The episode loop without events (Task 9): ticks, the queue, the assistant's cadence and delay, user turns, outcomes, the record,
resume. Real Session + fakes for Gemini, the bake and the renderer."""
import json

import pytest

from fakes import FakeRenderer, FakeRunner, ScriptedClient
from userloop import cases, constants as C
from userloop.rollout import Episode

MILK = "pour 150 mL of milk from the milk carton into the jug"
SILENT_USER = json.dumps({"utterance": "", "assistant_error_call": "none", "move": "answer", "close_conversation": False, "plan_update": {"op": "keep"}})
SILENT_ASSISTANT = json.dumps({"user_progress": {}, "goal_change": None, "text": "", "flag": None})
HELLO = json.dumps({"user_progress": {}, "goal_change": None, "text": "Hi there, take your time.", "flag": None})


@pytest.fixture
def make(needs_scenes, tmp_path):
    def _make(user=(SILENT_USER,), assistant=(SILENT_ASSISTANT,), queue=None, cap=None, renderer=None, persona="baseline", name="ep"):
        case = cases.load_case("latte_v1")
        if cap is not None:
            case = {**case, "cap_ticks": cap}
        ep = Episode(case, persona, seed=37, episode_dir=tmp_path / name, user_client=ScriptedClient(list(user)), assistant_client=ScriptedClient(list(assistant)),
                     runner=FakeRunner(tmp_path / "runs"), renderer=renderer or FakeRenderer(), runs_root=tmp_path / "runs", queue=queue, scheduler=None)
        return ep
    return _make


def test_a_multi_tick_command_occupies_its_ticks_and_frames_exist_per_tick(make):
    ep = make(queue=[MILK])
    rec = ep.run()
    a = rec["actions"][0]
    assert a["cmd"] == MILK and a["status"] == "finished" and a["t_issue"] == 0 and a["t_done"] == a["ticks"] >= 2
    assert rec["outcome"] == "timeout" and rec["ticks"] == a["t_done"] + C.IDLE_TAIL              # queue ran out → idle tail → timeout
    assert all((ep.engine.frame_path(k)).exists() for k in range(rec["ticks"]))
    assert len(rec["actions"]) == 1 and rec["setting"] == "coffee_e2e"


def test_assistant_polled_every_two_ticks_one_in_flight_and_delivered_two_later(make):
    ep = make(queue=[MILK], assistant=[HELLO, SILENT_ASSISTANT])
    rec = ep.run()
    issued = [r["t_issue"] for r in rec["assist_latency"]]
    assert issued[:4] == [0, 2, 4, 6] and all(r["t_arrive"] == r["t_issue"] + 2 for r in rec["assist_latency"])
    vlm = [r for r in rec["conversation"] if r["speaker"] == "vlm"]
    assert vlm[0]["t"] == 2 and vlm[0]["text"] == "Hi there, take your time."
    human = [r for r in rec["conversation"] if r["speaker"] == "human"]
    assert any(r["t"] == 2 for r in human)                                                           # delivery triggered a user turn that tick
    assert any("assistant: Hi there" in c["system"] for c in ep.user_client.calls)          # the delivery turn read it


def test_idle_user_turn_every_two_ticks_when_queue_empty_and_idle_tail_timeout(make):
    ep = make(queue=[])
    rec = ep.run()
    assert rec["outcome"] == "timeout" and rec["ticks"] == C.IDLE_TAIL
    human_ticks = [r["t"] for r in rec["conversation"] if r["speaker"] == "human"]
    assert human_ticks == list(range(0, C.IDLE_TAIL, C.POLL))


def test_rejected_sentence_costs_no_ticks_and_feeds_back_the_forms(make):
    ep = make(queue=["steam the milk", MILK])
    rec = ep.run()
    a0, a1 = rec["actions"][0], rec["actions"][1]
    assert a0["status"] == "rejected" and a0["t_issue"] == a0["t_done"] == 0 and "commands" in a0["feedback"]
    assert a1["cmd"] == MILK and a1["t_issue"] == 0                                             # a rejection costs no tick (review fix C2)
    assert any("you TRIED steam the milk — REJECTED" in c["system"] and "accepted forms:" in c["system"] for c in ep.user_client.calls)


def test_timeout_at_cap(make):
    rec = make(queue=[MILK], cap=5).run()
    assert rec["outcome"] == "timeout" and rec["ticks"] == 5 and rec["cap"] == 5


def test_won_when_the_clean_routine_runs_through(make):
    ep = make()
    rec = ep.run()
    assert rec["outcome"] == "won" and rec["subgoals"] and all(s["first_true"] is not None for s in rec["subgoals"])
    assert rec["ticks"] <= rec["tref_ticks"] + 6 and len(rec["actions"]) >= 25          # the win ends the episode before the last tidy-up command
    assert all(r["status"] == "finished" for r in rec["actions"])


def test_record_states_and_status_files(make):
    ep = make(queue=[MILK], cap=12)
    rec = ep.run()
    for k in ("setting", "case", "persona", "persona_v2", "prompts", "conversation", "moves", "injections", "flags", "assist_latency", "actions", "subgoals",
              "outcome", "ticks", "cap", "tref_ticks", "allowance", "assistant_backend", "user_backend", "seed", "frames_dir", "final_run_id", "engine_rev"):
        assert k in rec, k
    lines = [json.loads(l) for l in (ep.episode_dir / "states.jsonl").read_text().splitlines()]
    assert len(lines) == rec["ticks"] and set(lines[0]) >= {"tick", "sim_t", "state_completed", "state_planned", "running", "queue", "subgoals_satisfied", "frame"}
    assert (ep.episode_dir / "status.txt").exists() and (ep.episode_dir / "record.json").exists() and (ep.episode_dir / "checkpoint.json").exists()
    assert json.loads((ep.episode_dir / "record.json").read_text())["outcome"] == "timeout"


def test_resume_continues_after_the_last_completed_command(make, tmp_path):
    ep = make(queue=[MILK, "move the portafilter in the grinder cradle"], cap=40, renderer=FakeRenderer(fail_from_frame=36 * 12), name="res")
    with pytest.raises(RuntimeError, match="injected failure"):
        ep.run()
    ck = json.loads((ep.episode_dir / "checkpoint.json").read_text())
    assert ck["tick"] >= 1 and len(ck["actions"]) >= 1                                      # frames are rendered ahead per command: the failure lands at the second command
    good = FakeRenderer()
    ep2 = Episode.resume(ep.episode_dir, user_client=ScriptedClient([SILENT_USER]), assistant_client=ScriptedClient([SILENT_ASSISTANT]),
                         runner=FakeRunner(tmp_path / "runs"), renderer=good, runs_root=tmp_path / "runs")
    rec = ep2.run()
    assert rec["outcome"] == "timeout" and [a["cmd"] for a in rec["actions"]] == [MILK, "move the portafilter in the grinder cradle"]
    assert min(c["frame_start"] for c in good.calls) >= 36 * (ck["tick"] + 1) - 36 * 0          # nothing before the checkpoint re-rendered
    assert rec["resumed_from_tick"] == ck["tick"]
