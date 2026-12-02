"""The coffee station's device logic on the ledger (2026-10-18): grinder, shot (grind size → time, bands), hot water, steam, knock,
scale + TARE, the three-position steam dial and the grind-size setting — driven end to end through Session.step."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_coffee_machine" / "scene.json").exists(), reason="scenes not built")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _dial_in(s):
    """Grind 18 g into the portafilter (the push, then the dial dose runs), tamp, lock it in, cup under the group (the default scene: 60 g of
    beans, lid closed)."""
    _ok(s.step("move the portafilter into the grinder cradle")); _ok(s.step("grind")); _ok(s.step("wait 9 seconds")); _ok(s.step("move the portafilter back where it was"))
    _ok(s.step("move the tamper onto the portafilter")); _ok(s.step("move the tamper back where it was"))
    _ok(s.step("move the portafilter into the group head")); _ok(s.step("move the cup under the group head"))


@needs_scenes
def test_grind_needs_lid_closed_and_beans():
    """The push (`grind`) is refused while the lid is off the hopper (a lift-off prop since plan 2 Task 4) or the hopper is empty (design §3);
    once admitted the dial's dose runs by itself: 3 s grind 6 g at the rest dose. Setting the basket in the cradle grinds nothing."""
    s = Session("coffee_machine")
    _ok(s.step("move the hopper lid onto the top deck")); _ok(s.step("move the portafilter into the grinder cradle"))
    fb = s.step("grind")
    assert fb["status"] == "rejected" and "put the hopper lid back on the hopper first" in fb["message"] and s.logic.ledger.amount("portafilter", "grounds") == 0
    _ok(s.step("move the hopper lid back where it was")); _ok(s.step("grind"))
    fb = _ok(s.step("wait 3 seconds"))
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(6.0) and "ground 6 g" in fb["message"]
    assert s.logic.ledger.amount("hopper", "beans") == pytest.approx(54.0)
    s2 = Session("coffee_machine")
    s2.logic.ledger.apply({"hopper": {"contents": {"beans": 0}}}); s2.logic.burr_well_g = 0.0   # the throat empty too (batch 6: else the grinder runs its 4 g out)
    _ok(s2.step("move the portafilter into the grinder cradle"))
    fb = s2.step("grind")
    assert fb["status"] == "rejected" and "beans" in fb["message"] and s2.logic.ledger.amount("portafilter") == 0


@needs_scenes
def test_dose_follows_grind_amount_dial():
    s = Session("coffee_machine")
    assert s.logic.dose_g() == pytest.approx(18.0)                       # the dial at rest
    _ok(s.step("turn the grind amount dial to 22 g"))
    assert s.logic.dose_g() == pytest.approx(22.0)
    _ok(s.step("move the portafilter into the grinder cradle")); _ok(s.step("grind")); _ok(s.step("wait 20 seconds"))
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(22.0)          # the basket holds 22 g since plan 2 Task 5: the whole dose fits
    _ok(s.step("turn the grind amount dial to 10 g"))
    assert s.logic.dose_g() == pytest.approx(10.0)


def test_shot_time_bands():
    from device_video.semantic.device_logic import CoffeeMachineLogic as C
    assert C.shot_time_s(8, 60.0) == pytest.approx(31.2, abs=0.05) and C.shot_time_s(7, 60.0) == pytest.approx(33.7, abs=0.05)
    assert C.shot_time_s(14, 60.0) == pytest.approx(20.0, abs=0.05) and C.shot_time_s(3, 60.0) == pytest.approx(46.6, abs=0.05)
    assert C.shot_time_s(8, 30.0) == pytest.approx(18.1, abs=0.05)
    assert C.verdict("2 cup", 31.2) == "in range" and C.verdict("2 cup", 20.0) == "too fast — grind finer" and C.verdict("2 cup", 46.6) == "choked — grind coarser"
    assert C.verdict("1 cup", 18.1) == "in range" and C.verdict("1 cup", 14.0) == "too fast — grind finer"


@needs_scenes
def test_shot_spans_several_waits():
    s = Session("coffee_machine"); _dial_in(s)
    _ok(s.step("press the 2 CUP key"))
    fb = _ok(s.step("wait 2 seconds"))
    assert "shot running" in fb["message"] and s.logic.ledger.amount("cup") == 0
    fb = _ok(s.step("wait 30 seconds"))
    assert s.logic.ledger.amount("cup", "espresso") == pytest.approx(60.0) and "60 mL in 30.0 s" in fb["message"] and "in range" in fb["message"]   # the dial at rest = size 8.5
    assert s.logic.ledger.flag("cup", "crema") and s.logic.ledger.amount("water_tank") == pytest.approx(1140.0)
    assert s.logic.ledger.amount("portafilter", "grounds") == pytest.approx(18.0) and s.logic.ledger.flag("portafilter", "puck")
    assert s.state_text().count("cup 60 mL of espresso with crema") == 1


@needs_scenes
def test_a_key_press_runs_whatever_the_basket_allows():
    """Minimal-actions re-cut (design Part D 1): a 1 CUP / 2 CUP press is never refused for the basket's sake — without the portafilter
    the programmed volume runs as water through the open group head, an empty basket likewise, and a tamped shot with nothing under
    the group head runs into the drip tray; the tamper onto a locked portafilter is still refused (it is not on the counter)."""
    s = Session("coffee_machine")
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 5 seconds"))
    assert s.logic.shot["kind"] == "water" and s.logic.tray_ml() == pytest.approx(60.0) and s.logic.group_dirty is False
    s1 = Session("coffee_machine"); _ok(s1.step("move the portafilter into the group head"))
    _ok(s1.step("press the 1 CUP key")); _ok(s1.step("wait 5 seconds"))
    assert s1.logic.shot["kind"] == "water" and s1.logic.ledger.amount("drip_tray", "water") == pytest.approx(30.0)
    s2 = Session("coffee_machine"); _dial_in(s2); _ok(s2.step("move the cup back where it was"))
    _ok(s2.step("press the 1 CUP key")); _ok(s2.step("wait 40 seconds"))
    assert s2.logic.shot["kind"] == "espresso" and s2.logic.ledger.amount("drip_tray", "espresso") == pytest.approx(30.0)
    fb = s2.step("move the tamper onto the portafilter")
    assert fb["status"] == "rejected" and "group head" in fb["message"]                  # the portafilter is locked in: not on the counter


