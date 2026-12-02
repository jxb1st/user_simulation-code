"""Referring expressions → entities (ACTION_SPACE.md Sec. 4). A phrase is parsed into a head (category word or printed
label), modifiers (spatial, ordinal, attribute) and post-relations ("of X", "controlling X", "labeled X", "next to X",
"in my hand", "nearest to me", "I just opened", "in the top-left of the image"), then resolved on the current scene graph
in the right frame. Ties are ambiguous, zero matches are not found; nothing is dropped to force a match."""
import re
from dataclasses import dataclass, field

import numpy as np

DETERMINERS = ("the", "a", "an", "that", "this", "my", "its", "your", "our")
SPATIAL = {                                       # word → (axis, sign) ; axis x = right, y = back/far, z = up
    "left": ("x", -1), "right": ("x", 1), "top": ("z", 1), "upper": ("z", 1), "high": ("z", 1), "bottom": ("z", -1), "lower": ("z", -1),
    "front": ("y", -1), "rear": ("y", 1), "back": ("y", 1), "far": ("y", 1), "near": ("y", -1),
}
SUPERLATIVE = {"leftmost": ("x", -1), "rightmost": ("x", 1), "topmost": ("z", 1), "uppermost": ("z", 1), "bottommost": ("z", -1), "lowest": ("z", -1),
               "highest": ("z", 1), "nearest": ("near", 0), "closest": ("near", 0), "farthest": ("far", 0), "furthest": ("far", 0),
               "biggest": ("big", 0), "largest": ("big", 0), "smallest": ("small", 0)}
ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "last": -1, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
ATTRIBUTE = {"open": ("state", "open"), "closed": ("state", "closed"), "empty": ("state", "empty"), "full": ("state", "full"),
             "big": ("size", 1), "large": ("size", 1), "small": ("size", -1), "little": ("size", -1)}
MIDDLE = ("middle", "centre", "center", "central")
TIE_M = 0.02                                       # positions closer than this are equal → ambiguous


@dataclass
class RefExpr:
    text: str
    head: str = ""
    kind_hint: str = None          # from the head word: control | part | object | region | device | display
    mods: list = field(default_factory=list)        # [("spatial", axis, sign) | ("super", key, sign) | ("ordinal", n, axis, sign) | ("attr", k, v) | ("middle",)]
    posts: list = field(default_factory=list)       # [(relation, inner RefExpr | text)]
    row: int = None                 # "top row", "second row"
    frame: str = None               # image | actor | device | object | history


@dataclass
class Grounding:
    phrase: str
    ok: bool
    entity: object = None
    candidates: list = field(default_factory=list)
    reason: str = ""
    frame: str = None

    def as_record(self):
        return {"phrase": self.phrase, "ok": self.ok, "entity": self.entity.id if self.entity else None,
                "candidates": [c.id for c in self.candidates], "reason": self.reason, "frame": self.frame}


# ---------------------------------------------------------------- parsing
_POST_RE = re.compile(r"\s+(of|controlling|for|labeled|labelled|next to|beside|behind|in front of|to the left of|left of|to the right of|right of|"
                      r"below|under|underneath|beneath|above|over|on top of|on|in|inside|at)\s+")
_HISTORY_RE = re.compile(r"\b(?:i|you)\s+(?:just\s+)?(opened|closed|pressed|turned|moved|picked up|placed|put down|used|touched|set)\b|\bjust now\b|\bfrom before\b|\bfrom just now\b")


