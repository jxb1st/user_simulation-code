"""Semantic action layer (ACTION_SPACE.md): referring expressions on the real scenes, quantities, action sentences,
family expansion into executable steps, and the generalization checks of Sec. 8 (CPU only; needs the built scenes)."""
import copy
from pathlib import Path

import numpy as np
import pytest

from device_video.semantic import quantities as Q
from device_video.semantic.device_logic import make_logic
from device_video.semantic.families import Expander, parse_action
from device_video.semantic.grounding import Grounder, parse_ref
from device_video.semantic.state import State
from device_video.semantic.vocab import SceneGraph

SCENES = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes")
needs_scenes = pytest.mark.skipif(not (SCENES / "kitchen_induction_range" / "scene.json").exists(), reason="scenes not built")


@pytest.fixture(scope="module")
def range_env():
    g = SceneGraph("induction_range")
    return g, State.initial(g, make_logic(g.dev)), Grounder(g)


@pytest.fixture(scope="module")
def mw_env():
    g = SceneGraph("microwave_v2")
    return g, State.initial(g, make_logic(g.dev)), Grounder(g)


def test_quantities_parse_and_normalize():
    assert Q.parse_quantity("2/5 cup").base == pytest.approx(96.0) and Q.parse_quantity("1/4 cup").base == pytest.approx(60.0)
    assert Q.parse_quantity("80 mL").kind == "volume" and Q.parse_quantity("two tablespoons").base == 30.0
    assert Q.parse_fraction("60%") == 0.6 and Q.parse_fraction("halfway") == 0.5 and Q.parse_fraction("0.37") == 0.37 and Q.parse_fraction("fully") == 1.0
    assert Q.parse_duration("two and a half minutes") == 150.0 and Q.parse_duration("0.4 s") == 0.4
    assert Q.parse_extent("a quarter turn clockwise")[0] == pytest.approx(np.pi / 2)
    assert Q.parse_extent("90 degrees counter-clockwise")[0] == pytest.approx(-np.pi / 2)
    with pytest.raises(ValueError):
        Q.parse_fraction("1.5")
    with pytest.raises(ValueError):
        Q.parse_quantity("five")                     # no unit
    knob = {"type": "knob", "level_deg": 30.0}
    assert Q.parse_setting("level 5", knob).value == 5 and Q.parse_setting("high", knob).value == 8 and Q.parse_setting("off", knob).value == 0
    assert Q.parse_setting("2:25", {"type": "dial"}).value == 145.0
    assert Q.parse_setting("400 °F", {"type": "device"}).kind == "temperature_f"


def test_parse_action_sentences():
    a = parse_action("press the Start key twice with my right hand")
    assert a.family == "press" and a.args["ref"] == "the Start key" and a.args["times"] == "twice" and a.hand == "right"
    assert parse_action("open the microwave door to 37%").args["frac"] == "37%"
    assert parse_action("turn the second knob from the left to level 3").family == "turn"
    assert parse_action("move the saucepan onto the front-left zone").args["rel"] == "onto"
    assert parse_action("pour 2/5 cup of water from the kettle into the pot").family == "pour"
    assert parse_action("set the knob I just turned to off").family == "set"
    with pytest.raises(ValueError):
        parse_action("make a latte")


def test_parse_ref_structure():
    r = parse_ref("the second knob from the left")
    assert r.head == "knob" and ("ordinal", 2, "x", -1) in r.mods
    r = parse_ref("the knob controlling the rear-right zone")
    assert r.head == "knob" and r.posts[0][0] == "controlling" and r.posts[0][1].head == "zone"
    assert parse_ref("the key in the top row").row == 0 and parse_ref("it").frame == "history"


