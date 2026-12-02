"""LLM-based grounding, as in Interactive Visual Gym (Sec. 3.1): a referring expression is resolved to one entity id by a
language model that reads this scene's entity list (names, printed labels, panel rows and columns, positions relative
to the person, where objects are now) and the interaction history. Only the reference is decided by the model; the
command grammar, the quantities, the preconditions and the device logic stay rule-based.

    client = GeminiClient("gemini-…")                      # key from GOOGLE_API_KEY or ~/.config/gemini/api_key
    G = LLMGrounder(graph, client, cache_path=..., reference=True)
    G.ground("the key under Auto Cook", state, ("control",))   # → Grounding, like grounding.Grounder.ground

`reference=True` also runs the rule-based Grounder on every phrase and records whether the two agree (G.log: one record per
call with the phrase, the exact prompt, the raw answer, both resolutions and `agree`), which is how the model's grounding
accuracy is measured against the deterministic reference (`program.ground_eval`, `semantic ground-eval`). Answers are cached by prompt hash
so a replayed program costs no new calls. Any API failure or malformed answer raises; nothing falls back silently.
"""
import hashlib
import json
import os
import re
from pathlib import Path

import numpy as np

from device_video.semantic.action_space import display_name, place_phrase
from device_video.semantic.grounding import Grounder, Grounding

KEY_FILE = Path.home() / ".config" / "gemini" / "api_key"


class GroundingModelError(RuntimeError):
    """The grounding model's answer is unusable (not JSON, unknown ids): the session stops instead of guessing."""

PROMPT = """You are the grounding module of a simulator. A person stands in front of the {device}. Resolve the referring expression
below to exactly one entity id from the list, using the entity names, printed labels, panel rows and columns, positions
relative to the person, where objects are now, and the interaction history.

Expression: "{phrase}"
Allowed kinds: {kinds}

Entities, one per line (id | kind | name | details):
{entities}

History, most recent last: {history}
Hands: {hands}

Rules: "it" and "the X I just <verb>ed" refer to the history. Positions are centimetres from the person: x grows to the
person's right, z grows upward. On a panel, a directional relation means the adjacent key only: "under X" / "below X" is
the one key in the next row down in the same column (never a key two or more rows down), "above X" the next row up,
"right of X" / "left of X" the next key to the right / left in the same row, "next to X" any adjacent key; "leftmost" is
the smallest x, "top" the largest z. If exactly one entity fits, answer it. If several fit equally, answer null and list
them as candidates. If none fits, answer null with no candidates. Never invent an id.

Answer with JSON only: {{"entity": "<id or null>", "candidates": ["<id>", ...], "reason": "<a few words>"}}"""


def read_key(api_key=None):
    key = api_key or os.environ.get("GOOGLE_API_KEY")
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        raise RuntimeError(f"no Gemini API key: set GOOGLE_API_KEY or write the key to {KEY_FILE}")
    return key


class GeminiClient:
    """One Gemini model behind `complete(prompt) -> text` (JSON mode, temperature 0)."""

    def __init__(self, model, api_key=None):
        from google import genai
        self.model = model
        self.client = genai.Client(api_key=read_key(api_key))

    def complete(self, prompt):
        r = self.client.models.generate_content(model=self.model, contents=prompt,
                                                config={"temperature": 0, "response_mime_type": "application/json"})
        if not r.text:
            raise RuntimeError(f"{self.model}: empty answer")
        return r.text

    def list_models(self):
        return [m.name for m in self.client.models.list()]


