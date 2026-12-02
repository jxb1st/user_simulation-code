"""The presentation cut (Task 13): the timeline from a record, the ASS captions, the ffmpeg filtergraph, the per-tick fallback."""
import json
from pathlib import Path

import pytest

from userloop import present as P

REC = {"case": "latte_v1", "persona": "baseline", "outcome": "won", "ticks": 40, "cap": 346, "tref_ticks": 153,
       "conversation": [{"speaker": "vlm", "t": 4, "text": "Hold on, you have not tamped the grounds.", "flag": "omit_subgoal"},
                        {"speaker": "human", "t": 4, "text": "Oh, right, I skipped the tamp.", "move": "accept"},
                        {"speaker": "vlm", "t": 20, "text": "", "flag": None}],
       "injections": [{"err": "omit_subgoal", "injected": 2, "released": 4, "released_reason": "accepted", "prevented": True, "committed_at": None}],
       "subgoals": [{"id": "milk", "words": "150 mL of milk in the jug", "first_true": 8}, {"id": "latte", "words": "the latte", "first_true": None}],
       "actions": [{"cmd": "pour 150 mL of milk from the milk carton into the jug", "t_issue": 0, "t_done": 8, "status": "finished", "kind": "user"},
                   {"cmd": "wait 8 seconds", "t_issue": 8, "t_done": 15, "status": "finished", "kind": "takeover"},
                   {"cmd": "steam the milk", "t_issue": 15, "t_done": 15, "status": "rejected", "kind": "user"}],
       "flags": [{"t": 2, "t_arrive": 4, "error": "omit_subgoal", "utt": "Hold on, you have not tamped the grounds."}]}


def test_timeline_from_a_record_fixture():
    tl = P.timeline(REC)
    assert tl["tick_s"] == 0.8 and tl["ticks"][0] == {"tick": 0, "start": 0.0, "end": 0.8} and len(tl["ticks"]) == 40
    ev = tl["events"]
    assert ev[0] == {"start": 3.2, "end": 6.2, "speaker": "assistant", "text": "Hold on, you have not tamped the grounds.", "tick": 4}
    assert ev[1]["speaker"] == "user" and ev[1]["start"] == 3.2 and ev[1]["end"] == 6.2 and len(ev) == 2          # silence is not an event
    assert tl["injections"] == [{"err": "omit_subgoal", "words": "skip tamping", "injected_s": 1.6, "released_s": 3.2, "reason": "accepted", "prevented": True}]
    assert tl["subgoals"] == [{"id": "milk", "words": "150 mL of milk in the jug", "true_at_s": 6.4}, {"id": "latte", "words": "the latte", "true_at_s": None}]
    assert tl["actions"][1] == {"cmd": "wait 8 seconds", "start": 6.4, "end": 12.0, "status": "finished", "kind": "takeover"}
    assert tl["duration_s"] == 32.0 and tl["outcome"] == "won"


def test_caption_pages_have_styles_rows_and_event_lines():
    pages = P.caption_pages(P.timeline(REC))
    styles = {p["style"] for p in pages}
    assert styles == {"ASSISTANT", "USER", "EVENT"} and P.STYLE_COLOR["ASSISTANT"] == "#4FA3FF" and P.STYLE_COLOR["USER"] == "#FFC94F"
    first = next(p for p in pages if p["style"] == "ASSISTANT")
    assert first["text"].startswith("ASSISTANT — Hold on, you have not tamped the grounds.") and (first["start"], first["end"]) == (3.2, 6.2)
    assert any(p["text"].startswith("USER — Oh, right") for p in pages)
    assert any(p["text"] == "[event: skip tamping — injected]" and p["start"] == 1.6 for p in pages) and any(p["text"] == "[released: accepted]" for p in pages)
    long = {**REC, "conversation": [{"speaker": "vlm", "t": 1, "text": "word " * 60, "flag": None}]}
    lp = [p for p in P.caption_pages(P.timeline(long)) if p["style"] == "ASSISTANT"]
    assert len(lp) >= 2 and all(len(p["text"].split("\n")) <= 2 and all(len(r) <= P.CHARS_PER_ROW + 12 for r in p["text"].split("\n")) for p in lp)
    assert lp[0]["end"] <= lp[1]["start"] + 1e-9


def test_compose_builds_a_filtergraph_with_setpts_and_subtitles(tmp_path, monkeypatch):
    cmds = []
    monkeypatch.setattr(P, "_ffmpeg", lambda cmd: cmds.append(cmd))
    monkeypatch.setattr(P, "_probe_duration", lambda p: 48.0)
    for n in ("ego", "external"):
        (tmp_path / f"{n}.mp4").write_bytes(b"")
    out = P.compose(tmp_path / "ego.mp4", tmp_path / "external.mp4", None, P.timeline(REC), tmp_path / "demo.mp4")
    cmd = " ".join(cmds[0])
    assert "setpts=PTS/1.5" in cmd and "textfile=" in cmd and "drawtext" in cmd and "hstack" in cmd and "concat=n=2" in cmd and str(tmp_path / "demo.mp4") in cmd
    assert (tmp_path / "demo.mp4.timeline.json").exists() and (tmp_path / "demo_card.png").exists() and (tmp_path / "demo_caps" / "cap_000.txt").exists()
    assert "[event: skip tamping — injected]" in (tmp_path / "demo_caps").joinpath("cap_000.txt").read_text() or any("skip tamping" in f.read_text() for f in (tmp_path / "demo_caps").glob("*.txt"))
    assert json.loads((tmp_path / "demo.mp4.timeline.json").read_text())["events"][0]["speaker"] == "assistant" and out == tmp_path / "demo.mp4"


def test_compose_from_per_tick_jpgs_uses_0_8_s_per_frame(tmp_path, monkeypatch):
    cmds = []
    monkeypatch.setattr(P, "_ffmpeg", lambda cmd: cmds.append(cmd))
    from PIL import Image
    d = tmp_path / "frames"; d.mkdir()
    for k in range(5):
        Image.new("RGB", (1042, 318)).save(d / f"tick_{k:04d}.jpg")
    P.compose(None, None, d, P.timeline({**REC, "ticks": 5}), tmp_path / "demo.mp4")
    cmd = cmds[0]
    assert "-framerate" in cmd and cmd[cmd.index("-framerate") + 1] == "1.25" and any("tick_%04d.jpg" in c for c in cmd) and "setpts" not in " ".join(cmd)


def test_player_data_has_the_panels():
    pd = P.player_data(P.timeline(REC), REC)
    assert set(pd) >= {"events", "ticks", "injections", "subgoals", "actions", "persona", "outcome", "duration_s", "tick_s"} and pd["persona"] == "baseline"
