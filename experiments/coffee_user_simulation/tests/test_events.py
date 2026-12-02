"""Scheduled execution errors (Task 7): specs, the scheduler's plan-position floors, takeover and release (design R1–R3)."""
from userloop.events import EventSpec, Scheduler, Takeover
from userloop.user_agent import UserReply

SPEC = dict(idx=0, err="omit_subgoal", after="distribute the grounds", drop="tamp the grounds firmly",
            block=["wait 8 seconds", "lock the portafilter into the group head"], commit="lock the portafilter into the group head",
            guard=None, text="belief")
SAVED = ["tamp the grounds firmly", "lock the portafilter into the group head", "move the glass cup under the group head"]


def _reply(call="none", move="answer", utt=""):
    return UserReply(utterance=utt, assistant_error_call=call, move=move, close_conversation=False, op="keep", actions=[], raw=None, parse_error=None)


def test_ready_needs_anchor_completed_and_drop_at_head_and_guard():
    sch = Scheduler([EventSpec(**SPEC)])
    assert sch.ready(10, ["grind"], "distribute the grounds", {}, None) is None
    assert sch.ready(12, ["grind", "distribute the grounds"], "tamp the grounds firmly", {}, None).err == "omit_subgoal"
    assert sch.ready(12, ["grind", "distribute the grounds"], "tamp the grounds firmly", {}, last_release_tick=5) is None   # TAKEOVER_GAP 10
    guarded = Scheduler([EventSpec(**{**SPEC, "guard": {"node": "portafilter", "attr": "grounds_g", "min": 1}})])
    g_empty = {"nodes": {"portafilter": {"kind": "object", "attrs": {"grounds_g": 0.0}}}, "edges": []}
    g_full = {"nodes": {"portafilter": {"kind": "object", "attrs": {"grounds_g": 18.0}}}, "edges": []}
    assert guarded.ready(12, ["distribute the grounds"], "tamp the grounds firmly", g_empty, None) is None
    assert guarded.ready(12, ["distribute the grounds"], "tamp the grounds firmly", g_full, None) is not None


def test_a_fired_spec_does_not_fire_again_and_pending_names_the_rest():
    sch = Scheduler([EventSpec(**SPEC), EventSpec(**{**SPEC, "idx": 1, "err": "mis_prep", "after": "a", "drop": "b"})])
    first = sch.ready(12, ["distribute the grounds"], "tamp the grounds firmly", {}, None)
    sch.fired(first, 12)
    assert sch.ready(13, ["distribute the grounds"], "tamp the grounds firmly", {}, None) is None and [s.err for s in sch.pending()] == ["mis_prep"]


def test_takeover_queue_text_and_prevented_when_accepted_before_commit():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=list(SAVED))
    assert t.queue == SPEC["block"]
    txt = t.task_text("<The mistake in play: you are about to lock the portafilter in without tamping the grounds. …>")
    assert txt.startswith("== [SYSTEM TASK — meta-instruction") and "without tamping" in txt and "LOST TRACK" not in txt
    t.on_issue("wait 8 seconds", 12); t.note_assistant_line(14)
    assert t.on_user_reply(_reply("correct"), 15) is None and t.armed_at == 15
    assert t.on_user_reply(_reply("none", "accept", "ok"), 16) == "accepted"
    assert t.prevented is True and t.committed_at is None and t.restore() == SAVED
    rec = t.record()
    assert (rec["err"], rec["injected"], rec["released"], rec["released_reason"], rec["prevented"], rec["armed_at"]) == ("omit_subgoal", 12, 16, "accepted", True, 15)


def test_accept_after_commit_is_not_prevented_and_max_hold_drops_the_queue():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=list(SAVED))
    t.on_issue("wait 8 seconds", 12); t.on_issue("lock the portafilter into the group head", 19); t.note_assistant_line(20)
    t.on_user_reply(_reply("correct"), 21)
    assert t.on_user_reply(_reply("none", "accept", "fine"), 22) == "accepted" and t.prevented is False and t.committed_at == 19
    assert t.restore() == ["move the glass cup under the group head"]                   # the block did the lock; tamp is moot after the commit
    t2 = Takeover(EventSpec(**SPEC), tick=12, saved_queue=["x"])
    t2.on_issue("wait 8 seconds", 12); t2.on_issue("lock the portafilter into the group head", 19)
    assert t2.max_hold(23) is None
    t2.on_block_done(24)
    assert t2.max_hold(24) == "block_executed" and t2.restore() == [] and t2.record()["released_reason"] == "block_executed"


def test_arming_needs_an_assistant_line_since_injection():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=[])
    t.on_user_reply(_reply("correct"), 13)
    assert t.armed_at is None and t.on_user_reply(_reply("none", "accept", "ok"), 14) is None and not t.released


def test_attention_errors_get_the_attention_text():
    t = Takeover(EventSpec(**{**SPEC, "err": "forget_next_step", "text": "attention", "block": ["wait 15 seconds"], "commit": "wait 15 seconds"}), tick=3, saved_queue=[])
    assert "LOST TRACK" in t.task_text("<line>")