@needs_scenes
@pytest.mark.parametrize("phrase,expected", [
    ("the front-left zone knob", "knob_fl"), ("the knob controlling the rear-right zone", "knob_rr"), ("the second knob from the left", "knob_rl"),
    ("the rightmost knob", "knob_rr"), ("the Bake key", "key_bake"), ("the key labeled Set Clock", "key_set_clock"), ("the + key", "key_up"),
    ("the key below Bake", "key_light"), ("the top-left key", "key_bake"), ("the key right of Bake", "key_quick_bake"),
    ("the second key from the left in the top row", "key_quick_bake"), ("the bottom-right key", "key_start_time"),
    ("the pot nearest to me", "stockpot"), ("the big pot", "stockpot"), ("the pan on the counter", "saucepan"),
    ("the stockpot on the front-right zone", "stockpot"), ("the front-left zone", "zone_fl"), ("the front zone on my left", "zone_fl"),
    ("the oven door", "oven_door"), ("the door of the range", "oven_door"),
])
def test_grounding_on_the_range(range_env, phrase, expected):
    g, st, G = range_env
    r = G.ground(phrase, st)
    assert r.ok and r.entity.id == expected, (phrase, r.reason, [c.id for c in r.candidates])


@needs_scenes
@pytest.mark.parametrize("phrase,expected", [
    ("the microwave door", "door"), ("the dial", "dial"), ("the Start key", "key_start_30s"), ("the key labeled Popcorn", "key_popcorn"),
    ("the top-left key", "key_auto_cook"), ("the key below Microwave", "key_clock"), ("the key right of Grill", "key_microwave"),
    ("the bottom-left key", "key_stop_eco"), ("the cup nearest to me", "mug"), ("the bowl on my right", "bowl"), ("the turntable", "cavity_place"),
])
def test_grounding_on_the_microwave(mw_env, phrase, expected):
    g, st, G = mw_env
    r = G.ground(phrase, st)
    assert r.ok and r.entity.id == expected, (phrase, r.reason, [c.id for c in r.candidates])


@needs_scenes
def test_ambiguity_and_not_found_are_reported(range_env):
    g, st, G = range_env
    r = G.ground("the left knob", st)
    assert not r.ok and r.reason == "ambiguous_reference" and {c.id for c in r.candidates} == {"knob_fl", "knob_rl"}
    r = G.ground("the zone nearest to me", st)
    assert not r.ok and r.reason == "ambiguous_reference"                  # front-left and front-right tie
    r = G.ground("the kettle", st)
    assert not r.ok and r.reason.startswith("target_not_found")
    r = G.ground("the microwave on the left", st)
    assert not r.ok                                                       # a modifier is never dropped to force a match


@needs_scenes
def test_reference_follows_the_scene_not_a_dictionary(range_env):
    """Swapping two pots changes what 'the pot nearest to me' and 'the pan on the front-left zone' bind to."""
    g, st, G = range_env
    st2 = copy.deepcopy(st)
    st2.positions["saucepan"], st2.positions["stockpot"] = st.positions["stockpot"].copy(), st.positions["saucepan"].copy()
    assert G.ground("the pot nearest to me", st).entity.id == "stockpot"
    assert G.ground("the pot nearest to me", st2).entity.id == "saucepan"
    assert G.ground("the pot on the front-right zone", st2).entity.id == "saucepan"


@needs_scenes
def test_history_reference(range_env):
    g, st, G = range_env
    st2 = copy.deepcopy(st)
    st2.remember("turn", g.by_id["knob_rl"])
    assert G.ground("the knob I just turned", st2).entity.id == "knob_rl" and G.ground("it", st2).entity.id == "knob_rl"


@needs_scenes
def test_family_generalizes_over_the_opening_fraction(mw_env):
    g, _, _ = mw_env
    for frac, expected in (("25%", -0.3625), ("0.37", -0.5365), ("fully", -1.45)):
        st = State.initial(g, make_logic(g.dev))
        ex = Expander(g, st, st.logic)
        r = ex.run(parse_action(f"open the microwave door to {frac}"))
        assert r.status == "planned", r.feedback
        pull = next(s for s in ex.steps if s["action"] == "pull")
        assert pull["to"] == pytest.approx(expected, abs=1e-3) and pull["part"] == "door" and pull["hand"] == "left"
    st = State.initial(g, make_logic(g.dev))
    r = Expander(g, st, st.logic).run(parse_action("open the microwave door to 150%"))
    assert r.status == "rejected" and "unsupported_value" in r.feedback


