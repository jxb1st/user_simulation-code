"""The model-facing action space of one scene (ACTION_SPACE.md Sec. 9): the commands a user model may issue on this device,
their argument domains in this scene, the referring forms the grounder accepts, the rules of the environment and the
families this executor does not offer. Everything is generated from the scene vocabulary (vocab.SceneGraph) and the
device logic, the way Interactive Visual Gym prints one semantic action list per environment (Table 16, App. E.2): a
command is a verb class plus references the grounder resolves; a failed grounding or precondition returns feedback.

`device_action_space(graph, logic)` → dict; `render_text(space)` → the text block for a prompt; `write_space` → .md/.json.
"""
import json
import math
import re
from pathlib import Path

from device_video.semantic.families import BLOCKED_PARTS
from device_video.semantic.family_set import load_set
from device_video.semantic.vocab import DEVICE_NAMES, INSIDE_REGION, PART_NAMES, PROP_NAMES, REGION_NAMES

COMMANDS = {   # family → (templates, meaning); the only forms the vocabulary text prints (the parser also accepts paraphrases)
    "press": (["press <key>", "press <key> <N> times", "hold <key> for <seconds> s"],
              "push a key; the device reacts only if the key travels its activation distance"),
    "turn": (["turn <knob or dial> to <setting>", "turn <knob or dial> by <angle> clockwise | counter-clockwise"],
             "turn a knob or dial to a setting, or by an angle"),
    "set": (["set <control, zone or device> to <setting>"], "reach a setting by the control's own means: a knob turn or a key sequence"),
    "open": (["open <part>", "open <part> to <fraction>"], "swing or slide a part toward open; a fraction stops it part-way"),
    "close": (["close <part>"], "the same toward closed"),
    "move": (["move <object> <place>", "move <object> back where it was"], "pick up, carry and set down in one go; the hand ends empty"),
    "pour": (["pour <quantity> of <substance> from <container> into <container>", "pour the <substance> from <container> into <container>",
              "pour <quantity> from <container> into <container>"], "pick the source up, pour into the destination, set it back; what fits moves"),
    "add": (["add <quantity> of <substance> into <container>"], "fetch the substance's own container (the scoop for ice), pour, set it back"),
    "wait": (["wait <seconds> seconds"], "let time pass; timers, displays and effects run"),
    "look_at": (["look at <thing>"], "turn head and gaze to something listed"),
}
QUANTITY_SLOTS = {   # the <...> that are quantities, not references: the forms the quantity parser accepts and the executor's limits
    "<N>": "a count: twice, three times, 5 times",
    "<seconds>": "a hold time from 0.05 to 5 s: 1 s, 1.5 seconds",
    "<angle>": "a quarter turn, half a turn, 90 degrees, 45°, two clicks; a setting outside the control's range is refused",
    "<fraction>": "how far: 50%, halfway, a quarter, 0.6, fully",
    "<quantity>": "an amount: 18 g, 150 mL, 3 scoops, half, all (or nothing: everything that fits)",
}
_SLOT_RE = re.compile(r"<[^>]+>")


def template_slots(templates):
    """The distinct <...> of a family's templates, in order of first appearance."""
    out = []
    for t in templates:
        for s in _SLOT_RE.findall(t):
            if s not in out:
                out.append(s)
    return out

UNAVAILABLE = {   # families the parser knows but this executor refuses (ACTION_SPACE.md Sec. 8)
    "go_to": "feet are fixed; everything listed is already within reach",
    "pick_up": "nothing is carried across commands; use move",
    "place": "nothing is carried across commands; use move",
}
GENERIC_PARTS = ("door", "drawer", "rack", "tray", "shelf", "tank", "wand")
PREPOSITIONS = ("under ", "beside ", "into ", "in ", "on ", "next to ", "inside ")


