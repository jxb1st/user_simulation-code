"""Quantities, fractions, settings, durations and extents (ACTION_SPACE.md Sec. 5): parse → normalize → check against the
target's resolution. The original phrase and the normalized value are both kept. Project unit conventions live in UNITS."""
import math
import re
from dataclasses import dataclass

CUP_ML = 240.0                                    # project convention, not a universal cup
UNITS = {                                         # unit word → (kind, factor to the SI-ish base of that kind)
    "cup": ("volume", CUP_ML), "cups": ("volume", CUP_ML), "ml": ("volume", 1.0), "milliliter": ("volume", 1.0), "milliliters": ("volume", 1.0),
    "millilitre": ("volume", 1.0), "millilitres": ("volume", 1.0), "l": ("volume", 1000.0), "liter": ("volume", 1000.0), "litre": ("volume", 1000.0),
    "liters": ("volume", 1000.0), "litres": ("volume", 1000.0), "tbsp": ("volume", 15.0), "tablespoon": ("volume", 15.0), "tablespoons": ("volume", 15.0),
    "tsp": ("volume", 5.0), "teaspoon": ("volume", 5.0), "teaspoons": ("volume", 5.0),
    "g": ("mass", 1.0), "gram": ("mass", 1.0), "grams": ("mass", 1.0), "kg": ("mass", 1000.0),
    "s": ("time", 1.0), "sec": ("time", 1.0), "secs": ("time", 1.0), "second": ("time", 1.0), "seconds": ("time", 1.0),
    "min": ("time", 60.0), "mins": ("time", 60.0), "minute": ("time", 60.0), "minutes": ("time", 60.0), "h": ("time", 3600.0), "hour": ("time", 3600.0), "hours": ("time", 3600.0),
    "°f": ("temperature_f", 1.0), "fahrenheit": ("temperature_f", 1.0), "degrees f": ("temperature_f", 1.0), "degrees fahrenheit": ("temperature_f", 1.0),
    "°c": ("temperature_c", 1.0), "celsius": ("temperature_c", 1.0), "degrees c": ("temperature_c", 1.0), "degrees celsius": ("temperature_c", 1.0),
    "%": ("fraction", 0.01), "percent": ("fraction", 0.01), "per cent": ("fraction", 0.01),
    "level": ("level", 1.0), "levels": ("level", 1.0), "click": ("steps", 1.0), "clicks": ("steps", 1.0), "step": ("steps", 1.0), "steps": ("steps", 1.0),
    "notch": ("steps", 1.0), "notches": ("steps", 1.0), "time": ("count", 1.0), "times": ("count", 1.0),
    "°": ("angle", math.pi / 180), "deg": ("angle", math.pi / 180), "degree": ("angle", math.pi / 180), "degrees": ("angle", math.pi / 180),
    "scoop": ("scoops", 1.0), "scoops": ("scoops", 1.0),
    "turn": ("angle", 2 * math.pi), "turns": ("angle", 2 * math.pi), "rad": ("angle", 1.0), "radians": ("angle", 1.0),
}
NUMBER_WORDS = {"zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
                "hundred": 100, "once": 1, "twice": 2, "thrice": 3}
FRACTION_WORDS = {"half": 0.5, "a half": 0.5, "one half": 0.5, "halfway": 0.5, "half way": 0.5, "quarter": 0.25, "a quarter": 0.25, "one quarter": 0.25,
                  "third": 1 / 3, "a third": 1 / 3, "one third": 1 / 3, "two thirds": 2 / 3, "three quarters": 0.75, "three-quarters": 0.75,
                  "fully": 1.0, "all the way": 1.0, "completely": 1.0, "wide open": 1.0, "entirely": 1.0, "full": 1.0, "closed": 0.0, "shut": 0.0}


@dataclass
class Qty:
    text: str
    value: float          # in the unit as written
    unit: str
    kind: str             # volume | mass | time | temperature_f | temperature_c | fraction | level | steps | count | angle
    base: float           # normalized: mL, g, s, °F/°C, fraction in [0,1], level, steps, count, rad


