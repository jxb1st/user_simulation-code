"""pour / add (coffee station, 2026-10-18): one command picks the source up, pours into the destination and sets the source back;
amounts are capped by the ledger; the executor's `pour` primitive compiles and returns the prop home."""
import json
from pathlib import Path

import numpy as np
import pytest

from device_video.semantic.families import parse_action
from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def test_parse_pour_and_add_forms():
    a = parse_action("pour 18 g of grounds from the dosing cup into the portafilter")
    assert a.family == "pour" and a.args == {"qty": "18 g", "substance": "grounds", "src": "the dosing cup", "dst": "the portafilter"}
    a = parse_action("pour the espresso from the cup into the glass")
    assert a.family == "pour" and a.args["qty"] is None and a.args["substance"] == "espresso"
    a = parse_action("pour half of the milk from the milk carton into the jug")
    assert a.args["qty"] == "half" and a.args["substance"] == "milk"
    a = parse_action("pour all from the water pitcher into the water tank")
    assert a.args["qty"] == "all" and a.args["substance"] is None
    a = parse_action("add 3 scoops of ice into the glass")
    assert a.family == "add" and a.args == {"qty": "3 scoops", "substance": "ice", "dst": "the glass"}


@needs_scenes
def test_pour_grounds_into_portafilter():
    s = Session("coffee_machine")
    _ok(s.step("move the dosing cup into the grinder cradle")); _ok(s.step("grind")); _ok(s.step("wait 9 seconds")); _ok(s.step("move the dosing cup back where it was"))
    fb = _ok(s.step("pour the grounds from the dosing cup into the portafilter"))
    step = next(st for st in reversed(s.ex.steps) if st["action"] == "pour")
    assert step["prop"] == "dosing_cup" and step["over"] == "prop_home.portafilter" and step["substance"] == "grounds" and step["amount"] == pytest.approx(18.0)
    assert step["unit"] == "g" and step["fx"] == "fx_dosing_cup_pour" and "dip" not in step and step["duration_s"] > 6.0
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0) and s.logic.ledger.amount("dosing_cup") == 0
    assert s.state.obj_at["dosing_cup"] == "prop_home.dosing_cup"
    assert "poured 18 g of grounds from the dosing cup into the portafilter" in fb["message"] and "the portafilter holds 18 g of grounds" in fb["message"]
    assert "fx_portafilter_grounds" in step["state_fx"] and "-fx_dosing_cup_grounds" in step["state_fx"]


@needs_scenes
def test_pour_from_empty_source_is_refused():
    s = Session("coffee_machine")
    fb = s.step("pour the espresso from the cup into the glass")
    assert fb["status"] == "rejected" and fb["code"] == "precondition_failed" and "empty" in fb["message"]
    s.logic.ledger.apply({"cup": {"contents": {"espresso": 60}}})
    fb = s.step("pour 100 mL of milk from the cup into the glass")
    assert fb["status"] == "rejected" and "no milk" in fb["message"]


@needs_scenes
def test_add_caps_to_room():
    s = Session("coffee_machine")
    s.logic.ledger.apply({"cup": {"contents": {"espresso": 150}}})
    fb = _ok(s.step("add 3 scoops of ice into the cup"))
    assert s.logic.ledger.amount("cup", "ice") == pytest.approx(50.0) and "2 scoops of the 3 asked" in fb["message"] and "the cup is full" in fb["message"]
    assert s.logic.ledger.amount("ice_bucket", "ice") == pytest.approx(200.0)


@needs_scenes
def test_add_beans_needs_lid_open():
    """Plan 2 Task 4: the lid is a lift-off prop; beans go in only while it is off the hopper (not at its home on the rim)."""
    s = Session("coffee_machine")
    fb = s.step("add 120 g of beans into the hopper")
    assert fb["status"] == "rejected" and "take the hopper lid off the hopper first" in fb["message"]
    _ok(s.step("move the hopper lid onto the top deck"))
    fb = _ok(s.step("add 120 g of beans into the hopper"))
    assert s.logic.ledger.amount("hopper", "beans") == pytest.approx(180.0) and s.logic.ledger.amount("bean_bag", "beans") == pytest.approx(130.0)
    step = next(st for st in reversed(s.ex.steps) if st["action"] == "pour")
    assert step["prop"] == "bean_bag" and step["over"] == "prop_home.hopper" and not [x for x in step.get("state_fx", []) if "fx_hopper_beans" in x]   # the bean level is a level event (plan 1 Task 4)
    assert "poured 120 g of beans from the bean bag into the hopper" in fb["message"]


