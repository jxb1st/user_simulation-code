# Human–Device Simulation Video Gallery
## Implementation specification for Claude Code

**Version:** 1.0 · **Prepared:** 5 October 2026  
**Project type:** Reproducible 3D content-production pipeline  
**Primary project deliverable:** `site/index.html`, with actual generated videos and supporting files  
**Language:** English throughout the code documentation, video labels, reports, and website

> Build videos of a visible, articulated human operating complex physical devices. Build the scene, generate continuous human–device interaction, run the specified physics, render the recorded motion, and deliver a working HTML gallery. This is not an AI-assistant benchmark, a conversational user simulator, a paper reproduction, or a website-only task. The uploaded Interactive Visual Gym paper is explicitly outside scope.

This document is a proposed engineering specification, not a report of an implementation that already exists. Example paths, configuration values, and schemas below are requirements or illustrations to implement—not evidence of completed runs. Technical references are collected in Section 20.

## 1. What to deliver

Create a small, reusable pipeline that produces good-looking, temporally coherent 3D videos of **a human using a device**, similar in presentation to the reference assembly gallery [S1]. Use that site as a visual and interaction reference, not as a source of videos to repackage.

The finished project must include two complete demonstrations using different device categories, with at least one outside the kitchen. Each demonstration must show a connected human body in the external view and articulated hands in the interaction views. Human actions and device responses must remain synchronized.

| Required output | Acceptance condition |
|---|---|
| Two device demonstrations | Complete sequences, not isolated poses; microwave and desktop printer are the default choices |
| Three views per demonstration | External, first-person, and hand/detail; all rendered from the same recorded run |
| Real video files | Six playable MP4s, normally 30–60 seconds each, with real motion rather than repeated stills |
| One small contact test per device | A measured contact-driven interaction, plus a negative-control test; limitations disclosed |
| Gallery | `site/index.html`, relative assets, working controls, real posters, operation chapters, methods, and limitations |
| Reproducible project | Source, scene-building scripts, configuration, motion records, validation, and asset acquisition instructions |
| Handoff | Exact commands to regenerate a short preview, a complete demonstration, and the website |

Prioritize readable human–device interaction over visual effects. Do not substitute a robot arm for the human. Do not present blockout geometry, disconnected floating hands, a slideshow, a rotating product model, or a polished empty webpage as the finished result.

The primary deliverable is an HTML **video gallery**, not an interactive browser-based simulator. “An HTML page” means one entry page with adjacent media and data files; do not embed large videos into the HTML as base64.

## 2. Initial demonstrations and scope

### 2.1 Demonstration A — Microwave operation

Target sequence: a human reaches for the door, opens it, places a suitable nonmetallic container inside, closes the door, operates the controls, observes a short illustrative run, reopens the door, and removes the container.

Required interactions: hinged door, handle grasp, object placement, control-panel interaction, and release. Use a generic device unless an exact model and its operation have been verified. Label the short run as an illustrative device cycle: it does not simulate food heating or establish a real heating time. Do not imply the container is dangerously hot while showing bare-handed removal.

### 2.2 Demonstration B — Desktop printer operation

Target sequence: a human pulls out the paper tray, places a small paper stack, pushes the tray back, operates a physical control or panel, waits for an illustrative print cycle, and picks up the output sheet.

Required interactions: sliding tray, grasp/release, hand alignment, a control interaction, and visible paper output. A rigid paper stack and an authored sheet-feed/deformation path are acceptable, but must be labeled as simplified visual mechanisms rather than sheet-contact physics.

### 2.3 Asset-driven substitution

These are defaults, not a claim that suitable assets are already downloaded. First attempt to obtain usable assets for both. If the printer is genuinely blocked, prepare a concrete alternative such as a microscope or camera, including the exact asset candidate and proposed sequence. Preserve at least one non-kitchen device. Do not silently replace the entire project with coffee-machine scenes.

A documented, well-made generic device is acceptable. A visually crude procedural box is only a development blockout. If a named model is unavailable, do not fabricate its internal mechanism or claim manufacturer-level accuracy.

Create one 10–15 second representative interaction before the full sequences. It must use the intended human and device assets and include approach, contact, manipulation, and release. This is a quality gate, not a replacement for the complete demonstrations.

## 3. Default technology stack

Use **Python + Blender + MuJoCo + FFmpeg + plain HTML/CSS/JavaScript**. Choose and record compatible installed versions after testing; do not assume an unverified “latest” release or an unavailable plugin.

| Component | Responsibility |
|---|---|
| Python orchestration | Configuration, asset preparation, motion scheduling, physics execution, evidence, and build commands |
| Blender | Human mesh and rig, authored/IK motion, scene assembly, materials, lighting, cameras, and final rendering |
| MuJoCo | Selected device dynamics and contact tests; not an automatic generator of human behavior |
| FFmpeg / ffprobe | Encode image sequences, inspect videos, generate posters and preview assets |
| Static frontend | Browse completed runs, play synchronized views, navigate operation chapters, and inspect evidence |

