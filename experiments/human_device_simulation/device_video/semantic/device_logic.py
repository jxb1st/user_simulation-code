"""Device logic: a small state machine per device driven only by validated events (a key activation, a completed knob or
dial motion, elapsed time). It yields the display texts and the effects that the bake renders, so a display never shows
what a request asked for, only what the device state says (ACTION_SPACE.md Sec. 6)."""
import json
import math
from dataclasses import dataclass
import re


def mmss(seconds):
    s = max(0, int(round(seconds)))
    return f"{s // 60}:{s % 60:02d}"


class DeviceLogic:
    """No logic: presses and turns change nothing visible; waits run no effects."""
    display_ids = ()

    def __init__(self, dev):
        self.dev = dev
        self.displays = dev.get("displays") or {}

    def snapshot(self):
        return {}

    def graph_attrs(self):
        """The device node's attributes in the scene graph (semantic/scene_graph.py): the structured logical state, `busy` (something
        a wait would advance is running) and `displays` {display id: text}. JSON-serializable values only."""
        return {**self.snapshot(), "busy": False, "displays": {}}

    def on_press(self, entity, hold_s=0.3):
        return {}

    def on_knob_sweep(self, entity, q_from, q_to):
        return {}

    def on_knob(self, entity, q):
        return {}

    def on_part(self, entity, frac):
        return {}

    def on_move(self, obj, place_anchor):
        """A prop was set down at a place anchor (the device may react: a portafilter in the cradle starts the grinder)."""
        return {}

    def wait_effects(self, duration_s):
        return [], {}, None

    # ---- the contents ledger (coffee station, 2026-10-18); devices without one keep the defaults
    ledger = None                 # a semantic.ledger.Ledger, or None
    note = None                   # a sentence the last move / press wants appended to its feedback (read and cleared by the family)

    def container_of(self, entity):
        """The ledger row an entity stands for (an object with contents, or a device place that is a container), else None."""
        return None

    def wait_plan(self, duration_s):
        """A wait as chunks: [{duration_s, effects, display, look, state_fx, note}]. The default is one chunk from wait_effects."""
        effects, display, look = self.wait_effects(duration_s)
        return [{"duration_s": float(duration_s), "effects": list(effects), "display": dict(display), "look": look, "state_fx": [], "note": None}]

    def on_pour(self, src_cid, dst_cid, substance, amount):
        """Move `amount` of `substance` between ledger rows: (moved, display changes, state_fx ids)."""
        raise NotImplementedError(f"{type(self).__name__} has no ledger: nothing to pour")

    def check_move(self, obj, place_anchor):
        """A reason to refuse setting `obj` at `place_anchor`, or None."""
        return None

    def check_press(self, entity):
        """A reason to refuse pressing `entity` now, or None."""
        return None

    def initial_state_fx(self):
        """State-effect ids that are on at the start (fill levels of containers that start non-empty)."""
        return []

    def container_attrs(self, cid):
        """Extra scene-graph attributes of a ledger row's node beyond unit / capacity / total / flags (semantic/scene_graph.py)."""
        return {}

    def apply_start_state(self, d):
        """A program's `start_state.device` block: the logic's own fields set before the first command; unknown keys raise."""
        raise KeyError(f"{type(self).__name__}: this device takes no device start state (got {', '.join(sorted(d or {}))})")

    def check_start_state(self):
        """Raise when the applied start state (device, ledger rows, at) is inconsistent; called once after all of it."""

    def container_words(self, cid):
        """A ledger row in words ("the jug", "the hopper")."""
        return "the " + cid.replace("_", " ")

    def tick(self, dt):
        pass

    def plan_setting(self, entity, setting):
        """Key presses that realize a setting on a keypad: [(control id, times)]; None when no keypad path exists."""
        return None

    def dial_target(self, entity, setting):
        return None

    # ---- model-facing descriptions (device_video/semantic/action_space.py, ACTION_SPACE.md Sec. 9)
    ZONE_WORDS = {"fl": "front-left", "fr": "front-right", "rl": "rear-left", "rr": "rear-right"}

    def setting_domain(self, entity):
        """What `turn … to <setting>` / `set … to <setting>` accepts on this control, as a short phrase."""
        c = entity.control
        if c.get("type") == "knob" and c.get("level_deg"):
            n = int(round(c["range_rad"][1] / math.radians(c["level_deg"])))
            return f"a level 0–{n} (off, low, medium, high, max)"
        return "on or off"

    def keypad_settings(self):
        """Settings `set <device or display> to …` reaches by key presses: [(what, domain)]; [] when the device has no keypad path."""
        return []

    def rules(self):
        """How this device reacts, one line each: the model-facing rulebook."""
        return []

    def state_fields(self):
        """The device's logical state as {what: value} in words (no entity ids); the session reports changes per key."""
        return {k.replace("_", " "): str(v) for k, v in self.snapshot().items()}

    def describe(self):
        """The state line: the fields joined."""
        return ", ".join(f"{k} {v}" for k, v in self.state_fields().items())


class MicrowaveV2Logic(DeviceLogic):
    """Samsung-style panel: a mode key, a dial that sets the time (or weight in defrost), +30s/Start, Stop/Eco, Clock."""
    SECONDS_PER_RAD = 100.0          # dial calibration (project convention): 1.5 rad → 2:30
    GRAMS_PER_RAD = 333.0            # defrost weight: 0.9 rad → 300 g
    HOURS_PER_RAD = 4.0              # clock setting: 1.5 rad → 6 h

    def __init__(self, dev):
        super().__init__(dev)
        self.clock = "18:00"
        self.mode = None             # None | microwave | defrost | clock
        self.set_time_s = 0
        self.weight_g = 0
        self.remaining_s = 0
        self.running = False
        self.text = self.clock
        self.dial_q = 0.0            # last dial position (rad)
        self.origin = 0.0            # dial position when the clock stage started (the dial is an encoder in clock mode)
        self.stage = None            # clock mode: hours | minutes
        self.clock_h, self.clock_m = 12, 0
        self.cycles_started = 0      # scene-graph counters (design 2026-10-18-scene-graph-subgoals-design.md Sec. 6)
        self.cycles_completed = 0

    def snapshot(self):
        return {"mode": self.mode, "set_time_s": self.set_time_s, "running": self.running, "remaining_s": self.remaining_s, "display": self.text}

    def graph_attrs(self):
        return {"mode": self.mode, "set_time_s": self.set_time_s, "weight_g": self.weight_g, "remaining_s": self.remaining_s, "running": self.running,
                "display": self.text, "clock": self.clock, "cycles_started": self.cycles_started, "cycles_completed": self.cycles_completed,
                "busy": bool(self.running), "displays": {"main": self.text}}

    def _state(self, text):
        self.text = text
        return {"main": text}

    def on_press(self, e, hold_s=0.3):
        label = (e.label or "").lower()
        if "microwave" in label:
            self.mode, self.running = "microwave", False
            return self._state("P100")
        if "defrost" in label:
            self.mode, self.running = "defrost", False
            return self._state("dEF")
        if label == "clock":
            self.mode, self.running, self.stage, self.origin = "clock", False, "hours", self.dial_q
            self.clock_h, self.clock_m = 12, 0
            return self._state("12:00")
        if "select" in label and self.mode == "clock":
            if self.stage == "hours":
                self.stage, self.origin = "minutes", self.dial_q
                return self._state(f"{self.clock_h}:{self.clock_m:02d}")
            self.clock = f"{self.clock_h}:{self.clock_m:02d}"
            self.mode, self.stage = None, None
            return self._state(self.clock)
        if "start" in label:
            if self.running:
                self.remaining_s += 30
            elif self.set_time_s > 0:
                self.running, self.remaining_s = True, self.set_time_s
                self.cycles_started += 1
            else:
                self.running, self.remaining_s = True, 30
                self.cycles_started += 1
            self.text = mmss(self.remaining_s)
            return {"main": {"countdown": self.text}}
        if "stop" in label:
            self.running, self.mode, self.set_time_s, self.remaining_s = False, None, 0, 0
            return self._state(self.clock)
        if "select" in label:
            return self._state(self.text)
        return {}

    MINUTES_PER_RAD = 150.0          # clock minutes stage: 0.2 rad → 30 min

    def dial_target(self, e, setting):
        if self.mode == "clock" and setting.kind == "time":          # "6:30" read as h:mm; the stage decides which part the dial sets
            h, m = int(setting.value) // 60, int(setting.value) % 60
            if self.stage == "hours":
                if not 1 <= h <= 12:
                    raise ValueError(f"the clock takes hours 1–12, not {h}")
                return self.origin + h / self.HOURS_PER_RAD
            if m % 10:
                raise ValueError(f"the clock sets minutes in steps of 10, not {m:02d}")
            return self.origin + m / self.MINUTES_PER_RAD
        if setting.kind == "time":
            return setting.value / self.SECONDS_PER_RAD
        if setting.kind == "weight":
            return setting.value / self.GRAMS_PER_RAD
        return None

    def _dial_text(self, q):
        if self.mode == "defrost":
            return f"{int(round(q * self.GRAMS_PER_RAD / 100.0)) * 100:d}"
        if self.mode == "clock":
            if self.stage == "hours":
                h = int(round((q - self.origin) * self.HOURS_PER_RAD)) % 12 or 12
                return f"{h}:00"
            m = max(0, min(50, int(round((q - self.origin) * self.MINUTES_PER_RAD / 10.0)) * 10))
            return f"{self.clock_h}:{m:02d}"
        return mmss(round(q * self.SECONDS_PER_RAD / 5.0) * 5)

    def on_knob_sweep(self, e, q_from, q_to):
        n = max(2, int(abs(q_to - q_from) / 0.3) + 1)
        texts = [self._dial_text(q_from + (q_to - q_from) * k / (n - 1)) for k in range(n)]
        out = []
        for t in texts:
            if not out or out[-1] != t:
                out.append(t)
        return {"main": out}

    def on_knob(self, e, q):
        self.dial_q = q
        if self.mode == "defrost":
            self.weight_g = int(round(q * self.GRAMS_PER_RAD / 100.0)) * 100
            self.set_time_s = int(self.weight_g * 1.5)           # 300 g → 7:30
        elif self.mode == "clock":
            if self.stage == "hours":
                self.clock_h = int(round((q - self.origin) * self.HOURS_PER_RAD)) % 12 or 12
            else:
                self.clock_m = max(0, min(50, int(round((q - self.origin) * self.MINUTES_PER_RAD / 10.0)) * 10))
        else:
            self.set_time_s = int(round(q * self.SECONDS_PER_RAD / 5.0) * 5)
        self.text = self._dial_text(q)
        return {}

    def on_part(self, e, frac):
        if e.part == "door" and frac > 0.05 and self.running:
            self.running = False
            return self._state(mmss(self.remaining_s))
        return {}

    def wait_effects(self, duration_s):
        if self.running:
            return ["display", "interior_light", "turntable"], {}, "cavity_place"
        return [], {}, None

    def tick(self, dt):
        if self.running:
            self.remaining_s = max(0, self.remaining_s - dt)
            self.text = mmss(self.remaining_s)
            if self.remaining_s <= 0:
                self.running = False
                self.text = "End"
                self.cycles_completed += 1

    def plan_setting(self, e, setting):
        return None

    def setting_domain(self, e):
        if e.part == "dial":
            top = mmss(int(e.control["range_rad"][1] * self.SECONDS_PER_RAD))
            return (f"a cooking time m:ss in 5 s steps up to {top} after Microwave; a weight in g in 100 g steps after Power Defrost; "
                    f"an hour h:00 then minutes h:mm in 10 min steps after Clock")
        return super().setting_domain(e)

    def rules(self):
        return ["Microwave sets power mode (the display shows P100); the dial then sets the cooking time.",
                "Power Defrost sets defrost mode (dEF); the dial then sets the weight.",
                "+30s / Start starts the set time, or adds 30 s while running; Stop / Eco stops and clears; opening the door pauses a running cycle.",
                "Clock, then the dial and Select, set the clock: hours first, then minutes in 10 min steps."]

    def state_fields(self):
        cycle = f"running, {mmss(self.remaining_s)} left" if self.running else (f"{mmss(self.set_time_s)} set, not started" if self.set_time_s else "not running")
        return {"display": f'"{self.text}"', "mode": self.mode or "none", "cycle": cycle}


class InductionRangeLogic(DeviceLogic):
    """Four zone knobs with a one-character level display each; an oven keypad with Bake / +/- (25 °F steps) / Set Clock / OFF."""
    TEMP_STEP = 25
    TEMP_DEFAULT = 350

    def __init__(self, dev):
        super().__init__(dev)
        self.levels = {z: 0 for z in ("fl", "fr", "rl", "rr")}
        self.hot = {z: False for z in self.levels}
        self.mode = None            # None | bake | clock
        self.temp = self.TEMP_DEFAULT
        self.clock_h = 12
        self.clock = "12:00"
        self.oven_text = self.clock
        self.heat_s = {z: 0.0 for z in self.levels}     # scene-graph counters: seconds each zone ran, seconds the oven heated in bake mode
        self.oven_heat_s = 0.0

    def snapshot(self):
        return {"levels": dict(self.levels), "mode": self.mode, "temp_f": self.temp, "oven_display": self.oven_text}

    def graph_attrs(self):
        busy = any(l > 0 for l in self.levels.values()) or self.mode == "bake"
        displays = {"oven": self.oven_text.strip(), **{f"zone_{z}": self._zone_text(z, l) for z, l in self.levels.items()}}
        return {"levels": dict(self.levels), "hot": dict(self.hot), "mode": self.mode, "temp_f": self.temp, "oven_display": self.oven_text.strip(),
                "clock": self.clock, "heat_s": dict(self.heat_s), "oven_heat_s": self.oven_heat_s, "busy": busy, "displays": displays}

    def tick(self, dt):
        for z, level in self.levels.items():
            if level > 0:
                self.heat_s[z] += dt
        if self.mode == "bake":
            self.oven_heat_s += dt

    def _zone(self, e):
        return (e.control.get("zone") or "zone_fl").split("_")[1]

    def _level(self, e, q):
        step = math.radians(e.control["level_deg"])
        return int(round(q / step))

    def _zone_text(self, z, level):
        if level > 0:
            return str(min(level, 9))
        return "H" if self.hot[z] else ""

    def on_knob_sweep(self, e, q_from, q_to):
        z = self._zone(e)
        l0, l1 = self._level(e, q_from), self._level(e, q_to)
        step = 1 if l1 >= l0 else -1
        levels = list(range(l0 + step, l1 + step, step)) if l1 != l0 else [l1]
        texts = []
        for l in levels:
            if l == 0:
                self.hot[z] = self.hot[z] or l0 > 0
            texts.append(self._zone_text(z, l))
        return {f"zone_{z}": texts}

    def on_knob(self, e, q):
        z = self._zone(e)
        level = self._level(e, q)
        if level > 0:
            self.hot[z] = True
        self.levels[z] = level
        return {}

    def on_press(self, e, hold_s=0.3):
        label = (e.label or "").lower()
        if label == "bake":
            self.mode, self.temp = "bake", self.TEMP_DEFAULT
            self.oven_text = str(self.temp)
        elif label == "set clock":
            self.mode = "clock"
            self.oven_text = "12:00"
        elif label in ("+", "plus"):
            if self.mode == "bake":
                self.temp += self.TEMP_STEP; self.oven_text = str(self.temp)
            elif self.mode == "clock":
                self.clock_h = self.clock_h % 12 + 1; self.oven_text = f"{self.clock_h:>2}:00"
            else:
                return {}
        elif label in ("-", "–", "minus"):
            if self.mode == "bake":
                self.temp -= self.TEMP_STEP; self.oven_text = str(self.temp)
            elif self.mode == "clock":
                self.clock_h = (self.clock_h - 2) % 12 + 1; self.oven_text = f"{self.clock_h:>2}:00"
            else:
                return {}
        elif label == "off":
            self.mode = None; self.oven_text = self.clock
        else:
            return {}
        if self.mode == "clock":
            self.clock = self.oven_text.strip()
        return {"oven": self.oven_text}

    def plan_setting(self, e, setting):
        if setting.kind == "temperature_f":
            n = (setting.value - self.TEMP_DEFAULT) / self.TEMP_STEP
            if abs(n - round(n)) > 1e-6:
                raise ValueError(f"the oven sets temperature in {self.TEMP_STEP} °F steps from {self.TEMP_DEFAULT}: {setting.value:g} °F is not reachable")
            n = int(round(n))
            plan = [("key_bake", 1)]
            if n > 0:
                plan.append(("key_up", n))
            elif n < 0:
                plan.append(("key_down", -n))
            return plan
        if setting.kind == "enum" and setting.label == "off":
            return [("key_off", 1)]
        if setting.kind == "clock":
            h, m = int(setting.value) // 60, int(setting.value) % 60
            if m or not 1 <= h <= 12:
                raise ValueError(f"the oven clock sets whole hours 1–12 with + / −, not {setting.label}")
            n = (h - 12) % 12
            return [("key_set_clock", 1)] + ([("key_up", n)] if n else [])
        return None

    def wait_effects(self, duration_s):
        effects, display, look = [], {}, None
        for z, level in self.levels.items():
            if level > 0:
                effects.append(f"fx_zone_{z}")
                look = look or f"zone_{z}"
        if self.levels["fl"] >= 5:
            effects.append("fx_steam_fl")
        if self.mode == "bake":
            effects += ["display", "interior_light"]
            ramp = ["PrE"] + [str(t) for t in range(150, self.temp + 1, 100)] + [str(self.temp)]
            display = {"oven": ramp}
            look = look or "key_bake_face"
        if effects and "display" not in effects and any(l > 0 for l in self.levels.values()):
            effects.append("display")
        return effects, display, look

    def keypad_settings(self):
        return [("the oven", f"a temperature in °F in {self.TEMP_STEP} °F steps from {self.TEMP_DEFAULT} (Bake, then + / −), off (OFF), "
                            f"or a clock hour h:00 (Set Clock, then +)")]

    def rules(self):
        return ["Each zone knob sets its zone's level 0–9; the zone display shows the level, and H while the zone is still hot after off.",
                "Bake shows 350 and + / − change it in 25 °F steps; OFF ends the mode; Set Clock then + sets whole hours.",
                "While you wait, a zone that is on glows; at level 5 or more a pot on it steams; the oven in bake mode ramps its display."]

    def state_fields(self):
        f = {f"{self.ZONE_WORDS[z]} zone": (f"level {l}" if l else "off") for z, l in self.levels.items()}
        f["oven display"] = f'"{self.oven_text}"'
        f["oven mode"] = self.mode or "none"
        return f


