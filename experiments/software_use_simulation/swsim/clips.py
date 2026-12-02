"""Clips (design Part 8): one per primitive family from config/primitive_clips.yaml, one demo per program; the ffmpeg command that
turns a frames folder into an mp4 at the page's 0.8 s per tick."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from swsim import actions, programs
from swsim.constants import PRESENT_TICK_S
from swsim.paths import ASSETS_DIR, CONFIG_DIR

FFMPEG = "/gpfs/projects/embodied3d/jianxu/conda/bin/ffmpeg"


@dataclass
class ClipSpec:
    id: str
    family: str
    file: Path
    sentence: str
    before: list = field(default_factory=list)
    tail: int = 1
    names: dict = field(default_factory=dict)


@dataclass
class DemoSpec:
    program: str


def clip_specs(path=None, fs=None):
    path = CONFIG_DIR / "primitive_clips.yaml" if path is None else path
    doc = yaml.safe_load(path.read_text())
    fs = fs or actions.load_set()
    names, tail0 = dict(doc.get("names") or {}), int((doc.get("defaults") or {}).get("tail", 1))
    out = []
    for c in doc["clips"]:
        fam = actions.parse(fs, c["sentence"]).family
        out.append(ClipSpec(id=c["id"], family=fam, file=ASSETS_DIR / c["file"], sentence=c["sentence"], before=list(c.get("before") or []),
                            tail=int(c.get("tail", tail0)), names=names))
    return out


def demo_specs():
    return [DemoSpec(program=p) for p in programs.list_programs()]


def ffmpeg_cmd(frames_dir, out_mp4, fps=None, start=1, width=1280):
    fps = fps or 1.0 / PRESENT_TICK_S
    return [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{fps:g}", "-start_number", str(start),
            "-i", str(Path(frames_dir) / "frame_%05d.png"), "-vf", f"scale={width}:-2,format=yuv420p", "-c:v", "libx264", "-crf", "23",
            "-threads", "1", str(out_mp4)]
