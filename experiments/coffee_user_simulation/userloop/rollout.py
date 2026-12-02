"""One episode of the closed loop: IVG's tick order (guards · snap · scheduler · max-hold · deliver · idle user turn · assistant poll ·
engine step) on the CoffeeEngine, with the record, the per-tick states, a status file and a checkpoint every tick."""
import json
import math
import statistics
import time
from pathlib import Path

from userloop import cases, constants as C, prompts
from userloop.assistant_agent import AssistantAgent, History, build_assistant_system, build_assistant_turn
from userloop.engine import CoffeeEngine
from userloop.events import EventSpec, Scheduler, Takeover
from userloop.user_agent import UserAgent, apply_plan_update, build_user_system, build_user_turn


def _json_default(o):
    import numpy as np
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


class Episode:
    def __init__(self, case, persona_name, seed, episode_dir, user_client, assistant_client, runner=None, renderer=None, device="GPU",
                 latency="fixed", scheduler=None, runs_root=None, queue=None, wall_budget_s=C.WALL_BUDGET_S, _resume=None, no_events=None):
        self.case, self.persona_name, self.seed = case, persona_name, int(seed)
        self.persona = cases.load_personas()[persona_name]
        self.episode_dir = Path(episode_dir); self.episode_dir.mkdir(parents=True, exist_ok=True)
        self.episode_id = self.episode_dir.name
        self.user_client, self.assistant_client = user_client, assistant_client
        self.user, self.assistant = UserAgent(user_client), AssistantAgent(assistant_client)
        self.device, self.latency_mode, self.wall_budget = device, latency, wall_budget_s
        self.engine = CoffeeEngine(case, self.seed, self.episode_dir, runner=runner, renderer=renderer, runs_root=runs_root, episode_id=self.episode_id, device=device)
        self.scheduler = scheduler                                   # None = no scheduled events; the CLI builds Scheduler(case events)
        sess = self.engine.session
        self.rules_text = "\n".join(f"{i}. {r}" for i, r in enumerate(sess.space.get("rules", []), 1)) or "(no rules)"
        self.forms = sess._listed_templates()
        self.step_names = [f"{sg.id} = {sg.words}" for sg in self.engine.subgoals]
        self.system_user_tpl = build_user_system(case, self.persona, self.rules_text, self.forms, self.step_names)
        self.system_assistant = build_assistant_system(case, self.persona, self.rules_text, self.forms, [sg.id for sg in self.engine.subgoals])
        # live state
        self.tick = 0
        self.queue = list(case["actions"] if queue is None else queue)
        self.initial_queue = list(self.queue)
        self.running = None
        self.actions, self.conversation, self.moves, self.flags, self.assist_latency, self.injections = [], [], [], [], [], []
        self.history = History()
        self.fbuf = []
        self.pending_reply = None
        self.prev_assistant_json = None
        self.pending_user_line = None
        self.idle_turns = 0
        self.idle_ticks_after_queue = 0
        self.rounds = 0
        self.takeover = None
        self.last_release_tick = None
        self.subgoal_first_true = {}
        self.outcome = None
        self.timeline = []                       # per tick: ("issue", cmd) | ("idle",) | ("run",) — replayed on resume
        self.fb_cursor = 0                       # actions rows already shown under ACTION FEEDBACK
        self.resumed_from_tick = None
        self.user_calls = 0
        self.t_start_wall = time.time()
        self.final_run_id = None
        self.record = None
        self.abort_error = None
        if _resume is None:
            (self.episode_dir / "episode.json").write_text(json.dumps({"case": case["name"], "persona": persona_name, "seed": self.seed, "latency": latency,
                                                                       "device": device, "queue": self.initial_queue if queue is not None else None,
                                                                       "no_events": (scheduler is None) if no_events is None else bool(no_events)}))
        if _resume is None:
            (self.episode_dir / "states.jsonl").write_text("")

    # ------------------------------------------------------------------ the loop
    def run(self):
        if self.outcome is not None and (self.episode_dir / "record.json").exists():      # a finished episode resumed by mistake: nothing to do
            self.record = json.loads((self.episode_dir / "record.json").read_text())
            return self.record
        try:
            while self.outcome is None:
                self.tick_once()
            self._checkpoint()                                                          # the outcome set by a guard (cap, wall, idle) is persisted too
        except Exception as e:                                                          # a bake / render / API failure: record it, then fail the job
            kind = "render" if "render" in str(e) else "bake" if "bake" in str(e) else "error"
            self.outcome, self.abort_error = f"aborted:{kind}", f"{type(e).__name__}: {e}"
            self._status()
            self.finish(partial=True)
            raise
        self.finish()
        return self.record

    @property
    def cap(self):
        return int(self.case["cap_ticks"])

    def taken_over(self):
        return self.takeover is not None and self.takeover.released is None

    def visible_queue(self):
        return self.takeover.queue if self.taken_over() else self.queue

    def tick_once(self):
        t = self.tick
        # 1 guards
        if time.time() - self.t_start_wall > self.wall_budget:
            self.outcome = "aborted:wall_clock"; return
        if t >= self.cap:
            self.outcome = "timeout"; return
        if self.idle_turns >= C.IDLE_TURNS:
            self.outcome = "aborted:cook_idle"; return
        # 2 snap
        self.engine.ensure_frames(t)
        self.fbuf.append((t, self.engine.frame_bytes(t)))
        self.fbuf = self.fbuf[-C.FBUF:]
        self._write_state(t)
        turned = False
        # 3 scheduler
        if self.scheduler is not None and not self.taken_over():
            spec = self.scheduler.ready(t, [a["cmd"] for a in self.actions if a["status"] == "finished"], self.queue[0] if self.queue else None,
                                        self.engine.graph(), self.last_release_tick, queue=self.queue)
            if spec is not None and self.running is None:
                self._activate(spec, t)
                self.user_turn(t); turned = True
        # 4 max-hold release
        if self.taken_over() and self.takeover.max_hold(t):
            self._release(t)
            if not turned:
                self.user_turn(t); turned = True
        # 5 deliver
        if self.pending_reply is not None and t >= self.pending_reply["t_arrive"]:
            pr = self.pending_reply; self.pending_reply = None
            r = pr["reply"]
            self.conversation.append({"speaker": "vlm", "t": t, "text": r.text, "round": self.rounds, "vlm_json": r.raw, "flag": r.flag, "flag_raw": r.flag_raw,
                                      "t_issue": pr["t_issue"], "parse_error": r.parse_error})
            if r.text:
                self.history.add(t, "vlm", r.text)
                if self.taken_over():
                    self.takeover.note_assistant_line(t)
                if not turned:
                    self.user_turn(t, just_said=r.text); turned = True
        # 6 idle user turn
        if not turned and t % C.POLL == 0 and not self.visible_queue() and self.running is None:
            self.user_turn(t); turned = True
        # 7 assistant poll
        if self.pending_reply is None and t % C.POLL == 0:
            self._poll_assistant(t)
        # 8 engine step
        self._engine_step(t)
        # 9 end of tick: sub-goals are read at command boundaries only (the planner applies a sentence at issue time; the win waits for its motion)
        self.tick = t + 1
        if self.running is None:
            prog = self.engine.progress()
            for sg in prog["subgoals"]:
                if sg["satisfied"] and sg["id"] not in self.subgoal_first_true:
                    self.subgoal_first_true[sg["id"]] = t + 1
            if prog["success"]:
                self.outcome = "won"
        if self.outcome is None and self.idle_ticks_after_queue >= C.IDLE_TAIL:
            self.outcome = "timeout"
        self._checkpoint()
        self._status()

    # ------------------------------------------------------------------ engine
    def _engine_step(self, t):
        if self.running is not None:
            self.timeline.append(("run",))
            self.running["ticks_left"] -= 1
            if self.running["ticks_left"] <= 0:
                self._complete(t)
            return
        while self.visible_queue():                                          # a rejected sentence costs no tick: the next one is issued at once
            cmd = self.visible_queue().pop(0)
            if self._issue(cmd, t):
                return
        self.timeline.append(("idle",))
        self.engine.idle_tick()
        self.idle_ticks_after_queue += 1

    def _issue(self, cmd, t):
        self.timeline.append(("issue", cmd))
        res = self.engine.issue(cmd)
        row = {"i": len(self.actions), "cmd": cmd, "kind": "takeover" if self.taken_over() else "user", "t_issue": t, "t_done": None,
               "status": "running" if res.status == "succeeded" else "rejected", "feedback": res.feedback, "family": res.family, "steps": res.steps,
               "sim_t0": res.sim_t0, "sim_t1": res.sim_t1, "ticks": res.ticks, "pad_s": res.pad_s}
        self.actions.append(row)
        self.idle_ticks_after_queue = 0
        if self.taken_over():
            self.takeover.on_issue(cmd, t, ok=(res.status == "succeeded"))
        if res.status != "succeeded":
            row["t_done"] = t
            if self.taken_over() and not self.takeover.queue:
                self.takeover.on_block_done(t)
            return False                                                      # the tick is not consumed
        self.running = {"cmd": cmd, "i": row["i"], "ticks_left": res.ticks, "t_issue": t}
        self.running["ticks_left"] -= 1                                      # this tick is the first tick of the motion
        if self.running["ticks_left"] <= 0:
            self._complete(t)
        return True

    def _complete(self, t):
        row = self.actions[self.running["i"]]
        row["status"], row["t_done"] = "finished", t + 1
        self.engine.mark_completed(row["i"])
        self.running = None
        if self.taken_over() and not self.takeover.queue:
            self.takeover.on_block_done(t + 1)

    # ------------------------------------------------------------------ agents
    def _in_hand(self):
        held = getattr(self.engine.session.state, "held", {}) or {}
        return ", ".join(f"{obj.replace('_', ' ')} ({hand})" for hand, obj in held.items()) or "nothing"

    def user_turn(self, t, just_said=None):
        running = {"cmd": self.running["cmd"], "ticks_left": self.running["ticks_left"] + 1} if self.running else None
        conv = [("assistant" if r["speaker"] == "vlm" else "you", r["text"]) for r in self.conversation if r["text"]]
        task_text = reminder = None
        if self.taken_over():
            task_text = self.takeover.task_text(prompts.load("mistake_lines")[self.takeover.spec.err])
            reminder = prompts.load("system_task_reminder")
        fb_rows = [a for a in self.actions[self.fb_cursor:] if a["status"] != "running"] or self.actions[-1:]
        sysf, usr = build_user_turn(self.system_user_tpl, self.persona, self.engine.state_text_completed(), running, self.visible_queue(), self.actions,
                                    conv, task_text, reminder, t, self._in_hand(), feedback=fb_rows)
        self.fb_cursor = len(self.actions) - (1 if self.running else 0)
        reply = self.user.turn(sysf, usr)
        self.user_calls += 1
        new_q, applied = apply_plan_update(self.queue, self.running["cmd"] if self.running else None, reply.op, reply.actions, self.taken_over())
        if applied in ("append", "replace"):
            self.queue = new_q
        row = {"speaker": "human", "t": t, "text": reply.utterance, "move": reply.move, "op": reply.op, "applied_op": applied, "close": reply.close_conversation,
               "round": self.rounds, "assistant_error_call": reply.assistant_error_call, "human_json": reply.raw, "parse_error": reply.parse_error,
               "actions": reply.actions, "just_said": just_said}
        self.conversation.append(row)
        self.moves.append({"t": t, "move": reply.move, "op": applied, "close": reply.close_conversation, "spoke": bool(reply.utterance)})
        if reply.utterance:
            self.history.add(t, "human", reply.utterance)
            self.pending_user_line = reply.utterance
        if reply.close_conversation:
            self.rounds += 1
        if applied in ("append", "replace") or self.visible_queue() or self.running:
            self.idle_turns = 0
        else:
            self.idle_turns += 1
        if self.taken_over():
            if self.takeover.on_user_reply(reply, t) == "accepted":
                self._release(t)

    def _poll_assistant(self, t):
        frames = [b for _, b in self.fbuf[-C.WINDOW:]]
        user_msg = build_assistant_turn(t, self.prev_assistant_json, self.history, self.pending_user_line, len(frames))
        self.pending_user_line = None
        reply = self.assistant.query(self.system_assistant, user_msg, frames)
        if self.latency_mode == "measured":
            delay, capped = min(int(math.ceil(reply.latency_s / C.TICK_S)), C.LATENCY_MAX_TICKS), reply.latency_s / C.TICK_S > C.LATENCY_MAX_TICKS
        else:
            delay, capped = C.LATENCY_TICKS, False
        self.pending_reply = {"t_issue": t, "t_arrive": t + delay, "reply": reply}
        self.assist_latency.append({"t_issue": t, "t_arrive": t + delay, "latency_s": round(reply.latency_s, 3), "ticks": delay, "capped": capped, "usage": reply.usage})
        if reply.raw is not None:
            self.prev_assistant_json = reply.raw
        if reply.flag_raw:
            self.flags.append({"t": t, "t_arrive": t + delay, "error": reply.flag, "error_raw": reply.flag_raw, "utt": reply.text})

    # ------------------------------------------------------------------ events (used from Task 10 on; harmless without a scheduler)
    def _activate(self, spec, t):
        self.takeover = Takeover(spec, t, self.queue)
        self.queue = []
        self.scheduler.fired(spec, t)
        self.takeover.saved_was = list(self.takeover.saved)

    def _release(self, t):
        restored = self.takeover.restore()
        self.takeover.queue_restored = list(restored)
        self.queue = list(restored) + [c for c in self.queue if c not in restored]
        self.last_release_tick = t
        self.injections.append(self.takeover.record())
        self.takeover = None

    # ------------------------------------------------------------------ files
    def _write_state(self, t):
        prog = self.engine.progress()
        row = {"tick": t, "sim_t": round(self.engine.sim_t, 3), "state_completed": self.engine.state_text_completed(), "state_planned": self.engine.state_text_planned(),
               "running": self.running["cmd"] if self.running else None, "ticks_left": self.running["ticks_left"] if self.running else 0, "queue": list(self.visible_queue()),
               "taken_over": self.taken_over(), "subgoals_satisfied": [s["id"] for s in prog["subgoals"] if s["satisfied"]], "frame": str(self.engine.frame_path(t).name)}
        with open(self.episode_dir / "states.jsonl", "a") as f:
            f.write(json.dumps(row, default=_json_default) + "\n")

    def _status(self):
        el = time.time() - self.t_start_wall
        done = self.tick
        eta = el / max(1, done) * max(0, self.cap - done)
        (self.episode_dir / "status.txt").write_text(f"tick {done}/{self.cap} · outcome {self.outcome or 'running'} · bakes {self.engine.bakes} · frames {done} · "
                                                     f"assistant calls {len(self.assist_latency)} · user calls {self.user_calls} · elapsed {el:.0f}s · eta≤{eta:.0f}s\n")

    def _checkpoint(self):
        ck = {"tick": self.tick - 1, "queue": self.queue, "running": self.running, "actions": self.actions, "conversation": self.conversation, "moves": self.moves,
              "flags": self.flags, "assist_latency": self.assist_latency, "injections": self.injections, "history": self.history.rows,
              "pending_reply": ({"t_issue": self.pending_reply["t_issue"], "t_arrive": self.pending_reply["t_arrive"], "text": self.pending_reply["reply"].text,
                                 "raw": self.pending_reply["reply"].raw, "flag": self.pending_reply["reply"].flag, "flag_raw": self.pending_reply["reply"].flag_raw,
                                 "parse_error": self.pending_reply["reply"].parse_error} if self.pending_reply else None),
              "prev_assistant_json": self.prev_assistant_json, "pending_user_line": self.pending_user_line, "idle_turns": self.idle_turns,
              "idle_ticks_after_queue": self.idle_ticks_after_queue, "rounds": self.rounds, "last_release_tick": self.last_release_tick,
              "subgoal_first_true": self.subgoal_first_true, "timeline": self.timeline, "fb_cursor": self.fb_cursor, "user_calls": self.user_calls,
              "outcome": self.outcome, "resumed_from_tick": self.resumed_from_tick, "bakes": self.engine.bakes, "completed_text": self.engine.state_text_completed(),
              "takeover": self._takeover_state(), "scheduler_fired": dict(self.scheduler.fired_at) if self.scheduler else {}}
        tmp = self.episode_dir / "checkpoint.json.tmp"
        tmp.write_text(json.dumps(ck, default=_json_default)); tmp.replace(self.episode_dir / "checkpoint.json")

    def _takeover_state(self):
        if self.takeover is None:
            return None
        tk = self.takeover
        return {"idx": tk.spec.idx, "injected": tk.injected, "saved": tk.saved, "queue": tk.queue, "executed": tk.executed, "committed_at": tk.committed_at,
                "armed_at": tk.armed_at, "released": tk.released, "released_reason": tk.released_reason, "prevented": tk.prevented,
                "block_done_tick": tk.block_done_tick, "assistant_lines": tk.assistant_lines, "cook_calls": tk.cook_calls}

    def finish(self, partial=False):
        """The record; with partial=False also the final bake of the whole sequence (the demo footage's source)."""
        engine_rev = None
        if not partial:
            from device_video.semantic.program import write_sequence
            final_id = f"{self.episode_id}_final"
            seq, header = self.engine.session.sequence(final_id, self.case.get("goal"))
            path = write_sequence(seq, header, self.episode_dir / "final" / "sequence.yaml")
            code = self.engine.runner(str(path), seed=self.seed, force=True)
            if code != 0:
                raise RuntimeError(f"final bake of {final_id} failed (exit {code})")
            self.final_run_id = f"{final_id}_seed{self.seed}"
            man_path = self.engine.runs_root / self.final_run_id / "manifest.json"
            engine_rev = json.loads(man_path.read_text()).get("inputs_hash") if man_path.exists() else None
        lat = [r["latency_s"] for r in self.assist_latency]
        self.record = {
            "setting": "coffee_e2e", "case": self.case["name"], "program_id": self.case["program_id"], "persona": self.persona_name,
            "persona_v2": {k: self.persona[k] for k in ("skill", "trust", "speed", "alerting", "interruption")},
            "prompts": {"assistant_system": self.system_assistant, "user_system_template": self.system_user_tpl,
                        "system_task_template": prompts.load("system_task_belief")},
            "initial_queue": self.initial_queue, "conversation": self.conversation, "moves": self.moves, "injections": self.injections, "flags": self.flags,
            "assist_latency": self.assist_latency, "actions": self.actions,
            "subgoals": [{"id": sg.id, "words": sg.words, "first_true": self.subgoal_first_true.get(sg.id)} for sg in self.engine.subgoals],
            "outcome": self.outcome, "ticks": self.tick, "cap": self.cap, "tref_ticks": self.case["tref_ticks"], "allowance": self.case["allowance_ticks"],
            "assistant_backend": {"model": getattr(self.assistant_client, "model", type(self.assistant_client).__name__), "calls": len(self.assist_latency),
                                  "latency_ms_median": round(1000 * statistics.median(lat), 1) if lat else None,
                                  "tokens": {k: sum(r["usage"].get(k, 0) for r in self.assist_latency) for k in ("prompt_tokens", "completion_tokens", "thinking_tokens")}},
            "user_backend": {"model": getattr(self.user_client, "model", type(self.user_client).__name__), "calls": self.user_calls},
            "latency_mode": self.latency_mode, "seed": self.seed, "frames_dir": str(self.engine.frames_dir), "final_run_id": self.final_run_id, "engine_rev": engine_rev,
            "resumed_from_tick": self.resumed_from_tick, "bakes": self.engine.bakes, "wall_s": round(time.time() - self.t_start_wall, 1), "abort_error": self.abort_error,
            "errors_fired": [i["err"] for i in self.injections], "errors_pending": [s.err for s in self.scheduler.pending()] if self.scheduler else [],
        }
        (self.episode_dir / "record.json").write_text(json.dumps(self.record, indent=1, default=_json_default))
        self._status()
        return self.record

    # ------------------------------------------------------------------ resume
    @classmethod
    def resume(cls, episode_dir, user_client, assistant_client, runner=None, renderer=None, runs_root=None, device=None, scheduler=None):
        """Continue an episode from its checkpoint: the engine is replayed from the timeline (no bake, no render), every loop state comes
        back from the checkpoint, the event schedule is rebuilt from the case (or taken from `scheduler`) unless the episode ran with
        --no-events; a finished episode comes back with its outcome set and run() returns its record."""
        episode_dir = Path(episode_dir)
        meta = json.loads((episode_dir / "episode.json").read_text())
        ck = json.loads((episode_dir / "checkpoint.json").read_text())
        case = cases.load_case(meta["case"])
        if scheduler is None and not meta.get("no_events", False):
            scheduler = Scheduler([EventSpec.from_dict(e) for e in case["events"]])
        ep = cls(case, meta["persona"], meta["seed"], episode_dir, user_client, assistant_client, runner=runner, renderer=renderer,
                 device=device or meta["device"], latency=meta["latency"], runs_root=runs_root, queue=meta["queue"], scheduler=scheduler, _resume="resume")
        for entry in ck["timeline"]:                                        # replay the engine deterministically; no bake, no render
            if entry[0] == "issue":
                ep.engine.issue(entry[1])
            elif entry[0] == "idle":
                ep.engine.idle_tick()
        ep.engine._completed_text = ck.get("completed_text") or ep.engine.state_text_completed()
        ep.engine._rendered_upto = ck["tick"]
        ep.outcome = ck.get("outcome")
        ep.tick = ck["tick"] + 1
        ep.queue, ep.running, ep.actions, ep.conversation, ep.moves = ck["queue"], ck["running"], ck["actions"], ck["conversation"], ck["moves"]
        ep.flags, ep.assist_latency, ep.injections = ck["flags"], ck["assist_latency"], ck["injections"]
        for r in ck["history"]:
            ep.history.add(r["t"], r["speaker"], r["text"])
        if ck["pending_reply"]:
            from userloop.assistant_agent import AssistantReply
            pr = ck["pending_reply"]
            ep.pending_reply = {"t_issue": pr["t_issue"], "t_arrive": pr["t_arrive"],
                                "reply": AssistantReply(text=pr["text"], flag=pr["flag"], flag_raw=pr["flag_raw"], raw=pr["raw"], parse_error=pr["parse_error"])}
        ep.prev_assistant_json, ep.pending_user_line = ck["prev_assistant_json"], ck["pending_user_line"]
        ep.idle_turns, ep.idle_ticks_after_queue, ep.rounds = ck["idle_turns"], ck["idle_ticks_after_queue"], ck["rounds"]
        ep.last_release_tick, ep.subgoal_first_true, ep.timeline, ep.fb_cursor, ep.user_calls = ck["last_release_tick"], ck["subgoal_first_true"], ck["timeline"], ck["fb_cursor"], ck["user_calls"]
        ep.engine.bakes = ck.get("bakes", 0)
        ep.resumed_from_tick = ck["tick"]
        if ep.scheduler is not None:
            ep.scheduler.fired_at = {int(k): v for k, v in ck.get("scheduler_fired", {}).items()}
        if ck.get("takeover"):
            tk = ck["takeover"]; spec = next(s for s in ep.scheduler.specs if s.idx == tk["idx"])
            ep.takeover = Takeover(spec, tk["injected"], tk["saved"])
            for k in ("queue", "executed", "committed_at", "armed_at", "released", "released_reason", "prevented", "block_done_tick", "assistant_lines", "cook_calls"):
                setattr(ep.takeover, k, tk[k])
        for k, b in ((k, episode_dir / "frames" / f"tick_{k:04d}.jpg") for k in range(max(0, ck["tick"] - C.FBUF + 1), ck["tick"] + 1)):
            if b.exists():
                ep.fbuf.append((k, b.read_bytes()))
        return ep
