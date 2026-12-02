"""The "One clip per primitive" block of the coffee section of the Action space page (config/primitive_clips.yaml, the prim_* runs)."""
import json
from pathlib import Path

import pytest

from device_video import primitive_clips as C
from device_video import space_page

OPEN = {"text": "open the drip tray", "family": "open", "status": "succeeded", "normalized": {}, "achieved": {"t_end_s": 8.0}, "graph_changes": None}
CLOSE = {"text": "close the drip tray", "family": "close", "status": "succeeded", "normalized": {"fraction": 0.0}, "achieved": {"t_end_s": 15.9, "fraction": 0.0},
         "graph_changes": {"nodes": {"drip_tray": {"open": [1.0, 0.0]}}, "edges": {"added": [], "removed": [], "changed": []}}}
EPS = {"prim_close_seed37": {"views": {"external": {"src": "media/prim_close_seed37/external.mp4", "poster": "media/prim_close_seed37/external_poster.jpg"},
                                       "detail": {"src": "media/prim_close_seed37/detail.mp4"}}}}


def test_clips_block_has_one_figure_per_primitive_with_placeholders_for_the_rest(capsys):
    clips = C.load_clips()
    html = space_page.clips_html(clips, {"prim_close": {"actions": [OPEN, CLOSE]}}, {"prim_close": "prim_close_seed37"}, EPS)
    assert html.count('<figure class="sclip') == 22 and html.count("novid") == 21 and "not recorded yet" in html
    assert "<b>close</b>" in html and 'data-src-external="media/prim_close_seed37/external.mp4"' in html and 'src="media/prim_close_seed37/external.mp4"' in html
    assert '<span class="sent">close the drip tray</span>' in html and '<span class="setup">open the drip tray</span>' in html      # the setup sentence, muted
    assert "drip_tray 1 → 0" in html or "drip_tray" in html                                                                        # the outcome line of the primitive sentence
    assert 'class="svw"' in html and 'data-view="external"' in html and "play all" in html and 'class="sweep clips"' in html
    assert html.index("<b>look_at</b>") < html.index("<b>close</b>") < html.index("<b>wipe</b>")                                   # table order
    assert "22 primitives" in html and "1/22" in html                                                                              # clips rendered so far
    assert capsys.readouterr().out == ""


def test_clips_block_drops_a_run_whose_sentence_no_longer_matches_the_config(capsys):
    clips = C.load_clips()
    recs = {"prim_close": {"actions": [OPEN, {**CLOSE, "text": "close the water tank"}]}}
    html = space_page.clips_html(clips, recs, {"prim_close": "prim_close_seed37"}, EPS)
    assert html.count("novid") == 22 and "prim_close_seed37/external.mp4" not in html
    out = capsys.readouterr().out
    assert "prim_close" in out and "primitive_clips.yaml" in out and "semantic clips" in out


def test_clips_block_shows_both_sentences_of_a_two_sentence_clip():
    clips = C.load_clips()
    acts = [{"text": "look at the hopper", "family": "look_at", "status": "succeeded", "normalized": {}, "achieved": {"t_end_s": 2.4}, "graph_changes": None},
            {"text": "look at the glass cup", "family": "look_at", "status": "succeeded", "normalized": {}, "achieved": {"t_end_s": 4.8}, "graph_changes": None}]
    html = space_page.clips_html(clips, {"prim_look_at": {"actions": acts}}, {"prim_look_at": "prim_look_at_seed37"}, {"prim_look_at_seed37": {"views": {"ego": {"src": "a.mp4"}}}})
    assert '<span class="sent">look at the hopper · look at the glass cup</span>' in html and html.count("novid") == 21


SEM = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/semantic")
needs_records = pytest.mark.skipif(not (SEM / "action_space" / "coffee_machine.json").exists() or not (SEM / "coffee_coverage.json").exists(),
                                   reason="the coffee action-space record or coverage json is not generated")


@needs_records
def test_coffee_section_places_the_clips_block_under_the_primitives():
    space = json.loads((SEM / "action_space" / "coffee_machine.json").read_text())
    doc = json.loads((SEM / "coffee_coverage.json").read_text())
    html = space_page.set_section_html("coffee_machine", space, doc, clips='<section class="sweep clips" id="clips-x">X</section>')
    assert html.index("<h3>Primitives</h3>") < html.index('id="clips-x"') < html.index('<details class="vocab">')   # the alias / procedure sections were cut on 2026-10-28
    assert "clips-x" not in space_page.set_section_html("coffee_machine", space, doc)