Blender supports command-line rendering [S2]. MuJoCo provides native Python bindings and MJCF model definitions [S3, S4]. The integration and motion-retargeting code are part of this project: there is no assumption of a universal one-click conversion between an arbitrary Blender character and a MuJoCo human.

Keep the architecture small. Do not add an LLM API, reinforcement learning, a chatbot, a database, a web backend, ROS, or another full simulator. SAPIEN/PartNet-Mobility assets may be investigated as alternatives, but a second physics engine is not required. Do not build a general-purpose animation editor before producing a working clip.

Run Blender scripts in Blender’s Python environment and orchestration/physics in the project virtual environment. Exchange files between the processes instead of forcing all dependencies into both interpreters.

## 4. Autonomy and user involvement

Read existing repository instructions first. Preserve unrelated files and existing deployments. Work in a clearly named project directory; do not overwrite the user’s existing experiment panel.

Proceed autonomously with reversible, local work and suitable freely accessible assets. Save previews at the gates below; do not require approval for every technical decision. Request user involvement only for an actual access barrier, paid acquisition, unavailable compute/permissions, a meaningful scope substitution, or final visual acceptance.

No paid assets, account creation, license acceptance on the user’s behalf, cloud charges, public uploads, or deployment to an existing website without appropriate authorization. Never put credentials in source, logs, or generated HTML.

Maintain `STATUS.md` with completed work, commands actually run, current output paths, outstanding defects, and next actions. A script that has only been written is not a completed stage. A failed run must remain failed in the report.

Human visual review must be recorded as `pending`, `approved`, or `changes_requested`; the coding agent must not record the owner’s approval itself. Work can continue on a review candidate while that field is pending.

## 5. Repository and artifact layout

Use the following structure, or a comparably small layout with the same separation of responsibilities:

```text
human-device-gallery/
  IMPLEMENTATION.md
  README.md
  STATUS.md
  pyproject.toml
  requirements.lock.txt
  config/
    project.yaml
    assets.yaml
    devices/{microwave,printer}.yaml
    sequences/{microwave_use,printer_use}.yaml
    render/{preview,final}.yaml
    validation.yaml
  src/device_video/
    __main__.py
    cli.py
    assets.py
    motion.py
    physics.py
    trace.py
    validate.py
    site.py
  blender/
    build_scene.py
    author_motion.py
    bake_run.py
    render_run.py
  assets/
    raw/                  # normally ignored by Git
    processed/            # local caches; distribution depends on permissions
    licenses/
  runs/<run_id>/
    manifest.json
    trajectory.npz
    trajectory_schema.json
    events.jsonl
    physics/              # model, traces, and contact-test outputs
    scene.blend
    frames/{external,ego,detail}/
    videos/{external,ego,detail}.mp4
    validation.json
    review/               # contact sheets and defect evidence
  reports/
    preflight.json
    asset_audit.md
    integration_audit.json
  tests/
  site/
    index.html
    styles.css
    app.js
    .nojekyll
    media/<run_id>/
    data/<run_id>/
    downloads/            # only approved distributable artifacts
  dist/
    human-device-gallery.zip
```

Share the human rig, action primitives, render pipeline, and frontend across devices. Device-specific geometry references, pivots, interaction anchors, and sequences should live in configuration or small adapters—not duplicated pipelines.

Large images, raw asset packs, simulation arrays, credentials, and cache files do not belong in the public Git history by default.

## 6. Stage A — Preflight and a working toolchain

Inspect the real execution environment: operating system, CPU, memory, available disk, GPU/driver, Blender executable/version, Python version, MuJoCo, FFmpeg, and browser-test availability. Record actual values, not guesses based on the machine name.

Use a local virtual environment and pin working dependencies. Treat add-on compatibility separately from Blender compatibility. Do not assume a compute GPU necessarily supports the desired rendering backend.

Run four inexpensive tests before downloading large asset collections:

1. Build a trivial Blender scene from a script and render one frame in the actual target environment.
2. Advance a small MuJoCo model and save its measured state history.
3. Encode a short image sequence and decode/inspect the resulting MP4.
4. Open a local static page containing that MP4 and verify playback.

Prefer CPU simulation and a verified Blender rendering backend. GPU rendering is an optimization, not a prerequisite for the first frame. Detect EGL/display issues explicitly; do not blindly require a GUI on a headless server. MuJoCo rendering is optional if Blender handles all images; MuJoCo state stepping still must work.

The preflight report must estimate storage and rendering cost from a short measured sample. Do not claim a long render will finish within an invented time. Make frame ranges resumable so an interrupted job does not restart everything.

**Gate A:** the actual machine has produced a decodable motion preview and a real state trace.

## 7. Stage B — Acquire and audit usable assets

### 7.1 Candidate sources

