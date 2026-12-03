"""A device's own action-family set (coffee-machine exemplar design, Part A; minimal-actions design 2026-10-21): `config/families/
<device>.yaml` lists the device's primitive families (model-facing templates with <slots>, slot types, a one-line meaning, the
default sweep view and accept / refuse examples), the generic families the device keeps, and the aliases (another way to say
exactly one primitive sentence: static `args` with {slot} substitution, or `computed: true` when the expander builds the
request from the state). The parser is built from the templates — primitives in table order, then aliases, then the generic
parser restricted to the generic families the table keeps — so the table the model reads and the sentences the executor
accepts cannot drift apart. Devices without a table keep the generic `families.parse_action`."""
import re
from dataclasses import dataclass

import yaml

from device_video.paths import CONFIG_DIR
from device_video.semantic import families as F

SLOT_PATTERNS = {
    "ref": r".+?",
    "qty": r"\d+(?:\.\d+)?\s*(?:mL|ml|g|kg|scoops?)",
    "dur": r"\d+(?:\.\d+)?\s*(?:s|sec|seconds?|min(?:utes?)?)",
    "count": r"\d+|once|twice|three times|\w+ times",
    "angle": r"\d+(?:\.\d+)?\s*(?:°|degrees?)",
    "length": r"\d+(?:\.\d+)?\s*(?:mm|cm)",
    "shot": r"single|double|ristretto|lungo",
    "texture": r"velvety|thick foam|microfoam",
    "pressure": r"lightly|firmly|with \d+ kg",
    "on_off": r"on|off",
    "key": r"1 CUP|2 CUP",
    "filter": r"(?:single|double)(?: wall)?",
    "size": r"\d+|fine|medium|coarse",
    "celsius": r"\d+\s*°C",
    "n": r"\d+",
    "cond": r".+?",
    "src": r".+?",
    "dst": r".+?",
    "substance": r"[a-z ]+?",
    "pourqty": r"(?:up to )?\d+(?:\.\d+)?\s*(?:mL|ml|g|kg|scoops?|tablets?|pucks?)|everything|all|half",
    "manner": r"slowly",
    "k1": r"(?:the )?(?:1 CUP|2 CUP|POWER|PROGRAM|FILTER SIZE|T1|T2|T3|BREW|HOT WATER)(?: key)?",       # coffee_manual_coverage batch 4: keys pressed together;
    "k2": r"(?:the )?(?:1 CUP|2 CUP|POWER|PROGRAM|FILTER SIZE|T1|T2|T3|BREW|HOT WATER)(?: keys?)?",     # T1–T3 / BREW / HOT WATER: the Linea station
    "k3": r"(?:the )?(?:1 CUP|2 CUP|POWER|PROGRAM|FILTER SIZE|T1|T2|T3|BREW|HOT WATER)(?: keys?)?",
}
_TOKEN_RE = re.compile(r"<(\w+)>|\(|\)\?")      # a slot, the opening and the closing of an optional group


@dataclass
class Family:
    id: str
    templates: list
    slots: dict                     # slot name → slot type (quantity, container, ...)
    meaning: str
    view: str                       # default sweep view: external | ego | detail
    generic: bool
    examples: dict                  # accept: [[sentence, args]], refuse: [sentence]


@dataclass
class Alias:
    id: str
    alias_of: str                   # the primitive the alias says
    templates: list
    slots: dict
    args: dict                      # the primitive's arguments as text with {slot} substitution; None for a computed alias
    computed: bool                  # CoffeeExpander.ALIASES[id] builds the request from the state
    meaning: str
    examples: dict


@dataclass
class FamilySet:
    device: str
    families: list
    by_id: dict
    slot_text: dict                 # slot name → one line of what fills it (non-reference slots)
    aliases: list = None
    by_alias: dict = None


def load_set(device_id):
    """The device's family set, or None when `config/families/<device_id>.yaml` does not exist."""
    path = CONFIG_DIR / "families" / f"{device_id}.yaml"
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text())
    families = [_family(e) for e in doc["families"]]
    by_id = {f.id: f for f in families}
    if len(by_id) != len(families):
        raise ValueError(f"{path.name}: duplicate family ids")
    aliases = [_alias(e, by_id, path.name) for e in doc.get("aliases", [])]
    by_alias = {a.id: a for a in aliases}
    if len(by_alias) != len(aliases) or set(by_alias) & set(by_id):
        raise ValueError(f"{path.name}: duplicate alias ids, or an alias named like a family")
    return FamilySet(device=device_id, families=families, by_id=by_id, slot_text=doc["slot_text"], aliases=aliases, by_alias=by_alias)


