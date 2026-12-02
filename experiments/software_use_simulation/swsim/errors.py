"""The novice-error catalogue: config/errors/blender.yaml → ErrorSpec; `apply` edits a sentence list, `spec` is what FakeUser.inject
(and step 2's harness) takes."""
from dataclasses import dataclass

import yaml

from swsim.paths import CONFIG_DIR


@dataclass
class ErrorSpec:
    id: str
    program: str
    kind: str                 # drop | replace
    match: str
    replacement: str | None
    symptom: str
    words: str
    sessions: list
    visible: bool


def load_errors(path=None):
    path = CONFIG_DIR / "errors" / "blender.yaml" if path is None else path
    doc = yaml.safe_load(path.read_text())
    out, seen = [], set()
    for e in doc["errors"]:
        if e["id"] in seen:
            raise ValueError(f"{path.name}: error {e['id']!r} twice")
        seen.add(e["id"])
        if e["kind"] not in ("drop", "replace"):
            raise ValueError(f"{path.name}: {e['id']}: kind must be drop or replace")
        if e["kind"] == "replace" and not e.get("with"):
            raise ValueError(f"{path.name}: {e['id']}: replace needs `with`")
        out.append(ErrorSpec(id=e["id"], program=e["program"], kind=e["kind"], match=e["match"], replacement=e.get("with"), symptom=e["symptom"],
                             words=e["words"], sessions=list(e["sessions"]), visible=bool(e["visible"])))
    return out


def apply(err, sentences):
    """(the edited list, how many sentences changed): the first sentence containing `match` is dropped or replaced."""
    out = list(sentences)
    k = next((i for i, s in enumerate(out) if err.match in s), None)
    if k is None:
        return out, 0
    if err.kind == "drop":
        del out[k]
    else:
        out[k] = err.replacement
    return out, 1


def spec(err):
    d = {"kind": err.kind, "match": err.match}
    if err.kind == "replace":
        d["with"] = err.replacement
    return d


def by_program(errs):
    out = {}
    for e in errs:
        out.setdefault(e.program, []).append(e)
    return out
