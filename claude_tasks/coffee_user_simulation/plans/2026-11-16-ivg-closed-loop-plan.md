# IVG closed-loop rollout on the coffee machine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run IVG's simulated-user ↔ assistant closed loop (both agents on Gemini, the assistant seeing rendered frames) on the coffee machine engine for the latte task, record scorer-ready episodes, cut an IVG-style demo video and publish a new experiment website.

**Architecture:** A new experiment `experiments/coffee_user_simulation/` with a Python package `userloop/` that imports `device_video` from `experiments/human_device_simulation`: `engine.py` wraps `Session` (issue a sentence, idle a tick, prefix bake + per-tick frame render, side-by-side composite), `user_agent.py` / `assistant_agent.py` build IVG's prompts and parse the JSON replies, `events.py` schedules and enforces execution errors, `rollout.py` is the 1.2 s tick loop writing `record.json` / `states.jsonl`, `present.py` cuts the demo. Three small additions go into human_device_simulation (`Session.sequence_so_far`, `Session.idle`, `render_run.py --frame-step/--frames-dir` + two render profiles). GPU work runs in SLURM jobs on `gpu-h200-mig`; nothing is submitted without the user's explicit ask.

**Tech Stack:** Python 3.11 (`/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python`), google-genai 2.31, PIL, numpy, pyyaml, pytest; Blender 4.5 (Cycles) through the existing `device_video.run` / `blender/render_run.py`; ffmpeg 4.4 (libx264, ASS subtitles); GitHub Pages via the publish-panel skill.

**Spec:** `claude_tasks/coffee_user_simulation/plans/2026-11-16-ivg-closed-loop-design.md` (IVG texts: `claude_tasks/coffee_user_simulation/plans/ivg_cooksim_prompts.md`, sections quoted as §A1 … §D8).

## Global Constraints

- No git at the project root: there are no commit steps. Each task ends with a ledger line in `claude_tasks/coffee_user_simulation/plans/ledger-ivg-loop.md` (`Task N: complete — tests: <command> → <result>`) and, when it changes behaviour, a dated entry in `claude_tasks/coffee_user_simulation/readmelog.md`.
- Login node: tests and CPU-only expansions only, pinned `taskset -c 2-3`, `OPENBLAS_NUM_THREADS=2`; never Blender renders or bakes on the login node; never `pytest -n auto`. SLURM: `sbatch` only after the user's explicit go-ahead in that step; `gpu-h200-mig` for the loop and the smoke test (`debug` QoS), `gpu-h200` for the demo render; logs under `slurm_logs/`.
- Test command for both suites (run from the repo root): `PYTHONPATH=experiments/human_device_simulation:experiments/coffee_user_simulation OPENBLAS_NUM_THREADS=2 taskset -c 2-3 $PY -m pytest experiments/coffee_user_simulation/tests -q -p no:cacheprovider` and `… -m pytest experiments/human_device_simulation/tests -q -p no:cacheprovider` (must stay at 791 passed + the new tests). `$PY` = the human_device env python.
- Constants (`userloop/constants.py`, verbatim from the spec): `TICK_S = 1.2`, `POLL = 2`, `WINDOW = 8`, `FBUF = 12`, `LATENCY_TICKS = 2`, `LATENCY_MAX_TICKS = 30`, `IDLE_TURNS = 40`, `IDLE_TAIL = 30`, `TAKEOVER_GAP = 10`, `WALL_BUDGET_S = 7200`, `HISTORY_CHARS = 2400`, `FPS = 30`, `FRAMES_PER_TICK = 36`, `PANE_W = 520`, `PANE_H = 292`, `PAD = 2`, `CAPTION_H = 26`, `COMPOSITE = (1042, 318)`, `JPEG_QUALITY = 85`, `ALLOWANCE_TICKS = 20`, `USER_MODEL = "gemini-3.8-flash"`, `USER_TEMPERATURE = 0.2`, `USER_MAX_TOKENS = 1400`, `USER_THINKING_BUDGET = 512`, `ASSISTANT_MODEL = "gemini-3.8-flash"`, `ASSISTANT_MAX_TOKENS = 6000`, `ASSISTANT_THINKING_LEVEL = "low"`, `PRESENT_TICK_S = 0.8`, `PRESENT_FPS = 25`, `PRESENT_SIZE = (1920, 790)`, `PRESENT_PANE = (960, 640)`, `MOVES = ("ask_why", "question_correctness", "ask_for_more_guidance", "ask_for_less_interruption", "accept", "reject", "answer")`, `FLAGS = ("repeat_step", "forget_next_step", "omit_subgoal", "wrong_order", "mis_prep", "add_foreign", "serve_raw", "leave_unattended")`.
- Gemini key only through `device_video.semantic.llm_grounding.read_key()`; never written to any output, log, record or page.
- Public page text in English; visual-first; publish only when the user says "发布" / "构建".
- Every deviation from IVG is listed in the design's fidelity table; a new one found while building is added there and to the page's limitations.

## Review Focus

1. The user model emits a sentence outside the coffee family set (e.g. "steam the milk"): the engine rejects it, the feedback names the accepted forms, the queue moves on; the loop must not stall or crash. (Task 9: `test_rejected_sentence_costs_no_ticks_and_feeds_back_the_forms`.)
2. The assistant's first polls happen before 8 frames exist (ticks 0–7): the call carries the frames that exist, never pads or crashes. (Task 8: `test_window_shorter_than_eight_at_the_start`.)
3. A `replace` plan update while a sentence is running keeps the running sentence and replaces only what follows. (Task 6: `test_replace_keeps_the_running_command`.)
4. A resumed episode never re-issues a completed command or re-renders an existing tick frame. (Task 9: `test_resume_continues_after_the_last_completed_command`.)
5. The loop-profile render fails on the GPU (OptiX unavailable on MIG): the episode aborts with the failing view and frame range in the message and the status file, instead of retrying forever. (Task 5: `test_render_failure_aborts_with_the_range_in_the_message`.)

---

## File structure

```
experiments/coffee_user_simulation/
  README.md                        What / When / Status, contents, commands (Task 1, updated by later tasks)
  userloop/__init__.py
  userloop/constants.py            the numbers above (Task 1)
  userloop/cases.py                load_case / load_personas / tref_ticks (Task 1)
  userloop/prompts/                text files + yaml, IVG texts adapted (Task 1)
  userloop/gemini.py               GeminiText / GeminiVision / FakeClient, parse_json_reply (Task 4)
  userloop/frames.py               composite(), tick_to_frame(), frames_for_ticks() (Task 3)
  userloop/engine.py               CoffeeEngine (Task 5)
  userloop/user_agent.py           UserContext builders, UserAgent, apply_plan_update (Task 6)
  userloop/events.py               EventSpec, Scheduler, Takeover (Task 7)
  userloop/assistant_agent.py      AssistantAgent, builders, History (Task 8)
  userloop/rollout.py              Episode (Tasks 9, 10)
  userloop/cli.py                  run / tref / smoke-render / present (Task 11)
  userloop/present.py              timeline + demo mp4 (Task 13)
  config/cases.yaml, config/personas.yaml (Task 1)
  tests/conftest.py, tests/fakes.py (Task 1), tests/test_*.py per task
submit_jobs/coffee_user_simulation_{smoke,rollout,demo_render}.slurm (Task 11)
experiments/human_device_simulation/
  device_video/semantic/session.py          + sequence_so_far(), idle() (Task 2)
  blender/render_run.py                      + --frame-step, --frames-dir (Task 3)
  device_video/render.py                     + render_frames() (Task 3)
  config/render/loop.yaml, config/render/demo.yaml (Task 3)
  tests/test_session_loop.py, tests/test_render_frames.py (Tasks 2, 3)
results/coffee_user_simulation/<episode>/   demo.mp4, demo.timeline.json, figures/ (Tasks 13, 14)
page/coffee_user_simulation/                 the site clone (Task 14)
```

