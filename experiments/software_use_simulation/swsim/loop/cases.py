"""Cases and personas: config/cases.yaml (a task program + a hidden schedule of mistakes) and config/personas.yaml (the statement
bank, rendered with the reference protocol's card rules, as the coffee loop does)."""
import json
import math
from pathlib import Path

import yaml

from swsim import actions, errors as errors_mod, graph as G, programs
from swsim.loop import constants as C
from swsim.paths import CONFIG_DIR, outputs_dir

_LEVEL_NUM = {"low": 1, "medium": 2, "high": 3}
_INTERP = "Interpretation of this level (how a person at this level tends to think, talk and decide — a disposition, not a rule): "
_PRIVATE = "Not in the questionnaire: nobody asked you this — it is simply who you are, and the assistant does not know it."


def _bank():
    return yaml.safe_load((CONFIG_DIR / "personas.yaml").read_text())


def render_card(dials, bank):
    blocks = []
    for axis in ("skill", "trust"):
        lvl = dials[axis]
        blocks.append(f"AXIS: {bank['axis_title'][axis]} — level {_LEVEL_NUM[lvl]} of 3 ({lvl}).\n{_PRIVATE}\n{_INTERP}{bank['statements'][axis][lvl]}")
    for axis in ("speed", "alerting", "interruption"):
        n = int(dials[axis]); q = bank["questions"][axis]; opts = q["options"]
        blocks.append(f"AXIS: {bank['axis_title'][axis]} — level {n} of 3 ({opts[n]}).\n"
                      f"Questionnaire item you answered before the task: “{q['question']}”\n"
                      f"  options: " + " / ".join(f"{k} = {opts[k]}" for k in (1, 2, 3)) + "\n"
                      f"  your answer: {n} = “{opts[n]}” (the assistant is shown this answer)\n"
                      f"{_INTERP}{bank['statements'][axis][n]}")
    blocks.append(bank["common"])
    return "\n\n".join(blocks)


def render_assistant_block(dials, bank):
    lines = ["== USER PREFERENCES (this user filled a pre-task questionnaire; these are their answers) =="]
    for i, axis in enumerate(("speed", "alerting", "interruption"), 1):
        q = bank["questions"][axis]; opts = q["options"]
        lines += [f'{i}. "{q["question"]}"', "     " + " / ".join(opts[k] for k in (1, 2, 3)), f"   -> they chose: {opts[int(dials[axis])]}"]
    lines.append("You know nothing else about this user — their skill, and how far they will trust you, must be inferred from how they behave.")
    return "\n".join(lines)


def load_personas():
    bank = _bank()
    return {name: {**dials, "name": name, "card": render_card(dials, bank), "assistant_block": render_assistant_block(dials, bank)}
            for name, dials in bank["personas"].items()}


def abilities_of(persona):
    return {"high": "creative", "medium": "high", "low": "low"}[persona["skill"]]


def rules_text():
    return (CONFIG_DIR / "rules.txt").read_text().rstrip()


def tref_ticks(program):
    """The clean routine's length in ticks: the demo record when it exists, else a run on the fake server (the same plans)."""
    rec = outputs_dir() / "demos" / program.id / "record.json"
    if rec.exists():
        return int(json.loads(rec.read_text())["ticks"])
    from swsim.engine import SoftwareEngine
    from swsim.fakes import FakeBlender
    eng = SoftwareEngine(program, FakeBlender())
    for s in program.sentences:
        eng.issue(s)
        while eng.running is not None:
            eng.idle_tick()
    return int(eng.tick)


def list_cases():
    return list(yaml.safe_load((CONFIG_DIR / "cases.yaml").read_text()))


def load_case(name, fs=None):
    """{name, program_id, goal, actions, subgoals, names, events, tref_ticks, allowance_ticks, cap_ticks, prog}; every event checked:
    anchor and dropped sentence in the program, block sentences parse, catalogue id known, guard on the schema."""
    raw = yaml.safe_load((CONFIG_DIR / "cases.yaml").read_text())
    if name not in raw:
        raise KeyError(f"no case {name!r} (cases: {', '.join(raw)})")
    c = raw[name]
    fs = fs or actions.load_set()
    prog = programs.load_program(c["program"], fs)
    cat = {e.id: e for e in errors_mod.load_errors()}
    events = []
    for i, e in enumerate(c.get("events") or []):
        for key in ("after", "drop"):
            if e[key] not in prog.sentences:
                raise ValueError(f"case {name} event {i}: {key} {e[key]!r} is not a sentence of {prog.id}")
        for s in e["block"]:
            actions.parse(fs, s)
        if e["commit"] not in e["block"]:
            raise ValueError(f"case {name} event {i}: commit must be one of the block sentences")
        if e["err"] not in C.FLAGS:
            raise ValueError(f"case {name} event {i}: err {e['err']!r} is not one of {C.FLAGS}")
        if e.get("catalogue") and e["catalogue"] not in cat:
            raise ValueError(f"case {name} event {i}: catalogue entry {e['catalogue']!r} unknown")
        if e.get("guard"):
            g = dict(e["guard"])
            g["node"] = prog.names.get(g["node"], g["node"])
            e = {**e, "guard": g}
        events.append({"idx": i, **e})
    tref = tref_ticks(prog)
    allowance = int(c.get("allowance_ticks", C.ALLOWANCE_TICKS))
    return {"name": name, "program_id": prog.id, "goal": prog.goal, "actions": list(prog.sentences), "subgoals": prog.subgoals_raw, "names": prog.names,
            "events": events, "tref_ticks": tref, "allowance_ticks": allowance, "cap_ticks": 2 * (tref + allowance), "prog": prog}