RoboCasa’s fixture catalogue includes microwave and other kitchen-device categories [S5]. MPFB is a source of Blender human characters and rigging workflows [S6]. PartNet-Mobility provides articulated-object assets subject to its access and use conditions [S7]. MyoSuite is an optional anatomical-hand reference, not a mandatory dependency or an off-the-shelf full-body animation solution [S8].

Also investigate appropriately licensed independent device models when they are actually downloadable and compatible. A listing marked “rigged” may depend on a different authoring application; a textured model may have no separate moving parts. Do not mark a candidate “usable” until it has been downloaded, imported, and inspected.

For each primary device, inspect up to three credible candidates before choosing. Avoid downloading an entire multi-gigabyte scene library when only a small subset is needed and permitted to be retrieved separately.

### 7.2 Required audit

Record the asset’s source, author, exact identifier/version, license text/location, retrieval date, checksum, native format, conversion steps, scale, and required attribution. Track permission for **rendered-video publication** separately from **source-model redistribution**. Unknown permission stays unknown and blocks public distribution of the affected material.

Verify movable parts, interiors, pivot placement, materials, textures, and whether the intended operation fits the geometry. For the human, verify articulated fingers, deforming skin, correct left/right hands, usable shoulders/elbows/wrists, clothing, and feet.

Produce static turnarounds, open/closed device images, and a short rig range-of-motion preview. Do not assume that a successful import proves usability.

### 7.3 Fallback and hygiene

If a model is fused, prefer a better asset before attempting arbitrary automatic segmentation. Scripted mesh editing may repair simple parts; difficult rigging, skinning, or missing geometry may require a better model or owner-approved manual work. Report the specific blocker and evidence instead of repeatedly patching an unsuitable asset.

Use a clothed, generic adult avatar. This project does not require the user’s likeness. Keep stylization and asset quality consistent across both scenes.

Treat downloaded scripts and embedded file code as untrusted. Disable automatic script execution when inspecting third-party Blender files; audit any driver/add-on that must be enabled. Reject archive path traversal and downloads outside the project’s authorized locations.

**Gate B:** real human and device assets are imported, required parts work, and publication conditions are recorded. Generic procedural devices may pass only after meeting the same visual and articulation criteria.

## 8. Stage C — Coordinate system, device structure, and human rig

### 8.1 Common spatial convention

Use meters, seconds, radians, a right-handed world frame, and +Z up. State the project’s +X/+Y directions in configuration. Normalize imported scale once; store the original-to-project transform. Avoid negative/nonuniform scales on articulated physical components.

Specify quaternion order explicitly as `[w, x, y, z]` in project files, and convert at library boundaries. Store whether transforms are world-space, parent-local, or bind-pose-relative. MuJoCo’s model hierarchy and local coordinate conventions are documented in [S4].

Test a known translation and a 90-degree rotation through the Blender–trace–MuJoCo path. Verify device pivots, fingertip positions, and camera directions. Never “fix” a left/right or coordinate mismatch by mirroring only the rendered image.

### 8.2 Device adapter

Each device needs semantic identifiers for visual objects, physical bodies/joints, permitted ranges, interaction anchors, and functional signals. An anchor is a position and orientation attached to a part, such as a handle grasp frame or a button surface normal. It is a target for motion authoring, not evidence that contact happened.

```yaml
# Illustrative contract: actual values must be measured from the selected asset.
device_id: printer_generic
units: meters
parts:
  paper_tray:
    visual_object: Printer_PaperTray
    joint_type: slide
    joint_axis_local: [0, -1, 0]
    joint_range_m: [0.0, 0.18]
anchors:
  tray_handle:
    parent_part: paper_tray
    position_local_m: [0.0, -0.09, 0.03]
    rotation_wxyz: [1.0, 0.0, 0.0, 0.0]
    approach_distance_m: 0.08
    grip_template: handle_wrap
```

Use separate visual meshes and suitable collision shapes. Preserve apertures and interiors: a single solid convex shell must not seal a tray opening or object-placement cavity. Inspect collision proxies overlaid on the actual asset.

### 8.3 Human rig

Use a named skeleton mapping for root/pelvis, torso, head, arms, wrists, fingers, legs, and feet. Add hand targets, elbow pole targets, head-look targets, and foot-lock controls. Keep bone lengths fixed. A reasonable standing pose with modest torso motion is preferable to unverified walking.

First build and render reach, grasp, press, release, and neutral-pose tests on the chosen rig. If retargeting an animation, document source and destination skeleton mappings and correct its hand alignment. Generic motion clips do not replace device-specific contact authoring.

**Gate C:** a hand can reach a device-relative target without arm stretching, flipped elbows, obvious skin defects, or sliding planted feet.

## 9. Stage D — Reusable human motion and sequence authoring

