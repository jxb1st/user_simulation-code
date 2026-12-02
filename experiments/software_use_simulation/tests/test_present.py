"""The presentation cut of an episode: utterance spans, caption pages, event markers, and one tiny compose through ffmpeg."""
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from swsim.clips import FFMPEG
from swsim.loop import present as P

REC = {
    "ticks": 10, "cap": 180, "outcome": "won", "persona": "baseline", "case": "materials_v1",
    "conversation": [
        {"speaker": "vlm", "t": 2, "text": ""},
        {"speaker": "vlm", "t": 4, "text": "The icing is brown.", "flag": "mis_prep"},
        {"speaker": "user", "t": 5, "text": "ok, fixing it"},
        {"speaker": "vlm", "t": 6, "text": "x " * 150},
    ],
    "injections": [{"catalogue": "icing_brown", "err": "mis_prep", "injected": 3, "committed_at": 5, "released": 6, "released_reason": "block_executed", "prevented": False}],
    "subgoals": [{"id": "pink", "words": "the icing is pink", "first_true_tick": None}],
    "actions": [{"cmd": "colour the icing pink", "t_issue": 7, "t_done": None, "status": "running", "kind": "user"}],
}


def test_timeline_spans_and_words():
    tl = P.timeline(REC)
    ev = tl["events"]
    assert [e["speaker"] for e in ev] == ["assistant", "user", "assistant"]          # the empty assistant turn is dropped
    assert (ev[0]["start"], ev[0]["end"]) == (3.2, 4.8)                            # until the assistant's next line at t6
    assert (ev[1]["start"], ev[1]["end"]) == (4.0, 8.8)                            # no later user line: capped by the footage (11 frames)
    assert ev[2]["end"] == 8.8
    assert tl["injections"][0]["words"] == "icing brown"
    assert tl["injections"][0]["committed_s"] == 4.0
    assert tl["duration_s"] == 8.8


def test_caption_pages_wrap_and_mark_events():
    pages = P.caption_pages(P.timeline(REC))
    long = [p for p in pages if p["style"] == "ASSISTANT" and p["tick"] == 6]            # the 300-character line
    assert len(long) >= 2 and all(p["text"].count("\n") <= 1 for p in long)       # at most two rows per page
    assert all(abs(a["end"] - b["start"]) < 1e-6 for a, b in zip(long, long[1:]))   # pages partition the utterance's span
    assert all(len(row) <= P.CHARS_PER_ROW for p in pages for row in p["text"].split("\n"))
    ev = [p["text"] for p in pages if p["style"] == "EVENT"]
    assert ev == ["[forced mistake: icing brown]", "[committed: icing brown]"]
    assert [p["start"] for p in pages if p["style"] == "EVENT"] == [2.4, 4.0]


@pytest.mark.skipif(not Path(FFMPEG).exists(), reason="ffmpeg missing")
def test_compose_writes_a_captioned_mp4(tmp_path):
    frames = tmp_path / "frames"; frames.mkdir()
    for k in range(3):
        Image.new("RGB", (192, 108), (40 * k, 80, 120)).save(frames / f"frame_{k:05d}.png")
    rec = {**REC, "ticks": 2}
    out = P.compose(frames, P.timeline(rec), tmp_path / "res" / "demo.mp4")
    assert out.exists() and out.stat().st_size > 0
    dur = float(subprocess.run([str(Path(FFMPEG).with_name("ffprobe")), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True).stdout.strip())
    assert abs(dur - (3 * P.TICK_S + P.CARD_S)) < 0.3
    tl = json.loads((tmp_path / "res" / "demo.mp4.timeline.json").read_text())
    assert tl["pages"] and (tmp_path / "res" / "demo_card.png").exists()
