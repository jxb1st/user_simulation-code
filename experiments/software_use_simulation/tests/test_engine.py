"""Task 6: SoftwareEngine on the in-process FakeBlender (the protocol of blender/server.py over a toy state machine), the fakes,
the rollout and the record."""
import json

import pytest

from swsim import actions, programs
from swsim.engine import SoftwareEngine, TICK_S
from swsim.fakes import FakeAssistant, FakeBlender, FakeUser
from swsim.rollout import Episode


@pytest.fixture
def eng(tmp_path):
    prog = programs.load_program("blender_donut_materials")
    return SoftwareEngine(prog, FakeBlender(frames_dir=tmp_path / "frames"), frames_dir=tmp_path / "frames")


def test_refused_sentence(eng):
    r = eng.issue("make me a donut")
    assert r.status == "rejected" and r.ticks == 0 and r.feedback["code"] == "unknown_command"
    assert r.feedback["commands"] == actions.forms(eng.fs) and eng.sim_t == 0.0


def test_unbound_reference(eng):
    r = eng.issue("select the sprinkle")
    assert r.status == "rejected" and r.feedback["code"] == "unknown_reference" and "Torus.001" in r.feedback["message"]


def test_accepted_action_runs_over_its_ticks(eng):
    r = eng.issue("add a subdivision surface modifier to the donut")
    n = 5 if eng.graph()["nodes"]["blender"]["attrs"]["active"] == "Torus.001" else 7          # + outliner click when the donut is not active
    assert r.status == "succeeded" and r.ticks == n and r.family == "add_modifier" and r.sim_t1 == pytest.approx(n * TICK_S)
    for _ in range(n):
        eng.idle_tick()
    a = eng.actions[-1]
    assert a["status"] == "finished" and a["t_done"] == n and eng.graph()["nodes"]["Torus.001"]["attrs"]["modifiers"]["subsurf"]["levels"] >= 1
    assert eng.frame_path(n).name == f"frame_{n:05d}.png" and eng.frame_path(n).exists()
    assert "subsurf" in eng.state_text_completed()


def test_failing_step_marks_the_action_failed(eng):
    r = eng.issue("add a solidify modifier to the camera")
    assert r.status == "succeeded"
    for _ in range(r.ticks):
        eng.idle_tick()
    a = eng.actions[-1]
    assert a["status"] == "failed" and "camera" in a["feedback"]["message"].lower()
    assert eng.running is None


def test_progress_tracks_last_true(eng):
    p = eng.progress()
    assert p["n_subgoals"] == 4 and p["success"] is False and all("last_true" in s for s in p["subgoals"])


def test_full_program_with_fakes(tmp_path):
    prog = programs.load_program("blender_donut_materials")
    client = FakeBlender(frames_dir=tmp_path / "frames")
    ep = Episode(SoftwareEngine(prog, client, frames_dir=tmp_path / "frames"), FakeUser(prog), FakeAssistant(), tmp_path / "run")
    rec = ep.run()
    assert rec["outcome"] == "done" and rec["subgoals"]["success"] is True
    assert len(rec["actions"]) == len(prog.sentences) and all(a["status"] == "finished" for a in rec["actions"])
    assert (tmp_path / "run" / "record.json").exists()
    lines = (tmp_path / "run" / "states.jsonl").read_text().splitlines()
    assert len(lines) == rec["ticks"] + 1 and json.loads(lines[-1])["t"] == pytest.approx(rec["ticks"] * TICK_S)
    assert rec["conversation"] == [] and rec["program"] == "blender_donut_materials" and rec["software"] == "blender"


def test_cap_stops_the_episode(tmp_path):
    prog = programs.load_program("blender_donut_materials")
    ep = Episode(SoftwareEngine(prog, FakeBlender(frames_dir=tmp_path / "f"), frames_dir=tmp_path / "f"), FakeUser(prog), FakeAssistant(), tmp_path / "run", cap_ticks=4)
    rec = ep.run()
    assert rec["outcome"] == "cap" and rec["ticks"] == 4


def test_inject_drops_a_step(tmp_path):
    prog = programs.load_program("blender_donut_materials")
    user = FakeUser(prog)
    changed = user.inject({"kind": "drop", "match": "set the base color of the icing"})
    assert changed == ["set the base color of the icing to pink"] and len(user.queue) == len(prog.sentences) - 1
    changed = user.inject({"kind": "replace", "match": "brown", "with": "set the base color of the donut to blue"})
    assert changed == ["set the base color of the donut to brown"] and "set the base color of the donut to blue" in user.queue
