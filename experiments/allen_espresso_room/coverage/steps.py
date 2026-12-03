"""Step lists of the real videos: Gemini watches each public YouTube video (file_uri input, no download) and returns the physical
actions in order. One JSON per video under outputs/allen_espresso_room/steps/<id>.json; a video with a file is skipped.

    PYTHONPATH=experiments/human_device_simulation python -m coverage.steps [--force] [--only ID ...]
"""
import argparse, json, pathlib, sys, time
import yaml
from google import genai
from google.genai import types

ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "allen_espresso_room" / "steps"
MODEL = "gemini-3.8-flash"
KEY_FILE = pathlib.Path.home() / ".config" / "gemini" / "api_key"          # never printed, never stored elsewhere

PROMPT = """This is a tutorial for a commercial espresso machine (a La Marzocco Linea Classic / Linea Classic S / Linea EE: a plumbed-in machine
with a brew switch or paddle per group, a hot water button, steam knobs, a pressure gauge, a display with a keypad, a drip tray with a
grill) and a separate grinder.
List every physical action the person performs on the machine, the grinder, their parts, or the props (cups, pitcher, portafilter, cloth,
blind filter, cleaning powder, ...), in order, one action per entry, as a JSON list:
[{"t": "m:ss", "action": "<verb phrase in the present tense, one action>", "object": "<the part or prop acted on>",
  "quantity": "<amount, setting, duration or count if one is shown or said, else null>",
  "state_change": "<what changes on the machine or in the props, or null>",
  "indicator": "<any light, display, gauge or sound the person looks at or waits for, else null>"}]
Include switch and button presses, knob turns, opening and closing, attaching and detaching parts, pouring, wiping, rinsing, soaking,
waiting for an indicator, and looking at a gauge or a cup. Do not include talking or on-screen text alone. Return only the JSON."""


def extract(client, vid):
    url = f"https://www.youtube.com/watch?v={vid}"
    r = client.models.generate_content(
        model=MODEL,
        contents=types.Content(parts=[types.Part(file_data=types.FileData(file_uri=url)), types.Part(text=PROMPT)]),
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2))
    steps = json.loads(r.text)
    if not isinstance(steps, list) or not steps:
        raise RuntimeError(f"{vid}: no step list in the reply")
    return {"id": vid, "url": url, "model": MODEL, "steps": steps,
            "usage": {"in": r.usage_metadata.prompt_token_count, "out": r.usage_metadata.candidates_token_count}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    videos = yaml.safe_load((EXP / "config" / "videos.yaml").read_text())["videos"]
    if a.only:
        videos = [v for v in videos if v["id"] in a.only]
    OUT.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=KEY_FILE.read_text().strip(), http_options=types.HttpOptions(timeout=900_000))
    for i, v in enumerate(videos, 1):
        path = OUT / f"{v['id']}.json"
        if path.exists() and not a.force:
            print(f"[{i}/{len(videos)}] {v['id']} kept ({len(json.loads(path.read_text())['steps'])} steps)", flush=True)
            continue
        t0 = time.time()
        rec = extract(client, v["id"])
        rec["title"], rec["channel"] = v["title"], v["channel"]
        path.write_text(json.dumps(rec, indent=1))
        print(f"[{i}/{len(videos)}] {v['id']} {len(rec['steps'])} steps, {time.time()-t0:.0f}s, {rec['usage']['in']} tokens in", flush=True)


if __name__ == "__main__":
    main()