class LLMGrounder:
    def __init__(self, graph, client, cache_path=None, reference=True):
        self.g = graph
        self.client = client
        self.model = getattr(client, "model", type(client).__name__)
        self.rules = Grounder(graph) if reference else None
        self.cache_path = Path(cache_path) if cache_path else None
        self.cache = json.loads(self.cache_path.read_text()) if self.cache_path and self.cache_path.exists() else {}
        self.log = []               # one record per call: phrase, kinds, the model's answer, the reference's answer, agree
        self.calls = 0              # answers that were not in the cache

    # ---- the interface the Expander uses
    def ground(self, phrase, state, kinds=None):
        kinds_t = tuple(kinds) if kinds else None
        pool = [e for e in self.g.entities if kinds_t is None or e.kind in kinds_t]
        prompt = self.prompt(phrase, state, pool, kinds_t)
        key = hashlib.sha1(f"{self.model}\n{prompt}".encode()).hexdigest()
        cached = key in self.cache
        if cached:
            text = self.cache[key]
        else:
            text = self.client.complete(prompt)
            self.calls += 1
            self.cache[key] = text
            self._save()
        ans = parse_answer(text)
        ids = {e.id for e in pool}
        bad = [x for x in [ans["entity"]] + ans["candidates"] if x is not None and x not in ids]
        if bad:
            raise GroundingModelError(f"grounding model named unknown entities {bad} for {phrase!r} (answer {text!r})")
        cands = [self.g.by_id[c] for c in ans["candidates"]]
        if ans["entity"]:
            res = Grounding(phrase, True, entity=self.g.by_id[ans["entity"]], candidates=cands or [self.g.by_id[ans["entity"]]], frame="llm")
        elif cands:
            res = Grounding(phrase, False, candidates=sorted(cands, key=lambda e: e.id), reason="ambiguous_reference", frame="llm")
        else:
            res = Grounding(phrase, False, reason="target_not_found", frame="llm")
        rec = {"phrase": phrase, "kinds": list(kinds_t) if kinds_t else None, "model": self.model, "cached": cached,
               "llm": {"entity": ans["entity"], "name": self._name(ans["entity"]), "candidates": ans["candidates"], "reason": ans["reason"]},
               "prompt": prompt, "answer": text}
        if self.rules is not None:
            ref = self.rules.ground(phrase, state, kinds)
            rid = ref.entity.id if ref.entity else None
            rec["rules"] = {"entity": rid, "name": self._name(rid), "candidates": [c.id for c in ref.candidates], "reason": ref.reason}
            rec["agree"] = (ans["entity"] == rec["rules"]["entity"]) and (bool(ans["entity"]) or sorted(ans["candidates"]) == sorted(rec["rules"]["candidates"]))
        self.log.append(rec)
        return res

    # ---- the prompt
    def prompt(self, phrase, state, pool, kinds):
        g = self.g
        origin = (g.shoulders["left"] + g.shoulders["right"]) / 2
        lines = []
        for e in pool:
            d = []
            if e.label:
                d.append(f'label "{e.label}"')
            if e.kind == "control":
                d.append(e.control.get("type", "control"))
                if e.row is not None:
                    d.append(f"row {e.row + 1} col {e.col + 1}")
            if e.kind == "object":
                d.append("now " + place_phrase(g, state.obj_at.get(e.id)))
            if e.kind == "region":
                d.append("a place")
            p = np.asarray(e.pos, float) - origin
            d.append(f"x {p[0] * 100:+.0f} z {p[2] * 100:+.0f}")
            lines.append(f"{e.id} | {e.kind} | {display_name(g, e)} | " + ", ".join(d))
        hist = [f"{h['action']} {h['entity']}" for h in state.history[-5:]]
        hands = [f"{hand} hand holds {obj}" for hand, obj in state.held.items()]
        return PROMPT.format(device=display_name(g, g.by_id[g.device_id]) if g.device_id in g.by_id else g.device_id,
                             phrase=phrase, kinds=", ".join(kinds) if kinds else "any",
                             entities="\n".join(lines), history="; ".join(hist) or "nothing yet", hands="; ".join(hands) or "empty")

    def _name(self, eid):
        return display_name(self.g, self.g.by_id[eid]) if eid else None

    def _save(self):
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, indent=0))

    def summary(self):
        n = len(self.log)
        agree = sum(1 for r in self.log if r.get("agree"))
        return {"model": self.model, "phrases": n, "api_calls": self.calls,
                "agree_with_rules": agree if self.rules is not None else None,
                "disagreements": [r for r in self.log if self.rules is not None and not r.get("agree")]}


def parse_answer(text):
    """The model's JSON → {"entity": id|None, "candidates": [ids], "reason": str}; raises on anything else."""
    t = text.strip()
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        raise GroundingModelError(f"grounding model did not answer JSON: {text!r}")
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise GroundingModelError(f"grounding model answered malformed JSON: {text!r} ({e})")
    ent = obj.get("entity")
    if ent in ("null", "", "none", "None"):
        ent = None
    if ent is not None and not isinstance(ent, str):
        raise GroundingModelError(f"grounding model: entity must be a string or null, got {ent!r}")
    cands = obj.get("candidates") or []
    if not isinstance(cands, list) or not all(isinstance(c, str) for c in cands):
        raise GroundingModelError(f"grounding model: candidates must be a list of ids, got {cands!r}")
    return {"entity": ent, "candidates": cands, "reason": str(obj.get("reason", ""))}