@needs_scenes
def test_family_generalizes_over_references_and_levels(range_env):
    g, _, _ = range_env
    for phrase, part, level in (("the front-left zone", "knob_fl", 5), ("the second knob from the left", "knob_rl", 3), ("the knob controlling the rear-right zone", "knob_rr", 7)):
        st = State.initial(g, make_logic(g.dev))
        ex = Expander(g, st, st.logic)
        r = ex.run(parse_action(f"set {phrase} to level {level}"))
        assert r.status == "planned", r.feedback
        turns = [s for s in ex.steps if s["action"] == "rotate"]
        assert turns[-1]["part"] == part and turns[-1]["to"] == pytest.approx(level * np.pi / 6, abs=1e-3)
        assert all(abs(b["to"] - a["to"]) <= np.radians(75) + 1e-3 for a, b in zip(turns, turns[1:]))      # re-grips every ≤ 75°
        assert turns[-1]["display"][f"zone_{part[-2:]}"][-1] == str(level)                                  # the zone display follows the device state
    st = State.initial(g, make_logic(g.dev))
    r = Expander(g, st, st.logic).run(parse_action("set the front-left zone to level 5.3"))
    assert r.status == "rejected" and "unsupported_value" in r.feedback


@needs_scenes
def test_top_level_of_the_knob_scale_is_reachable(range_env):
    """Level 9 = 270° = 4.7124 rad sits 0.0024 rad past the knob's written joint range [0, 4.71]: within the half-degree tolerance, clamped to the limit."""
    g, _, _ = range_env
    for phrase in ("level 9", "max"):
        st = State.initial(g, make_logic(g.dev)); ex = Expander(g, st, st.logic)
        r = ex.run(parse_action(f"turn the front-left knob to {phrase}"))
        assert r.status == "planned", r.feedback
        turns = [s for s in ex.steps if s["action"] == "rotate"]
        assert turns[-1]["to"] == pytest.approx(4.71, abs=1e-6)
        assert turns[-1]["display"]["zone_fl"][-1] == "9" and st.logic.levels["fl"] == 9
    st = State.initial(g, make_logic(g.dev))
    r = Expander(g, st, st.logic).run(parse_action("turn the front-left knob to level 10"))
    assert r.status == "rejected" and "0–9 levels" in r.feedback


@needs_scenes
def test_keypad_setting_and_display_follow_device_logic(range_env):
    g, _, _ = range_env
    st = State.initial(g, make_logic(g.dev))
    ex = Expander(g, st, st.logic)
    r = ex.run(parse_action("set the oven to 400 °F"))
    assert r.status == "planned" and r.normalized["presses"] == [{"key": "key_bake", "times": 1}, {"key": "key_up", "times": 2}]
    presses = [s for s in ex.steps if s["action"] == "press"]
    assert [s["display"]["oven"] for s in presses] == ["350", "375", "400"] and all(s["mechanism"] == "contact_dynamics" for s in presses)
    r = Expander(g, State.initial(g, make_logic(g.dev)), st.logic).run(parse_action("set the oven to 390 °F"))
    assert r.status == "rejected"


@needs_scenes
def test_preconditions_and_unsupported_capabilities(range_env):
    g, _, _ = range_env
    st = State.initial(g, make_logic(g.dev))
    ex = Expander(g, st, st.logic)
    assert "precondition_failed" in ex.run(parse_action("open the oven door to 60%")).feedback
    assert "precondition_failed" in ex.run(parse_action("move the stockpot onto the front-right zone")).feedback     # already there
    r = ex.run(parse_action("pour 2/5 cup of water from the stockpot into the saucepan"))
    assert r.status == "rejected" and "unsupported" in r.feedback and "nothing to pour here" in r.feedback      # no ledger on the range (2026-10-18)
    assert ex.run(parse_action("pick up the saucepan")).status == "rejected"
    r = ex.run(parse_action("move the saucepan onto the front-left zone"))
    assert r.status == "planned" and ex.steps[-1]["action"] == "pick_place" and ex.steps[-1]["place"] == "zone_fl" and ex.steps[-1]["hand"] == "left"


