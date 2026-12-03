# coffee_sim_realism — design (2026-12-02, draft for the user's approval)

## Intent
Make the first-person view of the coffee station look closer to the real how-to videos without changing the action space, the
device logic or the rollout speed (only the ego camera is rendered in training; effects are materials and small geometry, hands are
compile-time motion). Separate experiment `coffee_sim_realism`, its own website; `coffee_manual_coverage` and the corpus pages stay.

## Goals
1. Visual effects (materials + small geometry, driven by the logic's existing state): steam at the wand (sprite sheet, no volumetrics),
   the milk surface by texture state (still → foamed, a white layer when poured), the espresso stream (two brown threads) and the
   crema layer in the vessel, water flow and splash (hot water, purge, backflush) and water in the drip tray.
2. Drinks that look different: espresso (dark, crema cap), ristretto (short), americano (tall light-brown, no foam), latte (milk
   layer, thin foam, rosetta), cappuccino (thick foam cap), flat white (thin foam), macchiato (a dot of foam) — levels, colours and
   caps per drink, checked from the ego camera on CPU check frames.
3. A finished drink is served: a serving spot on the counter (`serve_spot`), a `serve`-style ending ("move the cup to the serving
   spot") as the standard last step of every drink task and of the re-enactments, so the episode ends with the drink in the cup on
   the counter in view, not under the group head.
4. Richer assets: a cup set (mug, espresso cup, latte glass, takeaway cup) selectable per task; 2–3 bean roasts (bag label + bean
   colour in the hopper) and a bean canister; a saucer. Variety per episode at scene build / start state.
5. Hands, first tier only: finger closure that follows each prop's grasp geometry (not a fixed template per grip), wrist orientation
   from the grasp, finger open/close over the grasp and the release. No hand-overs, no new human model.

## Non-goals
Fluid simulation (latte art physics), volumetric steam, two-hand coordination, a new human model, any change to primitives / aliases /
procedures or to the corpus rules; no change to the coffee_manual_coverage mapping.

## Verification
- 6 videos re-baked and rendered from the ego camera only (latte, cappuccino, dial-in, setup, cleaning cycle, americano): before /
  after / real, steps aligned in time, on the new site.
- A vision-model judge per step (real frame vs simulated frame, before and after): same action, same object, a realism score 1–5;
  the before/after table is the experiment's number.
- The corpus (40 tasks) and the 21 re-enactments still accept every sentence; the suite stays green; proxies checks ok on the 6 bakes.

## Constraints
Tillicum rules (CPU work pinned on the login node, bakes on MIG, renders on H200 submitted by the user); rollout cost unchanged
(no volumetrics; sprite steam only on steaming frames); ego-only renders for the verification (≈ 6 GPU hours).

## Approaches considered
- Effects as Blender materials/geometry keyed by the logic's state (chosen: zero runtime cost, the state already exists).
- Blender fluid/volume simulation (rejected: render cost and bake time).
- Hands: per-prop grasp geometry in the compiler (chosen) vs. a learned hand model (rejected for now: weeks, new dependencies).

## Left to the builder
Exact sprite/material parameters, the cup set's meshes, the serving spot's position (reach-checked), the judge prompt.
