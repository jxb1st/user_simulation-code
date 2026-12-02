"""config/primitive_clips.yaml → one program per primitive (config/programs/prim_<family>.yaml): the clip shown beside the primitive on
the Action space page (one clip per primitive, 2026-10-21)."""
import pytest
import yaml

from device_video import primitive_clips as C
from device_video.semantic.family_set import load_set, parse_with


def test_clips_config_covers_every_primitive_of_the_set_once_in_table_order():
    clips = C.load_clips()
    fs = load_set("coffee_machine")
    assert [c["id"] for c in clips] == [f.id for f in fs.families] and len(clips) == 17
    for c in clips:
        assert c["scene"] == "coffee_machine" and c["view"] in C.VIEWS and 1 <= len(c["sentences"]) <= 2
        assert c["slot"] == len(c["before"]) and isinstance(c["after"], list) and c["note"]


def test_every_clip_sentence_parses_to_its_primitive():
    fs = load_set("coffee_machine")
    for c in C.load_clips():
        for s in c["sentences"]:
            assert parse_with(fs, s).family == c["id"], (c["id"], s)


def test_program_yaml_has_the_setup_the_primitive_sentences_and_the_metadata():
    clips = {c["id"]: c for c in C.load_clips()}
    p = C.program_yaml(clips["close"])
    assert p["program_id"] == "prim_close" and p["scene"] == "coffee_machine" and p["seed"] == 37 and p["goal"] == "close the drip tray"
    assert p["actions"] == ["open the drip tray", "close the drip tray"] and "start_state" not in p
    assert p["primitive"] == {"family": "close", "slot": 1, "n": 1} and "view" not in p["primitive"]      # the view is the page's concern
    w = C.program_yaml(clips["wait"])
    assert w["actions"] == ["press the 1 CUP key", "wait until the shot stops"] and w["start_state"]["at"]["portafilter"] == "group_locked"
    assert w["primitive"]["slot"] == 1 and w["goal"] == "wait until the shot stops"


def test_write_programs_writes_seventeen_files_idempotently(tmp_path):
    clips = C.load_clips()
    paths = C.write_programs(clips, tmp_path)
    assert [p.name for p in paths] == [f"prim_{c['id']}.yaml" for c in clips] and len(paths) == 17
    assert (tmp_path / "prim_grind.yaml").read_text().startswith(C.HEADER)
    prog = yaml.safe_load((tmp_path / "prim_grind.yaml").read_text())
    assert prog["primitive"]["family"] == "grind" and prog["actions"] == ["grind 14 g"] and prog["start_state"] == {"at": {"portafilter": "cradle_rest"}}
    assert C.write_programs(clips, tmp_path) == paths


def _cfg(tmp_path, clips):
    p = tmp_path / "clips.yaml"
    p.write_text(yaml.safe_dump({"scene": "coffee_machine", "clips": clips}, sort_keys=False, allow_unicode=True))
    return p


def _raw(c):
    return {"id": c["id"], "view": c["view"], "sentences": c["sentences"], "before": c["before"], "after": c["after"], "note": c["note"],
            **({"start_state": c["start_state"]} if c["start_state"] else {})}


def test_load_clips_rejects_another_family_s_sentence_a_missing_primitive_a_duplicate_and_a_bad_view(tmp_path):
    good = [_raw(c) for c in C.load_clips()]
    with pytest.raises(ValueError, match="parses as press"):
        C.load_clips(_cfg(tmp_path, [{**good[0], "sentences": ["press the POWER key"]}] + good[1:]))       # look_at given a press sentence
    with pytest.raises(ValueError, match="missing"):
        C.load_clips(_cfg(tmp_path, good[1:]))
    with pytest.raises(ValueError, match="twice"):
        C.load_clips(_cfg(tmp_path, good + [good[0]]))
    with pytest.raises(ValueError, match="view"):
        C.load_clips(_cfg(tmp_path, [{**good[0], "view": "top"}] + good[1:]))
    with pytest.raises(ValueError, match="not an action sentence"):
        C.load_clips(_cfg(tmp_path, [{**good[0], "sentences": ["dance"]}] + good[1:]))


def test_load_clips_returns_the_config_s_order_sorted_into_table_order(tmp_path):
    good = [_raw(c) for c in C.load_clips()]
    assert [c["id"] for c in C.load_clips(_cfg(tmp_path, list(reversed(good))))] == [c["id"] for c in good]