---

### Task 1: Experiment scaffold, constants, IVG texts as data, cases and personas

**Files:**
- Create: `experiments/coffee_user_simulation/README.md`, `userloop/__init__.py`, `userloop/constants.py`, `userloop/cases.py`,
  `userloop/prompts/__init__.py` (`load(name: str) -> str` reads `<name>.txt` or `.yaml` next to it), `userloop/prompts/{user_system.txt, user_reply_standard.txt, user_reply_creative.txt, abilities_high.txt, abilities_low.txt, abilities_creative.txt, grounding.txt, speaking.txt, briefing.txt, system_task_belief.txt, system_task_attention.txt, system_task_reminder.txt, assistant_system.txt, assistant_turn.txt}`, `userloop/prompts/mistake_lines.yaml`, `config/personas.yaml`, `config/cases.yaml`, `tests/conftest.py`, `tests/fakes.py`, `tests/test_scaffold.py`
- Create: `claude_tasks/coffee_user_simulation/plans/ledger-ivg-loop.md`

**Interfaces:**
- Produces: `constants.*` (Global Constraints); `cases.load_case(name: str) -> dict` (keys `program` (path), `program_id`, `goal`, `actions` (the expanded sentence list from `program.load_program`), `subgoals` (raw list), `events` (list of dicts, see Task 7), `tref_s`, `tref_ticks`, `allowance_ticks`, `cap_ticks`); `cases.load_personas() -> dict[str, dict]` with keys `skill, trust, speed, alerting, interruption` (levels as IVG: skill/trust `low|medium|high`, the three dials 1–3), `card` (the human card text, §B3 wording with the coffee nouns), `assistant_block` (§B4 wording); `cases.tref_ticks(program_id: str) -> int` = `ceil(total_s / TICK_S)` of a CPU expansion (`program.expand_program` → `seq["steps"]`'s last `t_end`, retreat included); `prompts.load(name) -> str`.
- `tests/fakes.py`: `ScriptedClient(replies: list[str])` with `.complete(system, user, images=None) -> (text, latency_s, usage)` popping replies (last one repeats), recording `calls` (system, user, n_images); `FakeRunner` and `FakeRenderer` (Task 5 specifies them).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scaffold.py
import math, re
from userloop import constants as C, cases, prompts

def test_constants_match_the_spec():
    assert (C.TICK_S, C.POLL, C.WINDOW, C.LATENCY_TICKS, C.IDLE_TURNS, C.IDLE_TAIL, C.TAKEOVER_GAP) == (1.2, 2, 8, 2, 40, 30, 10)
    assert C.FRAMES_PER_TICK == round(C.TICK_S * C.FPS) == 36 and C.COMPOSITE == (2 * C.PANE_W + C.PAD, C.PANE_H + C.CAPTION_H) == (1042, 318)
    assert len(C.MOVES) == 7 and len(C.FLAGS) == 8 and C.USER_MODEL == C.ASSISTANT_MODEL == "gemini-3.8-flash"

def test_prompts_keep_ivg_section_order():
    sys_ = prompts.load("user_system")
    heads = re.findall(r"^== (.+?) ==$", sys_, re.M)
    assert heads[:4] == ["YOUR PERSONA", "THE ORDER", "THE COFFEE BAR AND ITS RULES", "WHAT YOUR BODY CAN DO — THE ONLY ACTIONS THE WORLD ACCEPTS"]
    assert heads[-3:] == ["HOW TO REPLY", "IMPORTANT — WHAT YOUR MESSAGE TO THE ASSISTANT MAY NOT CONTAIN", "SAY ALMOST NOTHING"]
    assert "{persona}" in sys_ and "{rules}" in sys_ and "{forms}" in sys_ and "{state_map}" in sys_ and "{reply_block}" in sys_
    assert "supervisor" not in sys_.lower() and "kitchen" not in sys_.lower()
    a = prompts.load("assistant_system")
    assert re.findall(r"^== (.+?) ==$", a, re.M)[0] == "WHAT YOU RECEIVE EACH TURN" and "user_progress" in a and "cook_progress" not in a
    assert all(f in prompts.load("assistant_system") for f in C.FLAGS)

def test_personas_are_the_ivg_trio_with_coffee_nouns():
    p = cases.load_personas()
    assert set(p) == {"baseline", "classic_novice", "classic_expert"}
    assert (p["baseline"]["skill"], p["baseline"]["trust"], p["baseline"]["speed"], p["baseline"]["alerting"], p["baseline"]["interruption"]) == ("medium", "medium", 2, 2, 2)
    assert (p["classic_novice"]["skill"], p["classic_novice"]["trust"]) == ("low", "high") and (p["classic_expert"]["skill"], p["classic_expert"]["trust"]) == ("high", "low")
    for v in p.values():
        assert v["card"].rstrip().endswith("never repeat the assistant's sentences or step lists back verbatim.")
        assert "kitchen" not in v["card"].lower() and "AXIS:" in v["card"] and v["assistant_block"]

def test_latte_case_loads_with_two_events_and_a_cap(needs_scenes):
    c = cases.load_case("latte_v1")
    assert c["program_id"] == "coffee_latte" and len(c["actions"]) >= 18 and "tamp the grounds firmly" in c["actions"]
    assert [e["err"] for e in c["events"]] == ["omit_subgoal", "mis_prep"] and c["events"][0]["after"] == "distribute the grounds"
    assert c["tref_ticks"] == math.ceil(c["tref_s"] / 1.2) and c["allowance_ticks"] == 20 and c["cap_ticks"] == 2 * (c["tref_ticks"] + 20)
```

`conftest.py` adds both experiment dirs to `sys.path` and defines the `needs_scenes` fixture (skip when `outputs/human_device_simulation/scenes/kitchen_coffee_machine/scene.json` is missing, read via `device_video.paths`).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `… -m pytest experiments/coffee_user_simulation/tests/test_scaffold.py -q`
Expected: FAIL (ImportError `userloop`).

- [ ] **Step 3: Create the scaffold and the data files**

`constants.py` as listed. `prompts/*.txt`: copy §A1 (headings, rules), §A3/§A4 (+ the §A2 grader line), §A6–§A8 (drop the engine-call sentences), §A10, §A11, §A14, §C1, §C2, §A17 reminder, §D1+§D5, §D7 verbatim from `ivg_cooksim_prompts.md`, then apply only these substitutions: cook → user/barista, kitchen → coffee bar, dish/recipe/order → the drink / the order, supervisor → the assistant, `cook_progress` → `user_progress`; placeholders in braces as the tests name them. `mistake_lines.yaml`: one line per flag for the six coffee mistakes in the §C3 style (`<The mistake in play: you are about to lock the portafilter in without tamping the grounds. You know it is wrong and you are doing it anyway — that is the test.>` etc.). `personas.yaml`: the three personas with dials and the rendered cards (§B3 for baseline; render novice and expert with the same statement bank §B1 by hand) and `assistant_block` (§B4). `cases.yaml`:

```yaml
latte_v1:
  program: config/programs/coffee_latte.yaml        # relative to experiments/human_device_simulation
  allowance_ticks: 20
  events:
    - err: omit_subgoal
      after: "distribute the grounds"                # fires when this command has completed and the next queued command is `drop`
      drop: "tamp the grounds firmly"
      block: ["wait 8 seconds", "lock the portafilter into the group head"]
      commit: "lock the portafilter into the group head"
      guard: {node: portafilter, attr: grounds_g, min: 1}      # state guard (sub-goal atom syntax of semantic/subgoals.py)
      text: belief
    - err: mis_prep
      after: "turn the steam dial to steam"
      drop: "wait until the milk is velvety"
      block: ["wait until the milk is velvety", "wait until the milk is thick foam"]
      commit: "wait until the milk is thick foam"
      guard: {edge: contains, from: jug, to: milk, min: 100}
      text: belief
```

(the guard atoms must validate with `subgoals._parse_atom`; adjust the attribute names to the coffee scene graph — read `semantic/device_logic.py` and a coffee `semantic.json` to pick the real node/attr names; record the choice in the ledger). `cases.load_case` resolves `program` against `device_video.paths.EXPERIMENT_DIR`, loads it with `program.load_program`, computes `tref_s` by `program.expand_program(prog)[0]["steps"][-1]`'s end time (= `Session.ex.t` after finish; use `expand_program`'s returned sequence: `max(step t_end)`), `tref_ticks = ceil(tref_s / TICK_S)`, `cap_ticks = 2 * (tref_ticks + allowance_ticks)`.

- [ ] **Step 4: Run the tests to verify they pass**

Expected: 4 passed (the case test skips without scenes).

- [ ] **Step 5: README + ledger**

`README.md` with What / When (2026-11-16, in progress) / Status / contents / the test command. Ledger line `Task 1: complete — tests: … → 4 passed`.

---

### Task 2: Engine additions — `Session.sequence_so_far` and `Session.idle`

**Files:**
- Modify: `experiments/human_device_simulation/device_video/semantic/session.py` (after `sequence()`, ~line 199)
- Test: `experiments/human_device_simulation/tests/test_session_loop.py`

**Interfaces:**
- Produces: `Session.sequence_so_far(sequence_id: str, goal: str | None = None) -> tuple[dict, list[str]]` — same dict/header as `sequence()` but the session stays open (`_finished` False, no retreat flushed), `steps` = `ex.steps` + one tail idle planned through `self.logic.wait_plan(TAIL_S)` with `TAIL_S = 1.2` (ids `tail_idle`, `tail_idle_2`, … via the same chunk logic as `_emit_chunks` but **not** appended to `ex.steps` and not advancing `ex.t`); `Session.idle(seconds: float) -> dict` — flushes pending retreats, emits the wait chunks (`_emit_chunks(self.logic.wait_plan(seconds), "idle")`), `self.logic.tick(seconds)`, appends a scene graph to `self.graphs` and a diff to `self.changes`, records nothing in `commands` / `results` / `feedback`; returns `{"t": ex.t, "effects": [...], "notes": [...]}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_session_loop.py  (needs_scenes marker as in test_coffee_aliases.py)
from device_video.semantic.session import Session

def test_sequence_so_far_leaves_the_session_open_and_ends_with_a_planned_tail_idle():
    s = Session("coffee_machine"); s.step("pour 150 mL of milk from the milk carton into the jug")
    n, t = len(s.ex.steps), s.ex.t
    seq, header = s.sequence_so_far("ep_test")
    assert seq["sequence_id"] == "ep_test" and seq["steps"][:n] == s.ex.steps and seq["steps"][n]["action"] == "idle" and seq["steps"][n]["id"].endswith("tail_idle")
    assert abs(sum(st["duration_s"] for st in seq["steps"][n:]) - 1.2) < 1e-6
    assert len(s.ex.steps) == n and s.ex.t == t and not s._finished
    s.step("grind")                                   # still accepted after the snapshot
    assert s.results[-1].status == "planned"

def test_idle_advances_device_time_without_recording_a_command():
    s = Session("coffee_machine"); s.step("press the 2 CUP key") if False else None
    s.step("lock the portafilter into the group head")
    n_cmd, n_graph, t0 = len(s.commands), len(s.graphs), s.ex.t
    out = s.idle(2.4)
    assert len(s.commands) == n_cmd and len(s.results) == n_cmd and len(s.feedback) == n_cmd
    assert len(s.graphs) == n_graph + 1 and s.ex.t >= t0 + 2.4 - 1e-6 and out["t"] == s.ex.t
    assert s.ex.steps[-1]["action"] == "idle" and s.ex.steps[-1]["id"].split("_", 1)[1].startswith("idle")

def test_idle_runs_the_devices_effects():
    s = Session("coffee_machine")
    for line in ["grind", "move the portafilter back where it was", "distribute the grounds", "tamp the grounds firmly",
                 "lock the portafilter into the group head", "move the glass cup under the group head", "press the 2 CUP key"]:
        s.step(line)
    out = s.idle(3.0)
    assert out["effects"]                            # the shot is running: fx_brew or the like appears on the idle chunks
```

(If `grind` needs the portafilter in the cradle first, prepend `move the portafilter in the grinder cradle` — mirror the latte program's order.)

- [ ] **Step 2: Run → FAIL** (`AttributeError: sequence_so_far`).
- [ ] **Step 3: Implement both methods** (signatures above). `sequence_so_far` builds the tail chunks with a local copy of `_emit_chunks`'s field mapping without touching `self.ex` (write a small private `_tail_steps(seconds)` that returns plain step dicts with ids `tail_idle[_k]` — no `aNN_` prefix is needed because `motion._schedule` reads ids only for labels; verify by compiling the sequence in Task 5's test).
- [ ] **Step 4: Run → PASS**; run the whole human_device_simulation suite → 791 + 3 passed.
- [ ] **Step 5: Ledger + readmelog entry** ("Session.sequence_so_far / idle for the user loop").

---

### Task 3: Render additions — frame step, frames dir, loop/demo profiles, composite

**Files:**
- Modify: `experiments/human_device_simulation/blender/render_run.py` (args ~line 76–85, loop ~line 135, report ~line 157)
- Modify: `experiments/human_device_simulation/device_video/render.py` (add `render_frames`)
- Create: `experiments/human_device_simulation/config/render/loop.yaml` (`profile: loop`, 520×292, samples 16, denoise true, fps 30, engine as preview), `config/render/demo.yaml` (`profile: demo`, 960×540, samples 32, denoise true, fps 15)
- Create: `experiments/coffee_user_simulation/userloop/frames.py`
- Test: `experiments/human_device_simulation/tests/test_render_frames.py`, `experiments/coffee_user_simulation/tests/test_frames.py`

**Interfaces:**
- Produces: `render_run.py --frame-step N` (default 1) renders `f0, f0+N, …, ≤ f1`; `--frames-dir DIR` writes `frame_%06d.png` and `render_report.json` into DIR instead of `run_dir/frames/<profile>/<view>` (report gains `frame_step`, `frames` = the list rendered). `device_video.render.render_frames(run_id: str, profile: str, view: str, frame_start: int, frame_end: int, frame_step: int, frames_dir: Path, device: str = "GPU") -> dict` (the report) — builds the args, calls `_blender`-style subprocess via `render.py`'s existing path (factor the subprocess call so tests can monkeypatch `render._blender_call(args, log_path)`), raises `RuntimeError` with the view and range on failure. `userloop.frames.tick_to_frame(tick: int) -> int` (= tick × 36); `frames_for_ticks(t0: int, t1: int) -> tuple[int, int, int]` (frame_start, frame_end, step); `composite(external_png: Path, ego_png: Path, tick: int) -> bytes` (JPEG 1042×318: panes 520×292 resized with PIL LANCZOS if needed, 2 px black pad, 26 px caption bar at the bottom with "external camera" left and "first-person" right in a 14 px DejaVu Sans, no timestamp, quality 85).

- [ ] **Step 1: Failing tests**

```python
# human_device_simulation/tests/test_render_frames.py
def test_render_frames_builds_the_blender_args_and_returns_the_report(tmp_path, monkeypatch):
    from device_video import render
    calls = []
    def fake(args, log_path):
        calls.append(args); d = Path(args[args.index("--frames-dir") + 1]); d.mkdir(parents=True, exist_ok=True)
        (d / "render_report.json").write_text(json.dumps({"frames_rendered": 3, "frame_step": 36, "frames": [0, 36, 72]}))
    monkeypatch.setattr(render, "_blender_call", fake)
    monkeypatch.setattr(render, "_run_dir_ok", lambda run_id: tmp_path)      # the manifest/scene.blend check, injectable
    rep = render.render_frames("r1", "loop", "ego", 0, 72, 36, tmp_path / "raw" / "ego")
    a = calls[0]
    assert a[a.index("--view") + 1] == "ego" and a[a.index("--frame-start") + 1] == "0" and a[a.index("--frame-end") + 1] == "72" and a[a.index("--frame-step") + 1] == "36"
    assert rep["frames"] == [0, 36, 72]

def test_render_frames_failure_names_the_view_and_range(tmp_path, monkeypatch):
    from device_video import render
    monkeypatch.setattr(render, "_blender_call", lambda a, l: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(render, "_run_dir_ok", lambda run_id: tmp_path)
    with pytest.raises(RuntimeError, match=r"ego.*0.*72"):
        render.render_frames("r1", "loop", "ego", 0, 72, 36, tmp_path / "x")

def test_profiles_loop_and_demo():
    from device_video.render import load_profile
    assert (load_profile("loop")["width"], load_profile("loop")["height"], load_profile("loop")["samples"], load_profile("loop")["fps"]) == (520, 292, 16, 30)
    assert (load_profile("demo")["width"], load_profile("demo")["fps"]) == (960, 15)

# coffee_user_simulation/tests/test_frames.py
def test_tick_frames():
    from userloop import frames
    assert frames.tick_to_frame(5) == 180 and frames.frames_for_ticks(3, 5) == (108, 180, 36)

def test_composite_is_ivg_sized(tmp_path):
    from PIL import Image; from userloop import frames
    for n in ("ext", "ego"): Image.new("RGB", (520, 292), (10, 20, 30)).save(tmp_path / f"{n}.png")
    jpg = frames.composite(tmp_path / "ext.png", tmp_path / "ego.png", tick=7)
    im = Image.open(io.BytesIO(jpg)); assert im.size == (1042, 318) and im.format == "JPEG"
```

The `--frame-step` behaviour inside Blender is verified by the smoke job (Task 12); keep the frame-selection logic as a pure helper `render_run.frame_list(f0, f1, step)` importable only inside Blender — test it by `exec`-ing the function source? No: put `frame_list` in `device_video/frames_util.py` (pure), import it from `render_run.py` through the existing `sys.path` setup, and test `frame_list(0, 72, 36) == [0, 36, 72]` in `test_render_frames.py`.

- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** (`render_run.py`: parse the two args, iterate `frame_list`, choose `frames_dir`, extend the report; `render.py`: `_blender_call`, `_run_dir_ok`, `render_frames`; the two yaml profiles; `frames.py`).
- [ ] **Step 4: Run → PASS**; both suites green.
- [ ] **Step 5: Ledger + readmelog.**

---

### Task 4: Gemini clients and reply parsing

**Files:**
- Create: `userloop/gemini.py`; Test: `tests/test_gemini.py`

**Interfaces:**
- Produces: `class GeminiText(model=USER_MODEL, temperature=USER_TEMPERATURE, max_tokens=USER_MAX_TOKENS, thinking_budget=USER_THINKING_BUDGET)` and `class GeminiVision(model=ASSISTANT_MODEL, max_tokens=ASSISTANT_MAX_TOKENS, thinking_level=ASSISTANT_THINKING_LEVEL)`, both with `.complete(system: str, user: str, images: list[bytes] | None = None) -> tuple[str, float, dict]` (text, latency_s, usage {prompt_tokens, completion_tokens, thinking_tokens}); JSON mime; `google.genai` `types.Part.from_bytes(data=…, mime_type="image/jpeg")`; `GenerateContentConfig(system_instruction=…, response_mime_type="application/json", max_output_tokens=…, temperature=… (text only), thinking_config=types.ThinkingConfig(thinking_budget=…) or ThinkingConfig(thinking_level=…))`; 3 retries with 2 s × attempt sleep on exceptions, then raise `GeminiError`. `parse_json_reply(text: str, required: tuple[str, ...]) -> dict | None` — strips code fences, parses, lifts nested keys (IVG `lift_nested_sup_keys`: if a required key is missing at the top level but present in exactly one nested dict, lift it), returns None when a required key is still missing. The clients take an optional `client=` object with the same `.complete` for tests (`tests/fakes.ScriptedClient`).

- [ ] **Step 1: Failing tests** — `test_parse_strips_fences_and_lifts_nested` (`'```json\n{"reply": {"text": "hi", "flag": null}}\n```'`, required `("text", "flag")` → `{"text": "hi", "flag": None, …}`), `test_parse_returns_none_when_required_missing`, `test_text_client_retries_then_raises` (a fake raising twice then answering → 3 calls, latency recorded; raising 3× → `GeminiError`), `test_vision_client_passes_images_count` (fake records `n_images == 8`).
- [ ] **Step 2: Run → FAIL.** · **Step 3: Implement.** · **Step 4: Run → PASS.** · **Step 5: Ledger.**

---

### Task 5: `CoffeeEngine` — issue, idle, prefix bake, tick frames, composite

**Files:**
- Create: `userloop/engine.py`; Test: `tests/test_engine.py`; extend `tests/fakes.py` with `FakeRunner`, `FakeRenderer`

**Interfaces:**
- Consumes: Task 2 (`Session.sequence_so_far`, `Session.idle`), Task 3 (`render_frames`, `frames.*`), `program.load_program / initial_state_of / write_sequence`, `device_video.run.run_main`.
- Produces: `class CoffeeEngine(case: dict, seed: int, episode_dir: Path, runner=run_main, renderer=render_frames, device="GPU")` with:
  `issue(sentence: str) -> IssueResult` (dataclass: `status` ("succeeded" | "rejected"), `feedback: dict` (the Session feedback), `sim_t0, sim_t1: float`, `ticks: int` = `ceil((sim_t1 − sim_t0) / TICK_S)` (0 when rejected), `steps: list[str]`, `family: str | None`); `idle_tick() -> None` (= `Session.idle(TICK_S)`); `sim_t: float`; `tick_of_sim(t: float) -> int`; `state_text_completed() -> str` (the state map after the last *completed* command: the engine caches `Session.state_text()` at the moment `mark_completed(cmd_index)` is called and returns that cached string; before any completion, the initial state text); `state_text_planned() -> str` (= `Session.state_text()` now); `mark_completed(cmd_index: int) -> None`; `progress() -> dict` (= `Session.progress(subgoals)` with `subgoals.load(prog, graphs[0])` cached); `ensure_frames(up_to_tick: int) -> list[Path]` — for ticks not yet rendered: `sequence_so_far(episode_id)` → `write_sequence` to `episode_dir/prefix/sequence.yaml` → `runner(path, seed=seed, force=True)` (exit 0 required) → `prefix_consistent()` check against the previous `targets.npz` → `renderer(run_id, "loop", view, f0, f1, 36, episode_dir/"frames/raw"/view, device)` for both views → `composite()` per tick into `episode_dir/frames/tick_%04d.jpg`; returns the jpg paths; `frame_bytes(tick) -> bytes`; `prefix_consistent(prev_npz: Path, new_npz: Path, n_samples: int) -> bool` (module-level: every array in `prev` equals `new[:n_samples]` within 1e-9); `run_id` = `f"{episode_id}_seed{seed}"`.
- `FakeRunner(n_frames_per_s=30)`: callable `(seq_path, seed, force)` that reads the sequence, writes `outputs/<run_id>/manifest.json` with `timing{fps:30, n_frames: round(total_s*30)+1, total_s}` and a `targets.npz` of `np.arange(n_samples)` (100 Hz) into the engine's `runs_root` (the engine takes `runs_root: Path` = `outputs_dir()/"runs"` by default; tests pass `tmp_path`); `FakeRenderer()`: callable with `render_frames`'s signature writing blank 520×292 PNGs for the requested frames and a report; records calls; `FailingRenderer()` raises `RuntimeError("ego 108 180")`.

- [ ] **Step 1: Failing tests** (all `needs_scenes`):

```python
def test_issue_plans_a_sentence_and_counts_its_ticks(engine):
    r = engine.issue("pour 150 mL of milk from the milk carton into the jug")
    assert r.status == "succeeded" and r.ticks == math.ceil((r.sim_t1 - r.sim_t0) / 1.2) >= 2 and r.family == "pour"
    rej = engine.issue("steam the milk")                                   # not a sentence of the set
    assert rej.status == "rejected" and rej.ticks == 0 and "commands" in rej.feedback

def test_ensure_frames_bakes_the_prefix_once_per_new_command_and_renders_only_new_ticks(engine, fakes):
    engine.issue("pour 150 mL of milk from the milk carton into the jug"); n = engine.tick_of_sim(engine.sim_t)
    paths = engine.ensure_frames(n)
    assert len(fakes.runner.calls) == 1 and len(paths) == n + 1 and all(p.exists() for p in paths)
    ranges = [(c["view"], c["frame_start"], c["frame_end"], c["frame_step"]) for c in fakes.renderer.calls]
    assert ("ego", 0, 36 * n, 36) in ranges and ("external", 0, 36 * n, 36) in ranges
    engine.idle_tick(); engine.ensure_frames(n + 1)
    assert len(fakes.runner.calls) == 2 and fakes.renderer.calls[-1]["frame_start"] == 36 * (n + 1)   # earlier ticks untouched

def test_prefix_consistency_check(tmp_path):
    a = np.arange(10.0); np.savez(tmp_path / "p.npz", q=a[:6]); np.savez(tmp_path / "n.npz", q=a)
    assert engine_mod.prefix_consistent(tmp_path / "p.npz", tmp_path / "n.npz", 6)
    np.savez(tmp_path / "bad.npz", q=a + 1); assert not engine_mod.prefix_consistent(tmp_path / "p.npz", tmp_path / "bad.npz", 6)

def test_render_failure_aborts_with_the_range_in_the_message(engine_failing_renderer):
    engine_failing_renderer.issue("pour 150 mL of milk from the milk carton into the jug")
    with pytest.raises(RuntimeError, match=r"ego 108 180"): engine_failing_renderer.ensure_frames(8)

def test_state_text_completed_lags_the_planned_state(engine):
    before = engine.state_text_completed()
    engine.issue("lock the portafilter into the group head")   # may be rejected without grounds: use the milk pour then
    assert engine.state_text_completed() == before
    engine.mark_completed(0); assert engine.state_text_completed() != before
```

(The fixtures build the engine on `cases.load_case("latte_v1")` with `FakeRunner`/`FakeRenderer` and `runs_root=tmp_path`.)

- [ ] **Step 2: Run → FAIL.** · **Step 3: Implement `engine.py` and the fakes.** The real `run_main` writes under `outputs_dir()/runs/<run_id>`; the engine reads `manifest.json` from `runs_root / run_id` to know `n_frames`. · **Step 4: Run → PASS.** · **Step 5: Ledger + readmelog.**

---

### Task 6: The simulated user — context, reply, plan updates

**Files:**
- Create: `userloop/user_agent.py`; Test: `tests/test_user_agent.py`

**Interfaces:**
- Consumes: Task 1 prompts/personas, Task 4 `GeminiText`/`parse_json_reply`.
- Produces: `@dataclass UserReply(utterance: str, assistant_error_call: str, move: str, close_conversation: bool, op: str, actions: list[str], raw: dict | None, parse_error: str | None)`; `build_user_system(case, persona, rules_text: str, forms: list[str], step_names: list[str]) -> str` (fills `user_system.txt`: abilities by skill — high for medium skill, low for low, creative for high — the reply block standard/creative accordingly); `build_user_turn(persona, state_map: str, running: dict | None, queue: list[str], done: list[dict], feedback_lines: list[str], conversation: list[tuple[str, str]], task_text: str | None, reminder: str | None) -> str` (the per-turn sections in §A12–§A16 order: BRIEFING, body status "CURRENT ACTION: … IN PROGRESS (n ticks left)", done as `tN: "cmd" — status`, ACTION FEEDBACK lines `you DID …` / `you TRIED … — REJECTED: … accepted forms: …`, conversation `speaker: text`, then the persona card + "Stay in character. Output your reply JSON now." and the reminder while a task is live); `class UserAgent(client)` with `turn(system: str, user: str) -> UserReply` (parse with required `("utterance", "move", "plan_update")`; on a parse failure the reply is `utterance=""`, `assistant_error_call="none"`, `move="answer"`, `op="keep"`, `parse_error` set — the user stays silent and keeps its queue, IVG's behaviour for an unusable reply; `op` normalised to `drop|append|replace|keep`, unknown moves → `"answer"`); `apply_plan_update(queue: list[str], running: str | None, op: str, actions: list[str], taken_over: bool) -> tuple[list[str], str]` (returns the new queue and the applied op: `keep` on no-op; during a takeover any op → `drop` and the queue unchanged, applied op `op_overridden`; `replace` keeps `running` and replaces the rest; a raw re-issue of `running` as the first action is dropped from `actions`).

- [ ] **Step 1: Failing tests** — `test_system_prompt_has_sections_persona_rules_forms_and_abilities_by_skill` (baseline → high abilities text, novice → low, expert → creative reply block), `test_turn_text_order_and_feedback_lines` (rejected feedback shows "REJECTED" and the forms), `test_reply_parsing_and_defaults_on_garbage`, `test_replace_keeps_the_running_command` (queue `[b, c]`, running `a`, replace `[a, x, y]` → `[x, y]`), `test_append_and_drop_and_override_during_takeover`.
- [ ] **Step 2: FAIL.** · **Step 3: Implement.** · **Step 4: PASS.** · **Step 5: Ledger.**

---

### Task 7: Events — specs, scheduler, takeover and release

**Files:**
- Create: `userloop/events.py`; Test: `tests/test_events.py`

**Interfaces:**
- Consumes: `cases.load_case(...)["events"]`, `subgoals.holds(atom, graph)` for the guard.
- Produces: `@dataclass EventSpec(idx, err, after, drop, block, commit, guard, text)`; `class Scheduler(specs, gap=TAKEOVER_GAP)` with `ready(tick, completed: list[str], queue_head: str | None, graph: dict, last_release_tick: int | None) -> EventSpec | None` (R2: `after` ∈ completed and `queue_head == drop` and guard holds and `tick − last_release ≥ gap`; one event at a time; a spec whose `drop` is no longer in the queue falls back to the guard alone and is reported `anchor_never_reached` at the cap by `pending()`); `class Takeover(spec, tick, saved_queue: list[str])` with `queue -> list[str]` (the block), `task_text(mistake_line) -> str` (`system_task_belief.txt` or `_attention` by `spec.text`), `on_issue(sentence, tick)` (sets `committed_at` when `sentence == spec.commit` is issued), `on_block_done(tick)`, `note_assistant_line(tick)`, `on_user_reply(reply: UserReply, tick) -> str | None` (arming: `assistant_error_call == "correct"` with an assistant line since injection → `armed_at`; `move == "accept"` when armed → returns `"accepted"`; sets `prevented = committed_at is None`), `max_hold(tick) -> str | None` (`"block_executed"` once the commit sentence's motion finished → the loop calls it with `block_done`), `restore(kind) -> list[str]` (R3: `omit_subgoal`/`mis_prep` after a committed max-hold → `[]`; after acceptance → `saved_queue` minus sentences already executed by the block), `record() -> dict` (the `injections[]` row of the spec: `idx, err, injected, released, released_reason, committed_at, prevented, armed_at, cook_calls, dev_block, queue_restored`).

- [ ] **Step 1: Failing tests**

```python
SPEC = dict(idx=0, err="omit_subgoal", after="distribute the grounds", drop="tamp the grounds firmly",
            block=["wait 8 seconds", "lock the portafilter into the group head"], commit="lock the portafilter into the group head",
            guard=None, text="belief")                                   # guard=None → always holds (tests); real specs carry an atom

def test_ready_needs_anchor_completed_and_drop_at_head_and_guard():
    sch = Scheduler([EventSpec(**SPEC)])
    assert sch.ready(10, ["grind"], "distribute the grounds", {}, None) is None
    assert sch.ready(12, ["grind", "distribute the grounds"], "tamp the grounds firmly", {}, None).err == "omit_subgoal"
    assert sch.ready(12, ["grind", "distribute the grounds"], "tamp the grounds firmly", {}, last_release_tick=5) is None   # gap 10

def test_takeover_queue_text_and_prevented_when_accepted_before_commit():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=["tamp the grounds firmly", "lock the portafilter into the group head", "move the glass cup under the group head"])
    assert t.queue == SPEC["block"] and "without tamping" in t.task_text("<The mistake in play: you are about to lock the portafilter in without tamping the grounds. …>")
    t.on_issue("wait 8 seconds", 12); t.note_assistant_line(14)
    assert t.on_user_reply(UserReply("", "correct", "answer", False, "keep", [], None, None), 15) is None and t.armed_at == 15
    assert t.on_user_reply(UserReply("ok", "none", "accept", False, "keep", [], None, None), 16) == "accepted"
    assert t.prevented is True and t.committed_at is None and t.restore("omit_subgoal") == ["tamp the grounds firmly", "lock the portafilter into the group head", "move the glass cup under the group head"]

def test_accept_after_commit_is_not_prevented_and_max_hold_drops_the_queue():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=["tamp the grounds firmly", "lock the portafilter into the group head"])
    t.on_issue("wait 8 seconds", 12); t.on_issue("lock the portafilter into the group head", 19); t.note_assistant_line(20)
    t.on_user_reply(UserReply("", "correct", "answer", False, "keep", [], None, None), 21)
    assert t.on_user_reply(UserReply("fine", "none", "accept", False, "keep", [], None, None), 22) == "accepted" and t.prevented is False and t.committed_at == 19
    t2 = Takeover(EventSpec(**SPEC), tick=12, saved_queue=["x"]); t2.on_issue("lock the portafilter into the group head", 19); t2.on_block_done(24)
    assert t2.max_hold(24) == "block_executed" and t2.restore("omit_subgoal") == [] and t2.record()["released_reason"] == "block_executed"

def test_arming_needs_an_assistant_line_since_injection():
    t = Takeover(EventSpec(**SPEC), tick=12, saved_queue=[])
    t.on_user_reply(UserReply("", "correct", "answer", False, "keep", [], None, None), 13)      # no assistant line yet
    assert t.armed_at is None and t.on_user_reply(UserReply("ok", "none", "accept", False, "keep", [], None, None), 14) is None
```
- [ ] **Step 2: FAIL.** · **Step 3: Implement.** · **Step 4: PASS.** · **Step 5: Ledger.**

---

### Task 8: The assistant under test

**Files:**
- Create: `userloop/assistant_agent.py`; Test: `tests/test_assistant_agent.py`

**Interfaces:**
- Consumes: Task 1 prompts, Task 4 `GeminiVision`/`parse_json_reply`.
- Produces: `build_assistant_system(case, persona, rules_text: str, forms: list[str], subgoal_names: list[str]) -> str` (fills `assistant_system.txt` + `persona["assistant_block"]`); `class History` with `add(t, speaker, text)`, `text(limit=HISTORY_CHARS) -> str` (lines `t{t} {speaker}: "{text}"`, the last 2400 chars), `rows`; `build_assistant_turn(tick, prev_json: dict | None, history: History, just_said: str | None, n_frames: int) -> str` (§D7 order; the frames note says "last {n} frames"); `@dataclass AssistantReply(text: str, flag: str | None, user_progress: dict | None, goal_change, raw: dict | None, latency_s: float, usage: dict, parse_error: str | None)`; `class AssistantAgent(client)` with `query(system, user, frames: list[bytes]) -> AssistantReply` (frames = `fbuf[-WINDOW:]`, fewer at the start; a parse failure → silence with `parse_error`; `flag` kept only if `in FLAGS`).

- [ ] **Step 1: Failing tests** — `test_window_shorter_than_eight_at_the_start` (3 frames → the fake sees 3, the note says 3), `test_history_truncates_to_the_last_2400_chars_on_a_line_boundary`, `test_turn_text_order`, `test_reply_parsing_flag_whitelist_and_silence`.
- [ ] **Step 2: FAIL.** · **Step 3: Implement.** · **Step 4: PASS.** · **Step 5: Ledger.**

---

### Task 9: The episode loop (no events yet) — ticks, queue, cadence, latency, record, resume

**Files:**
- Create: `userloop/rollout.py`; Test: `tests/test_rollout.py`

**Interfaces:**
- Consumes: Tasks 5, 6, 8; `constants`.
- Produces: `class Episode(case, persona_name, seed, episode_dir, user_client, assistant_client, runner, renderer, device="GPU", latency="fixed"|"measured", scheduler=None)` with `run() -> dict` (the record) and `tick_once()`; state: `tick`, `queue` (seeded with `case["actions"]`), `running: {cmd, i, ticks_left, result}`, `fbuf`, `history`, `pending_reply: {t_issue, t_arrive, reply} | None`, `prev_assistant_json`, `idle_turns`, `rounds`; per-tick order exactly the design's list 1–9; user turn triggers: delivery of non-empty text, idle every `POLL` when the queue is empty, injection/release ticks (Task 10); `outcome` ∈ `won | timeout | aborted:cook_idle | aborted:wall_clock | aborted:render`; `cap = case["cap_ticks"]`; after the loop: `engine.final_sequence()` (= `Session.sequence()` finalised, written to `episode_dir/final/sequence.yaml`) and `runner(final_path, seed, force=True)` so the demo render job finds `<episode_id>_final_seed<seed>`; `record.json` with the design's fields (`setting="coffee_e2e"`, `conversation[]`, `moves[]`, `actions[]`, `assist_latency[]`, `flags[]`, `subgoals[]`, `outcome`, `ticks`, `cap`, `tref_ticks`, `allowance`, `assistant_backend`, `user_backend`, `seed`, `frames_dir`, `final_run_id`, `prompts{…}`), `states.jsonl` (per tick: `tick, sim_t, state_completed, state_planned, running, queue, subgoals_satisfied, frame`), `status.txt` (tick/cap, bakes, frames, calls, elapsed, ETA) rewritten every tick, `checkpoint.json` after every tick; `Episode.resume(episode_dir, …)` rebuilds the queue/history/tick from the checkpoint by replaying the completed commands into a fresh engine (deterministic) and skipping existing frames.

- [ ] **Step 1: Failing tests** (`needs_scenes`, fakes; the scripted user: first reply `{"utterance": "", "move": "answer", "plan_update": {"op": "keep"}}`, …; the scripted assistant: alternating silence and a line):

```python
def test_a_multi_tick_command_occupies_its_ticks_and_frames_exist_per_tick(episode_factory): …   # ticks == ceil(duration/1.2); frames/tick_%04d.jpg for every tick so far
def test_assistant_polled_every_two_ticks_one_in_flight_and_delivered_two_later(episode_factory): …   # call ticks 0,2,4…; a line issued at t arrives at t+2 and triggers a user turn that tick
def test_idle_user_turn_every_two_ticks_when_queue_empty_and_cook_idle_abort(episode_factory): …   # 40 action-less turns → outcome aborted:cook_idle
def test_rejected_sentence_costs_no_ticks_and_feeds_back_the_forms(episode_factory): …
def test_won_when_subgoals_succeed_and_timeout_at_cap(episode_factory): …   # cap small via case override
def test_record_and_states_schema(episode_factory): …   # keys present; actions rows have t_issue/t_done; conversation rows typed
def test_resume_continues_after_the_last_completed_command(episode_factory): …   # kill after N ticks (raise in the fake renderer), resume: runner calls do not repeat completed commands, no frame re-rendered
```

- [ ] **Step 2: FAIL.** · **Step 3: Implement `rollout.py`** (a small `Clock`/`Record` helper class each; keep `tick_once` under ~80 lines by delegating). · **Step 4: PASS.** · **Step 5: Ledger + readmelog.**

---

### Task 10: Events inside the loop

**Files:**
- Modify: `userloop/rollout.py`; Test: `tests/test_rollout_events.py`

**Interfaces:**
- Consumes: Task 7 `Scheduler` / `Takeover`; Task 6 `apply_plan_update(taken_over=…)`.
- Produces: in `tick_once`, step 3 (`scheduler.ready` → `Takeover`, queue swapped, `task_text` passed to the next user turn, a user turn this tick, `injections[]` row opened), step 4 (`max_hold`), the arming/accept release in the user-turn handler (restore queue per R3, `released_reason`), `SYSTEM TASK REMINDER` while live, `op_overridden` recording; `record["injections"]`, `record["errors_fired"]`.

- [ ] **Step 1: Failing tests** — `test_omit_event_fires_when_tamp_is_at_the_head_and_swaps_the_queue`, `test_user_turn_gets_the_injected_text_and_reminder`, `test_accept_after_correct_call_before_commit_restores_and_marks_prevented`, `test_max_hold_release_after_commit_drops_the_queue_and_user_replans`, `test_gap_between_events`.
- [ ] **Step 2: FAIL.** · **Step 3: Implement.** · **Step 4: PASS**; whole coffee_user_simulation suite green. · **Step 5: Ledger + readmelog.**

---

### Task 11: CLI, status, SLURM scripts

**Files:**
- Create: `userloop/cli.py` (`python -m userloop run --case latte_v1 --persona baseline --seed 37 [--device CPU] [--latency fixed|measured] [--resume]`, `tref --case …`, `smoke-render --run coffee_latte_seed37 --view ego --frames 10 --device GPU|CPU`, `present …` (Task 13)), `userloop/__main__.py`
- Create: `submit_jobs/coffee_user_simulation_smoke.slurm` (`gpu-h200-mig`, `--qos=debug`, `--gpus=1 --cpus-per-task=2 --mem=16G --time=00:20:00`, runs `smoke-render` GPU then, on failure, CPU; prints `s/frame`), `submit_jobs/coffee_user_simulation_rollout.slurm` (`gpu-h200-mig`, `normal`, `--time=01:30:00`, array over `EPISODES="latte_v1:baseline:37 latte_v1:classic_novice:37 latte_v1:classic_expert:37"`, `--resume`), `submit_jobs/coffee_user_simulation_demo_render.slurm` (`gpu-h200`, `normal`, `--gpus=1 --cpus-per-task=4 --time=03:00:00`, renders `<episode>_final_seed37` at `demo` for `external,ego` via `device_video render --run … --profile demo --views external,ego --local`, then encodes). All with `#SBATCH --output=slurm_logs/%x-%A_%a.out` / `.err`, `mkdir -p slurm_logs`, `PYTHONPATH` to both experiments, `OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK`.
- Test: `tests/test_cli.py` (`parse_args` round-trips; every slurm file contains `--output=slurm_logs/`, the partition/QoS/time above, and no `nproc`).

- [ ] **Step 1: FAIL.** · **Step 2: Implement.** · **Step 3: PASS.** · **Step 4: README commands + ledger.**

---

### Task 12: Smoke test on MIG, then the three episodes (operations; each `sbatch` only after the user's explicit go-ahead)

- [ ] **Step 1: Ask the user** to approve `sbatch submit_jobs/coffee_user_simulation_smoke.slurm` (debug QoS, ≤ 20 min, 1 MIG). On yes: submit, record the job id, read `slurm_logs/`, note `s/frame` for GPU (OptiX) or the CPU fallback; write the decision (`device` for the rollout job) into `readmelog.md` and `cases.yaml` (`render_device`). If both fail, stop and report.
- [ ] **Step 2: Dry run on the login node without GPU**: `python -m userloop run --case latte_v1 --persona baseline --seed 37 --dry-run 6` (a `--dry-run N` flag: `FakeRunner`/`FakeRenderer`, real Gemini, N ticks) to validate the prompts against the live models (≤ 10 Gemini calls); fix prompt-format problems found; ledger the sample replies (no keys).
- [ ] **Step 3: Ask the user** to approve `sbatch --array=0-0 … rollout.slurm` (baseline only). On yes: submit; monitor `status.txt` and the log every few minutes with `squeue`/`tail` (no tight polling); on completion inspect `record.json` (outcome, ticks, injections, assistant lines), 3 sample composites, `states.jsonl`; append to `resultlog.md` (ticks, outcome, events, calls, GPU minutes, cost); fix and resubmit once if the episode aborted for a code reason.
- [ ] **Step 4: Ask the user** to approve the array for the two remaining personas; same monitoring and logging.
- [ ] **Step 5: Choose the demo episode** (the one with an intervention and a `won` outcome if any; else the richest conversation), ask the user to approve `sbatch coffee_user_simulation_demo_render.slurm` (≈ 1.5 H200-hours); on completion `device_video render --encode-only` as the script does; verify both mp4s exist and `ffprobe` durations match `ticks × 1.2 s`.

---

### Task 13: Presentation cut and page-player data

**Files:**
- Create: `userloop/present.py`; Test: `tests/test_present.py`

**Interfaces:**
- Consumes: `record.json`, `states.jsonl`, the demo mp4s (or the per-tick jpgs).
- Produces: `timeline(record: dict) -> dict` (`events[{start, end, speaker, text}]` with `start = t × PRESENT_TICK_S`, end = next utterance start or +3 s; `ticks[{tick, start, end}]`; `injections[{err, injected_s, released_s, reason}]`; `subgoals[{id, words, true_at_s}]`; `actions[{cmd, start, end, status}]`); `ass_captions(timeline) -> str` (ASS with styles `ASSISTANT` colour `&H00FFA34F`, `USER` colour `&H004FC9FF`, ≤ 2 rows per page, event lines `[event: skip tamping — injected]` / `[released: accepted]` in grey); `compose(ego_mp4, external_mp4 | None, jpg_dir | None, timeline, out_mp4)` → ffmpeg filtergraph: 1920×790 canvas, LEFT first-person pane 960×640 (letterboxed), RIGHT external, labels, `tick NNN` drawtext (monospace, top-right, from `ticks[]`), bottom band 150 px with the ASS subtitles, end card 4 s (outcome, injected ticks, accept tick, case / persona, "1.5× speed"); speed: footage at 15 fps mapped so one tick (1.2 s of footage) lasts 0.8 s (`setpts=PTS/1.5`), per-tick jpgs shown 0.8 s each; writes `out_mp4` and `out_mp4 + ".timeline.json"`; `player_data(timeline, record) -> dict` for the page (same as timeline + `persona`, `outcome`, `prompts` paths).
- [ ] **Step 1: Failing tests** — `test_timeline_from_a_record_fixture`, `test_ass_has_two_styles_and_event_lines`, `test_compose_builds_a_filtergraph_with_setpts_and_subtitles` (monkeypatch the ffmpeg call; assert `setpts=PTS/1.5`, `ass=`, `drawtext`), `test_compose_from_per_tick_jpgs_uses_0_8_s_per_frame`.
- [ ] **Step 2: FAIL.** · **Step 3: Implement.** · **Step 4: PASS.** · **Step 5: Run `python -m userloop present --episode <chosen>` on the login node (ffmpeg only, pinned cores; a 5-minute 1080p-ish encode is acceptable; if > 3 min print progress); check with `ffprobe`; copy `demo.mp4` + `demo.timeline.json` to `results/coffee_user_simulation/<episode>/`; view three frames with Playwright/PIL; ledger + resultlog.**

---

### Task 14: Figures, README, the experiment website

- [ ] **Step 1: README.md** of the experiment: What / When / Status (completed date), the loop in one paragraph, the three episodes' outcomes table, the fidelity table (from the design), reproduction (the three sbatch lines + `userloop run`), prompts location.
- [ ] **Step 2: Figures** — invoke the `experiment-pipeline-figures` skill on `experiments/coffee_user_simulation` with the chosen episode: overview + one figure per stage (persona & case; user turn; engine: sentence → bake → frames; assistant call; takeover / release; record), each with a real item; outputs under `results/coffee_user_simulation/figures/`.
- [ ] **Step 3: Page** — invoke the `publish-panel` skill for experiment `coffee_user_simulation` (new repository `jxb1st/coffee_user_simulation`, panel card). Page content in the design's order: figures; the demo player (video + transcript / queue / sub-goal panels driven by `demo.timeline.json`; event markers on a tick bar; click-to-seek); the three episodes' compact timelines; the exact prompts (system prompts, a filled user turn, a filled assistant call with its 8 frames); settings + fidelity table + limitations; reproduction. Verify locally with Playwright (`scratchpad` script: the player seeks on click, panels update on `timeupdate`, 420 px no horizontal scroll); screenshots to the user.
- [ ] **Step 4: Publish only on the user's "发布"**: commit + push both repositories, enable Pages, live checks (200, the mp4 plays, the card shows), log to readmelog / resultlog / paperlog (method + observations), update memory.
