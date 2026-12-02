"""Episode (design Part 7): the tick loop of the coffee rollout with no model in it — the user agent's turn when nothing is
running, one engine tick, the assistant polled every POLL ticks with the last WINDOW frames; record.json / states.jsonl / status.txt."""
import json
from pathlib import Path

from swsim import constants as C
from swsim.constants import TICK_S


class Episode:
    def __init__(self, engine, user, assistant, out_dir, cap_ticks=C.CAP_TICKS, poll=C.POLL, window=C.WINDOW):
        self.engine, self.user, self.assistant = engine, user, assistant
        self.out = Path(out_dir)
        self.cap, self.poll, self.window = int(cap_ticks), int(poll), int(window)
        self.conversation, self.moves, self.flags = [], [], []

    def run(self):
        self.out.mkdir(parents=True, exist_ok=True)
        states = open(self.out / "states.jsonl", "w")
        states.write(json.dumps(self.engine.graphs[0]) + "\n")
        outcome = None
        while True:
            e = self.engine
            if e.tick >= self.cap:
                outcome = "cap"
                break
            if e.running is None:
                reply = self.user.turn(e)
                self.moves.append({"t": e.tick, "move": reply.move, "actions": list(reply.actions), "utterance": reply.utterance, "op": reply.op})
                if reply.close_conversation:
                    outcome = "done"
                    break
                for s in reply.actions:
                    e.issue(s)
            r = e.idle_tick()
            states.write(json.dumps(e.graphs[-1]) + "\n")
            if e.tick % self.poll == 0:
                frames = [e.frame_path(t) for t in range(max(1, e.tick - self.window + 1), e.tick + 1)]
                rep = self.assistant.query(None, None, [f for f in frames if f])
                if rep.text:
                    self.conversation.append({"t": e.tick + C.LATENCY, "t_issue": e.tick, "speaker": "vlm", "text": rep.text, "flag": rep.flag})
            self.status(outcome)
        states.close()
        rec = self.record(outcome)
        (self.out / "record.json").write_text(json.dumps(rec, indent=1))
        self.status(outcome)
        return rec

    def status(self, outcome):
        e = self.engine
        p = e.progress()
        (self.out / "status.txt").write_text(f"tick {e.tick} · t {e.sim_t:.1f} s · actions {len(e.actions)} · sub-goals {p['n_satisfied']}/{p['n_subgoals']} · {outcome or 'running'}\n")

    def record(self, outcome):
        e = self.engine
        return {"program": e.program.id, "software": e.program.software, "goal": e.program.goal, "tick_s": TICK_S, "conversation": self.conversation,
                "moves": self.moves, "injections": list(getattr(self.user, "injections", [])), "flags": self.flags, "actions": e.actions,
                "subgoals": e.progress(), "outcome": outcome, "ticks": e.tick, "frames_dir": str(e.frames_dir) if e.frames_dir else None,
                "state_final": e.state_text_planned()}