# ---------------------------------------------------------------- the 14 device tasks as programs (2026-10-14): new places, verbs and device logics

@pytest.fixture(scope="module")
def coffee_env():
    g = SceneGraph("coffee_machine")
    return g, State.initial(g, make_logic(g.dev))


def _expander(scene):
    from device_video.semantic.families import expander_for
    g = SceneGraph(scene)
    st = State.initial(g, make_logic(g.dev))
    return g, expander_for(g, st, st.logic)                            # the coffee machine gets its own expander (its table parses "grind")


def test_parse_close_verbs_and_part_settings():
    assert parse_action("push the paper tray back in").family == "close" and parse_action("push the paper tray back in").args["ref"] == "the paper tray"
    a = parse_action("swing out the steam wand to 60%")
    assert a.family == "open" and a.args["ref"] == "the steam wand" and a.args["frac"] == "60%"
    assert parse_action("pull out the drip tray").family == "open" and parse_action("press the OK key").family == "press"
    assert Q.parse_setting("on", {"type": "dial"}).kind == "enum" and Q.parse_setting("off", {"type": "dial"}).value == 0.0
    assert Q.parse_setting("2 minutes", {"type": "knob"}).value == 120.0                       # a knob without click levels takes a time
    s = Q.parse_setting("2:00", {"type": "device"})
    assert s.kind == "clock" and s.value == 120.0 and s.label == "2:00"


@needs_scenes
def test_coffee_task_places_and_logic():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("move the portafilter into the grinder cradle"))
    assert r.status == "planned" and r.normalized["place"] == "cradle_rest" and r.hand == "right"
    assert ex.run(ex.parse("grind")).status == "planned"                                       # the push against the cradle switch (minimal-actions re-cut)
    r = ex.run(parse_action("wait 3 seconds"))
    assert r.status == "planned" and ex.steps[-1]["effects"] == ["fx_grind"] and ex.steps[-1]["look"] == "cradle_rest"   # the grinder runs the dial dose by itself
    assert ex.run(parse_action("move the portafilter back where it was")).status == "planned"
    r = ex.run(parse_action("move the tamper onto the portafilter"))
    assert r.status == "planned" and r.normalized["place"] == "tamp_on_basket"                 # a place defined on a prop (scene anchor on_object)
    assert ex.run(parse_action("move the tamper back where it was")).status == "planned"
    assert ex.run(parse_action("move the portafilter into the group head")).normalized["place"] == "group_locked"
    r = ex.run(parse_action("move the cup under the group head"))
    assert r.status == "planned" and r.normalized["place"] == "cup_place" and r.hand == "left"  # "under X" names the scene's own place, below the portafilter
    assert ex.run(parse_action("wait 1 second")).status == "planned" and ex.steps[-1]["effects"] == ["display"]    # nothing runs yet: only the panel of the powered machine (on by default)
    assert ex.run(parse_action("press the 2 CUP key")).status == "planned"
    ex.run(parse_action("wait 4 seconds"))
    assert ex.steps[-1]["effects"] == ["fx_brew", "gauge_needle", "display"]                     # a shot only with the portafilter locked in
    r = ex.run(parse_action("turn the steam dial to on"))
    assert r.status == "planned" and ex.steps[-1 - 1]["to"] == pytest.approx(1.0)              # "on" = the steam position (three-position dial, 2026-10-18)
    ex.run(parse_action("wait 2 seconds"))
    assert "fx_steam" in ex.steps[-1]["effects"] and "display" in ex.steps[-1]["effects"]      # the shot is still running alongside (30 s at the rest grind size)
    assert ex.run(parse_action("turn the steam dial to off")).status == "planned"
    r = ex.run(parse_action("swing out the steam wand to 60%"))
    pull = next(s for s in ex.steps if s["action"] == "pull")
    assert r.status == "planned" and pull["part"] == "steam_wand" and pull["to"] == pytest.approx(-0.6)


