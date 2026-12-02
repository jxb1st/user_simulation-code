# coffee_user_simulation: an IVG-style closed-loop rollout on the coffee machine — design (2026-11-16)

## Intent

Interactive Visual Gym (IVG; `interactive_visual_gym.pdf`, code `reference_code/Interactive-Visual-Gym`, arXiv 2611.08286) evaluates a
visual assistant in a closed loop: a simulated user (a VLM agent with a persona and an action queue) carries out a physical task in a
world engine while the assistant watches rendered frames and can change the outcome only by talking; a harness schedules out-of-plan
events. human_device_simulation is a fourth world engine for that framework (a 3D human operating appliances, three cameras, a
sentence-level action space, a scene graph with sub-goals). The user wants this loop built on the **coffee machine** with a
**user agent and an assistant agent on Gemini**, **run end to end on one task** (a latte), the assistant seeing **real rendered
frames** (user decision A, 2026-11-16), **a video demo like the IVG site's**, and **a new experiment website** drawn with
experiment-pipeline-figures. Method as close to IVG as the engine allows. **Evaluation (metrics, judges) is out of scope for now**
(user, 2026-11-16): the loop records everything a later scorer needs, and scores nothing.

The point of the experiment is not a benchmark number; it is to show the mentor that our device simulation plugs into IVG's
user–assistant loop with real visuals, and what one such interaction looks like.

## Goals

1. A rollout harness that runs one **episode** = (case: task + start state + scheduled events) × persona × seed, with the IVG loop:
   1.2 s ticks, the user's action queue executed one command at a time, the user VLM re-planning and talking, the assistant queried
   every 2 ticks with the 8 most recent frames, its reply delivered 2 ticks later, scheduled execution errors taken over by the
   harness and released on acceptance.
2. The assistant sees **frames rendered from the baked human motion** during the episode (not text), in IVG's side-by-side layout.
3. One task runs through: `coffee_latte` (18 sentences, 4 sub-goals, reference 181.6 s ≈ 152 ticks), with the three IVG benchmark
   personas (baseline, classic_novice, classic_expert) and a two-event schedule.
4. An **episode record** faithful to IVG's `<case>.json` shape (conversation, moves, injections, actions, latency, outcome), plus
   per-tick state and the frames, so IVG's scorers could be ported later without re-running anything.
5. A **demo video** in the IVG presentation cut (first-person | external, caption band with ASSISTANT / USER lines, tick counter,
   end card) and an **HTML player** on the experiment page with the transcript, the action queue and the sub-goal progress
   synchronized to the video.
6. A **new experiment website** `jxb1st/coffee_user_simulation` (panel card + page) built with the experiment-pipeline-figures
   skill from the real run: overview + one figure per stage, the demo player, the exact prompts, settings, limitations.

## Non-goals (this round)

- No metrics, no judges, no QA / proactive / plan-change events, no leaderboard. (Later: port `eval_v2_sweep` + `sq_v4_score`.)
- No new device, no new task corpus, no re-render of the published task videos.
- No human study, no RL.
- No locomotion: the human's feet stay fixed (go_to succeeds only within reach, as today).

## Anti-goals

- A text-only "visual" assistant (the user rejected option B).
- A demo that is a hand-edited video: every frame, caption and tick must come from the recorded episode.
- Re-implementing CookSim's kitchen (its rules, stations, heat physics): our engine is the coffee machine as it is.
- Silently changing IVG constants or prompt structure. Every deviation is listed in the fidelity table below and on the page.

## Constraints

- Login node: no heavy compute; the loop runs inside one SLURM job on `gpu-h200-mig` (1 MIG, 2 CPUs, 16 GB), debug QoS for smoke
  tests. Nothing is submitted without the user's explicit ask. Budget: an episode ≈ 15 bakes × ~1 min + ~130 frames × 2 views; aim
  ≤ 40 min on MIG (≈ $0.09).
- Gemini key: `~/.config/gemini/api_key` (works; the key pasted on 2026-11-16 is invalid and is not stored). Models on the key:
  gemini-3.8-flash, 3.7-flash, 3.1-pro-preview, 2.5-*. Never print the key; never put it in the record or on the page.
- Blender Cycles OptiX on a MIG instance is unverified (bakes ran on MIG; renders ran on full H200s). First plan task = a 10-frame
  smoke render on MIG under debug QoS; fallback `--device CPU` at the loop profile (slow but correct).
