"""LLM grounding (ACTION_SPACE.md Sec. 10): the prompt a model gets, the answer contract, the drop-in into a Session, the
comparison with the rule-based reference, and the failure modes. No network: a fake client answers from a table."""
import json
from pathlib import Path

import pytest

from device_video.semantic.llm_grounding import GroundingModelError, LLMGrounder, parse_answer
from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_microwave_v2" / "scene.json").exists(), reason="scenes not built")


class FakeClient:
    """Answers by the quoted expression in the prompt; records every prompt."""
    model = "fake-grounder"

    def __init__(self, table):
        self.table = table
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        phrase = prompt.split('Expression: "', 1)[1].split('"', 1)[0]
        if phrase not in self.table:
            raise AssertionError(f"fake client has no answer for {phrase!r}")
        return self.table[phrase]


def test_parse_answer_contract():
    assert parse_answer('{"entity": "key_microwave", "candidates": [], "reason": "label"}') == {"entity": "key_microwave", "candidates": [], "reason": "label"}
    assert parse_answer('```json\n{"entity": null, "candidates": ["a", "b"]}\n```')["candidates"] == ["a", "b"]
    assert parse_answer('{"entity": "null"}')["entity"] is None
    for bad in ("I think it is the dial", '{"entity": 3}', '{"entity": "x", "candidates": "y"}'):
        with pytest.raises(GroundingModelError):
            parse_answer(bad)


@needs_scenes
def test_prompt_lists_entities_with_rows_positions_and_history():
    s = Session("microwave_v2")
    G = LLMGrounder(s.graph, FakeClient({}), reference=False)
    s.step("open the microwave door")
    pool = [e for e in s.graph.entities if e.kind == "control"]
    p = G.prompt("the key under Auto Cook", s.state, pool, ("control",))
    assert 'Expression: "the key under Auto Cook"' in p and "Allowed kinds: control" in p
    assert 'key_auto_cook | control | Auto Cook | label "Auto Cook", key, row 1 col 1, x' in p
    assert "History, most recent last: open door" in p and "Hands: empty" in p
    assert "prop_home" not in p and "Answer with JSON only" in p


@needs_scenes
def test_session_with_llm_grounding_uses_the_model_and_logs_agreement(tmp_path):
    dev = Session("microwave_v2").graph.device_id
    table = {"the microwave door": '{"entity": "door", "candidates": [], "reason": "the only part"}',
             "the microwave": '{"entity": "%s", "candidates": [], "reason": "the device"}' % dev,
             "the key under Auto Cook": '{"entity": "key_dough_proof", "candidates": [], "reason": "row 2 col 1"}',
             "the dial": '{"entity": "dial", "candidates": [], "reason": "only dial"}',
             "the key": '{"entity": null, "candidates": ["key_grill", "key_microwave"], "reason": "many keys"}',
             "the bowl": '{"entity": "bowl", "candidates": [], "reason": "named"}',
             "the mug": '{"entity": "bowl", "candidates": [], "reason": "wrong on purpose"}'}
    client = FakeClient(table)
    s = Session("microwave_v2", grounding="both", client=client, cache_dir=tmp_path)
    assert s.step("open the microwave door")["status"] == "ok"
    fb = s.step("press the key under Auto Cook")
    assert fb["status"] == "ok" and fb["message"].startswith("pressed Dough Proof")
    assert s.results[-1].grounded["target"]["frame"] == "llm" and s.results[-1].grounded["target"]["entity"] == "key_dough_proof"
    assert s.step("turn the dial to 1:30")["status"] == "ok"
    fb = s.step("press the key")
    assert fb["status"] == "rejected" and fb["code"] == "ambiguous_reference" and fb["candidates"] == ["Grill", "Microwave"]
    assert s.step("move the bowl inside the microwave")["status"] == "ok"
    fb = s.step("move the mug inside the microwave")            # the model grounds "the mug" to the bowl: a disagreement, and a refusal
    assert fb["status"] == "rejected" and fb["code"] == "precondition_failed"
    rec = s.grounding_record()
    assert rec["mode"] == "both" and rec["model"] == "fake-grounder" and rec["phrases"] == 8 and rec["api_calls"] == 8   # each move grounds its object and its place
    assert rec["agree_with_rules"] == 6
    dis = {d["phrase"]: d for d in rec["disagreements"]}
    assert set(dis) == {"the key", "the mug"} and dis["the mug"]["rules"]["entity"] == "mug" and dis["the mug"]["llm"]["entity"] == "bowl"
    # the cache is written and replays without calls
    cache = json.loads((tmp_path / "fake-grounder.json").read_text())
    assert len(cache) == 8
    s2 = Session("microwave_v2", grounding="llm", client=FakeClient({}), cache_dir=tmp_path)
    assert s2.step("open the microwave door")["status"] == "ok" and s2.grounder.calls == 0