def reference_forms(key_rows, knobs, containers=False):
    """The referring forms the grounder accepts, illustrated with this scene's own labels."""
    forms = []
    if containers:
        forms.append('a container by its name ("the jug", "the hopper", "the water tank")')
    if key_rows:
        examples = ['"the leftmost key"'] if sum(map(len, key_rows)) > 1 else []
        if len(key_rows[0]) > 1:
            examples.append(f'"the key right of {key_rows[0][0]}"')
        if len(key_rows) > 1:
            examples += ['"the top-left key"', f'"the key under {key_rows[0][0]}"']
            if len(key_rows[-1]) > 1:
                examples.append('"the second key from the left in the bottom row"')
        forms.append("a key by its printed label as listed" + (", or by position: " + ", ".join(examples) if examples else ""))
    if knobs:
        zone = [e for e in knobs if e.control.get("zone")]
        if zone:
            forms.append(f'a knob by its zone ("the {zone[0].label} knob") or by position ("the rightmost knob", "the second knob from the left")')
        else:
            forms.append("a dial by its name as listed")
    forms.append('the last thing you acted on: "it", "the key I just pressed", "the knob I just turned", "the door I just opened"')
    forms.append('a hand, optionally: add "with my left hand" or "with my right hand" at the end')
    return forms


# ---------------------------------------------------------------- names a person would use
def device_name(graph):
    return DEVICE_NAMES.get(graph.device_id, [graph.device_id.replace("_", " ")])[0]


def display_name(graph, e):
    """One plain name per entity for prompts and feedback (never an internal id)."""
    if e.kind == "device":
        return device_name(graph)
    if e.kind == "control":
        if e.control.get("type") == "key":
            return e.label
        if e.label:
            return f"{e.label} knob"
        return PART_NAMES.get(e.id, [e.id.replace("_", " ")])[0]
    if e.kind == "part":
        names = PART_NAMES.get(e.part, [e.part.replace("_", " ")])
        base = next((n for n in names if " " in n), names[0])
        return f"{device_name(graph)} {base}" if base in GENERIC_PARTS else base
    if e.kind == "region":
        return "counter" if e.extra.get("support") else REGION_NAMES.get(e.id, [e.id.replace("_", " ")])[0]
    if e.kind == "object":
        return PROP_NAMES.get(e.id, [e.id.replace("_", " ")])[0]
    if e.kind == "display":
        return "the display" if e.extra.get("display") == "main" else f"the {e.extra.get('display', 'main').replace('_', ' ')} display"
    return e.id


def place_phrase(graph, anchor):
    """Where an object is or goes, in the words a move command takes: "inside the microwave", "on the front-left zone",
    "under the group head", "on the portafilter", "in the grinder cradle", "in the tray", "on the counter"."""
    if anchor is not None and anchor.startswith("prop_home.") and anchor[10:] in graph.by_id:
        home = graph.by_id[anchor[10:]].extra["home"]
        if abs(float(home[2]) - float(graph.sc["support"]["top_z_m"])) >= 0.01:
            return "in its place on the machine"                          # an at_anchor home (plan 2 Task 4): the hopper's seat, the lid on the hopper, …
    if anchor is None or anchor.startswith("prop_home."):
        return "on the counter"
    e = graph.by_id.get(anchor)
    if e is None:
        return anchor.replace("_", " ")
    if e.extra.get("support"):
        return "on the counter"
    for n in e.names:                                          # a region named by a relation keeps it: "under the group head"
        if n.startswith(PREPOSITIONS):
            return n
    if e.id == INSIDE_REGION.get(graph.device_id):
        return f"inside the {device_name(graph)}"
    if e.extra.get("on_object"):
        return f"on the {PROP_NAMES.get(e.extra['on_object'], [e.extra['on_object']])[0]}"
    name = REGION_NAMES.get(e.id, [e.id.replace("_", " ")])[0]
    return f"on the {name}" if (e.id.startswith("zone_") or "turntable" in name) else f"in the {name}"