Implement a small action library: `reach`, `pregrasp`, `grasp`, `release`, `press`, `pull`, `push`, `rotate`, `pick_place`, and `look_at`. Build only primitives needed by the first two demonstrations; add regrasping or insertion when a selected sequence requires them.

Each primitive specifies the acting hand, target anchor, start conditions, nominal duration, finger template, interaction mechanism, and completion condition. The scheduler must serialize conflicting use of the same hand or object while allowing uncomplicated supporting-hand/head motion.

A manipulation should visibly progress through **approach → finger alignment → contact/grasp → operation → release → retreat**. Use smooth, bounded trajectories with short settling intervals. Do not snap the wrist or object to an anchor. Maintain quaternion continuity and avoid interpolation that overshoots into the device.

IK solves the arm posture from the hand target; it does not automatically solve balance, collision avoidance, or natural timing. Check shoulder posture, elbow bend direction, wrist rotation, head gaze, and supporting-hand behavior. Plant feet unless a properly authored step is required. Do not glide the root while feet remain fixed.

The following is an interface contract, not a prevalidated motion recipe:

```yaml
sequence_id: printer_use
seed: 37
steps:
  - id: open_tray
    action: pull
    hand: right
    target: tray_handle
    duration_s: 3.0
    mechanism: assisted_grasp
    completion: tray_open
  - id: close_tray
    action: push
    hand: right
    target: tray_front
    duration_s: 2.5
    mechanism: contact_dynamics
    completion: tray_closed
```

The final sequence must include all intermediate actions; the excerpt above is deliberately incomplete. Resolve model-specific target values from the asset audit, not copied coordinates.

### Assistance is allowed, but must be visible in the record

An assisted grasp can maintain the object’s hand-relative transform during transport. Enable it only after visible alignment and finger closure; preserve the object’s world pose when changing parent/constraint state. On release, preserve pose and transfer an appropriate velocity or place the object onto an explicit support. Do not introduce a transform jump.

Do not call this a frictional grasp. Record constraint activation, deactivation, affected bodies, and any collision exclusions. Avoid global collision disabling. For two-handed manipulation, use one object-motion owner and a supporting-hand constraint; do not let two independent controllers fight over the same object.

## 10. Stage E — Selective physics with honest mechanism labels

The default result is a **hybrid: a kinematic human, selected contact-driven device motion, assisted grasps where needed, and illustrative internal device effects**. Full-body balance, muscles, real heat transfer, optics, and paper mechanics are not required.

Use these mechanism labels consistently in configuration, traces, validation, and the website:

| Label | Meaning |
|---|---|
| `kinematic` | Motion is directly authored or solved from targets |
| `assisted_grasp` | An explicit attachment/constraint carries or guides an object |
| `contact_dynamics` | The receiving device part responds to simulated contact, not a prescribed pose track |
| `device_motor` | A modeled actuator drives an internal device part |
| `illustrative_effect` | An authored light, display, liquid, paper, or other functional visual effect |

A prescribed moving hand can drive a dynamic button through contact. That is **contact-driven device motion with a kinematic hand**, not evidence of finite human strength or full human dynamics. A force-limited articulated proxy may be added, but only claim it when actually implemented and tested.

### 10.1 Required contact interaction

For each device, implement one modest interaction in the actual scene: for example, fingertip depression of a spring-loaded button, or a palm pushing a sliding tray. It must be visible in the complete sequence, not only in an unrelated test scene.

Define the receiving part’s inertia, joint range, resistance/spring/damping, collision geometry, and hand/fingertip proxy. Use realistic-looking scale and tune for stable numerical behavior, while documenting assumed parameters. The measured joint/contact result must drive the visible device response.

During a `contact_dynamics` interval, do not write that device joint’s pose from the timeline, attach it to the hand, apply a hidden force to make it succeed, or replace its measured motion during rendering. Scripted end-state events must not make a failed contact test appear successful.

### 10.2 Single-writer rule

Give every pose/signal channel one owner at each time. The sequence author owns authored body targets; MuJoCo owns the chosen dynamic device coordinates; the functional-effects layer owns labeled lights/displays. Record ownership switches explicitly, with continuous position/orientation and compatible velocity.

For a grasped door that is difficult to pull through contact, use and disclose an assisted mechanism instead of falsely reporting contact-only opening. Do not silently downgrade the required contact segment; an unresolved segment remains a blocker for claiming full completion.

### 10.3 Negative control and release checks

Replay the contact test from the same initial state with the hand moved clear of the receiving part. The expected mechanically induced response must disappear. The comparison must not merely disable a success flag. Record both state histories and measured outcomes.

Also inspect contact release: the hand separates, contact count falls appropriately, and the device settles or returns according to the modeled mechanism. Report unintended penetrations, unstable motion, and external constraints. These are in-simulation checks, not a real-world certification.

**Gate D:** both the positive and negative-control results match the modeled causal explanation, and the interaction remains visually correct with the production human mesh.

