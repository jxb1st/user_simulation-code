# M2 Motion, Physics, Run Record and Preview Render Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce the first continuous 10–15 s representative interaction with the production human and the chosen microwave (approach → contact → manipulation → release), with a real MuJoCo contact interval for the START key and a negative control, recorded as one authoritative run (`trajectory.npz`, `events.jsonl`, `manifest.json`, `physics/`), and rendered from the three cameras at preview quality (spec Stages D, E, F, G-preview; milestone M2).

**Architecture:** `device_video.motion` compiles a sequence YAML into 100 Hz control targets (hand IK targets, finger curls, look target, device joint tracks for kinematic/assisted intervals, planned events). Blender applies the targets to the IK rig (`blender/bake_targets.py`), exports the kinematic fingertip/palm proxies, MuJoCo simulates only the dynamic device parts against those proxies (`device_video.physics.run_device`), and Blender bakes the final scene with the measured device motion (`blender/bake_run.py`) before `blender/render_run.py` renders each camera from the same baked scene. Every channel has one owner at any time (single-writer rule); ownership switches are logged as events.

**Tech Stack:** as M0/M1 (Blender 4.5 + MPFB rig, MuJoCo 3.5, numpy/scipy, FFmpeg). GPU render jobs through SLURM.

**Spec:** `experiments/human_device_simulation/human-device-simulation.md` sections 2.1, 9, 10, 11, 12.2, 12.3. Inputs from M1: `config/human_rig.json`, `config/human_controls.json`, `config/devices/microwave.yaml`, `config/devices/printer.yaml`, processed `.blend` files.

## Global Constraints

- "A manipulation should visibly progress through approach → finger alignment → contact/grasp → operation → release → retreat. Use smooth, bounded trajectories with short settling intervals. Do not snap the wrist or object to an anchor. Maintain quaternion continuity."
- "IK solves the arm posture from the hand target; it does not automatically solve balance, collision avoidance, or natural timing. … Plant feet unless a properly authored step is required. Do not glide the root while feet remain fixed."
- Mechanism labels exactly: `kinematic | assisted_grasp | contact_dynamics | device_motor | illustrative_effect`.
- "During a contact_dynamics interval, do not write that device joint's pose from the timeline, attach it to the hand, apply a hidden force to make it succeed, or replace its measured motion during rendering."
- Negative control: "Replay the contact test from the same initial state with the hand moved clear of the receiving part. The expected mechanically induced response must disappear."
- Rates 600 Hz physics / 100 Hz control / 30 fps video; frame zero at simulation time zero; sample times `frame_index / fps`; "MuJoCo exposes mutable state arrays, so logging must make copies."
- Run records: `manifest.json`, `trajectory.npz`, `trajectory_schema.json`, `events.jsonl`, `physics/`, `scene.blend`.
- Cameras: external (connected full body + environment), first-person near the eyes with the own hands visible, detail (active fingers and control surface); no relabelled external camera as ego.
- Frames `frame_%06d.png` numbered from 0, resumable; encode with the M0 `video` module (expected_first=0, expected_count=n).
- Blender renders on GPU nodes carry `tools.blender_env`; the render report must show an accelerated renderer or the run is marked `software_gl`.
- Human faces -Y in its own frame (`config/human_rig.json: facing_world`); devices face -Y in their frames. In the scene the human is rotated 180° about Z and stands at negative Y of the device, so both face each other.

## Review Focus

1. A sequence step whose anchor is unreachable (further than the arm) must fail at compile time with the distance, not produce a stretched or snapping arm. → Task 2 `test_unreachable_anchor_rejected`.
2. Two consecutive steps using the same hand must not overlap in time; a scheduler bug that overlaps them would move one target from two owners. → Task 2 `test_same_hand_steps_serialized`.
3. The contact interval must be driven only by MuJoCo output: if the physics summary is missing for a `contact_dynamics` step, baking must fail, not fall back to a timeline track. → Task 5 `test_bake_requires_physics_for_contact_steps`.
4. A quaternion sign flip between consecutive control samples (q and -q) would make slerp spin the hand; targets must be sign-continuous. → Task 2 `test_quaternion_continuity`.
5. Proxy export at 100 Hz from a 30 fps Blender timeline uses sub-frames; an off-by-one in the frame/subframe mapping shifts contact by up to 33 ms. → Task 3 check `proxies.npz` timestamps equal `index / control_hz` and the fingertip position at t equals the IK target at t within 2 mm during holds.