def name_map(graph):
    """Internal id → plain name, for turning executor messages into words."""
    m = {}
    for e in graph.entities:
        name = display_name(graph, e)
        bare = e.kind in ("control", "display") or name.split(" ", 1)[0] in ("under", "in", "on", "into", "beside", "at", "behind", "inside", "over")
        m[e.id] = name if bare else f"the {name}"
        if e.anchor and e.anchor != e.id:
            m[e.anchor] = m[e.id]
        if e.kind == "object":
            on_counter = abs(float(e.extra["home"][2]) - float(graph.sc["support"]["top_z_m"])) < 0.01
            m[f"prop_home.{e.id}"] = f"the {name}'s place" + (" on the counter" if on_counter else "")   # at_anchor homes: on the machine
    return m


def humanize(text, graph):
    """Replace entity ids and anchors in a message with their names; drop the state dumps the executor appends."""
    if not hasattr(graph, "_humanize"):
        m = name_map(graph)
        graph._humanize = (m, re.compile(r"(?<![\w.])(" + "|".join(re.escape(k) for k in sorted(m, key=len, reverse=True)) + r")(?![\w.])"))
    m, rx = graph._humanize
    text = re.sub(r";\s*(?:device|display)\s*\{.*\}\s*$", "", text)
    parts = re.split(r"('[^']*')", text)                       # a quoted span is the person's own phrase: leave it as written
    out = "".join(part if part.startswith("'") else rx.sub(lambda mm: m[mm.group(1)], part) for part in parts)
    return re.sub(r"^(moved .+?) to (?=(?:under|beside|into|inside|in|on|next to) )", r"\1 ", out)   # "moved the lid into the hopper", not "to into"


# ---------------------------------------------------------------- the space
def _travel(e):
    c = e.control
    span = abs(c["open"] - c["closed"])
    if c["joint_type"] == "hinge":
        return f"swings open to {math.degrees(span):.0f}°"
    return f"slides out {span * 100:.0f} cm"


def _family_set_entries(family_set, generic, references):
    """The device's own families in table order: its yaml templates and meaning, each <slot> filled from the yaml `slot_text`
    or, for a reference slot, from `references` (built from the scene); the generic families as built by device_action_space."""
    out = {}
    for f in family_set.families:
        if f.generic:                                                     # the device's slot_text may override a generic slot's text (the press hold)
            g = dict(generic[f.id])
            g["slots"] = [[s, family_set.slot_text.get(s[1:-1], what)] for s, what in g.get("slots", [])]
            out[f.id] = g
            continue
        wanted = template_slots(f.templates)
        filled = {s: references.get(s[1:-1], family_set.slot_text.get(s[1:-1])) for s in wanted}
        missing = [s for s, v in filled.items() if v is None]
        if missing:
            raise ValueError(f"{f.id}: no text for the slots {missing} (add them to slot_text in config/families/{family_set.device}.yaml)")
        out[f.id] = {"available": True, "templates": f.templates, "meaning": f.meaning, "slots": [[s, filled[s]] for s in wanted]}
    return out


def _alias_entries(family_set, references):
    """The set's aliases in table order: id, the primitive they say (`of`), forms, meaning, and their own slots filled like a family's."""
    out = []
    for a in family_set.aliases or []:
        wanted = template_slots(a.templates)
        filled = {s: references.get(s[1:-1], family_set.slot_text.get(s[1:-1])) for s in wanted}
        missing = [s for s, v in filled.items() if v is None]
        if missing:
            raise ValueError(f"alias {a.id}: no text for the slots {missing} (add them to slot_text in config/families/{family_set.device}.yaml)")
        out.append({"id": a.id, "of": a.alias_of, "templates": a.templates, "meaning": a.meaning, "slots": [[s, filled[s]] for s in wanted]})
    return out