## 11. Stage F — Record, integrate, and bake one authoritative run

Separate motion targets from realized state. Use one reproducible run per sequence, then render all cameras from that saved result. Do not independently simulate each camera view.

Suggested starting rates are 600 Hz physics, 100 Hz control, and 30 fps video: 20 physics steps per image and six per control update. These are project defaults, not engine requirements. Adjust if needed for stability and record the actual values. Keep simulation time independent of render wall-clock time.

A practical execution loop is: evaluate the current motion target, update the authorized hand boundary/control, step the dynamic scene, read measured part/hand state, resolve completion events, and copy the state into the trace. MuJoCo exposes mutable state arrays, so logging must make copies rather than retaining views [S3].

The Blender integration must reconstruct the same contact geometry. For kinematic hand proxies, export them from the human’s evaluated poses; for dynamically realized hand proxies, constrain the rendered hand to the realized poses. Validate both directions at selected frames. A physics sphere several centimeters away from the visible fingertip does not establish visible finger contact.

If a correction changes an interaction trajectory, regenerate and validate the run. Do not smooth away contact failures only in the rendered video.

### Required run records

| Artifact | Contents |
|---|---|
| `manifest.json` | IDs, schema version, seed, versions, asset hashes, mechanism summary, timing, camera IDs, limitations |
| `trajectory.npz` | Explicit timestamps; body/part transforms; hand/finger state; any dynamic joint state |
| `trajectory_schema.json` | Array names/shapes, entity ordering, units, reference frames, quaternion order |
| `events.jsonl` | Actual action starts/completions, grasp changes, button activations, effects, and failures |
| `physics/` | Executed model, controls, actual states, contacts, and positive/negative-control evidence |
| `scene.blend` | Baked production scene with dependency paths handled according to asset permissions |

Store high-frequency physics separately from compact browser data. Record full evidence locally; do not require the webpage to load hundreds of megabytes of arrays. For the frontend, use explicit timestamped samples and binary-search/nearest-sample lookup rather than assuming every action occupies the same number of samples.

Use frame zero at simulation time zero, and define sample times precisely as `frame_index / fps`. Record the last sample time and the encoded duration separately. No hidden intros, omitted actions, speed changes, or camera-specific time offsets. Any optional edited highlight must be labeled separately from the uncut run.

## 12. Stage G — Render actual production videos

### 12.1 Camera and scene design

The external camera must show a clothed, connected human body and enough of the environment to judge posture and support. The first-person camera must sit near the avatar’s eyes/head with a plausible view of its own hands and the device. Avoid simply relabeling an external camera as first-person.

The detail camera should show the active fingers and control surface. It may follow a restrained, authored path, but it must not cut away to hide the operation. Prefer a fixed or slowly moving external camera. Keep one continuous external take for each complete sequence.

Use readable materials, soft lighting, visible contact shadows, coherent device detail, and an uncluttered workstation. Avoid excessive blur, aggressive camera shake, dark surfaces that hide fingers, or depth of field that makes controls unreadable. Keep target surfaces in view, including at contact and release.

Inspect head-camera clipping. A documented camera-only visibility adjustment to the interior of the avatar’s head may be used; do not delete the hands/body or alter physics to obtain a cleaner view.

### 12.2 Preview before expensive rendering

First render selected stills and the 10–15 second interaction at preview quality. Review a continuous low-resolution video, not just attractive keyframes. Then render complete sequences in preview mode and fix defects before the final pass.

| Profile | Suggested output |
|---|---|
| Diagnostic | Contact proxies, coordinates, and frame IDs; not used as final beauty video |
| Preview | 960×540 or 1280×720, low samples, enough frames to review motion |
| Final | 1920×1080, constant 30 fps, quality selected by measured performance |

Use Blender’s installed render engines and verified backend. A good EEVEE result is acceptable; Cycles is optional when its cost improves the result. Do not install a second rendering ecosystem for this release.

### 12.3 Frames, encoding, and verification

Render numbered image sequences so frames can resume after interruption. Use filenames whose numbers match the recorded frame map. Encode actual frames to H.264 MP4 with a widely playable pixel format and front-loaded MP4 metadata; FFmpeg documents image sequences and MP4 muxing options [S9]. Verify the encoder exists on the machine.

```bash
# Example command to execute only after the referenced frames actually exist.
ffmpeg -framerate 30 -start_number 0 -i frame_%06d.png \
  -c:v libx264 -crf 18 -pix_fmt yuv420p -movflags +faststart external.mp4
```

Run ffprobe and a decode check for each output. Confirm dimensions, constant frame rate, frame count, duration, and visible motion. Generate posters from the actual finished clips. No fake thumbnails, stock videos, generative-video replacement, or repeated still frames. Audio is optional; do not add unsourced sound effects or narration as a requirement.

## 13. Stage H — Validation and visual review

