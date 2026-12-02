"""One episode of the closed loop on the Blender engine: the coffee loop's tick order (guards · snap · scheduler · max-hold · deliver ·
idle user turn · assistant poll · engine step) on SoftwareEngine. No bake and no final render: the frames are the server's per-tick
captures, the demo video is cut from them at the end. The record has the coffee record's keys."""
import json
import statistics
import time
from pathlib import Path

from swsim import actions as actions_mod
from swsim.engine import SoftwareEngine
from swsim.loop import cases, constants as C, frames, prompts
from swsim.loop.assistant_agent import AssistantAgent, History, build_assistant_system, build_assistant_turn
from swsim.loop.events import EventSpec, Scheduler, Takeover
from swsim.loop.user_agent import UserAgent, apply_plan_update, build_user_system, build_user_turn


class Episode:
    def __init__(self, case, persona_name, seed, episode_dir, user_client, assistant_client, blender_client, latency="fixed", scheduler=None,
                 wall_budget_s=C.WALL_BUDGET_S, no_events=False):
        self.case, self.persona_name, self.seed = case, persona_name, int(seed)
        self.persona = cases.load_personas()[persona_name]
        self.episode_dir = Path(episode_dir); self.episode_dir.mkdir(parents=True, exist_ok=True)
        self.episode_id = self.episode_dir.name
        self.user_client, self.assistant_client = user_client, assistant_client
        self.user, self.assistant = UserAgent(user_client), AssistantAgent(assistant_client)
        self.latency_mode, self.wall_budget = latency, wall_budget_s
        self.fs = actions_mod.load_set()
        self.engine = SoftwareEngine(case["prog"], blender_client, fs=self.fs, frames_dir=self.episode_dir / "frames")
        self.scheduler = scheduler if scheduler is not None else (None if no_events else Scheduler([EventSpec.from_dict(e) for e in case["events"]]))
        self.rules_text = cases.rules_text()
        self.forms = actions_mod.forms(self.fs)
        self.step_names = [f"{sg.id} = {sg.words}" for sg in self.engine.subgoals]
        self.system_user_tpl = build_user_system(case, self.persona, self.rules_text, self.forms, self.step_names)
        self.system_assistant = build_assistant_system(case, self.persona, self.rules_text, self.forms, [sg.id for sg in self.engine.subgoals])
        self.tick = 0
        self.queue = list(case["actions"])
        self.initial_queue = list(self.queue)
        self.running = None
        self.actions = self.engine.actions
        self.conversation, self.moves, self.flags, self.assist_latency, self.injections = [], [], [], [], []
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
        self.fb_cursor = 0
        self.user_calls = 0
        self.t_start_wall = time.time()
        self.record = None
        self.abort_error = None
        (self.episode_dir / "episode.json").write_text(json.dumps({"case": case["name"], "persona": persona_name, "seed": self.seed, "latency": latency,
                                                                   "no_events": self.scheduler is None}))
        (self.episode_dir / "states.jsonl").write_text("")

    # ------------------------------------------------------------------ the loop
    def run(self):
        try:
            while self.outcome is None:
                self.tick_once()
        except Exception as e:
            self.outcome, self.abort_error = "aborted:error", f"{type(e).__name__}: {e}"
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
        if time.time() - self.t_start_wall > self.wall_budget:
            self.outcome = "aborted:wall_clock"; return
        if t >= self.cap:
            self.outcome = "timeout"; return
        if self.idle_turns >= C.IDLE_TURNS:
            self.outcome = "aborted:user_idle"; return
        p = self.engine.frame_path(t)
        if p is not None and p.exists():
            self.fbuf.append((t, frames.jpeg_of(p)))
            self.fbuf = self.fbuf[-C.FBUF:]
        self._write_state(t)
        turned = False
        if self.scheduler is not None and not self.taken_over():
            spec = self.scheduler.ready(t, [a["cmd"] for a in self.actions if a["status"] == "finished"], self.queue[0] if self.queue else None,
                                        self.engine.graph(), self.last_release_tick, queue=self.queue)
            if spec is not None and self.running is None:
                self._activate(spec, t)
                self.user_turn(t); turned = True
        if self.taken_over() and self.takeover.max_hold(t):
            self._release(t)
            if not turned:
                self.user_turn(t); turned = True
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
        if not turned and t % C.POLL == 0 and not self.visible_queue() and self.running is None:
            self.user_turn(t); turned = True
        if self.pending_reply is None and t % C.POLL == 0:
            self._poll_assistant(t)
        self._engine_step(t)
        self.tick = t + 1
        if self.running is None:
            prog = self.engine.progress()
            for sg in prog["subgoals"]:
                if sg["satisfied"] and sg["id"] not in self.subgoal_first_true:
                    self.subgoal_first_true[sg["id"]] = t + 1
            if prog["success"] and not self.visible_queue():
                self.outcome = "won"
        if self.outcome is None and self.idle_ticks_after_queue >= C.IDLE_TAIL:
            self.outcome = "timeout"
        self._status()

    # ------------------------------------------------------------------ engine
    def _engine_step(self, t):
        if self.running is None:
            while self.visible_queue():                                      # a rejected sentence costs no tick: the next one is issued at once
                cmd = self.visible_queue().pop(0)
                if self._issue(cmd, t):
                    break
        self.engine.idle_tick()                                              # exactly one server tick per loop tick
        if self.running is not None:
            a = self.actions[self.running["i"]]
            if a["status"] == "finished":
                self._complete(t)
            elif a["status"] == "failed":
                if self.taken_over():
                    self.takeover.rejected.append(a["cmd"])
                    if a["cmd"] in self.takeover.executed:
                        self.takeover.executed.remove(a["cmd"])
                    if not self.takeover.queue:
                        self.takeover.on_block_done(t + 1)
                self.running = None
            else:
                self.running["ticks_left"] -= 1
        if self.running is None and not self.visible_queue():
            self.idle_ticks_after_queue += 1
        else:
            self.idle_ticks_after_queue = 0

    def _issue(self, cmd, t):
        res = self.engine.issue(cmd, kind="takeover" if self.taken_over() else "user")
        row = self.actions[-1]
        if self.taken_over():
            self.takeover.on_issue(cmd, t, ok=(res.status == "succeeded"))
        if res.status != "succeeded":
            if self.taken_over() and not self.takeover.queue:
                self.takeover.on_block_done(t)
            return False
        self.running = {"cmd": cmd, "i": row["i"], "ticks_left": res.ticks, "t_issue": t}
        return True

    def _complete(self, t):
        self.running = None
        if self.taken_over() and not self.takeover.queue:
            self.takeover.on_block_done(t + 1)

    # ------------------------------------------------------------------ agents
    def _active_line(self):
        d = self.engine.graph()["nodes"]["blender"]["attrs"]
        return f"{d.get('active') or 'nothing'} ({str(d.get('mode', 'OBJECT')).lower()} mode), workspace {d.get('workspace') or 'Layout'}"

    def user_turn(self, t, just_said=None):
        running = {"cmd": self.running["cmd"], "ticks_left": self.running["ticks_left"]} if self.running else None
        conv = [("assistant" if r["speaker"] == "vlm" else "you", r["text"]) for r in self.conversation if r["text"]]
        task_text = reminder = None
        if self.taken_over():
            task_text = self.takeover.task_text(prompts.load("mistake_lines")[self.takeover.mistake_key])
            reminder = prompts.load("system_task_reminder")
        fb_rows = [a for a in self.actions[self.fb_cursor:] if a["status"] != "running"] or self.actions[-1:]
        sysf, usr = build_user_turn(self.system_user_tpl, self.persona, self.engine.state_text_completed(), running, self.visible_queue(), self.actions,
                                    conv, task_text, reminder, t, self._active_line(), feedback=fb_rows)
        self.fb_cursor = len(self.actions) - (1 if self.running else 0)
        reply = self.user.turn(sysf, usr)
        self.user_calls += 1
        new_q, applied = apply_plan_update(self.queue, self.running["cmd"] if self.running else None, reply.op, reply.actions, self.taken_over())
        if applied in ("append", "replace"):
            self.queue = new_q
        self.conversation.append({"speaker": "human", "t": t, "text": reply.utterance, "move": reply.move, "op": reply.op, "applied_op": applied,
                                  "close": reply.close_conversation, "round": self.rounds, "assistant_error_call": reply.assistant_error_call,
                                  "human_json": reply.raw, "parse_error": reply.parse_error, "actions": reply.actions, "just_said": just_said})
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
        if self.taken_over() and self.takeover.on_user_reply(reply, t) == "accepted":
            self._release(t)

    def _poll_assistant(self, t):
        frs = [b for _, b in self.fbuf[-C.WINDOW:]]
        user_msg = build_assistant_turn(t, self.prev_assistant_json, self.history, self.pending_user_line, len(frs))
        self.pending_user_line = None
        reply = self.assistant.query(self.system_assistant, user_msg, frs)
        if self.latency_mode == "measured":
            import math
            delay = min(int(math.ceil(reply.latency_s / C.TICK_S)), C.LATENCY_MAX_TICKS)
            capped = reply.latency_s / C.TICK_S > C.LATENCY_MAX_TICKS
        else:
            delay, capped = C.LATENCY_TICKS, False
        self.pending_reply = {"t_issue": t, "t_arrive": t + delay, "reply": reply}
        self.assist_latency.append({"t_issue": t, "t_arrive": t + delay, "latency_s": round(reply.latency_s, 3), "ticks": delay, "capped": capped, "usage": reply.usage})
        if reply.raw is not None:
            self.prev_assistant_json = reply.raw
        if reply.flag_raw:
            self.flags.append({"t": t, "t_arrive": t + delay, "error": reply.flag, "error_raw": reply.flag_raw, "utt": reply.text})

    # ------------------------------------------------------------------ events
    def _activate(self, spec, t):
        self.takeover = Takeover(spec, t, self.queue)
        self.queue = []
        self.scheduler.fired(spec, t)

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
        p = self.engine.frame_path(t)
        row = {"tick": t, "sim_t": round(self.engine.sim_t, 3), "state_completed": self.engine.state_text_completed(), "state_planned": self.engine.state_text_planned(),
               "running": self.running["cmd"] if self.running else None, "ticks_left": self.running["ticks_left"] if self.running else 0,
               "queue": list(self.visible_queue()), "taken_over": self.taken_over(), "subgoals_satisfied": [s["id"] for s in prog["subgoals"] if s["satisfied"]],
               "frame": p.name if p else None, "graph": self.engine.graph()}
        with open(self.episode_dir / "states.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")

    def _status(self):
        el = time.time() - self.t_start_wall
        (self.episode_dir / "status.txt").write_text(f"tick {self.tick}/{self.cap} · outcome {self.outcome or 'running'} · assistant calls {len(self.assist_latency)} · "
                                                     f"user calls {self.user_calls} · injections {len(self.injections)} · elapsed {el:.0f}s\n")

    def finish(self, partial=False):
        lat = [r["latency_s"] for r in self.assist_latency]
        prog = self.engine.progress()
        self.record = {
            "setting": "blender_e2e", "case": self.case["name"], "program_id": self.case["program_id"], "software": "blender", "persona": self.persona_name,
            "persona_v2": {k: self.persona[k] for k in ("skill", "trust", "speed", "alerting", "interruption")},
            "prompts": {"assistant_system": self.system_assistant, "user_system_template": self.system_user_tpl, "system_task_template": prompts.load("system_task_belief")},
            "initial_queue": self.initial_queue, "conversation": self.conversation, "moves": self.moves, "injections": self.injections, "flags": self.flags,
            "assist_latency": self.assist_latency, "actions": self.actions,
            "subgoals": [{**sg, "first_true_tick": self.subgoal_first_true.get(sg["id"])} for sg in prog["subgoals"]],
            "progress": {k: prog[k] for k in ("success", "n_satisfied", "n_subgoals")},
            "outcome": self.outcome, "ticks": self.tick, "cap": self.cap, "tref_ticks": self.case["tref_ticks"], "allowance": self.case["allowance_ticks"],
            "assistant_backend": {"model": getattr(self.assistant_client, "model", type(self.assistant_client).__name__), "calls": len(self.assist_latency),
                                  "latency_ms_median": round(1000 * statistics.median(lat), 1) if lat else None,
                                  "tokens": {k: sum(r["usage"].get(k, 0) for r in self.assist_latency) for k in ("prompt_tokens", "completion_tokens", "thinking_tokens")}},
            "user_backend": {"model": getattr(self.user_client, "model", type(self.user_client).__name__), "calls": self.user_calls},
            "latency_mode": self.latency_mode, "seed": self.seed, "frames_dir": str(self.engine.frames_dir), "wall_s": round(time.time() - self.t_start_wall, 1),
            "abort_error": self.abort_error, "errors_fired": [i["err"] for i in self.injections],
            "errors_pending": [s.err for s in self.scheduler.pending()] if self.scheduler else [], "state_final": self.engine.state_text_planned(),
        }
        (self.episode_dir / "record.json").write_text(json.dumps(self.record, indent=1))
        self._status()
        return self.record
