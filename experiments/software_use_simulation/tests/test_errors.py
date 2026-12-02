"""Task 8: the novice-error catalogue (config/errors/blender.yaml) and its application to a program's plan."""
import pytest

from swsim import actions, errors, programs


@pytest.fixture(scope="module")
def cat():
    return errors.load_errors()


def test_catalogue_has_entries_with_sources(cat):
    assert len(cat) >= 10
    ids = [e.id for e in cat]
    assert len(ids) == len(set(ids))
    for e in cat:
        assert e.kind in ("drop", "replace") and e.symptom and e.words and e.sessions, e.id
        assert e.visible in (True, False)


def test_every_entry_names_a_program_and_matches_a_step(cat):
    fs = actions.load_set()
    for e in cat:
        prog = programs.load_program(e.program)
        assert any(e.match in s for s in prog.sentences), (e.id, e.match)
        if e.kind == "replace":
            actions.parse(fs, e.replacement)


def test_apply_changes_exactly_one_step(cat):
    for e in cat:
        prog = programs.load_program(e.program)
        out, changed = errors.apply(e, prog.sentences)
        assert changed == 1
        if e.kind == "drop":
            assert len(out) == len(prog.sentences) - 1
        else:
            assert len(out) == len(prog.sentences) and e.replacement in out


def test_spec_for_the_user_agent(cat):
    e = cat[0]
    spec = errors.spec(e)
    assert spec["kind"] == e.kind and spec["match"] == e.match and (spec.get("with") == e.replacement if e.kind == "replace" else "with" not in spec)


def test_by_program_groups_everything(cat):
    by = errors.by_program(cat)
    assert set(by) <= set(programs.list_programs()) and sum(len(v) for v in by.values()) == len(cat)
