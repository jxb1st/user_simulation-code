# Human Device Simulation Action Space Redesign

Date: October 14, 2026. Status: Design proposal. Based on the current `PROJECT_SUMMARY.md`, the Interactive Visual Gym paper, and the mentor's guidance on action families.

This proposal defines the model-facing action space as **parameterized semantic action families**. Each family describes an operation, while its arguments specify the object, destination, or amount involved. For example, opening a microwave door to different fractions uses one `set_opening` family with different values. Pouring 1/4 cup and 2/5 cup of water uses one `pour` family.

The existing 12 motion primitives, 100 Hz trajectory compiler, Blender human animation, MuJoCo button validation, and mechanism labels remain the execution foundation. The new work focuses on the semantic interface, grounding, argument validation, and environment state updates. The initial implementation prioritizes doors, knobs, buttons, and object relocation. Pouring a specified volume requires additional container state and execution support.

## 1 Changes to the current design

The current system already has primitives with numerical parameters and produces continuous trajectories. The central issue is the abstraction exposed to the model: these interfaces primarily serve animation authoring and execution, requiring the model to know many internal details.

| Current interface | Proposed model interface | Executor responsibility |
| --- | --- | --- |
| Specify an anchor name from the adapter | Describe "the button at the top left of the panel" or "the cup nearest to me" | Resolve objects, parts, and interaction anchors |
| Specify `part`, `grip`, `to`, and hand movements | Request "open the microwave door to 60%" | Select the hand, grasp, joint target, and motion phases |
| Specify a knob angle in radians | Request "set the front-left cooking zone to level 5" | Look up control semantics, calibration, and supported values |
| Author `reach → pregrasp → rotate → release` | Request one control adjustment | Generate the necessary steps from the current hand state |
| Directly assign `display` and `effects` in an action | Request a button press, door movement, or setting change | Generate displays and effects from execution results and device state |

Instances of a family share argument definitions, validation rules, and execution logic. Changing the door, referring expression, or opening fraction can produce different bindings and trajectories without introducing a new action name or a separately authored video.

## 2 Definition of the proposed action space

A model action consists of:

```text
SemanticAction = family + arguments + optional execution preferences
```

For example, these requests belong to the same family:

```text
set_opening("the microwave door", opening=0.25)
set_opening("the door of the microwave on the left", opening=0.60)
set_opening("the door I just opened", opening=0.90)
```

Descriptions may vary, but they must resolve in the current scene and available history. `opening` is a numerical argument with a valid range. If the scene contains only one microwave, the second description still needs a valid spatial interpretation; the grounder must not obtain a match by simply ignoring "on the left."

The set of action families may be finite. The key requirement is to **avoid enumerating every complete target description and parameter combination as a separate action ID**, such as `open_door_25`, `open_door_60`, and `open_door_90`.

Arguments need not all be continuous. Door opening can be a numerical value within an interval; cooking-zone levels can be the discrete settings supported by the device; modes can be finite enumerations; and object references can be natural language. This is a **typed, parameterized action space constrained by the capabilities of the current environment**.

## 3 Relationship to Interactive Visual Gym

Section 3.1 of Interactive Visual Gym, on page 4, uses descriptions such as "the nearest pan" and "the pan on your left," which an LLM grounding module resolves to simulator objects. Table 16 and Appendix E.2, on page 24, provide actions such as `go to <visible obj/place>` and `put <obj> on/in <target>`, explicitly identifying angle-bracketed terms as arguments to be resolved.

This proposal follows that division of responsibility: the model expresses an operation and its arguments, the grounder resolves references, and the executor produces concrete controls. Existing internal IDs and anchors remain available to the execution system.

The mentor's examples of adding 1/4 cup or 2/5 cup of water additionally require quantity parameters. The supplied paper does not explicitly define such a water-volume interface; this proposal treats it as an extension for this project. The paper's CookSim also includes operations on the currently faced station with no additional object argument, so different families do not need identical argument structures.

## 4 System layers and model inputs

The action pipeline has three layers:

```text
Semantic action layer
"Move the cup nearest to me to the center of the tray"
        ↓ Reference resolution, argument normalization, precondition checks
Execution planning layer
Object IDs, grasp anchors, placement regions, hand, required primitive sequence
        ↓ Existing compiler and additional execution support
Control and validation layer
100 Hz targets → Blender / MuJoCo → Execution results and new observations
```

Semantic actions can be authored by a person or generated by a VLM. The initial implementation can validate the interface with manually authored semantic requests before connecting a model, keeping planning failures distinguishable from executor errors.

When a VLM is connected, its inputs include the task goal, available families and argument descriptions, current observations, public dialogue, remaining plan, and feedback from the previous action. The environment may also provide semantic descriptions of interactable objects and controls. Internal anchor names, skeletal parameters, and raw joint angles should not be required model output fields.

The project has three cameras. The initial model interface should explicitly use the first-person view, while the external and hand close-up views remain available for recording and quality checks. If the model receives full scene state, label the configuration `state_assisted`. Use a separate `visual_only` configuration when evaluating capabilities based on visual observations. The executor can always use full geometry and state for validity checks.

Each request should express a concrete operation. "Press Start" and "move the cup to the center of the tray" are actions; "make a latte" is a task for the user model to decompose. `set_control` should adjust the referenced control in its current mode. It should not silently perform an entire procedure that also switches modes, loads materials, and starts the device.

## 5 Proposed action families

The table below lists the proposed interfaces. Its implementation notes describe the required changes; they do not imply that these semantic interfaces already exist in the codebase.

| Family | Main arguments | Natural-language example | Existing execution support and required additions |
| --- | --- | --- | --- |
| `look_at` | `target: Ref` | Look at the leftmost knob | Reuse `look_at`; add target grounding. This changes gaze only and does not automatically provide an object-recognition result. |
| `press` | `target: ControlRef`; optional `hold: Duration` | Hold the button labeled Start for 0.4 seconds | Reuse approach, press, and release. For contact-simulated buttons, measured activation events drive state updates. |
| `set_opening` | `target: PartRef`; `opening: Fraction[0,1]` | Open the microwave door to 60% | Reuse `pregrasp` and `pull/push/rotate`; add open and closed endpoints and part semantics. |
| `set_control` | `target: ControlRef`; `value: Setting` | Set the front-left cooking zone to level 5 | Reuse rotation or button presses; add setting mappings, mode constraints, and device state. |
| `move_object` | `object: ObjectRef`; `destination: PlaceRef` | Move the cup nearest to me to the center of the tray | Reuse the complete `pick_place` primitive; add grounding for objects and placement regions. |
| `wait` | `duration: Duration` | Wait for 2.5 seconds | Reuse `idle`; advance any implemented environment timers during the wait. The model does not specify effects. |
| `pick_up` | `object: ObjectRef` | Pick up the cup on the right and keep holding it | Later extension: separate the pickup phase and maintain held-object state across actions. |
| `place` | `object: HeldObjectRef`; `destination: PlaceRef` | Put the cup in my hand back on the counter | Later extension: transport, lower, and release an object that is already held. |
| `pour` | `source: HeldContainerRef`; `destination: ContainerRef`; `quantity: Volume` | Pour 2/5 cup of water from the kettle in my hand into the pot | Later extension: add a liquid-volume ledger, capacity constraints, a pouring trajectory, and result records. The source container remains held afterward. |

`move_object` performs a complete relocation and can directly reuse the existing `pick_place` primitive. In contrast, `pick_up` and `place` allow other operations between pickup and placement. They require persistent held-object state; renaming existing primitives is not sufficient to claim support.

`go_to` is outside the initial implementation. The current character has fixed feet, and torso leaning only addresses local reaching. Supporting requests such as “go to the nearest door” will require body movement, stance and path checks, and the corresponding motion and mechanism annotations.

## 6 What grounding should resolve

Grounding outputs should distinguish three categories: **object instances, manipulable parts, and placement regions**. For example, “the cup,” “the microwave door,” and “the center of the tray” belong to these categories, respectively. They should not all be reduced to untyped anchor names.

The following illustrates a model request. These fields define a proposed interface, not an existing code API:

```yaml
family: move_object
arguments:
  object:
    description: "the cup nearest to me"
    reference_frame: actor
  destination:
    description: "the center of the coffee machine's drip tray"
    relation: on
```