class WaitRefused(ValueError):
    """`wait until <condition>` cannot be satisfied: nothing running can bring the condition about, or the cap passed (the expander
    refuses the command and the world is restored)."""


@dataclass
class Condition:
    kind: str                   # holds | shot_done | grinder_done | cycle_done | scale_reads | milk_texture | milk_temp | light_off | key_ran
    text: str = ""
    container: str = None       # holds: the container phrase as said ("the glass cup")
    qty: float = None           # holds / scale_reads / key_ran: the amount (mL or g as said)
    unit: str = None
    substance: str = None       # holds: the substance phrase, or None for the total
    cycle: str = None           # cycle_done: backflush | clean | descale | None
    texture: str = None         # milk_texture
    celsius: float = None       # milk_temp
    light: str = None           # light_off: clean | descale | power
    key: str = None             # key_ran: "1 cup" | "2 cup"


CONDITION_FORMS = ("<container> holds <qty> of <substance>", "the shot stops", "the grinder stops", "the cycle ends (the backflush / cleaning / descaling cycle ends)",
                   "the scale reads <qty>", "the milk is microfoam | velvety | thick foam", "the milk reaches <°C>", "the CLEAN | DESCALE light goes off",
                   "the <key> key has run <qty>", "the machine is ready (the POWER light stops flashing)", "the STEAM light stops flashing")
_COND_QTY = r"(?P<qty>\d+(?:\.\d+)?)\s*(?P<unit>mL|ml|g)"
_CONDITIONS = [
    ("holds", re.compile(rf"^(?P<container>.+?) holds {_COND_QTY}(?: of (?P<substance>[a-z ]+))?$", re.I)),
    ("shot_done", re.compile(r"^the shot (?:stops|has stopped|ends|has ended|is done|is over)$", re.I)),
    ("grinder_done", re.compile(r"^the grinder (?:stops|has stopped|is done|has finished)$", re.I)),
    ("cycle_done", re.compile(r"^the (?:(?P<cycle>backflush|cleaning|descaling) )?cycle (?:ends|has ended|is done|stops|is over)$", re.I)),
    ("scale_reads", re.compile(rf"^the scale reads {_COND_QTY}$", re.I)),
    ("milk_texture", re.compile(r"^the milk is (?P<texture>.+)$", re.I)),
    ("milk_temp", re.compile(r"^the milk reaches (?P<celsius>\d+(?:\.\d+)?)\s*°\s*C$", re.I)),
    ("ready", re.compile(r"^the machine is ready$|^the machine has heated up$|^the machine has warmed up$|^the POWER light stops flashing$", re.I)),   # batch 4
    ("steam_ready", re.compile(r"^the (?:STEAM|STEAM/HOT WATER|steam|hot water|STEAM/HOT WATER) light (?:stops flashing|is solid|stays on|is ready|comes on)$|^the steam is ready$|^the hot water is ready$", re.I)),
    ("light_off", re.compile(r"^the (?P<light>CLEAN|DESCALE|POWER) light (?:goes off|is off|turns off|has gone off)$", re.I)),
    ("key_ran", re.compile(rf"^the (?P<key>1 CUP|2 CUP) key has run {_COND_QTY}$", re.I)),
]
_CYCLE_WORDS = {"backflush": "backflush", "cleaning": "clean", "descaling": "descale"}


def parse_condition(text):
    """The Condition a `wait until <condition>` names (CONDITION_FORMS); ValueError for anything else."""
    s = " ".join(str(text).split())
    for kind, rx in _CONDITIONS:
        m = rx.match(s)
        if not m:
            continue
        g = m.groupdict()
        c = Condition(kind=kind, text=s)
        if "qty" in g and g["qty"] is not None:
            c.qty, c.unit = float(g["qty"]), ("mL" if g["unit"].lower() == "ml" else "g")
        c.container = g.get("container")
        c.substance = g.get("substance").strip().lower() if g.get("substance") else None
        c.cycle = _CYCLE_WORDS[g["cycle"].lower()] if g.get("cycle") else None
        if kind == "milk_texture":
            word = " ".join(g["texture"].lower().split())
            if word not in CoffeeMachineLogic.TEXTURES:
                raise ValueError(f"no such milk texture {g['texture']!r}: the milk is {', '.join(CoffeeMachineLogic.TEXTURES)}")
            c.texture = word
        if g.get("celsius") is not None:
            c.celsius = float(g["celsius"])
        if g.get("light"):
            c.light = g["light"].lower()
        if g.get("key"):
            c.key = g["key"].lower()
        return c
    raise ValueError(f"not a condition I can wait for: {text!r} (wait until: {'; '.join(CONDITION_FORMS)})")


