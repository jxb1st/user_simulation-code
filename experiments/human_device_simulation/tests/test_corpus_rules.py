"""The corpus rules R1–R5 and the diversity targets of the minimal-actions design (Task 7): computed by tools/coffee_coverage.py from CPU
sessions of the 40 programs. A failing rule is fixed in the corpus (config/programs), never by moving a threshold."""
import sys
from pathlib import Path

import pytest

from device_video.semantic.family_set import load_set
from device_video.semantic.procedures import load_procedures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from coffee_coverage import TARGET_SLOTS, coverage_rows, diversity_metrics, family_matrix, pair_matrix, procedure_matrix  # noqa: E402

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


@needs_scenes
def test_corpus_rule_R1_every_primitive_in_three_tasks_every_alias_and_procedure_used():
    fs = load_set("coffee_machine")
    m, pm = family_matrix(), procedure_matrix()
    short = {f: len(ids) for f, ids in m.items() if len(ids) < 3}
    assert not short, short
    used_aliases = {a for r in coverage_rows() for a in r["aliases"]}
    assert used_aliases == {a.id for a in fs.aliases}, sorted({a.id for a in fs.aliases} - used_aliases)
    assert set(pm) == set(load_procedures("coffee_machine")) and all(pm.values()), [p for p, ids in pm.items() if not ids]


@needs_scenes
def test_corpus_rule_R2_every_prop_referenced():
    d = diversity_metrics()
    assert not d["long_tail"]["props"], d["long_tail"]["props"]                  # every prop referenced by ≥ 2 sentences (design R2)
    assert all(n >= 2 for n in d["prop_sentences"].values()), d["prop_sentences"]


@needs_scenes
def test_corpus_rule_R3_two_forms_per_primitive():
    forms = diversity_metrics()["forms"]                                  # {primitive: [the distinct forms the corpus used]}
    fs = load_set("coffee_machine")
    one = [f for f in forms if len(forms[f]) < 2 and (fs.by_id[f].generic or len(fs.by_id[f].templates) >= 2) and f != "add"]   # add: one generic form exists
    assert not one, {f: forms[f] for f in one}


@needs_scenes
def test_corpus_rule_R4_five_tasks_interleave():
    d = diversity_metrics()
    assert len(d["interleaving"]) >= 5, d["interleaving"]


@needs_scenes
def test_corpus_rule_R5_five_new_primitive_object_pairs():
    d = diversity_metrics()
    assert len(d["new_pairs"]) >= 5, d["new_pairs"]


@needs_scenes
def test_diversity_targets_met():
    d = diversity_metrics()
    assert d["entropy"] >= 0.75, d["entropy"]
    assert d["tasks_per_primitive"]["min"] >= 3 and d["tasks_per_primitive"]["median"] >= 5, d["tasks_per_primitive"]
    thin = {s: v for s, v in d["slot_spread"].items() if s in TARGET_SLOTS and v["n"] < 3}
    assert not thin, thin
    assert d["pairs"] >= 60, d["pairs"]
    assert not d["long_tail"]["primitives"] and not d["long_tail"]["aliases"] and not d["long_tail"]["procedures"], d["long_tail"]
    assert len(d["interleaving"]) >= 5 and d["run_length_s"] > 0 and d["old"]["distinct_sentences"] == 86