def _alias(entry, by_id, name):
    if entry["alias_of"] not in by_id:
        raise KeyError(f"{name}: alias {entry['id']!r} is of {entry['alias_of']!r}, not a family of the set")
    computed = bool(entry.get("computed", False))
    args = entry.get("args")
    if computed == (args is not None):
        raise ValueError(f"{name}: alias {entry['id']!r} needs either args or computed: true")
    for v in (args or {}).values():
        for slot in re.findall(r"{(\w+)}", str(v)):
            if slot not in entry["slots"]:
                raise KeyError(f"{name}: alias {entry['id']!r}: args use {{{slot}}}, not one of its slots")
    return Alias(id=entry["id"], alias_of=entry["alias_of"], templates=entry["templates"], slots=entry["slots"], args=args, computed=computed,
                 meaning=entry["meaning"], examples={"accept": entry["examples"]["accept"], "refuse": entry["examples"]["refuse"]})


def _family(entry):
    examples = {"accept": entry["examples"]["accept"], "refuse": entry["examples"]["refuse"]}
    if entry["generic"]:          # parsed by families.parse_action: no templates or slots of the set's own
        if entry["id"] not in F.FAMILIES:
            raise KeyError(f"generic family {entry['id']!r} is not in families.FAMILIES")
        return Family(id=entry["id"], templates=[], slots={}, meaning=entry["meaning"], view=entry["view"], generic=True,
                      examples=examples)
    return Family(id=entry["id"], templates=entry["templates"], slots=entry["slots"], meaning=entry["meaning"],
                  view=entry["view"], generic=False, examples=examples)


def compile_template(template, slots):
    """'wipe <ref>( with the cloth)?' → ^wipe\\ (?P<ref>.+?)(?:\\ with\\ the\\ cloth)?$ — literal words escaped, <slot>
    a named group of its SLOT_PATTERNS pattern, (…)? an optional group."""
    out, pos = [], 0
    for m in _TOKEN_RE.finditer(template):
        out.append(re.escape(template[pos:m.start()]))
        name = m.group(1)
        if name is None:
            out.append("(?:" if m.group(0) == "(" else ")?")
        elif name not in SLOT_PATTERNS:
            raise KeyError(f"template {template!r}: unknown slot <{name}> (known: {', '.join(SLOT_PATTERNS)})")
        elif name not in slots:
            raise KeyError(f"template {template!r}: slot <{name}> is not declared in the family's slots")
        else:
            out.append(f"(?P<{name}>{SLOT_PATTERNS[name]})")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("^" + "".join(out) + "$", re.I)


def build_parser(fs):
    """[(family id, compiled template, alias or None)]: the device-specific families in table order, then the aliases."""
    out = [(f.id, compile_template(t, f.slots), None) for f in fs.families if not f.generic for t in f.templates]
    out += [(a.alias_of, compile_template(t, a.slots), a) for a in (fs.aliases or []) for t in a.templates]
    return out


def match(fs, text):
    """(family id, template index in the set's parser, args, alias id or None) of the first template that matches, or None."""
    t = " ".join(text.strip().split()).rstrip(".")
    m = F._HAND_RE.search(t)
    if m:
        t = t[:m.start()]
    for i, (family, rx, alias) in enumerate(build_parser(fs)):
        m = rx.match(t)
        if m:
            args = {k: v for k, v in m.groupdict().items() if v is not None}
            if alias is not None and alias.args is not None:
                args = {k: str(v).format(**args) for k, v in alias.args.items()}
            return family, i, args, (alias.id if alias is not None else None)
    return None


def parse_with(fs, text):
    """The first primitive template that matches wins, then the first alias (its request carries `alias`); otherwise the generic
    parser for the generic families the table keeps (ValueError when nothing accepts, or the generic family is not in the set)."""
    hand = None
    m = F._HAND_RE.search(" ".join(text.strip().split()).rstrip("."))
    if m:
        hand = m.group(1).lower()
    hit = match(fs, text)
    if hit is not None:
        family, _, args, alias = hit
        return F.ActionRequest(text=text, family=family, args=args, hand=hand, alias=alias)
    req = F.parse_action(text)
    if req.family not in {f.id for f in fs.families if f.generic}:
        raise ValueError(f"not an action sentence of the {fs.device} set: {text!r} ({req.family} is not one of its families)")
    return req
