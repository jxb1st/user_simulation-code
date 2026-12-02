"""Task 1: the Blender action space — every accept example parses to its family and args, every refuse example is refused with the
accepted forms, procedures load with their example args, the Blender slot patterns are registered in the shared parser."""
import pytest

from swsim import actions


@pytest.fixture(scope="module")
def fs():
    return actions.load_set()


def test_slot_patterns_registered(fs):
    from device_video.semantic import family_set
    for s in ("object", "axis", "amount", "modifier", "workspace", "shading", "mode", "frame", "node", "brush", "color"):
        assert s in family_set.SLOT_PATTERNS, s


def test_no_generic_families(fs):
    assert fs.families and all(not f.generic for f in fs.families)


def test_every_family_accept_example_parses(fs):
    for f in fs.families:
        assert f.examples["accept"], f.id
        for sentence, args in f.examples["accept"]:
            p = actions.parse(fs, sentence)
            assert p.family == f.id, (sentence, p.family)
            assert p.args == args, (sentence, p.args)
            assert p.alias is None, sentence


def test_every_alias_accept_example_parses(fs):
    assert fs.aliases
    for a in fs.aliases:
        for sentence, args in a.examples["accept"]:
            p = actions.parse(fs, sentence)
            assert p.family == a.alias_of, (sentence, p.family)
            assert p.alias == a.id, sentence
            assert p.args == args, (sentence, p.args)


def test_every_refuse_example_is_refused(fs):
    for unit in list(fs.families) + list(fs.aliases):
        for sentence in unit.examples["refuse"]:
            with pytest.raises(actions.Refusal) as e:
                actions.parse(fs, sentence)
            assert e.value.forms, sentence


def test_unknown_shape_refused_with_forms(fs):
    with pytest.raises(actions.Refusal) as e:
        actions.parse(fs, "make me a donut please")
    assert "listed forms" in e.value.message
    assert e.value.forms == actions.forms(fs)


def test_forms_lists_every_template(fs):
    n = sum(len(f.templates) for f in fs.families) + sum(len(a.templates) for a in fs.aliases)
    assert len(actions.forms(fs)) == n > 40


def test_trailing_period_and_case_are_tolerated(fs):
    p = actions.parse(fs, "Add a torus.")
    assert p.family == "add_primitive" and p.args == {"primitive": "torus"}


def test_procedures_load_and_parse(fs):
    procs = actions.load_procedures(fs)
    assert len(procs) >= 4
    for pid, p in procs.items():
        assert set(p.example_args) == set(p.params), pid
        for s in p.steps:
            actions.parse(fs, s.format(**p.example_args))


def test_expand_actions_substitutes_procedure_args(fs):
    procs = actions.load_procedures(fs)
    pid = next(iter(procs))
    sentences, prov = actions.expand_actions([{"proc": pid, "args": procs[pid].example_args}], procs)
    assert len(sentences) == len(procs[pid].steps) and prov[0]["proc"] == pid
