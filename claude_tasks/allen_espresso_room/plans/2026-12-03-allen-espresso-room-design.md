# Allen School espresso room: design (2026-12-03)

**Intent.** Rebuild the espresso room of the Allen School as a user-simulation scene: the room's machine, a La Marzocco Linea Classic S
1-group EE (semi-automatic), with a separate grinder and the bar accessories; re-create every user task of the machine's official
manual as a simulated program; and, as in `coffee_manual_coverage`, place real how-to videos of the machine beside their simulated
re-enactments with the steps aligned in time. The user sends photos of the room later; the layout below is common sense and will be
corrected from them.

**Sources.** The official La Marzocco Linea Classic S operating manual (48 pp., lamarzoccousa.com/documents/linea-classic-s-manual/),
the quick start guide (8 pp.), the product page (1 group: 20 × 23 × 20.5 in, 90 lb, coffee boiler 1.8 L, steam boiler 3.5 L, EE =
brew switch per group, programming keypad T1/T2/T3 on the electronics box under the machine, half-turn steam valve, dual PID). Real
videos: La Marzocco's own tutorials (full tutorial, barista menu, cleaning the groups, pump pressure) and third-party videos of the
Linea Classic / Classic S / Linea EE (cappuccino, flat white, backflush, programming, overview).

**What is reused.** The whole human-device engine: the human, the compiler, the physics, the bake and render, the semantic layer
(`CoffeeExpander` is generic to any device with a family table), the ledger / fill / state-effect machinery of `CoffeeMachineLogic`,
the props (portafilter, tamper, baskets, jug, cups, knock box, cloth, bean bag, milk carton, hopper + lid + burr, brush, sink, …).

**What is new.**
1. Device `linea_classic` (`blender/build_linea_classic.py`, `device_video/linea_classic.py`, `config/devices/linea_classic.yaml`):
   one procedural station = the machine + the grinder (a station object like the Breville's scale), measured JSON → generated yaml.
   Machine (W 0.49 × D 0.52 × H 0.444 m body; the real 58.5 cm depth includes the tray lip): steel shell; lower front alcove with one
   saturated group head (chrome, r 40 mm) and the drip tray (slide −Y) with a lift-off drain grill (slide +Z, a part); upper front
   band with, left to right, the HOT WATER button, the pressure gauge (two scales: boiler and pump; the pump needle an effect, the
   boiler needle a state effect `fx_gauge_boiler_up` while heated), the BREW switch (the EE rocker, modelled as a 12 mm key that
   starts and stops the pump; lit by `fx_led_brew_on` when ready), the digital display (7-segment, red-amber: OFF / 93.5 / PrG / tC /
   CLk / End), the steam knob (half-turn valve: hinge about Y, 0 … 1.6 rad); the steam wand on the right (ball joint, swings out like
   the Breville's, tip / wisps / milk film effects); the fixed hot water wand on the left (`hot_water_place` on the grid); the main
   switch (rotary 0 / 1, lower left front); the T1 / T2 / T3 keypad on the electronics box under the front left; the cup tray on
   top (`deck_place`, `top_shelf`, `deck_end_left`, `top_strip`). No water tank (plumbed: a hidden `water_line` ledger row with an
   unbounded supply), no grinder inside, no filter-size / program keys.
   Grinder (right of the machine, 0.17 × 0.24 × 0.36 m column): the hopper seat (`hopper_seat`, `hopper_fill`, `burr_seat`: the
   hopper, lid and burr props as before), a grind-size collar (`grind_size`: hinge about Z with a lever tab, `grind_size_grip`), the
   chute and the portafilter fork (`cradle_rest`: the portafilter pushed against the fork's switch grinds, `fam_grind` unchanged).
2. Logic `LineaClassicLogic(CoffeeMachineLogic)` (`device_video/semantic/device_logic.py`): the Breville's water row becomes a class
   constant `WATER_ROW` (a mechanical refactor of the 20 literal uses); the subclass sets the ledger (no tank, no scale rows; new rows
   blind_filter — no contents —, detergent in g, soak_tub in mL), the controls (BREW toggles a run: press → the pump runs into what
   stands under the spouts, press again → it stops; HOT WATER toggles the hot water; the steam knob open = steam; the main switch 1 +
   T2 = heating 25 s then ready; T3 + T2 together = OFF; T3 held 3 s = the barista menu PrG → T2 steps tC / CLk / End, T3 enters,
   T1 / T2 change the coffee temperature by 0.5 °C, T3 confirms), the display, the readable things (display, gauge, lights), the
   rules text, the start fields (power, heating, temperature, pre_infusion), the washable / soakable sets (the drain grill and the tray
   are washed where they stand; baskets and the portafilter soak in the soak tub holding hot water + detergent), the wipe sites (wand,
   hot water nozzle, group head, body, drain well, counter). The cycles of the Breville (clean / descale lights) are off: the Linea's
   backflush is the manual one (blind filter + detergent, the BREW switch on 15–20 s, off, repeated until clear).
3. Families `config/families/linea_classic.yaml` + procedures `config/procedures/linea_classic.yaml`: the Breville tables with its
   keys / dials / tank / scale rows removed and the Linea's controls added; new primitive `backflush` is not needed (press + wait).
   Vocabulary: device words ("espresso machine", "Linea", "La Marzocco"), part words (brew switch, hot water button, steam knob, main
   switch, drain grill, keypad keys), the three new props (blind filter, detergent, soak tub), places (hot water nozzle, drain well).
4. Scene `config/scenes/espresso_room.yaml`: a 2.0 × 0.70 m counter, the station at the centre (front face at y 0.10), the sink at
   the left, the knock box right of the grinder, the jug / carton / tamper / portafilter at the right front, the cleaning things at the
   left back, cups on the machine top; the four fixed cameras + ego + detail as the coffee scene.
5. Experiment `experiments/allen_espresso_room/`: `config/manual_tasks.yaml` (every user task of the manual, its steps and
   indicators, pages), `config/programs/manual_<task>.yaml` (one program per manual task), `config/videos.yaml` + `coverage/steps.py`
   (Gemini step lists) + `coverage/mapping.yaml` + `config/reenact.yaml` + `coverage/reenact.py` → `config/programs/real_<slug>.yaml`;
   bake (MIG array) and render (H200, ego + front + external) through `submit_jobs/allen_espresso_room_{bake,render}.slurm`; the page
   (`page/build_site.py`, the coverage page's generator adapted) with the real video left / simulation right and the manual tasks with
   their simulated videos.

**Approaches considered.** (a) A fresh logic class for a commercial machine sharing a base with the Breville's: cleanest, but a
refactor of 2500 working lines before any new behaviour; (b) subclassing `CoffeeMachineLogic` and overriding the controls (chosen:
the ledger, fills, washing, soaking, waits, pours and steam are the same physics; the differences are the panel); (c) parametrising
the Breville's build script: rejected, the geometry differs everywhere.

**Non-goals.** The AV model's volumetric keys; the pro app; technician maintenance (gaskets, screens, boiler drain); the water
softener; the cup warmer (not in the US spec).

**Decided by the user.** 2026-12-03: both the manual's tasks and the real-video comparison; room contents by common sense until the
photos arrive.
