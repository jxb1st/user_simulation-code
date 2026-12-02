"""SoftwareEngine (design Part 7): CoffeeEngine's surface on the Blender server — issue a sentence (parsed, bound, planned into UI
steps and queued at once; rejected with a reason and the accepted forms otherwise), one tick at a time (`idle_tick`: the server runs
the due step, captures the frame, returns the graph), the frames, the state lines, the sub-goal progress."""
import sys
from dataclasses import dataclass, field
from pathlib import Path

from swsim import actions
from swsim import graph as G
from swsim.constants import TICK_S
from swsim.paths import BLENDER_SCRIPTS

if str(BLENDER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BLENDER_SCRIPTS))
import ui                                                               # noqa: E402

UNKNOWN = "unknown_command"
UNBOUND = "unknown_reference"
STEP_FAILED = "step_failed"


@dataclass
class IssueResult:
    text: str
    status: str                      # succeeded (planned and queued) | rejected
    feedback: dict
    sim_t0: float
    sim_t1: float
    ticks: int
    steps: list = field(default_factory=list)
    family: str | None = None
    alias: str | None = None


class SoftwareEngine:
    def __init__(self, program, client, fs=None, frames_dir=None):
        self.program = program
        self.client = client
        self.fs = fs or actions.load_set()
        self.subgoals = G.load_subgoals(program)
        self.frames_dir = Path(frames_dir) if frames_dir else None
        r = client.call("reset", file=str(program.initial_file), frames_dir=str(self.frames_dir) if self.frames_dir else None)
        self.graphs = [r["graph"]]
        self.frames = {0: r.get("frame")}
        self.tick = 0
        self.actions = []
        self.running = None
        self._completed_text = G.state_text(self.graphs[0])

    # ---- the clock
    @property
    def sim_t(self):
        return self.tick * TICK_S

    def tick_of_sim(self, t):
        return int(round(t / TICK_S))

    # ---- commands
    def _reject(self, text, kind, code, message, family=None):
        fb = {"status": "rejected", "command": text, "family": family, "code": code, "message": message, "commands": actions.forms(self.fs)}
        self.actions.append({"i": len(self.actions), "cmd": text, "kind": kind, "t_issue": self.tick, "t_done": self.tick, "status": "rejected",
                             "feedback": fb, "family": family, "alias": None, "steps": [], "ticks": 0, "step_feedback": []})
        return IssueResult(text=text, status="rejected", feedback=fb, sim_t0=self.sim_t, sim_t1=self.sim_t, ticks=0, family=family)

    def issue(self, sentence, kind="user"):
        text = " ".join(str(sentence).split())
        try:
            parsed = actions.parse(self.fs, text)
        except actions.Refusal as e:
            return self._reject(text, kind, UNKNOWN, e.message)
        try:
            steps = ui.plan(parsed, self.graphs[-1], self.program.names)
        except KeyError as e:
            return self._reject(text, kind, UNBOUND, e.args[0] if e.args else str(e), parsed.family)
        sd = [s.as_dict() for s in steps]
        ticks = ui.ticks_of(steps)
        i = len(self.actions)
        self.client.call("issue", action=i, steps=sd)
        fb = {"status": "planned", "command": text, "family": parsed.family, "code": None, "message": f"{ticks} ticks", "commands": []}
        self.actions.append({"i": i, "cmd": text, "kind": kind, "t_issue": self.tick, "t_done": None, "status": "running", "feedback": fb,
                             "family": parsed.family, "alias": parsed.alias, "steps": sd, "ticks": ticks, "step_feedback": []})
        if self.running is None:
            self.running = i
        return IssueResult(text=text, status="succeeded", feedback=fb, sim_t0=self.sim_t, sim_t1=self.sim_t + ticks * TICK_S, ticks=ticks,
                           steps=sd, family=parsed.family, alias=parsed.alias)

    def idle_tick(self):
        """One tick: the server runs the due step (or nothing), the frame and the graph come back; finished / failed actions are closed."""
        r = self.client.call("tick")
        self.tick = int(r["tick"])
        self.graphs.append(r["graph"])
        self.frames[self.tick] = r.get("frame")
        for d in r.get("done", []):
            a = self.actions[int(d["action"])]
            if d["ok"]:
                a["step_feedback"].append(d.get("feedback", ""))
                if int(d["index"]) == len(a["steps"]) - 1:
                    a["status"], a["t_done"] = "finished", self.tick
                    a["feedback"] = {"status": "ok", "command": a["cmd"], "family": a["family"], "code": None,
                                     "message": "; ".join(a["step_feedback"]), "commands": []}
                    self._completed_text = G.state_text(r["graph"])
            else:
                a["status"], a["t_done"] = "failed", self.tick
                a["feedback"] = {"status": "rejected", "command": a["cmd"], "family": a["family"], "code": STEP_FAILED, "message": d["error"], "commands": []}
        running = r.get("running")
        self.running = int(running["action"]) if running else None
        return {"t": self.sim_t, "frame": r.get("frame"), "done": r.get("done", []), "running": self.running}

    step_tick = idle_tick

    # ---- observation
    def frame_path(self, tick):
        p = self.frames.get(int(tick))
        return Path(p) if p else None

    def frame_bytes(self, tick):
        p = self.frame_path(tick)
        return p.read_bytes() if p and p.exists() else None

    def state_text_completed(self):
        return self._completed_text

    def state_text_planned(self):
        return G.state_text(self.graphs[-1])

    def progress(self):
        return G.evaluate(self.subgoals, self.graphs, t_ref_s=self.sim_t)

    def graph(self):
        return self.graphs[-1]

    def save(self, path):
        return self.client.call("save", path=str(path))

    def close(self):
        try:
            self.client.call("quit")
        except Exception:
            pass
