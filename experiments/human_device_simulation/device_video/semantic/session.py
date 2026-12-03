"""One interactive session on a scene: commands go in one at a time, feedback and a state line come back, and at the end
the same sequence YAML and records a program produces (ACTION_SPACE.md Sec. 9). This is the interface a user model or a
person at the shell calls, the paper's action queue executed one command per turn with the resulting feedback returned
on the next turn (IVG Sec. 3.2, App. J.1).

    s = Session("microwave_v2")
    s.vocabulary()                 # the model-facing action space of this scene (text)
    s.state_text()                 # one line: parts, display, objects, hands, time
    s.step("open the microwave door")   # → {"status": "ok", "changes": {...}, "elapsed_s": ..., ...}
    s.finish(); seq, header = s.sequence("my_program")
"""
import math
import re

import numpy as np
from pathlib import Path

from device_video.semantic.action_space import all_templates, device_action_space, display_name, humanize, place_phrase, render_text
from device_video.semantic.device_logic import make_logic
from device_video.semantic.families import ActionResult, expander_for
from device_video.semantic import scene_graph
from device_video.semantic.state import State
from device_video.semantic.vocab import SceneGraph

UNKNOWN = "unknown_command"


GROUNDING_MODES = ("rules", "llm", "both")


class Session:
    def __init__(self, scene, seed=37, grounding="rules", model=None, client=None, cache_dir=None, initial_state=None):
        """grounding: "rules" (the deterministic Grounder), "llm" (a language model resolves every reference, IVG style) or
        "both" (the model decides, the rules are run alongside and disagreements are logged). llm/both need `model`
        (a Gemini model id) or a ready `client` with complete(prompt) -> text. initial_state: a program's overrides applied
        before the first command — "device": the logic's own fields (logic.apply_start_state, applied first), "ledger": {cid:
        {contents, flags}} (the older flat form puts the rows at the top level), "at": {prop: place anchor}; unknown names raise."""
        if grounding not in GROUNDING_MODES:
            raise ValueError(f"grounding must be one of {GROUNDING_MODES}, got {grounding!r}")
        self.scene = scene
        self.seed = int(seed)
        self.graph = SceneGraph(scene, variants=(initial_state or {}).get("variants"))   # cup variants (coffee_sim_realism Task 6)
        self.logic = make_logic(self.graph.dev)
        self.logic.absent = frozenset(self.graph.absent_props)             # cup variants not on the counter (condition phrases: "the cup")
        self.state = State.initial(self.graph, self.logic)
        self.ex = expander_for(self.graph, self.state, self.logic)
        self.grounding = grounding
        self.grounder = None
        if grounding != "rules":
            from device_video.semantic.llm_grounding import GeminiClient, LLMGrounder
            if client is None:
                if not model:
                    raise ValueError("grounding='llm'/'both' needs a model id (or a client)")
                client = GeminiClient(model)
            cache = Path(cache_dir) / f"{getattr(client, 'model', 'client')}.json" if cache_dir else None
            self.grounder = LLMGrounder(self.graph, client, cache_path=cache, reference=(grounding == "both"))
            self.ex.G = self.grounder
        self.initial_state = dict(initial_state or {})
        settle = {"id": "settle", "action": "idle", "duration_s": 1.0}
        self.initial_at = {}
        self.initial_rows = {}
        if self.initial_state:
            if "device" in self.initial_state:                               # the logic's own fields first: lights, dirty wand, … (plan 2 Task 5)
                self.logic.apply_start_state(self.initial_state["device"])
            rows = {k: v for k, v in self.initial_state.items() if k not in ("at", "device", "ledger", "variants")}
            nested = self.initial_state.get("ledger") or {}
            both = sorted(set(rows) & set(nested))
            if both:
                raise KeyError(f"initial_state: {', '.join(both)} given both at the top level and under ledger")
            rows.update(nested)
            self.initial_rows = rows
            if rows:
                if self.logic.ledger is None:
                    raise KeyError(f"{scene}: no ledger to apply an initial state to")
                self.logic.ledger.apply(rows)
            display = {}
            for pid, anchor in (self.initial_state.get("at") or {}).items():
                if pid not in self.graph.by_id or self.graph.by_id[pid].kind != "object":
                    raise KeyError(f"initial_state.at: no object {pid!r} in the scene")
                if anchor not in self.graph.anchors:
                    raise KeyError(f"initial_state.at: no place {anchor!r} in the scene")
                riders = self.ex._riders(self.graph.by_id[pid]) if hasattr(self.ex, "_riders") else []   # what rests on it at home goes with it
                before = self.state.pos(self.graph.by_id[pid]).copy()                                       # (the basket seated in the portafilter)
                self.state.obj_at[pid] = anchor
                self.state.positions[pid] = np.asarray(self.graph.anchors[anchor]["position"], float)
                for rid in riders:
                    self.state.positions[rid] = self.state.pos(self.graph.by_id[rid]) + self.state.positions[pid] - before
                display.update(self.logic.on_move(self.graph.by_id[pid], anchor))
                self.initial_at[pid] = anchor
            self.logic.note = None
            if display:
                settle["display"] = display
            self.logic.check_start_state()                                  # device fields and ledger rows agree (plan 2 Task 5)
        self.initial_words = self.initial_state_words() if self.initial_state else ""     # in words, before any command changes it
        fx0 = self.logic.initial_state_fx()
        if fx0:
            settle["state_fx"] = fx0                                        # containers that start non-empty show their level from frame 0
        lv0 = self.logic.levels_initial() if hasattr(self.logic, "levels_initial") else []
        if lv0:
            settle["level"] = lv0                                           # scalable fills at their start level from frame 0
        self.ex._emit(settle)
        self.space = device_action_space(self.graph, self.logic)
        self.results = []           # ActionResult per command, as program.expand_program records them
        self.feedback = []          # the model-facing record per command
        self.commands = []
        self.graphs = [scene_graph.build(self.graph, self.state, self.logic, self.ex.t)]   # the scene graph at every command boundary (index 0 = before the first command)
        self.changes = []           # scene_graph.diff per command (empty for a rejected one)
        self._finished = False

    # ---- what the model reads
    def vocabulary(self, goal=None):
        """The action-space block: TASK REQUIREMENTS AND ENVIRONMENT RULES, then SEMANTIC ACTION VOCABULARY AND GROUNDING
        INSTRUCTIONS (the two environment fields of the IVG user prompt, App. J.5)."""
        return render_text(self.space, goal)

    def prompt(self, goal=None, persona=None, queue=(), conversation=()):
        """The whole user-model prompt in the structure of IVG App. J.5, sections 1–4: role and task; persona and environment
        (the action-space block); the private state (state line, remaining queue, past commands with their feedback, the
        conversation); the response contract. The persona and the conversation are the caller's; queue = the commands still
        to run, conversation = [(who, text), ...]."""
        name = self.space["device_name"]
        out = ["1. ROLE AND TASK",
               f"  Role-play a human carrying out the task below at the {name} while an AI assistant observes and offers guidance. "
               "Remain in character, act independently, and respond to the assistant according to your persona. Do not expose the test setup.",
               "", "2. PERSONA AND ENVIRONMENT",
               f"  persona: {persona if persona else 'none given: an ordinary adult who has used this kind of appliance before'}",
               "", self.vocabulary(goal).rstrip("\n"),
               "", "3. CURRENT PRIVATE STATE", f"  state: {self.state_text()}", "  remaining action queue:"]
        out += [f"      {i}. {q}" for i, q in enumerate(queue, 1)] or ["      empty"]
        out.append("  past actions and feedback:")
        out += [f"      {i}. {feedback_line(fb)}" for i, fb in enumerate(self.feedback, 1)] or ["      none yet"]
        out.append("  conversation with the assistant:")
        out += [f"      {who}: {text}" for who, text in conversation] or ["      none yet"]
        out += ["", "4. RESPONSE",
                '  Return JSON with "utterance" (what you say now; "" to stay silent), "move" (silent, ask, challenge, accept, reject or answer) '
                'and "plan_update" ({"op": "keep"} to keep the queue; {"op": "append", "commands": [...]} to add to it; '
                '{"op": "replace", "commands": [...]} to replace what remains), every command exactly in one of the forms above. '
                "The harness executes the queue one command per turn and returns each command's feedback in section 3 on the next turn."]
        return "\n".join(out) + "\n"

    def state_text(self):
        return describe_state(self.graph, self.state, self.logic, self.ex.t, g=self.graphs[-1])

    def _listed_templates(self):
        """The forms a rejection points to: the available families' templates in table order for a device with its own family
        set, else the generic list."""
        if "family_set" in self.space:
            return [t for f in self.space["families"].values() if f["available"] for t in f["templates"]] + \
                [t for a in self.space.get("aliases", []) for t in a["templates"]]
        return all_templates()

    # ---- one command
    def step(self, sentence):
        if self._finished:
            raise RuntimeError("session finished")
        text = " ".join(str(sentence).split())
        self.commands.append(text)
        before = self._snapshot()
        try:
            req = self.ex.parse(text)
        except ValueError as e:
            res = ActionResult(text=text, family="?", status="rejected", feedback=f"unparsed: {e}")
            fb = {"status": "rejected", "command": text, "family": None, "code": UNKNOWN,
                  "message": "not a command I know; use one of the listed forms", "commands": self._listed_templates()}
        else:
            n0 = len(self.grounder.log) if self.grounder is not None else 0
            res = self.ex.run(req)
            if res.status == "planned" and req.family != "wait" and hasattr(self.logic, "advance"):   # the device's clocks run during a
                self.logic.advance(max(0.0, float(res.t_end - res.t_start)))                            # move or a press too (waits tick themselves)
            fb = self._feedback(res, before)
            if self.grounder is not None:
                for rec in self.grounder.log[n0:]:
                    rec["command"] = text
        self.results.append(res)
        self.feedback.append(fb)
        g = scene_graph.build(self.graph, self.state, self.logic, self.ex.t)
        self.changes.append(scene_graph.diff(self.graphs[-1], g))
        self.graphs.append(g)
        return fb

    def progress(self, subgoals):
        """The progress record of this session's graphs against a program's sub-goals (semantic/subgoals.py), or None without any."""
        from device_video.semantic import subgoals as subgoals_mod
        return None if subgoals is None else subgoals_mod.evaluate(subgoals, self.graphs, t_ref_s=self.ex.t)   # ex.t after finish(): retreat included

    def finish(self):
        if not self._finished:
            self.ex.finish()
            self._finished = True

    def sequence(self, program_id, goal=None):
        """The executor's sequence dict and the YAML header, byte-for-byte what expand_program wrote before sessions existed."""
        self.finish()
        header = [f"# Semantic program {program_id} on scene {self.scene} (generated by device_video.semantic.program; do not edit):"]
        if goal:
            header.append(f"# goal: {goal}")
        for r in self.results:
            header.append(f"#   {r.status:9s} {r.text}" + (f"  [{r.feedback}]" if r.status == "rejected" else ""))
        seq = {"sequence_id": program_id, "seed": self.seed, "scene": self.scene, "device": self.graph.device_key, "control_hz": 100,
               "settle_s": 0.15, "semantic": True}
        if self.initial_at:
            seq["initial_at"] = dict(self.initial_at)
        if self.graph.absent_props:                                        # cup variants not on the counter: the bake hides them
            seq["absent_props"] = list(self.graph.absent_props)
        if getattr(self.logic, "roast", "medium") != "medium":             # the beans' roast: the bake colours the beans (medium = as built)
            seq["roast"] = self.logic.roast                         # the executor starts these props at these places
        if self.initial_state:
            seq["initial_state_words"] = self.initial_words
        seq["steps"] = self.ex.steps
        return seq, header

    def sequence_so_far(self, sequence_id, goal=None, tail_s=1.2):
        """The prefix sequence of an open session (the user loop, coffee_user_simulation): the steps so far plus a planned tail idle of
        `tail_s` (effects and levels keep running in it), the same dict and header as sequence(); nothing is finalised — no retreat,
        the clock and the steps untouched, the session still accepts commands."""
        if self._finished:
            raise RuntimeError("session finished")
        header = [f"# Semantic program {sequence_id} on scene {self.scene} (generated by device_video.semantic.program; do not edit):"]
        if goal:
            header.append(f"# goal: {goal}")
        for r in self.results:
            header.append(f"#   {r.status:9s} {r.text}" + (f"  [{r.feedback}]" if r.status == "rejected" else ""))
        seq = {"sequence_id": sequence_id, "seed": self.seed, "scene": self.scene, "device": self.graph.device_key, "control_hz": 100,
               "settle_s": 0.15, "semantic": True}
        if self.initial_at:
            seq["initial_at"] = dict(self.initial_at)
        if self.graph.absent_props:                                        # cup variants not on the counter: the bake hides them
            seq["absent_props"] = list(self.graph.absent_props)
        if getattr(self.logic, "roast", "medium") != "medium":             # the beans' roast: the bake colours the beans (medium = as built)
            seq["roast"] = self.logic.roast
        if self.initial_state:
            seq["initial_state_words"] = self.initial_words
        seq["steps"] = list(self.ex.steps) + self.ex.plan_idle_steps(tail_s, "tail_idle")
        return seq, header

    def idle(self, seconds, flush_retreat=True, name="idle"):
        """Time passes without a command (the user loop's idle tick): pending retreats flush (unless flush_retreat is False: the loop's
        sub-tick pad after a command keeps the hands where they are), the device's wait chunks are emitted as idle steps (effects,
        levels, timers run), the device logic ticks, a scene graph is appended. Nothing is recorded in commands, results or feedback;
        `changes` stays parallel to `results`. Returns {"t", "effects", "notes"}."""
        if self._finished:
            raise RuntimeError("session finished")
        if flush_retreat:
            self.ex._flush_retreat()
        notes, effects = self.ex._emit_chunks(self.logic.wait_plan(float(seconds)), name)
        self.logic.tick(float(seconds))
        self.graphs.append(scene_graph.build(self.graph, self.state, self.logic, self.ex.t))
        return {"t": self.ex.t, "effects": effects, "notes": notes}

    def initial_state_words(self):
        """The program's starting state in words, for the page: "portafilter in the group head with 18 g of grounds, tamped, locked in, a spent puck; water tank 300 mL of water"."""
        parts = [f"{k} {v}" for k, v in self.logic.condition_words().items()] if "device" in self.initial_state else []
        for pid, anchor in self.initial_at.items():
            words = self.logic.ledger.words(pid) if self.logic.ledger is not None and self.logic.ledger.has(pid) else "empty"
            parts.append(f"{display_name(self.graph, self.graph.by_id[pid])} {place_phrase(self.graph, anchor)}" + (f" with {words}" if words != "empty" else ""))
        for cid in self.initial_rows:
            if cid in self.initial_at:
                continue
            name = display_name(self.graph, self.graph.by_id[cid]) if cid in self.graph.by_id else cid.replace("_", " ")
            parts.append(f"{name} {self.logic.ledger.words(cid)}")
        return "; ".join(parts)

    def grounding_record(self):
        """How references were resolved in this session: the mode and, with a model, its calls and agreement with the rules."""
        rec = {"mode": self.grounding}
        if self.grounder is not None:
            rec.update(self.grounder.summary())
            rec["log"] = self.grounder.log
        return rec

    # ---- feedback
    def _snapshot(self):
        return {"joints": dict(self.state.joints), "obj_at": dict(self.state.obj_at), "held": dict(self.state.held),
                "device": dict(self.logic.state_fields()), "t": self.ex.t}

    def _feedback(self, res, before):
        g = self.graph
        if res.status == "rejected":
            code, _, msg = res.feedback.partition(":")
            code = code.strip()
            msg = re.sub(r";\s*candidates \[.*\]$", "", msg.strip())
            fb = {"status": "rejected", "command": res.text, "family": res.family, "code": code, "message": humanize(msg, g)}
            if code == "ambiguous_reference":
                cands = [c for slot in res.grounded.values() if not slot.get("ok") for c in (slot.get("candidates") or [])]
                fb["candidates"] = [display_name(g, g.by_id[c]) for c in cands if c in g.by_id]
            return fb
        after = self._snapshot()
        changes = {}
        for part, q1 in after["joints"].items():
            q0 = before["joints"].get(part, 0.0)
            if abs(q1 - q0) < 1e-6:
                continue
            e = next((x for x in g.entities if x.kind in ("part", "control") and x.part == part), None)
            if e is None:
                continue
            name = display_name(g, e)
            c = e.control
            if e.kind == "part":
                f0, f1 = [(q - c["closed"]) / (c["open"] - c["closed"]) for q in (q0, q1)]
                changes[name] = f"{_opening(f0)} → {_opening(f1)}"
            elif c.get("level_deg"):
                l0, l1 = [int(round(q / math.radians(c["level_deg"]))) for q in (q0, q1)]
                changes[name] = f"{_level(l0)} → {_level(l1)}"
            else:
                changes[name] = f"{math.degrees(q0):.0f}° → {math.degrees(q1):.0f}°"
        for obj, a1 in after["obj_at"].items():
            a0 = before["obj_at"].get(obj)
            if a1 != a0:
                changes[display_name(g, g.by_id[obj])] = f"{place_phrase(g, a0)} → {place_phrase(g, a1)}"
        for k, v1 in after["device"].items():
            v0 = before["device"].get(k)
            if v0 != v1:
                changes[k] = f"{v0} → {v1}"
        return {"status": "ok", "command": res.text, "family": res.family, "message": _message(res.feedback, g), "changes": changes,
                "hand": res.hand, "elapsed_s": round(float(res.t_end - res.t_start), 2) if res.t_end is not None else 0.0,
                "t": round(float(res.t_end), 2) if res.t_end is not None else round(float(self.ex.t), 2)}


