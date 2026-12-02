"""Final-review fix pass (2026-11-17): C1 resume keeps the schedule and a live takeover; C2 consecutive rejections; I1 the tick
clock across idle ticks; I2 failures recorded; I3 R2's guard-only fallback; I4 completed state after resume; I5 rejected block
sentences; I6 a finished episode is not re-run."""
import json

import pytest

from fakes import FakeRenderer, FakeRunner, RuleClient, ScriptedClient
from userloop import cases, constants as C
from userloop.events import EventSpec, Scheduler, Takeover
from userloop.rollout import Episode
from userloop.user_agent import UserReply

MILK = "pour 150 mL of milk from the milk carton into the jug"
PF = "move the portafilter in the grinder cradle"
SILENT_USER = json.dumps({"utterance": "", "assistant_error_call": "none", "move": "answer", "close_conversation": False, "plan_update": {"op": "keep"}})
SILENT_ASSISTANT = json.dumps({"user_progress": {}, "goal_change": None, "text": "", "flag": None})
SPEC = dict(idx=0, err="omit_subgoal", after="distribute the grounds", drop="tamp the grounds firmly",
            block=["wait 8 seconds", "lock the portafilter into the group head"], commit="lock the portafilter into the group head", guard=None, text="belief")


def _ep(tmp_path, queue=None, cap=None, renderer=None, scheduler=None, name="ep", user=(SILENT_USER,), assistant=(SILENT_ASSISTANT,)):
    case = cases.load_case("latte_v1")
    if cap is not None:
        case = {**case, "cap_ticks": cap}
    return Episode(case, "baseline", 37, tmp_path / name, ScriptedClient(list(user)), ScriptedClient(list(assistant)), runner=FakeRunner(tmp_path / "runs"),
                   renderer=renderer or FakeRenderer(), runs_root=tmp_path / "runs", queue=queue, scheduler=scheduler)


def test_two_consecutive_rejections_do_not_stall_the_clock(needs_scenes, tmp_path):            # C2 + I1
    ep = _ep(tmp_path, queue=[MILK, "steam the milk", "froth it a bit", PF], cap=60)
    rec = ep.run()
    statuses = [(a["cmd"], a["status"], a["t_issue"]) for a in rec["actions"]]
    assert [s[1] for s in statuses] == ["finished", "rejected", "rejected", "finished"]
    assert statuses[1][2] == statuses[2][2] == statuses[3][2]                                     # rejections cost no tick: the next sentence is issued the same tick
    rows = [json.loads(l) for l in (ep.episode_dir / "states.jsonl").read_text().splitlines()]
    assert all(abs(r["sim_t"] - (1.0 + C.TICK_S * r["tick"])) < 0.05 for r in rows if r["running"] is None), [(r["tick"], r["sim_t"]) for r in rows if r["running"] is None][:5]


def test_sim_time_tracks_the_tick_clock_across_idle_ticks(needs_scenes, tmp_path):             # I1
    ep = _ep(tmp_path, queue=[MILK], cap=20)
    ep.run()
    rows = [json.loads(l) for l in (ep.episode_dir / "states.jsonl").read_text().splitlines()]
    idle_rows = [r for r in rows if r["running"] is None and r["tick"] > 9]
    assert idle_rows and all(abs(r["sim_t"] - (1.0 + C.TICK_S * r["tick"])) < 0.05 for r in idle_rows), [(r["tick"], r["sim_t"]) for r in idle_rows][:4]


def test_render_failure_is_recorded_in_status_and_record(needs_scenes, tmp_path):             # I2
    ep = _ep(tmp_path, queue=[MILK], renderer=FakeRenderer(fail_from_frame=36 * 3))
    with pytest.raises(RuntimeError, match="injected failure"):
        ep.run()
    assert "aborted:render" in (ep.episode_dir / "status.txt").read_text()
    rec = json.loads((ep.episode_dir / "record.json").read_text())
    assert rec["outcome"].startswith("aborted:render") and "injected failure" in rec["abort_error"]


def test_resume_restores_scheduler_live_takeover_and_completed_state(needs_scenes, tmp_path):  # C1 + I4
    sch = Scheduler([EventSpec.from_dict(e) for e in cases.load_case("latte_v1")["events"][:1]])
    first_bad = None
    class _R(FakeRenderer):
        def __call__(self, *a, **k):
            if ep.takeover is not None and ep.takeover.released is None and ep.tick > ep.takeover.injected + 1:
                raise RuntimeError("stop during the takeover")
            return super().__call__(*a, **k)
    ep = _ep(tmp_path, cap=120, renderer=_R(), scheduler=sch, name="tk")
    with pytest.raises(RuntimeError, match="stop during the takeover"):
        ep.run()
    ck = json.loads((ep.episode_dir / "checkpoint.json").read_text())
    assert ck["takeover"] and ck["takeover"]["released"] is None and ck["completed_text"]
    sch2 = Scheduler([EventSpec.from_dict(e) for e in cases.load_case("latte_v1")["events"][:1]])
    ep2 = Episode.resume(ep.episode_dir, ScriptedClient([SILENT_USER]), ScriptedClient([SILENT_ASSISTANT]), runner=FakeRunner(tmp_path / "runs"),
                         renderer=FakeRenderer(), runs_root=tmp_path / "runs", scheduler=sch2)
    assert ep2.scheduler is sch2 and ep2.taken_over() and ep2.engine.state_text_completed() == ck["completed_text"]
    rec = ep2.run()
    assert rec["injections"] and rec["injections"][0]["err"] == "omit_subgoal" and rec["injections"][0]["released_reason"] in ("block_executed", "accepted")


def test_resume_of_a_finished_episode_returns_its_record_without_running(needs_scenes, tmp_path):   # I6
    ep = _ep(tmp_path, queue=[MILK], cap=12, name="done")
    rec = ep.run()
    runner = FakeRunner(tmp_path / "runs")
    ep2 = Episode.resume(ep.episode_dir, ScriptedClient([SILENT_USER]), ScriptedClient([SILENT_ASSISTANT]), runner=runner, renderer=FakeRenderer(), runs_root=tmp_path / "runs")
    rec2 = ep2.run()
    assert rec2["outcome"] == rec["outcome"] == "timeout" and rec2["ticks"] == rec["ticks"] and runner.calls == []


def test_ready_falls_back_to_the_guard_when_the_dropped_step_is_gone():                        # I3 (R2)
    sch = Scheduler([EventSpec(**SPEC)])
    assert sch.ready(20, ["distribute the grounds"], "lock the portafilter into the group head", {}, None, queue=["lock the portafilter into the group head"]) is not None
    assert sch.ready(20, ["distribute the grounds"], "lock the portafilter into the group head", {}, None, queue=["lock the portafilter into the group head", "tamp the grounds firmly"]) is None
    assert sch.ready(20, ["grind"], "x", {}, None, queue=["x"]) is None                        # the anchor itself never ran: wait


def test_rejected_block_sentence_does_not_commit_and_releases_unexecutable():                  # I5
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=["tamp the grounds firmly", "lock the portafilter into the group head"])
    t.on_issue("wait 8 seconds", 12, ok=True); t.on_issue("lock the portafilter into the group head", 19, ok=False); t.on_block_done(19)
    assert t.committed_at is None and t.executed == ["wait 8 seconds"]
    assert t.max_hold(19) == "block_unexecutable" and t.restore() == ["tamp the grounds firmly", "lock the portafilter into the group head"] and t.prevented is None