def parse_number(text):
    """'2/5', '1 1/2', '0.6', 'two and a half', 'half', 'twice' → float; ValueError otherwise."""
    t = text.strip().lower().replace("−", "-")
    if t in FRACTION_WORDS:
        return FRACTION_WORDS[t]
    m = re.fullmatch(r"(\d+)\s+(\d+)\s*/\s*(\d+)", t)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", t)
    if m:
        if int(m.group(2)) == 0:
            raise ValueError(f"division by zero in {text!r}")
        return int(m.group(1)) / int(m.group(2))
    m = re.fullmatch(r"-?\d+(\.\d+)?", t)
    if m:
        return float(t)
    m = re.fullmatch(r"(\w+)\s+and\s+(a\s+half|a\s+quarter|a\s+third|half|quarter)", t)
    if m:
        return parse_number(m.group(1)) + FRACTION_WORDS[m.group(2) if m.group(2) in FRACTION_WORDS else "a " + m.group(2).split()[-1]]
    if t in NUMBER_WORDS:
        return float(NUMBER_WORDS[t])
    m = re.fullmatch(r"(\w+)[- ](\w+)", t)                       # twenty-five
    if m and m.group(1) in NUMBER_WORDS and m.group(2) in NUMBER_WORDS and NUMBER_WORDS[m.group(1)] >= 20:
        return float(NUMBER_WORDS[m.group(1)] + NUMBER_WORDS[m.group(2)])
    raise ValueError(f"not a number: {text!r}")


_UNIT_RE = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))


def parse_quantity(text):
    """'2/5 cup', '80 mL', 'two tablespoons', '60 %', 'level 5', 'three times', '90 degrees' → Qty."""
    t = text.strip().lower().rstrip(".")
    t = re.sub(r"\s+of\s+(water|milk|coffee|rice|sugar|salt|oil)\s*$", "", t)
    m = re.fullmatch(rf"(?:level|lvl)\s*(\d+(?:\.\d+)?)", t)
    if m:
        v = float(m.group(1)); return Qty(text, v, "level", "level", v)
    m = re.fullmatch(rf"(.+?)(?<=[\d\s])\s*({_UNIT_RE})\.?", t)
    if not m:
        m2 = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", t)
        if m2:
            v = float(m2.group(1)); return Qty(text, v, "%", "fraction", v / 100)
        if t in NUMBER_WORDS and NUMBER_WORDS[t] in (1, 2, 3) and t in ("once", "twice", "thrice"):
            v = float(NUMBER_WORDS[t]); return Qty(text, v, "times", "count", v)
        raise ValueError(f"no unit in {text!r} (expected e.g. '2/5 cup', '80 mL', '0.4 s', 'level 5', '60 %')")
    num, unit = m.group(1).strip(), m.group(2)
    v = parse_number(num)
    kind, factor = UNITS[unit]
    return Qty(text, v, unit, kind, v * factor)


def parse_fraction(text):
    """Opening / fill fraction: '60%', '0.6', 'halfway', 'a quarter', 'fully', '3/4' → [0, 1]; ValueError outside."""
    t = text.strip().lower().rstrip(".")
    if t.startswith("to "):
        t = t[3:]
    if t in FRACTION_WORDS:
        f = FRACTION_WORDS[t]
    else:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(%|percent|per cent)", t)
        if m:
            f = float(m.group(1)) / 100
        else:
            f = parse_number(t)
            if f > 1.0 and f <= 100.0 and "." not in t and "/" not in t:
                raise ValueError(f"{text!r}: a fraction in [0, 1] or a percentage with '%' (got {f:g})")
    if not 0.0 <= f <= 1.0:
        raise ValueError(f"{text!r}: fraction {f:g} outside [0, 1]")
    return f


LENGTH_UNITS = {"mm": 0.001, "millimeter": 0.001, "millimeters": 0.001, "millimetre": 0.001, "millimetres": 0.001, "cm": 0.01, "centimeter": 0.01,
                "centimeters": 0.01, "centimetre": 0.01, "centimetres": 0.01, "m": 1.0, "meter": 1.0, "meters": 1.0, "metre": 1.0, "metres": 1.0,
                "in": 0.0254, "inch": 0.0254, "inches": 0.0254}
_LENGTH_RE = "|".join(sorted((re.escape(u) for u in LENGTH_UNITS), key=len, reverse=True))