@needs_scenes
def test_contents_travel_with_the_container():
    s = Session("coffee_machine")
    _ok(s.step("move the dosing cup into the grinder cradle")); _ok(s.step("grind")); _ok(s.step("wait 9 seconds"))
    assert s.logic.ledger.amount("dosing_cup", "grounds") == pytest.approx(18.0)
    _ok(s.step("move the dosing cup onto the scale"))
    assert s.logic.ledger.amount("dosing_cup", "grounds") == pytest.approx(18.0) and s.logic.ledger.amount("portafilter") == 0


@needs_scenes
def test_hot_water_into_glass_under_outlet():
    s = Session("coffee_machine")
    _ok(s.step("move the glass under the hot water outlet"))
    _ok(s.step("turn the steam dial to hot water"))
    fb = _ok(s.step("wait 8 seconds"))
    assert s.logic.ledger.amount("glass", "hot_water") == pytest.approx(120.0) and s.logic.ledger.amount("water_tank") == pytest.approx(1080.0)
    assert "hot water" in fb["message"] and s.ex.steps[-1]["effects"] == ["fx_hot_water", "display"]
    _ok(s.step("turn the steam dial to off"))
    fb = _ok(s.step("wait 2 seconds"))
    assert s.logic.ledger.amount("glass") == pytest.approx(120.0) and s.ex.steps[-1]["effects"] == ["display"]    # only the panel of the powered machine (on by default)


@needs_scenes
def test_steam_needs_milk_and_foams_after_6_s():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter into the group head"))                          # frees the jug's place (see test_coffee_place_occupied…)
    _ok(s.step("move the jug under the steam wand"))
    _ok(s.step("turn the steam dial to steam"))
    fb = _ok(s.step("wait 4 seconds"))
    assert "no milk" in fb["message"] and not s.logic.ledger.flag("jug", "foamed") and s.logic.ledger.amount("drip_tray") == pytest.approx(40.0)   # condensate at 10 mL/s (minimal-actions Part D 3)
    s.logic.ledger.apply({"jug": {"contents": {"milk": 150}}})
    fb = _ok(s.step("wait 8 seconds"))
    assert s.logic.ledger.flag("jug", "foamed") and "foamed" in fb["message"] and s.ex.steps[-1]["effects"] == ["fx_steam", "display"]


@needs_scenes
def test_knock_clears_puck():
    s = Session("coffee_machine")
    s.logic.ledger.apply({"portafilter": {"contents": {"grounds": 18}, "flags": {"tamped": True, "puck": True}}})
    _ok(s.step("move the portafilter onto the knock box"))
    assert s.logic.ledger.flag("portafilter", "puck")                                 # setting it down knocks nothing: the knock does
    fb = _ok(s.step("knock out the puck"))
    assert s.logic.ledger.amount("portafilter") == 0 and not s.logic.ledger.flag("portafilter", "puck") and not s.logic.ledger.flag("portafilter", "tamped")
    assert s.logic.ledger.amount("knock_box", "puck") == 1 and "dropped" in fb["message"]


@needs_scenes
def test_scale_display_and_tare():
    s = Session("coffee_machine")
    _ok(s.step("move the portafilter onto the scale"))
    assert s.ex.steps[-1]["display"] == {"scale": "450.0"}
    _ok(s.step("press the TARE key"))
    assert s.ex.steps[-2]["display"] == {"scale": "0.0"}                              # the press step (the release follows it)
    _ok(s.step("move the portafilter back where it was"))
    assert s.ex.steps[-1]["display"] == {"scale": "-450.0"}
    assert "scale -450.0" in s.state_text()


@needs_scenes
def test_steam_dial_positions_and_grind_size():
    s = Session("coffee_machine")
    _ok(s.step("turn the steam dial to hot water"))
    assert s.state.joints["steam_dial"] == pytest.approx(-1.0) and "steam dial hot water" in s.state_text()
    _ok(s.step("turn the steam dial to steam"))
    assert s.state.joints["steam_dial"] == pytest.approx(1.0) and "steam dial steam" in s.state_text()
    _ok(s.step("turn the steam dial to off"))
    assert s.state.joints["steam_dial"] == pytest.approx(0.0)
    _ok(s.step("turn the grind size dial to 7"))
    assert s.logic.grind_size() == pytest.approx(7.0) and s.state.joints["grind_size"] == pytest.approx(2.1 * (7 - 8.5) / 7.5)
    _ok(s.step("turn the grind size dial to fine"))
    assert s.logic.grind_size() == pytest.approx(3.0) and "grind size 3" in s.state_text()
    fb = s.step("turn the grind size dial to 20")
    assert fb["status"] == "rejected"