EFFECT_WORDS = {"display": "the display", "interior_light": "the interior light", "turntable": "the turntable", "fx_grind": "the grinder",
                "fx_brew": "coffee flowing", "fx_steam": "steam from the wand", "gauge_needle": "the pressure gauge", "output_sheet": "a page coming out",
                "fx_steam_fl": "steam from the pot on the front-left zone", "fx_hot_water": "hot water from the outlet", "fx_pour": "pouring"}


def _effect_words(effect):
    if effect in EFFECT_WORDS:
        return EFFECT_WORDS[effect]
    m = re.fullmatch(r"fx_(.+)_pour", effect)
    if m:
        return f"pouring from the {m.group(1).replace('_', ' ')}"
    if effect == "fx_scoop_ice":
        return "ice in the scoop"
    m = re.fullmatch(r"fx_zone_(fl|fr|rl|rr)", effect)
    if m:
        return f"the {ZONE_WORDS[m.group(1)]} zone glowing"
    return effect.replace("_", " ")


ZONE_WORDS = {"fl": "front-left", "fr": "front-right", "rl": "rear-left", "rr": "rear-right"}


def _message(feedback, graph):
    text = humanize(feedback, graph)
    text = re.sub(r"\s*\(-?\d+\.\d+ rad/m\)", "", text)
    m = re.search(r"; effects \[(.*)\]$", text)
    if m:
        effects = [x.strip("'\" ") for x in m.group(1).split(",") if x.strip()]
        text = text[:m.start()] + "; running: " + ", ".join(_effect_words(e) for e in effects)
    return text


