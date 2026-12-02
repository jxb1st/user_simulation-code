"""Task 7: one clip per family; every clip's sentences parse; the demo list is the four programs."""
from swsim import actions, clips, programs


def test_every_family_has_exactly_one_clip():
    fs = actions.load_set()
    specs = clips.clip_specs()
    fams = [s.family for s in specs]
    assert sorted(fams) == sorted(f.id for f in fs.families), set(fams) ^ {f.id for f in fs.families}
    assert len(fams) == len(set(fams))


def test_clip_sentences_parse_and_files_exist():
    fs = actions.load_set()
    for s in clips.clip_specs():
        assert s.file.exists(), s.id
        for sent in s.before + [s.sentence]:
            assert actions.parse(fs, sent).family, (s.id, sent)
        assert actions.parse(fs, s.sentence).family == s.family
        assert 0 <= s.tail <= 4


def test_demo_list_is_the_programs():
    assert [d.program for d in clips.demo_specs()] == programs.list_programs()


def test_encode_command_is_single_threaded(tmp_path):
    cmd = clips.ffmpeg_cmd(tmp_path / "frames", tmp_path / "out.mp4", fps=1.25)
    assert "-threads" in cmd and cmd[cmd.index("-threads") + 1] == "1" and str(tmp_path / "out.mp4") == cmd[-1]
