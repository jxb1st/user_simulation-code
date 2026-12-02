"""Scripted stand-ins for the Gemini clients, the bake runner and the renderer (no network, no Blender)."""


class ScriptedClient:
    """`.complete(system, user, images=None) -> (text, latency_s, usage)`: pops `replies` in order, the last one repeats."""

    def __init__(self, replies, latency_s=0.5):
        self.replies = list(replies)
        self.latency_s = latency_s
        self.calls = []

    def complete(self, system, user, images=None):
        self.calls.append({"system": system, "user": user, "n_images": len(images or [])})
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return text, self.latency_s, {"prompt_tokens": 0, "completion_tokens": 0, "thinking_tokens": 0}


from userloop.dryrun import FakeRenderer, FakeRunner  # noqa: E402,F401  (shared with the CLI's --dry-run)


class RuleClient:
    """`.complete(system, user, images)`: the reply is `rule(system, user, n_images)` (a str); records calls like ScriptedClient."""

    def __init__(self, rule, latency_s=0.3):
        self.rule, self.latency_s, self.calls = rule, latency_s, []

    def complete(self, system, user, images=None):
        self.calls.append({"system": system, "user": user, "n_images": len(images or [])})
        return self.rule(system, user, len(images or [])), self.latency_s, {"prompt_tokens": 0, "completion_tokens": 0, "thinking_tokens": 0}


class CompileRunner:
    """A runner that really compiles the sequence (device_video.motion, numpy only — no Blender) and writes targets.npz + manifest.json:
    the prefix-consistency check sees real trajectories."""

    def __init__(self, runs_root):
        from pathlib import Path
        self.runs_root = Path(runs_root)
        self.calls = []

    def __call__(self, seq_path, seed=None, force=False, until=None):
        import json
        from device_video import motion
        from device_video.paths import load_project_config, outputs_dir
        seq = motion.load_sequence(str(seq_path))
        scene_dir = outputs_dir(load_project_config()) / "scenes" / "kitchen_coffee_machine"
        inputs = motion.load_inputs(str(seq_path), scene_dir)
        tg = motion.compile_sequence(seq, *inputs[1:])
        run_id = f"{seq['sequence_id']}_seed{seed if seed is not None else seq['seed']}"
        d = self.runs_root / run_id; d.mkdir(parents=True, exist_ok=True)
        tg.save(d / "targets.npz")
        n_frames = int(round(tg.total_s * 30)) + 1
        (d / "manifest.json").write_text(json.dumps({"run_id": run_id, "sequence_id": seq["sequence_id"], "timing": {"fps": 30, "n_frames": n_frames, "total_s": tg.total_s},
                                                     "trajectory_hash": f"h{len(seq['steps'])}", "inputs_hash": "i" * 64}))
        (d / "scene.blend").write_bytes(b"")
        self.calls.append({"run_id": run_id, "n_steps": len(seq["steps"]), "samples": int(len(tg.t))})
        return 0
