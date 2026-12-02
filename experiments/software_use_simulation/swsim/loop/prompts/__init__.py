"""The prompt texts as data: the coffee loop's texts (the reference protocol) with Blender's nouns. load(name) → <name>.txt or the
parsed <name>.yaml."""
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
