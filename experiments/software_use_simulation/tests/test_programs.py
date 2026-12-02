"""Task 2: the four donut programs load, every sentence (procedures expanded) parses, initial files exist, sub-goal ids are unique."""
import pytest

from swsim import actions, programs

IDS = ["blender_donut_base", "blender_donut_materials", "blender_donut_fall", "blender_donut_sprinkles"]


def test_list_programs():
    assert programs.list_programs() == IDS


@pytest.mark.parametrize("pid", IDS)
def test_program_loads_and_parses(pid):
    fs = actions.load_set()
    p = programs.load_program(pid)
    assert p.id == pid and p.software == "blender" and p.goal
    assert p.initial_file.exists(), p.initial_file
    assert p.sentences and len(p.provenance) == len(p.sentences)
    for s in p.sentences:
        actions.parse(fs, s)
    ids = [sg["id"] for sg in p.subgoals_raw]
    assert ids and len(ids) == len(set(ids))
    assert p.task_source["dataset"] == "DigitalCoach" and p.task_source["task"].startswith("02")


def test_base_program_is_the_long_one():
    assert len(programs.load_program("blender_donut_base").sentences) >= 12


def test_unknown_program_raises():
    with pytest.raises(FileNotFoundError):
        programs.load_program("blender_bagel")


def test_names_map_is_optional_but_a_dict():
    for pid in IDS:
        assert isinstance(programs.load_program(pid).names, dict)