def parse_ref(text):
    t = " ".join(text.strip().lower().replace("’", "'").split())
    t = t.rstrip(".,;")
    ref = RefExpr(text=text)
    # history references
    if t in ("it", "that", "that one", "the same", "the same one", "this one", "the one"):
        ref.frame = "history"; ref.head = "it"
        return ref
    m = _HISTORY_RE.search(t)
    if m:
        ref.frame = "history"
        ref.posts.append(("history", m.group(1) or "any"))
        t = _HISTORY_RE.sub("", t)
        t = re.sub(r"\b(the one|the one that|the one which|that|which|the thing)\b", "", t).strip()
    # held / actor / image posts
    m = re.search(r"\bin my (left |right )?hand\b", t)
    if m:
        ref.posts.append(("held", (m.group(1) or "").strip() or "any")); t = t[:m.start()].strip() + " " + t[m.end():].strip()
    m = re.search(r"\b(nearest|closest) to me\b", t)
    if m:
        ref.mods.append(("super", "near", 0)); ref.frame = ref.frame or "actor"; t = (t[:m.start()] + t[m.end():]).strip()
    m = re.search(r"\b(farthest|furthest) from me\b", t)
    if m:
        ref.mods.append(("super", "far", 0)); ref.frame = ref.frame or "actor"; t = (t[:m.start()] + t[m.end():]).strip()
    m = re.search(r"\bon my (left|right)\b|\bto my (left|right)\b", t)
    if m:
        side = m.group(1) or m.group(2)
        ref.posts.append(("actor_side", side)); t = (t[:m.start()] + t[m.end():]).strip()
    m = re.search(r"\bin (?:the )?(top|upper|bottom|lower|left|right|centre|center|middle)(?:[- ](left|right|top|bottom))? (?:corner |part |half |side )?of (?:the )?(image|picture|view|screen|frame)\b", t)
    if m:
        ref.frame = "image"
        words = [m.group(1)] + ([m.group(2)] if m.group(2) else [])
        ref.posts.append(("image", words)); t = (t[:m.start()] + t[m.end():]).strip()
    # row words ("in the top row", "second row") are a filter, not a relation
    m = re.search(r"\b(?:in |of |on )?(?:the )?(top|upper|first|second|third|fourth|bottom|lower|last|middle) row\b", t)
    if m:
        w = m.group(1)
        ref.row = {"top": 0, "upper": 0, "first": 0, "second": 1, "third": 2, "fourth": 3, "bottom": -1, "lower": -1, "last": -1, "middle": "mid"}[w]
        t = (t[:m.start()] + " " + t[m.end():]).strip()
    # relation posts: split at the first relation word (the inner phrase is everything after it)
    m = _POST_RE.search(" " + t + " ")
    if m:
        head_part = (" " + t + " ")[:m.start()].strip()
        inner = (" " + t + " ")[m.end():].strip()
        rel = m.group(1)
        if rel in ("labeled", "labelled"):
            ref.posts.append(("label", inner.strip("'\"")))
        else:
            ref.posts.append((rel, parse_ref(inner)))
        t = head_part
    # ordinal "second from the left / top"
    m = re.search(r"\b(first|second|third|fourth|fifth|sixth|last|1st|2nd|3rd|4th)\s+(?:(one|[a-z][\w -]*?)\s+)?from the (left|right|top|bottom|front|back|rear)\b", t)
    if m:
        axis, sign = SPATIAL[m.group(3)] if m.group(3) != "rear" else ("y", 1)
        ref.mods.append(("ordinal", ORDINAL[m.group(1)], axis, sign))
        mid = m.group(2) if m.group(2) and m.group(2) != "one" else ""
        t = (t[:m.start()] + " " + mid + " " + t[m.end():]).strip()
    words = [w for w in re.split(r"[\s]+", t) if w]
    words = [w for w in words if w not in DETERMINERS]
    # leading modifiers
    head_words = []
    for w in words:
        wl = w.strip("-,")
        parts = wl.split("-")
        if wl in SUPERLATIVE:
            k, s = SUPERLATIVE[wl]; ref.mods.append(("super", k, s)); continue
        if wl in MIDDLE:
            ref.mods.append(("middle",)); continue
        if wl in ORDINAL and not head_words:
            ref.mods.append(("ordinal", ORDINAL[wl], "x", -1)); continue
        if wl in ATTRIBUTE and not head_words:
            ref.mods.append(("attr", *ATTRIBUTE[wl])); continue
        if all(p in SPATIAL for p in parts) and not head_words and not (len(parts) == 1 and parts[0] in ("back",) and len(words) == 1):
            # a spatial word is a modifier only when followed by a head ("front-left zone", "left knob"); "front-left zone" keeps both
            for p in parts:
                ref.mods.append(("spatial", *SPATIAL[p]))
            continue
        head_words.append(wl)
    ref.head = " ".join(head_words).strip()
    # "front-left zone" names an entity directly: keep the compound as an alternative head
    spatial_words = [m for m in ref.mods if m[0] == "spatial"]
    if spatial_words and ref.head:
        compound = "-".join({"x": {-1: "left", 1: "right"}, "y": {-1: "front", 1: "rear"}, "z": {1: "top", -1: "bottom"}}[a][s] for _, a, s in
                            sorted(spatial_words, key=lambda m: ("yzx".index(m[1]) if m[1] in "yzx" else 9)))
        ref.mods.append(("compound_head", f"{compound} {ref.head}"))
    return ref