# ---- 2026-10-18 review fixes
@needs_scenes
def test_a_shot_over_a_non_container_runs_into_the_tray_and_hot_water_drains_to_the_tray():
    s = Session("coffee_machine"); _dial_in(s)
    _ok(s.step("move the cup back where it was")); _ok(s.step("move the tamper under the group head"))
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 40 seconds"))
    assert s.logic.ledger.amount("drip_tray", "espresso") == pytest.approx(60.0)                # the tamper holds nothing: the shot lands in the tray
    s2 = Session("coffee_machine"); _ok(s2.step("move the tamper under the hot water outlet"))
    _ok(s2.step("turn the steam dial to hot water")); fb = _ok(s2.step("wait 5 seconds"))          # no KeyError: the water goes to the tray
    assert "drip tray" in fb["message"] and s2.logic.ledger.amount("drip_tray", "water") > 0


@needs_scenes
def test_shot_follows_the_cup_and_stops_when_the_portafilter_is_unlocked():
    s = Session("coffee_machine"); _dial_in(s); _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 8 seconds"))
    _ok(s.step("move the cup back where it was")); _ok(s.step("wait 25 seconds"))
    L = s.logic.ledger
    assert 0 < L.amount("cup", "espresso") < 30 and L.amount("drip_tray", "espresso") > 20     # the rest ran into the drip tray
    s2 = Session("coffee_machine"); _dial_in(s2); _ok(s2.step("press the 2 CUP key")); _ok(s2.step("wait 8 seconds"))
    _ok(s2.step("move the portafilter back where it was"))
    assert s2.logic.shot["done"] and "stopped" in s2.logic.last_shot and s2.logic.ledger.amount("cup", "espresso") < 30


@needs_scenes
def test_shot_overflows_into_the_drip_tray_when_the_cup_is_full():
    s = Session("coffee_machine"); _ok(s.step("pour 200 mL of milk from the milk carton into the cup")); _dial_in(s)
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 40 seconds"))
    assert s.logic.shot["done"] and "ran" in s.logic.last_shot                                  # the shot finished, it did not run forever
    assert s.logic.ledger.amount("drip_tray", "espresso") > 59 and s.logic.ledger.amount("cup") == pytest.approx(200.0)


@needs_scenes
def test_pouring_the_espresso_out_clears_the_crema():
    s = Session("coffee_machine"); _dial_in(s); _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 35 seconds"))
    assert s.logic.ledger.flag("cup", "crema")
    _ok(s.step("move the cup back where it was")); _ok(s.step("pour the espresso from the cup into the glass"))
    assert not s.logic.ledger.flag("cup", "crema") and "fx_cup_crema" not in s.logic.state_fx_for("cup")


@needs_scenes
def test_substance_words_map_back_to_ledger_keys():
    s = Session("coffee_machine"); _ok(s.step("move the glass under the hot water outlet")); _ok(s.step("turn the steam dial to hot water"))
    _ok(s.step("wait 5 seconds")); _ok(s.step("turn the steam dial to off")); _ok(s.step("move the glass back where it was"))
    _ok(s.step("pour the hot water from the glass into the cup"))
    assert s.logic.ledger.amount("cup", "hot_water") > 0


@needs_scenes
def test_grinding_needs_the_lid_closed_beans_and_a_basket():
    s = Session("coffee_machine"); _ok(s.step("move the hopper lid onto the top deck")); _ok(s.step("move the portafilter into the grinder cradle"))
    fb = s.step("grind")
    assert fb["status"] == "rejected" and "put the hopper lid back on the hopper first" in fb["message"]
    s1 = Session("coffee_machine"); fb = s1.step("move the cup into the grinder cradle")
    assert fb["status"] == "rejected" and "portafilter" in fb["message"] and "dosing cup" in fb["message"]
    s2 = Session("coffee_machine", initial_state={"hopper": {"contents": {"beans": 0.0}}, "device": {"burr_well_g": 0.0}})   # the throat empty too (batch 6)
    _ok(s2.step("move the portafilter into the grinder cradle"))
    fb = s2.step("grind")
    assert fb["status"] == "rejected" and "beans" in fb["message"]


@needs_scenes
def test_feedback_has_no_doubled_article_for_relation_places():
    s = Session("coffee_machine"); fb = s.step("move the jug under the steam wand")
    assert "the under" not in fb["message"] and "under the steam wand" in fb["message"]
    _ok(s.step("move the portafilter into the group head")); fb = _ok(s.step("move the jug under the steam wand"))
    assert "the under" not in fb["message"] and "under the steam wand" in fb["message"]


# ---------------------------------------------------------------- continuous fills (coffee exemplar plan 1, 2026-10-19)

@needs_scenes
def test_fill_meshes_are_no_longer_switched_by_state_fx():
    s = Session("coffee_machine")
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug"))
    ids = [x for st in s.ex.steps for x in st.get("state_fx", [])]
    assert not [x for x in ids if ("_fill_" in x and "ice_bucket" not in x) or "fx_hopper_beans" in x], ids      # the ice bucket's "full of ice" mesh stays a state effect


@needs_scenes
def test_pour_step_carries_a_level_entry_with_the_fitted_amount():
    s = Session("coffee_machine")
    _ok(s.step("pour 30 mL of milk from the milk carton into the jug"))
    lv = s.ex.steps[-1]["level"]
    assert [(e["id"], e["v0"], e["v1"], e["capacity"]) for e in lv] == [("fx_jug_fill", 0.0, 30.0, 350.0)]
    assert lv[0]["height_m"] == pytest.approx(0.084, abs=1e-3) and lv[0]["carries"] == ["fx_jug_foam"]
    assert lv[0]["substance"] == "milk"                                                   # the fill renders as what it holds
    _ok(s.step("pour 20 mL of milk from the milk carton into the jug"))
    assert (s.ex.steps[-1]["level"][0]["v0"], s.ex.steps[-1]["level"][0]["v1"]) == (30.0, 50.0)
    _ok(s.step("pour 400 mL of milk from the milk carton into the jug"))         # only 300 fits
    assert s.ex.steps[-1]["level"][0]["v1"] == pytest.approx(350.0)


