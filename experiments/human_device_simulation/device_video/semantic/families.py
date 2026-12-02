"""Action families (ACTION_SPACE.md Sec. 3): parse an action sentence into a family with raw arguments, ground and
normalize the arguments, check the precondition, and expand the action into execution primitives (the sequence-YAML steps
the compiler already understands). Hand choice, stand-offs, press depth, grips, pacing and the re-grips of a long turn are
executor decisions taken here from the adapter; display states come from the device logic, never from the request."""
import math
import re

from device_video.semantic.ledger import SUBSTANCE_WORDS
from dataclasses import dataclass, field

import numpy as np

from device_video.semantic import quantities as Q
from device_video.semantic.grounding import Grounder
from device_video.semantic.vocab import INSIDE_REGION
from device_video import motion as motion_mod

FAMILIES = {   # family → (signature, one-line meaning) — the model-facing vocabulary, also printed on the page
    "go_to": ("go_to(Ref[place])", "approach a place or object; needs locomotion (fixed feet today: succeeds only when already within reach)"),
    "look_at": ("look_at(Ref)", "turn head and gaze to an entity"),
    "press": ("press(Ref[control], hold: Dur = 0.3 s, times: Count = 1)", "push a key; the device consumes the measured activation"),
    "turn": ("turn(Ref[control], to: Setting | by: Extent)", "turn a knob or dial to a setting or by an angle; re-grips every ≤ 75°"),
    "set": ("set(Ref[control | zone | device], Setting)", "reach a setting by the control's own means: a knob turn or a key sequence"),
    "open": ("open(Ref[part], to: Frac = 1)", "drive a door, drawer, rack or tray to a fraction of its travel"),
    "close": ("close(Ref[part], to: Frac = 0)", "the same toward the closed end"),
    "pick_up": ("pick_up(Ref[object])", "grasp and lift (only as the first half of a move in this executor)"),
    "place": ("place(Ref[held], Rel, Ref[place])", "set a held object down on / in a place (second half of a move)"),
    "move": ("move(Ref[object], Rel, Ref[place])", "pick up, carry and set down"),
    "pour": ("pour(Qty | all | half, of: Substance, from: Ref[container], into: Ref[container])", "pick the source up, pour what fits into the destination, set it back (the contents ledger moves the amount)"),
    "add": ("add(Qty, of: Substance, into: Ref[container])", "the substance's own container (the scoop for ice) is fetched, poured and set back"),
    "wait": ("wait(Dur)", "let time pass; device timers, displays and effects run"),
}
REL_WORDS = ("onto", "on top of", "on", "into", "in", "inside", "under", "underneath", "next to", "beside", "to")
BLOCKED_PARTS = {("induction_range", "oven_door"): "the oven door swings down 0.56 m into the person at this stance (fixed feet)",
                 ("induction_range", "drawer"): "the drawer handle is 0.10 m above the floor: out of reach at this stance",
                 ("induction_range", "rack"): "the rack is behind the closed oven door"}
PANEL_KINDS = ("control",)


TURN_TOL = math.radians(0.5)     # a dial target this close past a joint end stop is the end stop: joint ranges are written with two decimals
                                 # (the range knob stops at 4.71 rad, level 9 is 4.7124 rad)


@dataclass
class ActionRequest:
    text: str
    family: str
    args: dict                      # raw argument strings
    hand: str = None                # explicit hand preference ("with my left hand")
    alias: str = None               # the alias the sentence was said with (family_set), None for a primitive form


@dataclass
class ActionResult:
    text: str
    family: str
    status: str = "pending"         # succeeded | rejected | planned
    args: dict = field(default_factory=dict)
    grounded: dict = field(default_factory=dict)
    normalized: dict = field(default_factory=dict)
    steps: list = field(default_factory=list)       # step ids this action expanded into
    t_start: float = None
    t_end: float = None
    feedback: str = ""
    achieved: dict = field(default_factory=dict)
    hand: str = None
    alias: str = None               # the alias the command was said with (None: a primitive form)

    def as_record(self):
        return {k: v for k, v in self.__dict__.items()}


# ---------------------------------------------------------------- parsing an action sentence
_HAND_RE = re.compile(r"\s+with (?:my |the |your )?(left|right) hand\s*$", re.I)
_PATTERNS = [
    ("look_at", re.compile(r"^(?:look at|look to|glance at)\s+(?P<ref>.+)$", re.I)),
    ("wait", re.compile(r"^(?:wait|pause|hold on)(?: for)?\s+(?P<dur>.+)$", re.I)),
    ("go_to", re.compile(r"^(?:go to|walk to|step to|approach)\s+(?P<ref>.+)$", re.I)),
    ("close", re.compile(r"^(?:push|slide|swing|fold|close)\s+(?P<ref>.+?)\s+(?:back in|back|in|closed|shut)(?:\s+to\s+(?P<frac>.+))?$", re.I)),
    ("press", re.compile(r"^(?:hold)\s+(?P<ref>.+?)\s+for\s+(?P<hold>.+)$", re.I)),
    ("press", re.compile(r"^(?:press|push|tap|hit)\s+(?P<ref>.+?)(?:\s+(?P<times>once|twice|three times|four times|\d+ times))?(?:\s+for\s+(?P<hold>.+))?$", re.I)),
    ("turn", re.compile(r"^(?:turn|rotate|twist)\s+(?P<ref>.+?)\s+to\s+(?P<to>.+)$", re.I)),
    ("turn", re.compile(r"^(?:turn|rotate|twist)\s+(?P<ref>.+?)\s+(?:by\s+)?(?P<extent>(?:(?:a|an|one|two|three|four|five|half|quarter|\d[\d./]*)\b.*?\b(?:clockwise|counter-?clockwise|anticlockwise|anti-clockwise)"
                       r"|(?:clockwise|counter-?clockwise|anticlockwise|anti-clockwise)\s+.+))$", re.I)),
    ("set", re.compile(r"^(?:set|adjust|put)\s+(?P<ref>.+?)\s+(?:to|at|on)\s+(?P<value>.+)$", re.I)),
    ("set", re.compile(r"^(?:switch|turn)\s+(?P<ref>.+?)\s+(?P<value>on|off)$", re.I)),
    ("open", re.compile(r"^(?:open|pull out|pull open|pull|swing out|swing open|slide out)\s+(?P<ref>.+?)"
                        r"(?:\s+(?:to|by)\s+(?P<frac>.+)|\s+(?P<frac_word>fully|completely|all the way|wide open|entirely|halfway|half way))?$", re.I)),
    ("close", re.compile(r"^(?:close|shut|push in|push closed|push|swing in|swing back|slide in)\s+(?P<ref>.+?)(?:\s+(?:to)\s+(?P<frac>.+))?$", re.I)),
    ("pour", re.compile(r"^pour\s+(?P<body>.+?)\s+(?:from|out of)\s+(?P<src>.+?)\s+(?:into|in|to)\s+(?P<dst>.+)$", re.I)),
    ("add", re.compile(r"^add\s+(?P<qty>.+?)\s+of\s+(?P<substance>.+?)\s+(?:to|into)\s+(?P<dst>.+)$", re.I)),
    ("pick_up", re.compile(r"^(?:pick up|grab|take|lift)\s+(?P<ref>.+)$", re.I)),
    ("place", re.compile(r"^(?:put|place|set down|put down)\s+(?P<obj>.+?)\s+(?P<back>back(?: where it was| where it came from| in its place)?)$", re.I)),
    ("place", re.compile(r"^(?:put|place|set down)\s+(?P<obj>.+?)\s+(?P<rel>onto|on top of|on|into|in|inside|under|underneath|next to|beside)\s+(?P<place>.+)$", re.I)),
    ("move", re.compile(r"^(?:move|bring|carry|return)\s+(?P<obj>.+?)\s+(?P<back>back(?: where it was| where it came from| in its place| to the counter)?)$", re.I)),
    ("move", re.compile(r"^(?:move|bring|carry)\s+(?P<obj>.+?)\s+(?P<rel>onto|on top of|on|into|in|inside|under|underneath|next to|beside|to)\s+(?P<place>.+)$", re.I)),
]


