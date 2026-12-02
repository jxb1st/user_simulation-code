"""Stand-ins for the bake runner and the renderer: `--dry-run` of the CLI (real Gemini, no Blender) and the tests."""


class FakeRunner:
    """Stands in for device_video.run.run_main: writes manifest.json (timing from the sequence's steps) and targets.npz (100 Hz
    sample index) under runs_root/<sequence_id>_seed<seed>; records calls; returns 0."""

    def __init__(self, runs_root):
        from pathlib import Path
        self.runs_root = Path(runs_root)
        self.calls = []

    def __call__(self, seq_path, seed=None, force=False, until=None):
        import json, yaml
        import numpy as np
        seq = yaml.safe_load(open(seq_path))
        total = sum(float(s.get("duration_s", 0.0)) + float(s.get("hold_s", 0.0)) for s in seq["steps"] if not s.get("overlap"))
        run_id = f"{seq['sequence_id']}_seed{seed if seed is not None else seq['seed']}"
        d = self.runs_root / run_id; d.mkdir(parents=True, exist_ok=True)
        n_frames = int(round(total * 30)) + 1
        (d / "manifest.json").write_text(json.dumps({"run_id": run_id, "sequence_id": seq["sequence_id"], "timing": {"fps": 30, "n_frames": n_frames, "total_s": total},
                                                     "trajectory_hash": f"h{len(seq['steps'])}", "inputs_hash": "i" * 64}))
        np.savez(d / "targets.npz", t=np.arange(int(round(total * 100)) + 1) / 100.0)
        (d / "scene.blend").write_bytes(b"")
        self.calls.append({"seq_path": str(seq_path), "seed": seed, "force": force, "run_id": run_id, "n_steps": len(seq["steps"])})
        return 0


class FakeRenderer:
    """Stands in for device_video.render.render_frames: blank 520×292 PNGs for the stepped range + a report; records calls."""

    def __init__(self, fail_match=None, fail_from_frame=None):
        self.calls = []
        self.fail_match = fail_match
        self.fail_from_frame = fail_from_frame          # raise once a requested range reaches this frame (resume tests)

    def __call__(self, run_id, profile, view, frame_start, frame_end, frame_step, frames_dir, device="GPU"):
        import json
        from pathlib import Path
        from PIL import Image
        self.calls.append({"run_id": run_id, "profile": profile, "view": view, "frame_start": frame_start, "frame_end": frame_end, "frame_step": frame_step, "frames_dir": str(frames_dir), "device": device})
        if self.fail_match and self.fail_match == view:
            raise RuntimeError(f"render_frames: {view} {frame_start} {frame_end} step {frame_step} at {profile} failed: boom")
        if self.fail_from_frame is not None and int(frame_end) >= self.fail_from_frame:
            raise RuntimeError(f"render_frames: {view} {frame_start} {frame_end} step {frame_step} at {profile} failed: injected failure")
        d = Path(frames_dir); d.mkdir(parents=True, exist_ok=True)
        frames = list(range(int(frame_start), int(frame_end) + 1, int(frame_step)))
        for f in frames:
            p = d / f"frame_{f:06d}.png"
            if not p.exists():
                Image.new("RGB", (520, 292), (30, 60, 90) if view == "external" else (90, 60, 30)).save(p)
        rep = {"view": view, "frames": frames, "frame_step": frame_step, "frames_rendered": len(frames)}
        (d / "render_report.json").write_text(json.dumps(rep))
        return rep