---

### Task 1: Scene assembly (room, counter, device placement, human placement, cameras)

**Files:**
- Create: `blender/assemble_scene.py`
- Create: `config/scenes/microwave.yaml`, `config/scenes/printer.yaml`
- Create: `device_video/scene.py` (loads a scene YAML + device adapter → world transforms of anchors; pure Python, scipy)
- Test: `tests/test_scene.py`

**Interfaces:**
- `config/scenes/microwave.yaml`:
```yaml
scene_id: kitchen_microwave
device: microwave                      # config/devices/microwave.yaml
support: {kind: counter, top_z_m: 0.90, size_m: [1.8, 0.62, 0.90], color: [0.75, 0.73, 0.70]}
device_pose: {position_m: [0.0, 0.35, 0.0], yaw_rad: 0.0}     # device origin x,y; z = support top + bottom_offset (computed)
human: {stand_position_m: [0.0, -0.60], yaw_rad: 3.14159265}   # faces +Y (toward the device front at -Y)
room: {floor_size_m: 6.0, wall_distance_m: 2.5, floor_color: [0.42, 0.40, 0.38], wall_color: [0.86, 0.85, 0.82]}
lights: {key: {energy_w: 900, size_m: 2.5, position_m: [-1.6, -2.2, 2.6]}, fill: {energy_w: 350, size_m: 3.0, position_m: [2.0, -1.5, 2.2]}, sun: {energy: 1.0}}
cameras:
  external: {position_m: [1.9, -2.6, 1.55], look_at_m: [0.2, -0.1, 1.15], lens_mm: 35}
  ego: {bone: head, offset_local_m: [0.0, 0.10, 0.07], lens_mm: 24}          # near the eyes; look direction = head facing
  detail: {follow: IK_hand.R, offset_m: [0.35, -0.30, 0.22], look_offset_m: [0.0, 0.08, -0.02], lens_mm: 50, smoothing_s: 0.4}
```
- `scene.device_world_transform(scene_cfg, device_cfg) -> (pos, quat_wxyz)`; `scene.anchor_world(scene_cfg, device_cfg, anchor_name) -> dict(position, normal/approach dir in world)`; `scene.human_world_transform(scene_cfg) -> (pos, quat)`.
- `blender/assemble_scene.py -- --scene config/scenes/microwave.yaml --out-blend <scene_microwave.blend> --scene-json <scene_microwave.json>`: appends the device collection from the device blend (`bpy.ops.wm.append` of all objects), moves `dev.<id>.object` root to the device world transform, appends the human rig from `human_rig_ik.blend` (all objects incl. `Human.controls`), places it, builds counter/floor/walls/lights/cameras, sets 30 fps, saves. The ego camera is parented to the head bone via a CHILD_OF constraint; the detail camera gets a COPY_LOCATION (offset) to `IK_hand.R` and a TRACK_TO its look empty. Writes `scene_microwave.json` with the world transforms actually applied, camera object names, and the human root bone world position.
- Verification: `turnaround.py`-style still from the external camera (login node Cycles CPU) → the human stands facing the microwave at arm's reach with the device at counter height; the ego render shows the own hands/device; the detail camera frames the right hand.

---

### Task 2: Motion primitives and sequence compiler

**Files:**
- Create: `device_video/motion.py`, `device_video/sequences.py` (YAML loading + validation), `config/sequences/microwave_press.yaml` (the representative 12 s interaction), `config/grips.yaml`
- Test: `tests/test_motion.py`