The grounder first filters by semantic type and attributes, then resolves spatial relations and returns concrete object or region IDs. The executor subsequently selects valid grasp and contact locations from the adapter. The action log stores the original description, candidate objects, final binding, and reference frame so that failures can be traced to the relevant stage.

Spatial expressions require explicit conventions:

| Description | Initial convention |
| --- | --- |
| “the top-left corner of the image” | Use two-dimensional positions in the first-person image at the time of the request; record the camera and timestamp. |
| “the front-left of the device” | Use the device's declared front, left, and right directions rather than assuming particular signs in world coordinates. |
| “nearest to me” | Initially, rank objects by the Euclidean distance between the ground-plane projections of the character root and the object's bounding-box center. Log the distance rule and tie tolerance. |
| “the cup next to the pot” | Resolve the pot first, then resolve the cup using its relative position. |
| “the cup from just now” | Use the recorded identity of the interaction object, while checking that it still exists and remains actionable. |
| “the center of the tray” | Resolve a placement region in the tray's local frame, then calculate the relation between the object's base and the supporting surface. |

The same phrase can bind to different objects in different scenes, and multiple descriptions can identify the same object. The initial implementation must not replace the entire grounding process with a small fixed dictionary of phrases mapped to anchors. Existing name aliases can help with recognition, but spatial relations must be evaluated against the current scene.

If multiple candidates satisfy the description equally well, return `ambiguous_reference`; if none match, return `target_not_found`. If the target is identified but cannot be reached, return `unreachable`. Do not silently replace “the nearest cup” with “the second-nearest cup that is easier to grasp.” In `visual_only` mode, also check that the target is supported by the available observations or permitted memory.

The initial implementation may support only a finite set of measured placement regions, with additional regions introduced through adapter extensions. Position arguments such as “3 cm to the left” should be exposed only after region geometry, supported placement poses, and path checks have been implemented. Allowing open-ended natural-language descriptions does not guarantee that every description is executable.

## 7 Defining numerical arguments

Numerical fields need a type, unit, range, and device resolution. Preserve the user's original expression alongside its normalized value.

| Argument type | Example expressions | Normalization and constraints |
| --- | --- | --- |
| Opening | 60%, 0.6, halfway open | Convert to an opening fraction in `[0,1]`, using the part's declared open and closed endpoints. |
| Time | 0.4 seconds, two and a half minutes | Convert to seconds; distinguish press duration, wait duration, and a device's time setting. |
| Control setting | level 5, off, 400°F | Parse according to the target control's type; check the current mode, allowed values, and resolution. |
| Volume | 1/4 cup, 2/5 cup, 80 mL | Parse fractions and units, then convert to a common volume unit; execution requires the `pour` capability. |
| Relative position | 3 cm to the left | Require a directional reference frame and an available placement region; expose this only once the necessary capabilities exist. |

“1/4 cup” is a volume, “pour out 1/4 of the current water” is a fraction of the source container's contents, and “fill to 1/4 of capacity” specifies a target final state. These should not share an unexplained `proportion` field. The initial `pour` implementation should support absolute volume; fractions of contents and target fill levels can be added later as explicit extensions.

The demonstration configuration in this proposal uses `1 cup = 240 mL`. This is a project convention that must be recorded in the configuration, not a universal definition of a cup. Under this convention, `1/4 cup = 60 mL` and `2/5 cup = 96 mL`. The parser should support fractional expressions rather than accepting only a predefined list of quantities.

Device capabilities still constrain valid requests. If a knob supports integer levels only, a request for `level 5.3` should return `unsupported_setting`, or report both the requested and achieved values when an explicit quantization policy is enabled. It must not silently round the value. Requests for a door opening outside `[0,1]`, a negative duration, or a pouring volume greater than the available contents should be explicitly rejected.

## 8 Three complete examples

### Example 1 Open the microwave door to 60%

```yaml
family: set_opening
arguments:
  target:
    description: "the microwave door"
  opening: 0.6
```

Execution proceeds as follows:

