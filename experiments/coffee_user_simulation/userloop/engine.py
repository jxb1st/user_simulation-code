"""CoffeeEngine: the Session of human_device_simulation wrapped for the tick loop — issue a sentence (planned at once, played out over
ticks), idle a tick, bake the prefix sequence after every change, render the two views for the new ticks only, compose the frames the
assistant sees. The runner / renderer are injectable (tests: fakes)."""
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from userloop import constants as C
from userloop import frames as F

VIEWS = ("external", "ego")


@dataclass
class IssueResult:
    text: str
    status: str                      # succeeded | rejected
    feedback: dict
    sim_t0: float
    sim_t1: float
    ticks: int
    steps: list = field(default_factory=list)
    family: str | None = None
    pad_s: float = 0.0


CAMERA_TRACKS = ("cam_pos", "cam_look")      # the effect close-up camera frames the *next* subject, so its track is not prefix-stable; the loop never renders it


def prefix_consistent(prev_npz, new_npz, n_samples, tol=1e-9, ignore=CAMERA_TRACKS):
    """Every array of the previous prefix bake (but the close-up camera's) equals the first n_samples of the new one: the human, the
    device and the props are compiled deterministically from the step prefix."""
    prev, new = np.load(prev_npz), np.load(new_npz)
    for k in prev.files:
        if k in ignore:
            continue
        if k not in new.files:
            return False
        a, b = prev[k], new[k]
        n = min(int(n_samples), a.shape[0]) if a.ndim else 0
        if a.ndim == 0:
            continue
        if b.shape[0] < n or a.shape[1:] != b.shape[1:]:
            return False
        if not np.allclose(a[:n], b[:n], atol=tol, rtol=0, equal_nan=True):
            return False
    return True