@needs_scenes
def test_shot_wait_chunks_carry_cup_levels():
    s = Session("coffee_machine")
    for c in ("move the portafilter into the grinder cradle", "grind", "wait 9 seconds", "move the portafilter back where it was",
              "move the tamper onto the portafilter", "move the tamper back where it was", "move the portafilter into the group head",
              "move the glass under the group head", "press the 2 CUP key"):
        _ok(s.step(c))
    _ok(s.step("wait 30 seconds"))
    lv = [e for st in s.ex.steps if st["action"] == "idle" for e in st.get("level", []) if e["id"] == "fx_glass_fill"]
    assert lv and lv[-1]["v1"] == pytest.approx(60.0, abs=1.0) and lv[0]["v0"] == 0.0
    tank = [e for st in s.ex.steps if st["action"] == "idle" for e in st.get("level", []) if e["id"] == "fx_tank_fill"]
    assert tank and tank[-1]["v1"] < tank[0]["v0"]                                 # the tank drains while the shot runs


@needs_scenes
def test_initial_levels_are_on_the_settle_step():
    s = Session("coffee_machine")
    lv = {e["id"]: e for e in s.ex.steps[0].get("level", [])}
    assert lv["fx_tank_fill"]["v0"] == lv["fx_tank_fill"]["v1"] == 1200.0 and lv["fx_hopper_fill"]["v1"] == 60.0 and "fx_jug_fill" not in lv


@needs_scenes
def test_pour_hold_is_proportional_to_the_amount():
    """Plan 1 Task 5: the tilt hold (= the stream and the level event) is moved / POUR_RATE, at least 0.5 s; no fixed lead."""
    s = Session("coffee_machine")
    _ok(s.step("pour 30 mL of milk from the milk carton into the jug")); a = s.ex.steps[-1]["pour_s"]
    _ok(s.step("pour 150 mL of milk from the milk carton into the jug")); b = s.ex.steps[-1]["pour_s"]
    assert a == pytest.approx(0.5) and b == pytest.approx(2.5)


def test_session_uses_the_coffee_expander():
    from device_video.semantic.coffee_families import CoffeeExpander
    from device_video.semantic.families import Expander
    s = Session("coffee_machine"); assert isinstance(s.ex, CoffeeExpander)
    assert isinstance(Session("microwave_v2").ex, Expander) and not isinstance(Session("microwave_v2").ex, CoffeeExpander)


@needs_scenes
def test_every_new_prop_is_within_reach():
    s = Session("coffee_machine")
    for c in ("move the cloth onto the top deck", "move the cloth back where it was", "move the grinder brush onto the top deck", "move the grinder brush back where it was",
              "move the hopper lid onto the top deck", "move the hopper lid back where it was", "move the descaler beside the machine", "move the descaler back where it was"):
        _ok(s.step(c))
    assert all(r.status == "planned" for r in s.results)


