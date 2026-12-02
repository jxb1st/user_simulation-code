"""Programs: `config/programs/<id>.yaml` = one task of the dataset as a list of sentences (procedures expanded at load) with an initial
.blend file, a names map (role → Blender object name, for binding `the donut`) and sub-goals over the scene graph."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from swsim import actions
from swsim.paths import ASSETS_DIR, CONFIG_DIR

PROGRAMS_DIR = CONFIG_DIR / "programs"


@dataclass
class Program:
    id: str
    software: str
    goal: str
    initial_file: Path
    task_source: dict
    names: dict
    sentences: list
    provenance: list
    subgoals_raw: list
    raw: dict = field(default_factory=dict, repr=False)


def list_programs():
    """Program ids in task order (task_source.task)."""
    rows = []
    for p in PROGRAMS_DIR.glob("*.yaml"):
        d = yaml.safe_load(p.read_text())
        rows.append((str(d["task_source"]["task"]), d["program_id"]))
    return [pid for _, pid in sorted(rows)]


def load_program(program_id, fs=None):
    path = PROGRAMS_DIR / f"{program_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"no program {program_id!r}: {path}")
    d = yaml.safe_load(path.read_text())
    if d["program_id"] != program_id:
        raise ValueError(f"{path.name}: program_id {d['program_id']!r} ≠ file name")
    fs = fs or actions.load_set()
    procs = actions.load_procedures(fs)
    sentences, provenance = actions.expand_actions(d["actions"], procs)
    for k, s in enumerate(sentences, 1):
        try:
            actions.parse(fs, s)
        except actions.Refusal as e:
            raise ValueError(f"{path.name}: step {k} {s!r} does not parse: {e.message}") from e
    init = ASSETS_DIR / d["initial_file"]
    if not init.exists():
        raise FileNotFoundError(f"{path.name}: initial file {init} is missing")
    sub = d.get("subgoals") or []
    ids = [sg["id"] for sg in sub]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate sub-goal ids")
    return Program(id=program_id, software=d["software"], goal=d["goal"], initial_file=init, task_source=dict(d["task_source"]),
                   names=dict(d.get("names") or {}), sentences=sentences, provenance=provenance, subgoals_raw=sub, raw=d)
