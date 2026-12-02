"""Procedures (minimal-actions plan Task 2): config/procedures/coffee_machine.yaml = named lists of primitive / alias sentences with
{param} substitution; `proc:` steps of a program are expanded to sentences at load (device_video/semantic/procedures.py, program.load_program)
and keep their provenance in the record. Procedures never reach the parser and never nest."""
from pathlib import Path

import pytest
import yaml

from device_video.semantic.family_set import load_set, parse_with
from device_video.semantic.procedures import expand_actions, load_procedures
from device_video.semantic.program import load_program, session_for

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")
PREHEAT = ["move the glass cup under the hot water outlet", "turn the steam dial to hot water", "wait 4 seconds",
           "turn the steam dial to off", "pour everything from the glass cup into the sink", "move the glass cup back where it was"]


def test_procedure_expands_with_its_arguments():
    procs = load_procedures("coffee_machine")
    sents, prov = expand_actions([{"proc": "preheat", "args": {"cup": "the glass cup"}}], procs)
    assert sents == PREHEAT
    assert prov[0] == {"proc": "preheat", "args": {"cup": "the glass cup"}, "k": 1, "n": 6, "repeat": 1} and prov[-1]["k"] == 6


def test_times_repeats_a_procedure():
    sents, prov = expand_actions([{"proc": "backflush_cycle", "times": 3}], load_procedures("coffee_machine"))
    assert len(sents) == 6 and [p["repeat"] for p in prov] == [1, 1, 2, 2, 3, 3] and [p["k"] for p in prov] == [1, 2] * 3


def test_plain_sentences_keep_no_provenance():
    sents, prov = expand_actions(["tare the scale", {"action": "wait 2 seconds"}], {})
    assert sents == ["tare the scale", "wait 2 seconds"] and prov == [None, None]


def test_unknown_procedure_or_missing_argument_raises():
    procs = load_procedures("coffee_machine")
    with pytest.raises(ValueError, match="descale_twice"):
        expand_actions([{"proc": "descale_twice"}], procs)
    with pytest.raises(ValueError, match="cup"):
        expand_actions([{"proc": "preheat"}], procs)
    with pytest.raises(ValueError, match="mug"):
        expand_actions([{"proc": "preheat", "args": {"cup": "the glass cup", "mug": "x"}}], procs)


def test_every_procedure_step_parses_against_the_family_set():
    fs = load_set("coffee_machine")
    procs = load_procedures("coffee_machine")
    assert len(procs) >= 20
    for p in procs.values():
        assert set(p.example_args) == set(p.params), p.id
        for s in p.steps:
            parse_with(fs, s.format(**p.example_args))


def test_procedures_do_not_nest(tmp_path):
    doc = {"procedures": [{"id": "a", "params": {}, "words": "a", "example_args": {}, "steps": ["tare the scale"]},
                          {"id": "b", "params": {}, "words": "b", "example_args": {}, "steps": [{"proc": "a"}]}]}
    p = tmp_path / "x.yaml"; p.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match="nest"):
        load_procedures("coffee_machine", path=p)


def test_a_step_with_an_undeclared_param_fails_at_load(tmp_path):
    doc = {"procedures": [{"id": "a", "params": {"cup": "container"}, "words": "a {cup}", "example_args": {"cup": "the cup"},
                           "steps": ["move {mug} under the hot water outlet"]}]}
    p = tmp_path / "x.yaml"; p.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match="mug"):
        load_procedures("coffee_machine", path=p)


def test_load_program_expands_procs_and_keeps_provenance(tmp_path):
    prog = {"program_id": "t", "scene": "coffee_machine", "actions": ["tare the scale", {"proc": "preheat", "args": {"cup": "the glass cup"}},
                                                                       {"proc": "backflush_cycle", "times": 2}, "wait 1 second"]}
    p = tmp_path / "t.yaml"; p.write_text(yaml.safe_dump(prog))
    loaded = load_program(p)
    assert loaded["actions"] == ["tare the scale"] + PREHEAT + ["hold the 1 CUP key for 10 seconds", "wait until the cycle ends"] * 2 + ["wait 1 second"]
    assert len(loaded["provenance"]) == len(loaded["actions"]) and loaded["provenance"][0] is None and loaded["provenance"][1]["proc"] == "preheat"
    assert loaded["provenance"][7]["repeat"] == 1 and loaded["provenance"][9]["repeat"] == 2 and loaded["provenance"][-1] is None


@needs_scenes
def test_a_bad_procedure_argument_fails_at_the_expanded_sentence(tmp_path):
    prog = {"program_id": "t", "scene": "coffee_machine", "actions": [{"proc": "preheat", "args": {"cup": "the mug"}}]}
    p = tmp_path / "t.yaml"; p.write_text(yaml.safe_dump(prog))
    loaded = load_program(p)
    s = session_for(loaded)
    assert s.feedback[0]["status"] == "rejected" and s.feedback[0]["command"] == "move the mug under the hot water outlet"
    assert loaded["provenance"][0]["proc"] == "preheat"