@needs_scenes
def test_moves_of_the_respaced_and_new_props_compile_within_reach():
    """Plan 2 Task 4: the props re-spaced around the sink and the new props on the counter compile (the executor's IK lean solver
    raises "out of reach" otherwise); the old cartridge and the burr live on the device and are moved by Tasks 8 / 9."""
    from device_video import run as run_mod
    from device_video.semantic.program import write_sequence
    s = Session("coffee_machine")
    to = {"knock box": "onto the scale", "bean bag": "onto the scale", "descaler": "onto the scale", "glass cup": "onto the scale", "ice bucket": "under the group head", "cleaning disc": "under the group head"}
    for pid in ("ice bucket", "scoop", "bean bag", "knock box", "cloth", "cleaning disc", "tablet tub", "wdt tool", "new filter cartridge", "grinder brush", "glass cup", "descaler"):
        _ok(s.step(f"move the {pid} {to.get(pid, 'onto the top deck')}")); _ok(s.step(f"move the {pid} back where it was"))
    _ok(s.step("move the cloth into the sink")); _ok(s.step("move the cloth back where it was"))
    _ok(s.step("move the hopper lid onto the top deck")); _ok(s.step("move the hopper onto the scale")); _ok(s.step("move the hopper back where it was"))
    _ok(s.step("move the hopper lid back where it was"))                 # the hopper twists off / onto its seat (TWIST_RAD): the scale is its place off the grinder, the deck the lid's
    s.finish()
    seq, header = s.sequence("test_task4_reach_compile")
    path = write_sequence(seq, header, Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic/test_task4_reach_compile/sequence.yaml"))
    assert run_mod.run_main(str(path), seed=37, force=True, until="compile") == 0


@needs_scenes
def test_the_lid_on_its_own_seat_is_home_and_the_hopper_moves_only_without_its_lid():
    """Review fix (plan 2 Task 4): naming a prop's own seat ("the lid onto the hopper", "the hopper onto the hopper seat") puts it back
    home, so the grinder and the bean pour agree on "lid on" (one logic method); the lid goes on only while the hopper is seated and
    the hopper moves only with its lid off (a lid home that does not follow the hopper would float)."""
    s = Session("coffee_machine")
    _ok(s.step("move the hopper lid onto the top deck"))
    fb = _ok(s.step("move the hopper lid onto the hopper"))
    assert s.state.obj_at["hopper_lid"] == "prop_home.hopper_lid" and "hopper_lid" not in s.logic.at and s.logic.hopper_lid_on()
    assert "moved the hopper lid to the hopper lid's place" in fb["message"] and "to into" not in fb["message"] and "on the counter" not in fb["message"]
    fb = s.step("add 120 g of beans into the hopper")
    assert fb["status"] == "rejected" and "take the hopper lid off the hopper first" in fb["message"]     # the pour and the grinder agree
    _ok(s.step("move the portafilter into the grinder cradle"))
    s = Session("coffee_machine")
    fb = s.step("move the hopper onto the scale")
    assert fb["status"] == "rejected" and "take the hopper lid off first" in fb["message"]
    _ok(s.step("move the hopper lid onto the top deck")); _ok(s.step("move the hopper onto the scale"))
    for c in ("move the hopper lid onto the hopper", "move the hopper lid back where it was"):
        fb = s.step(c)
        assert fb["status"] == "rejected" and "put the hopper back on its seat first" in fb["message"], c
    _ok(s.step("move the hopper onto the hopper seat"))
    assert s.state.obj_at["hopper"] == "prop_home.hopper" and "hopper" not in s.logic.at
    _ok(s.step("move the hopper lid back where it was"))
    assert s.logic.hopper_lid_on() and s.logic.at == {}


@needs_scenes
def test_the_old_filter_cartridge_is_reached_only_with_the_tank_out():
    """Review fix (plan 2 Task 4): the old cartridge sits on the tank floor inside the machine; it is picked from above only while the
    water tank is slid out."""
    s = Session("coffee_machine")
    fb = s.step("move the old filter cartridge onto the scale")
    assert fb["status"] == "rejected" and "slide the water tank out first" in fb["message"]
    _ok(s.step("open the water tank"))
    _ok(s.step("move the old filter cartridge onto the scale"))
    assert s.state.obj_at["filter_cartridge"] == "scale_place"
    grasp = s.graph.by_id["filter_cartridge"].extra["grasps"]["top"]
    assert grasp["grip_template"] == "pinch" and grasp["approach_dir"] == pytest.approx([0.0, 0.0, 1.0])   # from above (needs the rebuilt scene.json)


# ---- plan 2 Task 5: the state machine's new fields, the CLEAN / DESCALE lights and the device block of a program's start state
from device_video.semantic import scene_graph as SG


@needs_scenes
def test_start_state_sets_device_fields_and_shows_the_light():
    s = Session("coffee_machine", initial_state={"device": {"clean_light": True, "wand_dirty": True}, "ledger": {"drip_tray": {"contents": {"water": 400.0}}}})
    g = SG.build(s.graph, s.state, s.logic, s.ex.t)
    assert g["nodes"]["coffee_machine"]["attrs"]["clean_light"] is True and g["nodes"]["coffee_machine"]["attrs"]["tray_ml"] == 400.0
    settle = s.ex.steps[0]; assert {"fx_led_clean_on", "fx_wand_milk"} <= set(settle["state_fx"])


# one case per key of the device block: (start value, graph node, attribute, expected value in the initial graph)
START_KEYS = [
    ("power", True, "coffee_machine", "power", True),
    ("filter", "double", "coffee_machine", "filter", "double"),
    ("programmed_ml", {"2 cup": 45.0}, "coffee_machine", "programmed_ml", {"1 cup": 30.0, "2 cup": 45.0}),
    ("group_dirty", True, "coffee_machine", "group_dirty", True),
    ("wand_dirty", True, "coffee_machine", "wand_dirty", True),
    ("filter_age", 60, "coffee_machine", "filter_age", 60),
    ("clean_light", True, "coffee_machine", "clean_light", True),
    ("descale_light", True, "coffee_machine", "descale_light", True),
    ("grinder_clean", False, "coffee_machine", "grinder_clean", False),
    ("backflush_cycles", 2, "coffee_machine", "backflush_cycles", 2),
    ("tamped_kpa", 15.0, "portafilter", "tamped_kpa", 15.0),
    ("distributed", True, "portafilter", "distributed", True),
    ("milk_temp_c", 60.0, "jug", "milk_temp_c", 60.0),
    ("foam_ml", 40.0, "jug", "foam_ml", 40.0),
    ("swirled", True, "jug", "swirled", True),
    ("tapped", True, "jug", "tapped", True),
    ("warm", ["glass_cup"], "glass_cup", "warm", True),
    ("rosetta", ["glass_cup"], "glass_cup", "rosetta", True),
    ("clean", {"jug": False}, "jug", "clean", False),
]


@needs_scenes
@pytest.mark.parametrize("key,value,node,attr,expected", START_KEYS, ids=[c[0] for c in START_KEYS])
def test_every_device_start_key_reaches_the_initial_graph(key, value, node, attr, expected):
    dev = {key: value}
    if key == "tamped_kpa":                                                   # a tamp pressure needs grounds in the basket; it sets the tamped flag
        s = Session("coffee_machine", initial_state={"device": dev, "ledger": {"portafilter": {"contents": {"grounds": 18}}}})
        assert s.graphs[0]["nodes"]["portafilter"]["attrs"]["tamped"] is True
    else:
        s = Session("coffee_machine", initial_state={"device": dev})
    assert s.graphs[0]["nodes"][node]["attrs"][attr] == expected


@needs_scenes
def test_device_start_state_fails_loudly():
    with pytest.raises(KeyError, match="no_such_field"):
        Session("coffee_machine", initial_state={"device": {"no_such_field": True}})
    with pytest.raises(KeyError, match="ledger.drip_tray"):                   # derived attributes name where they come from
        Session("coffee_machine", initial_state={"device": {"tray_ml": 400}})
    with pytest.raises(KeyError, match="at"):
        Session("coffee_machine", initial_state={"device": {"locked": True}})
    with pytest.raises(KeyError):
        Session("coffee_machine", initial_state={"devices": {"clean_light": True}})     # an unknown block is a ledger row that does not exist
    for bad in ({"clean_light": "yes"}, {"filter": "triple"}, {"filter_age": -1}, {"filter_age": True}, {"programmed_ml": {"3 cup": 30}},
                {"warm": ["sink"]}, {"clean": {"hopper": False}}, {"clean": {"jug": "no"}}):
        with pytest.raises(ValueError):
            Session("coffee_machine", initial_state={"device": bad})
    with pytest.raises(KeyError, match="both"):
        Session("coffee_machine", initial_state={"ledger": {"cup": {"contents": {"milk": 10}}}, "cup": {"contents": {"milk": 20}}})


@needs_scenes
def test_lights_and_wand_film_follow_the_fields():
    s = Session("coffee_machine")
    assert not {"fx_led_clean_on", "fx_led_descale_on", "fx_wand_milk"} & set(s.ex.steps[0].get("state_fx", []))   # nothing lit by default
    s.logic.descale_light = True
    assert s.logic.state_fx_delta(["device"]) == ["fx_led_descale_on"]
    s.logic.descale_light = False
    assert s.logic.state_fx_delta(["device"]) == ["-fx_led_descale_on"]
    s.logic.wand_dirty = True
    assert s.logic.state_fx_delta(["steam_wand"]) == ["fx_wand_milk"]


@needs_scenes
def test_the_power_and_filter_lights_follow_the_machine():
    """Plan 3 Task 1: fx_led_power_on while the power is on (from frame 0 by default; the POWER press shows / hides it), fx_led_filter_on
    while the double wall filter is selected (the FILTER SIZE press, or a start state)."""
    s = Session("coffee_machine")
    fx0 = s.ex.steps[0]["state_fx"]
    assert "fx_led_power_on" in fx0 and "fx_led_filter_on" not in fx0
    _ok(s.step("select the double wall filter"))
    press = [x for x in s.ex.steps if x["action"] == "press"]
    assert press[-1]["state_fx"] == ["fx_led_filter_on"]
    _ok(s.step("select the single wall filter"))
    press = [x for x in s.ex.steps if x["action"] == "press"]
    assert press[-1]["state_fx"] == ["-fx_led_filter_on"]
    _ok(s.step("turn the machine off"))
    press = [x for x in s.ex.steps if x["action"] == "press"]
    assert press[-1]["state_fx"] == ["-fx_led_power_on"]
    _ok(s.step("turn the machine on"))
    assert [x for x in s.ex.steps if x["action"] == "press"][-1]["state_fx"] == ["fx_led_power_on"]
    off = Session("coffee_machine", initial_state={"device": {"power": False, "filter": "double", "clean_light": True}})
    assert not {"fx_led_power_on", "fx_led_filter_on", "fx_led_clean_on"} & set(off.ex.steps[0].get("state_fx", []))   # lights need power (ruling)
    _ok(off.step("turn the machine on"))
    assert [x for x in off.ex.steps if x["action"] == "press"][-1]["state_fx"] == ["fx_led_clean_on", "fx_led_filter_on", "fx_led_power_on"]


@needs_scenes
def test_turning_the_machine_off_darkens_every_light_and_on_relights_them():
    """Plan 3 Task 1 ruling: every panel light is shown only while the power is on."""
    lit = {"fx_led_power_on", "fx_led_filter_on", "fx_led_clean_on", "fx_led_descale_on"}
    s = Session("coffee_machine", initial_state={"device": {"filter": "double", "clean_light": True, "descale_light": True}})
    assert lit <= set(s.ex.steps[0]["state_fx"])
    _ok(s.step("turn the machine off"))
    assert [x for x in s.ex.steps if x["action"] == "press"][-1]["state_fx"] == sorted(f"-{x}" for x in lit)
    assert s.logic.clean_light and s.logic.descale_light and s.logic.filter == "double"        # the conditions hold; only the lights are dark
    _ok(s.step("turn the machine on"))
    assert [x for x in s.ex.steps if x["action"] == "press"][-1]["state_fx"] == sorted(lit)


@needs_scenes
def test_device_start_state_is_in_words_and_on_the_state_line():
    s = Session("coffee_machine", initial_state={"device": {"clean_light": True, "descale_light": True, "wand_dirty": True, "clean": {"glass_cup": False}},
                                                 "ledger": {"water_tank": {"contents": {"water": 1000}}}})
    for words in (s.initial_words, s.state_text()):
        assert "CLEAN light on" in words and "DESCALE light on" in words and "steam wand dirty" in words and "glass cup dirty" in words, words
    assert "water tank 1000 mL of water" in s.initial_words
    assert "light" not in Session("coffee_machine").state_text()                         # the default state line is unchanged


@needs_scenes
def test_portafilter_holds_22_g():
    s = Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 22}}}})
    assert s.logic.ledger.capacity["portafilter"] == 22.0 and s.graphs[0]["nodes"]["portafilter"]["attrs"]["grounds_g"] == 22.0