Use numerical checks **and** rendered-image review. The absence of Python errors is not a visual-quality test. Keep the criteria tied to measurable evidence and identify unchecked geometry.

### 13.1 Automated checks

Check transform finiteness, quaternion normalization, constant bone lengths, configured joint limits, target reachability, planted-foot movement, unauthorized trajectory discontinuities, grasp/release continuity, and device pose consistency between physics and Blender.

Inspect contact penetration using named collision pairs and declared tolerances. Record the measured maximum and the frame/time of the worst event. Check the visible finger surface as well as the simplified collider at contact frames. Exact full-skin intersection analysis is not assumed; report the method, proxy coverage, and remaining uncertainty.

Suggested initial **project** thresholds—not biomechanics standards—are: wrist-to-target error up to 5 mm during intended holds, planted-foot displacement up to 10 mm during a declared planted phase, and fingertip-to-physics-surface discrepancy up to 2 mm for a small-button test. Tune thresholds for actual scale and geometry before evaluating; do not silently loosen them after a failure. Penetration limits must be explicitly set per interaction so a tolerance cannot exceed the feature’s relevant clearance or travel.

Add negative tests for incorrect quaternion order, a missing movable part, a missing texture, a missing frame, a nonexistent media link, and a no-contact button/tray test. Validation must fail when its test fixture is broken.

### 13.2 Required visual review

Render contact sheets at every action boundary and denser samples around manipulation. Watch each complete preview for arm stretching, elbow flips, foot sliding, frozen fingers, interpenetration, floating props, object jumps, unreadable controls, and device changes before the hand acts.

Create a defect record containing time, camera, image/video evidence, severity, cause, fix, and retest result. Review the fixed section in motion. Keep an uncut external video available; do not “fix” a problem by changing only the camera or hiding it with a transition.

Do not claim that every frame was visually reviewed when only sparse frames were inspected. Record actual review coverage and whether the reviewer was a human or the coding agent.

### 13.3 Evidence schema

```json
{
  "schema_version": "1.0",
  "run_id": "printer_use_seed37",
  "status": "pending",
  "visual_review": {"status": "pending", "reviewer": null},
  "owner_review": "pending",
  "checks": [
    {
      "name": "fingertip_surface_alignment",
      "status": "not_run",
      "value": null,
      "unit": "m",
      "threshold": 0.002,
      "method": null,
      "evidence": []
    }
  ],
  "limitations": ["Kinematic body; no whole-body balance simulation."]
}
```

Populate this from executed checks. Missing metrics remain `null`/`not_run`, never zero or pass. Separate content quality, numerical validity, and owner review. No fabricated quality percentages, force plots, or “verified physics” badges.

## 14. Stage I — Build the final HTML gallery

### 14.1 Visual design

Create a polished, restrained page titled **Human / Device Operations**. Use a dark neutral background, light text, a muted green or teal accent, large video areas, and compact captions. Take inspiration from the reference gallery’s clear video-led presentation without copying its identity or text [S1].

The first screen should present the work and a real playable demonstration—not a dashboard of invented statistics. Use real rendered posters only. All public text must be English.

Recommended structure:

| Page region | Required content |
|---|---|
| Header | Project name, concise navigation to demonstrations, methods, and reproducibility |
| Introduction | One-sentence purpose and a clear “Rendered 3D simulation” statement |
| Device selection | Microwave and printer cards with real posters and factual status |
| Viewer | Large primary view, selectable external/ego/detail views, optional synchronized comparison |
| Controls | Play/pause, seek, speed, restart, fullscreen, and operation chapter buttons |
| Run information | Device, duration, resolution, seed/run ID, mechanisms, and review status |
| Inspection | Current operation and relevant recorded device variables; no invented force values |
| Methods | Asset → human motion → selected physics → recorded trajectory → rendering |
| Evidence | Check results, limitations, selected contact-test comparisons, and actual local downloads |
| Credits | Asset provenance, license attribution, tool versions, and reproduction commands |

Avoid a huge control table by default. Keep advanced traces and implementation details in expandable sections. The video should remain the primary content.

### 14.2 Functional behavior

Use native HTML video elements. Default to paused, normal-speed playback. Use `controls`, `playsinline`, real posters, and conservative preloading. Handle media errors and play-promise rejections without leaving a false “playing” state.

For comparison, designate one master video. On play/pause, seek, rate change, or episode change, update the other visible players. Pause the group if buffering prevents meaningful synchronization. Measure and correct drift without creating seek-event loops. A starting browser QA target is less than 80 ms drift after settling; report tested behavior rather than claiming hard real-time synchronization.

Use `requestVideoFrameCallback` when supported, with an appropriate fallback [S10]. Switching cameras should preserve episode time. Chapter buttons seek all active views to an actual recorded operation start. Small frame-step controls may use the nominal video frame interval, but do not claim frame-exact browser seeking; provide exported stills for precise inspection when needed.

