"""The reply contracts of the two agents (the coffee loop's UserReply / AssistantReply, field for field) and the fakes that stand in
for them in step 1: FakeUser replays a program's sentences, FakeAssistant says nothing."""
from dataclasses import dataclass, field


@dataclass
class UserReply:
    utterance: str = ""
    assistant_error_call: str = "none"       # none | correct | wrong
    move: str = "answer"                     # answer | action | close
    close_conversation: bool = False
    op: str = "keep"                         # keep | the plan edit the user applied
    actions: list = field(default_factory=list)
    raw: dict | None = None
    parse_error: str | None = None


@dataclass
class AssistantReply:
    text: str = ""
    flag: str | None = None
    flag_raw: str | None = None
    user_progress: dict | None = None
    goal_change: object = None
    raw: dict | None = None
    latency_s: float = 0.0
    usage: dict = field(default_factory=dict)
    parse_error: str | None = None


class FakeUser:
    """Says the program's sentences in order, one per turn, then closes. `inject` edits the remaining plan (step 2's harness)."""

    def __init__(self, program):
        self.program = program
        self.queue = list(program.sentences)
        self.injections = []

    def turn(self, engine, just_said=None):
        if not self.queue:
            return UserReply(utterance="", move="close", close_conversation=True)
        return UserReply(utterance="", move="action", actions=[self.queue.pop(0)])

    def inject(self, spec):
        """drop: remove the first queued sentence containing `match`; replace: swap it for `with`. Returns the sentences changed."""
        kind, match = spec["kind"], spec["match"]
        k = next((i for i, s in enumerate(self.queue) if match in s), None)
        if k is None:
            raise ValueError(f"no queued sentence contains {match!r}")
        old = self.queue[k]
        if kind == "drop":
            del self.queue[k]
        elif kind == "replace":
            self.queue[k] = spec["with"]
        else:
            raise ValueError(f"unknown injection kind {kind!r} (drop | replace)")
        self.injections.append({"kind": kind, "match": match, "old": old, "new": spec.get("with"), "position": k})
        return [old]


class FakeAssistant:
    def query(self, system, user, frames):
        return AssistantReply(text="", flag=None)