class CoffeeMachineLogic(DeviceLogic):
    """The coffee station (2026-10-18, design 2026-10-18-coffee-station-design.md): a Barista-Express-style machine with a hopper (a prop
    seated on the grinder since plan 2 Task 4, with a lift-off lid and the upper burr under it),
    a grinder cradle, a group head, a three-position steam dial (hot water / off / steam), a hot-water outlet, a scale with a TARE
    key, and a contents ledger (beans, grounds, water, espresso, hot water, milk, ice, pucks). Rates are authored constants; what a
    wait does is simulated in ≤ 5 s chunks so fill levels can rise during one command."""
    GRIND_RATE_G_S = 2.0
    DOSE_G = (8.0, 22.0)
    DOSE_REST_G = 18.0
    PREINFUSION_S = 5.0
    FLOW_MLS = 2.4
    CUP_ML = {"1 cup": 30.0, "2 cup": 60.0}
    BANDS_S = {"1 cup": (15.0, 25.0), "2 cup": (25.0, 35.0)}
    HOT_WATER_MLS = 15.0
    STEAM_FOAM_S = 4.0                    # the milk starts to foam after 4 s of steam (Task 8: foam_ml = min(120, 10·s) for s ≥ 4; was 6 s)
    STEAM_MIN_MILK_ML = 50.0              # Task 8 controller ruling: the design's ≥ 100 mL lowered so the corpus' 60 mL portions steam
    PURGE_ML = 10.0
    CHUNK_S = 5.0
    GRIND_WORDS = {"fine": 3, "medium": 8, "coarse": 14}
    GRIND_SIZE_RANGE = (1, 16)
    LEDGER_SPEC = {
        "hopper": {"unit": "g", "capacity": 250.0, "start": {"beans": 60.0}},
        "portafilter": {"unit": "g", "capacity": 22.0, "start": {}, "flags": {"tamped": False, "locked": False, "puck": False}},   # the grounds column is full at 22 g
        "dosing_cup": {"unit": "g", "capacity": 25.0, "start": {}},
        "cup": {"unit": "mL", "capacity": 200.0, "start": {}, "flags": {"crema": False}},
        "glass": {"unit": "mL", "capacity": 300.0, "start": {}, "flags": {"crema": False}},
        "jug": {"unit": "mL", "capacity": 350.0, "start": {}, "flags": {"foamed": False}},
        "water_tank": {"unit": "mL", "capacity": 2000.0, "start": {"water": 1200.0}},
        "drip_tray": {"unit": "mL", "capacity": 500.0, "start": {}},       # plan 2 Task 5: 300 → 500 (the corpus' empty_tray starts at 400 mL)
        "knock_box": {"unit": "puck", "capacity": 20.0, "start": {}},
        "bean_bag": {"unit": "g", "capacity": 500.0, "start": {"beans": 250.0}},     # Task 9: a 500 g bag holding 250 g (empty_hopper puts 60 g back: 310)
        "milk_carton": {"unit": "mL", "capacity": 1000.0, "start": {"milk": 1000.0}},
        "water_pitcher": {"unit": "mL", "capacity": 1500.0, "start": {"water": 1500.0}},
        "ice_bucket": {"unit": "g", "capacity": 250.0, "start": {"ice": 250.0}},
        # plan 2 Task 4: the glass cup, the sink (what is poured into it disappears from view: it holds unboundedly), the cleaning supplies
        "glass_cup": {"unit": "mL", "capacity": 300.0, "start": {}, "flags": {"crema": False}},
        "latte_mug": {"unit": "mL", "capacity": 320.0, "start": {}, "flags": {"crema": False}},    # cup variants (coffee_sim_realism Task 6)
        "takeaway_cup": {"unit": "mL", "capacity": 350.0, "start": {}, "flags": {"crema": False}},
        "sink": {"unit": "mL", "capacity": 1e6, "start": {}},
        "tablet_tub": {"unit": "tablet", "capacity": 10.0, "start": {"tablet": 10.0}},
        "descaler": {"unit": "mL", "capacity": 500.0, "start": {"descaler": 500.0}},
    }
    PLACE_CONTAINER = {"hopper_fill": "hopper", "tank_fill": "water_tank"}      # device places that are containers
    # continuous fills (2026-10-19): one scalable mesh per container, driven by `level` events (device_video.fx.level_keys)
    FILL = {"cup": "fx_cup_fill", "glass": "fx_glass_fill", "jug": "fx_jug_fill", "water_tank": "fx_tank_fill", "water_pitcher": "fx_water_pitcher_fill", "hopper": "fx_hopper_fill",
            "glass_cup": "fx_glass_cup_fill", "latte_mug": "fx_latte_mug_fill", "takeaway_cup": "fx_takeaway_cup_fill", "portafilter": "fx_portafilter_grounds",   # fx_hopper_fill is the hopper prop's since plan 2 Task 4;
            "dosing_cup": "fx_dosing_cup_grounds", "drip_tray": "fx_tray_fill"}   # the portafilter's grounds column is full at 22 g, the dosing cup's at
                                                                    # 25 g; the drip tray's water column (a device mesh) at 500 mL (plan 3 Task 1)
    CARRIES = {"jug": ["fx_jug_foam"], "cup": ["fx_cup_crema", "fx_cup_milk", "fx_cup_foam_thick"],
               "glass_cup": ["fx_glass_cup_crema", "fx_glass_cup_milk", "fx_glass_cup_foam_thick", "fx_glass_cup_rosetta"],
               "latte_mug": ["fx_latte_mug_crema", "fx_latte_mug_milk", "fx_latte_mug_foam_thick"],
               "takeaway_cup": ["fx_takeaway_cup_crema", "fx_takeaway_cup_milk", "fx_takeaway_cup_foam_thick"]}   # caps that ride on the fill surface
    FOAM_THICK_ML = 60.0                                                  # foam poured into a cup from here on shows the thick dome (a cappuccino: 120 mL of foam
                                                                          # in 150 mL of milk, 100 mL poured → 80; velvety milk gives 53, microfoam 33)
    _fill_heights = None
    CONTAINER_WORDS = {"hopper": "the hopper", "water_tank": "the water tank", "drip_tray": "the drip tray"}   # props keep their id: the session names them ("the cup")
    display_ids = ("scale",)
    # plan 2 Task 5: the state the coffee families change and the corpus sub-goals test (names fixed in 2026-10-19-coffee-corpus.md)
    CUPS = ("cup", "glass_cup", "glass", "latte_mug", "takeaway_cup")                                  # vessels a drink goes into: espresso / milk / water / ice, crema, rosetta, warm
    CLEANABLE = ("portafilter", "jug", "dosing_cup") + CUPS               # rows with a `clean` attribute (rinse sets it, a shot or milk dirties it;
                                                                          # the dosing cup: Task 9 review ruling, design row 30)
    FILTERS = ("single", "double")                                        # the filter basket (single / double wall)
    PROGRAM_ML = (20.0, 90.0)                                             # what a key can be programmed to (design table: program_shot)
    PROGRAM_MLS = 2.0                                                     # the flow while a key is recorded in program mode (program_shot waits mL / 2 s)
    TAMP_FIRM_KPA = 15.0                                                  # "firm" in the design table: the pressure the legacy tamper move applies
    SCOOP_ML = 25.0                                                       # one ice scoop in the ledger's mL
    TAMP_WORDS = {"lightly": 5.0, "firmly": 15.0}                        # Task 7: tamp pressure words → kPa (design row 11)
    HEAP_MM, PUCK_MM = 22.0, 18.0                                         # the full grounds column and the puck it presses to at TAMP_FIRM_KPA
    PUCK_MIN_MM = 15.0                                                    # the full column never presses under 15 mm (whole-plan review, Important 3)
    PURGE_MLS = 15.0                                                      # water through the open / empty group head, a spent puck, or pumped behind the blind disc
    MANUAL_HOLD_S = 1.0                                                   # a 1 CUP / 2 CUP key held this long or longer is the manual run (it runs while held)
    GROUP_CLEAN_S = 1.0                                                   # a water run through the open / empty group head of at least this long cleans the group head
    RUN_KINDS = ("espresso", "untamped", "spent", "blind", "water")       # what a key run produces, by the basket it finds (_run_kind)
    SHOT_ML = {"single": 30.0, "double": 60.0, "ristretto": 20.0, "lungo": 90.0}
    SHOT_KEY = {"single": "1 cup", "double": "2 cup", "ristretto": "1 cup", "lungo": "2 cup"}
    BREW_ML = (15.0, 90.0)                                                # "brew <mL> of espresso" / "brew for <s>"
    # coffee family set plan Task 8: milk and water (design rows 20–28)
    STEAM_S = (2.0, 20.0)                                                 # steam: how long the milk is steamed
    MILK_START_C, STEAM_C_PER_S = 4.0, 5.0                                # the milk warms 5 °C per second of steam from the fridge's 4 °C
    MILK_MAX_C = 100.0                                                    # ... and never past boiling (20 s would be 104 °C)
    FOAM_MLS, FOAM_MAX_ML = 10.0, 120.0                                   # foam_ml = min(120, 10·s) once s ≥ STEAM_FOAM_S
    STEAM_WAND_OPEN = 0.6                                                 # the wand swings out 0.6 of its travel (−0.6 rad): its tip over jug_place (Task 8 ruling)
    WAND_PURGE_MLS, WAND_CLEAN_S = 10.0, 1.0                              # steam through the empty wand: 10 mL/s of condensate into the tray; 1 s cleans its inside
    HOT_WARM_ML, HOT_RINSE_ML = 60.0, 45.0                                # hot water into a cup warms it at 60 mL (preheat: 4 s); 45 mL (3 s) rinses a vessel once emptied
    TEXTURES = {"microfoam": 50.0, "velvety": 80.0, "thick foam": 120.0}  # the foam a texture word asks for (wait until the milk is <texture>)
    WAIT_CAP_S = 60.0                                                     # wait until <condition>: the cap unless `for at most <dur>` gives one
    MILK_POUR_MLS, MILK_TILT_DEG, ROSETTA_FOAM_ML = 20.0, 45, 80.0        # pour_milk: slow (mL / 20 s) at 45°; a rosetta needs ≥ 80 mL of foam
    WIPED = ("drip_tray", "machine", "counter", "portafilter", "group_head")   # the surfaces wipe marks `wiped` (the wand clears wand_dirty instead; batch 6: the
                                                                          # portafilter's rim and basket, the group head's shower screen)
    # coffee_manual_coverage batch 1 (2026-12-01): the filter baskets as props, the Razor, the dosing funnel
    BASKETS = {"basket_single_1": ("single", 1), "basket_single_2": ("single", 2), "basket_dual_1": ("dual", 1), "basket_dual_2": ("dual", 2)}
    BASKET_HOME = "basket_single_2"                                       # the basket whose home is the seat (config/scenes: at_anchor basket_seat)
    BASKET_SEAT, FUNNEL_SEAT = "basket_seat", "funnel_seat"               # scene anchors on the portafilter at its home
    NOMINAL_G = {1: 10.0, 2: 18.0}                                        # what a 1 CUP / 2 CUP basket takes (manual p. 19: 8–11 g, 16–19 g); the Razor trims to it
    IDEAL_GRIND = 8.5                                                     # the flow a dual-wall basket regulates to, whatever the grind size (flow_mls' centre)
    # coffee_manual_coverage batch 2 (2026-12-01): washing and soaking
    WASH_PARTS = ("drip_tray", "water_tank")                              # device parts scrubbed where they stand once slid out and emptied
    WASH_PROPS = ("portafilter", "jug", "dosing_cup", "cup", "glass", "glass_cup", "cleaning_disc", "wdt_tool", "razor", "dosing_funnel", "hopper_lid",
                  "burr", "scoop", "filter_cartridge", "filter_cartridge_new", "filter_holder", "basket_single_1", "basket_single_2", "basket_dual_1", "basket_dual_2")
    SOAKABLE = ("cleaning_disc", "filter_cartridge", "filter_cartridge_new", "basket_single_1", "basket_single_2", "basket_dual_1", "basket_dual_2")
    SOAK_IN = {"cup": "cup_in", "glass": "glass_in", "glass_cup": "glass_cup_in", "sink": "sink_in"}   # vessel → the place inside it
    SOAK_WATER_ML = {"cup": 60.0, "glass": 60.0, "glass_cup": 60.0, "sink": 200.0}   # the sink: an emptied drip tray's water is enough
    SOAK_NEED_S = {"filter_cartridge_new": 300.0, "filter_cartridge": 300.0}   # the manual: a new cartridge 5 minutes; everything else 20 minutes
    SOAK_DEFAULT_S = 1200.0
    SKIP_MIN_S = 60.0                                                     # a wait this long with the machine idle is a time skip (one short idle step)
    HOLDER_SEAT = "tank_holder_seat"                                      # batch 3: the filter holder's home on the tank floor; the cartridges seat in it
    # coffee_manual_coverage batch 4: the machine's own interface — heating, the STEAM light, key combinations, the temperature mode, beeps, Empty Me!
    HEAT_S = 25.0                                                         # after POWER on the machine heats (the POWER light flashes); the panel keys wait
    STEAM_HEAT_S = 0.8                                                    # the STEAM light flashes this long after the dial turns to steam, then stays on
    EMPTY_ME_ML = 150.0                                                   # the drip tray's float shows Empty Me! from here
    TEMP_KEYS = {"program": 0, "1 cup": 2, "2 cup": 4, "filter size": -2, "power": -4}   # the temperature mode's keys (°F from the default)
    TEMP_MODE_S = 5.0                                                     # the window after PROGRAM + POWER
    RESET_HOLD_S = 3.0                                                    # PROGRAM held this long restores the default volumes and temperature
    COMBO_CLEAN_HOLD_S = 10.0
    # coffee_manual_coverage batches 5–6: the wand tip and the cleaning tool; the burr well
    BURR_WELL_G = 4.0                                                     # grounds left in the burr well after a grind: the grinder runs them out with the hopper empty
    PANEL_KEYS = ("1 cup", "2 cup", "program", "filter size")             # keys that do nothing while the power is off
    WATER_ROW = "water_tank"                                              # the ledger row the pump draws from (allen_espresso_room: the Linea's water line)
    LOOK_IDLE, LOOK_PROGRAM = "btn_power_face", "btn_one_cup_face"        # where an idle / programming wait looks
    STATE_FX_OWNERS = ("device", "steam_wand", "burr")                    # state effects that belong to no ledger row (lights, the wand's milk film,
                                                                          # the grounds dust on the upper burr while the grinder needs cleaning)
    # coffee family set plan Task 9: cleaning (design rows 29–35)
    EMPTIED = ("drip_tray", "water_tank", "knock_box", "jug") + CUPS     # what `empty … into the sink` empties (the design row 29 list)
    DRAINS = ("portafilter",)                                             # a filter basket drains: hot water over it runs on into the drip tray
    COUNT_POUR_RATE = 1.0                                                 # pucks and tablets leave a tipped container one per second
    DUMP_TILT_DEG = 110                                                   # the knock box is turned over to drop its pucks (at the default 70° the
                                                                          # tall box puts the hand 0.04–0.08 m past reach over the sink)
    NOT_FILL = ("ice", "tablet")                                          # contents a fill mesh does not show (cubes are their own meshes; a tablet)
    BACKFLUSH_N = (1, 10)
    DESCALER_ML, DESCALE_TANK_ML = 100.0, 1000.0                          # descale: 100 mL of descaler, the tank topped up with water to 1000 mL
    DESCALER_TILT_DEG = 45                                                # the slim bottle is held at its neck, right at the lip: tipped the default 70°
                                                                          # over the raised tank at the machine's back, the hand is 1.7 cm past reach
    CYCLES = {   # the cleaning cycles: the key held to start one (hold_s; the design's 1 CUP + 2 CUP + POWER / 2 CUP + POWER combinations are
                 # one held key here), how long the machine then runs (s) and what it flushes from the tank into the drip tray (mL)
        "backflush": {"key": "1 cup", "hold_s": 10.0, "s": 10.0, "ml": 30.0, "words": "backflush cycle",
                      "effects": ["gauge_needle", "display"], "subject": "gauge_face"},    # the blind disc: no stream, the pressure dumps into the tray
                                                                                           # inside the machine: the camera frames the gauge (plan 3 Task 1)
        "clean": {"key": "1 cup", "hold_s": 3.0, "s": 25.0, "ml": 150.0, "words": "cleaning cycle",
                  "effects": ["fx_brew", "gauge_needle", "display"], "subject": "cup_place"},
        "descale": {"key": "2 cup", "hold_s": 5.0, "s": 25.0, "ml": 300.0, "words": "descaling cycle",
                    "effects": ["fx_brew", "gauge_needle", "display"], "subject": "cup_place"}}
    START_FIELDS = {"power": "bool", "filter": "filter", "programmed_ml": "programmed", "group_dirty": "bool", "wand_dirty": "bool",
                    "filter_age": "count", "clean_light": "bool", "descale_light": "bool", "grinder_clean": "bool", "backflush_cycles": "count",
                    "tamped_kpa": "number", "distributed": "bool", "trimmed": "bool", "milk_temp_c": "number", "foam_ml": "number", "swirled": "bool", "tapped": "bool",
                    "heating_left_s": "number", "temp_offset_f": "number", "wand_blocked": "bool", "burr_well_g": "number",
                    "warm": "cups", "rosetta": "cups", "clean": "clean", "roast": "roast"}  # `start_state.device` keys → value kind
    ROASTS = ("light", "medium", "dark")                                    # the beans' roast: the bake colours the beans (coffee_sim_realism Task 6)
    START_DERIVED = {"tray_ml": "ledger.drip_tray", "knock_box_pucks": "ledger.knock_box", "tank_ml": "ledger.water_tank", "beans_g": "ledger.hopper",
                     "grounds_g": "ledger.portafilter or ledger.dosing_cup", "puck": "ledger.portafilter.flags", "locked": "at: {portafilter: group_locked}",
                     "hopper_on": "at.hopper", "burr_on": "at.burr", "cartridge": "at.filter_cartridge / at.filter_cartridge_new",
                     "busy": "nothing (a shot or cycle in progress)", "last_shot": "nothing (the last shot pulled)"}

    def __init__(self, dev):
        super().__init__(dev)
        from device_video.semantic.ledger import Ledger
        self.ledger = Ledger(self.LEDGER_SPEC)
        self.power = True                 # the corpus default: the machine is on (start_of_day starts it off via start_state.device.power)
        self.mode = None              # None | program
        self.programming = False
        self.grinding = None          # {"target": cid, "left_g": g, "done_g": g}
        self.shot = None              # {"key", "target_ml", "t_s", "mL", "into", "done"}
        self.last_cycle_miss = None   # why a long key hold started no cycle (the press's feedback says it)
        self.last_shot = None         # the finished shot's note
        self.shots_done = 0           # scene-graph counters (design 2026-10-18-scene-graph-subgoals-design.md Sec. 6)
        self.last_shot_rec = {"key": None, "target_ml": None, "ml": None, "stopped": None, "elapsed_s": None, "verdict": None, "kind": None}   # corpus: last_shot
        self.steam_s_total = 0.0      # seconds the steam dial stood at "steam" during waits, jug or not
        self.steam_s = 0.0            # seconds of steam into milk (the foam and the temperature follow it)
        self.steamed_since_on = False # milk was foamed since the dial last went to steam: leaving steam puts the film on the wand (on_knob)
        self.wand_purge_s = 0.0       # seconds of steam blown through the empty wand since it last foamed milk (≥ WAND_CLEAN_S: its inside is clean)
        self.wand_inside_clean = True
        self.hot_in = {}              # container → mL of hot water run into or through it since it was last emptied (warm at 60, rinsed at 45)
        self.rinse_pending = set()    # containers that took ≥ HOT_RINSE_ML of hot water and are clean once emptied (the basket drains: clean at once)
        self._knob_fx = []            # state effects a dial turn switches (the wand's milk film when the dial leaves steam), read by the expander
        self.overflow_ml = 0.0        # water the drip tray could not take (pumped from the tank, lost over its rim): tank + tray + overflow is conserved
        self.tare_g = 0.0
        self.at = {}                  # prop → place anchor (props at home are absent)
        self.masses = {}              # prop → dry mass in g
        self.joints = {"grind_size": 0.0, "grind_amount": 0.0, "steam_dial": 0.0}
        self.parts_open = {}          # part → opening fraction (the water tank must be out to reach the old filter cartridge)
        self.shown = {}               # container → the state-effect ids currently shown
        self.last_display = {"scale": "0.0"}
        # ---- plan 2 Task 5: the corpus' device and container state (graph_attrs / container_attrs; a program's start_state.device sets it)
        self.filter = "single"                    # the filter basket in the portafilter: "single" | "double" (wall)
        self.programmed = dict(self.CUP_ML)       # key → programmed shot volume in mL (graph attr `programmed_ml`)
        self.recording = None                     # program mode: {"key", "t_s"} from the key's first press; its second press stores PROGRAM_MLS × t_s
        self.group_dirty = False                  # coffee oils on the group head (purge / backflush clear it)
        self.wand_dirty = False                   # the milk film on the wand tip (state effect fx_wand_milk; wiping clears it)
        self.filter_age = 0                       # the water filter's age (replace_filter resets it)
        self.clean_light = False                  # the CLEAN light (state effect fx_led_clean_on; the cleaning cycle clears it)
        self.descale_light = False                # the DESCALE light (state effect fx_led_descale_on; descaling clears it)
        self.grinder_clean = True
        self.tamped_kpa = 0.0                     # the tamp pressure on the portafilter's grounds (the attribute is 0 while not tamped)
        self.distributed = False                  # the grounds in the portafilter were distributed (WDT)
        self.milk_temp_c = 4.0                    # the milk in the jug: temperature, foam, swirled / tapped
        self.roast = "medium"                     # the beans' roast (start_state.device.roast; the bake colours the beans by it)
        self.foam_ml = 0.0
        self.foam_in = {}                         # CUPS → mL of foam a pour carried in (coffee_sim_realism Task 3: the cap it shows)
        self.swirled = False
        self.tapped = False
        self.warm = set()                         # CUPS that were preheated
        self.rosetta = set()                      # CUPS with a rosetta poured on the crema
        self.clean = {cid: True for cid in self.CLEANABLE}
        self.backflush_cycles = 0
        self.wiped = set()
        self.trimmed = False                      # the puck was trimmed to the basket's dose with the Razor (batch 1)
        self.washed = set()                       # props scrubbed with the brush or lifted clean out of a soak (batch 2)
        self.soaking = {}                         # prop → {"in": vessel, "t0": clock_s, "need_s": s} while it lies in the water
        self.clock_s = 0.0                        # the logic's clock (ticks and time skips)
        self.skipped_s = 0.0                      # time skipped so far (idle minutes the video does not show)
        self.filter_date_months = 0               # the holder's date ring, months ahead (batch 3; 0 = never set)
        self.heating_left_s = 0.0                 # batch 4: seconds of heating left after POWER on (the machine starts ready)
        self.steam_heat_left_s = 0.0              # seconds before steam flows after the dial turns to steam
        self.temp_offset_f = 0                    # the water temperature offset set in the temperature mode (°F)
        self.temp_mode_left_s = 0.0               # the temperature mode's window
        self.wand_tip_on = True                   # batch 5: the steam wand's tip screwed on (state effect fx_wand_tip)
        self.wand_blocked = False                 # the tip's holes blocked (start_state); the pin clears it
        self.burr_well_g = self.BURR_WELL_G       # batch 6: grounds in the burr well (the machine has been used; a grind leaves 4 g, brushing clears it)                        # WIPED surfaces wiped with the cloth (graph attr `wiped`, a sorted list)
        self.cycle = None                         # a cleaning cycle (CYCLES) from begin_cycle: {kind, …, t_s, ml_done, running}; running from its key press
        self.last_cycle = None                    # the finished cycle: {"kind", "ml"}
        self.emptying = None                      # empty / rinse: the ledger row the family's next pour empties the source into (on_pour)

    # ---- derived settings
    def dose_g(self):
        q = self.joints["grind_amount"]
        return self.DOSE_REST_G + (4.0 if q >= 0 else 10.0) * q / 2.4

    def grind_size(self):
        return 8.5 + 7.5 * self.joints["grind_size"] / 2.1

    def steam_position(self):
        q = self.joints["steam_dial"]
        return "steam" if q > 0.3 else ("hot water" if q < -0.3 else "off")

    @classmethod
    def flow_mls(cls, size):
        return cls.FLOW_MLS * 2 ** ((size - 8.5) / 7.5)

    @classmethod
    def shot_time_s(cls, size, target_ml):
        return cls.PREINFUSION_S + target_ml / cls.flow_mls(size)

    @classmethod
    def verdict(cls, key, t_s):
        lo, hi = cls.BANDS_S[key]
        return "in range" if lo <= t_s <= hi else ("too fast — grind finer" if t_s < lo else "choked — grind coarser")

    def snapshot(self):
        return {"power": self.power, "mode": self.mode, "grinding": bool(self.grinding), "shot": bool(self.shot and not self.shot["done"]),
                "steam": self.steam_position(), "at": dict(self.at)}

    def graph_attrs(self):
        """The device node: every device attribute of the corpus reference (power … busy) plus the earlier structured state."""
        shot_running = bool(self.shot and not self.shot["done"])
        busy = bool(self.grinding) or shot_running or self.steam_position() != "off" or self.programming or self.cycle_running()
        return {"power": self.power, "mode": self.mode, "busy": busy, "grinding": bool(self.grinding), "shot_running": shot_running,
                "steam": self.steam_position(), "grind_size": round(self.grind_size(), 2), "dose_g": round(self.dose_g(), 1),
                "scale_g": round(self.scale_g(), 1), "tare_g": round(self.tare_g, 1), "shots_done": self.shots_done,
                "last_shot": dict(self.last_shot_rec), "steam_s_total": self.steam_s_total, "at": dict(self.at),
                "filter": self.filter, "programmed_ml": dict(self.programmed), "group_dirty": self.group_dirty, "wand_dirty": self.wand_dirty,
                "tray_ml": self.tray_ml(), "knock_box_pucks": self.knock_box_pucks(), "tank_ml": self.tank_ml(), "filter_age": self.filter_age,
                "clean_light": self.clean_light, "descale_light": self.descale_light, "grinder_clean": self.grinder_clean,
                "hopper_on": self.hopper_on(), "burr_on": self.burr_on(), "locked": self.locked, "backflush_cycles": self.backflush_cycles,
                "wiped": sorted(self.wiped), "overflow_ml": round(self.overflow_ml, 3), "displays": {"scale": self.scale_text()},
                "basket": self.basket(), "funnel_on": self.funnel_on(), "trimmed": self.trimmed,
                "washed": sorted(self.washed), "soaking": {k: {"in": v["in"], "min": round((self.clock_s - v["t0"]) / 60, 2)} for k, v in self.soaking.items()},
                "clock_s": round(self.clock_s, 2), "skipped_s": round(self.skipped_s, 1), "filter_date_months": self.filter_date_months,
                "heating_left_s": round(self.heating_left_s, 1), "steam_ready": self.steam_position() != "off" and self.steam_heat_left_s <= 1e-9,
                "temp_offset_f": self.temp_offset_f, "empty_me": self.tray_ml() >= self.EMPTY_ME_ML - 1e-9,
                "wand_tip_on": self.wand_tip_on, "wand_blocked": self.wand_blocked, "burr_well_g": round(self.burr_well_g, 2)}

    # ---- plan 2 Task 5: derived state (one helper per number; the ledger and `at` are the only sources)
    @property
    def locked(self):
        """The portafilter is locked in the group head: its ledger flag (set and cleared by the move into / out of `group_locked`)."""
        return self.ledger.flag("portafilter", "locked")

    def tray_ml(self):
        return self.ledger.amount("drip_tray")

    def knock_box_pucks(self):
        return self.ledger.amount("knock_box", "puck")

    def tank_ml(self):
        return self.ledger.amount(self.WATER_ROW)

    def water_ml(self, cid):
        """Water in a vessel: poured (`water`) and from the hot-water outlet (`hot_water`)."""
        return self.ledger.amount(cid, "water") + self.ledger.amount(cid, "hot_water")

    def ice_scoops(self, cid):
        return int(round(self.ledger.amount(cid, "ice") / self.SCOOP_ML))

    def cycle_running(self):
        """A cleaning cycle (backflush / cleaning / descaling) is running: between its key press and its end (Task 9: `busy`)."""
        return bool(self.cycle and self.cycle["running"])

    def hopper_on(self):
        """The hopper sits on the grinder (props at home are absent from `at`; a move onto its own seat is normalised to home)."""
        return "hopper" not in self.at

    def burr_on(self):
        return "burr" not in self.at

    def cartridge(self):
        """Which water-filter cartridge sits on the tank's filter seat: "new" (moved there), "old" (at its home, the seat) or None."""
        if self.at.get("filter_cartridge_new") == "tank_filter_seat":
            return "new"
        return "old" if "filter_cartridge" not in self.at else None

    def basket(self):
        """The filter basket seated in the portafilter: a basket prop moved onto the seat, else the one whose home is the seat while it is
        at home (props at home are absent from `at`), else None (the portafilter is bare)."""
        for pid in self.BASKETS:
            if self.at.get(pid) == self.BASKET_SEAT:
                return pid
        return self.BASKET_HOME if self.BASKET_HOME not in self.at else None

    def basket_kind(self):
        """(wall, cups) of the seated basket: ("single" | "dual", 1 | 2), or (None, None)."""
        b = self.basket()
        return self.BASKETS[b] if b else (None, None)

    def basket_words(self):
        wall, cups = self.basket_kind()
        return f"{wall} wall {'one' if cups == 1 else 'two'}-cup basket" if wall else "no basket"   # not "cup": the session would read the cup prop's id

    def funnel_on(self):
        return self.at.get("dosing_funnel") == self.FUNNEL_SEAT

    def nominal_g(self):
        return self.NOMINAL_G[self.basket_kind()[1]] if self.basket() else None

    def container_attrs(self, cid):
        """The corpus' container attributes of one ledger row (merged into its scene-graph node); {} for rows without any."""
        L = self.ledger
        if cid == "portafilter":
            return {"grounds_g": L.amount(cid, "grounds"), "tamped_kpa": self.tamped_kpa,     # kept equal to the flag (check_start_state, moves)
                    "distributed": self.distributed, "puck": L.flag(cid, "puck"), "clean": self.clean[cid],
                    "basket": self.basket_words(), "trimmed": self.trimmed, "funnel_on": self.funnel_on()}
        if cid == "jug":
            return {"milk_ml": L.amount(cid, "milk"), "foam_ml": self.foam_ml, "milk_temp_c": self.milk_temp_c, "swirled": self.swirled,
                    "tapped": self.tapped, "clean": self.clean[cid]}
        if cid in self.CUPS:
            return {"espresso_ml": L.amount(cid, "espresso"), "milk_ml": L.amount(cid, "milk"), "water_ml": self.water_ml(cid),
                    "ice_scoops": self.ice_scoops(cid), "crema": L.flag(cid, "crema"), "rosetta": cid in self.rosetta, "warm": cid in self.warm,
                    "clean": self.clean[cid]}
        if cid == "hopper":
            return {"beans_g": L.amount(cid, "beans")}
        if cid == "dosing_cup":
            return {"grounds_g": L.amount(cid, "grounds"), "clean": self.clean[cid]}
        if cid == "water_tank":
            return {"cartridge": self.cartridge()}
        return {}

    # ---- plan 2 Task 5: a program's start_state.device block
    def apply_start_state(self, d):
        """Set the logic's own fields from `start_state.device` (applied before the ledger rows and `at`). Unknown keys and derived
        attributes raise KeyError (a derived one names where it is set); a value of the wrong kind raises ValueError."""
        if not isinstance(d, dict):
            raise ValueError(f"start_state.device must be a mapping, got {d!r}")
        for k, v in d.items():
            if k in self.START_DERIVED:
                raise KeyError(f"start_state.device.{k} is derived: set it through {self.START_DERIVED[k]}")
            if k not in self.START_FIELDS:
                raise KeyError(f"start_state.device: unknown key {k!r}; valid: {', '.join(sorted(self.START_FIELDS))}")
            kind = self.START_FIELDS[k]
            if kind == "roast":
                if v not in self.ROASTS:
                    raise ValueError(f"start_state.device.roast must be one of {', '.join(self.ROASTS)}, got {v!r}")
                self.roast = v
                continue
            if kind == "bool":
                if type(v) is not bool:
                    raise ValueError(f"start_state.device.{k} must be true or false, got {v!r}")
                setattr(self, k, v)
            elif kind in ("number", "count"):
                if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or (kind == "count" and v != int(v)):
                    raise ValueError(f"start_state.device.{k} must be a {'whole ' if kind == 'count' else ''}number ≥ 0, got {v!r}")
                setattr(self, k, int(v) if kind == "count" else float(v))
                if k == "tamped_kpa":                                     # the single knob: the pressure sets the ledger's tamped flag
                    self.ledger.set_flag("portafilter", "tamped", self.tamped_kpa > 0)
            elif kind == "filter":
                if v not in self.FILTERS:
                    raise ValueError(f"start_state.device.filter must be one of {', '.join(self.FILTERS)}, got {v!r}")
                self.filter = v
            elif kind == "programmed":
                if not isinstance(v, dict):
                    raise ValueError(f"start_state.device.programmed_ml must map keys to mL, got {v!r}")
                lo, hi = self.PROGRAM_ML
                for key, ml in v.items():
                    if key not in self.CUP_ML:
                        raise ValueError(f"start_state.device.programmed_ml: unknown key {key!r} ({', '.join(self.CUP_ML)})")
                    if isinstance(ml, bool) or not isinstance(ml, (int, float)) or not lo <= ml <= hi:
                        raise ValueError(f"start_state.device.programmed_ml[{key}] must be {lo:g}–{hi:g} mL, got {ml!r}")
                    self.programmed[key] = float(ml)
            elif kind == "cups":
                if not isinstance(v, list) or any(c not in self.CUPS for c in v):
                    raise ValueError(f"start_state.device.{k} must list vessels among {', '.join(self.CUPS)}, got {v!r}")
                setattr(self, k, set(v))
            elif kind == "clean":
                if not isinstance(v, dict) or any(c not in self.CLEANABLE or type(x) is not bool for c, x in v.items()):
                    raise ValueError(f"start_state.device.clean must map {', '.join(self.CLEANABLE)} to true / false, got {v!r}")
                self.clean.update(v)
            else:
                raise NotImplementedError(f"start field kind {kind!r}")

    def check_start_state(self):
        """After the whole start state is applied (device, ledger rows, at): the tamp pressure and the ledger's `tamped` flag agree.
        `device.tamped_kpa` is the one knob; a spent puck needs only `puck: true` (tamped_kpa 0 describes fresh, untamped grounds)."""
        flag = self.ledger.flag("portafilter", "tamped")
        if flag and self.tamped_kpa <= 0:
            raise ValueError("start_state: the portafilter is flagged tamped without a pressure: set device.tamped_kpa (15 = firm) instead of "
                             "ledger.portafilter.flags.tamped (a spent puck needs only puck: true)")
        if self.tamped_kpa > 0 and not flag:
            raise ValueError("start_state: device.tamped_kpa is set but ledger.portafilter.flags.tamped is false: drop the flag, tamped_kpa sets it")
        if self.tamped_kpa > 0 and self.ledger.amount("portafilter", "grounds") <= 0:
            raise ValueError("start_state: device.tamped_kpa needs grounds in the portafilter (ledger.portafilter.contents.grounds)")

    def condition_words(self):
        """The conditions that differ from a fresh machine, {what: value} in words (empty by default, so the default state line stays as it
        was): the lights, the dirty wand / group head, the filter age, the basket, programmed volumes, dirty or warm vessels."""
        out = {}
        if self.clean_light:
            out["CLEAN light"] = "on"
        if self.descale_light:
            out["DESCALE light"] = "on"
        if self.wand_dirty:
            out["steam wand"] = "dirty"
        if self.group_dirty:
            out["group head"] = "dirty"
        if not self.grinder_clean:
            out["grinder"] = "needs cleaning"
        if self.filter_age:
            out["water filter age"] = str(self.filter_age)
        if self.filter != "single":
            out["filter basket"] = f"{self.filter} wall"
        for key, ml in self.programmed.items():
            if ml != self.CUP_ML[key]:
                out[f"{key.upper()} programmed to"] = f"{ml:g} mL"
        for cid in self.CLEANABLE:
            adj = (["dirty"] if not self.clean[cid] else []) + (["warm"] if cid in self.warm else [])
            if adj:
                out[cid.replace("_", " ")] = " and ".join(adj)
        return out

    def container_words(self, cid):
        return self.CONTAINER_WORDS.get(cid, cid)

    # ---- entities ↔ ledger rows
    def container_of(self, entity):
        if entity.kind == "object" and self.ledger.has(entity.id):
            return entity.id
        if entity.kind == "region":
            return self.PLACE_CONTAINER.get(entity.id)
        return None

    def _prop_at(self, anchor):
        return next((pid for pid, a in self.at.items() if a == anchor), None)

    # ---- hooks
    def on_part(self, e, frac):
        self.parts_open[e.part] = float(frac)
        return {}

    def hopper_lid_on(self):
        """The lift-off lid sits on the hopper: it is at its home (props at home are absent from `at`; a move that names the lid's own
        seat is normalised to its home by the move family)."""
        return "hopper_lid" not in self.at

    def on_knob(self, e, q):
        was = self.steam_position() if e.part == "steam_dial" else None
        if e.part in self.joints:
            self.joints[e.part] = float(q)
        if was == "steam" and self.steam_position() != "steam" and self.steamed_since_on:
            self.wand_dirty = True                                        # the dial leaves steam after foaming milk: the film on the wand tip
            self.steamed_since_on = False
            self._knob_fx += self.state_fx_delta(["steam_wand"])
        if e.part == "steam_dial":                                        # batch 4: steam heats first (the light flashes, then solid); hot water is at once
            now = self.steam_position()
            if now == "steam" and was != "steam":
                self.steam_heat_left_s = self.STEAM_HEAT_S
            elif now != "steam":
                self.steam_heat_left_s = 0.0
            self._knob_fx += self.state_fx_delta(["device"])
        return {}

    def knob_state_fx(self):
        """The state effects the last dial turn switched (the expander puts them on its last rotate step), cleared."""
        fx, self._knob_fx = self._knob_fx, []
        return fx

    def dial_target(self, e, setting):
        if e.part == "grind_amount" and setting.kind == "weight":
            d = setting.value
            if not self.DOSE_G[0] - 1e-6 <= d <= self.DOSE_G[1] + 1e-6:
                raise ValueError(f"a dose of {d:g} g is outside the dial's 8–22 g")
            return 2.4 * (d - self.DOSE_REST_G) / (4.0 if d >= self.DOSE_REST_G else 10.0)
        if e.part == "grind_size" and setting.kind == "grind":
            return 2.1 * (setting.value - 8.5) / 7.5
        if e.part == "steam_dial":
            if setting.kind == "position":
                return float(setting.value)
            if setting.kind == "enum":
                return 1.0 if setting.value == 1.0 else 0.0
            if setting.kind == "time" and setting.value == 0:
                return 0.0
        return None

    def check_move(self, obj, place_anchor):
        if obj.id == "burr" and "hopper" not in self.at:
            return "take hopper off the grinder first: burr sits under it"
        if obj.id == "hopper" and self.hopper_lid_on():                    # the lid would be left floating: props do not carry props
            return "take hopper_lid off first"
        if obj.id == "hopper_lid" and place_anchor == "prop_home.hopper_lid" and "hopper" in self.at:
            return "put hopper back on its seat first"                      # the lid's home is the seated hopper's rim
        if obj.id in ("filter_cartridge", "filter_cartridge_new") and (place_anchor == "tank_filter_seat" or obj.id == "filter_cartridge") \
                and self.parts_open.get("water_tank", 0.0) < 0.5:
            return "slide water_tank out first"                             # the cartridges seat on the tank floor inside the machine
        if obj.id == "filter_cartridge_new" and place_anchor == "tank_filter_seat" and self.cartridge() == "old":
            return "take filter_cartridge off the filter seat first"
        if obj.id in ("filter_cartridge", "filter_cartridge_new") and place_anchor == "tank_filter_seat" and "filter_holder" in self.at:
            return "put filter_holder back in the tank first"              # batch 3: the cartridges seat in the holder
        if obj.id == "filter_holder":
            if self.parts_open.get("water_tank", 0.0) < 0.5 and (place_anchor == f"prop_home.{obj.id}" or "filter_holder" not in self.at):
                return "slide water_tank out first"
            if "filter_holder" not in self.at and self.cartridge() is not None:
                return f"take the {self.cartridge()} cartridge out of filter_holder first"
        if obj.id == "tamper" and place_anchor == "tamp_on_basket" and self.ledger.amount("portafilter", "grounds") <= 0:
            return "portafilter is empty: nothing to tamp"
        if place_anchor == "cradle_rest" and obj.id not in ("portafilter", "dosing_cup"):
            return "only portafilter or dosing_cup go into the grinder cradle"   # a seated basket does not grind: the push does (fam_grind)
        # coffee_manual_coverage batch 1: the baskets and the funnel seat on the portafilter at its home; a bare portafilter grinds nothing
        seat_home = f"prop_home.{self.BASKET_HOME}"
        if place_anchor == self.BASKET_SEAT and obj.id not in self.BASKETS:
            return "only a filter basket goes into the basket seat"
        if obj.id in self.BASKETS:
            into_seat = place_anchor in (self.BASKET_SEAT, seat_home) and obj.id == (self.BASKET_HOME if place_anchor == seat_home else obj.id)
            leaving = self.basket() == obj.id and not into_seat
            if into_seat or leaving:
                if "portafilter" in self.at:
                    return "put portafilter back in its place first"
                if self.funnel_on():
                    return "take dosing_funnel off portafilter first"
                if self.at.get("cleaning_disc") == "tamp_on_basket" or self.at.get("tamper") == "tamp_on_basket":
                    return f"take {'cleaning_disc' if self.at.get('cleaning_disc') == 'tamp_on_basket' else 'tamper'} off portafilter first"
            if into_seat and self.basket() not in (None, obj.id):
                return f"take {self.basket()} out of portafilter first"
            if leaving and self.ledger.amount("portafilter") > 0:
                return f"portafilter holds {self.ledger.words('portafilter')}: knock it out or empty it first"
        if obj.id == "dosing_funnel" and place_anchor == self.FUNNEL_SEAT:
            if "portafilter" in self.at:
                return "put portafilter back in its place first"
            for pid in ("cleaning_disc", "tamper"):
                if self.at.get(pid) == "tamp_on_basket":
                    return f"take {pid} off portafilter first"
        if obj.id in ("tamper", "cleaning_disc") and place_anchor == "tamp_on_basket" and self.funnel_on():
            return "take dosing_funnel off portafilter first"
        return None

    def _cradle_reason(self):
        """Why the grinder cannot run now (hopper seated, upper burr in, lid on, beans in the hopper), or None: the move into the
        cradle and the grind family refuse with the same words."""
        if "hopper" in self.at:                                               # props at home are absent from `at` (plan 2 Task 4: hopper / lid / burr are props)
            return "seat hopper on the grinder first"
        if "burr" in self.at:
            return "put burr back in the grinder first"
        if not self.hopper_lid_on():
            return "put hopper_lid back on hopper first"
        if self.ledger.amount("hopper", "beans") <= 0 and self.burr_well_g <= 1e-9:
            return "hopper is empty: add beans first"                     # batch 6: with grounds in the burr well the grinder runs them out
        return None

    def on_move(self, obj, place):
        prev = self.at.get(obj.id)
        if place.startswith("prop_home."):
            self.at.pop(obj.id, None)
        else:
            self.at[obj.id] = place
        self.masses.setdefault(obj.id, float(obj.extra.get("mass_kg", 0.0)) * 1000.0)
        self.note = None
        self.display_at = "attach" if prev == "scale_place" else "detach"     # a reading changes when the container lifts off / lands
        if prev == "cradle_rest" and self.grinding and self.grinding["target"] == obj.id:
            self.grinding = None                                          # lifting the basket out of the cradle stops the grinder
        if prev == "group_locked" and obj.id == "portafilter":
            self.ledger.set_flag("portafilter", "locked", False)
            if self.shot and not self.shot["done"]:
                self.note = self._finish_shot(stopped=True)               # unlocking mid-shot ends the shot
        if place == "group_locked" and obj.id == "portafilter":
            self.ledger.set_flag("portafilter", "locked", True)
        if obj.id == "filter_cartridge_new" and place == "tank_filter_seat":
            self.on_filter_replaced()                                     # the new cartridge seated: the filter is new
        if place == "tamp_on_basket" and obj.id == "tamper":
            self.ledger.set_flag("portafilter", "tamped", True)
            self.tamped_kpa = self.TAMP_FIRM_KPA
            self.note = "tamped the grounds"
        if obj.id in self.soaking and place != self.SOAK_IN[self.soaking[obj.id]["in"]]:   # lifted out of the water (batch 2)
            self.note = self.end_soak(obj.id)
        return self._scale_display()

    def check_press(self, e):
        """The only refusal of a key: a cleaning cycle is running (minimal-actions design Part D 1). A dead panel takes the press and
        does nothing; what a 1 CUP / 2 CUP press does follows from the basket it finds (on_press, _run_kind)."""
        if self.cycle_running():
            return f"a {self.cycle['words']} is running"
        return None

    def _run_kind(self):
        """What a 1 CUP / 2 CUP run produces now: espresso (locked, tamped, unspent grounds), an untamped shot, water through a spent
        puck, a dump behind the blind cleaning disc, or water through the open / empty group head."""
        if not self.locked:
            return "water"
        if self.at.get("cleaning_disc") == "tamp_on_basket":
            return "blind"
        if self.ledger.flag("portafilter", "puck"):
            return "spent"
        if self.ledger.amount("portafilter", "grounds") <= 0 or self.basket() is None:
            return "water"
        if self.basket_kind()[0] == "dual":
            return "espresso"                                             # a dual-wall basket regulates the pressure whatever the grind, dose or tamp (manual p. 18)
        return "espresso" if self.ledger.flag("portafilter", "tamped") else "untamped"

    def on_press_combo(self, labels, hold_s):
        """Two or three panel keys held together (batch 4): the real machine's modes; the note says what happened."""
        combo = tuple(sorted(labels))
        disc = self.at.get("cleaning_disc") == "tamp_on_basket"
        tablet = self.ledger.amount("portafilter", "tablet") >= 1.0 - 1e-9
        if combo == ("1 cup", "2 cup", "power"):
            if self.power:
                return "nothing happens: the cleaning cycle is started with the machine off"
            if hold_s < self.COMBO_CLEAN_HOLD_S - 1e-9:
                return f"held {hold_s:g} s: the cleaning cycle needs the three keys held {self.COMBO_CLEAN_HOLD_S:g} s"
            if not (disc and self.locked and tablet):
                return "no cleaning cycle: the cleaning disc with a tablet must be locked in the group head"
            self.cycle = {"kind": "clean", **self.CYCLES["clean"], "t_s": 0.0, "ml_done": 0.0, "running": True}
            return "the cleaning cycle started"
        if combo == ("2 cup", "power"):
            descaler = self.ledger.amount("water_tank", "descaler") >= self.DESCALER_ML - 1e-9 and self.parts_open.get("water_tank", 0.0) < 0.5
            if not descaler:
                return f"no descale mode: the tank needs {self.DESCALER_ML:g} mL of descaler and must be in"
            self.cycle = {"kind": "descale", **self.CYCLES["descale"], "t_s": 0.0, "ml_done": 0.0, "running": True}
            return "descale mode: the descaling cycle runs (the coffee, steam and hot water components as one cycle here)"
        if combo == ("power", "program"):
            if self.power:
                return "nothing happens: the temperature mode is entered with the machine off"
            self.mode, self.temp_mode_left_s = "temperature", self.TEMP_MODE_S
            return "beep: temperature mode for 5 s — PROGRAM the default, 1 CUP +2 °F, 2 CUP +4 °F, FILTER SIZE −2 °F, POWER −4 °F"
        return "nothing happens for that combination of keys"

    def _cycle_for(self, label, hold_s):
        """The cleaning cycle a hold of `hold_s` on `label` starts now (its hold reached and its state in place), or None; a hold long
        enough for one of the key's cycles that misses its state leaves the reason in last_cycle_miss."""
        disc = self.at.get("cleaning_disc") == "tamp_on_basket"
        tablet = self.ledger.amount("portafilter", "tablet") >= 1.0 - 1e-9
        descaler = self.ledger.amount("water_tank", "descaler") >= self.DESCALER_ML - 1e-9 and self.parts_open.get("water_tank", 0.0) < 0.5
        state = {"backflush": (disc and self.locked and not tablet), "clean": (disc and self.locked and tablet), "descale": descaler}
        for kind, c in self.CYCLES.items():
            if c["key"] == label and hold_s >= c["hold_s"] - 1e-9 and state[kind]:
                return kind
        d = self.ledger.amount("water_tank", "descaler")
        for kind, c in self.CYCLES.items():                               # a hold long enough that misses its state says why — only when part of
            if c["key"] != label or hold_s < c["hold_s"] - 1e-9:        # that state is in place (a plain manual hold gets no cycle note)
                continue
            if kind == "descale" and d > 1e-9:
                self.last_cycle_miss = f"no descaling cycle: the water tank holds {d:g} mL of descaler" + \
                    (f" ({self.DESCALER_ML:g} mL needed)" if d < self.DESCALER_ML - 1e-9 else "") + \
                    (" and is slid out: slide it in first" if self.parts_open.get("water_tank", 0.0) >= 0.5 else "")
            elif kind != "descale" and disc and not self.locked:         # ids, not names: the session humanizes them ("the portafilter")
                self.last_cycle_miss = f"no {c['words']}: lock portafilter in the group head first"
            if self.last_cycle_miss:
                break
        return None

    def _start_run(self, label, hold_s):
        """A 1 CUP / 2 CUP press opens a run: the programmed volume, or — held MANUAL_HOLD_S or longer — the manual run that lasts the hold."""
        manual = hold_s >= self.MANUAL_HOLD_S - 1e-9
        self.shot = {"key": label, "kind": self._run_kind(), "manual": manual, "hold_s": float(hold_s),
                     "target_ml": None if manual else float(self.programmed[label]), "t_s": 0.0, "mL": 0.0, "into": set(), "done": False}
        self.last_shot = None

    def hold_plan(self, hold_s):
        """The chunks of a manual run while its key is held (wait_plan over the hold); [] when the press opened no manual run."""
        if self.shot and not self.shot["done"] and self.shot["manual"] and self.shot["t_s"] <= 1e-9:
            return self.wait_plan(hold_s)
        return []

    def release_key(self, e):
        """The key is released: a manual run ends here (its normal end, not a stop)."""
        if self.shot and not self.shot["done"] and self.shot["manual"]:
            end = self._finish_shot(stopped=False)
            self.note = f"{self.note}; {end}" if self.note else end       # keep the press's own note (why no cycle started)

    def on_press(self, e, hold_s=0.3):
        label = (e.label or "").lower()
        self.note = None
        self.last_cycle_miss = None
        if self.mode == "temperature" and label in self.TEMP_KEYS:         # batch 4: one key within the window sets the water temperature
            self.temp_offset_f = self.TEMP_KEYS[label]
            self.mode, self.temp_mode_left_s = None, 0.0
            self.power, self.heating_left_s = True, self.HEAT_S            # then the machine returns to standby (heating)
            self.note = "beep beep: the water temperature is " + ("the default" if not self.temp_offset_f else f"{self.temp_offset_f:+d} °F from the default")
        elif label == "power":
            self.power = not self.power
            self.heating_left_s = self.HEAT_S if self.power else 0.0      # batch 4: the POWER light flashes while the machine heats
        elif label in self.PANEL_KEYS and not self.power:                 # the panel is dead while the machine is off (Task 7 ruling, Task 8):
            self.note = "the machine is off"                              # no shot, no program mode, no filter toggle — only the press
        elif label == "program" and hold_s >= self.RESET_HOLD_S - 1e-9:   # batch 4: PROGRAM held: the defaults are back
            self.programmed = {"1 cup": 30.0, "2 cup": 60.0}
            self.temp_offset_f, self.mode, self.recording, self.programming = 0, None, None, False
            self.note = "beep beep beep: the default volumes (30 / 60 mL) and the default temperature are back"
        elif label in self.PANEL_KEYS and self.heating_left_s > 1e-9:
            self.note = f"the machine is heating: {self.heating_left_s:.0f} s to go"
        elif label == "program":
            self.mode = "program" if self.mode != "program" else None
            self.recording = None
        elif label == "filter size":
            self.filter = self.FILTERS[(self.FILTERS.index(self.filter) + 1) % len(self.FILTERS)]
        elif label in self.CUP_ML:
            if self.mode == "program" and self.recording and self.recording["key"] == label:
                lo, hi = self.PROGRAM_ML                                  # the second press stores what ran since the first
                ml = self.PROGRAM_MLS * self.recording["t_s"]
                self.programmed[label] = min(max(ml, lo), hi)
                if not lo <= ml <= hi:
                    self.note = f"{label.upper()} stores {self.programmed[label]:g} mL ({ml:g} mL ran; a key holds {lo:g}–{hi:g} mL)"
                self.recording = None
                self.mode = None
                self.programming = False
            elif self.mode == "program":
                self.programming = True
                self.recording = {"key": label, "t_s": 0.0}
            elif self.shot and not self.shot["done"]:                   # any cup key stops the open run (the panel's one stop)
                self.note = self._finish_shot(stopped=True)
            else:
                kind = self._cycle_for(label, hold_s)
                if kind is not None:                                      # the held key starts the cycle the state allows (design Part D 2)
                    self.cycle = {"kind": kind, **self.CYCLES[kind], "t_s": 0.0, "ml_done": 0.0, "running": True}
                    self.note = f"the {self.cycle['words']} started"
                else:
                    self._start_run(label, hold_s)
                    if self.last_cycle_miss:
                        self.note = self.last_cycle_miss
        elif label == "tare":
            self.tare_g = self._mass_on_scale()
            self.note = "the scale reads 0.0 g"
        return self._scale_display()

    # ---- the scale
    def _mass_on_scale(self):
        total = 0.0
        for pid, a in self.at.items():
            if a == "scale_place":
                total += self.masses.get(pid, 0.0) + (self.ledger.amount(pid) if self.ledger.has(pid) else 0.0)
        return total

    def scale_g(self):
        """What the scale reads in grams: the masses on it (props and their contents) less the tare."""
        return self._mass_on_scale() - self.tare_g

    def scale_text(self):
        v = self.scale_g()
        return f"{v:.1f}" if abs(v) >= 0.05 else "0.0"

    def _scale_display(self):
        text = self.scale_text()
        if text != self.last_display.get("scale"):
            self.last_display["scale"] = text
            return {"scale": text}
        return {}

    # ---- continuous fills: level entries {id, v0, v1, capacity, height_m, carries}; the executor adds the times
    _prop_fx = None

    @staticmethod
    def _props_measured():
        """The props' measured JSON (config/props.yaml `props_measured`), as a Path (it may not exist before the assets are built)."""
        import yaml
        from pathlib import Path
        props_cfg = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "props.yaml").read_text())
        return Path(props_cfg["props_measured"])

    @classmethod
    def prop_fx_ids(cls):
        """The effect meshes the props carry (the measured JSON's `fx_objects`): a pour shows its stream only when the prop has one."""
        if cls._prop_fx is None:
            measured = cls._props_measured()
            if not measured.exists():
                raise FileNotFoundError(f"{measured}: the props are not built (no fx_objects to check pour streams against)")
            cls._prop_fx = frozenset(json.loads(measured.read_text())["fx_objects"])
        return cls._prop_fx

    @classmethod
    def fill_heights(cls, dev):
        """fx id → full height (m) of every scalable fill mesh: the props' measured JSON (config/props.yaml) and the device yaml's `fills`."""
        if cls._fill_heights is None:
            measured = cls._props_measured()
            heights = dict(json.loads(measured.read_text()).get("fills", {})) if measured.exists() else {}
            heights.update(dev.get("fills") or {})
            cls._fill_heights = {k: float(v) for k, v in heights.items()}
        return cls._fill_heights

    def _liquid(self, cid):
        """What the fill mesh shows: the container's total minus NOT_FILL (ice cubes are their own meshes, a cleaning tablet on the
        blind disc is none); the jug's steamed milk stands foam_ml higher (the foam cap fx_jug_foam rides on that surface: Task 8)."""
        return self.ledger.amount(cid) - sum(self.ledger.amount(cid, s) for s in self.NOT_FILL) + (self.foam_ml if cid == "jug" else 0.0)

    def level_snapshot(self):
        return {cid: self._liquid(cid) for cid in self.FILL if self.ledger.has(cid)}

    def substance_of(self, cid):
        """The liquid the container's fill shows: its largest content now (NOT_FILL left out), None when empty."""
        c = {k: v for k, v in self.ledger.contents[cid].items() if k not in self.NOT_FILL and v > 1e-9}
        return max(c, key=c.get) if c else None

    def fill_mix(self, cid):
        """What the fill holds, as volume fractions (NOT_FILL left out): {"water": 0.667, "espresso": 0.333} for an americano; {} when
        empty. The bake colours the fill from it (fx.fill_colour), so a latte reads beige and an americano brown, not black or blue
        (coffee_sim_realism Task 1, 2026-12-02)."""
        c = {k: float(v) for k, v in self.ledger.contents[cid].items() if k not in self.NOT_FILL and v > 1e-9}
        tot = sum(c.values())
        return {k: round(v / tot, 3) for k, v in c.items()} if tot > 1e-9 else {}

    def level_entry(self, cid, v0, v1):
        fid = self.FILL[cid]
        heights = self.fill_heights(self.dev)
        if fid not in heights:
            raise KeyError(f"{fid}: no fill height in the props measured JSON or the device yaml (rebuild the assets)")
        return {"id": fid, "v0": round(float(v0), 3), "v1": round(float(v1), 3), "capacity": float(self.ledger.capacity[cid]),
                "height_m": heights[fid], "carries": list(self.CARRIES.get(cid, [])), "substance": self.substance_of(cid), "mix": self.fill_mix(cid)}

    def level_entries(self, before, after=None):
        """Entries for every fill container whose liquid changed between two snapshots (after = now when omitted)."""
        after = after if after is not None else self.level_snapshot()
        return [self.level_entry(cid, before[cid], after[cid]) for cid in self.FILL if cid in before and abs(after[cid] - before[cid]) > 1e-9]

    def levels_initial(self):
        """The fills that start non-empty, as zero-length entries (frame 0 shows them at their start level)."""
        return [self.level_entry(cid, v, v) for cid, v in self.level_snapshot().items() if v > 1e-9]

    # ---- state effects: which fill meshes should be on for a container now
    def state_fx_for(self, cid):
        L = self.ledger
        ids = set()
        if cid in self.CUPS and cid != "glass":                           # the shot's crema (Task 7), the milk film and the rosetta on it (Task 8),
            if L.amount(cid, "milk") <= 1e-9:                             # a thick foam dome when the pour carried ≥ FOAM_THICK_ML of foam in
                self.foam_in.pop(cid, None)                               # (coffee_sim_realism Task 3: a cappuccino, not a latte)
            if L.flag(cid, "crema") and L.amount(cid, "milk") <= 0:
                ids.add(f"fx_{cid}_crema")
            if L.amount(cid, "milk") > 0:
                ids.add(f"fx_{cid}_milk")
                if self.foam_in.get(cid, 0.0) >= self.FOAM_THICK_ML - 1e-9:
                    ids.add(f"fx_{cid}_foam_thick")
                if cid == "glass_cup" and cid in self.rosetta:
                    ids.add("fx_glass_cup_rosetta")                       # the cup and the glass have no decal mesh (props.measured.json)
        elif cid == "glass":
            ids |= {f"fx_glass_icecube{j}" for j in range(1, min(3, self.ice_scoops("glass")) + 1)}
        elif cid == "jug":
            if L.flag("jug", "foamed"):
                ids.add("fx_jug_foam")
        elif cid == "portafilter":
            if L.flag("portafilter", "puck"):
                ids.add("fx_portafilter_puck")
            elif L.amount("portafilter", "grounds") > 0:
                ids.add("fx_portafilter_grounds")
        elif cid == "dosing_cup":
            if L.amount("dosing_cup", "grounds") > 0:
                ids.add("fx_dosing_cup_grounds")
        elif cid == "knock_box":
            if L.amount("knock_box", "puck") > 0:
                ids.add("fx_knock_box_puck")
        elif cid == "ice_bucket":
            if L.amount("ice_bucket", "ice") > 0:
                ids.add("fx_ice_bucket_fill_1")
        elif cid == "device":                                             # the panel's lights (plan 2 Task 5; POWER / FILTER: plan 3 Task 1),
            if self.power:                                                # lit only while the machine is on (POWER off darkens them all)
                ids.add("fx_led_power_on")
                if self.filter == "double":
                    ids.add("fx_led_filter_on")
                if self.clean_light:
                    ids.add("fx_led_clean_on")
                if self.descale_light:
                    ids.add("fx_led_descale_on")
                if self.steam_position() != "off" and self.steam_heat_left_s <= 1e-9:
                    ids.add("fx_led_steam_on")                            # batch 4: the STEAM / HOT WATER light, solid once ready
        elif cid == "drip_tray":                                          # batch 4: the Empty Me! float
            if self.tray_ml() >= self.EMPTY_ME_ML - 1e-9:
                ids.add("fx_tray_full")
        elif cid == "steam_wand":
            if self.wand_dirty:
                ids.add("fx_wand_milk")
            if self.wand_tip_on:
                ids.add("fx_wand_tip")                                    # batch 5
        elif cid == "burr":                                               # Task 9: the dust ring on the upper burr until the grinder is cleaned
            if not self.grinder_clean:
                ids.add("fx_burr_grounds")
        return ids

    def state_fx_delta(self, cids):
        """Ids to show (and "-id" to hide) so the meshes match the ledger for these containers; remembers what is shown."""
        out = []
        for cid in cids:
            want = self.state_fx_for(cid)
            have = self.shown.get(cid, set())
            out += sorted(f"-{x}" for x in have - want) + sorted(want - have)
            self.shown[cid] = want
        return out

    def press_state_fx(self):
        """The panel lights a key press changed (POWER, FILTER SIZE): shown / hidden at the press step (families._press_entity)."""
        return self.state_fx_delta(["device"])

    def initial_state_fx(self):
        """The fills of rows that start non-empty, and the lights / wand film a start state set (plan 2 Task 5)."""
        return [x for cid in (*self.LEDGER_SPEC, *self.STATE_FX_OWNERS) for x in self.state_fx_delta([cid]) if not x.startswith("-")]

    # ---- pouring
    def on_pour(self, src, dst, substance, amount):
        jug_milk = self.ledger.amount("jug", "milk")
        if self.emptying:                                                 # empty / rinse (Task 9): the pour takes everything the source holds,
            moved = self._drain(src, self.emptying)                       # into the sink or (the sink out of reach) the drip tray
        else:
            moved = self.ledger.transfer(src, dst, substance, amount)
        if src == "jug" and substance == "milk" and jug_milk > 0:
            frac_left = self.ledger.amount("jug", "milk") / jug_milk
            if dst in self.CUPS:
                self.foam_in[dst] = self.foam_in.get(dst, 0.0) + self.foam_ml * (1.0 - frac_left)   # the pour takes its share of the foam
            self._jug_poured(frac_left)
        for cid in self.CUPS:
            if (dst == cid and substance == "milk") or self.ledger.amount(cid, "espresso") <= 0:
                self.ledger.set_flag(cid, "crema", False)                 # milk on the shot, or the espresso poured out, takes the crema with it
        if self.ledger.amount(src) <= 1e-9:                               # emptied: a vessel that took its rinse water is clean now
            if src in self.rinse_pending:
                self.clean[src] = True
            self.rinse_pending.discard(src)
            self.hot_in.pop(src, None)
        return moved, self._scale_display(), self.state_fx_delta([src, dst])

    def _shot_destination(self):
        """The container under the group head now (the drip tray when nothing, or something that holds nothing, stands there)."""
        under = self._prop_at("cup_place")
        return under if under is not None and self.ledger.has(under) else "drip_tray"

    # ---- waiting: the machine runs in chunks
    def wait_plan(self, duration_s):
        chunks, left = [], float(duration_s)
        notes_grind = notes_hot = over_total = 0.0
        shot_note = steam_note = cycle_note = None
        while left > 1e-9:
            dt = min(self.CHUNK_S, left)
            if self.shot and not self.shot["done"] and self.shot["target_ml"] is not None:   # end the chunk exactly when the run completes
                sh = self.shot
                t_fin = max(sh["t_s"], self._run_preinfusion()) + (sh["target_ml"] - sh["mL"]) / self._run_rate()
                dt = min(dt, max(0.05, t_fin - sh["t_s"]))
            if self.grinding and self.grinding["left_g"] > 0:              # and when the dose is ground
                dt = min(dt, max(0.05, self.grinding["left_g"] / self.GRIND_RATE_G_S))
            if self.cycle_running():                                       # and when a cleaning cycle ends
                dt = min(dt, max(0.05, self.cycle["s"] - self.cycle["t_s"]))
            left -= dt
            effects, look, touched = [], None, []
            if self.heating_left_s > 1e-9:                                # batch 4: the machine heats after POWER on
                self.heating_left_s = max(0.0, self.heating_left_s - dt)
                touched.append("device")
            lv0 = self.level_snapshot()                                   # fills before this chunk → level entries after it
            if self.grinding:
                g = self.grinding
                beans = self.ledger.amount("hopper", "beans")
                got = min(self.GRIND_RATE_G_S * dt, g["left_g"], beans + self.burr_well_g, self.ledger.room(g["target"]))
                if got > 0:
                    fresh = min(got, beans)                               # beans first, then the burr well's leftovers (batch 6)
                    if fresh > 0:
                        self.ledger.transfer("hopper", g["target"], "beans", fresh)
                        self.ledger.remove(g["target"], "beans", fresh)
                        self.ledger.add(g["target"], "grounds", fresh)
                        g["fresh_g"] = g.get("fresh_g", 0.0) + fresh
                    if got - fresh > 1e-9:
                        self.ledger.add(g["target"], "grounds", got - fresh)
                        self.burr_well_g = max(0.0, self.burr_well_g - (got - fresh))
                    g["left_g"] -= got
                    g["done_g"] += got
                    notes_grind += got
                    touched += ["hopper", g["target"]]
                effects.append("fx_grind")
                look = "cradle_rest"
                if g["left_g"] <= 1e-9 or self.ledger.amount("hopper", "beans") + self.burr_well_g <= 1e-9 or self.ledger.room(g["target"]) <= 0:
                    if g.get("fresh_g", 0.0) > 0:
                        self.burr_well_g = self.BURR_WELL_G                # fresh grounds leave a few grams in the well
                    self.grinding = None
            subject = None
            if self.shot and not self.shot["done"]:
                sh = self.shot
                kind = sh["kind"]
                t0 = sh["t_s"]
                sh["t_s"] += dt
                run_dt = max(0.0, sh["t_s"] - max(t0, self._run_preinfusion()))
                if run_dt > 0:
                    ml = self._run_rate() * run_dt
                    if sh["target_ml"] is not None:
                        ml = min(ml, sh["target_ml"] - sh["mL"])
                    ml = min(ml, self.ledger.amount(self.WATER_ROW, "water"))
                    if ml > 0:
                        if kind == "blind":                               # pumped against the blind disc: nothing comes out until the run ends
                            sh["mL"] += ml
                        else:
                            substance = "espresso" if kind in ("espresso", "untamped") else "water"
                            dest = self._shot_destination()               # re-resolved every chunk: the cup may have been taken away
                            got = self.ledger.add(dest, substance, ml)
                            if got < ml - 1e-9 and dest != "drip_tray":   # a full cup overflows into the drip tray
                                got += self.ledger.add("drip_tray", substance, ml - got)
                            self.ledger.remove(self.WATER_ROW, "water", ml)   # pumped: what neither vessel took ran over the tray's rim
                            self.overflow_ml += ml - got
                            sh["mL"] += got
                            sh["into"].add(dest)
                            touched += [dest, self.WATER_ROW]
                            if dest == "drip_tray":
                                subject = "tray_lip"                      # the camera frames the water landing in the tray, not the gaze
                effects += (["fx_brew"] if kind in ("espresso", "untamped", "spent", "water") else []) + ["gauge_needle", "display"]
                look = "cup_place"
                if (sh["target_ml"] is not None and sh["mL"] >= sh["target_ml"] - 1e-6) or self.ledger.amount(self.WATER_ROW, "water") <= 1e-9:
                    shot_note = self._finish_shot(stopped=False)          # done, or the tank ran dry (the verdict says how far it got)
                    touched += sorted(sh["into"]) + ["portafilter", "drip_tray"]
                else:
                    shot_note = f"{'shot' if kind in ('espresso', 'untamped') else 'water'} running: {sh['mL']:.0f} mL so far"
            if self.cycle_running():                                       # Task 9: a cleaning cycle flushes tank water into the drip tray
                cy = self.cycle
                got = self._tank_to_tray(cy["ml"] * dt / cy["s"])
                cy["t_s"] += dt
                cy["ml_done"] += got
                touched += ["drip_tray", self.WATER_ROW]
                effects += cy["effects"]
                look, subject = "cup_place", cy["subject"]
                if cy["t_s"] >= cy["s"] - 1e-9:
                    cycle_note = self._end_cycle()                         # the lights / the tablet / the counters change on this chunk
                    touched += ["device", "portafilter"]
            pos = self.steam_position()
            if pos == "hot water":
                dest = self._prop_at("hot_water_place")
                dest = dest if dest is not None and self.ledger.has(dest) else "drip_tray"
                ml = min(self.HOT_WATER_MLS * dt, self.ledger.amount(self.WATER_ROW, "water"))
                if ml > 0:
                    if dest in self.DRAINS:                               # Task 9: the water runs through the basket into the drip tray
                        got = self.ledger.add("drip_tray", "water", ml)
                        self._wash_out(dest)
                        touched.append("drip_tray")
                    else:
                        got = self.ledger.add(dest, "hot_water" if dest != "drip_tray" else "water", ml)
                        if got < ml - 1e-9 and dest != "drip_tray":           # what the vessel cannot hold runs over into the drip tray
                            got += self.ledger.add("drip_tray", "water", ml - got)
                            touched.append("drip_tray")
                    self.ledger.remove(self.WATER_ROW, "water", ml)         # pumped: what the tray could not take ran over its rim
                    self.overflow_ml += ml - got
                    over_total += ml - got
                    notes_hot += ml
                    touched += [dest, self.WATER_ROW]
                    if dest != "drip_tray":
                        self.hot_in[dest] = self.hot_in.get(dest, 0.0) + got
                        if dest in self.CUPS and self.hot_in[dest] >= self.HOT_WARM_ML - 1e-9:
                            self.warm.add(dest)                           # preheated
                        if self.hot_in[dest] >= self.HOT_RINSE_ML - 1e-9:
                            if dest in self.DRAINS:                       # the basket drains: rinsed as soon as enough ran through it (no puck)
                                if not self.ledger.flag(dest, "puck"):
                                    self.clean[dest] = True
                            elif dest in self.CLEANABLE:
                                self.rinse_pending.add(dest)              # clean once what it holds is poured out
                effects += ["fx_hot_water", "display"]
                look = "hot_water_place"
                self._hot_dest = dest
            elif pos == "steam":
                self.steam_heat_left_s = max(0.0, self.steam_heat_left_s - dt)   # batch 4: the STEAM light flashes briefly, then stays on (the
                touched.append("device")                                           # flow itself is not delayed: a mechanism difference, noted on the page)
                self.steam_s_total += dt
                jug_under = self.at.get("jug") == "jug_place"
                if jug_under and self.ledger.amount("jug", "milk") >= self.STEAM_MIN_MILK_ML:
                    if self.steam_s <= 1e-9:
                        self.swirled = self.tapped = False                # new foam is neither swirled nor tapped
                    self.steam_s += dt
                    self.steamed_since_on = True
                    self.wand_inside_clean, self.wand_purge_s = False, 0.0   # milk is drawn into the wand: a purge cleans it
                    self.milk_temp_c = min(self.MILK_MAX_C, self.milk_temp_c + self.STEAM_C_PER_S * dt)   # Task 8: the milk warms (≤ 100 °C) and foams (its fill rises by the foam)
                    self.foam_ml = max(self.foam_ml, self.foam_for(self.steam_s))
                    if self.foam_ml > 0 and not self.ledger.flag("jug", "foamed"):
                        self.ledger.set_flag("jug", "foamed", True)
                        touched.append("jug")
                    steam_note = "the milk in jug is foamed" if self.ledger.flag("jug", "foamed") else f"steaming the milk: {self.steam_s:.0f} s"
                    subject = "jug_place"
                else:                                                      # nothing to foam under the wand: condensate blows into the tray (the wand purges)
                    got = self.ledger.add("drip_tray", "water", self.WAND_PURGE_MLS * dt)
                    self.wand_purge_s += dt
                    if self.wand_purge_s >= self.WAND_CLEAN_S - 1e-9:
                        self.wand_inside_clean = True
                    touched.append("drip_tray")
                    why = "no milk in jug under the wand" if not jug_under or self.ledger.amount("jug", "milk") <= 0 \
                        else f"only {self.ledger.amount('jug', 'milk'):.0f} mL of milk in jug (at least {self.STEAM_MIN_MILK_ML:g} mL to foam)"
                    steam_note = f"steam with {why}: {self.WAND_PURGE_MLS * self.wand_purge_s:g} mL of condensate into the drip tray" + \
                        ("; the wand is purged" if self.wand_inside_clean else "")
                    subject = "wand_grip"
                effects += ["fx_steam", "display"]
                look = "wand_grip" if subject == "wand_grip" else "jug_place"
            if self.recording:
                self.recording["t_s"] += dt                               # program mode counts per chunk (wait until the key has run <qty> reads it)
            if self.programming:
                effects += ["display", "gauge_needle"]
                look = look or self.LOOK_PROGRAM
            elif self.power and not effects:
                effects.append("display")
                look = self.LOOK_IDLE
            seen, uniq = set(), []
            for e in effects:
                if e not in seen:
                    uniq.append(e); seen.add(e)
            chunks.append({"duration_s": dt, "effects": uniq, "display": self._scale_display(), "look": look,
                           "state_fx": self.state_fx_delta(list(dict.fromkeys(touched))), "note": None,
                           "level": self.level_entries(lv0), **({"subject": subject} if subject else {})})
        notes = []
        if notes_grind > 0:
            tgt = self.grinding["target"] if self.grinding else next((c for c in ("portafilter", "dosing_cup") if self.at.get(c) == "cradle_rest"), "the basket")
            notes.append(f"ground {notes_grind:.0f} g into {self.CONTAINER_WORDS.get(tgt, tgt)}")
        if shot_note:
            notes.append(shot_note)
        if notes_hot > 0:
            notes.append(f"hot water: {notes_hot:.0f} mL into {self.CONTAINER_WORDS.get(self._hot_dest, self._hot_dest)}"
                         + (f" ({over_total:.0f} mL overflowed the full drip_tray)" if over_total > 0 else ""))
        if steam_note:
            notes.append(steam_note)
        if cycle_note:
            notes.append(cycle_note)
        if chunks:
            chunks[-1]["note"] = "; ".join(notes) if notes else None
        return chunks

    def _run_rate(self):
        """mL/s of the open run: the grind size's flow for espresso, the coarsest grind's flow for an untamped shot, PURGE_MLS for water."""
        kind = self.shot["kind"]
        if kind == "espresso":
            return self.flow_mls(self.IDEAL_GRIND if self.basket_kind()[0] == "dual" else self.grind_size())
        if kind == "untamped":
            return self.flow_mls(self.GRIND_SIZE_RANGE[1])
        return self.PURGE_MLS

    def _run_preinfusion(self):
        return self.PREINFUSION_S if self.shot["kind"] in ("espresso", "untamped") else 0.0

    def _finish_shot(self, stopped):
        """The open run ends (its volume reached, the tank dry, its key pressed again, the portafilter unlocked, a manual hold released):
        an espresso leaves crema and a spent puck and is judged; an untamped shot a puck and no crema; water through a spent puck or the
        open group head is just water (the open / empty group head is clean after GROUP_CLEAN_S); a blind run dumps what it pumped into
        the drip tray. Returns the note."""
        sh = self.shot
        sh["done"] = True
        t, kind = sh["t_s"], sh["kind"]
        how = "was stopped at" if stopped else "ran"
        if kind in ("espresso", "untamped"):
            verdict = self.verdict(sh["key"], t) if kind == "espresso" else "under-extracted: the grounds were not tamped"
            if kind == "espresso":
                for cid in sh["into"] & set(self.CUPS):                   # the shot's crema on whichever vessel caught it
                    self.ledger.set_flag(cid, "crema", True)
            self.ledger.set_flag("portafilter", "puck", True)
            self.clean["portafilter"] = False                             # a spent puck soils the basket (rinsing cleans it)
            self.shots_done += 1
            self.last_shot = f"the shot {how} {sh['mL']:.0f} mL in {t:.1f} s: {verdict}"
        elif kind == "blind":
            got = self._tank_to_tray(sh["mL"])
            verdict = "pumped against the cleaning disc: dumped into the drip tray"
            self.last_shot = f"the pump {how} {got:.0f} mL in {t:.1f} s against the cleaning disc: dumped into the drip tray"
        else:
            where = ", ".join(self.container_words(c) for c in sorted(sh["into"])) or "nothing"
            if kind == "water" and t >= self.GROUP_CLEAN_S - 1e-9:
                self.group_dirty = False
            verdict = "water through the spent puck" if kind == "spent" else "water through the open group head"
            self.last_shot = f"water {how} {sh['mL']:.0f} mL in {t:.1f} s into {where}: {verdict}"
        self.last_shot_rec = {"key": sh["key"], "target_ml": None if sh["target_ml"] is None else float(sh["target_ml"]), "ml": round(float(sh["mL"]), 2),
                              "stopped": bool(stopped), "elapsed_s": round(float(t), 2), "verdict": verdict, "kind": kind}
        return self.last_shot

    def tick(self, dt):
        self.programming = False                                          # the recording's clock runs in wait_plan's chunks
        self.clock_s += float(dt)
        self._window(dt)

    def advance(self, dt):
        """Time a move, press, turn or pour takes (Session.step): the clock, the heating after POWER on, the steam light's flash and the
        temperature mode's window run on; what flows (shots, steam, the grinder) accrues only in waits, as before."""
        self.clock_s += float(dt)
        if self.heating_left_s > 1e-9:
            self.heating_left_s = max(0.0, self.heating_left_s - float(dt))
        if self.steam_heat_left_s > 1e-9:
            self.steam_heat_left_s = max(0.0, self.steam_heat_left_s - float(dt))
        # the temperature mode's 5 s window closes only in waits: our hands take longer than 5 s to reach the next key (a mechanism difference)

    def _window(self, dt):
        if self.mode == "temperature":                                    # batch 4: the 5 s window of the temperature mode
            self.temp_mode_left_s -= float(dt)
            if self.temp_mode_left_s <= 1e-9:
                self.mode, self.temp_mode_left_s = None, 0.0

    # ---- coffee_manual_coverage batch 2: washing, soaking, time skips
    def check_wash(self, pid):
        """A reason `pid` cannot be washed now: not a washable thing; a part not slid out or not emptied; a vessel still holding something."""
        if pid in self.WASH_PARTS:
            if self.parts_open.get(pid, 0.0) < 0.5:
                return f"slide {pid} out first"
            if self.ledger.amount(pid) > 1e-9:
                return f"empty {pid} first ({self.ledger.words(pid)})"
            return None
        if pid not in self.WASH_PROPS:
            return f"{pid} is not something to wash"
        if pid in self.BASKETS and self.basket() == pid:
            return f"take {pid} out of portafilter first"
        if pid == "portafilter" and self.locked:
            return "portafilter is locked in the group head: remove it first"
        if self.ledger.has(pid) and pid != "portafilter" and self.ledger.amount(pid) > 1e-9:
            return f"empty {pid} first ({self.ledger.words(pid)})"
        return None

    def on_wash(self, pid):
        """Scrubbed with the brush: a ledger row is drained into the sink and clean (the portafilter's loose grounds or spent puck go too,
        its tamp / distribution / trim with them), a prop is `washed`, a part is wiped; the state effects to switch."""
        touched = []
        if self.ledger.has(pid):
            self._drain(pid, "sink")
            touched += [pid, "sink"]
            if pid == "portafilter":
                for flag in ("puck", "tamped"):
                    self.ledger.set_flag("portafilter", flag, False)
                self.tamped_kpa, self.distributed, self.trimmed = 0.0, False, False
            if pid in self.CLEANABLE:
                self.clean[pid] = True
            self.rinse_pending.discard(pid); self.hot_in.pop(pid, None)
        if pid in self.WASH_PARTS:
            self.wiped.add(pid)
        else:
            self.washed.add(pid)
        return self.state_fx_delta([c for c in touched if self.ledger.has(c)]) if touched else []

    def soak_place(self, vessel):
        return self.SOAK_IN.get(vessel)

    def check_soak(self, pid, vessel):
        if pid not in self.SOAKABLE:
            return f"{pid} is not something to soak (a basket, the cleaning disc or a filter cartridge)"
        if vessel not in self.SOAK_IN:
            return f"soak it in the cup, the glass, the glass cup or the sink, not {vessel}"
        if pid in self.BASKETS and self.basket() == pid:
            return f"take {pid} out of portafilter first"
        water = self.water_ml(vessel) if vessel in self.CUPS else self.ledger.amount("sink", "water") + self.ledger.amount("sink", "hot_water")
        if water < self.SOAK_WATER_ML[vessel] - 1e-9:
            return f"{vessel} holds {water:g} mL of water: pour at least {self.SOAK_WATER_ML[vessel]:g} mL in first"
        return None

    def on_soak(self, pid, vessel, need_s=None):
        need = float(need_s) if need_s else self.SOAK_NEED_S.get(pid, self.SOAK_DEFAULT_S)
        self.soaking[pid] = {"in": vessel, "t0": self.clock_s, "need_s": need}
        return need

    def soaked_s(self, pid):
        return self.clock_s - self.soaking[pid]["t0"] if pid in self.soaking else 0.0

    def end_soak(self, pid):
        """The prop lifted out of the water: clean when it soaked long enough; the note either way."""
        so = self.soaking.pop(pid, None)
        if not so:
            return None
        t = self.clock_s - so["t0"]
        if t >= so["need_s"] - 1e-9:
            self.washed.add(pid)
            return f"{pid} soaked {t / 60:g} min in {so['in']}: clean"
        return f"{pid} soaked only {t / 60:g} min of the {so['need_s'] / 60:g} asked: not clean yet"

    def check_date_dial(self):
        """The date ring is turned on the holder in the slid-out tank."""
        if "filter_holder" in self.at:
            return "put filter_holder back in the tank first"
        if self.parts_open.get("water_tank", 0.0) < 0.5:
            return "slide water_tank out first"
        return None

    def on_date_dial(self, months):
        self.filter_date_months = int(months)

    # ---- batch 5: the wand tip and the cleaning tool
    def check_tip(self, verb):
        if self.steam_position() != "off":
            return "turn the steam dial off first"
        if verb == "unscrew" and not self.wand_tip_on:
            return "the steam wand's tip is already off"
        if verb == "screw" and self.wand_tip_on:
            return "the steam wand's tip is already on"
        return None

    def on_tip(self, on):
        self.wand_tip_on = bool(on)
        return self.state_fx_delta(["steam_wand"])

    def on_tip_cleared(self):
        self.wand_blocked = False

    def check_skip(self):
        """A time skip needs the machine idle: nothing grinding, running, steaming or cycling."""
        if self.grinding:
            return "the grinder is running: a time skip needs the machine idle"
        if self.shot and not self.shot["done"]:
            return "a shot is running: a time skip needs the machine idle"
        if self.steam_position() != "off":
            return "the steam dial is not off: a time skip needs the machine idle"
        if self.cycle_running():
            return f"a {self.cycle['words']} is running: a time skip needs the machine idle"
        if self.programming:
            return "a key is being programmed: a time skip needs the machine idle"
        return None

    def skip_time(self, s):
        self.clock_s += float(s)
        self.skipped_s += float(s)
        self.heating_left_s = self.steam_heat_left_s = 0.0                 # batch 4: the machine is long ready after a skip
        if self.mode == "temperature":
            self.mode, self.temp_mode_left_s = None, 0.0

    # ---- the coffee families (coffee family set plan Task 6): preconditions and plans; the expander (coffee_families) sequences
    # the motion. check_* return the reason to refuse now (None = go); a value no setting can take raises ValueError.
    def check_grind(self, target, g):
        """A reason to refuse grinding `g` grams into `target` (portafilter or dosing_cup, seated in the cradle) now; an amount the
        basket cannot hold raises ValueError."""
        if target not in ("portafilter", "dosing_cup"):
            return f"only portafilter or dosing_cup go into the grinder cradle, not {target}"
        cap = self.ledger.capacity[target]
        if not 0 < g <= cap + 1e-9:
            raise ValueError(f"{target} holds at most {cap:g} g of grounds, not {g:g} g")
        reason = self._cradle_reason()
        if reason:
            return reason
        beans = self.ledger.amount("hopper", "beans")
        if beans + self.burr_well_g < g - 1e-9 and not (beans <= 1e-9 and self.burr_well_g > 1e-9):   # an empty hopper: the grinder runs the throat's leftovers out
            return f"hopper holds only {beans:g} g of beans" + (f" (and {self.burr_well_g:g} g sit in the throat)" if self.burr_well_g > 0 else "") + f", {g:g} g asked"
        if target == "portafilter" and self.basket() is None:
            return "portafilter has no filter basket: fit one first"
        if target == "portafilter" and self.ledger.flag("portafilter", "puck"):
            return "a spent puck is in portafilter: knock it out first"
        if target == "portafilter" and self.locked:
            return "portafilter is locked in the group head: remove it first"
        if self.ledger.amount(target) > 0:
            return f"{target} already holds {self.ledger.words(target)}: empty it first"
        return None

    def arm_dose(self, target):
        """The push of the basket in the cradle against the switch (fam_grind): the grinder doses the dial's amount into `target` by
        itself, accruing in the following waits (wait_plan)."""
        avail = self.ledger.amount("hopper", "beans") + self.burr_well_g
        self.grinding = {"target": target, "left_g": min(self.dose_g(), avail) if self.ledger.amount("hopper", "beans") <= 1e-9 else self.dose_g(), "done_g": 0.0, "fresh_g": 0.0}

    def check_knock(self):
        """A reason the puck cannot be knocked out now: the portafilter not on the knock box bar, no spent puck, the box away from home."""
        if self.at.get("portafilter") != "knock_rest":
            return "set portafilter on the knock box first"
        if not self.ledger.flag("portafilter", "puck"):
            return "there is no spent puck in portafilter"
        if "knock_box" in self.at:
            return "put knock_box back in its place first"
        return None

    def on_knock(self):
        """The portafilter tapped on the bar: the puck (and loose grounds) drop into the knock box; the state effects to switch."""
        self.ledger.remove("portafilter", "grounds", self.ledger.amount("portafilter", "grounds"))
        self.ledger.set_flag("portafilter", "puck", False)
        self.ledger.set_flag("portafilter", "tamped", False)
        self.tamped_kpa = 0.0
        self.distributed = False
        self.trimmed = False
        self.ledger.add("knock_box", "puck", 1.0)
        return self.state_fx_delta(["portafilter", "knock_box"])

    def check_brush(self):
        """A reason the grinder throat cannot be brushed now: the hopper on the grinder, the upper burr in."""
        if self.hopper_on():
            return "take hopper off the grinder first"
        if self.burr_on():
            return "lift burr out first"
        return None

    def on_emptied(self, cid):
        """A container poured out into the sink (fam_pour): the hot-water bookkeeping is closed (on_pour already marked it clean)."""
        self.rinse_pending.discard(cid)
        self.hot_in.pop(cid, None)

    def grind_plan(self, g, target):
        """The grind of `g` grams into `target`, already seated in the cradle (on_move started the grinder at the dial dose): the
        grinder's dose becomes `g` and the wait of g / GRIND_RATE_G_S seconds is returned as wait_plan chunks (the existing grinding,
        with the level entries of the hopper and the portafilter's grounds)."""
        if not (self.grinding and self.grinding["target"] == target):
            raise RuntimeError(f"grind_plan: {target} is not grinding in the cradle")
        self.grinding["left_g"] = float(g)
        return self.wait_plan(g / self.GRIND_RATE_G_S)

    # ---- coffee family set plan Task 7: portafilter and brewing (design rows 10–18)
    def _basket_reason(self, verb):
        """Why the grounds in the basket cannot be distributed / tamped now, or None. The tools work over the scene anchor
        tamp_on_basket, which sits on the portafilter's home and does not follow a moved portafilter."""
        if "portafilter" in self.at:
            return "put portafilter back in its place first"
        if self.basket() is None:
            return "portafilter has no filter basket: fit one first"
        if self.ledger.flag("portafilter", "puck"):
            return "a spent puck is in portafilter: knock it out first"
        if self.ledger.amount("portafilter", "grounds") <= 0:
            return f"portafilter is empty: nothing to {verb}"
        if self.ledger.flag("portafilter", "tamped"):
            return "the grounds are already tamped"
        return None

    def check_distribute(self):
        return self._basket_reason("distribute")

    def on_distribute(self):
        self.distributed = True

    @classmethod
    def tamp_pressure(cls, text):
        """The tamp pressure word ("lightly", "firmly", "with <N> kg") → kPa (5, 15, N; the design table equates N kg with N)."""
        t = " ".join(str(text).lower().split())
        if t in cls.TAMP_WORDS:
            return cls.TAMP_WORDS[t]
        w = t.split()
        if len(w) == 3 and w[0] == "with" and w[2] == "kg":
            kpa = float(w[1])
            if kpa <= 0:
                raise ValueError(f"tamp with more than 0 kg, not {w[1]} kg")
            return kpa
        raise ValueError(f"{text!r}: tamp lightly, firmly or with <N> kg")

    def check_tamp(self):
        if self.funnel_on():
            return "take dosing_funnel off portafilter first"
        return self._basket_reason("tamp")

    # ---- coffee_manual_coverage batch 1: the Razor
    def check_trim(self):
        """A reason the dose cannot be trimmed now: the portafilter away, no basket, no grounds, a spent puck, not tamped, the funnel on, or
        nothing over the basket's dose."""
        if "portafilter" in self.at:
            return "put portafilter back in its place first"
        if self.basket() is None:
            return "portafilter has no filter basket"
        if self.funnel_on():
            return "take dosing_funnel off portafilter first"
        g = self.ledger.amount("portafilter", "grounds")
        if g <= 0:
            return "portafilter is empty: nothing to trim"
        if self.ledger.flag("portafilter", "puck"):
            return "a spent puck is in portafilter: knock it out first"
        if not self.ledger.flag("portafilter", "tamped"):
            return "tamp the grounds first: the Razor trims a tamped puck"
        if g <= self.nominal_g() + 1e-9:
            return f"nothing to trim: {g:g} g is within the {self.nominal_g():g} g a {self.basket_words()} takes"
        return None

    def on_trim(self):
        """The Razor cut the puck to the basket's dose: the excess leaves the ledger (scraped into the knock box, not counted there);
        (excess g, the grounds column's level entry)."""
        lv0 = self.level_snapshot()
        excess = self.ledger.amount("portafilter", "grounds") - self.nominal_g()
        self.ledger.remove("portafilter", "grounds", excess)
        self.trimmed = True
        return excess, self.level_entries(lv0)

    def on_tamp(self, kpa):
        """Tamp the grounds at `kpa`: the ledger flag and tamped_kpa, and the puck-height level entry. The full 22 g column (22 mm)
        presses to 22 − 4·kpa/15 mm (18 mm at TAMP_FIRM_KPA), never under PUCK_MIN_MM (5 kPa 20.7, 15 → 18.0, 20 → 16.7, 25 → 15.3 mm);
        a partial column by the same ratio."""
        g = self.ledger.amount("portafilter", "grounds")
        puck = max(self.PUCK_MIN_MM, self.HEAP_MM - (self.HEAP_MM - self.PUCK_MM) * kpa / self.TAMP_FIRM_KPA)
        ratio = puck / self.HEAP_MM
        self.ledger.set_flag("portafilter", "tamped", True)
        self.tamped_kpa = float(kpa)
        return [self.level_entry("portafilter", g, g * ratio)]

    # ---- coffee family set plan Task 8: milk and water (design rows 20–28)
    def _steam_dial_reason(self):
        """Why the steam dial cannot be used for a family's own run now (power, a dial left on), or None."""
        if not self.power:
            return "switch the machine on first"
        if self.steam_position() != "off":
            return "turn the steam dial off first"
        return None

    def foam_for(self, s):
        """The foam `s` seconds of steam make: none before STEAM_FOAM_S, then 10 mL per second up to 120 mL, never past the jug's room."""
        if s < self.STEAM_FOAM_S - 1e-9:
            return 0.0
        return min(self.FOAM_MLS * s, self.FOAM_MAX_ML, self.ledger.room("jug"))

    def _jug_poured(self, frac_left):
        """Milk poured out of the jug takes its share of the foam; an emptied jug holds no milk state any more."""
        self.foam_ml *= frac_left
        if self.ledger.amount("jug", "milk") <= 1e-9:
            self.foam_ml, self.steam_s, self.milk_temp_c = 0.0, 0.0, self.MILK_START_C
            self.swirled = self.tapped = False
            self.ledger.set_flag("jug", "foamed", False)

    def check_wipe(self, target):
        if target == "steam_wand" and self.steam_position() == "steam":
            return "the wand is still steaming: turn the steam dial off first"
        if target == "machine" and self._prop_at("deck_place"):
            return f"move {self._prop_at('deck_place')} off the top deck first"
        if target == "portafilter":                                       # batch 6: the rim and the basket, at home with nothing on it
            if "portafilter" in self.at:
                return "put portafilter back in its place first"
            for pid in ("tamper", "cleaning_disc", "dosing_funnel", "razor"):
                if self.at.get(pid) in ("tamp_on_basket", self.FUNNEL_SEAT):
                    return f"take {pid} off portafilter first"
        if target == "group_head" and self.locked:
            return "remove portafilter from the group head first"
        return None

    def on_wipe(self, target):
        """The cloth wiped `target`: the wand loses its milk film (the state effects to switch, ["-fx_wand_milk"] when it showed), a
        surface is marked wiped."""
        if target == "steam_wand":
            self.wand_dirty = False
            return self.state_fx_delta(["steam_wand"])
        if target not in self.WIPED:
            raise ValueError(f"no wipe target {target!r} ({', '.join(('steam_wand',) + self.WIPED)})")
        self.wiped.add(target)
        if target == "group_head":
            self.group_dirty = False                                      # batch 6: the shower screen wiped
        return []

    def check_handle_jug(self):
        return "the jug is empty" if self.ledger.amount("jug") <= 1e-9 else None

    def on_swirl(self):
        self.swirled = True

    def on_tap(self):
        self.tapped = True

    def latte_art_cup(self):
        """The vessel "pour the milk for latte art" means: the one drinking vessel holding a shot with crema (a reason otherwise)."""
        cups = [c for c in self.CUPS if self.ledger.amount(c, "espresso") > 0 and self.ledger.flag(c, "crema")]
        if len(cups) != 1:
            return None, ("no shot with crema to pour the milk on" if not cups else f"{' and '.join(cups)} both hold a shot: say which")
        return cups[0], None

    def plan_rosetta(self, cid):
        """A rosetta is poured when the jug's milk is foamed (≥ ROSETTA_FOAM_ML of foam) onto a shot with crema; recorded before the
        pour so the pour step's state effects show the decal (the glass cup's mesh; the cup and the glass have none)."""
        if self.foam_ml >= self.ROSETTA_FOAM_ML - 1e-9 and self.ledger.amount(cid, "espresso") > 0 and self.ledger.flag(cid, "crema"):
            self.rosetta.add(cid)
            return True
        return False

    def on_filter_replaced(self):
        if self.cartridge() != "new":
            raise RuntimeError("replace_filter left no new cartridge on the seat")
        self.filter_age = 0

    # ---- coffee family set plan Task 9: cleaning (design rows 29–35)
    def _drain(self, src, dst):
        """Move everything `src` holds into `dst` (empty / rinse: the sink holds unboundedly); the total moved. An emptied jug loses its
        milk state (foam, temperature, the foamed flag), an emptied vessel its rosetta."""
        moved = sum(self.ledger.transfer(src, dst, s, v) for s, v in list(self.ledger.contents[src].items()))
        if src == "jug":
            self._jug_poured(0.0)
        self.rosetta.discard(src)
        return moved

    def _wash_out(self, cid):
        """Hot water over a draining basket washes its loose grounds out into the drip tray — as much as the tray has room for; a pressed
        puck does not rinse out (plan 2 ruling) and keeps its grounds. The tamp and the distribution go with washed-out grounds."""
        g = self.ledger.amount(cid, "grounds")
        if g > 0 and not self.ledger.flag(cid, "puck"):
            take = min(g, self.ledger.room("drip_tray"))
            if take > 1e-9:
                self.ledger.remove(cid, "grounds", take)
                self.ledger.add("drip_tray", "grounds", take)
            if self.ledger.amount(cid, "grounds") <= 1e-9:
                self.ledger.set_flag(cid, "tamped", False)
                self.tamped_kpa, self.distributed = 0.0, False

    def empty_part(self, cid):
        """empty: the drip tray or the water tank (device parts, slid out) drained into the sink: (mL moved, the level entries)."""
        lv0 = self.level_snapshot()
        moved = self._drain(cid, "sink")
        return moved, self.level_entries(lv0)

    def cycle_plan(self):
        """The running cycle's wait as wait_plan chunks (tank → drip tray, the effects, the end of the cycle on the last chunk)."""
        if not self.cycle_running():
            raise RuntimeError("cycle_plan: no cleaning cycle is running")
        return self.wait_plan(self.cycle["s"] - self.cycle["t_s"])

    def _tank_to_tray(self, ml):
        """`ml` of what the tank holds (water, with descaler in it) pumped into the drip tray in proportion; what the tray took (the rest ran
        over its rim: overflow_ml). Tank + tray + overflow is conserved."""
        tot = self.ledger.amount(self.WATER_ROW)
        take = min(ml, tot)
        got = 0.0
        if take <= 1e-12:
            return 0.0
        for s, v in list(self.ledger.contents[self.WATER_ROW].items()):
            part = take * v / tot
            self.ledger.remove(self.WATER_ROW, s, part)
            got += self.ledger.add("drip_tray", s, part)
        self.overflow_ml += take - got
        return got

    def _end_cycle(self):
        """The cycle ends: a backflush cycle is counted and cleans the group head, the cleaning cycle dissolves the tablet and turns the
        CLEAN light off, the descaling cycle turns the DESCALE light off. Returns the chunk's note."""
        cy, self.cycle = self.cycle, None
        self.last_cycle = {"kind": cy["kind"], "ml": round(cy["ml_done"], 3)}
        if cy["kind"] == "backflush":
            self.backflush_cycles += 1
            self.group_dirty = False
        elif cy["kind"] == "clean":
            self.ledger.remove("portafilter", "tablet", self.ledger.amount("portafilter", "tablet"))
            self.clean_light = False
            self.group_dirty = False
        elif cy["kind"] == "descale":
            self.descale_light = False
        else:
            raise NotImplementedError(f"cycle {cy['kind']!r}")
        return f"the {cy['words']} ran {cy['ml_done']:g} mL into the drip tray" + (f" ({self.overflow_ml:g} mL overflowed it so far)" if self.overflow_ml > 0 else "")

    def on_grinder_cleaned(self):
        """The brush cleaned the grinder: the dust ring on the upper burr goes (its state effects, ["-fx_burr_grounds"] when it showed)."""
        self.grinder_clean = True
        self.burr_well_g = 0.0                                            # batch 6: the well brushed out
        return self.state_fx_delta(["burr"])

    # ---- model-facing descriptions
    def setting_domain(self, e):
        return {"grind_size": "a grind size 1 (finest) to 16 (coarsest), or fine, medium, coarse (3, 8, 14)",
                "grind_amount": "a dose in grams from 8 to 22 (18 g at rest)",
                "steam_dial": "hot water, off or steam"}.get(e.part, "on or off")

    # ---- minimal-actions plan Task 4: wait until <condition>, read <ref>
    READABLE = {"scale": "scale_place", "pressure gauge": "gauge_face", "gauge": "gauge_face", "lights": "btn_power_face", "light": "btn_power_face",
                "water tank": "tank_fill", "tank": "tank_fill", "hopper": "hopper_fill", "drip tray": "tray_lip", "tray": "tray_lip",
                "knock box": "prop_home.knock_box", "jug": None, "cup": None, "glass": None, "glass cup": None, "dosing cup": None,
                "portafilter": None, "display": "btn_power_face"}

    CUP_PHRASES = {"mug": "latte_mug", "latte mug": "latte_mug", "big cup": "latte_mug", "ceramic mug": "latte_mug", "paper cup": "takeaway_cup",
                   "to-go cup": "takeaway_cup", "takeaway cup": "takeaway_cup", "take-away cup": "takeaway_cup"}   # cup variants (coffee_sim_realism Task 6)
    absent = frozenset()                                                   # props not on the counter in this program (Session sets it: cup variants)

    def _cid_of_phrase(self, phrase):
        """A container phrase of a condition ("the glass cup", "the water tank") → its ledger row id; ValueError when there is none.
        "the mug" / "the paper cup" name the cup variants; "the cup" is whichever cup variant stands on the counter."""
        name = re.sub(r"^(?:the|a|an)\s+", "", " ".join(str(phrase).lower().split()))
        cid = self.CUP_PHRASES.get(name, name.replace(" ", "_"))
        if cid == "cup" and "cup" in self.absent:
            cid = next((c for c in ("latte_mug", "takeaway_cup") if c not in self.absent), "cup")
        if cid == "new_filter_cartridge" or not self.ledger.has(cid):
            raise ValueError(f"{phrase!r} is not a container of this scene ({', '.join(self.container_words(c) for c in self.ledger.unit)})")
        return cid

    def _substance_key(self, phrase):
        from device_video.semantic.ledger import SUBSTANCE_WORDS
        back = {v: k for k, v in SUBSTANCE_WORDS.items()}
        word = " ".join(str(phrase).lower().split())
        if word in back:
            return back[word]
        if word in SUBSTANCE_WORDS:
            return word
        raise ValueError(f"{phrase!r} is not a substance ({', '.join(SUBSTANCE_WORDS.values())})")

    def _holds_now(self, c):
        cid = self._cid_of_phrase(c.container)
        return self.ledger.amount(cid, self._substance_key(c.substance)) if c.substance else self.ledger.amount(cid)

    def _ran_now(self, c):
        """key_ran: what the key has run: the program-mode recording (PROGRAM_MLS × t) or the open / last run of that key."""
        if self.recording and self.recording["key"] == c.key:
            return self.PROGRAM_MLS * self.recording["t_s"]
        if self.shot and self.shot["key"] == c.key:
            return self.shot["mL"]
        return 0.0

    def condition_true(self, c):
        """Whether the condition holds now (ValueError for a container or substance the scene lacks)."""
        if c.kind == "holds":
            return self._holds_now(c) >= c.qty - 1e-6
        if c.kind == "shot_done":
            return not (self.shot and not self.shot["done"])
        if c.kind == "grinder_done":
            return not self.grinding
        if c.kind == "cycle_done":
            return not self.cycle_running()
        if c.kind == "scale_reads":
            return abs(self.scale_g() - c.qty) <= 0.05
        if c.kind == "milk_texture":
            return self.foam_ml >= self.TEXTURES[c.texture] - 1e-6
        if c.kind == "milk_temp":
            return self.milk_temp_c >= c.celsius - 1e-6
        if c.kind == "light_off":
            return not (self.power if c.light == "power" else getattr(self, f"{c.light}_light"))
        if c.kind == "key_ran":
            return self._ran_now(c) >= c.qty - 1e-6
        if c.kind == "ready":
            return self.power and self.heating_left_s <= 1e-9
        if c.kind == "steam_ready":
            return self.steam_position() != "off" and self.steam_heat_left_s <= 1e-9
        raise NotImplementedError(c.kind)

    def _fill_rate(self, cid):
        """mL/s or g/s flowing into `cid` from what runs now (hot water over it, the open run landing in it, the grinder into it), and the
        seconds before that flow starts (the shot's pre-infusion); (0, 0) when nothing fills it."""
        if self.steam_position() == "hot water" and self._prop_at("hot_water_place") == cid and cid not in self.DRAINS:
            return self.HOT_WATER_MLS, 0.0
        if self.shot and not self.shot["done"] and self.shot["kind"] != "blind" and self._shot_destination() == cid:
            return self._run_rate(), max(0.0, self._run_preinfusion() - self.shot["t_s"])
        if self.grinding and self.grinding["target"] == cid and self.grinding["left_g"] > 0:
            return self.GRIND_RATE_G_S, 0.0
        if cid == "drip_tray" and self.steam_position() == "steam" and not (self.at.get("jug") == "jug_place" and self.ledger.amount("jug", "milk") >= self.STEAM_MIN_MILK_ML):
            return self.WAND_PURGE_MLS, 0.0
        return 0.0, 0.0

    def predict_s(self, c):
        """(seconds until the condition comes true from what runs now, None) or (None, why nothing running can bring it about)."""
        if c.kind == "holds":
            cid = self._cid_of_phrase(c.container)
            rate, lead = self._fill_rate(cid)
            if rate <= 0:
                return None, f"nothing is running that fills {cid}"
            need = c.qty - self._holds_now(c)
            if need > self.ledger.room(cid) + 1e-6:
                return None, f"{cid} has room for only {self.ledger.room(cid):g} more"
            if self.shot and not self.shot["done"] and self.shot["target_ml"] is not None and self._shot_destination() == cid \
                    and self.shot["mL"] + need > self.shot["target_ml"] + 1e-6:
                return None, f"the run stops at {self.shot['target_ml']:g} mL, before {cid} holds {c.qty:g} {c.unit}"
            return lead + need / rate, None
        if c.kind == "shot_done":
            sh = self.shot
            if sh["target_ml"] is None:
                return None, "a manual run ends only when its key is released"
            return max(0.0, self._run_preinfusion() - sh["t_s"]) + (sh["target_ml"] - sh["mL"]) / self._run_rate(), None
        if c.kind == "grinder_done":
            return self.grinding["left_g"] / self.GRIND_RATE_G_S, None
        if c.kind == "cycle_done":
            return self.cycle["s"] - self.cycle["t_s"], None
        if c.kind == "scale_reads":
            return None, "nothing running changes what stands on the scale"
        steaming = self.steam_position() == "steam" and self.at.get("jug") == "jug_place" and self.ledger.amount("jug", "milk") >= self.STEAM_MIN_MILK_ML
        if c.kind == "milk_texture":
            if not steaming:
                return None, "the milk is not being steamed (the jug under the wand with at least 50 mL of milk, the steam dial on steam)"
            target = self.TEXTURES[c.texture]
            cap = min(self.FOAM_MAX_ML, self.ledger.room("jug"))
            if target > cap + 1e-6:
                return None, f"{c.texture} needs {target:g} mL of foam but the jug has room for only {cap:g} mL (at most {self.ledger.capacity['jug'] - target:g} mL of milk for {c.texture})"
            return max(0.0, target / self.FOAM_MLS - self.steam_s), None
        if c.kind == "milk_temp":
            if not steaming:
                return None, "the milk is not being steamed"
            if c.celsius > self.MILK_MAX_C + 1e-6:
                return None, f"the milk never passes {self.MILK_MAX_C:g} °C"
            return max(0.0, (c.celsius - self.milk_temp_c) / self.STEAM_C_PER_S), None
        if c.kind == "light_off":
            if self.cycle_running() and {"clean": "clean", "descale": "descale"}.get(self.cycle["kind"]) == c.light:
                return self.cycle["s"] - self.cycle["t_s"], None
            return None, f"no running cycle turns the {c.light.upper()} light off"
        if c.kind == "key_ran":
            if self.recording and self.recording["key"] == c.key:
                return max(0.0, (c.qty - self.PROGRAM_MLS * self.recording["t_s"]) / self.PROGRAM_MLS), None
            if self.shot and not self.shot["done"] and self.shot["key"] == c.key:
                if self.shot["target_ml"] is not None and c.qty > self.shot["target_ml"] + 1e-6:
                    return None, f"the {c.key.upper()} run stops at {self.shot['target_ml']:g} mL"
                return max(0.0, self._run_preinfusion() - self.shot["t_s"]) + (c.qty - self.shot["mL"]) / self._run_rate(), None
            return None, f"the {c.key.upper()} key is not running"
        if c.kind == "ready":
            if not self.power:
                return None, "the machine is off"
            return self.heating_left_s, None
        if c.kind == "steam_ready":
            if self.steam_position() == "off":
                return None, "the steam dial is off"
            return self.steam_heat_left_s, None
        raise NotImplementedError(c.kind)

    def condition_id_text(self, text):
        """The condition with its container phrase as the ledger row id ("glass_cup holds 45 mL"): feedback names ids, the session
        humanizes them (a name in the text would be doubled: "the the glass the cup")."""
        c = parse_condition(text)
        return c.text.replace(c.container, self._cid_of_phrase(c.container)) if c.kind == "holds" else c.text

    def wait_until(self, text, cap_s=60.0):
        """wait_plan chunks until the condition comes true: [] when it already holds; the chunks end exactly at the predicted crossing;
        WaitRefused at once when nothing running can bring it about, or when the cap passes (the caller restores the world)."""
        c = parse_condition(text)
        if self.condition_true(c):
            return []
        said = self.condition_id_text(text)                               # ids: the session adds the articles once
        chunks, waited = [], 0.0
        while True:
            pred, reason = self.predict_s(c)
            if pred is None:
                raise WaitRefused(f"cannot wait until {said}: {reason}")
            step = min(max(pred, 0.05), cap_s - waited)
            if step <= 1e-9:
                raise WaitRefused(f"{said} did not come true within {cap_s:g} s")
            chunks += self.wait_plan(step)
            waited += step
            if self.condition_true(c):
                return chunks
            if waited >= cap_s - 1e-9:
                raise WaitRefused(f"{said} did not come true within {cap_s:g} s")

    def read(self, phrase):
        """`read <ref>`: (the reading in words, its numbers, the anchor to look at, the entity read or None — the scale, the gauge and the
        lights are displays, not entities); ValueError for something that cannot be read."""
        name = re.sub(r"^(?:the|a|an)\s+", "", " ".join(str(phrase).lower().split()))
        L = self.ledger
        if name == "scale":
            return f"the scale reads {self.scale_text()} g", {"scale_g": self.scale_g()}, "scale_place", None
        if name in ("pressure gauge", "gauge"):
            bar = 9.0 if (self.shot and not self.shot["done"] and self.shot["kind"] in ("espresso", "untamped", "blind")) or self.cycle_running() else 0.0
            return f"the pressure gauge reads {bar:g} bar", {"bar": bar}, "gauge_face", None
        lights = {"power": self.power, "filter": self.power and self.filter == "double", "clean": self.power and self.clean_light, "descale": self.power and self.descale_light,
                  "steam": self.steam_position() != "off" and self.steam_heat_left_s <= 1e-9}
        if self.power and self.heating_left_s > 1e-9 and name in ("power light", "lights", "display", "panel"):
            return f"the POWER light flashes: the machine is heating, {self.heating_left_s:.0f} s to go", {"heating_left_s": self.heating_left_s}, "btn_power_face", None
        if name in ("steam light", "steam/hot water light", "hot water light", "steam hot water light"):
            on = lights["steam"]; flashing = self.steam_position() == "steam" and self.steam_heat_left_s > 1e-9
            return f"the STEAM light is {'flashing (heating)' if flashing else ('on' if on else 'off')}", {"steam_light": on}, "steam_dial_grip", None
        m = re.fullmatch(r"(power|filter(?: size)?|clean|descale) light", name)
        if m:
            key = m.group(1).split()[0]
            return f"the {key.upper()} light is {'on' if lights[key] else 'off'}", {f"{key}_light": lights[key]}, "btn_power_face", None
        if name in ("lights", "display", "panel"):
            words = ", ".join(f"{k.upper()} {'on' if v else 'off'}" for k, v in lights.items())
            return f"the panel: {words}" + (f"; {self.last_shot}" if self.last_shot else ""), {f"{k}_light": v for k, v in lights.items()}, "btn_power_face", None
        cid = name.replace(" ", "_")
        if L.has(cid):
            extra = []
            if cid == "jug" and L.amount("jug", "milk") > 0:
                extra.append(f"{self.foam_ml:g} mL of foam at {self.milk_temp_c:g} °C")
            if cid in self.CUPS:
                extra += [w for w, on in (("crema", L.flag(cid, "crema")), ("warm", cid in self.warm), ("a rosetta", cid in self.rosetta)) if on]
            if cid == "portafilter":
                extra += [w for w, on in (("tamped", L.flag(cid, "tamped")), ("a spent puck", L.flag(cid, "puck")), ("locked in", self.locked)) if on]
            if cid == "drip_tray" and self.tray_ml() >= self.EMPTY_ME_ML - 1e-9:
                extra.append("the Empty Me! float is up")
            words = f"{cid} holds {L.words(cid)}" + (f" ({', '.join(extra)})" if extra else "")      # the id: the session says "the water tank"
            anchor = self.READABLE.get(name) or self.at.get(cid) or f"prop_home.{cid}"
            return words, {"amount": L.amount(cid), **{k: v for k, v in L.contents[cid].items()}}, anchor, cid
        raise ValueError(f"nothing to read on {phrase!r}: read the scale, the pressure gauge, the lights (POWER, FILTER, CLEAN, DESCALE), "
                         f"or a container ({', '.join(self.container_words(c) for c in L.unit)})")

    def rules(self):
        return ["POWER switches the machine on or off; with it on, FILTER SIZE switches the filter basket between single and double wall, and "
                "PROGRAM then 1 CUP or 2 CUP runs the key (2 mL per second) until the same key is pressed again, which stores that volume (20–90 mL).",
                "The grinder runs when the portafilter or the dosing cup in the grinder cradle is pushed against the switch (`grind`): the dose set on the "
                "grind amount dial (8–22 g, 18 g at rest) at 2 g per second by itself, or the amount asked for while the basket is held in; it needs the "
                "hopper seated, its lid on and beans in it. A basket merely set in the cradle does not grind.",
                "1 CUP runs 30 mL and 2 CUP 60 mL whatever the basket holds: espresso from tamped grounds locked in the group head (the flow depends on "
                "the grind size, 1 finest … 16 coarsest: 60 mL in 25–35 s is in range, faster is too fast, slower is choked; the first 5 s are "
                "pre-infusion), a weak shot from untamped grounds, water through a spent puck or the open group head into what stands under it, else "
                "the drip tray. A key held 1 s or longer runs for the hold. Pressing the same key again stops the run.",
                "A 1 CUP hold of 10 s with the cleaning disc locked in starts a backflush cycle (3 s with a tablet: the cleaning cycle); a 2 CUP hold of "
                "5 s with 100 mL of descaler in the tank descales.",
                "The steam dial has three positions: hot water, off, steam. Steam foams the milk in the jug under the wand from 4 s on (microfoam at 5 s, velvety at 8 s, thick foam at 12 s; at least 50 mL); "
                "with nothing under the wand it purges into the drip tray. Hot water runs from the hot-water outlet into whatever stands under it at 15 mL per second.",
                "The scale shows the weight on it in grams; TARE zeroes it. The spent puck drops when the portafilter on the knock box is knocked.",
                "Pouring moves what fits: the amount is capped by what the source holds and by the room in the destination; beans go into the hopper "
                "only with its lid off; tamping needs grounds in the basket.",
                "Washing: a prop is set on the counter in front of the machine, scrubbed with the brush and put back (clean; loose grounds, a spent puck or a "
                "milk film gone); the slid-out, emptied drip tray or water tank is scrubbed where it stands. A basket, the cleaning disc or a filter cartridge "
                "soaks in a cup, the glass or the sink holding water and is clean once lifted out after 20 minutes (a new cartridge: 5); a wait of a minute "
                "or more with the machine idle skips the time.",
                "The water filter cartridge sits in a filter holder on the tank floor: with the tank slid out the old cartridge lifts out of the holder (a "
                "twist), a new one seats in it, and the holder's date ring is set some months ahead as the replacement reminder.",
                "After POWER on the machine heats for 25 s (the POWER light flashes; the panel keys wait): `wait until the machine is ready`. The steam "
                "dial's steam flows after a short heat-up (the STEAM light flashes, then stays on). With the machine off, 1 CUP + 2 CUP + POWER held "
                "10 s starts the cleaning cycle (disc and tablet locked in), PROGRAM + POWER opens a 5 s temperature mode in which PROGRAM, 1 CUP, 2 CUP, "
                "FILTER SIZE or POWER sets the water temperature (default, +2, +4, −2, −4 °F); 2 CUP + POWER with descaler in the tank descales; PROGRAM "
                "held 3 s restores the defaults. The drip tray's Empty Me! float rises at 150 mL.",
                "The steam wand's tip unscrews with the cleaning tool (the dial off) and screws back on; the tool's pin clears the tip's holes. The cloth also "
                "wipes the portafilter's rim and basket (at its home) and the group head's shower screen (the portafilter out: the group head clean); a cup "
                "or glass is tapped or swirled like the jug. A grind leaves 4 g in the burr well, which the grinder runs out with the hopper empty.",
                "The portafilter takes one filter basket (single or dual wall, 1 CUP or 2 CUP; it starts with the single wall 2 CUP basket): a basket "
                "goes in and out only with the portafilter in its place, nothing on it and no grounds in it; without a basket the grinder refuses and a "
                "key runs water. A dual-wall basket regulates the flow whatever the grind, dose or tamp. The dosing funnel sits on the rim (no tamping "
                "with it on). The Razor trims a tamped puck to the basket's dose (1 CUP 10 g, 2 CUP 18 g), the excess into the knock box."]

    def state_fields(self):
        act = []
        if self.grinding:
            act.append("grinding")
        if self.shot and not self.shot["done"]:
            act.append("shot running")
        if self.steam_position() == "steam":
            act.append("steaming")
        if self.steam_position() == "hot water":
            act.append("hot water running")
        if self.programming:
            act.append("programming")
        if self.cycle_running():
            act.append(f"{self.cycle['words']} running")
        return {"power": "on" if self.power else "off", "mode": self.mode or "none", "activity": ", ".join(act) or "idle", "basket": self.basket_words(),
                "steam dial": self.steam_position(), "grind size": str(int(round(self.grind_size()))), "dose": f"{self.dose_g():.0f} g",
                "scale": self.scale_text(), **self.condition_words(), **({"last shot": self.last_shot} if self.last_shot else {})}


