# SETUP — running the simulators on your own machine

The code was written for one Slurm cluster, but nothing it needs is private: every asset is rebuilt by a script in this repository
from public downloads. Plan half a day the first time; most of it is installing Blender and editing paths.

## 0. What you get after setup

| layer | needs | what it produces |
|---|---|---|
| semantic layer (sentences → steps, device logic, tests) | Python only + a built scene.json | accepted / rejected sentences, scene graphs, prompts |
| compile + bake (steps → 100 Hz hand targets → trajectory) | Python + MuJoCo + Blender (CPU is fine) | `outputs/human_device_simulation/runs/<run>/` (scene.blend, trajectory.npz, events) |
| render | Blender Cycles; a GPU for speed (CPU works for single check frames) | frames and MP4s per camera |
| judges / agents (Gemini) | a Google API key | the coverage step lists, the realism judge, the user-loop agents |

## 1. Prerequisites

- Linux x86-64 (tested on Rocky 9), FFmpeg (`ffmpeg`, `ffprobe`).
- Python 3.11 with `experiments/human_device_simulation/requirements.txt` (MuJoCo 3.5, numpy, scipy, pyyaml, pillow, pytest); add
  `google-genai` and `playwright` only if you use the Gemini parts or the page screenshots.
- Blender **4.5 LTS** (4.5.14 used here) and the **MPFB 2.0.17 extension** (the MakeHuman add-on; the human is built with it).
- The MakeHuman CC0 asset packs (system assets, pants01, shirts01, shoes01) and, for the microwave only, the RoboCasa kitchen fixtures.
- Optional: an NVIDIA GPU with a driver for Cycles OptiX; `config/project.yaml` sets `__EGL_VENDOR_LIBRARY_FILENAMES` for headless GL.
- Optional: a Gemini API key in `~/.config/gemini/api_key` (or `GOOGLE_API_KEY`); the code never prints or stores it.

## 2. Paths to change (all under `experiments/human_device_simulation`)

`grep -rn /gpfs/ .` lists every cluster path. The ones that matter:

| file | keys |
|---|---|
| `config/project.yaml` | `paths.assets_raw`, `paths.assets_processed`, `paths.tools`, `tools.blender`, `tools.ffmpeg`, `tools.ffprobe`, `tools.python`, `assets.human_rig_ik_blend` (and drop `tools.blender_env` if you have no NVIDIA EGL) |
| `config/props.yaml` | `props_blend`, `props_measured` (where the props builder writes) |
| `setup/install_env.sh`, `setup/install_blender.sh`, `setup/download_assets.sh` | `ENV`, `TOOLS`, `RAW` (pick any writable directories) |
| `submit_jobs/*.slurm` | cluster only (account, partition, paths); not needed to run locally |

Keep `paths.outputs` / `paths.results` relative (they are): runs land in `outputs/human_device_simulation/` next to `experiments/`.

## 3. Install

```bash
cd experiments/human_device_simulation
bash setup/install_env.sh            # conda env + requirements.txt (edit ENV first), prints the MuJoCo / numpy versions
bash setup/install_blender.sh        # downloads Blender 4.5.14 into $TOOLS and checks the sha256
bash setup/download_assets.sh        # MakeHuman CC0 packs + RoboCasa fixtures into $RAW
```

MPFB (one manual step): download `add-on-mpfb-v2.0.17.zip` from the MPFB releases, then

```bash
$BLENDER --command extension install-file -r user_default -e add-on-mpfb-v2.0.17.zip
# unzip the four MakeHuman packs into the extension's user data dir:
#   ~/.config/blender/4.5/extensions/.user/user_default/mpfb/data/
```

`python -m device_video doctor` writes a JSON report of what it finds (Blender, MuJoCo, FFmpeg, the paths); fix anything it flags.

## 4. Build the assets (a few minutes, CPU)

