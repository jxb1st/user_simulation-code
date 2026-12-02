"""Cases and personas: config/cases.yaml (task + event schedule) and config/personas.yaml (IVG's statement bank, rendered with
IVG's human_card() / assistant_block() rules)."""
import math
from pathlib import Path

import yaml

from userloop import constants as C

HERE = Path(__file__).resolve().parent.parent
CONFIG = HERE / "config"
_LEVEL_NUM = {"low": 1, "medium": 2, "high": 3}
_INTERP = "Interpretation of this level (how a person at this level tends to think, talk and decide — a disposition, not a rule): "
_PRIVATE = "Not in the questionnaire: nobody asked you this — it is simply who you are, and the assistant does not know it."


def _bank():
    return yaml.safe_load((CONFIG / "personas.yaml").read_text())


def render_card(dials, bank):
    """IVG human_card(): one block per axis (skill, trust private; speed, alerting, interruption public), COMMON last."""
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
    """IVG assistant_block(): the three public answers, nothing about skill or trust."""
    lines = ["== USER PREFERENCES (this user filled a pre-task questionnaire; these are their answers) =="]
    for i, axis in enumerate(("speed", "alerting", "interruption"), 1):
        q = bank["questions"][axis]; opts = q["options"]
        lines += [f'{i}. "{q["question"]}"', "     " + " / ".join(opts[k] for k in (1, 2, 3)), f"   -> they chose: {opts[int(dials[axis])]}"]
    lines.append("You know nothing else about this user — their skill, and how far they will trust you, must be inferred from how they behave.")
    return "\n".join(lines)


def load_personas():
    bank = _bank()
    out = {}
    for name, dials in bank["personas"].items():
        out[name] = {**dials, "name": name, "card": render_card(dials, bank), "assistant_block": render_assistant_block(dials, bank)}
    return out


def abilities_of(persona):
    """IVG solvability(): skill high → creative, medium → high, low → low."""
    return {"high": "creative", "medium": "high", "low": "low"}[persona["skill"]]


def tref_s(prog):
    """The clean routine's duration: the program run through a fresh session, retreat included (Session.ex.t after finish)."""
    from device_video.semantic.program import session_for
    return float(session_for(prog).ex.t)


def load_case(name):
    from device_video.paths import EXPERIMENT_DIR
    from device_video.semantic.program import load_program
    raw = yaml.safe_load((CONFIG / "cases.yaml").read_text())[name]
    prog_path = EXPERIMENT_DIR / raw["program"]
    prog = load_program(prog_path)
    t = tref_s(prog)
    tref = math.ceil(t / C.TICK_S)
    allowance = int(raw.get("allowance_ticks", C.ALLOWANCE_TICKS))
    events = [{"idx": i, **e} for i, e in enumerate(raw.get("events", []))]
    return {"name": name, "program": str(prog_path), "program_id": prog["program_id"], "scene": prog["scene"], "seed": prog.get("seed", 37),
            "goal": prog.get("goal") or prog["program_id"], "actions": list(prog["actions"]), "subgoals": prog.get("subgoals", []),
            "prog": prog, "events": events, "tref_s": t, "tref_ticks": tref, "allowance_ticks": allowance, "cap_ticks": 2 * (tref + allowance),
            "render_device": raw.get("render_device", "GPU")}
