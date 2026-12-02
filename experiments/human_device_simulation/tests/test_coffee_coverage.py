"""The coffee task corpus (minimal-actions plan Task 7; corpus doc 2026-10-21-coffee-corpus-v2.md): 40 programs (15 drinks, 7 preparation,
18 maintenance, 12 rendered), every command accepted, every sub-goal satisfied; the coverage tool's rows count expanded sentences and name
their procedures; the matrices are primitives × tasks and procedures × tasks (tools/coffee_coverage.py; CPU only, built scenes)."""
import json
import sys
from pathlib import Path

import pytest

from device_video.semantic.family_set import load_set
from device_video.semantic.program import load_program
from device_video.paths import CONFIG_DIR

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from coffee_coverage import coverage_rows, family_matrix, procedure_matrix, totals_text, write_json, write_tables  # noqa: E402

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


@needs_scenes
def test_matrix_rows_are_the_seventeen_primitives_in_set_order():
    fs = load_set("coffee_machine"); m = family_matrix()
    assert list(m) == [f.id for f in fs.families] and len(m) == 17
    assert all(ids for ids in m.values()), [f for f, ids in m.items() if not ids]


@needs_scenes
def test_forty_programs_all_accepted_with_their_subgoals():
    rows = coverage_rows()
    assert len(rows) == 40 and [r["row"] for r in rows] == list(range(1, 41))
    assert all(r["accepted"] == r["n_actions"] and r["subgoals_ok"] == r["n_subgoals"] for r in rows), [r["id"] for r in rows if r["accepted"] != r["n_actions"] or r["subgoals_ok"] != r["n_subgoals"]]
    assert sum(r["rendered"] == "R" for r in rows) == 12
    assert {r["tier"] for r in rows} == {"drink", "preparation", "maintenance"} and sum(r["tier"] == "drink" for r in rows) == 15


@needs_scenes
def test_rows_count_expanded_sentences_and_name_their_procedures():
    latte = next(r for r in coverage_rows() if r["id"] == "latte")
    prog = load_program(CONFIG_DIR / "programs" / "coffee_latte.yaml")
    assert latte["n_actions"] == len(prog["actions"]) and "steam_until" in latte["procedures"] and latte["n_procs"] == 3
    assert latte["primitives"][0] == "pour" and "swirl" in latte["primitives"] and "lock" in latte["aliases"] and latte["interleaves"] is True
    pm = procedure_matrix()
    assert "coffee_latte" in pm["steam_until"] and "coffee_descale" in pm["descale"]


@needs_scenes
def test_json_and_markdown_agree(tmp_path):
    p = write_json(tmp_path / "cov.json"); doc = json.loads(p.read_text())
    assert doc["matrix"] == family_matrix() and doc["procedures"] == procedure_matrix() and doc["totals"] == totals_text(coverage_rows(), family_matrix())
    assert set(doc["metrics"]) >= {"entropy", "tasks_per_primitive", "distinct_ratio", "slot_spread", "pairs", "new_pairs", "long_tail", "interleaving", "run_length_s", "old"}
    write_tables(tmp_path)
    assert (tmp_path / "coffee_task_coverage.md").exists() and (tmp_path / "coffee_family_matrix.md").exists() and (tmp_path / "coffee_procedure_matrix.md").exists() \
        and "entropy" in (tmp_path / "coffee_diversity.md").read_text()
