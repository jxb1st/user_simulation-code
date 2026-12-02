"""Pure helpers shared by blender/render_run.py (inside Blender) and the user loop: which frames a stepped render visits."""


def frame_list(frame_start, frame_end, step=1):
    """The frames frame_start, frame_start + step, … ≤ frame_end (inclusive ends)."""
    step = int(step)
    if step < 1:
        raise ValueError(f"frame step must be ≥ 1, got {step}")
    return list(range(int(frame_start), int(frame_end) + 1, step))
