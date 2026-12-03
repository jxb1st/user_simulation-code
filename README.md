# user_simulation — code

Code of three experiments that simulate a human user operating something while an assistant watches and may only talk.
Written for one GPU cluster (UW Tillicum, Slurm); the live result pages are public:

| folder | what it holds | results |
|---|---|---|
| `experiments/human_device_simulation/` | the physical engine: a clothed, articulated human (MakeHuman CC0 assets + MPFB in Blender) operating five devices (a RoboCasa microwave, a desktop printer, a Samsung-style microwave, a coffee station, an induction range), action sentences parsed into families with grounded arguments, a scene graph with sub-goals per task, MuJoCo contact tests for the keys, Cycles renders from three cameras | https://jxb1st.github.io/human_device_simulation/ |
| `experiments/coffee_user_simulation/` | the closed loop on the coffee station: a simulated user (Gemini, a persona card, a plan it revises, scheduled mistakes) makes a latte on the engine above while an assistant (Gemini) sees rendered frames every two ticks and can change the outcome only by talking; episodes are recorded scorer-ready | https://jxb1st.github.io/coffee_user_simulation/ |
| `experiments/software_use_simulation/` | the digital counterpart: Blender 4.5's own GUI under Xvfb is the world, the complete window is the observation, 40 primitive actions become scripted UI steps with real menu pop-ups, four donut tasks with sub-goals and a catalogue of novice mistakes, the same loop with the Gemini user and assistant, and a presentation cut with the dialogue as captions | https://jxb1st.github.io/software_use_simulation/ |

Also here: `submit_jobs/` (the Slurm scripts of the three experiments: account, partition and QoS names of this cluster) and
`claude_tasks/<experiment>/plans/` (the design documents the experiment READMEs refer to).

**How the three fit together.** `coffee_user_simulation` imports `device_video` from `human_device_simulation`;
`software_use_simulation` imports the sentence parser, the program loader and the sub-goal evaluator from `human_device_simulation`
and the loop protocol from `coffee_user_simulation`. Run everything from the repository root with

```bash
export PYTHONPATH=experiments/human_device_simulation:experiments/coffee_user_simulation:experiments/software_use_simulation
```

Each experiment's `README.md` is its entry point: what it does, the folder layout, the commands that were run, the tests.

**Running it elsewhere.** Step by step in `SETUP.md`. The code was written for one cluster. Paths under `/gpfs/...` (Blender binary, conda environments, fonts,
scratch storage, the dataset copy) sit in `config/*.yaml`, `setup/*.sh` and `submit_jobs/*.slurm`; `grep -rn /gpfs/` lists every one.
Needed: Python 3.11 with `experiments/human_device_simulation/requirements.txt` (MuJoCo 3.5, numpy, scipy, pyyaml, pillow, pytest) plus
`google-genai` for the Gemini agents (the key is read from `GOOGLE_API_KEY` or `~/.config/gemini/api_key`, never stored in the code);
for the software-use simulator a Python 3.12 environment with pyyaml, numpy, pillow and an Xvfb; Blender 4.5 LTS (with the MPFB
extension for the human); FFmpeg. Some tests read this cluster's outputs and will not pass elsewhere.

**Not here.** Renders, baked scenes, videos, episode records, frames, the coaching dataset. Those live on the cluster and, in a
processed form, on the three result pages.

**Licenses.** The code is MIT (`LICENSE`). Assets: MakeHuman packs CC0; RoboCasa microwave CC BY 4.0 (NVIDIA PhysicalAI kitchen MJCF);
the four Blender start files are the first snapshots of coaching sessions of the DigitalCoach dataset, CC BY 4.0
(`experiments/software_use_simulation/assets/PROVENANCE.md`).