def device_action_space(graph, logic):
    keys = sorted([e for e in graph.of_kind("control") if e.control.get("type") == "key"], key=lambda e: (e.row, e.col))
    knobs = [e for e in graph.of_kind("control") if e.control.get("type") in ("knob", "dial")]
    zone_knobs = [e for e in knobs if e.control.get("zone")]
    parts = graph.of_kind("part")
    inside = INSIDE_REGION.get(graph.device_id)
    regions = [e for e in graph.of_kind("region") if not e.extra.get("support") and (inside or not e.id.startswith("cavity_place"))]
    objects = graph.of_kind("object")
    blocked = {e.id: BLOCKED_PARTS[(graph.device_id, e.part)] for e in parts if (graph.device_id, e.part) in BLOCKED_PARTS}
    openable = [e for e in parts if e.id not in blocked]
    rows = {}
    for e in keys:
        rows.setdefault(e.row, []).append(e.label)
    key_rows = [rows[r] for r in sorted(rows)]
    knob_list = [{"name": display_name(graph, e), "settings": logic.setting_domain(e)} for e in knobs]
    keypad = logic.keypad_settings()
    places = [place_phrase(graph, e.id) for e in regions] + ["back where it was"]
    objs = [{"name": display_name(graph, o), "at": place_phrase(graph, f"prop_home.{o.id}")} for o in objects]

    fam = {}

    def add(name, available, slots, reason=None, blocked_lines=()):
        """slots: {placeholder: what fills it on this device}; every <...> of the family's templates must be covered, and the
        quantity slots are filled from QUANTITY_SLOTS. Stored as an ordered list [[placeholder, text], ...]."""
        templates, meaning = COMMANDS[name]
        wanted = template_slots(templates)
        filled = {s: slots.get(s, QUANTITY_SLOTS.get(s)) for s in wanted}
        missing = [s for s, v in filled.items() if v is None] + [s for s in slots if s not in wanted]
        if available and missing:
            raise ValueError(f"{name}: slots and templates disagree on {missing} (templates {templates})")
        fam[name] = {"available": bool(available), "templates": templates, "meaning": meaning,
                     "slots": [[s, filled[s]] for s in wanted] if available else []}
        if not available:
            fam[name]["reason"] = reason
            if blocked_lines:
                fam[name]["blocked"] = list(blocked_lines)       # the parts that exist but cannot be worked at this stance, each with its reason

    add("press", keys, {"<key>": ", ".join(e.label for e in keys)}, "no keys on this device")
    by_settings = {}                                     # knobs that share one setting domain are listed together
    for k in knob_list:
        by_settings.setdefault(k["settings"], []).append(k["name"])
    add("turn", knobs, {"<knob or dial>": ", ".join(k["name"] for k in knob_list),
                        "<setting>": "; ".join(f"{', '.join(names)}: {settings}" for settings, names in by_settings.items())}, "no knob or dial on this device")
    set_what, set_dom = [], []
    if zone_knobs:
        set_what.append(f"a zone by name ({', '.join(e.label for e in zone_knobs)})")
        set_dom.append(f"a zone: {logic.setting_domain(zone_knobs[0])}")
    set_what += [display_name(graph, e) for e in knobs if not e.control.get("zone")]
    set_dom += [f"{display_name(graph, e)}: {logic.setting_domain(e)}" for e in knobs if not e.control.get("zone")]
    set_what += [what for what, _ in keypad]
    set_dom += [f"{what}: {dom}" for what, dom in keypad]
    add("set", set_dom, {"<control, zone or device>": ", ".join(set_what), "<setting>": "; ".join(set_dom)}, "nothing on this device takes a setting")
    part_dom = [f"{display_name(graph, e)} ({_travel(e)})" for e in openable]
    part_dom += [f"{display_name(graph, e)} (cannot be opened here: {blocked[e.id]})" for e in parts if e.id in blocked]
    part_reason = "no movable part on this device" if not parts else f"{len(parts)} movable part{'s' if len(parts) > 1 else ''}, none usable at this stance"
    part_blocked = [f"{display_name(graph, e)}: {blocked[e.id]}" for e in parts if e.id in blocked] if not openable else ()
    add("open", openable, {"<part>": ", ".join(part_dom)}, part_reason, part_blocked)
    add("close", openable, {"<part>": ", ".join(display_name(graph, e) for e in openable)}, part_reason, part_blocked)
    add("move", objects, {"<object>": ", ".join("the %s (now %s)" % (o["name"], o["at"]) for o in objs), "<place>": ", ".join(places)}, "no object to move in this scene")
    ledger = getattr(logic, "ledger", None)
    containers = None
    if ledger is not None:
        from device_video.semantic.ledger import SUBSTANCE_WORDS
        cnames = {e.id: display_name(graph, e) for e in objects}
        cnames.update({"hopper": "hopper", "water_tank": "water tank", "drip_tray": "drip tray"})
        absent = frozenset(getattr(logic, "absent", ()))                       # cup variants not on the counter (coffee_sim_realism Task 6)
        containers = ", ".join(f"the {cnames.get(c, c.replace('_', ' '))} ({ledger.words(c)})" for c in ledger.unit if c != "knock_box" and c not in absent)
        from device_video.semantic.families import SUBSTANCE_SOURCE
        subs = [s for s in SUBSTANCE_WORDS if s != "puck" and (s in SUBSTANCE_SOURCE or any(s in c for c in ledger.contents.values()))]
        add("pour", True, {"<substance>": ", ".join(SUBSTANCE_WORDS[s] for s in subs), "<container>": containers})
        add("add", True, {"<substance>": "beans (from the bean bag), milk (the milk carton), water (the water pitcher), grounds (the dosing cup), ice (the ice bucket, with the scoop)",
                          "<container>": containers})
    else:
        add("pour", False, {}, "nothing to pour here: no container holds anything")
        add("add", False, {}, "nothing to pour here: no container holds anything")
    add("wait", True, {"<seconds>": "a duration: 3 seconds, 1.5 s, 2 min 30 s; while the device runs, its display, light, turntable, glow or steam run"})
    add("look_at", True, {"<thing>": "anything listed: a key, knob, part, place or object"})

    family_set = load_set(graph.device_id)
    aliases = []
    if family_set is not None:
        refs = {
            "key": ", ".join(e.label for e in keys),
            "ref": "a named thing of the scene: a container (%s), a part (%s), a control (%s) or a place (%s)" % (
                containers, ", ".join(display_name(graph, e) for e in parts),
                ", ".join(display_name(graph, e) for e in keys + knobs), ", ".join(places)),
            "src": f"a container by its name: {containers}", "dst": f"a container by its name, or the sink: {containers}",
            "substance": fam["pour"]["slots"][1][1] if fam.get("pour", {}).get("available") else None,
        }
        fam = _family_set_entries(family_set, fam, refs)
        aliases = _alias_entries(family_set, refs)

    rules = ["Feet are fixed: every key, part, place and object listed is within arm's reach; nothing else is.",
             "Each hand holds one thing at most; a move ends with the hand empty, so nothing is carried from one command to the next."]
    door = next((e for e in parts if e.part in ("door", "paper_tray")), None)
    if inside and door:
        rules.append(f"Putting something {place_phrase(graph, inside)} or taking it out needs the {display_name(graph, door)} at least half open.")
    if keys:
        act = sorted({round(e.control["activation_m"] * 1000, 1) for e in keys})
        rules.append(f"A press counts only when the key travels {' / '.join(f'{a:g}' for a in act)} mm; the device, not the request, decides what the display shows.")
    if knobs:
        rules.append("A knob or dial is re-gripped every 75°; a setting outside the control's range is refused.")
    rules += logic.rules()
    rules.append("A command that cannot be grounded, or whose precondition fails, is refused with a reason and changes nothing.")

    return {"scene": graph.scene_name, "scene_id": graph.scene_id, "device": graph.device_id, "device_name": device_name(graph),
            "families": fam, "unavailable": dict(UNAVAILABLE),
            **({"family_set": family_set.device, "aliases": aliases} if family_set is not None else {}),
            "references": {"keys_by_row": key_rows, "knobs": knob_list,
                           "parts": [{"name": display_name(graph, e), "travel": _travel(e), "blocked": blocked.get(e.id)} for e in parts],
                           "places": places, "objects": objs, "forms": reference_forms(key_rows, knobs, containers=ledger is not None),
                           "containers": ([{"name": cnames.get(c, c.replace("_", " ")), "holds": ledger.words(c)} for c in ledger.unit if c != "knock_box" and c not in absent]
                                          if ledger is not None else [])},
            "rules": rules}