@needs_scenes
def test_programmed_volume_drives_the_shot():
    """Review fix (plan 2 Task 5): a programmed volume is what the key brews, and the tank check asks for it."""
    s = Session("coffee_machine", initial_state={"device": {"programmed_ml": {"2 cup": 45}}})
    _dial_in(s)
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait 32 seconds"))
    shot = s.graphs[-1]["nodes"]["coffee_machine"]["attrs"]["last_shot"]
    assert shot["target_ml"] == 45.0 and shot["stopped"] is False and shot["ml"] == pytest.approx(45.0)
    assert s.logic.ledger.amount("cup", "espresso") == pytest.approx(45.0)
    s2 = Session("coffee_machine", initial_state={"device": {"programmed_ml": {"2 cup": 45}}, "ledger": {"water_tank": {"contents": {"water": 50}}}})
    _dial_in(s2)
    _ok(s2.step("press the 2 CUP key"))                                       # 50 mL in the tank is enough for a 45 mL program (it was not for 60)


@needs_scenes
def test_tamp_pressure_and_tamped_flag_have_one_knob():
    """Review fix (plan 2 Task 5): device.tamped_kpa sets the ledger's tamped flag; the flag set directly, without a pressure, is refused
    with the fix named; a spent puck needs only puck: true."""
    s = Session("coffee_machine", initial_state={"device": {"tamped_kpa": 5}, "ledger": {"portafilter": {"contents": {"grounds": 18}}}})
    pf = s.graphs[0]["nodes"]["portafilter"]["attrs"]
    assert pf["tamped"] is True and pf["tamped_kpa"] == 5.0
    with pytest.raises(ValueError, match="device.tamped_kpa"):
        Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 18}, "flags": {"tamped": True}}}})
    with pytest.raises(ValueError, match="drop the flag"):
        Session("coffee_machine", initial_state={"device": {"tamped_kpa": 15}, "ledger": {"portafilter": {"contents": {"grounds": 18}, "flags": {"tamped": False}}}})
    with pytest.raises(ValueError, match="needs grounds"):
        Session("coffee_machine", initial_state={"device": {"tamped_kpa": 15}})
    s = Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 18}, "flags": {"puck": True}}}, "at": {"portafilter": "group_locked"}})
    pf = s.graphs[0]["nodes"]["portafilter"]["attrs"]
    assert pf["puck"] is True and pf["tamped_kpa"] == 0.0 and pf["tamped"] is False
    s = Session("coffee_machine", initial_state={"ledger": {"portafilter": {"contents": {"grounds": 18}}}})   # the legacy tamper move sets both
    for c in ("move the tamper onto the portafilter", "move the tamper back where it was"):
        _ok(s.step(c))
    assert s.graphs[-1]["nodes"]["portafilter"]["attrs"]["tamped"] is True and s.graphs[-1]["nodes"]["portafilter"]["attrs"]["tamped_kpa"] == 15.0