class CoffeeEngine:
    def __init__(self, case, seed, episode_dir, runner=None, renderer=None, runs_root=None, episode_id=None, device="GPU"):
        from device_video.paths import load_project_config, outputs_dir
        from device_video.semantic.program import initial_state_of
        from device_video.semantic.session import Session
        from device_video.semantic import subgoals as subgoals_mod
        self.case, self.seed, self.device = case, int(seed), device
        self.episode_dir = Path(episode_dir)
        self.episode_id = episode_id or self.episode_dir.name
        if runner is None:
            from device_video.run import run_main
            runner = run_main
        if renderer is None:
            from device_video.render import render_frames
            renderer = render_frames
        self.runner, self.renderer = runner, renderer
        self.runs_root = Path(runs_root) if runs_root else outputs_dir(load_project_config()) / "runs"
        prog = case["prog"]
        self.session = Session(prog["scene"], seed=self.seed, initial_state=initial_state_of(prog))
        self.subgoals = subgoals_mod.load(prog, self.session.graphs[0])
        self._subgoals_mod = subgoals_mod
        self._completed_text = self.session.state_text()
        self.frames_dir = self.episode_dir / "frames"
        self.raw_dir = self.frames_dir / "raw"
        self.prefix_dir = self.episode_dir / "prefix"
        for d in (self.frames_dir, self.raw_dir, self.prefix_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._baked_cmds = -1                 # commands issued at the last bake; idle ticks within the planned tail need no re-bake
        self._baked_n_frames = 0
        self._rendered_upto = -1
        self.bakes = 0
        self.run_id = f"{self.episode_id}_seed{self.seed}"

    # ---- time
    @property
    def sim_t(self):
        return float(self.session.ex.t)

    def tick_of_sim(self, t):
        return int(math.floor(t / C.TICK_S + 1e-9))

    def committed_samples(self):
        """Control samples (100 Hz) of the trajectory that no later command can change: everything before the prefix's tail idle."""
        return int(round(self.sim_t * 100))

    # ---- commands
    def issue(self, sentence):
        t0 = self.sim_t
        fb = self.session.step(sentence)
        r = self.session.results[-1]
        ok = r.status == "planned"
        t1 = self.sim_t
        ticks = int(math.ceil((t1 - t0) / C.TICK_S - 1e-9)) if ok else 0
        pad = 0.0
        if ok:
            pad = ticks * C.TICK_S - (t1 - t0)                              # the motion ends inside its last tick: hold until the boundary
            if pad > 1e-6:
                self.session.idle(pad, flush_retreat=False, name="pad")
        return IssueResult(text=r.text, status="succeeded" if ok else "rejected", feedback=fb, sim_t0=t0, sim_t1=t1, ticks=ticks,
                           steps=list(r.steps), family=None if r.family == "?" else r.family, pad_s=round(pad, 4))

    def idle_tick(self):
        """One tick of nothing: the device runs on, the hands stay where they are (a pending retreat would add 1.4 s and break the
        clock; the next command flushes it as part of its own motion), so sim time stays 1.0 + 1.2 × ticks."""
        return self.session.idle(C.TICK_S, flush_retreat=False)

    def mark_completed(self, cmd_index):
        self._completed_text = self.session.state_text()

    def state_text_completed(self):
        return self._completed_text

    def state_text_planned(self):
        return self.session.state_text()

    def progress(self):
        return self._subgoals_mod.evaluate(self.subgoals, self.session.graphs, t_ref_s=self.sim_t)

    def graph(self):
        return self.session.graphs[-1]

    # ---- bake and frames
    def sequence_so_far(self):
        return self.session.sequence_so_far(self.episode_id, self.case.get("goal"), tail_s=C.TICK_S * C.TAIL_TICKS)

    def bake_prefix(self):
        """Write the prefix sequence and bake it (run_main, --force); check the new trajectory extends the previous one."""
        from device_video.semantic.program import write_sequence
        seq, header = self.sequence_so_far()
        path = write_sequence(seq, header, self.prefix_dir / "sequence.yaml")
        code = self.runner(str(path), seed=self.seed, force=True)
        if code != 0:
            raise RuntimeError(f"prefix bake of {self.run_id} failed (exit {code}); see {self.runs_root / self.run_id}")
        new = self.runs_root / self.run_id / "targets.npz"
        prev, prev_meta = self.prefix_dir / "targets_prev.npz", self.prefix_dir / "targets_prev.json"
        if prev.exists() and prev_meta.exists():
            n_prev = int(json.loads(prev_meta.read_text())["n_committed"])        # the previous bake's committed samples: its tail idle is
            if not prefix_consistent(prev, new, n_prev):                            # where the next command's motion now begins (job 488620)
                raise RuntimeError(f"prefix bake of {self.run_id} does not extend the previous trajectory (first {n_prev} committed samples differ)")
        shutil.copy2(new, prev)
        prev_meta.write_text(json.dumps({"n_committed": self.committed_samples(), "sim_t": self.sim_t, "steps": len(self.session.ex.steps)}))
        man = json.loads((self.runs_root / self.run_id / "manifest.json").read_text())
        self._baked_cmds = len(self.session.results)
        self._baked_n_frames = int(man["timing"]["n_frames"])
        self.bakes += 1
        return man

    def frame_path(self, tick):
        return self.frames_dir / f"tick_{tick:04d}.jpg"

    def ensure_frames(self, up_to_tick):
        """Frames for every tick ≤ up_to_tick: bake the prefix when steps were added since the last bake, render the two views for
        the missing ticks only (frame = 36 × tick), compose each tick's JPEG. Returns the tick frame paths 0..up_to_tick."""
        up_to_tick = int(up_to_tick)
        if up_to_tick > self._rendered_upto:
            need = F.tick_to_frame(up_to_tick)
            if len(self.session.results) != self._baked_cmds or need >= self._baked_n_frames:   # a new command, or the tail is used up
                man = self.bake_prefix()
            else:
                man = json.loads((self.runs_root / self.run_id / "manifest.json").read_text())
            n_frames = int(man["timing"]["n_frames"])
            covered = min(self.tick_of_sim(self.sim_t), (n_frames - 1) // C.FRAMES_PER_TICK)   # every tick the prefix already covers
            t0, t1 = self._rendered_upto + 1, max(up_to_tick, covered)                          # render ahead: one Blender start per view per command
            f0, f1, step = F.frames_for_ticks(t0, t1)
            if F.tick_to_frame(up_to_tick) >= n_frames:
                raise RuntimeError(f"tick {up_to_tick} (frame {F.tick_to_frame(up_to_tick)}) is beyond the baked prefix ({n_frames} frames, {man['timing']['total_s']:.2f} s)")
            for view in VIEWS:
                self.renderer(self.run_id, "loop", view, f0, f1, step, self.raw_dir / view, self.device)
            for k in range(t0, t1 + 1):
                f = F.tick_to_frame(k)
                jpg = F.composite(self.raw_dir / "external" / f"frame_{f:06d}.png", self.raw_dir / "ego" / f"frame_{f:06d}.png", k)
                self.frame_path(k).write_bytes(jpg)
            self._rendered_upto = t1
        return [self.frame_path(k) for k in range(0, up_to_tick + 1)]

    def frame_bytes(self, tick):
        return self.frame_path(tick).read_bytes()