def unavailable_reason(f):
    """The reason an unavailable family is refused, with the blocked parts and their reasons when the device has parts."""
    return f["reason"] + (": " + "; ".join(f["blocked"]) if f.get("blocked") else "")


def unavailable_families(space):
    """[(names, reason, blocked lines)] for the families this device lacks; families that share one reason and the same
    blocked parts (open and close) are listed together."""
    out = []
    for n, f in space["families"].items():
        if f["available"]:
            continue
        key = (f["reason"], tuple(f.get("blocked", ())))
        for item in out:
            if item[1] == key:
                item[0].append(n.replace("_", " "))
                break
        else:
            out.append([[n.replace("_", " ")], key])
    return [(" / ".join(names), reason, list(blocked)) for names, (reason, blocked) in out]


def all_templates():
    return [t for templates, _ in COMMANDS.values() for t in templates]


def render_text(space, goal=None):
    """The prompt block a user model reads, as the two fields of the IVG user prompt (App. J.5) in their order:
    TASK REQUIREMENTS AND ENVIRONMENT RULES (the task sentence, the numbered rules), then SEMANTIC ACTION VOCABULARY AND
    GROUNDING INSTRUCTIONS (one group per available family: name and meaning, the forms, then one line per <...> of the
    forms with what fills it on this device; the families
    this device lacks with their reasons; the references a command may use and the referring forms)."""
    out = [f"ACTION SPACE · {space['device_name']} (scene {space['scene']})", "",
           "TASK REQUIREMENTS AND ENVIRONMENT RULES",
           f"  task: {goal if goal else 'none given for this session'}",
           "  rules:"]
    out += [f"      {i}. {line}" for i, line in enumerate(space["rules"], 1)]
    out += ["", "SEMANTIC ACTION VOCABULARY AND GROUNDING INSTRUCTIONS",
            "  COMMANDS", "      one command per line, exactly in one of these forms; fill each <...> from REFERENCES"]
    for name, f in space["families"].items():
        if not f["available"]:
            continue
        out += ["", f"      {name.replace('_', ' ')} — {f['meaning']}", "          " + "  |  ".join(f["templates"])]
        out += [f"          {slot} — {what}" for slot, what in f["slots"]]
        for a in space.get("aliases", []):                                  # the aliases of this primitive: accepted forms that say one sentence of it
            if a["of"] == name:
                out.append(f"          also: {'  |  '.join(a['templates'])} — {a['meaning']}")
                out += [f"              {slot} — {what}" for slot, what in a["slots"] if slot not in dict(f["slots"])]
    out += ["", "  NOT AVAILABLE HERE"]
    out += [f"      {n.replace('_', ' ')} — {r}" for n, r in space["unavailable"].items()]
    for names, reason, blocked in unavailable_families(space):
        out.append(f"      {names} — {reason}")
        out += [f"          {b}" for b in blocked]
    r = space["references"]
    out += ["", "  REFERENCES"]
    if r["keys_by_row"]:
        out.append("      keys, by printed label, panel rows top to bottom")
        out += [f"          row {i}: {' · '.join(row)}" for i, row in enumerate(r["keys_by_row"], 1)]
    if r["knobs"]:
        out.append("      knobs and dials: " + "; ".join(k["name"] for k in r["knobs"]))
    if r["parts"]:
        out.append("      parts: " + "; ".join(p["name"] + (" (blocked, see above)" if p["blocked"] else "") for p in r["parts"]))
    if r["objects"]:
        out.append("      objects: " + "; ".join(f"the {o['name']}, {o['at']}" for o in r["objects"]))
        out.append("      places a move can end: " + "; ".join(r["places"]))
    if r.get("containers"):
        out.append("      containers: " + "; ".join(f"the {c['name']} ({c['holds']})" for c in r["containers"]))
    out.append("      you may name")
    out += [f"          {form}" for form in r["forms"]]
    return "\n".join(out) + "\n"


def write_space(space, out_dir):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / f"{space['device']}.md"
    js = out_dir / f"{space['device']}.json"
    md.write_text(render_text(space))
    js.write_text(json.dumps(space, indent=1, ensure_ascii=False))
    return md, js
