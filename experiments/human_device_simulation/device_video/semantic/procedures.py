"""Procedures (minimal-actions design 2026-10-21, Part C): `config/procedures/<device>.yaml` = named lists of primitive / alias
sentences with {param} substitution. A program step `{proc: <id>, args: {...}, times: n}` is expanded to those sentences when the
program is loaded (program.load_program), so the session, the expander and the device logic see primitives only; each expanded
sentence keeps its provenance ({proc, args, k, n, repeat}) into the record and the coverage json. Procedures do not nest."""
import re
from dataclasses import dataclass

import yaml

from device_video.paths import CONFIG_DIR
from device_video.semantic.family_set import load_set, parse_with

_PARAM_RE = re.compile(r"{(\w+)}")


@dataclass
class Procedure:
    id: str
    params: dict            # param name → slot type (documentation; the value is substituted verbatim)
    words: str              # the sentence the corpus doc prints for it ("preheat {cup}")
    steps: list             # primitive / alias sentences with {param}
    example_args: dict      # one value per param: the steps are parsed with them at load


def load_procedures(device_id, path=None):
    """The device's procedures by id. Raises ValueError when a step is itself a procedure (no nesting), names a {param} the entry
    does not declare, lacks an example value, or does not parse against the device's family set with the example values."""
    path = CONFIG_DIR / "procedures" / f"{device_id}.yaml" if path is None else path
    doc = yaml.safe_load(path.read_text())
    fs = load_set(device_id)
    out = {}
    for e in doc["procedures"]:
        pid = e["id"]
        if pid in out:
            raise ValueError(f"{path.name}: procedure {pid!r} twice")
        params = e.get("params") or {}
        example = e.get("example_args") or {}
        if set(example) != set(params):
            raise ValueError(f"{path.name}: procedure {pid!r}: example_args must give exactly its params {sorted(params)}, got {sorted(example)}")
        steps = e["steps"]
        for k, s in enumerate(steps, 1):
            if not isinstance(s, str):
                raise ValueError(f"{path.name}: procedure {pid!r} step {k} is not a sentence: procedures do not nest")
            unknown = sorted(set(_PARAM_RE.findall(s)) - set(params))
            if unknown:
                raise ValueError(f"{path.name}: procedure {pid!r} step {k} uses {unknown}, not among its params {sorted(params)}")
            if fs is not None:
                try:
                    parse_with(fs, s.format(**example))
                except ValueError as err:
                    raise ValueError(f"{path.name}: procedure {pid!r} step {k} does not parse: {err}") from err
        out[pid] = Procedure(id=pid, params=dict(params), words=e["words"], steps=list(steps), example_args=dict(example))
    return out


def expand_actions(actions, procs):
    """(sentences, provenance) of a program's actions: a str or {action: str} passes through (provenance None); {proc, args, times}
    becomes the procedure's steps with the args substituted, `times` times, each with {proc, args, k, n, repeat}."""
    sentences, provenance = [], []
    for a in actions:
        if isinstance(a, str):
            sentences.append(a); provenance.append(None)
            continue
        if "action" in a:
            sentences.append(a["action"]); provenance.append(None)
            continue
        if "proc" not in a:
            raise ValueError(f"a program step is a sentence, {{action: …}} or {{proc: …}}, not {a!r}")
        pid = a["proc"]
        if pid not in procs:
            raise ValueError(f"unknown procedure {pid!r} (known: {', '.join(procs) or 'none'})")
        p = procs[pid]
        args = dict(a.get("args") or {})
        missing, extra = sorted(set(p.params) - set(args)), sorted(set(args) - set(p.params))
        if missing or extra:
            raise ValueError(f"procedure {pid!r} takes {sorted(p.params)}: missing {missing}, unknown {extra}")
        times = int(a.get("times", 1))
        if times < 1:
            raise ValueError(f"procedure {pid!r}: times must be ≥ 1, got {times}")
        for r in range(1, times + 1):
            for k, s in enumerate(p.steps, 1):
                sentences.append(s.format(**args))
                provenance.append({"proc": pid, "args": dict(args), "k": k, "n": len(p.steps), "repeat": r})
    return sentences, provenance