class PrinterLogic(DeviceLogic):
    """Paper tray, paper, OK key: a print cycle runs only with paper loaded and the tray closed."""

    def __init__(self, dev):
        super().__init__(dev)
        self.tray_open = 0.0
        self.paper = False
        self.printing = False
        self.pages_printed = 0        # scene-graph counter

    def snapshot(self):
        return {"tray_open": self.tray_open, "paper": self.paper, "printing": self.printing}

    def graph_attrs(self):
        return {"tray_open": self.tray_open, "paper": self.paper, "printing": self.printing, "pages_printed": self.pages_printed,
                "busy": bool(self.printing), "displays": {}}

    def on_part(self, e, frac):
        if e.part == "paper_tray":
            self.tray_open = frac
        return {}

    def on_move(self, obj, place):
        if obj.id == "paper_stack_desk" and place == "paper_stack_place":
            self.paper = True
        return {}

    def on_press(self, e, hold_s=0.3):
        if (e.label or "").lower() == "ok" and self.paper and self.tray_open < 0.05:
            self.printing = True
        return {}

    def wait_effects(self, duration_s):
        if self.printing:
            return ["display", "output_sheet"], {}, "output_sheet_pick"
        return [], {}, None

    def tick(self, dt):
        if self.printing:
            self.pages_printed += 1
        self.printing = False

    def rules(self):
        return ["OK prints a page only with the paper stack in the tray and the tray closed."]

    def state_fields(self):
        return {"paper": "loaded" if self.paper else "none", "printing": "yes" if self.printing else "no"}