@needs_scenes
def test_coffee_place_occupied_by_a_body_not_a_home_return():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("move the jug under the steam wand"))                               # the portafilter's home is 5 cm from the jug's place
    assert r.status == "rejected" and "portafilter already occupies jug_place" in r.feedback
    assert ex.run(parse_action("move the portafilter into the group head")).status == "planned"
    assert ex.run(parse_action("move the jug under the steam wand")).status == "planned"
    r = ex.run(parse_action("move the jug beside the machine"))
    assert r.status == "planned" and r.normalized["place"] == "jug_down"                        # a scene place named "beside the machine"
    assert ex.run(parse_action("move the jug back where it was")).status == "planned"


@needs_scenes
def test_printer_task_logic():
    g, ex = _expander("printer")
    ex.run(parse_action("press the OK key")); ex.run(parse_action("wait 1 second"))
    assert "effects" not in ex.steps[-1]                                                         # no paper, tray closed: nothing prints
    r = ex.run(parse_action("pull out the paper tray"))
    assert r.status == "planned" and next(s for s in ex.steps if s["action"] == "pull")["to"] == pytest.approx(0.26)
    r = ex.run(parse_action("move the paper stack into the paper tray"))
    assert r.status == "planned" and r.normalized["place"] == "paper_stack_place" and r.hand == "left"
    r = ex.run(parse_action("push the paper tray back in"))
    assert r.status == "planned" and ex.steps[-2]["action"] == "push" and ex.steps[-2]["to"] == 0.0
    assert ex.run(parse_action("press the OK key")).status == "planned"
    ex.run(parse_action("wait 4 seconds"))
    assert ex.steps[-1]["effects"] == ["display", "output_sheet"] and ex.steps[-1]["look"] == "output_sheet_pick"


@needs_scenes
def test_mechanical_microwave_task():
    g, ex = _expander("microwave")
    r = ex.run(parse_action("open the microwave door"))
    assert r.status == "rejected" and "out of reach" in r.feedback or r.status == "planned"        # the fully open handle may be out of reach (compile decides)
    g, ex = _expander("microwave")
    r = ex.run(parse_action("open the microwave door to 85%"))
    assert r.status == "planned" and next(s for s in ex.steps if s["action"] == "pull")["to"] == pytest.approx(-1.2325)
    r = ex.run(parse_action("move the bowl into the microwave"))
    assert r.status == "planned" and r.normalized["place"] == "cavity_place" and r.normalized["grasp"] == "side_wrap_left"   # "into <device>" = its loading place
    assert ex.run(parse_action("close the microwave door")).status == "planned"
    r = ex.run(parse_action("set the timer knob to 2 minutes"))
    assert r.status == "planned" and ex.steps[-2]["action"] == "rotate" and ex.steps[-2]["to"] == pytest.approx(1.2)        # 100 s per rad
    assert ex.run(parse_action("press the Start button")).status == "planned"
    ex.run(parse_action("wait 4 seconds"))
    assert ex.steps[-1]["effects"] == ["interior_light", "turntable"]
    ex.run(parse_action("open the microwave door to 85%")); ex.run(parse_action("wait 1 second"))
    assert "effects" not in ex.steps[-1]                                                         # the door stops the cycle


@needs_scenes
def test_microwave_v2_clock_stages_and_home_return(mw_env):
    g, _, _ = mw_env
    g, ex = _expander("microwave_v2")
    assert ex.run(parse_action("press the Clock key")).status == "planned"
    r = ex.run(parse_action("turn the dial to 6:00"))
    assert r.status == "planned" and r.normalized["joint_to_rad"] == pytest.approx(1.5)        # hours: 4 h per rad
    assert ex.run(parse_action("press the Select key")).status == "planned"
    r = ex.run(parse_action("turn the dial to 6:30"))
    assert r.status == "planned" and r.normalized["joint_to_rad"] == pytest.approx(1.7)        # minutes: 150 min per rad from the Select position
    assert ex.steps[-2]["display"]["main"][-1] == "6:30"
    ex.run(parse_action("press the Select key"))
    assert ex.logic.clock == "6:30" and ex.logic.mode is None
    g, ex = _expander("microwave_v2")
    ex.run(parse_action("open the microwave door")); ex.run(parse_action("move the bowl into the microwave"))
    r = ex.run(parse_action("move the bowl back where it was"))
    assert r.status == "planned", r.feedback                                                    # the mug 12 cm away does not block the bowl's own home


