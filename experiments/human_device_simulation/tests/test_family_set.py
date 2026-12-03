# tests/test_family_set.py — the coffee machine's family table after the minimal-actions re-cut (plan 2026-10-21, Task 1):
# 17 primitives (≥ 3 forms each), 12 aliases (static args or computed), the parser's order (primitives, aliases, generic).
import pytest
from device_video.semantic import family_set as FS

PRIMITIVES = ["look_at", "read", "wait", "press", "turn", "open", "close", "move", "pour", "add",
              "grind", "distribute", "tamp", "knock", "swirl", "tap", "wipe", "trim", "wash", "soak", "date_dial", "press_together", "unscrew_tip", "screw_tip", "clear_tip", "serve"]
ALIASES = ["power", "select_filter", "tare", "stop", "set_dose", "set_grind_size", "lock", "unlock", "dose", "empty", "swing_out_wand", "latte_art"]
COMPUTED = {"power", "select_filter", "stop", "unlock", "latte_art"}


def _fs():
    fs = FS.load_set("coffee_machine"); assert fs is not None; return fs


def test_set_has_the_seventeen_primitives_and_twelve_aliases():
    fs = _fs()
    assert [f.id for f in fs.families] == PRIMITIVES
    assert [a.id for a in fs.aliases] == ALIASES
    assert {a.id for a in fs.aliases if a.computed} == COMPUTED
    assert all(a.alias_of in fs.by_id for a in fs.aliases)
    assert {f.id for f in fs.families if f.generic} == {"look_at", "press", "turn", "open", "close", "move", "add"}


def test_every_primitive_has_at_least_three_forms():
    fs = _fs()
    assert all(len(f.templates) >= 3 for f in fs.families if not f.generic), [(f.id, len(f.templates)) for f in fs.families if not f.generic]
    assert all(len(f.examples["accept"]) >= 2 and f.examples["refuse"] for f in fs.families)
    assert all(a.examples["accept"] and a.examples["refuse"] for a in fs.aliases)


def _examples(kind):
    fs = _fs()
    out = [(f.id, None, ex) for f in fs.families for ex in f.examples[kind]]
    out += [(a.alias_of, a.id, ex) for a in fs.aliases for ex in a.examples[kind]]
    return out


@pytest.mark.parametrize("fid,alias,ex", _examples("accept"))
def test_accept_examples_parse_to_their_family(fid, alias, ex):
    sentence, args = ex
    req = FS.parse_with(_fs(), sentence)
    assert req.family == fid and req.alias == alias and {k: req.args[k] for k in args} == args


@pytest.mark.parametrize("fid,alias,sentence", _examples("refuse"))
def test_refuse_examples_do_not_parse_to_that_family(fid, alias, sentence):
    try:
        req = FS.parse_with(_fs(), sentence)
    except ValueError:
        return
    assert (req.family, req.alias) != (fid, alias)


def test_static_alias_builds_the_primitive_arguments():
    r = FS.parse_with(_fs(), "set the dose to 16 g")
    assert (r.family, r.alias, r.args) == ("turn", "set_dose", {"ref": "the grind amount dial", "to": "16 g"})
    r = FS.parse_with(_fs(), "empty the knock box into the sink")
    assert (r.family, r.alias, r.args) == ("pour", "empty", {"pourqty": "everything", "src": "the knock box", "dst": "the sink"})


def test_computed_alias_keeps_its_own_slots():
    r = FS.parse_with(_fs(), "select the double wall filter")
    assert (r.family, r.alias, r.args) == ("press", "select_filter", {"filter": "double wall"})


def test_alias_beats_the_generic_form():
    r = FS.parse_with(_fs(), "turn the machine on")
    assert (r.family, r.alias, r.args) == ("press", "power", {"on_off": "on"})


def test_wait_until_and_read_forms_parse():
    fs = _fs()
    r = FS.parse_with(fs, "wait until the shot stops for at most 40 seconds")
    assert (r.family, r.alias, r.args) == ("wait", None, {"cond": "the shot stops", "dur": "40 seconds"})
    assert FS.parse_with(fs, "wait until the grinder stops").args == {"cond": "the grinder stops"}
    assert FS.parse_with(fs, "wait 3 seconds").args == {"dur": "3 seconds"}
    assert FS.parse_with(fs, "check the water tank").family == "read"
    assert FS.parse_with(fs, "read the scale").args == {"ref": "the scale"}


def test_pour_forms_parse_levels_and_manner():
    fs = _fs()
    r = FS.parse_with(fs, "pour up to 1000 mL of water from the water pitcher into the water tank")
    assert (r.family, r.args) == ("pour", {"pourqty": "up to 1000 mL", "substance": "water", "src": "the water pitcher", "dst": "the water tank"})
    r = FS.parse_with(fs, "pour everything from the jug into the glass cup slowly")
    assert (r.family, r.args["pourqty"], r.args["manner"]) == ("pour", "everything", "slowly")
    r = FS.parse_with(fs, "pour 150 mL of milk from the milk carton into the jug")
    assert r.args == {"pourqty": "150 mL", "substance": "milk", "src": "the milk carton", "dst": "the jug"}


def test_the_old_macro_sentences_no_longer_parse():
    fs = _fs()
    for s in ("descale the machine", "preheat the cup", "backflush the group head 5 times", "steam the milk for 8 seconds",
              "weigh the portafilter", "dispense 120 mL of hot water into the glass cup", "rinse the jug under the hot water outlet",
              "set the grind size dial to 7", "pause for 3 seconds"):            # the last two: generic forms of families the set dropped (set, a second wait grammar)
        with pytest.raises(ValueError):
            FS.parse_with(fs, s)


def test_missing_set_is_none():
    assert FS.load_set("printer_generic") is None