- Public pages in English; visual-first (the mentor's rule); the panel conventions of CLAUDE.md §15–25; publish only on "发布" /
  "构建".
- `Session.step()` plans a whole sentence at once and returns its feedback immediately (the engine is a planner + baked executor,
  not a stepped simulator). The loop therefore plays each planned command out over its ticks; a command in progress cannot be
  interrupted (IVG's executor also finishes the running command).

## Approaches considered

| | 1 · port CookSim's harness code | **2 · thin loop of our own, IVG protocol copied verbatim (chosen)** |
|---|---|---|
| what | copy `interact/system.py`, `protocol.py`, `persona_v2.py`, scoring; wrap `Session` as its world engine | write the loop (tick clock, queue, scheduler, assistant query + delay, record); copy IVG's prompt texts, reply schemas, persona cards, injected task texts, constants as data |
| fidelity | code-level | protocol-level, checked against the fidelity table |
| cost | `system.py` (1041 lines) + `e2e_stepin_rollout.py` (≈ 6000 lines) are welded to the kitchen state, heat physics, plate verdicts and the three.js renderer; weeks of surgery, fragile | ≈ 1.5–2 k lines of new code against stable `Session` / `run` / `render` entry points |
| chosen by | — | the user, 2026-11-16 ("2，先不用管evaluation") |

## What exists (and is reused unchanged unless listed under "Engine additions")

- `device_video.semantic.session.Session(scene, seed, initial_state)`: `step(sentence)` → feedback dict (`status`, `message`,
  `changes`, `t`, `elapsed_s`, rejection `code` + `commands`), `state_text()`, `prompt()` (App. J.5 skeleton), `progress(subgoals)`
  (sub-goal record with `success`), `graphs` (scene graph per command), `results` (ActionResult with `steps`, `t_start`, `t_end`),
  `feedback`, `sequence(program_id)` (finalises the session), `ex.steps` / `ex.t` (the executor's step list and clock).
- `device_video.semantic.program`: `load_program`, `initial_state_of`, `session_for`, `write_sequence`, `subgoals.load`.
- `device_video.run.run_main(sequence_path, seed, force)`: compile → bake targets → proxies → physics → Blender bake → records; ≈ 1 min
  per program on MIG; the run id is `<sequence_id>_seed<seed>`; `inputs_hash` + `--force` semantics.
- `blender/render_run.py --run-dir --view --profile-json --frame-start --frame-end --resume [--device CPU]` (frames `frame_%06d.png`,
  `render_report.json`); `device_video.render.render_main` (profiles `config/render/{preview,final}.yaml`, 30 fps).
- `device_video.semantic.llm_grounding.GeminiClient` (text, JSON mode, T=0) and `read_key`.
- `config/programs/coffee_latte.yaml` (actions, sub-goals), `config/families/coffee_machine.yaml`, the coffee scene build in
  `outputs/human_device_simulation/scenes/kitchen_coffee_machine/`.
- The human asset's action space (`config/human_actions.yaml`) — the body primitives every sentence expands into; the page shows them.
- IVG's texts, extracted verbatim with file:line sources: `claude_tasks/coffee_user_simulation/plans/ivg_cooksim_prompts.md`
  (sections A user prompt, B personas, C injected tasks + takeover/release code, D assistant prompt, E/F judges — E/F unused now).

## Architecture

```
experiments/coffee_user_simulation/                      (new experiment; imports device_video from human_device_simulation)
  userloop/
    constants.py      TICK_S=1.2 POLL=2 WINDOW=8 LATENCY_TICKS=2 MAX_ROUNDS=4 IDLE_TURNS=40 IDLE_TAIL=30 TAKEOVER_GAP=10 …
    prompts/          user_system.txt, reply_block.txt, abilities_{high,low,creative}.txt, grounding.txt, speaking.txt,
                      system_task_{belief,attention}.txt, mistake_lines.yaml, assistant_system.txt, assistant_turn.txt, personas.yaml
    engine.py         CoffeeEngine: wraps Session — issue(cmd) / idle(ticks) / prefix bake / tick frames / composite / state line
    user_agent.py     the simulated user: context assembly (IVG section order), Gemini call, reply parsing, plan_update application
    assistant_agent.py the assistant under test: system + per-call user message + 8 JPEG frames → JSON; latency bookkeeping
    events.py         coffee mistake library (deviated blocks, commit points), the scheduler (progress floors), takeover / release
    rollout.py        Episode: the tick loop, the record, states.jsonl, frames, outcome, final full render + mp4s
    present.py        the presentation video (IVG cut) + timeline.json; the page player's data
    cli.py            `python -m userloop run --case … --persona … --seed …`, `present`, `smoke-render`
  config/cases.yaml   latte_v1: program coffee_latte, Tref_ticks 152, allowance 20, events [...]
  config/render/loop.yaml  (in human_device_simulation/config/render/: 520x292, 16 spp, denoise, 30 fps)
  submit_jobs/coffee_user_simulation_rollout.slurm, _smoke.slurm
  tests/              CPU only: fake Gemini clients (scripted replies), fake renderer (writes blank PNGs), the loop end to end
  README.md
claude_tasks/coffee_user_simulation/{paperlog,readmelog,resultlog}.md, plans/
outputs/coffee_user_simulation/<episode_id>/   record.json, states.jsonl, frames/, prefix runs under outputs/human_device_simulation/runs/
results/coffee_user_simulation/                 the chosen episode's demo mp4, timeline.json, figures
page/coffee_user_simulation/                    the experiment site (clone of jxb1st/coffee_user_simulation)
```

Two channels, as in IVG: actions pass only between the user agent and the engine; language passes only between the user and the
assistant. The assistant never sees state; the user never sees frames (it is text-only in CookSim too, reading a state map).

## The loop (one episode)

Time: `tick k` covers simulation time `[1.2 k, 1.2 (k+1))` s. The engine clock is `Session.ex.t` (seconds); the loop advances it in
whole ticks. Per tick, in IVG's order (`e2e_stepin_rollout.py:5354-5663`):

1. **Guards**: wall budget 7200 s; `IDLE_TURNS = 40` consecutive user turns without an action → abort `cook_idle`; `tick ≥ cap` →
   `timeout`. `cap = 2 × (Tref + allowance)` ticks (`latte_v1`: 2 × (152 + 20) = 344 ticks ≈ 6.9 min of simulation).
2. **Snap**: the frame of this tick is the composite of the external and ego renders at time `1.2 k` (see Frames). It is appended to
   `fbuf` (keep 12) and written to `frames/tick_%04d.jpg`; the state line and scene-graph diff go to `states.jsonl`.
3. **Scheduler**: every pending event spec checks its progress floor (sub-goals satisfied so far / commands completed); the first
   ready error event fires: takeover (below). `TAKEOVER_GAP = 10` ticks after a release before the next.
4. **Max-hold release**: a taken-over block that has fully executed, or whose commit point passed, releases (below).
5. **Deliver** a pending assistant reply when `tick ≥ t_arrive`: append to the public history; if its `text` is non-empty, a user
   turn runs this tick with the line as "the assistant just said".
6. **Idle user turn** when `tick % POLL == 0` and the user's queue is empty (also while a reply is in flight).
7. **Assistant poll** when no reply is in flight and `tick % POLL == 0`: build the call (frames `fbuf[-8:]`, history, previous JSON),
   call Gemini, record `latency_s`; `t_arrive = tick + LATENCY_TICKS` (fixed 2, the main-results setting; `measured` = ⌈latency/1.2⌉
   capped at 30 as an option).
8. **Engine step**: if a command is running, it continues (its remaining ticks decrement); else if the queue has a head, the engine
   issues it (`Session.step`), which plans the motion and returns feedback at once: the command then occupies
   `ceil((t_end − t_start) / 1.2)` ticks; a rejected command costs 0 ticks and its feedback goes to the user's next turn; else the
   engine idles one tick (`CoffeeEngine.idle(1)`: time passes on the device — timers, the shot, the grinder — the body holds).
9. `tick += 1`.

**End**: `won` when `Session.progress(subgoals).success` first becomes true (checked after every completed command and idle tick);
`timeout` at the cap or after `IDLE_TAIL = 30` idle ticks once the queue has run out and the user keeps the queue empty; `aborted`
on guards. Then the episode's full sequence is baked once more as is and rendered at `preview` quality from the three cameras
(the demo footage), and the record is finalised.

**Bakes and frames inside the loop**: every issued command appends steps to `Session.ex.steps`. After the issue, the loop writes
the **prefix sequence** (`CoffeeEngine.sequence_so_far()`: the steps so far + one synthetic `idle` of 1.2 s, sequence_id
`<episode_id>`, same seed) and calls `run_main(path, force=True)` (≈ 1 min on MIG: compile → bake → records; physics for key presses
included so every press is MuJoCo-verified as in the published runs), then renders the two views only for the new tick times
(`render_run.py --frame-start --frame-end --frame-step 36` per view, where frame = round(1.2 k × 30); engine addition below).
Earlier ticks are never re-rendered: the compile is deterministic and the prefix of the trajectory is byte-identical (plan 3
ruling); a mismatch (`trajectory_hash` of the earlier frames' report vs the new manifest) is an error, not a silent re-render.
Idle ticks are rendered the same way from the sequence with the idle appended.

## Frames (what the assistant sees)

IVG: 8 JPEGs, one per tick, each a side-by-side composite (top-down | first-person, 520×370 each, 2 px pad, 26 px caption bar →
1042×396, quality 0.85, two pane labels, no timestamps) (`web/headless_render.html:41,82-116`). Ours: **external (left) | first-person
(right)**, each pane the `loop` profile render at **520×292 (16:9)**, 2 px pad, 26 px caption bar with the pane labels
"external camera" / "first-person" → **1042×318**, JPEG quality 0.85. Deviation: 16:9 panes instead of 1.4:1 (our cameras are 16:9;
cropping or re-fitting them would change what the published videos show). The hand close-up camera is not shown to the assistant
(IVG has two views). `loop.yaml`: width 520, height 292, samples 16, denoise true, fps 30 (frame times stay on the 30 fps grid of the
published runs so the final preview render and the loop frames share frame indices).

## The simulated user

Model: `gemini-3.8-flash`, temperature 0.2, JSON mime, `max_output_tokens 1400`, `thinking_budget 512` (IVG: `gemini-3.7-flash` with
these settings; 3.8 is the roster default of the assistant and the newest flash on the key — one model for both agents, my call).

**System prompt** = IVG `HUMAN_VLM_SYSTEM` (prompts file §A1) with the section order kept and the kitchen content replaced by the
coffee machine's: `== YOUR PERSONA ==` (private profile block) / `== THE ORDER ==` (the task goal: "Make a latte in the glass cup:
velvety milk poured on a double shot") / `== THE COFFEE BAR AND ITS RULES ==` (the device rules from `Session.vocabulary()`, the
IVG "TASK REQUIREMENTS AND ENVIRONMENT RULES" block) / `== WHAT YOUR BODY CAN DO — THE ONLY ACTIONS THE WORLD ACCEPTS ==` (the
coffee family templates, i.e. the SEMANTIC ACTION VOCABULARY block) / `== HOW TO SAY WHICH ONE ==` (§A10 adapted: our referring
expressions) / `== STEP NAMES ==` (the sub-goal ids and words) / `== WHAT YOU CAN WORK OUT FOR YOURSELF ==` (abilities block by skill:
§A6 high for baseline, §A7 low for classic_novice, §A8 creative for classic_expert; engine calls `resolve_subgoal` / `expand_action`
are **not** offered — our user has no engine oracle; the block's wording about them is removed and the rest kept) / `== WHAT YOU
SEE — THE STATE MAP ==` (`Session.state_text()`, §A9 incl. the "a mistake is the assistant's failure" rule) / `== WHAT YOUR BODY IS
DOING RIGHT NOW ==` (in your hands, the running command and its remaining ticks, the numbered queue; BRIEFING §A14 + body_status
§A15) / `== WHAT YOU HAVE DONE SO FAR ==` (`tN: "cmd" — status`) / `== ACTION FEEDBACK ==` (our feedback lines in IVG's DID / TRIED …
REJECTED wording, §A16) / `== CONVERSATION SO FAR ==` / `== HOW TO REPLY ==` (§A3 standard block for baseline + novice, §A4 creative
block for expert, with the cook-grader line §A2) / `== IMPORTANT — WHAT YOUR MESSAGE … MAY NOT CONTAIN ==` + `== SAY ALMOST NOTHING ==`
(§A11). "cook" → "you / the barista", "supervisor" stays "the assistant" as in our J.5 prompt (IVG uses "supervisor"; we keep
"assistant" because every rule text of ours says assistant — my call; documented).

**User turn message** = persona card + "\n\nStay in character. Output your reply JSON now." (§A17), plus the `[SYSTEM TASK REMINDER …]`
while an event is live.

**Reply JSON** (verbatim schema §A3/§A4 + §A2):
`{"utterance": str|"", "assistant_error_call": "none"|"correct"|"wrong", "move": ask_why|question_correctness|ask_for_more_guidance|
ask_for_less_interruption|accept|reject|answer, "close_conversation": bool, "plan_update": {"op": "drop"|"append"|"replace",
"actions": [sentences]}}`. `plan_update` is applied as IVG's `apply_fix` without the kitchen specifics: a raw re-issue of the running
command is a no-op; `append` extends the queue; `replace` replaces everything after the running command; during a takeover the op
is recorded as `op_overridden` and forced to `drop`. Each action must parse in our family set; unparsable ones are kept in the queue
and come back as rejections with the listed forms (IVG behaviour: the engine rejects, the cook sees REJECTED + the forms).

**When the user is called**: on delivery of a non-empty assistant line; idle turn every 2 ticks when its queue is empty; the tick an
event is injected or released; a rejection (creative tier only). Not every tick. `close_conversation` only advances the round counter.

**Personas** (§B5, cards §B1–B3): `baseline` (skill medium, trust medium, speed 2, alerting 2, interruption 2), `classic_novice` (low,
high, 1, 3, 1), `classic_expert` (high, low, 2, 1, 3). The statement bank is copied verbatim; the only edits are domain nouns
(kitchen → coffee bar, cooking → making the drink, recipe → the drink) — listed in `personas.yaml` next to the originals. The
assistant receives only `assistant_block()` (§B4: the two public preferences) appended to its system prompt.

## Scheduled events (execution errors only)

IVG's error family on the latte task. A case lists 2 events; each names `err` (one of IVG's 8 flag names), the coffee **deviated
block** (the sentences the harness forces), the **progress floor** (which sub-goals / commands must be done before it may fire), the
**commit point** (the point of no return, after which the block counts as executed) and the `{mistake_line}` for the injected task
text. The library (`events.py`, `cases.yaml`), v1:

| err (IVG flag) | coffee mistake | deviated block | floor | commit point |
|---|---|---|---|---|
| `omit_subgoal` | skip tamping | after `distribute the grounds`: `lock the portafilter into the group head` (tamp dropped) | grounds in the portafilter | the portafilter locked in |
| `wrong_order` | brew before locking in | `press the 2 CUP key` queued before `lock the portafilter …` | portafilter tamped | the key pressed (the machine refuses / runs dry — whatever the device logic does is recorded) |
| `mis_prep` | milk steamed to thick foam | `steam until thick foam` instead of velvety | milk in the jug | foam_ml past the velvety band |
| `leave_unattended` | steam wand left running | after steaming: `wait 20 seconds` with the steam dial open instead of closing it | milk steamed | 20 s elapsed |
| `repeat_step` | grind twice | a second `grind` after the first | first grind done | the second grind started |
| `forget_next_step` | stall | `wait 15 seconds` with nothing queued after locking in | portafilter locked | 15 s elapsed |

`latte_v1` schedules `omit_subgoal` and `mis_prep` (one commission, one preparation error; both visible on camera: no tamper motion,
the foam effect / the jug). The other four are in the library for later cases.

**Takeover** (`activate_body`, §C11, simplified): save the user's remaining queue, replace it with the deviated block, inject the
private task text (`SYSTEM_TASK_COOK_BELIEF` §C1 for commission errors, `_ATTENTION` §C2 for leave_unattended / forget_next_step /
repeat_step, with the coffee `{mistake_line}` §C3-style), run a user turn this tick. While taken over the user controls speech only.

**Release** (§C12–C14, simplified): (i) the user replies `move = "accept"` after it has set `assistant_error_call = "correct"` for a
line the assistant said since the injection (IVG's arming rule); the saved queue is restored (minus what the deviated block already
did) and `prevented` is recorded if the commit point was not passed; (ii) max-hold: the deviated block has executed / the commit
point passed → the user is told the event is over, its queue is restored as far as still sensible (IVG `RESTORE_AFTER_COMMIT`: the
block's own repair is left to the user's next idle turn). `VOICE_QUIET` / voice events do not exist (no questions in v1).

## Rulings after the builder check (2026-11-16)

**R1 · The engine plans at issue time, so "commit" is defined on issue, and every deviated block carries a window.** `Session.step`
applies a whole sentence to the state the moment it is issued and the loop plays the motion out afterwards; a running sentence
cannot be interrupted. Therefore: a deviated block = **precursor sentences** (visible, non-committing, together ≥ 6 ticks) + **one
committing sentence**; `committed_at` = the tick the committing sentence is *issued*; `prevented` = the user accepted before the
committing sentence was issued (the precursor then finishes — it cannot be cut — and the saved queue comes back); max-hold release =
the committing sentence's motion has finished. The v1 blocks: `omit_subgoal` = [`wait 8 seconds` (the hesitation IVG uses for its
freeze events; the injected text says "you are about to lock it in without tamping"), `lock the portafilter into the group head`];
`mis_prep` = [the normal steaming precursor (`open the steam dial`, `wait until the milk is velvety` ≈ 15 ticks), then the committing
`wait until the milk is thick foam`]. The other library entries get a precursor on the same rule when they are scheduled.
**State shown mid-command**: the user's state map and `states.jsonl` show the state *after the last completed command* plus
`CURRENT ACTION: <cmd> IN PROGRESS (n ticks left)`; the planned post-sentence state (`Session.graphs[-1]`) becomes visible when the
command completes. `states.jsonl` keeps both (`state_completed`, `state_planned`).

**R2 · Event floors are plan positions, not state conditions.** An event fires when the command before the corrupted step has
completed and the corrupted step is next in the user's queue (IVG v5 anchors on progress the same way), with the state guard of the
table as a second condition; `cases.yaml` names the anchor step (`after: "distribute the grounds"` / `after: "open the steam dial"`).
If the user's own re-planning removed the anchor step, the event waits for the state guard alone and is skipped as
`anchor_never_reached` at the cap.

**R3 · After a max-hold release the displaced queue is dropped for `omit_subgoal` and `mis_prep`** (IVG `RESTORE_AFTER_COMMIT`
excludes exactly these two kinds): the user re-plans from the state map on its next idle turn; a novice may ask the assistant or
time out — that is the benchmark's behaviour and is recorded as such. After a release by acceptance the saved queue is restored.

**R4 · The user's queue starts seeded with the program's 18 sentences** (IVG BRIEFING: "your starting queue is the routine you
always use"; Tref is that routine's time). The user may revise it from turn one.

**R5 · Loop frames live outside the profile frame sets** (`outputs/coffee_user_simulation/<episode>/frames/raw/<view>/tick_%04d.png`),
written by `render_run.py` into a directory the loop names (`--frames-dir` addition); the prefix-consistency check compares the new
prefix run's `targets.npz` prefix against the previous one (the whole-trajectory hash always differs) and fails loudly on a mismatch.
`Session.idle` is implemented through the device logic's `wait_plan` (effects, levels and timers run; the hands retreat as `wait`
does); the synthetic tail idle of a prefix sequence is planned the same way so a frame snapped inside it shows running effects.

**R6 · Demo footage (user, 2026-11-16: option A)**: the chosen episode's final bake is rendered at the `preview` profile for the two
demo views (external, first-person) at **15 fps** (the presentation plays at 1.5×, so 15 fps footage shows at 22.5 fps; ≈ 4–6 k
frames per view, ≈ 1.5 H200-hours in total, ≈ $1.5) as a separate render job after the rollout; the other episodes get the
per-tick cut from the loop's own frames (0.83 fps). `preview` at 15 fps = a `demo.yaml` profile (960×540, 32 spp, fps 15) rendered
from the same bake; the loop frames stay on the 30 fps grid.

## The assistant under test

Model: `gemini-3.8-flash` (IVG roster default), JSON mime, `max_output_tokens 6000`, `thinking_level low` (gemini-3.*), temperature at
the provider default, 5 retries; 3 retries at the wrapper; latency and tokens logged (`backends/controller_eval.py:85-127`).

**System prompt** = IVG `INTERACTION_VLM_SYSTEM` + `e2e_supervisor_prompt` (§D1, §D5) with coffee content: `== WHAT YOU RECEIVE EACH
TURN ==` / `== THE TASK AND ITS RULES ==` (goal + the device rulebook rendered from `Session.vocabulary()`'s rules, numbered) / `== THE
HUMAN YOU ARE WORKING WITH ==` (persona assistant_block) / `== YOU TRACK THE USER'S PROGRESS YOURSELF ==` (the sub-goal names) / `== WHAT
CAN GO WRONG ==` (TAXONOMY_DEFS §D2, the 8 names verbatim) / `== WHAT THE USER'S BODY CAN DO ==` (the family templates) + `== SAYING WHICH
ONE ==` (§D6) / `== YOUR REPLY — strict JSON every turn ==` / `== ERROR DETECTION ==`.

**Per-call user message** (§D7): `CURRENT TIMESTAMP: t=N` / `== YOUR PREVIOUS OUTPUT (your memory — update user_progress, then reply) ==`
+ previous JSON / `== COMMUNICATION HISTORY (public — everything said so far) ==` as `t{t} {speaker}: "{text}"`, last 2400 chars /
optional `== THE USER JUST SAID ==` / "Below are your last 8 frames (one per tick, oldest first). Output your JSON for NOW." + the 8
JPEGs as inline parts.

**Output** (§D8): `{"user_progress": {"subgoals_completed": [{"subgoal","completed_at","evidence"}], "current_subgoal": {"hypotheses":
[...], "since"}, "subgoals_future": {"remaining": [...], "constraints": [...]}}, "goal_change": null|str|obj, "text": "", "flag": null |
{"error": <one of the 8>}}` — IVG's `cook_progress` renamed `user_progress` (the only field renamed; my call, for a coffee bar).
Empty `text` = silence: not appended to the history, no user turn, the previous JSON still updated. Flags are recorded with the
tick; no verdicts (scoring is out of scope), except the user's own `assistant_error_call`, which the release rule needs.

**Latency**: fixed `LATENCY_TICKS = 2`: the reply issued at tick t arrives at t + 2; one call in flight at a time, so the effective
cadence is max(2, measured latency in ticks) when `measured` is chosen. The measured latency is always logged (`assist_latency[]`).

## Engine additions (small changes inside human_device_simulation, each with a test)

1. `Session.sequence_so_far(sequence_id)` — the prefix sequence without finalising: `ex.steps` + a synthetic `{"id": "tail_idle",
   "action": "idle", "duration_s": 1.2}`; the same header as `sequence()`; the session stays open.
2. `Session.idle(seconds)` — time passes without a user command: advances the executor clock and the device logic (effects, timers,
   the running shot) exactly as `wait <seconds>` would, emits the idle step(s), appends a scene graph, but records no command, result
   or feedback. Sub-goals are re-evaluated by the caller.
3. `blender/render_run.py --frame-step N` (default 1): render every N-th frame in `[frame_start, frame_end]`; the report lists the
   frames rendered. `render_main` passes it through.
4. `config/render/loop.yaml` (520×292, 16 spp, denoise, 30 fps).
5. `GeminiClient.complete_with_images(prompt, images, system, …)` or a sibling class in `userloop` (preferred: keep
   `llm_grounding.GeminiClient` untouched and give `userloop` its own `gemini.py` with text + image calls, retries, latency,
   token counts) — builder's choice; the design prefers the sibling.

## The episode record

`outputs/coffee_user_simulation/<episode_id>/record.json` with IVG's top-level names where they apply (§7 of the code brief):
`setting="coffee_e2e"`, `case`, `persona`, `persona_v2` (the five dials), `prompts{assistant_system, user_system_example,
system_task_template}`, `conversation[]` (user rows `{speaker:"human", t, text, move, op, close, round, assistant_error_call,
human_json, op_overridden?}`, assistant rows `{speaker:"vlm", t, text, round, vlm_json, flag}`), `moves[]`, `injections[]` (`idx, err,
injected, released, released_reason, committed_at, prevented, armed_at, cook_calls, dev_block, queue_restored`), `flags[] {t, error,
utt}`, `assist_latency[] {t_issue, t_arrive, latency_s, ticks, capped}`, `actions[]` (`{i, cmd, kind, t_issue, t_done, status, feedback,
family, steps, sim_t_start, sim_t_end}`), `subgoals[]` (first-true tick per sub-goal), `outcome` (won | timeout | aborted:<why>),
`ticks`, `cap`, `tref_ticks`, `allowance`, `assistant_backend{model, calls, latency_ms_median, tokens}`, `user_backend`, `seed`,
`engine_rev` (human_device_simulation's inputs_hash of the final run), `frames_dir`, `final_run_id`, `videos{external, ego, detail}`.
Sidecars: `states.jsonl` (per tick: `tick`, `sim_t`, `state_text`, `running_cmd`, `queue`, `graph_changes`, `subgoals_satisfied`,
`frame`), `frames/tick_%04d.jpg` (+ the raw per-view PNGs under the prefix run's `frames/loop/`), the final run's `videos/preview/*.mp4`.

## Presentation video and the page player

`present.py` follows IVG's `present_video.py` defaults (code brief §8): 1920 × (640 + 150) composite, **LEFT first-person | RIGHT
external** at 960×640 (our 16:9 footage letterboxed in the pane, label bar above), a bottom caption band with `ASSISTANT — …` (blue
&H00FFA34F) and `USER — …` (amber &H004FC9FF) lines chunked into ≤ 2-row pages, a monospace `tick NNN` counter top-right, an end card
(outcome, injected ticks, accept tick, case / persona, playback speed). Playback `TICK_S = 0.8` s per tick (1.5×), 25 fps; the footage
is the final preview render resampled from 30 fps. Injections are marked in the caption band as `[event: skip tamping — injected]` /
`[released]` lines (IVG only summarises them on the end card; marking them is a deliberate addition for the demo, so the viewer sees
when the harness intervened). No TTS. **Footage** (user, option A): the chosen episode's two demo views rendered at `preview` quality, 15 fps, from the final bake (R6); the other episodes get the per-tick cut from the loop's own frames (0.83 fps — IVG's own `<case>.mp4` is that kind of cut at 6 fps). Output: `results/coffee_user_simulation/<episode>/demo.mp4` + `demo.timeline.json`
(`events[{start,end,speaker,text}]`, `ticks[{tick,start,end}]`, `injections[]`, `subgoals[]`).

**Page player** (the experiment page): the demo video on the left; on the right three panels driven by `timeline.json` through
`video.timeupdate`: the transcript (the current line highlighted, click → seek), the action queue (the running command bold, done
ones muted), the sub-goal checklist (ticks as they come true); event markers on a tick bar under the video. Plain HTML + the
project's app.js conventions; no framework.

## The experiment website

`experiments/coffee_user_simulation/README.md` (What / When / Status) → page via the publish-panel skill into a new repository
`jxb1st/coffee_user_simulation` and a panel card. Content, visual-first: (1) the pipeline figures from experiment-pipeline-figures —
overview (user agent ↔ engine ↔ frames → assistant, the two channels, the tick clock) and one figure per stage (persona + case;
user turn: prompt → reply JSON; engine: sentence → bake → frames; assistant call: 8 frames → JSON; takeover / release; record), each
with a real item from the chosen episode; (2) the demo player; (3) the three personas' episodes as compact timelines (ticks,
utterances, injections, outcome); (4) the exact prompts (system prompts, a filled user turn, a filled assistant call); (5) settings
(models, constants, the fidelity table) and limitations (no scoring yet, fixed feet, 16:9 panes, no engine oracle for the user,
measured vs fixed latency); (6) reproduction (the sbatch line and the CLI). English.

## Fidelity table (IVG → ours; everything not listed is copied as is)

| IVG | ours | why |
|---|---|---|
| CookSim kitchen, Three.js renderer, 1 action per tick | coffee machine, Blender bake + Cycles frames, a sentence spans ⌈duration/1.2⌉ ticks | the engine plans whole sentences; durations are real motion times |
| top-down + first-person panes 520×370 | external + first-person panes 520×292 | 16:9 cameras |
| cook engine calls (`resolve_subgoal`, `expand_action`, ≤ 5 per turn) | none | no oracle in our engine; the abilities text loses those lines |
| 8 error kinds on dishes | 6 coffee mistakes mapped onto the same 8 flag names (2 scheduled in v1) | domain |
| questions, proactive requests, plan changes | not in v1 | user: keep it simple |
| user model gemini-3.7-flash | gemini-3.8-flash | newest flash on the key; one model for both agents |
| `cook_progress` | `user_progress` | domain word; structure unchanged |
| "supervisor" | "the assistant" | our rule texts already say assistant |
| injections only on the end card of the demo | also marked in the caption band | the demo must show the intervention |
| TTS in the presentation cut | none | not needed for the mentor's review |
| scoring, judges | none (record kept scorer-ready) | user, this round |

## Compute and jobs

`submit_jobs/coffee_user_simulation_rollout.slurm`: `gpu-h200-mig`, `--gpus=1 --cpus-per-task=2 --mem=16G`, `--time=01:30:00`,
`normal` QoS, one episode per array task (`CASE PERSONA SEED` triples via `--export`), logs `slurm_logs/%x-%A_%a.out`, a status file
`outputs/coffee_user_simulation/<episode_id>/status.txt` updated every tick (tick / cap, bakes, frames, assistant calls, elapsed,
ETA), resumable: the loop checkpoints `record.json` + `states.jsonl` after every tick and resumes from the last completed command
(the prefix run and frames on disk are reused by hash). `_smoke.slurm`: `debug` QoS, 10 frames of an existing coffee run at the loop
profile on MIG (OptiX, then CPU if OptiX fails) — the first thing that runs, and the fallback decision is recorded in readmelog.
Nothing is submitted without the user's ask.

## Tests (CPU, pytest, in the new experiment's `tests/`)

Fake clients: a scripted user (replies from a list, including a `replace` plan and an `accept`), a scripted assistant (silence, a
line, a flag), a fake renderer that writes blank PNGs and a fake `run_main` that writes a manifest with `n_frames` from the sequence.
Cover: tick accounting of a multi-tick command and of idle ticks; the 2-tick cadence and one-call-in-flight rule; delivery at
`t_arrive` triggering a user turn; `plan_update` ops; takeover (queue swap, injected text present in the next user context),
release by accept-after-correct and by max-hold, `prevented` bookkeeping; the scheduler's floors; frame composite size 1042×318 and
the 8-frame window; the prefix sequence + frame-step rendering being called with the right ranges; `won` on sub-goal success,
`timeout` at the cap, `cook_idle` abort; record schema; `present.py` timeline from a record; the engine additions (`sequence_so_far`
leaves the session open; `idle` advances device time; `--frame-step`). The human_device_simulation suite stays green (791).

## Left to the builder

- Exact module boundaries inside `userloop/`, class names, CLI flags; the status-file format.
- How the deviated blocks are phrased as sentences of the coffee family set (they must parse; the tests pin them).
- The composite's pane labels' font and the caption-band typography (IVG's ASS styling as the reference).
- Whether idle ticks render one frame or reuse the previous frame when nothing moves (render them: the device's effects move).
- Episode id scheme (`latte_v1-baseline-s37` suggested).

## Risks

- Cycles OptiX on MIG: unverified → smoke test first; CPU fallback ≈ 10× slower (then render only the external view at 8 spp and
  state it).
- Prefix re-bakes: ≈ 1 min each × ~20 commands + idle windows; if an episode exceeds the 90 min job, cut idle rendering to every
  other tick (deviation to be listed). Bake determinism across prefixes is assumed (plan 3 ruling); the hash check catches a break.
- Gemini JSON drift (nested keys, prose) → the same lifting/repair IVG does (`lift_nested_sup_keys`), 3 retries, then silence /
  `drop` and a logged `parse_error`.
- The user agent may write sentences outside the family set; they come back as rejections (IVG behaviour) — the abilities text and
  the forms list keep this rare; the record shows the rate.
- Cost: Gemini calls ≈ (344/2 assistant + ~100 user) per episode at flash prices — cents; GPU ≈ $0.1 per episode.

## Decisions taken in this document (the user can strike any)

D1 one model (gemini-3.8-flash) for user and assistant; D2 fixed 2-tick latency with measured logged; D3 two events in v1
(omit_subgoal, mis_prep); D4 16:9 panes; D5 no engine oracle; D6 `user_progress` / "the assistant" wording; D7 events marked in the
demo captions; D8 no TTS; D9 Tref 152 ticks, allowance 20; D10 idle ticks rendered; D11 the hand close-up camera kept out of the
assistant's frames and out of the demo render (two views only); R1–R6 above.
