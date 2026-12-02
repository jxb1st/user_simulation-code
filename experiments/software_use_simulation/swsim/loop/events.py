"""Scheduled execution errors (the coffee loop's events.py, unchanged but for the imports): the case's specs, a scheduler that fires on plan position (design R2), and the takeover that holds the
user's queue until acceptance or the block has run (design R1, R3; IVG activate_body / stop_hands / the release gates)."""
from dataclasses import dataclass, field

from swsim.loop import constants as C, prompts


@dataclass
class EventSpec:
    idx: int
    err: str
    after: str
    drop: str
    block: list
    commit: str
    guard: dict | None = None
    text: str = "belief"
    catalogue: str | None = None

    @classmethod
    def from_dict(cls, d):
        return cls(idx=int(d["idx"]), err=d["err"], after=d["after"], drop=d["drop"], block=list(d["block"]), commit=d["commit"],
                   guard=d.get("guard"), text=d.get("text", "belief"), catalogue=d.get("catalogue"))


def guard_holds(guard, graph):
    """A scene-graph atom in the sub-goal syntax: {node, attr, min|max|is} or {edge, from, to, min|max (amount)}; None → holds."""
    if not guard:
        return True
    if "node" in guard:
        node = (graph.get("nodes") or {}).get(guard["node"])
        if node is None:
            return False
        v = (node.get("attrs") or {}).get(guard["attr"])
        if "is" in guard:
            return v == guard["is"]
        if v is None:
            return False
        return (guard.get("min") is None or v >= guard["min"]) and (guard.get("max") is None or v <= guard["max"])
    if "edge" in guard:
        for e in graph.get("edges") or []:
            if e.get("type") == guard["edge"] and e.get("from") == guard["from"] and e.get("to") == guard["to"]:
                amt = (e.get("attrs") or {}).get("amount")
                if guard.get("min") is None and guard.get("max") is None:
                    return True
                if amt is None:
                    return False
                return (guard.get("min") is None or amt >= guard["min"]) and (guard.get("max") is None or amt <= guard["max"])
        return False
    raise ValueError(f"unknown guard {guard!r}")


class Scheduler:
    def __init__(self, specs, gap=C.TAKEOVER_GAP):
        self.specs = list(specs)
        self.gap = gap
        self.fired_at = {}

    def pending(self):
        return [s for s in self.specs if s.idx not in self.fired_at]

    def ready(self, tick, completed, queue_head, graph, last_release_tick, queue=None):
        """The first pending spec whose anchor command has completed, whose guard holds, that comes ≥ gap ticks after the last release,
        and whose dropped command is next in the queue — or, when the user's re-planning removed that command from its queue altogether
        (design R2's fallback), on the anchor and the guard alone."""
        if last_release_tick is not None and tick - last_release_tick < self.gap:
            return None
        for s in self.pending():
            if s.after not in completed or not guard_holds(s.guard, graph):
                continue
            if queue_head == s.drop:
                s.fired_by = "head"
                return s
            if queue is not None and s.drop not in queue:
                s.fired_by = "guard"
                return s
        return None

    def fired(self, spec, tick):
        self.fired_at[spec.idx] = tick


class Takeover:
    def __init__(self, spec, tick, saved_queue):
        self.spec = spec
        self.injected = tick
        self.saved = list(saved_queue)
        self.queue = list(spec.block)
        self.executed = []
        self.rejected = []
        self.committed_at = None
        self.armed_at = None
        self.released = None
        self.released_reason = None
        self.prevented = None
        self.block_done_tick = None
        self.assistant_lines = []
        self.cook_calls = []
        self.queue_restored = None

    def task_text(self, mistake_line):
        name = "system_task_attention" if self.spec.text == "attention" else "system_task_belief"
        return prompts.load(name).replace("{mistake_line}", mistake_line).rstrip()

    @property
    def mistake_key(self):
        return self.spec.catalogue or self.spec.err

    def on_issue(self, sentence, tick, ok=True):
        """A block sentence was issued: it counts as executed, and commits, only when the engine accepted it (IVG block_unexecutable)."""
        if not ok:
            self.rejected.append(sentence)
            return
        self.executed.append(sentence)
        if sentence == self.spec.commit and self.committed_at is None:
            self.committed_at = tick

    def note_assistant_line(self, tick):
        self.assistant_lines.append(tick)

    def on_block_done(self, tick):
        self.block_done_tick = tick

    def _release(self, reason, tick):
        self.released, self.released_reason = tick, reason
        self.prevented = (reason == "accepted" and self.committed_at is None)
        return reason

    def on_user_reply(self, reply, tick):
        """IVG's gates: a 'correct' call after an assistant line since the injection arms the release; an 'accept' once armed releases.
        Returns "accepted" on release, else None."""
        self.cook_calls.append({"t": tick, "call": reply.assistant_error_call, "move": reply.move})
        if self.released is not None:
            return None
        if reply.assistant_error_call == "correct" and any(t >= self.injected for t in self.assistant_lines) and self.armed_at is None:
            self.armed_at = tick
        if reply.move == "accept" and self.armed_at is not None:
            return self._release("accepted", tick)
        return None

    def max_hold(self, tick):
        if self.released is not None or self.block_done_tick is None:
            return None
        if all(s in self.executed for s in self.spec.block):
            return self._release("block_executed", tick)
        if self.rejected and all(s in self.executed or s in self.rejected for s in self.spec.block):
            r = self._release("block_unexecutable", tick)                  # the machine refused the block: no mistake happened
            self.prevented = None
            return r
        return None

    def restore(self):
        """What comes back from the displaced queue (R3): nothing after a committed max-hold of omit_subgoal / mis_prep; otherwise the
        saved queue minus what the block already did, minus the dropped step once the commit has happened."""
        if self.released_reason == "block_executed" and self.spec.err in ("omit_subgoal", "mis_prep"):
            return []
        out = [s for s in self.saved if s not in self.executed]
        if self.committed_at is not None:
            out = [s for s in out if s != self.spec.drop]
        return out

    def record(self):
        return {"idx": self.spec.idx, "err": self.spec.err, "injected": self.injected, "released": self.released, "released_reason": self.released_reason,
                "committed_at": self.committed_at, "prevented": self.prevented, "armed_at": self.armed_at, "cook_calls": list(self.cook_calls),
                "assistant_lines": list(self.assistant_lines), "dev_block": list(self.spec.block), "executed": list(self.executed), "rejected": list(self.rejected),
                "queue_restored": self.queue_restored, "text": self.spec.text, "fired_by": getattr(self.spec, "fired_by", "head"),
                "catalogue": self.spec.catalogue}
