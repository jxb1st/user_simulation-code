"""The Blender action space: `config/families/blender.yaml` (primitives + aliases) and `config/procedures/blender.yaml`, read with the
device simulation's family_set / procedures code so the table the model reads and the sentences the simulation accepts cannot drift
apart. Blender's slot patterns are registered into family_set.SLOT_PATTERNS at import; the coffee machine's own names (count, dur, n,
on_off) are shared, nothing of its is overridden. Every family is `generic: false`: a sentence of any other shape is a Refusal."""
import re
from dataclasses import dataclass, field

import yaml

from device_video.semantic import family_set as FS
from device_video.semantic.procedures import Procedure, expand_actions, _PARAM_RE      # noqa: F401  (expand_actions re-exported)
from swsim.paths import CONFIG_DIR

SLOTS = {
    "object": r"(?:the |an? )?[a-z][a-z0-9 ._-]*?",
    "axis": r"[xyz]",
    "amount": r"-?\d+(?:\.\d+)?(?:\s*(?:m|cm|mm|degrees?|°|%|x))?",
    "primitive": r"torus|uv sphere|ico sphere|cube|plane|cylinder|circle|cone|monkey|grid",
    "modifier": r"subdivision surface|subdivision|solidify|geometry nodes|mirror|array|displace|bevel|shrinkwrap",
    "property": r"[a-z][a-z ]*?",
    "value": r"-?\d+(?:\.\d+)?(?:\s*(?:m|cm|mm|degrees?|%))?|on|off|true|false|[a-z][a-z ]*?",
    "color": r"red|orange|yellow|green|blue|purple|pink|brown|white|black|gr[ae]y|beige|chocolate|cream|#[0-9a-fA-F]{6}",
    "workspace": r"layout|modeling|sculpting|uv editing|texture paint|shading|animation|rendering|compositing|geometry nodes|scripting",
    "shading": r"solid|wireframe|material preview|material|rendered",
    "mode": r"object|edit|sculpt|weight paint|vertex paint",
    "frame": r"-?\d+",
    "node": r"distribute points on faces|instance on points|object info|realize instances|join geometry|random value|set material|collection info|group input|group output",
    "node2": r"distribute points on faces|instance on points|object info|realize instances|join geometry|random value|set material|collection info|group input|group output",
    "brush": r"inflate|grab|draw|smooth|clay strips|clay|crease|flatten|snake hook|elastic deform",
    "name": r"[A-Za-z][\w .-]*?",
    "half": r"top|bottom|upper|lower",
    "smoothflat": r"smooth|flat",
    "leftright": r"left|right",
    "updown": r"up|down",
    "inout": r"in|out",
}
for _k, _v in SLOTS.items():
    FS.SLOT_PATTERNS[_k] = _v                                   # new names only; the shared ones (count, dur, n, on_off) stay the coffee machine's

REFUSED = "not a sentence I know; use one of the listed forms"


@dataclass
class Parsed:
    text: str
    family: str
    args: dict = field(default_factory=dict)
    alias: str = None


class Refusal(ValueError):
    """The sentence has no listed shape: `.message` says so, `.forms` are the templates the user may use."""

    def __init__(self, message, forms):
        super().__init__(message)
        self.message = message
        self.forms = list(forms)


def load_set(path=None):
    """The Blender family set from our config dir (the device simulation's loader is bound to its own config dir)."""
    path = CONFIG_DIR / "families" / "blender.yaml" if path is None else path
    doc = yaml.safe_load(path.read_text())
    families = [FS._family(e) for e in doc["families"]]
    by_id = {f.id: f for f in families}
    if len(by_id) != len(families):
        raise ValueError(f"{path.name}: duplicate family ids")
    if any(f.generic for f in families):
        raise ValueError(f"{path.name}: every family must be generic: false (the generic parser is the coffee machine's)")
    aliases = [FS._alias(e, by_id, path.name) for e in doc.get("aliases", [])]
    by_alias = {a.id: a for a in aliases}
    if len(by_alias) != len(aliases) or set(by_alias) & set(by_id):
        raise ValueError(f"{path.name}: duplicate alias ids, or an alias named like a family")
    return FS.FamilySet(device="blender", families=families, by_id=by_id, slot_text=doc["slot_text"], aliases=aliases, by_alias=by_alias)


def forms(fs):
    """The templates a refusal points to: primitives in table order, then the aliases."""
    return [t for f in fs.families for t in f.templates] + [t for a in fs.aliases for t in a.templates]


def parse(fs, sentence):
    """Parsed(text, family, args, alias) of the first template that matches; Refusal otherwise."""
    text = " ".join(str(sentence).split())
    hit = FS.match(fs, text)
    if hit is None:
        raise Refusal(REFUSED, forms(fs))
    family, _, args, alias = hit
    return Parsed(text=text, family=family, args=args, alias=alias)


def load_procedures(fs, path=None):
    """The procedures by id; every step is parsed with the example args at load (ValueError names the step that does not)."""
    path = CONFIG_DIR / "procedures" / "blender.yaml" if path is None else path
    doc = yaml.safe_load(path.read_text())
    out = {}
    for e in doc["procedures"]:
        pid = e["id"]
        if pid in out:
            raise ValueError(f"{path.name}: procedure {pid!r} twice")
        params = e.get("params") or {}
        example = e.get("example_args") or {}
        if set(example) != set(params):
            raise ValueError(f"{path.name}: procedure {pid!r}: example_args must give exactly its params {sorted(params)}, got {sorted(example)}")
        for k, s in enumerate(e["steps"], 1):
            if not isinstance(s, str):
                raise ValueError(f"{path.name}: procedure {pid!r} step {k} is not a sentence: procedures do not nest")
            unknown = sorted(set(_PARAM_RE.findall(s)) - set(params))
            if unknown:
                raise ValueError(f"{path.name}: procedure {pid!r} step {k} uses {unknown}, not among its params {sorted(params)}")
            try:
                parse(fs, s.format(**example))
            except Refusal as err:
                raise ValueError(f"{path.name}: procedure {pid!r} step {k} does not parse: {s.format(**example)!r}") from err
        out[pid] = Procedure(id=pid, params=dict(params), words=e["words"], steps=list(e["steps"]), example_args=dict(example))
    return out


def slot_help(fs):
    """One line per slot for a prompt: `<axis>: x | y | z`."""
    return [f"<{k}>: {v}" for k, v in fs.slot_text.items()]
