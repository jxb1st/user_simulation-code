# First-person camera that shows the action — design and plan (2026-10-21)

**Brief (mentor, relayed by the user):** the egocentric views are not good; change the egocentric viewpoint so the action
is more visible — the process and the completion of every action must be clearly visible in the ego view. Coffee machine
first.

## What is wrong today (measured on the 17 primitive clips, `scratchpad/ego_now/sheet.png`)

- `cam.ego` is a CHILD_OF the head bone with a fixed −22° pitch (`config/scenes/coffee_machine.yaml` `cameras.ego`).
- The head follows `LOOK_target` with influence 0.6 (`config/human_controls.json`), so the camera turns only 60 % of the
  way to whatever the gaze targets.
- The gaze target is set only by `look_at` steps (a 0.6 s glance at an object's home) and rests 1.5 m ahead at eye
  height (`look_target_world_rest` = the wall). Nothing follows the hand or a lifted prop.
- Result: the first second of every clip shows the wall; during actions the hands sit at the bottom edge or below the
  frame (press, turn, pour, add, wipe); knock / swirl / tap are blank (the portafilter / jug is lifted out of frame);
  distribute shows the hopper from 10 cm.

## Decisions

1. **A first-person gaze stream in the compiler** (`device_video/motion.py`, `ego_look_track`): per control sample the
   point the ego camera looks at, built from the steps' `subject` (the same field the effect close-up camera uses; every
   non-idle step of the 17 clips carries one):
   - a step with a subject → the subject's position; a `prop_home.<pid>` subject, and the carried prop of a `pick_place`
     step, are followed **per sample** (the jug being swirled, the cup being carried); an anchor subject is static at the
     step start;
   - steps starting at the same time (the overlap `look_at` glance and the hand step) → the last one wins;
   - a step without a subject (retreat, idle) → hold the previous point (the completion stays in view);
   - a change blends over `CAM_BLEND_S` (0.5 s, min-jerk), like the close-up camera;
   - before the first subject → `cameras.ego.rest_look_m` from the scene yaml (the machine's front; the clip opens on the
     device and the gaze moves to the first action's target when it starts); a scene without `rest_look_m` (the other
     four devices until their yaml is updated / rebuilt) uses the body's gaze stream `look_pos` there;
   - a sequence with no subject at all → `look_pos` verbatim (the old behaviour, fully followed).
   Saved as `ego_look` in `targets.npz` (optional array, like `cam_pos`).
2. **The ego camera tracks the stream.** `cam.ego` keeps CHILD_OF head (lens at the eyes, `offset_local_m`) and gets a
   TRACK_TO constraint on a new empty `cam.ego.look` (up = world Z), keyed per sample by `bake_targets.py` from
   `ego_look`. The rig's own head / `LOOK_target` are untouched, so the body motion, the trajectory hash and the already
   rendered external / detail frames of the 17 clips stay valid; only the ego view is re-rendered.
   `pitch_deg` is replaced by `rest_look_m` in all five scene yamls (the empty's build-time position; it also fixes the
   rest ego matrix that `grounding.image_uv` uses for "upper-left" style references — now looking at the device centre
   instead of 22° down; fixture scene jsons are unchanged, so the grounding tests are unaffected). A scene built from a
   yaml without `rest_look_m` fails loudly.
3. **Lens.** Chosen from check frames of the new rig at 22 / 28 / 35 mm on four clips (press, pour, swirl, move), via a
   `--lens-mm` override on `blender/render_run.py` / `tools/check_frames.py` (exploration only; the production arrays
   render the lens baked into the scene). **Chosen: 28 mm** (jobs 378520–378522, 36 frames, sheet
   `results/human_device_simulation/figures/ego_lens_sheet.png`): at 22 mm the key / glass / cup stay small in a wide
   counter view, at 35 mm the panel fills the width and gaze changes pan 1.6× faster; 28 mm (65° horizontal) keeps the
   panel and the counter while the hand and its object are ≈ 1.3× the 22 mm size. All three show the action centred:
   the finger on POWER / FILTER SIZE, the jug over the glass, the cup carried to the group head, the jug swirl.
4. **Scope.** The coffee scene and its 17 primitive clips. Out: the 12 coffee task videos (old programs; the user
   excluded them on 2026-10-21), the other devices (their yaml gets `rest_look_m` but the scenes are not rebuilt — the
   empty is keyed only when the scene has it). Not published: the user says when.