1. Bind the description to the microwave door part, and read its current joint state, open and closed endpoints, and handle anchor.
2. Check the character's stance, hand occupancy, and existing reachability constraints; add checks for this part's opening path and clearance from the body.
3. Compute the joint target using the part's mapping. For a simple hinge, use `q_target = q_closed + 0.6 × (q_open − q_closed)`. The adapter must declare `q_open` and `q_closed`; they must not simply be assumed to equal the joint's upper and lower limits.
4. Automatically generate the required `reach/pregrasp → pull or rotate → release/retreat` sequence and invoke the existing compiler.
5. Record the achieved opening from the joint state after execution. Door motion remains labeled `assisted_grasp`.

Changing the argument to `0.25` or `0.9` still invokes the same procedure. Changing the target to an oven door requires checking support in that device and scene. The current summary already identifies a clearance problem for the oven door at the existing stance, so equivalent executability cannot be assumed.

### Example 2 Set the front-left cooking zone to level 5

```yaml
family: set_control
arguments:
  target:
    description: "the knob controlling the front-left cooking zone"
    reference_frame: device
  value:
    kind: level
    value: 5
```

The grounder identifies the knob through the semantic relation of which cooking zone it controls, rather than simply selecting the leftmost knob in the image. The adapter declares the levels allowed by this control and the joint position corresponding to each level.

The executor checks the current state, converts `level=5` to a calibrated joint target, and generates `pregrasp → rotate → release`. After completion, it updates the logical level; display and glow effects are generated from that state.

The current summary establishes that knob motion and authored displays can be rendered, but it does not specify a general level-to-angle interface. This example requires that mapping to be added. The logical level, knob angle, and display must agree. Setting level 5 does not mean that pot heating or water boiling has been simulated.

### Example 3 Pour 2/5 cup of water from a kettle into a pot

This example requires future capabilities, including a liquid source container, capacity, and initial water volume. The jug in the current coffee scene and the pot in the range scene are not automatically part of the same scene.

The contract is explicit: the source container for `pour` must already be held. On completion, it is returned to an upright orientation and remains held by the same hand; it is not automatically put down. If the kettle has not yet been picked up, the complete plan is `pick_up(kettle) → pour(kettle, pot, 2/5 cup) → place(kettle, original placement region)`. The original placement region is recorded at pickup. The request below shows the middle `pour` action.

```yaml
family: pour
arguments:
  source:
    description: "the kettle in my hand"
  destination:
    description: "the pot on the front-left cooking zone"
  quantity:
    value: "2/5"
    unit: cup
```

In an explicitly configured demonstration scene, assume that the kettle initially contains `200 mL`, the pot contains `50 mL`, the pot's capacity is `300 mL`, and the configuration uses the `240 mL/cup` convention defined above:

```text
Requested transfer: 2/5 × 240 = 96 mL
Water remaining in the kettle: 200 − 96 = 104 mL
Final volume in the pot: 50 + 96 = 146 mL
```

The executor first checks that the source container is held by the current character, the kettle contains at least 96 mL, the pot has sufficient remaining capacity, and a valid pouring pose can be reached. It then moves the held container, pours, and returns the container upright, recording the actual transferred volume and final held-object state. If the operation is interrupted, it preserves the volume already transferred and the actual pose for subsequent actions.

The initial implementation can use a **symbolic volume ledger with a procedural pouring animation**. Define a reproducible transfer progression for this execution mode, ensuring that the source volume decreases by the same amount that the destination volume increases. Record the provenance of motion, liquid visuals, and ledger updates separately. The ledger is a logical simulation, not a quantity obtained from a MuJoCo fluid solver. The existing `steam` effect is likewise not evidence that liquid transfer occurred.

Changing the request to `1/4 cup` changes only the parsed quantity. The same `pour` procedure is used, without writing a separate action script.

## 9 Action results and environment state

An action must expose success, rejection, failure, or partial completion with interpretable results so the model can continue from what actually happened. First, retain a complete internal execution record:

```yaml
status: succeeded  # or rejected / partial / failed
requested_action: ...
grounded_arguments: ...
requested_values: ...
achieved_values: ...
state_changes: ...
feedback: ...
execution_trace: ...
```

