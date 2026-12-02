"""Gemini clients for the two agents (google-genai, JSON mode) and the reply parser. IVG: the cook on gemini-3.7-flash, T 0.2,
1400 tokens, thinking budget 512 (recovery_rollout.py:38-47); the assistant on gemini-3.8-flash, 6000 tokens, thinking level low,
provider-default temperature, 5 retries (backends/controller_eval.py:85-127). Both take a `client=` with
`.complete(system, user, images=None) -> (text, latency_s, usage)` so tests run without the network."""
import json
import re
import time

from userloop import constants as C

RETRIES = 3
HTTP_TIMEOUT_MS = 120_000          # per request; a retry follows (the smoke run stalled > 8 min on one tick)


class GeminiError(RuntimeError):
    pass


class _Genai:
    """The real client: one model, one GenerateContentConfig; JSON mime; images as inline JPEG parts."""

    def __init__(self, model, temperature=None, max_tokens=None, thinking_budget=None, thinking_level=None):
        from google import genai
        from google.genai import types
        from device_video.semantic.llm_grounding import read_key
        self.types = types
        self.model = model
        self.client = genai.Client(api_key=read_key(), http_options=types.HttpOptions(timeout=HTTP_TIMEOUT_MS))   # a hung call must not stall the loop
        cfg = {"response_mime_type": "application/json"}
        if temperature is not None:
            cfg["temperature"] = temperature
        if max_tokens is not None:
            cfg["max_output_tokens"] = max_tokens
        if thinking_level is not None:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_level)
        elif thinking_budget is not None:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
        self.cfg = cfg

    def complete(self, system, user, images=None):
        parts = [user] + [self.types.Part.from_bytes(data=b, mime_type="image/jpeg") for b in (images or [])]
        t0 = time.perf_counter()
        r = self.client.models.generate_content(model=self.model, contents=parts,
                                                config=self.types.GenerateContentConfig(system_instruction=system, **self.cfg))
        latency = time.perf_counter() - t0
        um = getattr(r, "usage_metadata", None)
        usage = {"prompt_tokens": getattr(um, "prompt_token_count", 0) or 0, "completion_tokens": getattr(um, "candidates_token_count", 0) or 0,
                 "thinking_tokens": getattr(um, "thoughts_token_count", 0) or 0}
        return (r.text or ""), latency, usage


class _Retrying:
    """RETRIES attempts with a 2 s × attempt pause; the measured latency is the whole wait including retries (IVG charges wall time)."""

    def __init__(self, client):
        self.client = client

    def complete(self, system, user, images=None):
        t0 = time.perf_counter()
        last = None
        for k in range(RETRIES):
            try:
                text, lat, usage = self.client.complete(system, user, images)
                return text, max(float(lat or 0.0), time.perf_counter() - t0), usage
            except Exception as e:                                   # network / server / JSON errors alike: retry, then give up
                last = e
                if k < RETRIES - 1:
                    time.sleep(2 * (k + 1))
        raise GeminiError(f"{type(self.client).__name__}: {RETRIES} attempts failed: {last}") from last


class GeminiText(_Retrying):
    def __init__(self, model=C.USER_MODEL, temperature=C.USER_TEMPERATURE, max_tokens=C.USER_MAX_TOKENS, thinking_budget=C.USER_THINKING_BUDGET, client=None):
        super().__init__(client or _Genai(model, temperature=temperature, max_tokens=max_tokens, thinking_budget=thinking_budget))
        self.model = model


class GeminiVision(_Retrying):
    def __init__(self, model=C.ASSISTANT_MODEL, max_tokens=C.ASSISTANT_MAX_TOKENS, thinking_level=C.ASSISTANT_THINKING_LEVEL, client=None):
        super().__init__(client or _Genai(model, max_tokens=max_tokens, thinking_level=thinking_level))
        self.model = model


def parse_json_reply(text, required=()):
    """The first JSON object in `text` (code fences and prose around it stripped), with missing required keys lifted from a nested
    dict when exactly one nested dict carries them (IVG lift_nested_sup_keys); None when a required key is still missing."""
    if not text:
        return None
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i = t.find("{")
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(t[i:])
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    missing = [k for k in required if k not in obj]
    if missing:
        nested = [v for v in obj.values() if isinstance(v, dict) and all(k in v for k in missing)]
        if len(nested) == 1:
            obj = {**{k: v for k, v in obj.items() if not isinstance(v, dict) or v is not nested[0]}, **nested[0]}
            missing = [k for k in required if k not in obj]
    return None if missing else obj
