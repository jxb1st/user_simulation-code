# M3/M4 Full Device Sequences and Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the M2 pipeline from the 11 s representative press to the two complete 30–60 s demonstrations
(`microwave_use`, `printer_use`) with assisted grasps, pick-and-place, both hands, a second contact-dynamics
interaction (printer tray push-close with the palm), the Stage H numerical validation, and complete preview renders
(milestones M3 and M4; spec sections 2.1, 2.2, 9, 10, 11, 13.1).

**Architecture:** New primitives in `device_video.motion` (`pull`, `push`, `rotate`, `pick_place`, two-handed
scheduling) emit the same `Targets` arrays plus *attachment events* (object ↔ hand, device part ↔ hand) that
`blender/bake_targets.py` turns into CHILD_OF-style constraint switches with continuous world pose (spec 9:
"assistance is allowed, but must be visible in the record"). Device joint tracks for assisted parts are authored
curves whose handle anchor the hand follows (kinematic coupling, labelled `assisted_grasp`). The printer tray push
uses a palm capsule proxy in MuJoCo (`contact_dynamics`), everything else reuses M2. `device_video.validate`
implements the spec 13.1 checks over `trajectory.npz`, `physics/`, and the targets.

**Spec:** `experiments/human_device_simulation/human-device-simulation.md`. Inputs: M2 code and configs, both device
adapters, `outputs/human_device_simulation/scenes/{kitchen_microwave,office_printer}/`.

## Global Constraints

- Microwave sequence (2.1): reach door → open (handle grasp) → place a nonmetallic container → close → operate the
  controls (knob + START) → short illustrative run → reopen → remove the container. Label the run as illustrative;
  do not imply the container is hot while it is removed bare-handed.
- Printer sequence (2.2): pull tray → place a paper stack → push tray back (contact) → operate a control (OK key,
  contact) → illustrative print → pick up the output sheet. Rigid stack and an authored sheet path, labelled simplified.
- Assisted grasp: enable only after visible alignment and finger closure; preserve world pose at attach/detach; no
  transform jump; record activation/deactivation and affected bodies; one object-motion owner at a time.
- Two-handed: one object-motion owner plus a supporting-hand constraint; never two controllers on one object.
- Feet planted (foot locks), modest torso motion only; no root gliding.
- Spec 13.1 thresholds: wrist-to-target ≤ 5 mm in holds, planted-foot displacement ≤ 10 mm, fingertip-to-physics-surface
  discrepancy ≤ 2 mm for the key test; penetration limits per interaction set explicitly; never loosen after a failure.
- Durations 30–60 s per demonstration; one continuous external take; frame 0 at t = 0.

## Review Focus

1. An attach event whose hand and object are not within 2 cm at the attach sample must fail compilation (no teleport grasps). → Task 2 `test_attach_requires_proximity`.
2. A door track and a hand track that disagree by more than 3 mm at the handle during an assisted pull mean two owners; the compiler must derive one from the other. → Task 2 `test_hand_follows_handle_during_pull`.
3. The tray push must be measured: if the palm proxy never touches the cover, `contact_seen` is false and the run fails (no scripted close). → Task 4 `test_tray_push_requires_contact`.
4. Validation must fail on a fabricated trajectory with a bone-length change of 2 mm or a foot slide of 2 cm. → Task 5 `test_validate_detects_bone_drift`, `test_validate_detects_foot_slide`.
5. Second-hand steps overlapping the first hand's manipulation must not move the first hand's object (ownership codes). → Task 2 `test_support_hand_has_no_object_ownership`.

---

### Task 1: Containers and the printer paper stack as graspable props; scene props config

- `blender/build_props.py`: procedural ceramic bowl (lathe profile, 0.16 m diameter, 0.06 m tall, matte glaze) and a
  mug; saved to `assets/processed/props/props.blend` with names `prop.bowl`, `prop.mug`; measured JSON (bbox, grasp rim
  anchor points, bottom centre).
- `config/props.yaml`: per prop grasp anchors (rim pinch for the bowl: two opposite points; handle for the mug),
  placement pose on the counter beside the microwave (`scene` section: initial world pose), mass for records.
- `assemble_scene.py`: append props and place them from the scene YAML (`props: [{id: bowl, position_m, yaw}]`);
  export their rest world poses into scene.json (`props_world`).
- Printer: the paper stack is already a tray child; for the sequence a *second* stack starts on the desk beside the
  printer (`prop.paper_stack_desk`, 0.21 × 0.297 × 0.012) and is placed into the tray (the tray's own stack hidden until
  placed, then swapped: recorded as an `illustrative_effect` of the placement).

### Task 2: Primitives `pull`, `push`, `rotate`, `pick_place`, attachments, two hands

- Sequence YAML gains: `hand: left|right`, `attach: {object: prop.bowl | part: door}`, `release_to: {support: turntable_top | anchor}`.
- `pull`/`push` (assisted): the device joint track is a min-jerk curve from its current value to the step's `to` value
  (`open_angle_rad` for the door, `tray_travel_m` for the tray); the hand target at each sample = anchor pose composed
  with the part's joint transform at that sample (anchor_on_part(q)); grip = `handle_wrap`/`bar_hook`; attach event at
  the step start (after a pregrasp with finger closure), detach at the end. Ownership: `device.<part>` = `assisted_grasp`.