def parse_action(text):
    t = " ".join(text.strip().split()).rstrip(".")
    hand = None
    m = _HAND_RE.search(t)
    if m:
        hand = m.group(1).lower(); t = t[:m.start()]
    for family, rx in _PATTERNS:
        m = rx.match(t)
        if m:
            args = {k: v for k, v in m.groupdict().items() if v is not None}
            if "frac_word" in args:
                args["frac"] = args.pop("frac_word")
            if family == "pour":
                args["qty"], args["substance"] = _pour_body(args.pop("body"))
            return ActionRequest(text=text, family=family, args=args, hand=hand)
    raise ValueError(f"not an action sentence I know: {text!r} (families: {', '.join(FAMILIES)})")


def _pour_body(body):
    """"18 g of grounds" → ("18 g", "grounds"); "the espresso" → (None, "espresso"); "half of the milk" → ("half", "milk");
    "all" → ("all", None); "3 scoops" → ("3 scoops", None)."""
    t = body.strip()
    if " of " in t:
        q, _, sub = t.partition(" of ")
        q = q.strip().lower()
        sub = re.sub(r"^(?:the|some)\s+", "", sub.strip().lower())
        return (q if q not in ("all", "everything") else "all"), sub
    low = t.lower()
    if low in ("all", "everything", "half", "it", "all of it"):
        return low.replace(" of it", ""), None
    if re.match(r"^(?:\d|a |an |one |two |three |four |five |half |quarter )", low):
        return low, None
    return None, re.sub(r"^(?:the|some)\s+", "", low)


SUBSTANCE_SOURCE = {"beans": "bean_bag", "milk": "milk_carton", "water": "water_pitcher", "grounds": "dosing_cup", "ice": "ice_bucket", "tablet": "tablet_tub"}
SUBSTANCE_KEYS = {v: k for k, v in SUBSTANCE_WORDS.items()}      # "hot water" -> hot_water: the words the slots advertise, back to ledger keys
SCOOP_G = 25.0
POUR_RATE = {"mL": 60.0, "g": 20.0}            # how fast a pour runs, per unit per second (the tilt-and-hold duration)


