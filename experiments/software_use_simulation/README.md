# software_use_simulation

**What:** The digital counterpart of `human_device_simulation`: a simulated novice uses real software (first: Blender 4.5 LTS) while an
assistant watches the complete application window. Step 1 builds the action space (constrained sentences → scripted UI programs with
real menu pop-ups), the simulation (Blender's own GUI under a no-root Xvfb, one screenshot per 1.2 s tick, state read from Blender's
data), the four donut tasks of the DigitalCoach dataset with sub-goals, a novice-error catalogue mined from its coached sessions, and the
engine / user-agent / assistant-agent / record interfaces the closed loop of `coffee_user_simulation` expects — exercised by fake agents
only. Step 2 connects the agents. Design: `claude_tasks/software_use_simulation/plans/2026-11-23-software-use-simulation-design.md`.

**When:** started 2026-11-23.

**Status:** step 1 completed 2026-11-23 (simulator, 40-action vocabulary, 4 task programs with sub-goals, 16-entry mistake catalogue, engine /
agent / record interfaces with fakes, one clip per action, four demo runs, page). Step 2 (the Gemini user and assistant on this
engine) built 2026-11-23: `swsim/loop/` — see "The loop" below. Page: https://jxb1st.github.io/software_use_simulation/ (repository `jxb1st/software_use_simulation`).

## Contents

```text
blender/        runs inside the Blender GUI (bpy): server.py (JSON lines on localhost; tick = run the due step, redraw, capture, graph),
                execute.py (UI steps on the live window: anchors, warp, menus, operators, property sets, sculpt), capture.py (Xvfb
                framebuffer → PNG + cursor), state.py (the scene graph; also `blender -b file --python blender/state.py -- --out g.json`),
                ui.py (pure: a parsed sentence + graph + names → UIStep list; object binding; value parsing)
swsim/          outside Blender: paths, constants (tick 1.2 s), actions (families/aliases/procedures bound to the device sim's parser),
                programs, graph (sub-goals with last_true, state_text), client + launch (Xvfb + Blender + socket), engine
                (SoftwareEngine: CoffeeEngine's surface), agents (UserReply / AssistantReply contracts, FakeUser, FakeAssistant),
                fakes (FakeBlender: the protocol over a toy state machine), rollout (Episode → record.json / states.jsonl),
                errors (the mistake catalogue), clips (clip specs, ffmpeg), runner (episodes, clips, demos on a node), cli
config/         families/blender.yaml (40 primitives + 8 aliases) · procedures/blender.yaml (5) · programs/blender_donut_*.yaml (4 tasks)
                errors/blender.yaml (16 mistakes) · ui_anchors.yaml (where the cursor goes) · primitive_clips.yaml (one clip per family)
assets/         the four initial .blend files (dataset first snapshots re-saved in 4.5; PROVENANCE.md) + blank_layout.blend (the server's start file)
figures/        build_figures.py → fig1…fig4 SVG (figlib), figures.json/md
page/           content.yaml + build_site.py (+ wide.css, static/) → ../../page/software_use_simulation/
tests/          pytest, CPU only (fixtures: the four initial graphs; FakeBlender for the loop)
../../submit_jobs/software_use_simulation_{spike,spike2,smoke,clips,demos,episode_debug,episodes,present}.slurm
```

## The loop (step 2)

`swsim/loop/` is the coffee loop's protocol on `SoftwareEngine`: `prompts/` (the same texts with Blender's nouns), `cases.py`
(config/cases.yaml: one case per task with two scheduled mistakes drawn from config/errors/blender.yaml; config/personas.yaml; config/rules.txt
= the rulebook both agents read), `events.py` (Scheduler / Takeover, unchanged), `user_agent.py` / `assistant_agent.py` (the reply contracts
and turn builders), `frames.py` (window PNG → 1280×720 JPEG), `rollout.py` (the tick order: guards · snap · scheduler · max-hold · deliver ·
idle user turn · assistant poll · engine step; record.json / states.jsonl / status.txt / demo.mp4), `fakes.py` (scripted agents for tests and
`--dry-run`), `present.py` (the presentation cut of an episode after the coffee loop's: the window at 1280×720 over a caption band with the
ASSISTANT / USER lines, a tick counter, forced / committed / prevented markers and an end card; 0.8 s per tick). Gemini clients: `userloop.gemini`
of coffee_user_simulation (PYTHONPATH). Runs: `submit_jobs/software_use_simulation_episodes.slurm` (array 0–11 = 4 cases × 3 personas, normal
QoS), `..._episode_debug.slurm` (one episode, debug QoS) and `..._present.slurm` (the cuts → results/software_use_simulation/episodes/<episode>/demo.mp4,
debug QoS; the page takes these, not the raw demo.mp4 of outputs/).

```bash
$PY -m swsim episode --case materials_v1 --persona classic_novice --out /tmp/x --fake --dry-run   # scripted agents, fake server
$PY -m swsim episode --case materials_v1 --persona classic_novice --out /tmp/x --fake             # real Gemini agents, fake server (login node)
sbatch submit_jobs/software_use_simulation_episodes.slurm                                          # the 12 episodes
sbatch submit_jobs/software_use_simulation_present.slurm                                           # their captioned cuts (`$PY -m swsim present`)
```

## Commands

```bash
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=experiments/human_device_simulation:experiments/software_use_simulation
OPENBLAS_NUM_THREADS=2 taskset -c 2-3 $PY -m pytest experiments/software_use_simulation/tests -q -p no:cacheprovider   # 86 tests, login node
$PY -m swsim forms                                                   # the accepted sentence forms
$PY -m swsim run --program blender_donut_materials --out /tmp/x --fake   # the loop on the fake server (login node)
sbatch submit_jobs/software_use_simulation_smoke.slurm               # one program sentence by sentence on the real server (debug MIG)
sbatch submit_jobs/software_use_simulation_clips.slurm               # one clip per family → outputs/software_use_simulation/clips/
sbatch submit_jobs/software_use_simulation_demos.slurm               # the four programs → outputs/software_use_simulation/demos/<program>/
$PY experiments/software_use_simulation/page/build_site.py           # the page (reads outputs/, figures/, config/, page/content.yaml)
```

On a node the server is started by `swsim.launch.Launcher`: Xvfb (`-fbdir`, 1920×1080) then
`blender --factory-startup -noaudio --window-geometry 0 0 1920 1080 assets/blank_layout.blend --python blender/server.py -- --port P --out DIR --fb FB`.

## Environment

- conda env `/gpfs/projects/embodied3d/jianxu/conda/envs/software_use` (python 3.12, pyyaml, numpy, pillow, Xvfb from the conda-forge
  CDT packages `xorg-x11-server-xvfb-cos7-x86_64` + `openssl-libs-cos7-x86_64`).
- Blender 4.5.14 LTS: `/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender` (shared with human_device_simulation).
- The parser, program loader and sub-goal evaluator are imported from `../human_device_simulation` (`PYTHONPATH`).
- Anything that draws runs in a `debug`-QoS job on `gpu-h200-mig` (software OpenGL, CPU-bound).

## Source dataset

DigitalCoach (Chen et al., EMNLP 2026; https://huggingface.co/datasets/berkeley-hci/digital-coach, CC-BY-4.0): tasks 0201–0204
(Blender, 17 sessions). Used for: the task texts, the initial files, the novice-error catalogue, and (step 2) coach references.
