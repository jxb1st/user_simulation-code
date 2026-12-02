"""`wait until <condition>` (minimal-actions plan Task 4): the seven condition forms parse to a Condition the coffee logic can evaluate
and predict; pure tests (no scene)."""
import pytest

from device_video.semantic.device_logic import CoffeeMachineLogic, parse_condition


def test_parse_condition_covers_the_seven_forms():
    c = parse_condition("the glass cup holds 45 mL of hot water")
    assert (c.kind, c.container, c.qty, c.substance) == ("holds", "the glass cup", 45.0, "hot water")
    assert parse_condition("the jug holds 150 mL").substance is None
    assert parse_condition("the shot stops").kind == "shot_done" and parse_condition("the shot has stopped").kind == "shot_done" and parse_condition("the shot ends").kind == "shot_done"
    assert parse_condition("the grinder stops").kind == "grinder_done"
    assert parse_condition("the cycle ends").kind == "cycle_done" and parse_condition("the descaling cycle ends").cycle == "descale"
    assert parse_condition("the cleaning cycle ends").cycle == "clean" and parse_condition("the backflush cycle ends").cycle == "backflush"
    assert (parse_condition("the scale reads 18 g").kind, parse_condition("the scale reads 18 g").qty) == ("scale_reads", 18.0)
    assert (parse_condition("the milk is velvety").kind, parse_condition("the milk is velvety").texture) == ("milk_texture", "velvety")
    assert (parse_condition("the milk reaches 60 °C").kind, parse_condition("the milk reaches 60 °C").celsius) == ("milk_temp", 60.0)
    assert (parse_condition("the CLEAN light goes off").kind, parse_condition("the DESCALE light is off").light) == ("light_off", "descale")
    assert (parse_condition("the 2 CUP key has run 45 mL").kind, parse_condition("the 2 CUP key has run 45 mL").key, parse_condition("the 1 CUP key has run 30 mL").qty) == ("key_ran", "2 cup", 30.0)


def test_parse_condition_refuses_the_unknown_and_the_undefined_texture():
    with pytest.raises(ValueError, match="holds"):
        parse_condition("the moon rises")
    with pytest.raises(ValueError, match="microfoam"):
        parse_condition("the milk is frothy")


def test_textures_are_the_three_foam_levels():
    assert CoffeeMachineLogic.TEXTURES == {"microfoam": 50.0, "velvety": 80.0, "thick foam": 120.0}