@needs_scenes
def test_range_clock_by_keypad(range_env):
    g, _, _ = range_env
    g, ex = _expander("induction_range")
    r = ex.run(parse_action("set the clock to 2:00"))
    assert r.status == "planned" and r.normalized["presses"] == [{"key": "key_set_clock", "times": 1}, {"key": "key_up", "times": 2}]
    assert [s["display"]["oven"] for s in ex.steps if s["action"] == "press"] == ["12:00", " 1:00", " 2:00"]
    r = ex.run(parse_action("press the minus key"))
    assert r.status == "planned" and ex.steps[-2]["device_part"] == "key_down" and ex.steps[-2]["display"]["oven"] == " 1:00"
    assert ex.run(parse_action("set the clock to 2:30")).status == "rejected"


@needs_scenes
def test_coffee_station_places():
    """The station scene (2026-10-18; plan 2 Task 4): the props, the knock box place on the knock box, the hopper / lid as props with the
    pour-in point on the hopper, the sink's place, the TARE key, the scale display."""
    g = SceneGraph("coffee_machine")
    assert {e.id for e in g.of_kind("object")} >= {"bean_bag", "dosing_cup", "glass", "ice_bucket", "scoop", "milk_carton", "water_pitcher", "knock_box"}
    assert g.by_id["knock_rest"].extra["on_object"] == "knock_box" and "bucket_dip" in g.anchors and "bucket_dip" not in g.by_id   # the dip is executor-only
    assert "into the hopper" in g.by_id["hopper_fill"].names and "hopper" not in g.by_id["hopper_fill"].names and "hopper" in g.by_id["hopper"].names
    assert g.by_id["hopper_fill"].extra["on_object"] == "hopper" and g.by_id["sink_in"].extra["on_object"] == "sink"
    assert g.by_id["hopper_lid"].kind == "object" and g.by_id["btn_tare"].kind == "control" and g.by_id["display:scale"].kind == "display"


# ---------------------------------------------------------------- continuous arguments (coffee exemplar plan 1, 2026-10-19): angles and lengths for open / close

@needs_scenes
def test_open_to_an_angle_and_a_length():
    import math
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("swing out the steam wand to 30°"))                                 # plan 2 Task 4: the lid is a lift-off prop; the wand is the hinge
    assert r.status == "planned" and r.normalized["opening_rad"] == pytest.approx(math.radians(30), abs=1e-6)
    assert r.normalized["opening_frac"] == pytest.approx(math.radians(30) / 1.0, abs=1e-3)      # the wand swings out to 1.0 rad (57°)
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("pull out the drip tray to 6 cm"))
    assert r.status == "planned" and r.normalized["opening_m"] == pytest.approx(0.06) and r.normalized["opening_frac"] == pytest.approx(0.5)


@needs_scenes
def test_open_beyond_the_travel_is_refused_with_the_travel():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("swing out the steam wand to 90°"))
    assert r.status == "rejected" and "57°" in r.feedback
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("pull out the drip tray to 20 cm"))
    assert r.status == "rejected" and "12 cm" in r.feedback


@needs_scenes
def test_open_with_a_fraction_still_works_and_an_angle_on_a_slide_is_refused():
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("swing out the steam wand to 60%"))
    assert r.status == "planned" and r.normalized["opening_frac"] == pytest.approx(0.6)
    g, ex = _expander("coffee_machine")
    r = ex.run(parse_action("pull out the drip tray to 30°"))
    assert r.status == "rejected" and "distance" in r.feedback
