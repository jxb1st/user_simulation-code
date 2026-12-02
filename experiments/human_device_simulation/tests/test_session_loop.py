"""Session additions for the user loop (coffee_user_simulation plan, Task 2): a prefix sequence without finalising, and an idle that
advances device time without recording a command."""
import pytest

from device_video.paths import load_project_config, outputs_dir
from device_video.semantic.session import Session

SCENES = outputs_dir(load_project_config()) / "scenes"
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


@needs_scenes
def test_sequence_so_far_leaves_the_session_open_and_ends_with_a_planned_tail_idle():
    s = Session("coffee_machine"); s.step("pour 150 mL of milk from the milk carton into the jug")
    n, t = len(s.ex.steps), s.ex.t
    seq, header = s.sequence_so_far("ep_test")
    assert seq["sequence_id"] == "ep_test" and seq["steps"][:n] == s.ex.steps and seq["steps"][n]["action"] == "idle" and seq["steps"][n]["id"].endswith("tail_idle")
    assert abs(sum(st["duration_s"] for st in seq["steps"][n:]) - 1.2) < 1e-6
    assert len(s.ex.steps) == n and s.ex.t == t and not s._finished
    s.step("move the portafilter in the grinder cradle")                  # still accepted after the snapshot
    assert s.results[-1].status == "planned"


@needs_scenes
def test_idle_advances_device_time_without_recording_a_command():
    s = Session("coffee_machine"); s.step("pour 150 mL of milk from the milk carton into the jug")
    n_cmd, n_graph, t0 = len(s.commands), len(s.graphs), s.ex.t
    out = s.idle(2.4)
    assert len(s.commands) == n_cmd and len(s.results) == n_cmd and len(s.feedback) == n_cmd
    assert len(s.graphs) == n_graph + 1 and s.ex.t >= t0 + 2.4 - 1e-6 and out["t"] == s.ex.t
    assert s.ex.steps[-1]["action"] == "idle" and s.ex.steps[-1]["id"].split("_", 1)[1].startswith("idle")


@needs_scenes
def test_idle_runs_the_devices_effects():
    s = Session("coffee_machine")
    for line in ["move the portafilter in the grinder cradle", "grind", "wait until the grinder stops", "move the portafilter back where it was",
                 "distribute the grounds", "tamp the grounds firmly", "lock the portafilter into the group head",
                 "move the glass cup under the group head", "press the 2 CUP key"]:
        s.step(line)
        assert s.results[-1].status == "planned", (line, s.results[-1].feedback)
    out = s.idle(3.0)
    assert out["effects"]                                                 # the shot is running during the idle


@needs_scenes
def test_sequence_so_far_does_not_advance_the_device():
    """The coffee logic's wait_plan is the simulation step (it moves foam, levels, timers): planning the prefix tail must run on a copy.
    (coffee_user_simulation job 488628: every bake over-steamed the milk by the tail's length.)"""
    import json
    s = Session("coffee_machine")
    for line in ["pour 150 mL of milk from the milk carton into the jug", "move the portafilter in the grinder cradle", "swing out the steam wand",
                 "move the jug under the steam wand", "turn the steam dial to steam", "wait 3 seconds"]:
        s.step(line)
        assert s.results[-1].status == "planned", (line, s.results[-1].feedback)
    from device_video.semantic import scene_graph
    snap = lambda: json.dumps(scene_graph.build(s.graph, s.state, s.logic, s.ex.t)["nodes"], sort_keys=True, default=str)   # the whole device: ledger, foam, timers
    before = snap()
    s.sequence_so_far("ep", tail_s=14.4)
    s.sequence_so_far("ep", tail_s=14.4)
    assert snap() == before
    s.idle(1.2)
    assert snap() != before                                                             # a real idle does move the foam
