from pathlib import Path

import yaml

EXPERIMENT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = EXPERIMENT_DIR.parent.parent
CONFIG_DIR = EXPERIMENT_DIR / "config"


def load_project_config() -> dict:
    with open(CONFIG_DIR / "project.yaml") as f:
        return yaml.safe_load(f)


def resolve(path_str: str) -> Path:
    """Resolve a config path: absolute paths as-is, relative paths against the experiment dir."""
    p = Path(path_str)
    return p.resolve() if p.is_absolute() else (EXPERIMENT_DIR / p).resolve()


def outputs_dir(cfg: dict) -> Path:
    return resolve(cfg["paths"]["outputs"])


def reports_dir(cfg: dict) -> Path:
    return outputs_dir(cfg) / "reports"


def blender_env(cfg: dict) -> dict:
    """Environment variables every Blender render call must carry (config tools.blender_env)."""
    env = cfg["tools"].get("blender_env") or {}
    return {str(k): str(v) for k, v in env.items()}