class MicrowaveRobocasaLogic(DeviceLogic):
    """Mechanical microwave: a timer knob (100 s per rad, the project's dial convention) and a Start key; the door stops a cycle."""
    SECONDS_PER_RAD = 100.0

    def __init__(self, dev):
        super().__init__(dev)
        self.set_time_s = 0
        self.running = False
        self.remaining_s = 0
        self.cycles_started = 0       # scene-graph counters
        self.cycles_completed = 0

    def snapshot(self):
        return {"set_time_s": self.set_time_s, "running": self.running, "remaining_s": self.remaining_s}

    def graph_attrs(self):
        return {"set_time_s": self.set_time_s, "remaining_s": self.remaining_s, "running": self.running, "cycles_started": self.cycles_started,
                "cycles_completed": self.cycles_completed, "busy": bool(self.running), "displays": {}}

    def dial_target(self, e, setting):
        if setting.kind == "time":
            return setting.value / self.SECONDS_PER_RAD
        return None

    def on_knob(self, e, q):
        if e.part == "timer_knob":
            self.set_time_s = int(round(q * self.SECONDS_PER_RAD))
        return {}

    def on_press(self, e, hold_s=0.3):
        label = (e.label or "").lower()
        if "start" in label and self.set_time_s > 0:
            if not self.running:
                self.cycles_started += 1
            self.running, self.remaining_s = True, self.set_time_s
        if "stop" in label:
            self.running = False
        return {}

    def on_part(self, e, frac):
        if e.part == "door" and frac > 0.05:
            self.running = False
        return {}

    def wait_effects(self, duration_s):
        if self.running:
            return ["interior_light", "turntable"], {}, "cavity_place"
        return [], {}, None

    def tick(self, dt):
        if self.running:
            self.remaining_s = max(0, self.remaining_s - dt)
            self.running = self.remaining_s > 0
            if not self.running:
                self.cycles_completed += 1

    def setting_domain(self, e):
        if e.part == "timer_knob":
            top = mmss(int(e.control["range_rad"][1] * self.SECONDS_PER_RAD) // 10 * 10)
            return f"a cooking time m:ss up to {top}"
        return super().setting_domain(e)

    def rules(self):
        return ["The timer knob sets the cooking time; start runs it only when a time is set; opening the door stops the cycle."]

    def state_fields(self):
        cycle = f"running, {mmss(self.remaining_s)} left" if self.running else (f"{mmss(self.set_time_s)} set, not started" if self.set_time_s else "not running")
        return {"timer": mmss(self.set_time_s), "cycle": cycle}


def make_logic(dev):
    if dev["device_id"] == "linea_classic":                               # allen_espresso_room (2026-12-03): the Linea Classic S station
        from device_video.semantic.linea_logic import LineaClassicLogic
        return LineaClassicLogic(dev)
    return {"microwave_v2": MicrowaveV2Logic, "induction_range": InductionRangeLogic, "coffee_machine": CoffeeMachineLogic,
            "printer_generic": PrinterLogic, "microwave_robocasa_032": MicrowaveRobocasaLogic}.get(dev["device_id"], DeviceLogic)(dev)
