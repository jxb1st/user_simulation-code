"""CoffeeEngine (Task 5): a Session wrapped for the tick loop — issue / idle / prefix bake / per-tick frames / composite."""
import math

import numpy as np
import pytest

from userloop import cases
from userloop import engine as engine_mod
from fakes import FakeRenderer, FakeRunner

MILK = "pour 150 mL of milk from the milk carton into the jug"


@pytest.fixture
def fakes(tmp_path):
    class F:
        runner = FakeRunner(tmp_path / "runs")
        renderer = FakeRenderer()
    return F


@pytest.fixture
def engine(needs_scenes, tmp_path, fakes):
    return engine_mod.CoffeeEngine(cases.load_case("latte_v1"), seed=37, episode_dir=tmp_path / "ep", runner=fakes.runner, renderer=fakes.renderer,
                                   runs_root=tmp_path / "runs", episode_id="ep_test")


def test_issue_plans_a_sentence_and_counts_its_ticks(engine):
    r = engine.issue(MILK)
    assert r.status == "succeeded" and r.ticks == math.ceil((r.sim_t1 - r.sim_t0) / 1.2) >= 2 and r.family == "pour"
    rej = engine.issue("steam the milk")
    assert rej.status == "rejected" and rej.ticks == 0 and "commands" in rej.feedback


def test_ensure_frames_bakes_the_prefix_once_per_new_command_and_renders_only_new_ticks(engine, fakes):
    engine.issue(MILK)
    n = engine.tick_of_sim(engine.sim_t)
    paths = engine.ensure_frames(n)
    assert len(fakes.runner.calls) == 1 and len(paths) == n + 1 and all(p.exists() for p in paths)
    ranges = [(c["view"], c["frame_start"], c["frame_end"], c["frame_step"]) for c in fakes.renderer.calls]
    assert ("ego", 0, 36 * n, 36) in ranges and ("external", 0, 36 * n, 36) in ranges
    engine.idle_tick()
    engine.ensure_frames(n + 1)
    assert len(fakes.runner.calls) == 1 and fakes.renderer.calls[-1]["frame_start"] == 36 * (n + 1)      # an idle tick inside the planned tail: no re-bake
    assert len(engine.frame_bytes(n + 1)) > 100


def test_prefix_consistency_check(tmp_path):
    a = np.arange(10.0)
    np.savez(tmp_path / "p.npz", q=a[:6]); np.savez(tmp_path / "n.npz", q=a); np.savez(tmp_path / "bad.npz", q=a + 1)
    assert engine_mod.prefix_consistent(tmp_path / "p.npz", tmp_path / "n.npz", 6)
    assert not engine_mod.prefix_consistent(tmp_path / "p.npz", tmp_path / "bad.npz", 6)


def test_render_failure_aborts_with_the_range_in_the_message(needs_scenes, tmp_path):
    eng = engine_mod.CoffeeEngine(cases.load_case("latte_v1"), seed=37, episode_dir=tmp_path / "ep", runner=FakeRunner(tmp_path / "runs"),
                                  renderer=FakeRenderer(fail_match="ego"), runs_root=tmp_path / "runs", episode_id="ep_fail")
    eng.issue(MILK)
    with pytest.raises(RuntimeError, match=r"ego 0 \d+ step 36"):
        eng.ensure_frames(3)


def test_state_text_completed_lags_the_planned_state(engine):
    before = engine.state_text_completed()
    engine.issue(MILK)
    assert engine.state_text_completed() == before and engine.state_text_planned() != before
    engine.mark_completed(0)
    assert engine.state_text_completed() != before


def test_progress_reads_the_sessions_graphs(engine):
    assert engine.progress()["success"] is False and engine.progress()["n_subgoals"] == 4
    engine.issue(MILK)
    assert engine.progress()["n_satisfied"] == 1                       # the milk sub-goal: 150 mL in the jug


def test_consecutive_prefix_bakes_pass_the_consistency_check_with_real_trajectories(needs_scenes, tmp_path):
    """Job 488620 failed here: the previous prefix's tail idle overlaps the next command's motion, so only the committed samples
    (before the tail) may be compared."""
    from fakes import CompileRunner
    import numpy as np
    runner = CompileRunner(tmp_path / "runs")
    eng = engine_mod.CoffeeEngine(cases.load_case("latte_v1"), seed=37, episode_dir=tmp_path / "ep", runner=runner, renderer=FakeRenderer(),
                                  runs_root=tmp_path / "runs", episode_id="ep_real")
    eng.bake_prefix()
    prev = np.load(eng.prefix_dir / "targets_prev.npz")["t"].shape[0]
    eng.issue(MILK)
    eng.bake_prefix()                                                         # must not raise
    assert runner.calls[1]["samples"] > runner.calls[0]["samples"] and eng.bakes == 2
    new = np.load(tmp_path / "runs" / "ep_real_seed37" / "targets.npz")
    old = np.load(tmp_path / "ep" / "prefix" / "targets_prev.npz")
    assert new["t"].shape[0] == old["t"].shape[0]                              # targets_prev is now the second bake
    eng.idle_tick(); eng.bake_prefix()
    assert eng.bakes == 3
    assert engine_mod.CAMERA_TRACKS == ("cam_pos", "cam_look")                  # the close-up camera looks ahead to the next subject: excluded


def test_idle_ticks_do_not_rebake_while_the_planned_tail_covers_them(engine, fakes):
    """Job 488628: every idle tick re-baked the prefix (~1 min each). The prefix's tail idle is long enough for the idle stretches, and
    only a new command (or a tick beyond the tail) triggers a bake."""
    engine.issue(MILK)
    n = engine.tick_of_sim(engine.sim_t)
    engine.ensure_frames(n)
    assert len(fakes.runner.calls) == 1
    for k in range(1, 4):
        engine.idle_tick(); engine.ensure_frames(n + k)
    assert len(fakes.runner.calls) == 1 and engine.frame_path(n + 3).exists()          # three idle ticks, no re-bake
    engine.issue("move the portafilter in the grinder cradle"); engine.ensure_frames(n + 4)
    assert len(fakes.runner.calls) == 2                                                   # a command re-bakes
