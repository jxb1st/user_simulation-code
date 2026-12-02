"""The CLI on the fake server: run, clips (a subset) and demos write their outputs."""
from swsim.cli import main


def test_run_fake(tmp_path):
    assert main(["run", "--program", "blender_donut_materials", "--out", str(tmp_path / "r"), "--fake"]) == 0
    assert (tmp_path / "r" / "record.json").exists()


def test_clips_fake_subset(tmp_path):
    assert main(["clips", "--out", str(tmp_path / "c"), "--fake", "--ids", "select", "add_modifier"]) == 0
    assert (tmp_path / "c" / "clips.json").exists() and (tmp_path / "c" / "select" / "poster.png").exists()


def test_demos_fake_one(tmp_path):
    assert main(["demos", "--out", str(tmp_path / "d"), "--fake", "--programs", "blender_donut_fall"]) == 0
    assert (tmp_path / "d" / "blender_donut_fall" / "record.json").exists()


def test_forms(capsys):
    assert main(["forms"]) == 0
    assert "add a <primitive>" in capsys.readouterr().out