@needs_scenes
def test_add_ice_uses_the_scoop():
    s = Session("coffee_machine")
    fb = _ok(s.step("add 2 scoops of ice into the glass"))
    step = next(st for st in reversed(s.ex.steps) if st["action"] == "pour")
    assert step["prop"] == "scoop" and step["dip"] == "bucket_dip" and step["over"] == "prop_home.glass" and step["amount"] == pytest.approx(50.0)
    assert s.logic.ledger.amount("glass", "ice") == pytest.approx(50.0) and s.state.obj_at["scoop"] == "prop_home.scoop"
    assert {"fx_glass_icecube1", "fx_glass_icecube2"} <= set(step["state_fx"]) and "2 scoops of ice" in fb["message"]


@needs_scenes
def test_pour_all_and_half():
    s = Session("coffee_machine")
    fb = _ok(s.step("pour half of the milk from the milk carton into the jug"))
    assert s.logic.ledger.amount("jug", "milk") == pytest.approx(350.0) and "350 mL of the 500 mL asked" in fb["message"] and "the jug is full" in fb["message"]
    _ok(s.step("slide out the water tank"))                                           # a pour into the tank needs it slid out (minimal-actions Task 5)
    fb = _ok(s.step("pour all from the water pitcher into the water tank"))
    assert s.logic.ledger.amount("water_tank", "water") == pytest.approx(2000.0) and s.logic.ledger.amount("water_pitcher") == pytest.approx(700.0)
    assert "the water tank is full" in fb["message"]
    fb = s.step("pour 100 mL of water from the water pitcher into the water tank")
    assert fb["status"] == "rejected" and "full" in fb["message"]


@needs_scenes
def test_pour_families_unavailable_on_the_range():
    s = Session("induction_range")
    fb = s.step("pour 2/5 cup of water from the stockpot into the saucepan")
    assert fb["status"] == "rejected" and fb["code"] == "unsupported" and "nothing to pour here" in fb["message"]
    assert not s.space["families"]["pour"]["available"] and s.space["families"]["pour"]["reason"].startswith("nothing to pour here")


@needs_scenes
def test_pour_compiles_and_returns_home():
    """The executor's pour primitive: pick up, carry over the destination, tilt and hold, set back — the prop ends at its home pose."""
    from device_video import run as run_mod
    from device_video.semantic.program import write_sequence
    s = Session("coffee_machine")
    _ok(s.step("pour 120 mL of milk from the milk carton into the jug"))
    _ok(s.step("add 2 scoops of ice into the glass"))
    s.finish()
    seq, header = s.sequence("test_pour_compile")
    path = write_sequence(seq, header, Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic/test_pour_compile/sequence.yaml"))
    assert run_mod.run_main(str(path), seed=37, force=True, until="compile") == 0
    run_dir = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/test_pour_compile_seed37")
    tg = np.load(run_dir / "targets.npz", allow_pickle=True)
    meta = json.loads((run_dir / "targets.json").read_text())
    for pid in ("milk_carton", "scoop"):
        track = tg[f"prop.{pid}"]
        assert np.linalg.norm(track[-1][:3] - track[0][:3]) < 0.004, pid                     # back where it was
        assert np.ptp(track[:, 2]) > 0.08, pid                                               # it was lifted
    ev = [e for e in meta["events"] if e.get("type") == "effect"]
    assert {e["id"] for e in ev} >= {"fx_milk_carton_pour", "fx_scoop_ice"}


@needs_scenes
def test_pour_level_event_spans_the_tilt_hold(tmp_path):
    """The compiled pour carries one `level` event over exactly the tilt-hold interval (plan 1 Task 4)."""
    from device_video import run as run_mod
    from device_video.motion import Targets
    s = Session("coffee_machine", seed=37)
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug"))
    seq, _ = s.sequence("test_pour_level", "level test")
    p = tmp_path / "test_pour_level.yaml"
    import yaml
    p.write_text(yaml.safe_dump(seq, sort_keys=False))
    run_mod.run_main(str(p), seed=37, force=True, until="compile")
    tg = Targets.load(str(Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs/test_pour_level_seed37/targets")))
    ev = [e for e in tg.events if e["type"] == "level" and e["id"] == "fx_jug_fill"]       # the settle step adds zero-length events for the fills that start non-empty
    st = [e for e in tg.events if e["type"] == "step" and e["action"] == "pour"][0]
    assert len(ev) == 1 and st["t_start"] < ev[0]["t0"] < ev[0]["t1"] < st["t_end"]
    assert all(e["v0"] == e["v1"] and e["t0"] == 0.0 for e in tg.events if e["type"] == "level" and e["id"] != "fx_jug_fill")
    assert ev[0]["t1"] - ev[0]["t0"] == pytest.approx(st["pour_s"], abs=0.02) and ev[0]["v1"] == pytest.approx(150.0)
    assert ev[0]["substance"] == "milk"                                                   # the bake colours the fill by it (fx.fill_materials)
