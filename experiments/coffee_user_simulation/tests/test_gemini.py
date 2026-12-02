"""Gemini clients and reply parsing (Task 4): no network — a scripted client stands in for google-genai."""
import pytest

from userloop import gemini as G


def test_parse_strips_fences_and_lifts_nested():
    text = '```json\n{"reply": {"text": "hi", "flag": null, "goal_change": null}}\n```'
    out = G.parse_json_reply(text, required=("text", "flag"))
    assert out["text"] == "hi" and out["flag"] is None and out["goal_change"] is None


def test_parse_returns_none_when_required_missing():
    assert G.parse_json_reply('{"utterance": "x"}', required=("utterance", "move", "plan_update")) is None
    assert G.parse_json_reply("not json at all", required=("text",)) is None
    assert G.parse_json_reply('prose before {"text": "", "flag": null} after', required=("text", "flag"))["text"] == ""


class _Flaky:
    def __init__(self, fail_times, text='{"text": "ok"}'):
        self.fail_times, self.text, self.calls = fail_times, text, 0

    def complete(self, system, user, images=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("503 overloaded")
        return self.text, 0.1, {"prompt_tokens": 1, "completion_tokens": 1, "thinking_tokens": 0}


def test_text_client_retries_then_raises(monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    c = G.GeminiText(client=_Flaky(2))
    text, latency, usage = c.complete("sys", "user")
    assert text == '{"text": "ok"}' and c.client.calls == 3 and latency >= 0.1
    with pytest.raises(G.GeminiError):
        G.GeminiText(client=_Flaky(3)).complete("sys", "user")


def test_vision_client_passes_images_count():
    from fakes import ScriptedClient
    sc = ScriptedClient(['{"text": "", "flag": null}'])
    v = G.GeminiVision(client=sc)
    v.complete("sys", "user", images=[b"x"] * 8)
    assert sc.calls[0]["n_images"] == 8