def parse_angle(text):
    """An opening angle: '30°', '45 degrees', '0.5 rad', 'a quarter turn' → radians (ValueError when the text is not an angle)."""
    t = text.strip().lower().rstrip(".")
    if t.startswith("to "):
        t = t[3:]
    q = parse_quantity(t)
    if q.kind != "angle":
        raise ValueError(f"{text!r} is not an angle (expected e.g. '30°', '45 degrees', 'a quarter turn')")
    return q.base


def parse_length(text):
    """An opening distance: '6 cm', '120 mm', '0.1 m', '2 inches' → metres (ValueError when the text is not a length)."""
    t = text.strip().lower().rstrip(".")
    if t.startswith("to "):
        t = t[3:]
    m = re.fullmatch(rf"(.+?)\s*({_LENGTH_RE})", t)
    if not m:
        raise ValueError(f"{text!r} is not a length (expected e.g. '6 cm', '120 mm', '0.1 m')")
    return parse_number(m.group(1).strip()) * LENGTH_UNITS[m.group(2)]


def parse_duration(text):
    """'0.4 s', 'two and a half minutes', '30 seconds', '2 min 30 s' → seconds."""
    t = text.strip().lower().rstrip(".")
    if t.startswith("for "):
        t = t[4:]
    total, found = 0.0, False
    for m in re.finditer(rf"([\w\s/.]+?)(?<=[\d\s])\s*({_UNIT_RE})(?=\s|$)", t):
        kind, factor = UNITS[m.group(2)]
        if kind != "time":
            continue
        total += parse_number(m.group(1).strip()) * factor
        found = True
    if not found:
        raise ValueError(f"no time unit in {text!r}")
    if total < 0:
        raise ValueError(f"negative duration {text!r}")
    return total


def parse_clock(text):
    """'2:25', '12:00', '2 minutes 30 seconds', '90 seconds', '1 min' → seconds (ValueError otherwise)."""
    t = text.strip().lower()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    return parse_duration(t)


def parse_extent(text):
    """'a quarter turn clockwise', '90 degrees', 'two clicks counter-clockwise', 'clockwise 45°' → (radians signed, direction)."""
    t = text.strip().lower()
    sign = 1.0
    if re.search(r"counter-?clockwise|anticlockwise|anti-clockwise|to the left|leftwards", t):
        sign = -1.0
    t = re.sub(r"counter-?clockwise|anticlockwise|anti-clockwise|clockwise|to the left|to the right|leftwards|rightwards", "", t).strip()
    t = re.sub(r"^(by|of)\s+", "", t)
    m = re.fullmatch(r"(a|an|one|half a|a half|a quarter|quarter|three quarter|three-quarter|\d+(?:\.\d+)?|\d+/\d+)\s*(?:of a\s+)?(turn|turns|rotation|rotations)", t)
    if m:
        q = {"a": 1.0, "an": 1.0, "one": 1.0, "half a": 0.5, "a half": 0.5, "a quarter": 0.25, "quarter": 0.25, "three quarter": 0.75, "three-quarter": 0.75}
        v = q.get(m.group(1)) if m.group(1) in q else parse_number(m.group(1))
        return sign * v * 2 * math.pi, "cw" if sign > 0 else "ccw"
    q = parse_quantity(t)
    if q.kind == "angle":
        return sign * q.base, "cw" if sign > 0 else "ccw"
    if q.kind == "steps":
        return sign * q.base, "cw" if sign > 0 else "ccw", "steps"
    raise ValueError(f"not an angular extent: {text!r}")


LEVEL_WORDS = {"off": 0, "min": 1, "minimum": 1, "low": 2, "lo": 2, "medium": 5, "med": 5, "mid": 5, "high": 8, "hi": 8, "max": 9, "maximum": 9}


GRIND_WORDS = {"fine": 3, "medium": 8, "coarse": 14}


@dataclass
class Setting:
    text: str
    kind: str          # level | time | temperature_f | enum | weight | position | grind
    value: float
    label: str         # e.g. "level 5", "2:30", "400 °F", "on"