```bash
cd experiments/human_device_simulation
export PYTHONPATH=$PWD
PY=<your env>/bin/python; BLENDER=<path>/blender; PROC=<paths.assets_processed>
eval "$($PY -m device_video env)"                     # the GL env of config/project.yaml (NVIDIA only; harmless otherwise)

# the human: clothed MPFB adult with a finger rig, then the IK controls the compiler drives
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/build_human.py -- \
    --out-blend $PROC/human/human_rig.blend --rig-json config/human_rig.json
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/rig_ik.py -- \
    --blend $PROC/human/human_rig.blend --rig-json config/human_rig.json --out-blend $PROC/human/human_rig_ik.blend --controls-json config/human_controls.json

# the props and the coffee machine (the other devices: build_microwave.py, build_printer.py, build_induction_range.py, build_device.py)
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/build_props.py -- \
    --out-blend $PROC/props/props.blend --measured $PROC/props/props.measured.json
$PY -m device_video.coffee_machine textures --out $PROC/coffee_machine/textures
$BLENDER --background --disable-autoexec --python-exit-code 1 --python blender/build_coffee_machine.py -- \
    --textures $PROC/coffee_machine/textures --out-blend $PROC/coffee_machine/coffee_machine.blend \
    --measured $PROC/coffee_machine/coffee_machine.measured.json
$PY -m device_video.coffee_machine yaml --measured $PROC/coffee_machine/coffee_machine.measured.json --out config/devices/coffee_machine.yaml

# the production scene (counter, lights, cameras, the human placed)
$PY -m device_video build --scene coffee_machine
```

`submit_jobs/human_device_simulation_assets.slurm` runs the last five commands on the cluster; the human is built once.

## 5. Run

```bash
cd experiments/human_device_simulation && export PYTHONPATH=$PWD
$PY -m pytest tests -q                                            # ≈ 870 tests; a few read this cluster's outputs and fail elsewhere
$PY -m device_video semantic run --program config/programs/coffee_latte.yaml --force    # session → compile → bake → trajectory (CPU, minutes)
$PY -m device_video semantic run --program <program> --until proxies --force            # stop after the reach / wrist checks (≈ 1 min)
```

One CPU check frame of a baked run (≈ 10 s at the `check` profile), from Python:

```python
from device_video.render import render_frames
render_frames("coffee_latte_seed37", "check", "ego", 300, 300, 1, "/tmp/check", device="CPU")   # views: external, ego, detail, front, top
```

Full renders (`config/render/preview.yaml`: 960×540, 32 samples, every frame; `demo.yaml` for the strided 10–15 fps cut):

```bash
$PY -m device_video render --run coffee_latte_seed37 --profile preview --views ego --local          # GPU in this process
PYTHONPATH=$PWD:../coffee_user_simulation $PY -m userloop.demo_render --run coffee_latte_seed37 --step 3 --views ego --device GPU   # every 3rd frame → 10 fps mp4
```

On the cluster the same goes through `submit_jobs/*_bake.slurm` (MIG, one program per array task) and `*_render.slurm` (one H200 per task,
≈ 2 s a frame); a two-minute program renders in about an hour of GPU time.

## 6. The other experiments

- `coffee_manual_coverage`: `coverage/reenact.py build | run` (needs the coffee scene), `coverage/steps.py` (Gemini on the YouTube videos),
  `page/build_site.py` (the site). The step lists are cached under `outputs/coffee_manual_coverage/steps/` — not in this repository.
- `coffee_sim_realism`: `coverage/programs.py build | run`, `judge/judge.py frames | score | table` (Gemini), `page/build_site.py`.
- `coffee_user_simulation`: the closed loop (Gemini user + assistant on rendered frames); see its README.
- `software_use_simulation`: Blender's own GUI under Xvfb as the world; needs a Python 3.12 env with pyyaml, numpy, pillow, an Xvfb
  and the DigitalCoach start files (CC BY 4.0, see its `assets/PROVENANCE.md`).

## 7. Not in this repository

Renders, baked runs, frames, videos, the Gemini step lists and judge answers, the processed assets, Blender itself and the
MakeHuman packs. The three public result pages hold the processed outputs.