# ---------------------------------------------------------------- the printed meanings follow the code (whole-plan review, Important 10)
def _meaning(fid):
    import yaml
    from device_video.paths import CONFIG_DIR
    fams = yaml.safe_load((CONFIG_DIR / "families" / "coffee_machine.yaml").read_text())["families"]
    return next(f["meaning"] for f in fams if f["id"] == fid)


def _num(fid, pattern):
    """The numbers the regex `pattern` captures in the meaning line of family `fid` (fails loudly when the line does not say them)."""
    import re
    m = re.search(pattern, _meaning(fid))
    assert m, (fid, pattern, _meaning(fid))
    vals = tuple(float(v) for v in m.groups())
    return vals[0] if len(vals) == 1 else vals


def test_the_family_meanings_print_the_logic_constants():
    """The primitives' meanings in config/families/coffee_machine.yaml name the logic's numbers (the user model reads them)."""
    from device_video.semantic.device_logic import CoffeeMachineLogic as L
    assert _num("grind", r"(\d+) g/s") == L.GRIND_RATE_G_S
    assert _num("tamp", r"(\d+) − (\d+)·kPa/(\d+) mm") == (L.HEAP_MM, L.HEAP_MM - L.PUCK_MM, L.TAMP_FIRM_KPA) and _num("tamp", r"≥ (\d+) mm") == L.PUCK_MIN_MM
    for word, kpa in L.TAMP_WORDS.items():
        assert _num("tamp", rf"{word} (\d+)") == kpa
    assert _num("pour", r"(\d+) mL/s at (\d+)°") == (L.MILK_POUR_MLS, L.MILK_TILT_DEG) and _num("pour", r"≥ (\d+) mL of foam") == L.ROSETTA_FOAM_ML
    assert _num("press", r"\((\d+) s / (\d+) s with a tablet\)") == (L.CYCLES["backflush"]["hold_s"], L.CYCLES["clean"]["hold_s"])
    assert _num("press", r"\(2 CUP, (\d+) s\)") == L.CYCLES["descale"]["hold_s"]
    assert _num("turn", r"\((\d+)–(\d+) g\)") == L.DOSE_G and _num("turn", r"\((\d+)–(\d+), fine") == L.GRIND_SIZE_RANGE


def test_the_coffee_press_holds_ten_seconds_and_a_generic_press_five():
    """The coffee machine's typed press is held up to 10 s (the manual run, the cycle holds: minimal-actions design Part A row 4); the
    generic executor keeps 5 s, and the text the other devices' users read still says so."""
    from device_video.semantic.action_space import QUANTITY_SLOTS
    from device_video.semantic.coffee_families import CoffeeExpander
    from device_video.semantic.families import Expander
    assert "from 0.05 to 5 s" in QUANTITY_SLOTS["<seconds>"]
    assert CoffeeExpander.PRESS_HOLD_S == (0.05, 10.0) and Expander.PRESS_HOLD_S == (0.05, 5.0)
    from device_video.semantic.device_logic import CoffeeMachineLogic
    assert max(c["hold_s"] for c in CoffeeMachineLogic.CYCLES.values()) <= CoffeeExpander.PRESS_HOLD_S[1]


@needs_scenes
def test_a_typed_ten_second_press_is_accepted_on_the_coffee_machine_and_refused_past_it():
    s = Session("coffee_machine")
    assert s.step("press the tare key for 10 seconds")["status"] == "ok"
    fb = s.step("press the tare key for 11 seconds")
    assert fb["status"] == "rejected" and "10 s" in fb["message"], fb
    fb = Session("microwave_v2").step("press the Start key for 10 seconds")
    assert fb["status"] == "rejected" and "5 s" in fb["message"], fb