This record supports auditing, evaluation, and reproduction; it is not automatically returned to the model in full. The model receives new observations and public feedback determined by its input mode. `state_assisted` may expose explicitly declared state fields. `visual_only` receives observations and the agreed execution feedback, without additional internal IDs, complete candidate sets, hidden device state, or exact liquid quantities unavailable from observation. Ground-truth values such as the transferred 96 mL can support internal evaluation without automatically becoming visual-model inputs.

`rejected` means a problem was detected before execution, such as an unresolved reference, invalid argument, or unreachable target. The world remains unchanged. For `partial` or a failure during execution, preserve the motion and state changes that have already occurred. Already-poured water and an already-opened door must not simply revert to their initial states.

The current action YAML can directly specify `display` and `effects`, which supports reproducing authored videos. In the proposed semantic mode, effects should follow state:

```text
Measured button activation / Executed knob movement
        ↓
Device logic state update
        ↓
Display text, lights, and other implemented effects
```

For example, a press that fails to reach the activation condition must not start the device merely because the requested action was "press Start." The current physics stage runs after compilation, so related state changes remain predictions until validation results are available. Validate and commit state at action boundaries, or reconcile an offline plan against execution results; do not treat the entire planned script as already successful.

Each device needs only the logic required by the supported tasks. Record temperature settings separately from actual temperature, a print-start event separately from a physical printing process, and visible steam separately from boiling. Preserve the stated limits of device logic, `device_motor`, and `illustrative_effect` mechanisms.

Existing recorded tasks can continue to use primitive configurations for reproduction. The semantic mode derives outcomes from state and links each request to the existing `events.jsonl`, trajectories, and mechanism labels.

## 10 Changes to the existing implementation

| Module | Required changes |
| --- | --- |
| Family definitions | Add argument schemas, types, preconditions, result formats, and required device capabilities |
| Scene and adapter semantic metadata | Add categories, visible labels, object relationships, device reference directions, open and closed endpoints, control domains, and supported placement regions; link these to measured geometry and anchors |
| Grounder | Bind language references to objects, parts, or regions; check spatial relations; report ambiguity and failure reasons |
| Argument parser | Parse fractions, units, opening fractions, levels, and durations; validate ranges and device resolution |
| Action expander | Generate the primitive sequence required by the current state, selecting the hand, grip, anchors, and motion configuration |
| Device logic state | Update modes, settings, and displays from validated button events and joint movements; separately declare support for held-object state and liquid accounting |
| Logging and validation | Record semantic requests, grounding, normalized values, primitive sequences, measured events, and actual state changes |

Generate semantic metadata from measured assets and device configurations where possible. If a placement region such as "under the outlet" is absent from an adapter, define and measure it explicitly. Do not assume an invented anchor ID already exists.

The model normally specifies targets, values, and necessary preferences. The executor selects `depth_m`, `standoff_m`, `lift_m`, the specific grip, and `mechanism` from its configuration. Mechanism labels reflect how an action was actually executed and are not arbitrary model choices. Motion pacing through `duration_s` can use system defaults, while task-relevant durations such as how long to hold a button or wait remain semantic arguments.

## 11 Implementation order and acceptance criteria

Implement the design in the following order:

| Phase | Deliverable | Acceptance focus |
| --- | --- | --- |
| Phase 1 | `set_opening`, knob-based `set_control`, and `move_object`, initially using manually authored semantic requests | One family accepts different descriptions and valid values, producing verifiable motion |
| Phase 2 | Multi-object grounding tests, `press`, minimal device logic, and action feedback | Spatial references respond to scene changes; button results, settings, and displays agree |
| Phase 3 | VLM-generated semantic actions with execution and feedback at action boundaries | The model revises subsequent actions after failures or state changes; low-latency video streaming is not a prerequisite |
| Phase 4 | Persistent holding, container state, `pour`, and scenes with volume parameters | Quantity parsing, capacity and inventory checks, conservation, and partial-execution records work |

Retain the existing tests and regression checks for recorded tasks. Add acceptance checks for interface behavior:

1. **Parameter generalization.** Test multiple valid door-opening fractions, including a value absent from the examples, such as `0.37`. All use the same family, and final states follow the part mapping. Out-of-range values fail explicitly.
2. **Reference generalization.** Test equivalent expressions absent from the examples. After swapping two candidate objects, "the cup nearest to me" should bind to the newly correct instance. Tied candidates produce ambiguity. A single-object scene cannot establish this behavior; add synthetic scene metadata or scenes with multiple instances.
3. **Values and units.** Validate fraction conversion against the explicit cup configuration. Time, volume, and control levels must not be interchangeable. Invalid levels are not silently rounded.
4. **Execution preconditions.** Insert necessary `pregrasp` steps automatically. Preserve existing same-hand exclusion, single-writer ownership, and reachability checks. The oven-door action must not pass before its clearance problem is resolved.
5. **Outcome validity.** Button activation comes from contact validation, and displays follow device logic. Failed actions must not directly produce their intended success effects.
6. **Liquid state.** Once `pour` is implemented, check inventory, capacity, conservation across source and destination, and the actual amount transferred before interruption. Completion of an animation is not sufficient evidence of transfer.
7. **Motion quality.** Reuse existing proxy checks and applicable MuJoCo positive and negative controls. Inspect keyframes for each new hand-object interaction to catch visually incorrect motion that passes numerical checks.
8. **Reproducibility.** Save scene versions, reference cameras and timestamps, grounding results, normalized arguments, and primitive expansions. Replaying these saved results should reproduce the trajectory; resampling a model is not assumed deterministic.

The first demonstration should show three small experiments: several opening fractions for one door, different spatial references for the same class of controls, and different valid destinations for one object. These demonstrate composition within an action family. Present volume-controlled pouring as executable only after Phase 4 is complete.

## 12 Replacement text for the project summary

The following text can replace the current summary's Action space description when presenting the redesign. Retain the proposed and planned wording until implementation is complete. Move the existing primitive table into a subsequent "Execution primitives" subsection.

### Proposed semantic action space

We propose a model-facing action space built from parameterized semantic action families. A family specifies an operation together with typed arguments, such as a natural-language target reference, an opening fraction, a control setting, or a destination relation. For example, opening a microwave door to 25%, 60%, or 90% uses the same `set_opening` family with different parameter values. Object descriptions and parameter combinations are not enumerated as separate action IDs.

A grounding layer resolves references such as "the nearest cup" or "the knob controlling the front-left zone" against the current scene and the declared reference frame. It returns bindings to concrete objects, parts, or placement regions. Arguments are normalized and checked against device capabilities and execution preconditions. Ambiguous, unsupported, and unreachable requests return explicit feedback.

The existing 12 motion primitives remain the execution layer. A semantic action is expanded into the required primitive sequence, including approach, pregrasp, manipulation, and release where needed. The compiler then generates the existing 100 Hz targets for the human rig, device joints, and props. Internal anchors, grasp templates, motion parameters, ownership rules, and mechanism labels remain under executor control.

The first implementation will cover door opening, control adjustment, button pressing, and complete object relocation. Persistent pick-up and placement will require explicit held-object state. Volume-parameterized pouring will require additional container state, quantity parsing, and a transfer executor; a symbolic liquid model will be identified separately from contact physics and visual effects. Locomotion remains outside the current fixed-foot setup.

For the semantic execution mode, device displays and effects will follow validated execution events and declared device logic. Internal records will retain achieved values, state changes, and execution traces. Model-visible observations and feedback will follow the declared input mode, allowing a user model to revise its remaining plan without automatically exposing privileged state. Existing authored primitive sequences will remain available for reproducing recorded runs.

## 13 References

- `PROJECT_SUMMARY.md`, supplied by the user and dated October 14, 2026: the current primitives, adapters, compiler, scenes, physics validation, and capability limits.
- *Interactive Visual Gym*, supplied as `_ICLR_2027__Interactive_Visual_Gym (8).pdf`: Sections 3.1 and 3.2, page 4; Table 16 and Appendix E.2, page 24; Appendix J.1, page 29; Appendix J.5, page 31. These sections support the design principles of semantic actions, target grounding, action queues, and feedback.
- The mentor's guidance supplied in this conversation: each action should represent a family that accepts different grounding phrases and quantity arguments. The liquid interface, unit configuration, device-state interface, and implementation phases in this document are proposed specifically for this project.