# ---------------------------------------------------------------- expansion
class Expander:
    SETTLE = 0.15
    PRESS_HOLD_S = (0.05, 5.0)             # how long a typed key press may hold (press … for <s>; action_space prints it); a device family
                                           # may hold longer through _press_entity(hold_max_s=…)

    def __init__(self, graph, state, logic):
        self.g, self.state, self.logic = graph, state, logic
        self.G = Grounder(graph)
        self.steps = []
        self.k = 0
        self.pending_retreat = {}          # hand → anchor the hand is still raised at
        self.t = 0.0                       # running sequence time (same schedule rule as motion._schedule)
        cams = (getattr(graph, "info", None) or {}).get("camera_config") or {}
        self._subject_camera = (cams.get("detail") or {}).get("mode") == "subject"     # only such scenes tag steps with a subject

    def parse(self, text):
        """The sentence as an ActionRequest; a device with its own family set overrides this (coffee_families)."""
        return parse_action(text)

    # -- helpers
    def _emit(self, step):
        """Append a step; keep the running clock the way motion._schedule does (overlap steps do not advance it)."""
        self.k += 1
        step = {"id": f"a{self.k:02d}_{step['id']}", **{k: v for k, v in step.items() if k != "id"}}
        if "subject" not in step and self._subject_camera:                              # the effect close-up camera frames this (plan 1 Task 6)
            subject = step.get("over") or step.get("place") or step.get("anchor") or step.get("target") or step.get("look")
            if subject:
                step["subject"], step["subject_kind"] = subject, self._subject_kind(subject)
        self.steps.append(step)
        if not step.get("overlap"):
            dur = float(step.get("duration_s", 0.0)) + float(step.get("hold_s", 0.0))
            if step["action"] in ("reach", "pregrasp"):
                dur += self.SETTLE
            self.t += dur
        return step["id"]

    def _subject_kind(self, anchor):
        """container | control | part | place | object — which default camera pose frames the anchor (scene config cameras.detail.default)."""
        is_container = lambda e: bool(getattr(self.logic, "container_of", lambda x: None)(e))
        if anchor.startswith("prop_home."):
            e = self.g.by_id.get(anchor[10:])
            return "container" if e is not None and is_container(e) else "object"
        for e in self.g.by_id.values():
            if getattr(e, "anchor", None) != anchor:
                continue
            if e.kind == "control":
                return "control"
            if e.kind == "part":
                return "part"
            if e.kind == "region":
                if is_container(e):
                    return "container"
                for pid, at in self.state.obj_at.items():
                    if at == anchor and pid in self.g.by_id and is_container(self.g.by_id[pid]):
                        return "container"
                return "place"
        return "place"

    def _hand_for(self, pos, pref=None, also=()):
        """The free hand whose shoulder is nearest to the target (and, for a carry, to every point of the carry)."""
        free = [h for h in ("left", "right") if h not in self.state.held]
        if pref:
            if pref not in free:
                raise _Reject("precondition_failed", f"the {pref} hand is holding {self.state.held.get(pref)}")
            return pref
        if not free:
            raise _Reject("precondition_failed", "both hands are holding objects")
        pts = [np.asarray(pos, float)] + [np.asarray(p, float) for p in also]
        return min(free, key=lambda h: max(float(np.linalg.norm(p - self.g.shoulders[h])) for p in pts))

    def _dist(self, hand, pos):
        return float(np.linalg.norm(np.asarray(pos) - self.g.shoulders[hand]))

    def _flush_retreat(self, except_hand=None, except_panel=False):
        for hand, anchor in list(self.pending_retreat.items()):
            if hand == except_hand and except_panel:
                continue
            self._emit({"id": f"{hand}_back", "action": "retreat", "hand": hand, "duration_s": 1.4})
            self.state.hands_at[hand] = None
            del self.pending_retreat[hand]

    def _approach(self, hand, target, grip, standoff_reach, standoff_align, name, panel=True):
        """look_at (overlapping), reach (unless the hand is already raised at a panel), pregrasp."""
        self._flush_retreat(except_hand=hand, except_panel=panel)
        self._emit({"id": f"look_{name}", "action": "look_at", "target": target.anchor, "duration_s": 0.6, "overlap": True})
        raised = self.pending_retreat.pop(hand, None)
        if raised is None or not panel:
            d = self._dist(hand, target.pos)
            self._emit({"id": f"reach_{name}", "action": "reach", "hand": hand, "target": target.anchor, "grip": grip,
                        "duration_s": round(min(2.0, max(1.2, 0.8 + 1.4 * d)), 2), "standoff_m": standoff_reach})
        self._emit({"id": f"align_{name}", "action": "pregrasp", "hand": hand, "target": target.anchor, "grip": grip, "duration_s": 0.5 if raised is None else 0.6,
                    "standoff_m": standoff_align})
        self.state.hands_at[hand] = target.anchor

    def _release(self, hand, target, name, standoff=0.05):
        self._emit({"id": f"release_{name}", "action": "release", "hand": hand, "target": target.anchor, "standoff_m": standoff, "duration_s": 0.5})
        self.pending_retreat[hand] = target.anchor

    def _display(self, step, changes):
        if changes:
            step["display"] = changes
        return step

    def ground(self, phrase, kinds, res, slot):
        gr = self.G.ground(phrase, self.state, kinds)
        res.grounded[slot] = gr.as_record()
        if not gr.ok:
            raise _Reject(gr.reason.split(" ")[0], f"{slot} '{phrase}': {gr.reason}" + (f"; candidates {[c.id for c in gr.candidates]}" if gr.candidates else ""))
        return gr.entity

    # -- the entry point
    def run(self, req):
        res = ActionResult(text=req.text, family=req.family, args=dict(req.args), hand=req.hand, alias=req.alias)
        n0 = len(self.steps)
        t0 = self.t
        try:
            getattr(self, f"fam_{req.family}")(req, res)
            res.status = "planned"
        except _Reject as e:
            res.status = "rejected"
            res.feedback = f"{e.code}: {e.msg}"
            del self.steps[n0:]
            self.t = t0
            return res
        except ValueError as e:
            res.status = "rejected"
            res.feedback = f"unsupported_value: {e}"
            del self.steps[n0:]
            self.t = t0
            return res
        res.steps = [s["id"] for s in self.steps[n0:]]
        res.t_start, res.t_end = t0, self.t
        return res

    def finish(self):
        self._flush_retreat()
        self._emit({"id": "end", "action": "idle", "duration_s": 1.0})

    # -- families
    def fam_look_at(self, req, res):
        e = self.ground(req.args["ref"], None, res, "target")
        if e.anchor is None:
            raise _Reject("precondition_failed", f"{e.id} has no look point")
        self._flush_retreat()
        self._emit({"id": f"look_{e.id}", "action": "look_at", "target": e.anchor, "duration_s": 0.8})
        self._emit({"id": "gaze_hold", "action": "idle", "duration_s": 0.6})
        self.state.remember("look_at", e)
        res.feedback = f"looking at {e.id}"

    def fam_wait(self, req, res):
        dur = Q.parse_duration(req.args["dur"])
        res.normalized["duration_s"] = dur
        self._flush_retreat()
        notes, all_effects = self._emit_chunks(self.logic.wait_plan(dur), "wait")     # a device with a ledger slices the wait so levels can rise
        self.logic.tick(dur)
        res.feedback = f"waited {dur:g} s" + (f"; {'; '.join(notes)}" if notes else "") + (f"; effects {all_effects}" if all_effects else "")

    def plan_idle_steps(self, seconds, name):
        """The idle steps a wait of `seconds` would emit (logic.wait_plan chunks, the same fields as _emit_chunks) as plain step dicts
        with ids `name`, `name_2`, … — not emitted, the clock untouched: the tail of a prefix sequence (Session.sequence_so_far)."""
        import copy
        logic = copy.deepcopy(self.logic)                                  # wait_plan is the device's simulation step: plan on a copy
        out = []
        for i, ch in enumerate(logic.wait_plan(seconds)):
            step = {"id": name if i == 0 else f"{name}_{i + 1}", "action": "idle", "duration_s": round(ch["duration_s"], 2)}
            if ch.get("effects"):
                step["effects"] = list(ch["effects"])
            if ch.get("look"):
                step["look"] = ch["look"]
            if ch.get("state_fx"):
                step["state_fx"] = list(ch["state_fx"])
            if ch.get("level"):
                step["level"] = list(ch["level"])
            subject = ch.get("subject") or ch.get("look")
            if subject and self._subject_camera:
                step["subject"], step["subject_kind"] = subject, self._subject_kind(subject)
            self._display(step, ch.get("display") or {})
            out.append(step)
        return out

    def _emit_chunks(self, chunks, name):
        """A device wait's chunks (logic.wait_plan: duration, effects, look, state_fx, level, display, note, [subject]) as idle steps
        <name>, <name>_2, …; returns (the distinct notes, the distinct effects) in order. A chunk's `subject` (the anchor its effect
        happens at, when that is not where the person looks) is what the effect close-up frames; without one _emit uses the look."""
        all_effects, notes = [], []
        for i, ch in enumerate(chunks):
            step = {"id": name if i == 0 else f"{name}_{i + 1}", "action": "idle", "duration_s": round(ch["duration_s"], 2)}
            if ch.get("effects"):
                step["effects"] = list(ch["effects"])
                all_effects += [e for e in ch["effects"] if e not in all_effects]
            if ch.get("look"):
                step["look"] = ch["look"]
            if ch.get("state_fx"):
                step["state_fx"] = list(ch["state_fx"])
            if ch.get("level"):
                step["level"] = list(ch["level"])
            if ch.get("subject") and self._subject_camera:
                step["subject"], step["subject_kind"] = ch["subject"], self._subject_kind(ch["subject"])
            self._display(step, ch.get("display") or {})
            self._emit(step)
            if ch.get("note") and ch["note"] not in notes:
                notes.append(ch["note"])
        return notes, all_effects

    def fam_go_to(self, req, res):
        e = self.ground(req.args["ref"], None, res, "target")
        d = float(np.linalg.norm((self.state.pos(e) - self.g.actor_pos)[:2]))
        res.normalized["distance_m"] = round(d, 3)
        if d > 0.9:
            raise _Reject("unsupported", f"{e.id} is {d:.2f} m away and this executor has no locomotion (fixed feet)")
        res.feedback = f"{e.id} is already within reach ({d:.2f} m); nothing to do"

    def fam_press(self, req, res):
        e = self.ground(req.args["ref"], ("control",), res, "target")
        self._press_entity(e, req, res)

    def _press_entity(self, e, req, res, hold_max_s=None):
        """A key press (times, hold); `hold_max_s` lets a device family hold longer than a typed press may (PRESS_HOLD_S)."""
        if e.control.get("type") != "key":
            raise _Reject("precondition_failed", f"{e.id} is a {e.control.get('type')}, not a key: use turn or set")
        times = int(Q.parse_quantity(req.args["times"]).base) if "times" in req.args else 1
        hold = Q.parse_duration(req.args["hold"]) if "hold" in req.args else 0.3
        lo, hi = self.PRESS_HOLD_S[0], (self.PRESS_HOLD_S[1] if hold_max_s is None else hold_max_s)
        if not lo <= hold <= hi:
            raise ValueError(f"press hold {hold:g} s outside {lo:g}–{hi:g} s")
        res.normalized.update({"times": times, "hold_s": hold})
        hand = self._hand_for(e.pos, req.hand); res.hand = hand
        reason = self.logic.check_press(e)
        if reason:
            raise _Reject("precondition_failed", reason)
        depth = max(0.0005, e.control["activation_m"] - 0.0001)
        name = e.id.replace("key_", "")
        self._approach(hand, e, "index_point", 0.05, 0.012, name)
        held_notes = []
        for i in range(times):
            changes = self.logic.on_press(e, hold_s=hold)
            chunks = self.logic.hold_plan(hold) if hasattr(self.logic, "hold_plan") else []     # a manual run: the device runs while the key is held
            step = {"id": f"press_{name}" + (f"_{i + 1}" if times > 1 else ""), "action": "press", "hand": hand, "target": e.anchor, "depth_m": round(depth, 4),
                    "duration_s": 0.4, "hold_s": round(0.3 if chunks else hold, 2), "mechanism": "contact_dynamics", "device_part": e.part}
            fx = self.logic.press_state_fx() if hasattr(self.logic, "press_state_fx") else []   # a device whose panel lights follow its keys
            if fx:
                step["state_fx"] = fx
            self._emit(self._display(step, changes))
            if chunks:                                                    # the hold as idle chunks with the hand on the key, then the release ends the run
                notes, _ = self._emit_chunks(chunks, f"hold_{name}" + (f"_{i + 1}" if times > 1 else ""))
                held_notes += [n for n in notes if n not in held_notes]
                self.logic.release_key(e)
            if i < times - 1:
                self._emit({"id": f"lift_{name}_{i + 1}", "action": "release", "hand": hand, "target": e.anchor, "standoff_m": 0.02, "duration_s": 0.3})
                self._emit({"id": f"realign_{name}_{i + 1}", "action": "pregrasp", "hand": hand, "target": e.anchor, "grip": "index_point", "duration_s": 0.4, "standoff_m": 0.012})
        self._release(hand, e, name)
        self.state.remember("press", e)
        note = getattr(self.logic, "note", None)
        self.logic.note = None
        notes = [n for n in held_notes + ([note] if note else []) if n]
        res.feedback = f"pressed {e.label or e.id}" + (f" {times}×" if times > 1 else "") + (f" and held it {hold:g} s" if hold >= 1.0 else "") + \
            f" with the {hand} hand" + (f"; {'; '.join(notes)}" if notes else "") + f"; display {self.logic.snapshot()}"

    def _turn_to(self, e, q_to, res, req, label):
        part = e.part
        q_from = self.state.joints.get(part, 0.0)
        lo, hi = e.control["range_rad"]
        if not lo - TURN_TOL <= q_to <= hi + TURN_TOL:
            raise ValueError(f"{label} needs {q_to:.2f} rad on {e.id}, outside its range [{lo:.2f}, {hi:.2f}]")
        q_to = min(max(q_to, lo), hi)                 # a target within the tolerance stays inside the joint limit (the physics would clamp it anyway)
        hand = self._hand_for(e.pos, req.hand); res.hand = hand
        grip = self.g.dev["anchors"][e.anchor].get("grip_template", "pinch")
        name = e.id
        self._approach(hand, e, grip, 0.05, 0.0, name, panel=True)
        delta = q_to - q_from
        n = max(1, int(math.ceil(abs(delta) / math.radians(75))))
        for i in range(n):
            q_i = q_from + delta * (i + 1) / n
            changes = self.logic.on_knob_sweep(e, q_from + delta * i / n, q_i)
            step = {"id": f"turn_{name}" + (f"_{i + 1}" if n > 1 else ""), "action": "rotate", "hand": hand, "part": part, "anchor": e.anchor, "grip": grip,
                    "to": round(q_i, 4), "duration_s": round(0.6 + 0.7 * abs(delta) / n / math.radians(75), 2), "mechanism": "assisted_grasp"}
            self._emit(self._display(step, changes))
            if i < n - 1:
                self._emit({"id": f"regrip_{name}_{i + 1}", "action": "release", "hand": hand, "target": e.anchor, "standoff_m": 0.03, "duration_s": 0.5})
                self._emit({"id": f"pinch_{name}_{i + 1}", "action": "pregrasp", "hand": hand, "target": e.anchor, "grip": grip, "duration_s": 0.5, "standoff_m": 0.0})
        self.state.joints[part] = q_to
        self.logic.on_knob(e, q_to)
        self._release(hand, e, name)
        self.state.remember("turn", e)
        res.normalized.update({"joint_from_rad": round(q_from, 4), "joint_to_rad": round(q_to, 4), "regrips": n - 1})
        res.feedback = f"turned {e.id} from {q_from:.2f} to {q_to:.2f} rad with the {hand} hand ({label}); device {self.logic.snapshot()}"

    def _knob_of(self, e):
        """A zone or a device named as the target of set/turn resolves to the control that drives it."""
        if e.kind == "region":
            ctrls = [c for c in self.g.of_kind("control") if c.control.get("zone") == e.id]
            if len(ctrls) == 1:
                return ctrls[0]
            raise _Reject("target_not_found", f"no single control drives {e.id}")
        return e

    def fam_turn(self, req, res):
        e = self._knob_of(self.ground(req.args["ref"], ("control", "region"), res, "target"))
        if e.control.get("type") not in ("knob", "dial"):
            raise _Reject("precondition_failed", f"{e.id} is a {e.control.get('type')}, not a knob or dial: use press")
        if "to" in req.args:
            setting = Q.parse_setting(req.args["to"], e.control)
            res.normalized["setting"] = setting.label
            q_to = self._setting_to_angle(e, setting)
            self._turn_to(e, q_to, res, req, setting.label)
        else:
            ext = Q.parse_extent(req.args["extent"])
            if len(ext) == 3:                                              # clicks / steps on a levelled knob
                if not e.control.get("level_deg"):
                    raise ValueError(f"{e.id} has no click steps")
                delta = ext[0] * math.radians(e.control["level_deg"])
            else:
                delta = ext[0]
            res.normalized["extent_rad"] = round(delta, 4)
            q_from = self.state.joints.get(e.part, 0.0)
            self._turn_to(e, q_from + delta, res, req, f"by {math.degrees(delta):.0f}°")

    def _setting_to_angle(self, e, setting):
        if setting.kind == "level":
            if abs(setting.value - round(setting.value)) > 1e-6:
                raise ValueError(f"{e.id} has integer levels: level {setting.value:g} is not a position")
            level = int(round(setting.value))
            step = math.radians(e.control["level_deg"])
            q = level * step
            hi = e.control["range_rad"][1]
            if level < 0 or q > hi + TURN_TOL:
                raise ValueError(f"level {level} is outside the knob's 0–{int((hi + TURN_TOL) / step)} levels")
            return q
        q = self.logic.dial_target(e, setting)
        if q is None:
            if setting.kind == "enum":
                return 0.75 * e.control["range_rad"][1] if setting.value == 1.0 else 0.0
            raise ValueError(f"{e.id} cannot take the setting {setting.label!r}")
        return q

    def fam_set(self, req, res):
        e = self.ground(req.args["ref"], ("control", "region", "device", "display"), res, "target")
        if e.kind == "region":
            e = self._knob_of(e)
        if e.kind == "control" and e.control.get("type") in ("knob", "dial"):
            setting = Q.parse_setting(req.args["value"], e.control)
            res.normalized["setting"] = setting.label
            self._turn_to(e, self._setting_to_angle(e, setting), res, req, setting.label)
            return
        # a keypad device or a key: the device logic plans the key sequence
        setting = Q.parse_setting(req.args["value"], {"type": "device"})
        res.normalized["setting"] = setting.label
        plan = self.logic.plan_setting(e, setting)
        if not plan:
            raise _Reject("unsupported_value", f"{e.id} has no way to reach the setting {setting.label!r}")
        hand = None
        for ctrl_id, times in plan:
            key = self.g.by_id[ctrl_id]
            sub = ActionRequest(text=req.text, family="press", args={"times": f"{times} times"}, hand=req.hand or hand)
            r2 = ActionResult(text=req.text, family="press", args=sub.args)
            self._press_entity(key, sub, r2)
            hand = r2.hand
            res.grounded[f"key:{ctrl_id}"] = {"phrase": key.label, "ok": True, "entity": key.id, "candidates": [], "reason": "", "frame": "device logic"}
            res.normalized.setdefault("presses", []).append({"key": key.id, "times": times})
        res.hand = hand
        res.feedback = f"set {e.id} to {setting.label} by pressing {', '.join(f'{c}×{n}' for c, n in plan)}; device {self.logic.snapshot()}"

    def _open_close(self, req, res, closing):
        e = self.ground(req.args["ref"], ("part",), res, "target")
        blocked = BLOCKED_PARTS.get((self.g.device_id, e.part))
        if blocked:
            raise _Reject("precondition_failed", blocked)
        c = e.control
        hinge = c.get("joint_type") == "hinge"
        travel = abs(c["open"] - c["closed"])
        travel_text = f"{math.degrees(travel):.0f}°" if hinge else f"{travel * 100:.0f} cm"
        if "frac" not in req.args:
            frac, q_to = (0.0 if closing else 1.0), (c["closed"] if closing else c["open"])
        else:
            arg = req.args["frac"]
            try:
                frac = Q.parse_fraction(arg)
                q_to = c["closed"] + frac * (c["open"] - c["closed"])
            except ValueError:
                try:
                    amount = Q.parse_angle(arg)
                    if not hinge:
                        raise _Reject("unsupported_value", f"{e.id} slides, give a distance (it opens to {travel_text})")
                    key = "opening_rad"
                except ValueError:
                    try:
                        amount = Q.parse_length(arg)
                    except ValueError:
                        raise _Reject("unsupported_value", f"{arg!r}: give a fraction, an angle or a distance for {e.id} (it opens to {travel_text})")
                    if hinge:
                        raise _Reject("unsupported_value", f"{e.id} swings, give an angle (it opens to {travel_text})")
                    key = "opening_m"
                if amount < -TURN_TOL or amount > travel + TURN_TOL:
                    raise _Reject("unsupported_value", f"{e.id} opens to {travel_text}, not {arg}")
                amount = min(max(amount, 0.0), travel)
                frac = amount / travel if travel > 0 else 0.0
                q_to = c["closed"] + math.copysign(amount, c["open"] - c["closed"])
                res.normalized[key] = float(amount)
        res.normalized["opening"] = frac
        res.normalized["opening_frac"] = round(frac, 4)
        q_from = self.state.joints.get(e.part, 0.0)
        if abs(q_to - q_from) < 1e-3:
            raise _Reject("precondition_failed", f"{e.id} is already at opening {frac:.2f}")
        hand = self._hand_for(e.pos, req.hand); res.hand = hand
        grip = c.get("grip") or "handle_wrap"
        name = e.id
        self._approach(hand, e, grip, 0.06, 0.0, name, panel=False)
        action = "pull" if abs(q_to - c["closed"]) > abs(q_from - c["closed"]) else "push"
        dur = round(0.8 + 1.4 * abs(q_to - q_from) / max(travel, 1e-6), 2)
        step = {"id": f"{action}_{name}", "action": action, "hand": hand, "part": e.part, "anchor": e.anchor, "grip": grip, "to": round(q_to, 4),
                "duration_s": dur, "mechanism": "assisted_grasp"}
        self._emit(self._display(step, self.logic.on_part(e, frac)))
        self.state.joints[e.part] = q_to
        self._emit({"id": f"release_{name}", "action": "release", "hand": hand, "target": e.anchor, "standoff_m": 0.06, "duration_s": 0.6})
        self.pending_retreat[hand] = e.anchor
        self.state.remember("open" if not closing else "close", e)
        res.normalized.update({"joint_from": round(q_from, 4), "joint_to": round(q_to, 4)})
        res.feedback = f"{'closed' if closing else 'opened'} {e.id} to {frac:.0%} ({q_to:.2f} rad/m) with the {hand} hand"

    def fam_open(self, req, res):
        self._open_close(req, res, closing=False)

    def fam_close(self, req, res):
        self._open_close(req, res, closing=True)

    def _place_target(self, req, res, obj):
        """The anchor and position a move ends at: the object's home ("back where it was"), a region ("onto the front-left zone",
        "under the group head"), the loading place of a device ("into the microwave") or a place defined on another prop
        ("onto the portafilter" → its basket). Returns (anchor, position, prop the place sits on or None)."""
        if req.args.get("back") or (req.args.get("place", "").strip().lower() in ("the counter", "counter", "back", "its place")):
            home = self.g.by_id[obj.id].extra["home"]
            res.grounded["place"] = {"phrase": req.args.get("back") or req.args.get("place"), "ok": True, "entity": f"prop_home.{obj.id}", "candidates": [], "reason": "", "frame": "history"}
            return f"prop_home.{obj.id}", home, None
        rel = (req.args.get("rel") or "on").lower()
        if rel not in REL_WORDS:
            raise ValueError(f"unsupported relation {rel!r}")
        if rel not in ("onto", "on top of", "on", "into", "in", "inside"):     # "under the group head", "beside the machine": a place of its own when the scene names one
            inner = re.sub(r"^(?:the|a)\s+", "", req.args["place"].strip().lower())
            named = [r for r in self.g.of_kind("region") if f"{rel} {inner}" in r.names or f"{rel} the {inner}" in r.names]
            if len(named) == 1:
                res.grounded["place"] = {"phrase": f"{rel} {req.args['place']}", "ok": True, "entity": named[0].id, "candidates": [], "reason": "", "frame": "scene"}
                return named[0].anchor, named[0].pos, None
        place = self.ground(req.args["place"], ("region", "object", "device"), res, "place")
        if place.kind == "device":
            inside = INSIDE_REGION.get(place.id)
            if not inside or inside not in self.g.by_id:
                raise _Reject("unsupported", f"{place.id} has no loading place to put things into")
            place = self.g.by_id[inside]
            res.grounded["place"]["entity"] = place.id
            return place.anchor, place.pos, None
        if place.kind == "object":
            on = [r for r in self.g.of_kind("region") if r.extra.get("on_object") == place.id]
            if not on:
                raise _Reject("unsupported", f"no place is defined on {place.id}; name a region")
            r = on[0]
            home = self.g.by_id[obj.id].extra["home"]
            if float(np.linalg.norm(r.pos - home)) < 0.005:                 # the prop's own seat on another prop (the lid on the hopper's rim): back home
                res.grounded["place"]["entity"] = r.id
                return f"prop_home.{obj.id}", home, None
            if float(np.linalg.norm((self.state.pos(place) - self.g.by_id[place.id].extra["home"])[:2])) > 0.02:
                raise _Reject("precondition_failed", f"{place.id} is not at its home spot (it is {self.state.obj_at.get(place.id)}); its place {r.id} is defined there")
            res.grounded["place"]["entity"] = r.id
            return r.anchor, r.pos, place.id
        if place.extra.get("support"):
            home = self.g.by_id[obj.id].extra["home"]
            return f"prop_home.{obj.id}", home, None
        return place.anchor, place.pos, place.extra.get("on_object")          # a region on a prop (the cartridge seat in the filter holder): that prop is the substrate

    def _grasp_for(self, obj, hand):
        """The grasp point of the prop for this hand: a handle first, then the side wrap / rim pinch of the same side, then the first listed."""
        grasps = list(obj.extra["grasps"])
        if not grasps:
            raise _Reject("unsupported", f"{obj.id} cannot be picked up")       # the sink: a place, no grasp points
        for g in ("handle", f"side_wrap_{hand}", f"rim_pinch_{hand}"):
            if g in grasps:
                return g
        return grasps[0]

    def fam_move(self, req, res):
        obj = self.ground(req.args["obj"], ("object",), res, "object")
        if obj.id in self.state.held.values():
            raise _Reject("precondition_failed", f"{obj.id} is already in a hand")
        place_anchor, place_pos, on_prop = self._place_target(req, res, obj)
        self._move_prop(obj, place_anchor, place_pos, on_prop, req.hand, res)

    def _move_prop(self, obj, place_anchor, place_pos, on_prop, hand_pref, res, lift_m=None, twist_rad=None):
        """The move itself once the place is resolved (fam_move's body; the coffee families call it through CoffeeExpander._move_to):
        the occupancy / door / device checks, the look_at and the pick_place step, the state update. `on_prop` is the prop the place
        sits on (left out of the occupancy check); `lift_m` overrides the carry lift chosen here; `twist_rad` gives the step a twist
        (a filter cartridge twisted onto / off its seat) in place of the group head's ± 0.8."""
        home = self.g.by_id[obj.id].extra["home"]
        if not place_anchor.startswith("prop_home.") and float(np.linalg.norm(np.asarray(place_pos, float) - home)) < 0.005:
            place_anchor, place_pos, on_prop = f"prop_home.{obj.id}", home, None   # its own seat named as a place (the hopper onto the hopper seat) = back home
        if on_prop:                                                          # a place on a prop (glass_in, basket_seat) follows that prop where it stands
            carrier = self.g.by_id[on_prop]                                  # now (the glass carried to the drip tray takes its soaking place with it;
            shift = np.asarray(self.state.pos(carrier), float) - np.asarray(carrier.extra["home"], float)   # motion.act_pick_place shifts the same way)
            if float(np.linalg.norm(shift)) > 0.005:
                place_pos = np.asarray(place_pos, float) + shift
        riders = self._riders(obj)
        substrate = self._riders(self.g.by_id[on_prop]) if on_prop else []     # what rests on the prop the place sits on (the basket seated in the
        radius = lambda e: float(min(e.extra["size"][0], e.extra["size"][1])) / 2          # portafilter) is part of that place, not an occupant
        for other in self.g.of_kind("object"):                                   # a place is taken when another prop's body stands there at the same height
            if other.id in riders or other.id in substrate:
                continue
            dxy, dz = np.linalg.norm((self.state.pos(other) - place_pos)[:2]), abs(self.state.pos(other)[2] - place_pos[2])
            if place_anchor == f"prop_home.{obj.id}" and np.allclose(self.state.pos(other), other.extra["home"]):
                continue                                                         # the scene was built with both at home: the home spot is free for its own prop
            if other.id not in (obj.id, on_prop) and dxy < radius(obj) + radius(other) + 0.01 and dz < 0.04:
                raise _Reject("precondition_failed", f"{other.id} already occupies {place_anchor} ({dxy * 100:.0f} cm apart, bodies {radius(obj) * 100:.0f} + {radius(other) * 100:.0f} cm)")
        if float(np.linalg.norm((self.state.pos(obj) - place_pos)[:2])) < 0.02:
            raise _Reject("precondition_failed", f"{obj.id} is already there")
        inside = INSIDE_REGION.get(self.g.device_id)
        if inside and inside in (place_anchor, self.state.obj_at.get(obj.id)):          # loading or unloading the device needs its door open
            door = next((p for p in self.g.of_kind("part") if p.part in ("door", "paper_tray")), None)
            if door is not None:
                c = door.control
                frac = (self.state.joints.get(door.part, 0.0) - c["closed"]) / (c["open"] - c["closed"])
                if frac < 0.5:
                    raise _Reject("precondition_failed", f"{door.id} is {'closed' if frac < 0.05 else f'only {frac:.0%} open'}; open it first")
        reason = self.logic.check_move(obj, place_anchor)
        if reason:
            raise _Reject("precondition_failed", reason)
        hand = self._hand_for(self.state.pos(obj), hand_pref, also=[place_pos]); res.hand = hand
        grasp = self._grasp_for(obj, hand)
        bb = self.g.info["device_bbox_world"]
        inside = lambda p: all(bb["min"][i] - 0.01 <= p[i] <= bb["max"][i] + 0.01 for i in range(3))
        lift = 0.14 if (inside(place_pos) or inside(self.state.pos(obj))) else 0.12
        if max(self.state.pos(obj)[2], place_pos[2]) > bb["max"][2] - 0.02:   # picked from or put down high on the device's top (the hopper lid on the hopper's
            lift = 0.06                                                      # rim, knob at 1.42 m, or on the cup deck): nothing is above it, and a 12-14 cm lift put the
                                                                             # wrist past the arm (job 373376: 2.2 cm IK miss; bake 552347: 1 cm on the lid's way back)
        if lift_m is not None:
            lift = lift_m
        d = float(np.linalg.norm(place_pos - self.state.pos(obj)))
        self._flush_retreat()
        self._emit({"id": f"look_{obj.id}", "action": "look_at", "target": self.state.obj_at.get(obj.id, f"prop_home.{obj.id}"), "duration_s": 0.6, "overlap": True})
        step = {"id": f"move_{obj.id}", "action": "pick_place", "hand": hand, "prop": obj.id, "grasp": grasp, "place": place_anchor, "lift_m": lift,
                "duration_s": round(min(7.0, max(4.0, 3.5 + 3.0 * d)), 2), "mechanism": "assisted_grasp"}
        if riders:
            step["carries"] = riders                                          # props resting on it ride along (motion: rigid with the carrier)
        if on_prop:
            step["on_object"] = on_prop                                       # the place follows this prop (motion: its pose at the grasp)
        if twist_rad is not None:
            step["twist_rad"] = float(twist_rad)
        elif place_anchor in motion_mod.LOCK_TWIST_RAD:
            step["twist_rad"] = motion_mod.LOCK_TWIST_RAD[place_anchor]       # the portafilter locks with a twist at the end of the move
        elif self.state.obj_at.get(obj.id) in motion_mod.LOCK_TWIST_RAD:
            step["twist_rad"] = -motion_mod.LOCK_TWIST_RAD[self.state.obj_at[obj.id]]   # and unlocks with the opposite twist at the start
        changes = self.logic.on_move(obj, place_anchor)
        if changes:
            step["display_at"] = getattr(self.logic, "display_at", "detach")   # the reading changes when the container lands (or lifts off)
        if getattr(self.logic, "state_fx_delta", None) and self.logic.ledger is not None:
            fx = self.logic.state_fx_delta([c for c in (obj.id, "knock_box") if self.logic.ledger.has(c)])
            if fx:
                step["state_fx"] = fx
        self._emit(self._display(step, changes))
        self.pending_retreat[hand] = place_anchor
        for pid in riders:                                                    # the riders keep their offset (the twist about the carrier's vertical
            self.state.positions[pid] = self.state.pos(self.g.by_id[pid]) + np.asarray(place_pos, float) - self.state.pos(obj)   # leaves it)
        self.state.positions[obj.id] = np.asarray(place_pos, float)
        self.state.obj_at[obj.id] = place_anchor
        self.state.remember("move", obj)
        res.normalized.update({"grasp": grasp, "lift_m": lift, "place": place_anchor})
        note = getattr(self.logic, "note", None)
        self.logic.note = None
        res.feedback = f"moved {obj.id} to {place_anchor} with the {hand} hand ({grasp} grasp)" + (f"; {note}" if note else "")

    def _riders(self, obj):
        """Props resting on `obj`: set at a place defined on it (a region with `on_object: obj`) and still over its current spot. They
        ride along when it is carried (the cleaning disc in the portafilter's basket); [] for every scene without such places."""
        on_obj = {r.anchor for r in self.g.of_kind("region") if r.extra.get("on_object") == obj.id}
        if not on_obj:
            return []
        here = self.state.pos(obj)
        return sorted(o.id for o in self.g.of_kind("object") if o.id != obj.id and self.state.obj_at.get(o.id) in on_obj
                      and float(np.linalg.norm((self.state.pos(o) - here)[:2])) < 0.02 and self.state.pos(o)[2] > here[2])

    def fam_pick_up(self, req, res):
        raise _Reject("unsupported", "holding an object across actions is not supported by this executor; use 'move <object> onto <place>'")

    def fam_place(self, req, res):
        raise _Reject("unsupported", "nothing is held between actions in this executor; use 'move <object> onto <place>'")

    def fam_pour(self, req, res):
        if self.logic.ledger is None:
            raise _Reject("unsupported", "nothing to pour here: no container holds anything")
        src = self.ground(req.args["src"], ("object",), res, "source")
        dst = self.ground(req.args["dst"], ("object", "region"), res, "destination")
        self._pour(req, res, src, dst, req.args.get("substance"), req.args.get("qty"), carrier=None)

    def fam_add(self, req, res):
        if self.logic.ledger is None:
            raise _Reject("unsupported", "nothing to pour here: no container holds anything")
        substance = re.sub(r"^(?:the|some)\s+", "", req.args["substance"].strip().lower())
        src_id = SUBSTANCE_SOURCE.get(substance)
        if src_id is None or src_id not in self.g.by_id:
            raise _Reject("target_not_found", f"no source of {substance} in this scene")
        dst = self.ground(req.args["dst"], ("object", "region"), res, "destination")
        res.grounded["source"] = {"phrase": substance, "ok": True, "entity": src_id, "candidates": [], "reason": "", "frame": "substance"}
        carrier = None
        if substance == "ice":
            if "scoop" not in self.g.by_id or "bucket_dip" not in self.g.anchors:
                raise _Reject("unsupported", "ice needs the scoop and its dip point in the bucket")
            carrier = ("scoop", "bucket_dip")
        self._pour(req, res, self.g.by_id[src_id], dst, substance, req.args.get("qty"), carrier=carrier)

    def _amount(self, qty_text, substance, src_cid, unit):
        """The amount asked for, in the source's unit (g or mL): a number with a unit, scoops (25 g of ice), half, all / nothing given."""
        L = self.logic.ledger
        avail = L.amount(src_cid, substance)
        if qty_text in (None, "all", "everything", "it"):
            return avail, None
        if qty_text == "half":
            return avail / 2.0, "half"
        m = re.fullmatch(r"(a|an|one)\s+scoops?", qty_text)
        if m:
            return SCOOP_G, "scoops"
        q = Q.parse_quantity(qty_text)
        if q.kind == "scoops":
            if substance != "ice":
                raise ValueError(f"scoops measure ice, not {substance}")
            return q.base * SCOOP_G, "scoops"
        if q.kind == "mass" and unit == "g":
            return q.base, "g"
        if q.kind == "volume" and unit == "mL":
            return q.base, "mL"
        raise ValueError(f"{qty_text!r} is a {q.kind}; {substance} is measured in {unit}")

    def _pour(self, req, res, src, dst, substance, qty_text, carrier, rate=None, tilt_deg=None, over_z=None):
        """Pour `qty_text` of `substance` from `src` into `dst` (fam_pour's and fam_add's body; the coffee families call it too). The
        overrides are left out of the generic step: `rate` (per unit per second) replaces POUR_RATE for the hold, `tilt_deg` adds the
        pour step's tilt (motion: 70° when absent), `over_z` replaces the destination's rim height (a container slid up out of its seat)."""
        L = self.logic.ledger
        src_cid, dst_cid = self.logic.container_of(src), self.logic.container_of(dst)
        if src_cid is None:
            raise _Reject("unsupported", f"{src.id} is not a container")
        if carrier is None and not src.extra.get("grasps"):
            raise _Reject("unsupported", f"{src.id} cannot be picked up to pour from")    # the sink (plan 2 Task 4)
        if dst_cid is None:
            raise _Reject("unsupported", f"{dst.id} is not a container")
        if src_cid == dst_cid:
            raise _Reject("precondition_failed", "the source and the destination are the same container")
        words = lambda cid: cid if cid in self.g.by_id else self.logic.container_words(cid)       # ids are humanized by the session
        if substance is not None:
            substance = SUBSTANCE_KEYS.get(substance, substance)
        if substance is None:
            held = [s for s, v in L.contents[src_cid].items() if v > 0]
            if not held:
                raise _Reject("precondition_failed", f"{words(src_cid)} is empty")
            if len(held) > 1:
                raise _Reject("ambiguous_reference", f"{words(src_cid)} holds {' and '.join(held)}: say which")
            substance = held[0]
        if L.amount(src_cid, substance) <= 0:
            raise _Reject("precondition_failed", f"{words(src_cid)} is empty" if L.amount(src_cid) <= 0 else f"{words(src_cid)} holds no {substance}")
        if dst_cid == "hopper" and self.logic.hopper_lid_on():                  # the lid is a lift-off prop (plan 2 Task 4)
            raise _Reject("precondition_failed", "take hopper_lid off hopper first")
        if L.room(dst_cid) <= 0:
            raise _Reject("precondition_failed", f"{words(dst_cid)} is full")
        unit = L.unit[src_cid]
        asked, how = self._amount(qty_text, substance, src_cid, unit)
        res.normalized.update({"substance": substance, "asked": round(asked, 3), "unit": unit})
        lv0 = self.logic.level_snapshot() if hasattr(self.logic, "level_snapshot") else None
        moved, display, fx = self.logic.on_pour(src_cid, dst_cid, substance, asked)
        levels = self.logic.level_entries(lv0) if lv0 is not None else []
        res.normalized["moved"] = round(moved, 3)
        # the motion: pick the source (or the scoop) up, pour over the destination, set it back
        prop = self.g.by_id[carrier[0]] if carrier else src
        dst_anchor = self.state.obj_at.get(dst.id, f"prop_home.{dst.id}") if dst.kind == "object" else dst.id
        dst_pos = self.state.pos(dst) if dst.kind == "object" else dst.pos
        hand = self._hand_for(self.state.pos(prop), req.hand, also=[dst_pos]); res.hand = hand
        grasp = self._grasp_for(prop, hand)
        rate = 1.0 if how == "scoops" else (rate if rate is not None else POUR_RATE[unit])
        pour_s = round(max(0.5, (moved / SCOOP_G if how == "scoops" else moved) / rate), 2)      # the hold = the stream = the level rise; no fixed lead (plan 1 Task 5)
        self._flush_retreat()
        self._emit({"id": f"look_{prop.id}", "action": "look_at", "target": self.state.obj_at.get(prop.id, f"prop_home.{prop.id}"), "duration_s": 0.6, "overlap": True})
        step = {"id": f"pour_{prop.id}", "action": "pour", "hand": hand, "prop": prop.id, "grasp": grasp, "over": dst_anchor,
                "over_z": round(float(dst.extra["size"][2]), 3) if dst.kind == "object" else 0.0, "lip_m": round(float(prop.extra["size"][0]) / 2, 3),
                "lip_h": round(float(prop.extra["size"][2]), 3),
                "amount": round(moved, 3), "unit": unit, "substance": substance, "pour_s": pour_s,
                "duration_s": round(6.3 + pour_s + (0.9 if carrier else 0.0), 2), "lift_m": 0.12, "mechanism": "assisted_grasp",
                "fx": "fx_scoop_ice" if carrier else f"fx_{prop.id}_pour"}
        if carrier:
            step["dip"] = carrier[1]
        if tilt_deg is not None:
            step["tilt_deg"] = tilt_deg
        if over_z is not None:
            step["over_z"] = round(float(over_z), 3)
        if fx:
            step["state_fx"] = fx
        if levels:
            step["level"] = levels                                               # the fill rises during the tilt hold (motion → level events)
        self._emit(self._display(step, display))
        self.pending_retreat[hand] = step["over"]
        self.state.remember("pour", prop)
        amt = (lambda v: f"{v / SCOOP_G:.0f} scoop{'s' if abs(v / SCOOP_G - 1) > 0.05 else ''}") if (how == "scoops" or substance == "ice") else (lambda v: f"{v:g} {unit}")
        text = f"poured {amt(moved)} of {substance} from {words(src_cid)} into {words(dst_cid)}"
        if moved < asked - 1e-6:
            asked_text = f"{asked / SCOOP_G:.0f}" if (how == "scoops" or substance == "ice") else f"{asked:g} {unit}"
            text += f" ({amt(moved)} of the {asked_text} asked; {words(dst_cid)} is full)"
        res.feedback = text + f"; {words(dst_cid)} holds {L.words(dst_cid)}" 


class _Reject(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def expander_for(graph, state, logic):
    """The CoffeeExpander for a device with a family table (config/families/<device>.yaml), else the generic Expander."""
    from device_video.semantic.family_set import load_set
    if load_set(graph.dev["device_id"]) is not None:
        from device_video.semantic.coffee_families import CoffeeExpander
        return CoffeeExpander(graph, state, logic)
    return Expander(graph, state, logic)