@needs_scenes
def test_the_milk_never_steams_past_100_c():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}}}, "at": {"portafilter": "scale_place"}})
    _ok(s.step("swing out the steam wand to 40°")); _ok(s.step("move the jug under the steam wand")); _ok(s.step("turn the steam dial to steam"))
    _ok(s.step("wait 20 seconds"))                                     # 4 + 5 × 20 = 104 °C uncapped
    assert s.logic.milk_temp_c == pytest.approx(100.0) and s.logic.foam_ml == pytest.approx(120.0)


# ---- minimal-actions plan Task 4: steam, hot water, wait until, read — the logic driven by primitive sentences
@needs_scenes
def test_steam_with_nothing_under_the_wand_purges_into_the_tray():
    s = Session("coffee_machine")
    _ok(s.step("swing out the steam wand to 40°")); _ok(s.step("turn the steam dial to steam")); _ok(s.step("wait 2 seconds")); _ok(s.step("turn the steam dial to off"))
    assert s.logic.ledger.amount("drip_tray", "water") == pytest.approx(20.0) and s.logic.wand_inside_clean is True and s.logic.wand_dirty is False


@needs_scenes
def test_leaving_steam_after_foaming_puts_the_film_on_the_wand():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}}}, "at": {"portafilter": "scale_place"}})   # the portafilter's home crowds jug_place
    _ok(s.step("swing out the steam wand to 40°")); _ok(s.step("move the jug under the steam wand")); _ok(s.step("turn the steam dial to steam"))
    _ok(s.step("wait 8 seconds")); _ok(s.step("turn the steam dial to off"))
    assert s.logic.foam_ml == pytest.approx(80.0) and s.logic.milk_temp_c == pytest.approx(44.0) and s.logic.wand_dirty is True
    off = [st for st in s.ex.steps if st["action"] == "rotate"][-1]
    assert "fx_wand_milk" in off.get("state_fx", [])


@needs_scenes
def test_sixty_ml_of_hot_water_warms_the_cup_and_emptying_after_forty_five_cleans_it():
    s = Session("coffee_machine", initial_state={"device": {"clean": {"glass_cup": False}}})
    _ok(s.step("move the glass cup under the hot water outlet")); _ok(s.step("turn the steam dial to hot water")); _ok(s.step("wait 4 seconds"))
    _ok(s.step("turn the steam dial to off"))
    assert "glass_cup" in s.logic.warm and s.logic.clean["glass_cup"] is False
    _ok(s.step("pour everything from the glass cup into the sink"))
    assert s.logic.clean["glass_cup"] is True and s.logic.ledger.amount("glass_cup") == 0


@needs_scenes
def test_the_basket_is_clean_after_forty_five_ml_through_it():
    s = Session("coffee_machine", initial_state={"device": {"clean": {"portafilter": False}}})
    _ok(s.step("move the portafilter under the hot water outlet")); _ok(s.step("turn the steam dial to hot water")); _ok(s.step("wait 3 seconds"))
    _ok(s.step("turn the steam dial to off"))
    assert s.logic.clean["portafilter"] is True and s.logic.ledger.amount("drip_tray", "water") == pytest.approx(45.0)


@needs_scenes
def test_wait_until_the_cup_holds_45_ml_ends_the_chunk_at_the_crossing():
    s = Session("coffee_machine")
    _ok(s.step("move the glass cup under the hot water outlet")); _ok(s.step("turn the steam dial to hot water"))
    fb = _ok(s.step("wait until the glass cup holds 45 mL of hot water"))
    assert s.results[-1].normalized["duration_s"] == pytest.approx(3.0) and s.logic.ledger.amount("glass_cup", "hot_water") == pytest.approx(45.0)
    assert "waited 3 s until the glass cup holds 45 mL of hot water" in fb["message"]


@needs_scenes
def test_wait_until_an_already_true_condition_takes_no_time():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 150.0}}}})
    fb = _ok(s.step("wait until the jug holds 100 mL of milk"))
    assert fb["elapsed_s"] == 0.0 and "already" in fb["message"]


@needs_scenes
def test_wait_until_refuses_at_once_when_nothing_can_change_it():
    s = Session("coffee_machine")
    fb = s.step("wait until the scale reads 18 g")
    assert fb["status"] == "rejected" and "the scale reads 18 g" in fb["message"] and "nothing" in fb["message"]


@needs_scenes
def test_wait_until_refuses_after_the_cap_and_changes_nothing():
    s = Session("coffee_machine")
    _ok(s.step("move the glass cup under the hot water outlet")); _ok(s.step("turn the steam dial to hot water"))
    tank = s.logic.tank_ml()
    fb = s.step("wait until the glass cup holds 300 mL of hot water for at most 5 seconds")
    assert fb["status"] == "rejected" and "5 s" in fb["message"] and s.logic.tank_ml() == tank and s.logic.ledger.amount("glass_cup") == 0


@needs_scenes
def test_thick_foam_is_refused_when_the_jug_has_no_room():
    s = Session("coffee_machine", initial_state={"ledger": {"jug": {"contents": {"milk": 300.0}}}, "at": {"portafilter": "scale_place"}})
    _ok(s.step("swing out the steam wand to 40°")); _ok(s.step("move the jug under the steam wand")); _ok(s.step("turn the steam dial to steam"))
    fb = s.step("wait until the milk is thick foam")
    assert fb["status"] == "rejected" and "230" in fb["message"]


@needs_scenes
def test_read_the_scale_and_the_lights():
    s = Session("coffee_machine", initial_state={"device": {"descale_light": True}})
    fb = _ok(s.step("read the scale"))
    assert "0.0 g" in fb["message"] and fb["elapsed_s"] > 0
    assert "on" in _ok(s.step("check the DESCALE light"))["message"]
    assert "1200 mL" in _ok(s.step("check the water tank"))["message"]