def parse_setting(text, control):
    """Interpret a setting for a control: knobs with levels, dials with a time/weight domain, keypad modes."""
    t = text.strip().lower().rstrip(".")
    ctype = control.get("type")
    if ctype == "knob" and control.get("level_deg"):
        if t in LEVEL_WORDS:
            v = LEVEL_WORDS[t]
            return Setting(text, "level", float(v), "off" if v == 0 else f"level {v}")
        m = re.fullmatch(r"(?:level|lvl|setting|position|number)?\s*(\d+(?:\.\d+)?)", t)
        if not m:
            raise ValueError(f"{text!r} is not a level for a knob (say 'level 5', 'high', 'off')")
        v = float(m.group(1))
        return Setting(text, "level", v, f"level {v:g}")
    if control.get("part") == "steam_dial":                              # three positions (coffee station)
        if t in ("hot water", "hot-water", "hotwater", "water"):
            return Setting(text, "position", -1.0, "hot water")
        if t in ("steam", "on", "start"):
            return Setting(text, "position", 1.0, "steam")
        if t in ("off", "zero", "0", "stop"):
            return Setting(text, "position", 0.0, "off")
        raise ValueError(f"{text!r}: the steam dial takes hot water, off or steam")
    if control.get("part") == "steam_knob":                              # allen_espresso_room: the Linea's half-turn steam valve
        if t in ("open", "on", "steam", "fully open", "all the way", "wide open"):
            return Setting(text, "position", 1.0, "open")
        if t in ("closed", "off", "shut", "close", "0", "zero", "stop"):
            return Setting(text, "position", 0.0, "closed")
        if t in ("half", "halfway", "half open", "half-open", "a quarter"):
            return Setting(text, "position", 0.5 if t.startswith("half") else 0.25, "half open" if t.startswith("half") else "a quarter open")
        raise ValueError(f"{text!r}: the steam knob is turned to open, half open or closed")
    if control.get("part") == "main_switch":                             # … and its rotary main switch (0 / 1)
        if t in ("1", "one", "on", "i", "position 1"):
            return Setting(text, "position", 1.0, "1")
        if t in ("0", "zero", "off", "o", "position 0"):
            return Setting(text, "position", 0.0, "0")
        raise ValueError(f"{text!r}: the main switch is turned to 0 or 1")
    if control.get("part") == "grind_size":                              # 1 (finest) … 16 (coarsest) or a word
        if t in GRIND_WORDS:
            v = GRIND_WORDS[t]
        else:
            m = re.fullmatch(r"(?:size |grind size |setting |number |position )?(\d{1,2})", t)
            if not m:
                raise ValueError(f"{text!r}: a grind size is 1 (finest) to 16 (coarsest), or fine, medium, coarse")
            v = int(m.group(1))
        if not 1 <= v <= 16:
            raise ValueError(f"grind size {v} is outside 1–16")
        return Setting(text, "grind", float(v), f"grind size {v}")
    if ctype == "dial" or (ctype == "knob" and not control.get("level_deg")):
        if t in ("off", "zero", "0"):
            return Setting(text, "time", 0.0, "0:00")
        if t in ("on", "start", "open"):
            return Setting(text, "enum", 1.0, t)
        try:
            s = parse_clock(t)
            return Setting(text, "time", float(s), f"{int(s) // 60}:{int(s) % 60:02d}")
        except ValueError:
            pass
        q = parse_quantity(t)
        if q.kind == "mass":
            return Setting(text, "weight", q.base, f"{q.base:g} g")
        raise ValueError(f"{text!r} is not a time or weight for the dial")
    if t in ("on", "off", "start", "stop"):
        return Setting(text, "enum", 1.0 if t in ("on", "start") else 0.0, t)
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)                     # a clock time for a keypad: "2:00"
    if m:
        h, mm = int(m.group(1)), int(m.group(2))
        return Setting(text, "clock", float(h * 60 + mm), f"{h}:{mm:02d}")
    q = parse_quantity(t) if re.search(r"\d", t) else None
    if q and q.kind in ("temperature_f", "temperature_c"):
        return Setting(text, q.kind, q.base, f"{q.base:g} °{'F' if q.kind.endswith('f') else 'C'}")
    if q and q.kind == "level":
        return Setting(text, "level", q.base, f"level {q.base:g}")
    m = re.fullmatch(r"(\d{3})\s*(degrees)?", t)
    if m:
        v = float(m.group(1)); return Setting(text, "temperature_f", v, f"{v:g} °F")
    return Setting(text, "enum", float("nan"), t)