@needs_scenes
def test_unknown_or_malformed_answers_raise():
    s = Session("microwave_v2", grounding="llm", client=FakeClient({"the microwave door": '{"entity": "key_nowhere"}'}))
    with pytest.raises(GroundingModelError, match="unknown entities"):
        s.step("open the microwave door")
    s = Session("microwave_v2", grounding="llm", client=FakeClient({"the microwave door": "the door, obviously"}))
    with pytest.raises(GroundingModelError, match="did not answer JSON"):
        s.step("open the microwave door")
    with pytest.raises(ValueError, match="needs a model id"):
        Session("microwave_v2", grounding="llm")


@needs_scenes
def test_ground_eval_writes_records_report_and_table(tmp_path):
    """`semantic ground-eval`: per program a grounding_<model>.json with every call (command, exact prompt, raw answer, both
    resolutions, agree), the totals under grounding_eval/<model>.json, and the results table; a disagreement is listed."""
    import yaml
    from device_video.semantic.program import ground_eval
    dev = Session("microwave_v2").graph.device_id
    mini = tmp_path / "mini.yaml"
    mini.write_text(yaml.safe_dump({"program_id": "mini_mug", "scene": "microwave_v2", "seed": 37,
                                    "actions": ["open the microwave door", "move the mug inside the microwave"]}))
    client = FakeClient({"the microwave door": '{"entity": "door", "candidates": [], "reason": "the only part"}',
                         "the door I just opened": '{"entity": "door", "candidates": [], "reason": "history"}',
                         "the mug": '{"entity": "bowl", "candidates": [], "reason": "wrong on purpose"}',
                         "the microwave": '{"entity": "%s", "candidates": [], "reason": "the device"}' % dev})
    rep = ground_eval(programs=["fam_open_037", str(mini)], client=client, out_dir=tmp_path / "sem", results_dir=tmp_path / "res",
                      date="2026-10-17", cache_dir=tmp_path / "cache")
    assert rep["model"] == "fake-grounder" and rep["date"] == "2026-10-17" and [r["program"] for r in rep["programs"]] == ["fam_open_037", "mini_mug"]
    t = rep["totals"]
    assert t["programs"] == 2 and t["phrases"] == 5 and t["agree"] == 4 and t["commands"] == 5 and t["same_status_as_rules"] == 5
    assert t["api_calls"] == len(client.prompts) and len(set(client.prompts)) == len(client.prompts)
    rec = json.loads((tmp_path / "sem" / "fam_open_037" / "grounding_fake-grounder.json").read_text())
    assert rec["model"] == "fake-grounder" and rec["program"] == "fam_open_037" and rec["device"] == dev and len(rec["log"]) == rec["phrases"] == 2
    call = rec["log"][0]
    assert call["command"].startswith("open the microwave door") and call["phrase"] == "the microwave door" and call["kinds"] == ["part"]
    assert 'Expression: "the microwave door"' in call["prompt"] and "Answer with JSON only" in call["prompt"] and call["answer"].startswith("{")
    assert call["llm"] == {"entity": "door", "name": "microwave door", "candidates": [], "reason": "the only part"}
    assert call["rules"]["entity"] == "door" and call["rules"]["name"] == "microwave door" and call["agree"] is True and call["cached"] is False
    mug = json.loads((tmp_path / "sem" / "mini_mug" / "grounding_fake-grounder.json").read_text())
    assert mug["agree"] == 2 and [d["phrase"] for d in mug["disagreements"]] == ["the mug"]
    assert mug["disagreements"][0]["command"] == "move the mug inside the microwave" and mug["disagreements"][0]["rules"]["name"] == "mug"
    report = json.loads((tmp_path / "sem" / "grounding_eval" / "fake-grounder.json").read_text())
    assert report["totals"] == t and "log" not in report["programs"][0]
    md = (tmp_path / "res" / "grounding_fake-grounder_2026-10-17.md").read_text()
    assert "| fam_open_037 | microwave_v2 | 2 | 2 |" in md and "| **Total (2 programs)** | | **5** | **4** |" in md
    assert "Disagreements:" in md and "- `the mug` in `move the mug inside the microwave` (mini_mug; kinds object): fake-grounder → `bowl` (wrong on purpose); rules → `mug`" in md
