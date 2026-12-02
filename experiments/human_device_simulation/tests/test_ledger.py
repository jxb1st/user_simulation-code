"""The contents ledger (coffee station, 2026-10-18): amounts per container and substance, capacities, capped transfers, flags, words."""
import pytest

from device_video.semantic.ledger import Ledger, LedgerError

SPEC = {"cup": {"unit": "mL", "capacity": 200.0, "start": {"espresso": 60.0}, "flags": {"crema": True}},
        "jug": {"unit": "mL", "capacity": 350.0, "start": {"milk": 150.0}, "flags": {"foamed": False}},
        "portafilter": {"unit": "g", "capacity": 20.0, "start": {}, "flags": {"tamped": False, "locked": False, "puck": False}},
        "bean_bag": {"unit": "g", "capacity": 250.0, "start": {"beans": 250.0}}}


def test_transfer_caps_by_source_and_room():
    L = Ledger(SPEC)
    assert L.amount("cup") == 60.0 and L.amount("cup", "espresso") == 60.0 and L.room("cup") == 140.0
    moved = L.transfer("jug", "cup", "milk", 150.0)
    assert moved == 140.0 and L.amount("cup") == 200.0 and L.amount("cup", "milk") == 140.0 and L.amount("jug", "milk") == 10.0



def test_transfer_from_empty_source_or_into_full_destination_raises():
    L = Ledger(SPEC)
    with pytest.raises(LedgerError, match="holds no milk"):
        L.transfer("portafilter", "cup", "milk", 10.0)
    L.add("cup", "milk", 140.0)
    with pytest.raises(LedgerError, match="is full"):
        L.transfer("jug", "cup", "milk", 10.0)


def test_add_remove_and_flags():
    L = Ledger(SPEC)
    assert L.add("portafilter", "grounds", 25.0) == 20.0 and L.amount("portafilter", "grounds") == 20.0      # capped by the 20 g basket
    assert L.remove("portafilter", "grounds", 30.0) == 20.0 and L.amount("portafilter") == 0.0
    assert L.flag("portafilter", "tamped") is False
    L.set_flag("portafilter", "tamped", True)
    assert L.flag("portafilter", "tamped") is True and L.has("jug") and not L.has("teapot")


def test_apply_rejects_unknown_rows():
    L = Ledger(SPEC)
    L.apply({"jug": {"contents": {"milk": 0.0}, "flags": {"foamed": True}}})
    assert L.amount("jug") == 0.0 and L.flag("jug", "foamed") is True
    with pytest.raises(KeyError):
        L.apply({"teapot": {"contents": {"tea": 1.0}}})
    with pytest.raises(KeyError):
        L.apply({"jug": {"contents": {"tea": 1.0}}})
    with pytest.raises(KeyError):
        L.apply({"jug": {"flags": {"glowing": True}}})


def test_words_and_snapshot():
    L = Ledger(SPEC)
    assert L.words("cup") == "60 mL of espresso with crema" and L.words("portafilter") == "empty"
    L.add("portafilter", "grounds", 18.0); L.set_flag("portafilter", "tamped", True)
    assert L.words("portafilter") == "18 g of grounds, tamped"
    L.add("cup", "milk", 120.0)
    assert L.words("cup") == "60 mL of espresso and 120 mL of milk with crema"
    snap = L.snapshot()
    assert snap["cup"]["contents"] == {"espresso": 60.0, "milk": 120.0} and snap["portafilter"]["flags"]["tamped"] is True