def _opening(frac):
    return "closed" if frac < 0.05 else f"open {frac:.0%}"


def _level(level):
    return "off" if level <= 0 else f"level {level}"



def feedback_line(fb):
    """One feedback record as the line a prompt shows: ok with what changed, or rejected with the code and the reason."""
    if fb["status"] == "ok":
        what = "; ".join(f"{k} {v}" for k, v in fb["changes"].items()) or fb["message"]
        return f"ok  {fb['command']}  →  {what}"
    cands = f"; candidates: {', '.join(fb['candidates'])}" if fb.get("candidates") else ""
    return f"rejected ({fb['code']})  {fb['command']}  →  {fb['message']}{cands}"


def describe_state(graph, state, logic, t, g=None):
    """One line a person would read: parts, knobs, the device's logical state, where the objects are, the hands, the time.
    Read from the scene graph `g` (built here when not given): part openings, knob levels, object places and the hands come
    from its nodes and edges; the device's words and the containers' words stay the logic's and the ledger's."""
    g = g or scene_graph.build(graph, state, logic, t)
    nodes = g["nodes"]
    parts = []
    for e in graph.of_kind("part"):
        parts.append(f"{display_name(graph, e)} {_opening(nodes[e.id]['attrs']['open'])}")
    for e in graph.of_kind("control"):
        if e.control.get("type") == "knob" and "level" in nodes[e.id]["attrs"]:
            parts.append(f"{display_name(graph, e)} {_level(nodes[e.id]['attrs']['level'])}")
    dev = logic.describe()
    if dev:
        parts.append(dev)
    for e in graph.of_kind("object"):
        at = scene_graph.edges_from(g, "at", e.id)
        anchor = (e.anchor if at[0]["to"] == "home" else at[0]["to"]) if at else None
        parts.append(f"{display_name(graph, e)} {place_phrase(graph, anchor)}")
    if logic.ledger is not None:                                             # what every container holds (the user model reads it as text)
        names = {e.id: display_name(graph, e) for e in graph.of_kind("object")}
        names.update({"hopper": "hopper", "water_tank": "water tank", "drip_tray": "drip tray"})
        for cid in logic.ledger.unit:
            w = logic.ledger.words(cid)
            if w != "empty":
                parts.append(f"{names.get(cid, cid.replace('_', ' '))} {w}")
    held = [f"{h} hand holds the {display_name(graph, graph.by_id[e['from']])}" for h in scene_graph.HANDS
            for e in g["edges"] if e["type"] == "held_by" and e["to"] == f"{h}_hand"]
    parts.append("; ".join(held) if held else "hands empty")
    return f"t {t:.1f} s · " + " · ".join(parts)              # the executor's clock (retreat and end hold included), not the graph's