All camera clips for a run must reference the same trajectory hash and frame-time map. A hidden video must not continue consuming unnecessary decode resources.

### 14.3 Static, portable implementation

Keep `index.html`, `styles.css`, and `app.js` framework-free unless an existing project dependency materially simplifies implementation. No analytics, login, external fonts, CDN dependency, or server-only functionality.

Embed compact, sanitized episode metadata into the generated page at build time, or load it through a classic local JavaScript file. Do not make basic local playback depend on `fetch()` of JSON under `file://`. Also include readable JSON files for download. Escape embedded data and write text through safe DOM APIs rather than injecting untrusted HTML.

Use relative paths so the site works at a repository subpath. Test the extracted package through a local HTTP server and by direct file opening in at least one supported browser. If a browser restricts a local feature, show the exact local-server instruction instead of a blank viewer. The deployment target is static hosting; GitHub Pages publishes static site files [S11].

Only completed media goes into the public episode list. An unfinished second episode must appear as a clearly labeled draft/status note or remain excluded; it must not contain a fake play button. Do not let a draft gallery be reported as the completed two-device deliverable.

## 15. CLI and reproducibility contract

Implement the following commands as project interfaces; they are not pre-existing commands supplied by a third-party package:

```bash
python -m device_video doctor
python -m device_video assets audit
python -m device_video build --sequence microwave_use
python -m device_video run --sequence microwave_use --seed 37
python -m device_video render --run <run_id> --profile preview --views all
python -m device_video validate --run <run_id>
python -m device_video render --run <run_id> --profile final --views all --resume
python -m device_video site build
python -m device_video site check
python -m device_video package
python -m device_video serve --port 8000
```

Support `all --profile preview` for the complete pipeline and a bounded `--max-frames`/frame-range preview. Full-resolution work should follow the preview gate, not occur as an accidental installation side effect. Record subprocess commands, exit codes, output locations, and elapsed times.

Implement configuration validation, actionable error messages, nonzero exit codes for failure, stable run IDs or run directories, and content-based invalidation of stale outputs. Do not reuse old videos after a changed trajectory simply because the filenames exist. Source/config/asset changes must propagate through the necessary dependent stages.

Use a Blender subprocess pattern such as the following, adapting verified flags for the installed version [S2]:

```bash
blender --background --disable-autoexec --python-exit-code 1 \
  --python blender/render_run.py -- --run-dir runs/<run_id> --profile preview
```

These commands must work from the documented repository root after the recorded setup. README setup must distinguish downloadable dependencies from assets that the user must acquire separately.

Reproducibility means the same recorded run can be replayed and rendered consistently, and re-simulation agrees within documented tolerances on a supported setup. Do not promise byte-identical videos across different render hardware. Use hashes to identify exact existing files, not as a substitute for correctness checks.

## 16. Packaging and optional deployment

Create `dist/human-device-gallery.zip` containing the static site, finished MP4s/posters, permitted compact evidence, attribution, and a small serving README. The package must work after extraction without the original project’s absolute paths.

Separately retain source/configuration, run records, and an appropriate reproduction bundle. Do not pack restricted source models or licensed character files into a public ZIP without permission. When redistribution is unavailable, provide legitimate acquisition instructions and a machine-readable manifest instead.

Public deployment is optional until a destination is authorized. Do not guess the repository or overwrite the owner’s current GitHub Pages site. Check current hosting limits and verify real video playback after any authorized deployment; static-hosting limits are not a license to commit giant raw renders [S11].

The final implementation handoff must include the actual path to `site/index.html`, the site ZIP, the exact run and preview commands, both demonstrations’ status, the published URL only if deployment succeeded, and any remaining blockers. Never invent a public URL or describe a local page as already published.

## 17. Milestones and execution order

| Milestone | Evidence required to proceed |
|---|---|
| M0 — Toolchain | Real rendered frame, short encoded clip, real MuJoCo trace, environment report |
| M1 — Assets | Imported clothed human, working device parts, provenance, range-of-motion images |
| M2 — Representative interaction | Continuous 10–15 second production-asset preview with contact and release |
| M3 — First full device | Complete multi-view preview and passing applicable checks |
| M4 — Second category | Complete second device, with shared rig/primitives and explicit asset adaptation |
| M5 — Final media | Six verified final videos, actual posters, trace-linked chapters, contact evidence |
| M6 — Gallery and package | Working static page, functional browser tests, extracted-package test, truthful handoff |

Do not spend most of the effort styling M6 before M2 works. Parallelize only independent work. Share the selected rig, coordinate convention, and state schema before separate modules are implemented.

If an asset or technical issue blocks a milestone, record what was attempted, the actual error or frame evidence, and the smallest practical next step. Continue independent work when possible. A partial delivery is acceptable only when explicitly identified as partial—not by quietly reducing acceptance criteria.

## 18. Final acceptance checklist

The project is ready as a technical review candidate only when all of the following are true:

- Two distinct complete device sequences exist, including one non-kitchen device, and each shows a connected articulated human.
- External, first-person, and detail videos are actual renders of the same saved run, play at the declared speed, and contain no hidden temporal edits.
- Hands visibly approach, manipulate, and release; there are no unresolved severe penetration, stretching, floating-object, or foot-sliding defects in reviewed footage.
- Each device includes a real contact-driven interval and an executed negative control. Authored motion, attachments, motors, and illustrative effects are labeled accurately.
- The physics–render mapping, asset provenance, mechanism assumptions, numerical checks, visual-review coverage, and unresolved limitations are recorded.
- The gallery loads real local media; selection, seeking, chapter navigation, camera switching, speed, and comparison controls work.
- Automated website checks catch broken media and missing files; actual browser playback has been tested, not merely mocked.
- The static ZIP has been extracted into a fresh directory and tested; reproduction commands and dependency/asset prerequisites are documented.
- Public content contains no secrets, unauthorized source assets, invented results, or unapproved deployment changes.
- Owner approval remains accurately marked. A technical review candidate is not automatically owner-approved or validated for real-world device operation.

## 19. Copy-ready instruction to start implementation

```text
Read IMPLEMENTATION.md completely and implement the project it specifies.

Build the actual human–device 3D video-generation pipeline and the final static
HTML video gallery. Do not reinterpret it as an AI project, a paper reproduction,
a robot demonstration, a web-only mockup, or a generative-video task.

Begin by inspecting the repository and execution environment. Save a brief plan
and then execute the preflight and asset audit. Use Blender, Python, selected
MuJoCo contact simulation, FFmpeg, and a simple static frontend. The default
scope is microwave and desktop-printer operation, with a clothed, articulated
human and synchronized external, first-person, and hand-detail views.

Run your code, inspect rendered output, fix defects, and maintain STATUS.md.
Do not stop after creating scripts or an empty page. First produce the short
representative interaction using real intended assets; then expand it into the
complete two-device sequences and package site/index.html with actual media.

Use freely accessible assets when suitable. Ask only for genuinely necessary
access, purchase, compute, scope-substitution, or publication decisions. Do not
invent unavailable assets, rendered videos, validation results, or approvals.
Keep mechanism labels and limitations honest. If blocked, provide concrete
evidence and the smallest actionable unblock while continuing independent work.
```

## 20. Technical references and boundaries

These references identify source capabilities or candidate assets. They do not imply that an integration, downloaded asset, license permission, or production-quality result has already been verified. Recheck the relevant official documentation for the installed versions. All numerical thresholds, initial device choices, workflow stages, and acceptance criteria in this document are proposed project decisions.

**[S1] Reference gallery and hand experiments.** Visual/method reference only; inspect the actual pages and distinguish archived prototypes from current results. Do not copy their footage or claim their validation as this project’s evidence.  
https://hellomuffin.github.io/assembly-video-gallery/index.html?v=1e7a274  
https://hellomuffin.github.io/assembly-video-gallery/hands/index.html

**[S2] Blender command-line documentation.** Background rendering and invocation/argument behavior. Resolve API details against the installed Blender build.  
https://docs.blender.org/manual/en/latest/advanced/command_line/arguments.html  
https://docs.blender.org/manual/en/latest/advanced/command_line/render.html

**[S3] MuJoCo Python documentation.** Installation, native bindings, state access, and explicit copying of mutable state when recording.  
https://mujoco.readthedocs.io/en/stable/python.html

**[S4] MuJoCo modeling guide.** MJCF hierarchy, coordinate conventions, joints, contact/constraint settings, and their modeling limitations.  
https://mujoco.readthedocs.io/en/stable/modeling.html

**[S5] RoboCasa fixture catalogue.** Candidate articulated kitchen devices, including microwaves. Inspect the specific downloaded asset before committing to its operation.  
https://robocasa.ai/docs/build/html/assets/fixtures.html

**[S6] MakeHuman Community / MPFB documentation.** Candidate human-character creation and rigging workflow. Check add-on and individual asset conditions separately.  
https://static.makehumancommunity.org/mpfb/docs.html

**[S7] PartNet-Mobility official dataset page.** Optional articulated assets; access requirements and permitted uses must be respected.  
https://huggingface.co/datasets/sapien-sim/PartNetMobility

**[S8] MyoSuite model documentation.** Optional anatomical-hand starting point; not a required whole-body muscle simulation.  
https://myosuite.readthedocs.io/en/latest/suite.html

**[S9] FFmpeg formats documentation.** Image-sequence input and MP4 output configuration.  
https://ffmpeg.org/ffmpeg-formats.html

**[S10] MDN video-frame callback documentation.** Browser frame callbacks and support/behavior to verify during playback implementation.  
https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback

**[S11] GitHub Pages documentation.** Static-site behavior and current hosting limits; optional deployment only.  
https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages  
https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits
