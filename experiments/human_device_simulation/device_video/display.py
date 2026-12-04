"""Device displays as authored illustrative effects.

A device adapter declares its displays (`displays:` block: id → material name, texture size, segment colour, idle text).
A sequence step may carry `display:` — what the display shows from that step on:

    display: "2:25"                             # the device's default display shows this text
    display: {oven: "350", zone_fl: "5"}        # several displays at once (ids from the adapter)
    display: ["0:30", "1:00", "2:25"]           # evenly spaced over the step (a dial sweep, a preheat ramp)
    display: {countdown: "2:25"}                # one state per second, counting down until the next state of that display

The state takes effect when the step's action has done its job: a `press` at full key depression (t_start + duration_s),
`rotate`/`pull`/`push` at the end of the motion, anything else at the step start. `device_video.run` renders every state
to a PNG under <run>/display/ and `blender/bake_run.py` switches the material's emission texture at those frames
(labelled illustrative_effect: no electronics are simulated — the text is authored per step).
"""
import json
import re
from pathlib import Path

# 7-segment glyphs: segments a (top), b (upper right), c (lower right), d (bottom), e (lower left), f (upper left), g (middle)
SEG = {"0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg",
       "9": "abcdfg", " ": "", "-": "g", "_": "d", "A": "abcefg", "b": "cdefg", "C": "adef", "c": "deg", "d": "bcdeg", "E": "adefg",
       "F": "aefg", "H": "bcefg", "h": "cefg", "I": "bc", "J": "bcd", "L": "def", "n": "ceg", "o": "cdeg", "P": "abefg", "r": "eg",
       "S": "acdfg", "t": "defg", "U": "bcdef", "u": "cde", "y": "bcdfg", "°": "abfg", "G": "acdef", "k": "cefg", "O": "abcdef"}   # G / k / O: the Linea's display (PrG, OFF)


def seven_segment_image(text, size=(600, 260), on=(90, 170, 255, 255), off=(0, 0, 0, 0)):
    """7-segment digits/letters with optional colons, centred in the image (RGBA; `off` is the background)."""
    from PIL import Image, ImageDraw
    for c in text:
        if c not in ":." and c not in SEG:
            raise KeyError(f"no 7-segment glyph for {c!r} in {text!r}")
    W, H = size
    im = Image.new("RGBA", size, off)
    d = ImageDraw.Draw(im)
    n = len([c for c in text if c not in ":."])
    dw, dh, th, gap = H * 0.45, H * 0.78, H * 0.085, H * 0.05
    total = n * (dw + gap) + text.count(":") * dw * 0.5 + text.count(".") * dw * 0.3
    x = (W - total) / 2
    y0 = (H - dh) / 2
    for c in text:
        if c == ":":
            for yy in (y0 + dh * 0.3, y0 + dh * 0.7):
                d.ellipse([x + dw * 0.15, yy - th / 2, x + dw * 0.15 + th, yy + th / 2], fill=on)
            x += dw * 0.5
            continue
        if c == ".":                                                   # decimal point: one dot at the baseline, narrower than a digit
            d.ellipse([x - gap * 0.2, y0 + dh - th, x - gap * 0.2 + th, y0 + dh], fill=on)
            x += dw * 0.3
            continue
        h2 = dh / 2
        boxes = {"a": (x + th, y0, x + dw - th, y0 + th), "g": (x + th, y0 + h2 - th / 2, x + dw - th, y0 + h2 + th / 2),
                 "d": (x + th, y0 + dh - th, x + dw - th, y0 + dh), "f": (x, y0 + th * 0.6, x + th, y0 + h2 - th * 0.3),
                 "b": (x + dw - th, y0 + th * 0.6, x + dw, y0 + h2 - th * 0.3), "e": (x, y0 + h2 + th * 0.3, x + th, y0 + dh - th * 0.6),
                 "c": (x + dw - th, y0 + h2 + th * 0.3, x + dw, y0 + dh - th * 0.6)}
        for s in SEG[c]:
            d.rounded_rectangle(boxes[s], radius=th * 0.35, fill=on)
        x += dw + gap
    return im


# ---------------------------------------------------------------- states from a scheduled sequence

_TIME_RE = re.compile(r"^(\s*)(\d{1,2}):(\d{2})$")


def _tick_down(text):
    """One second less on an m:ss text (keeps its width); a plain integer counts down to 0; stops at zero."""
    m = _TIME_RE.match(text)
    if m:
        total = int(m.group(2)) * 60 + int(m.group(3)) - 1
        if total < 0:
            return None
        return f"{m.group(1)}{total // 60}:{total % 60:02d}"
    if text.strip().isdigit():
        v = int(text) - 1
        return None if v < 0 else f"{v:>{len(text)}}"
    raise ValueError(f"countdown needs an m:ss or integer text, got {text!r}")


def default_display(dev):
    disp = dev.get("displays") or {}
    defaults = [k for k, v in disp.items() if v.get("default")]
    if len(defaults) == 1:
        return defaults[0]
    if len(disp) == 1:
        return next(iter(disp))
    raise KeyError(f"device {dev['device_id']!r}: `display: <text>` needs exactly one display marked default: true (have {sorted(disp)})")


