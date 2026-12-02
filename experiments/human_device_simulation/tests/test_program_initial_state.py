"""A program's `initial_state` (coffee station, 2026-10-18): ledger rows and prop places applied before the first command, visible in the
state line and the prompt, written into semantic.json."""
import json
from pathlib import Path

import pytest

from device_video.semantic.program import expand_and_write, load_program, session_for
from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
INIT = {"portafilter": {"contents": {"grounds": 18}, "flags": {"puck": True}}, "water_tank": {"contents": {"water": 300}},   # a spent puck needs only puck (plan 2 Task 5)
        "at": {"portafilter": "group_locked"}}


@needs_scenes
def test_initial_state_applies_before_the_first_command():
    s = Session("coffee_machine", initial_state=INIT)
    assert s.logic.ledger.amount("portafilter", "grounds") == 18 and s.logic.ledger.flag("portafilter", "puck") and s.logic.ledger.flag("portafilter", "locked")
    assert s.state.obj_at["portafilter"] == "group_locked" and s.logic.at["portafilter"] == "group_locked"
    line = s.state_text()
    assert "portafilter 18 g of grounds" in line and "a spent puck" in line and "portafilter in the group head" in line and "water tank 300 mL of water" in line
    assert "fx_portafilter_puck" in s.ex.steps[0]["state_fx"] and not [x for x in s.ex.steps[0]["state_fx"] if "fx_tank_fill" in x]      # the tank level is a level event (plan 1 Task 4), not a state_fx
    assert s.step("move the portafilter onto the knock box")["status"] == "ok"
    fb = s.step("knock out the puck")                                      # the knock is its own primitive (minimal-actions re-cut)
    assert fb["status"] == "ok" and "dropped" in fb["message"]
    assert "18 g of grounds" in s.prompt("Clean up") or "portafilter" in s.prompt("Clean up")


@needs_scenes
def test_initial_state_rejects_unknown_rows():
    with pytest.raises(KeyError):
        Session("coffee_machine", initial_state={"teapot": {"contents": {"tea": 1}}})
    with pytest.raises(KeyError):
        Session("coffee_machine", initial_state={"at": {"portafilter": "nowhere_rest"}})
    with pytest.raises(KeyError):
        Session("coffee_machine", initial_state={"cup": {"contents": {"tea": 1}}})


@needs_scenes
def test_program_initial_state_reaches_the_record(tmp_path):
    prog = {"program_id": "test_init_state", "scene": "coffee_machine", "seed": 37, "goal": "test", "initial_state": INIT,
            "actions": ["move the portafilter onto the knock box", "knock out the puck"]}
    s = session_for(prog)
    assert s.results[0].status == "planned" and s.results[1].status == "planned" and s.logic.ledger.amount("knock_box", "puck") == 1
    _, _, _, record, prog_dir = expand_and_write(prog)
    assert record["initial_state"] == INIT and json.loads((Path(prog_dir) / "semantic.json").read_text())["initial_state"]["at"] == {"portafilter": "group_locked"}
    assert "18 g of grounds" in (Path(prog_dir) / "prompt_turn1.txt").read_text()
    seq = __import__("yaml").safe_load((Path(prog_dir) / "sequence.yaml").read_text())
    assert seq["initial_at"] == {"portafilter": "group_locked"} and "portafilter in the group head with 18 g of grounds" in seq["initial_state_words"]
    assert "water tank 300 mL of water" in seq["initial_state_words"]