## Cost

Re-bake 17 clips on MIG (≈ 12 min wall, ≈ $0.1); check frames ≈ 12 frames on MIG (≈ $0.1); ego render 6,002 frames at
≈ 4.1 s/frame ≈ 6.8 H200-h ≈ $6; ≈ 45 min wall when the queue is free.

## Tasks

1. `ego_look_track(steps, resolve, t, rest, fallback)` in `motion.py` + `Targets.ego_look` (tests:
   `tests/test_camera_track.py`, `tests/test_motion.py`).
2. Compiler wiring: `_ego_subject(step)` → per-sample positions (props per sample, anchors static), `compile()` fills
   `ego_look`; `camera_config.ego.rest_look_m`.
3. Blender: `assemble_scene.py` (empty + TRACK_TO + rest; `rest_look_m` required), `bake_targets.py` (key the empty when
   present and `ego_look` is in the targets), `render_run.py --lens-mm`, `check_frames.py --lens-mm`; the five scene
   yamls; `tools/submit_renders.sh VIEWS=`.
4. Build the coffee scene (login node, ≈ 30 s), bake the four lens-check clips, check frames at three lenses, pick the
   lens, set it, rebuild, bake all 17, confirm the 17 trajectory hashes are unchanged (`scratchpad/prim_hashes_before.txt`).
5. Delete the 17 old ego frame folders (same hash: `--resume` would keep them), render `VIEWS=ego`, encode, local site
   build + Playwright check, the ego sheet again, logs / README / memory.

## Findings while checking (2026-10-21)

- **Lens offset 0.12 / 0.06 → 0.16 / 0.08 m** (forward / up from the head bone). With the lens at the nose, a gaze yawed ≈ 90° right
  of the body (swirl / tap: the jug's home at x 0.46 while the head follows only 60 %) put the own cheek over the right fifth of
  the frame (job 378551). Rechecked at the new offset (job 378602). Every re-bake kept all 17 trajectory hashes
  (`scratchpad/prim_hashes_before.txt` = `…after2.txt`).
- **distribute (WDT stir) is a posture problem, not a camera one** (`results/human_device_simulation/figures/ego_distribute_lean.png`,
  job 378581): the lean solver pitches the spine 0.45 rad and pushes the root 8 cm forward to reach the basket at
  (0.30, 0.12, 0.94), the head ends 9 cm *beyond* the basket (camera y 0.21) and the gaze looks back under the chin (yaw 108°): the
  chest covers the basket for the second half of the stir. The tamp at the same anchor holds the tamper 17 cm higher and needs no
  lean. Fix on the motion side (a knee drop instead of the spine pitch for near-and-low targets, or a higher WDT grip) — it changes
  the trajectory, so that clip's three views would be re-rendered (≈ 300 frames, ≈ $0.4). Left as a known limitation this round;
  the clip opens in the external view as configured.
- **Rest gaze raised** (after the first full ego render, jobs 378618–378634, 5.27 H200-h ≈ $4.7): `rest_look_m` at the machine's centre
  (−0.05, 0.05, 1.05) is a −79° look from the eyes, so every clip's opening second (and poster frame) had the own chest over half the frame
  (`scratchpad/ego_after/sheet.png`). Moved to (−0.05, 0.22, 1.26), the machine's front between the hopper seat and the panel (−50°):
  the check frame (job 378907) opens on the grinder, the panel and the counter. The ego views of the 17 clips and the 12 displayed sweeps
  are re-baked (hash unchanged) and re-rendered; the 12 rewritten sweeps' external / detail renders (378835–378846) continue, their ego
  tasks were cancelled and are rendered after a re-bake once those finish. Cost of the iteration: the first prim ego render ($4.7) and
  ≈ 1 H200-h of cancelled sweep ego tasks.

## Outcome (2026-10-22)

All 41 coffee runs that the gallery shows besides the 12 task videos carry the new ego view (17 primitive clips, 12 displayed sweeps, 12
rewritten sweeps — the latter fully re-baked, rendered in three views and re-measured). ≈ $38 in all, of which $8 went to the discarded first
ego pass and the cancelled sweep ego pass. Local build + Playwright PASS; suite 784. Results in `resultlog.md` (2026-10-22).