# motion.act_pick_place phase fractions (reach, grasp, carry, place, release) and motion.act_pour phase durations (s); kept here so a
# display reading changes when the hand actually lands the container (detach), lifts it (attach) or ends the stream (pour)
PICK_PLACE_FRACS = (0.32, 0.12, 0.38, 0.08, 0.10)
PICK_PLACE_ATTACH_FRAC = PICK_PLACE_FRACS[0] + PICK_PLACE_FRACS[1]
PICK_PLACE_DETACH_FRAC = PICK_PLACE_ATTACH_FRAC + PICK_PLACE_FRACS[2] + PICK_PLACE_FRACS[3]
POUR_PHASES = {"reach": 1.2, "grasp": 0.4, "carry": 1.4, "dip": 0.9, "tilt": 0.5, "back": 1.4, "place": 0.4, "release": 0.5}
POUR_LEAD_S = POUR_PHASES["reach"] + POUR_PHASES["grasp"] + POUR_PHASES["carry"] + POUR_PHASES["tilt"]
POUR_DIP_S = POUR_PHASES["dip"]
# motion.act_use_tool / act_handle_prop phase durations (s) around the step's own motion_s: duration_s = sum(TOOL_PHASES) + motion_s
# (handle_prop spends carry / back holding the prop in place)
TOOL_PHASES = {"reach": 1.2, "grasp": 0.4, "carry": 1.2, "back": 1.2, "place": 0.4, "release": 0.5}
TOOL_LEAD_S = TOOL_PHASES["reach"] + TOOL_PHASES["grasp"] + TOOL_PHASES["carry"]


def _effective_time(step):
    if step["action"] == "press":
        return float(step["t_start"]) + float(step["duration_s"])
    if step["action"] in ("rotate", "pull", "push"):
        return float(step["t_end"])
    if step["action"] == "pick_place":
        frac = PICK_PLACE_ATTACH_FRAC if step.get("display_at") == "attach" else PICK_PLACE_DETACH_FRAC
        return float(step["t_start"]) + frac * float(step["duration_s"])
    if step["action"] == "pour":
        return float(step["t_start"]) + POUR_LEAD_S + (POUR_DIP_S if step.get("dip") else 0.0) + float(step["pour_s"])
    if step["action"] == "use_tool":                                       # when the tool's motion (tamp, wipe, ...) ends
        return float(step["t_start"]) + TOOL_LEAD_S + float(step["motion_s"])
    return float(step["t_start"])


def step_states(step, dev):
    """Raw states of one scheduled step: [(display_id, t, text | ("countdown", text))]."""
    spec = step.get("display")
    if spec is None:
        return []
    disp = dev.get("displays") or {}
    if not disp:
        raise KeyError(f"step {step['id']!r} sets display but device {dev['device_id']!r} declares no `displays:` block")
    if isinstance(spec, (str, list)) or (isinstance(spec, dict) and set(spec) == {"countdown"}):
        spec = {default_display(dev): spec}
    out = []
    t_eff, t_end = _effective_time(step), float(step["t_end"])
    for did, val in spec.items():
        if did not in disp:
            raise KeyError(f"step {step['id']!r}: unknown display {did!r}; device {dev['device_id']!r} has {sorted(disp)}")
        if isinstance(val, str):
            out.append((did, t_eff, val))
        elif isinstance(val, list):
            if not val or not all(isinstance(v, str) for v in val):
                raise ValueError(f"step {step['id']!r}: display list must hold texts")
            t0 = float(step["t_start"]) if step["action"] in ("rotate", "pull", "push") else t_eff
            span = max(t_end - t0, 0.0)
            for k, v in enumerate(val):
                out.append((did, t0 + span * k / max(1, len(val) - 1) if len(val) > 1 else t0, v))
        elif isinstance(val, dict) and set(val) == {"countdown"}:
            out.append((did, t_eff, ("countdown", str(val["countdown"]))))
        else:
            raise ValueError(f"step {step['id']!r}: display {did!r} spec {val!r} must be a text, a list of texts or {{countdown: text}}")
    return out


def display_events(steps, dev, total_s):
    """Events of type `display` for a scheduled sequence (countdowns expanded one state per second)."""
    raw = []
    for s in steps:
        raw += step_states(s, dev)
    for _, _, text in raw:
        txt = text[1] if isinstance(text, tuple) else text
        for c in txt:
            if c not in ":." and c not in SEG:
                raise KeyError(f"display text {txt!r}: no 7-segment glyph for {c!r}")
    events = []
    by_disp = {}
    for did, t, text in raw:
        by_disp.setdefault(did, []).append((t, text))
    for did, states in by_disp.items():
        states.sort(key=lambda x: x[0])
        for k, (t, text) in enumerate(states):
            if isinstance(text, tuple):
                t_next = states[k + 1][0] if k + 1 < len(states) else float(total_s)
                txt, tt = text[1], t
                while tt < t_next - 1e-9 and txt is not None:
                    events.append({"type": "display", "display": did, "t": round(tt, 6), "text": txt, "mechanism": "illustrative_effect"})
                    txt, tt = _tick_down(txt), tt + 1.0
            else:
                events.append({"type": "display", "display": did, "t": round(float(t), 6), "text": text, "mechanism": "illustrative_effect"})
    events.sort(key=lambda e: (e["t"], e["display"]))
    return events


# ---------------------------------------------------------------- textures for one run

def write_states(run_dir, dev, events, fps):
    """Render every display state of a run to <run>/display/<display>/<k>.png and write <run>/display/states.json
    ({display: {material, states: [{frame, t, text, png}]}}). Returns the JSON path, or None without display events."""
    ev = [e for e in events if e.get("type") == "display"]
    if not ev:
        return None
    out = Path(run_dir) / "display"
    doc = {}
    for e in ev:
        spec = dev["displays"][e["display"]]
        d = doc.setdefault(e["display"], {"material": spec["material"], "states": []})
        k = len(d["states"])
        png = out / e["display"] / f"{k:02d}.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        seven_segment_image(e["text"], size=tuple(spec["size"]), on=(*spec["color"], 255)).save(png)
        d["states"].append({"frame": int(round(e["t"] * fps)), "t": e["t"], "text": e["text"], "png": str(png.resolve())})
    path = out / "states.json"
    path.write_text(json.dumps(doc, indent=1))
    return path
