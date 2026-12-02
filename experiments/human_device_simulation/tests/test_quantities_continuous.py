"""Angles and lengths as arguments (coffee exemplar plan 1, Task 1): `open … to 30°`, `pull out … to 6 cm`."""
import math

import pytest

from device_video.semantic import quantities as Q


def test_parse_angle_degrees_and_radians():
    assert Q.parse_angle("30°") == pytest.approx(math.radians(30))
    assert Q.parse_angle("45 degrees") == pytest.approx(math.radians(45))
    assert Q.parse_angle("0.5 rad") == pytest.approx(0.5)
    assert Q.parse_angle("a quarter turn") == pytest.approx(math.pi / 2)


def test_parse_angle_rejects_non_angles():
    with pytest.raises(ValueError):
        Q.parse_angle("60%")
    with pytest.raises(ValueError):
        Q.parse_angle("halfway")


def test_parse_length_units():
    assert Q.parse_length("6 cm") == pytest.approx(0.06)
    assert Q.parse_length("120 mm") == pytest.approx(0.12)
    assert Q.parse_length("0.1 m") == pytest.approx(0.1)
    assert Q.parse_length("2 inches") == pytest.approx(0.0508)
    with pytest.raises(ValueError):
        Q.parse_length("halfway")
    with pytest.raises(ValueError):
        Q.parse_length("30°")
