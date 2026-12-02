"""The prompt texts as data: IVG CookSim's texts (claude_tasks/coffee_user_simulation/plans/ivg_cooksim_prompts.md) with the
coffee bar's nouns. `load(name)` returns <name>.txt, or the parsed <name>.yaml."""
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def load(name):
    txt = HERE / f"{name}.txt"
    if txt.exists():
        return txt.read_text()
    y = HERE / f"{name}.yaml"
    if y.exists():
        return yaml.safe_load(y.read_text())
    raise FileNotFoundError(f"no prompt text {name!r} in {HERE}")