- `rotate` (knob): same with a hinge; grip `pinch`; wrist rotates with the knob about its axis (hand quaternion = anchor
  quaternion composed with the joint rotation).
- `pick_place`: `grasp` sub-phase (pregrasp → finger closure → attach object to the hand: object world pose follows the
  hand frame offset captured at attach), `transport` (min-jerk hand path with a lift of 0.05–0.10 m above the support
  surfaces, path keeps the object clear of the door edge: straight-line check against the device bbox with a 3 cm margin
  else a two-segment path), `place` (object bottom on the support point, hold 0.2 s, release → detach, object stays).
- Two hands: `support` steps for the other hand (e.g. the left hand rests on the counter edge / holds the door at the
  end of opening) with no object ownership; scheduler allows left/right overlap, rejects same-hand overlap (M2).
- Lean solver per hand (left shoulder from scene.json `shoulder_L_world`; export it in assemble_scene).
- Events: `attach`/`detach` with hand, object/part, t, world pose; `support_start/end`.
- Tests (RED first): proximity rule, hand-follows-handle, support ownership, transport clearance, pick_place continuity
  (object pose continuous at attach/detach within 1e-6 m).

### Task 3: Bake attachments and assisted parts in Blender

- `bake_targets.py`: for attach/detach events, keyframe a CHILD_OF constraint influence (0/1) on the object with
  `inverse_matrix` set at the attach sample so the world pose is preserved; for parts (door/tray/knob), the pivot is keyed
  from the authored track (already supported) and the hand target from the targets (coupled by construction). Record the
  constraint switches in `bake_report.json`.
- Export left-hand proxies too (index/palm) and a palm capsule pose (centre, axis) for the tray push.
- Stills at every attach/detach and at the door's half-open pose; view them; fix clearance/orientation.

### Task 4: Printer tray push with a palm capsule (second contact interaction)

- `physics.build_device_mjcf` grows a `slide_part` mode for the tray: tray body (box = tray + cover bbox) on a slide joint
  along the adapter axis with `physics` (mass 0.45 kg, damping 6 N·s/m, dry friction 1.5 N via `frictionloss`), range
  [0, 0.18], starting open at the value left by the pull step; palm proxy = mocap capsule (radius 0.035 m, half-length
  0.04 m) following the exported palm pose; the push step's fingertip goal moves the palm to the cover face and 0.19 m
  along +Y; measured q drives the pivot. Negative control: palm shifted 8 cm sideways → the tray stays open.
- `run.py`: contact steps may name `proxy: palm|index_tip`; the state record includes the contact force.
- Test with a synthetic palm trajectory; the "no contact → fail" rule.

### Task 5: Stage H validation (`validate --run <id>`)

- `device_video/validate.py` over `trajectory.npz`, `targets`, `physics/`, `proxies.npz`, `events.jsonl`:
  transform finiteness, quaternion normalization, constant bone lengths (≤ 1 mm), joint limits of device parts
  (within adapter ranges + 0.5 mm/0.5°), target reachability (from targets meta), planted-foot displacement (≤ 10 mm
  during declared planted phases = whole clip), unauthorized discontinuities (hand target step > 2 cm/sample, object pose
  jump at attach/detach > 1 mm), device pose consistency physics vs Blender (joint values in `trajectory.npz` vs
  `physics/<part>/state.npz` resampled: ≤ 0.1 mm), fingertip-to-physics-surface discrepancy (≤ 2 mm, from proxies_check),
  penetration per interaction (key ≤ 3 mm, tray ≤ 5 mm, explicit per adapter), negative-control checks; writes
  `validation.json` in the spec 13.3 schema (status per check, value, unit, threshold, method, evidence paths; `not_run`
  where data is missing; `visual_review` pending).
- Negative tests: fixtures with a wrong quaternion order (norm ≠ 1 after a swapped field), a missing movable part, a
  missing frame, a nonexistent media link (site check), a no-contact button test.

### Task 6: Full sequences, previews, defect records (M3 microwave, M4 printer)

- `config/sequences/microwave_use.yaml` (~40 s): settle, look, open door (left hand, assisted; right hand supports at
  the counter), pick bowl (right), place on turntable, close door (right hand push on the door front, assisted), rotate
  knob (right, pinch, 1.2 rad), press START (contact), watch (interior light + turntable, 6 s), open door, pick bowl,
  retreat, idle.
- `config/sequences/printer_use.yaml` (~35 s): settle, look, pull tray (right, bar_hook, assisted), pick desk stack
  (left), place in tray, push tray (right palm, contact), press OK (right index, contact), watch print (display effect +
  output sheet path, 4 s), pick output sheet (right pinch), retreat.
- `build --scene printer`, `run`, preview renders (SLURM arrays), encode, continuous review per camera; defects to
  `runs/<id>/review/defects.json` (time, camera, evidence, severity, cause, fix, retest); fix and rerun until the
  reviewed footage has no severe penetration, stretching, floating prop, or foot slide.
- Gate M3: microwave_use preview with passing `validation.json`; Gate M4: printer_use likewise; both under 60 s.
