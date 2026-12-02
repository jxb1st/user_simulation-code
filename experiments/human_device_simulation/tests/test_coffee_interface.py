"""coffee_manual_coverage batch 4 (2026-12-01): the machine's own interface — heating after POWER on, the STEAM light, key combinations,
the temperature mode, the PROGRAM reset and the drip tray's Empty Me! float."""
from pathlib import Path

import pytest

from device_video.semantic.session import Session

SCENE = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json")
needs_scenes = pytest.mark.skipif(not SCENE.exists() or "fx_tray_full" not in Path("/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation/config/devices/coffee_machine.yaml").read_text(), reason="machine not rebuilt")


def _ok(fb):
    assert fb["status"] == "ok", fb
    return fb


def _rejected(fb, *words):
    assert fb["status"] == "rejected", fb
    assert all(w in fb["message"] for w in words), fb
    return fb


@needs_scenes
def test_power_on_heats_and_the_keys_wait_for_it():
    s = Session("coffee_machine", initial_state={"device": {"power": False}})
    _ok(s.step("turn the machine on"))
    assert 20.0 < s.logic.heating_left_s <= 25.0                                       # the press itself took a couple of seconds (advance)
    fb = _ok(s.step("press the 2 CUP key"))
    assert "heating" in fb["message"] and not s.logic.shot
    fb = _ok(s.step("read the lights")); assert "flashes" in fb["message"]
    fb = _ok(s.step("wait until the machine is ready"))
    assert s.logic.heating_left_s == 0 and "until the machine is ready" in fb["message"]       # the rest of the 25 s (the presses took their share)
    _ok(s.step("press the 2 CUP key")); assert s.logic.shot


@needs_scenes
def test_steam_light_flashes_then_stays_on_and_purge_still_cleans_the_wand():
    s = Session("coffee_machine", initial_state={"device": {"wand_dirty": True}})
    _ok(s.step("turn the steam dial to steam"))
    assert 0.0 <= s.logic.steam_heat_left_s <= 0.8                                       # the dial turn itself takes a moment (advance)
    fb = _ok(s.step("read the steam light")); assert "flashing" in fb["message"] or "on" in fb["message"]
    _ok(s.step("wait 1 second"))
    assert s.logic.steam_heat_left_s == 0 and "on" in _ok(s.step("read the steam light"))["message"]
    _ok(s.step("wait 2 seconds")); _ok(s.step("turn the steam dial to off"))
    assert s.logic.wand_inside_clean


@needs_scenes
def test_temperature_mode_and_the_program_reset():
    s = Session("coffee_machine")
    fb = _ok(s.step("press the PROGRAM and POWER keys together"))
    assert "nothing happens" in fb["message"] and s.logic.mode is None
    _ok(s.step("turn the machine off"))
    fb = _ok(s.step("press the PROGRAM and POWER keys together"))
    assert s.logic.mode == "temperature" and "temperature mode" in fb["message"]
    acts = [st for st in s.ex.steps if st["id"] in set(s.results[-1].steps) and st["action"] == "press"]
    assert len(acts) == 2 and {a["hand"] for a in acts} == {"left", "right"} and all(a["hold_s"] == 0.3 for a in acts)
    fb = _ok(s.step("press the 2 CUP key"))
    assert s.logic.temp_offset_f == 4 and s.logic.power and 20.0 < s.logic.heating_left_s <= 25.0 and "+4" in fb["message"]
    _ok(s.step("wait until the machine is ready"))
    _ok(s.step("hold the PROGRAM key for 3 seconds"))
    assert s.logic.temp_offset_f == 0 and s.logic.programmed["2 cup"] == 60.0
    _ok(s.step("turn the machine off")); _ok(s.step("press the PROGRAM and POWER keys together")); _ok(s.step("wait 6 seconds"))
    assert s.logic.mode is None                                                      # the window closed


@needs_scenes
def test_three_keys_start_the_cleaning_cycle_with_the_machine_off():
    s = Session("coffee_machine")
    _ok(s.step("move the cleaning disc on the portafilter")); _ok(s.step("add 1 tablet of cleaning tablets into the portafilter")); _ok(s.step("lock the portafilter into the group head"))
    fb = _ok(s.step("press the 1 CUP and 2 CUP and POWER keys together for 10 seconds"))
    assert "with the machine off" in fb["message"] and not s.logic.cycle_running()
    _ok(s.step("turn the machine off"))
    fb = _ok(s.step("press the 1 CUP and 2 CUP and POWER keys together for 3 seconds"))
    assert "needs the three keys held 10 s" in fb["message"]
    fb = _ok(s.step("press the 1 CUP and 2 CUP and POWER keys together for 10 seconds"))
    assert s.logic.cycle_running() and s.logic.cycle["kind"] == "clean"
    _ok(s.step("wait until the cleaning cycle ends"))
    assert not s.logic.cycle_running() and not s.logic.clean_light


@needs_scenes
def test_empty_me_float_rises_at_150_ml():
    s = Session("coffee_machine", initial_state={"ledger": {"drip_tray": {"contents": {"water": 140.0}}}})
    assert "fx_tray_full" not in s.logic.state_fx_for("drip_tray")
    _ok(s.step("press the 2 CUP key")); _ok(s.step("wait until the shot stops"))           # 60 mL of water into the tray
    assert "fx_tray_full" in s.logic.state_fx_for("drip_tray")
    fb = _ok(s.step("read the drip tray")); assert "Empty Me" in fb["message"]