# ---------------------------------------------------------------- resolution
class Grounder:
    def __init__(self, graph):
        self.g = graph

    def ground(self, phrase, state, kinds=None):
        ref = parse_ref(phrase) if isinstance(phrase, str) else phrase
        try:
            res = self._resolve(ref, state, kinds)
        except _GroundError as e:
            return Grounding(ref.text, False, reason=str(e), candidates=e.candidates, frame=ref.frame)
        if len(res) == 1:
            return Grounding(ref.text, True, entity=res[0], candidates=res, frame=ref.frame)
        if not res:
            return Grounding(ref.text, False, reason="target_not_found", frame=ref.frame)
        return Grounding(ref.text, False, candidates=sorted(res, key=lambda e: e.id), reason="ambiguous_reference", frame=ref.frame)

    # -- candidate generation
    def _matches_head(self, e, head):
        if not head:
            return True
        names = e.names
        if head in names:
            return 2
        for n in names:
            if n.endswith(" " + head) or head.endswith(" " + n):      # "key" names "start key"; "start key" names "start"
                return 1
        return 0

    def _resolve(self, ref, state, kinds):
        g = self.g
        pool = [e for e in g.entities if (kinds is None or e.kind in kinds)]
        if ref.frame == "history" and ref.head == "it":
            last = [h for h in state.history if (kinds is None or h["kind"] in kinds)]
            if not last:
                raise _GroundError("target_not_found (nothing in the history yet)")
            return [g.by_id[last[-1]["entity"]]]
        head = ref.head
        compound = next((m[1] for m in ref.mods if m[0] == "compound_head"), None)
        cands = []
        if compound:
            cands = [e for e in pool if self._matches_head(e, compound) == 2]
        used_compound = bool(cands)
        if not cands:
            scored = [(self._matches_head(e, head), e) for e in pool]
            best = max((s for s, _ in scored), default=0)
            if best == 0:
                raise _GroundError(f"target_not_found (no entity named {head!r})")
            cands = [e for s, e in scored if s == best]
        # posts
        for rel, arg in ref.posts:
            cands = self._apply_post(rel, arg, cands, state)
            if not cands:
                raise _GroundError(f"target_not_found (nothing satisfies '{rel}')")
        # row
        if ref.row is not None:
            rows = sorted({e.row for e in cands if e.row is not None})
            if not rows:
                raise _GroundError("target_not_found (no panel rows for these entities)")
            want = rows[-1] if ref.row == -1 else (rows[len(rows) // 2] if ref.row == "mid" else rows[min(ref.row, len(rows) - 1)])
            cands = [e for e in cands if e.row == want]
        # modifiers (skipped when the compound head already named the entity, e.g. "front-left zone")
        mods = [m for m in ref.mods if m[0] != "compound_head"]
        if used_compound:
            mods = [m for m in mods if m[0] != "spatial"]
        for m in mods:
            cands = self._apply_mod(m, cands, ref, state)
            if not cands:
                raise _GroundError(f"target_not_found (no entity is {m[1] if len(m) > 1 else m[0]})")
        return cands

    # -- posts
    def _apply_post(self, rel, arg, cands, state):
        g = self.g
        if rel == "history":
            kinds = {e.kind for e in cands}
            ids = [h["entity"] for h in state.history if h["kind"] in kinds and (arg == "any" or h["action"].startswith(arg[:4]))]
            return [e for e in cands if e.id in ids] if ids else []
        if rel == "held":
            held = state.held if arg == "any" else {h: o for h, o in state.held.items() if h == arg}
            return [e for e in cands if e.id in held.values()]
        if rel == "actor_side":
            sign = -1 if arg == "left" else 1
            return [e for e in cands if np.sign(g.actor_xyz(e.pos)[0]) == sign and abs(g.actor_xyz(e.pos)[0]) > TIE_M]
        if rel == "image":
            words = arg
            out = []
            for e in cands:
                uv = g.image_uv(e.pos)
                if uv is None:
                    continue
                ok = True
                for w in words:
                    if w in ("top", "upper"): ok &= uv[1] > 0.0
                    elif w in ("bottom", "lower"): ok &= uv[1] < 0.0
                    elif w == "left": ok &= uv[0] < 0.0
                    elif w == "right": ok &= uv[0] > 0.0
                    elif w in ("centre", "center", "middle"): ok &= abs(uv[0]) < 0.17 and abs(uv[1]) < 0.17
                if ok:
                    out.append(e)
            if len(out) > 1 and any(w in ("top", "upper", "bottom", "lower", "left", "right") for w in words):
                # the most extreme toward that corner / side
                corner = np.array([sum(1 if w == "right" else -1 if w == "left" else 0 for w in words), sum(1 if w in ("top", "upper") else -1 if w in ("bottom", "lower") else 0 for w in words)], float)
                scores = [float(np.dot(g.image_uv(e.pos), corner)) for e in out]
                best = max(scores)
                out = [e for e, s in zip(out, scores) if best - s < 0.02]
            return out
        if rel == "label":
            text = arg.lower()
            return [e for e in cands if e.label and (text == e.label.lower() or text in [n for n in e.names])]
        # relations with an inner reference: "controlling X" / "for X" name a zone; spatial relations prefer parts, controls,
        # objects and regions over the device itself ("the key below Microwave" means the key, not the appliance)
        if rel in ("controlling", "for"):
            inner = self.ground(arg, state, ("region",))
        else:
            inner = self.ground(arg, state, ("control", "part", "object", "region"))
            if not inner.ok and inner.reason.startswith("target_not_found"):
                inner = self.ground(arg, state, None)
        if not inner.ok:
            raise _GroundError(f"{inner.reason} for '{arg.text}'", inner.candidates)
        ie = inner.entity
        if rel in ("of", "for"):
            if ie.kind == "device":
                return [e for e in cands if e.device == ie.id]
            if ie.kind == "region" and rel == "for":
                return [e for e in cands if e.control.get("zone") == ie.id]
            return [e for e in cands if e.device == ie.device or e.id == ie.id]
        if rel == "controlling":
            return [e for e in cands if e.control.get("zone") == ie.id]
        rel_xyz = (lambda e: g.device_xyz(e.pos)) if ie.device and ie.kind != "object" else (lambda e: g.actor_xyz(e.pos))
        ref_xyz = rel_xyz(ie)
        def side(e, axis, sign, tol=TIE_M):
            return sign * (rel_xyz(e)[axis] - ref_xyz[axis]) > tol
        def nearest_in(out, axis):
            # among panel controls a directional relation means the adjacent one (same row for left/right, same column for above/below)
            if ie.kind == "control" and len(out) > 1:
                same = [e for e in out if (e.row == ie.row if axis == 0 else e.col == ie.col)]
                out = same or out
                d = [abs(rel_xyz(e)[axis] - ref_xyz[axis]) for e in out]
                out = [e for e, x in zip(out, d) if x - min(d) <= TIE_M]
            return out
        if rel in ("left of", "to the left of"):
            return nearest_in([e for e in cands if e is not ie and side(e, 0, -1)], 0)
        if rel in ("right of", "to the right of"):
            return nearest_in([e for e in cands if e is not ie and side(e, 0, 1)], 0)
        if rel in ("below", "under", "underneath", "beneath"):
            if ie.kind in ("control",):
                return nearest_in([e for e in cands if e is not ie and side(e, 2, -1) and abs(rel_xyz(e)[0] - ref_xyz[0]) < 0.03], 2)
            return [e for e in cands if e is not ie and side(e, 2, -1) and np.linalg.norm((e.pos - ie.pos)[:2]) < 0.2]
        if rel in ("above", "over", "on top of"):
            return nearest_in([e for e in cands if e is not ie and side(e, 2, 1) and abs(rel_xyz(e)[0] - ref_xyz[0]) < 0.03], 2)
        if rel in ("behind",):
            return [e for e in cands if e is not ie and side(e, 1, 1)]
        if rel in ("in front of",):
            return [e for e in cands if e is not ie and side(e, 1, -1)]
        if rel in ("next to", "beside"):
            return [e for e in cands if e is not ie and 0 < np.linalg.norm(e.pos - ie.pos) < 0.25]
        if rel in ("on", "in", "inside", "at"):
            if ie.kind == "region" and ie.extra.get("support"):        # the pan on the counter: inside the support's footprint, on its top
                hs = ie.extra["half_size"]
                return [e for e in cands if e is not ie and abs(state.pos(e)[0] - ie.pos[0]) <= hs[0] + 0.05 and abs(state.pos(e)[1] - ie.pos[1]) <= hs[1] + 0.05
                        and abs(state.pos(e)[2] - ie.extra["top"]) < 0.06]
            if ie.kind == "region":                                   # the pot on the front-left zone
                return [e for e in cands if e is not ie and np.linalg.norm((state.pos(e) - ie.pos)[:2]) < 0.14]
            if ie.kind == "object":                                   # the lid on the pot
                return [e for e in cands if e is not ie and np.linalg.norm((state.pos(e) - state.pos(ie))[:2]) < 0.12]
            if ie.kind == "device":                                   # the keys on the microwave
                return [e for e in cands if e.device == ie.id]
            return [e for e in cands if e is not ie and np.linalg.norm(e.pos - ie.pos) < 0.25]
        raise _GroundError(f"unsupported relation '{rel}'")

    # -- modifiers
    def _apply_mod(self, m, cands, ref, state):
        g = self.g
        kind = m[0]
        if len(cands) <= 1 and kind not in ("attr",):
            return cands
        on_device = all(e.device for e in cands) and all(e.kind != "object" for e in cands)
        xyz = (lambda e: g.device_xyz(state.pos(e))) if on_device else (lambda e: g.actor_xyz(state.pos(e)))
        ax = {"x": 0, "y": 1, "z": 2}
        if kind == "spatial":
            _, axis, sign = m
            spatials = [x for x in ref.mods if x[0] == "spatial"]
            if len(spatials) >= 2:
                # a corner ("top-left", "front-right"): the extreme along each axis in turn, vertical/depth first, then lateral
                if m is not spatials[0]:
                    return cands                                   # handled once, on the first spatial modifier
                out = cands
                for _, a, sg in sorted(spatials, key=lambda x: {"z": 0, "y": 1, "x": 2}[x[1]]):
                    vals = [sg * xyz(e)[ax[a]] for e in out]
                    best = max(vals)
                    out = [e for e, v in zip(out, vals) if best - v <= TIE_M]
                return out
            vals = [sign * xyz(e)[ax[axis]] for e in cands]
            med = float(np.median(vals))
            out = [e for e, v in zip(cands, vals) if v > med + TIE_M / 2] or [e for e, v in zip(cands, vals) if v >= max(vals) - TIE_M]
            return out
        if kind == "super":
            _, key, sign = m
            if key in ("near", "far"):
                d = [float(np.linalg.norm((state.pos(e) - g.actor_pos)[:2])) for e in cands]
                best = min(d) if key == "near" else max(d)
                return [e for e, v in zip(cands, d) if abs(v - best) <= TIE_M]
            if key in ("big", "small"):
                v = [e.extra.get("volume", 0.0) for e in cands]
                best = max(v) if key == "big" else min(v)
                return [e for e, x in zip(cands, v) if abs(x - best) < 1e-6]
            vals = [sign * xyz(e)[ax[key]] for e in cands]
            best = max(vals)
            return [e for e, v in zip(cands, vals) if best - v <= TIE_M]
        if kind == "ordinal":
            _, n, axis, sign = m
            order = sorted(cands, key=lambda e: -sign * xyz(e)[ax[axis]])        # sign -1 (from the left): ascending x
            if n == -1:
                return [order[-1]]
            if n > len(order):
                return []
            return [order[n - 1]]
        if kind == "middle":
            vals = [xyz(e)[0] for e in cands]
            mid = (max(vals) + min(vals)) / 2
            d = [abs(v - mid) for v in vals]
            return [e for e, x in zip(cands, d) if x - min(d) <= TIE_M]
        if kind == "attr":
            _, k, v = m
            if k == "state" and v in ("open", "closed"):
                out = []
                for e in cands:
                    if e.kind != "part":
                        continue
                    q = state.joints.get(e.part, 0.0)
                    frac = abs(q - e.control["closed"]) / max(abs(e.control["open"] - e.control["closed"]), 1e-9)
                    if (v == "open") == (frac > 0.05):
                        out.append(e)
                return out
            if k == "size":
                vols = [e.extra.get("volume", 0.0) for e in cands]
                best = max(vols) if v > 0 else min(vols)
                return [e for e, x in zip(cands, vols) if abs(x - best) < 1e-6]
            return cands
        return cands


class _GroundError(Exception):
    def __init__(self, msg, candidates=None):
        super().__init__(msg)
        self.candidates = candidates or []