**Interfaces:**
- `config/grips.yaml`: finger curl templates (`open`, `index_point`, `handle_wrap`, `pinch`, `open_palm`) → `{thumb, index, middle, ring, pinky}` in [0,1] plus `thumb_abduction_rad` (the M1 defect: thumb opposition is a second rotation about the thumb's proximal bone axis chosen so the thumb crosses the palm — value tuned by rendering in Task 3).
- Sequence YAML (interface contract; the representative sequence):
```yaml
sequence_id: microwave_press
seed: 37
scene: config/scenes/microwave.yaml
device: microwave
control_hz: 100
steps:
  - {id: settle,      action: idle,     duration_s: 1.0}
  - {id: look,        action: look_at,  target: start_button_face, duration_s: 0.6}
  - {id: reach,       action: reach,    hand: right, target: start_button_face, grip: index_point, duration_s: 1.8, mechanism: kinematic}
  - {id: align,       action: pregrasp, hand: right, target: start_button_face, grip: index_point, standoff_m: 0.015, duration_s: 0.6}
  - {id: press,       action: press,    hand: right, target: start_button_face, depth_m: 0.004, duration_s: 0.5, hold_s: 0.4, mechanism: contact_dynamics, device_part: start_button}
  - {id: release,     action: release,  hand: right, target: start_button_face, standoff_m: 0.04, duration_s: 0.5}
  - {id: retreat,     action: retreat,  hand: right, duration_s: 1.6}
  - {id: watch,       action: idle,     duration_s: 2.5, effects: [interior_light, turntable]}
```
- `motion.compile(seq_cfg, scene_json, device_cfg, rig_json, controls_json, grips) -> Targets` with arrays at `control_hz`: `t (N,)`, `hand_R_pos (N,3)`, `hand_R_quat (N,4) wxyz`, `hand_L_pos/quat`, `curl (N,2,5)` (hands × fingers), `thumb_abd (N,2)`, `look_pos (N,3)`, `root_offset (N,3)`, device joint tracks `{joint_name: (N,) or NaN during contact_dynamics}`, `ownership (N, channels)` codes, and `events` (planned: step start/end, expected contact windows). Saved by `Targets.save(path.npz)` + `targets_schema.json`.
- Profiles: min-jerk position interpolation `s(u) = 10u³ − 15u⁴ + 6u⁵`; orientation slerp with sign continuity (`if dot(q_prev, q) < 0: q = -q`); hold = constant; retreat returns to the rest target captured at compile start.
- Reachability: `|target − shoulder_world| ≤ 0.92 × arm_length` (arm_length from `human_rig.json` bone lengths: upperarm01+02 + lowerarm01+02) else `ValueError` with the distance; the rest-hand position comes from `scene_microwave.json`.
- Scheduler: steps run sequentially (no parallel steps in M2); the same hand cannot appear in overlapping steps by construction; `look_at` runs as a background channel (overlaps allowed) — the test asserts ownership codes.
- Press mechanics: during `press`, the fingertip target moves to the key face then `depth_m` beyond it along `-normal`; this is the kinematic driver of the MuJoCo mocap proxy; the device joint value is NaN in the targets for that interval (owner = physics).

Tests (write first): `test_min_jerk_endpoints_and_zero_velocity`, `test_quaternion_continuity`, `test_unreachable_anchor_rejected`, `test_same_hand_steps_serialized`, `test_press_depth_beyond_face`, `test_contact_interval_joint_is_nan`, `test_compile_representative_sequence_duration` (N == 12.0 s × 100 + 1).

---

### Task 3: Apply targets in Blender and export kinematic proxies

**Files:**
- Create: `blender/bake_targets.py` (loads scene blend + targets.npz; keyframes `IK_hand.R/L` location/rotation_quaternion, `LOOK_target`, finger phalanx rotations (from curl via `finger_bend` + `thumb_abd`), root offset on the `root` bone; evaluates each control step with `scene.frame_set(frame, subframe=…)` on the 30 fps timeline and exports `proxies.npz`: index fingertip (tail of `finger2-3.R`), thumb tip, palm centre (wrist head + 0.06 along the hand's forward axis), wrist pose; saves `scene_targets.blend`)
- Create: `device_video/proxies.py` (checks: timestamps, fingertip vs IK target during holds ≤ 2 mm, max speed, writes `proxies_check.json`)
- Test: `tests/test_proxies_check.py` (synthetic arrays)

Verification stills: three frames (approach, contact, retreat) from the detail camera, viewed; thumb abduction tuned here until `index_point` and `handle_wrap` look right (M1 defect closed in this task).

---

### Task 4: Device physics with kinematic proxies, positive and negative control

**Files:**
- Modify: `device_video/physics.py` (add `build_device_mjcf(device_cfg, parts, scene_transform)`, `run_device(device_cfg, proxies, intervals, out_dir, negative_offset_m=0.06)`)
- Test: `tests/test_physics_device.py`

**Interfaces:**
- MJCF generated in the DEVICE frame: static body with the key's neighbourhood (panel box from the adapter face bbox), the START key as a body with a slide joint along the adapter axis, range/spring/damping/mass from the adapter `physics`, box geom = `face_bbox` extruded 6 mm; mocap bodies `fingertip` (sphere r = 7 mm) and `palm` (capsule) driven by the proxies transformed world → device frame.
- Output `physics/`: `model.xml`, `controls.npz` (proxy trajectory), `state.npz` (t, q, qd, ncon, contact force along the axis via `mj_contactForce`), `negative/state.npz`, `summary.json` with checks (`travel_ge_2mm`, `contact_seen`, `returns_after_release`, `negative_no_motion`, `negative_no_contact`, `max_penetration_m` from contact dist), and the explicit parameter record read back from the compiled model.
- Tests: synthetic proxy trajectory pressing the key → positive travel; offset trajectory → no motion; a trajectory that misses the key (lateral error 3 cm) must report `contact_seen: false` and `pass: false` (never fabricate success).

---

### Task 5: Bake the authoritative run, trajectory records, manifest, events

**Files:**
- Create: `blender/bake_run.py` (scene_targets.blend + physics state → keyframes the START key pivot from the measured q at every control step (converted to the pivot's local Z), kinematic/assisted joint tracks for other parts (none in the representative clip; door in the full sequence), illustrative effects (interior light energy, turntable `device_motor` rotation during `watch`), bakes all bone and part world transforms at 30 fps into `trajectory.npz`, writes `trajectory_schema.json`, saves `scene.blend`)
- Create: `device_video/run.py` (`run --sequence microwave_press --seed 37`: compile → bake_targets → proxies check → physics → bake_run; writes `manifest.json` (ids, schema version, seed, tool versions, asset hashes from the registry, mechanism summary per step, timing, camera ids, limitations), `events.jsonl` (actual: step boundaries, contact start/end from `ncon`, button activation when q ≥ 2.5 mm, effects), uses `subproc.run_logged` for every subprocess with `commands.jsonl`)
- Modify: `device_video/cli.py` (`run`, `build` → assemble)
- Test: `tests/test_run_records.py` (manifest/events schema, `test_bake_requires_physics_for_contact_steps` via the run orchestrator's precondition check)

Run id: `<sequence_id>_seed<seed>`; run dir `outputs/human_device_simulation/runs/<run_id>/`. Content-based invalidation: `manifest.inputs_hash` = sha256 over the sequence/scene/device/rig config files and the scene blend mtime+size; `run` refuses to reuse a run dir with a different hash unless `--force`.

---

### Task 6: Render the three cameras (preview profile), encode, M2 gate

**Files:**
- Create: `blender/render_run.py` (`-- --run-dir … --profile preview|final --view external|ego|detail --frame-start/--frame-end --resume`: skips existing frames, writes `render_report.json` per view with the GL renderer, s/frame, engine; EEVEE with the software-GL guard)
- Create: `config/render/preview.yaml` (960×540, EEVEE 16 samples), `config/render/final.yaml` (1920×1080, EEVEE 64 samples, or Cycles 128 if EEVEE is rejected)
- Create: `submit_jobs/human_device_simulation_render.slurm` (array over views; `eval "$($PY -m device_video env)"`; per-view timeout; exit codes; optional `--nodelist` from a known-good list recorded in config `slurm.render_nodes`)
- Modify: `device_video/cli.py` (`render --run <id> --profile preview --views all [--resume]` → submits nothing itself; runs Blender locally when `--local` else prints the sbatch command — jobs are submitted by the operator per CLAUDE.md), `device_video/preflight.py`→ reuse `video.encode_frames(expected_first=0, expected_count=n)`
- Gate M2: `videos/{external,ego,detail}.mp4` for `microwave_press_seed37`, decodable, 12 s at 30 fps, reviewed as a continuous preview; defects logged in `review/defects.json` (time, camera, evidence, severity, cause, fix, retest).

Execution notes: the first render job goes to a node where EEVEE is known to work (g002) or uses Cycles if the probe shows EEVEE is unreliable; the manifest records which engine rendered.
