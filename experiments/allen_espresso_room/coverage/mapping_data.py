"""The hand-written mapping of every real step of the 15 Linea videos (outputs/allen_espresso_room/steps/<id>.json, numbered from 1) to
the Linea station's action space, plus what each re-enactment adds (start state, sentences before the first step, sentences inserted after
a real step). `python -m coverage.mapping_data` writes coverage/mapping.yaml and config/reenact.yaml from these tables (2026-12-03).

Statuses: covered = one of our sentences does the same; mechanism = we do it, but the machine or the hands differ (the AV's group keypad
vs the EE's keypad under the machine, a doser grinder vs our fork, a sink tap vs our brush, two groups vs one); gap = nothing in the
simulation does it (named in GAPS); out = not an interaction to simulate. A text starting with "—" carries no sentence.
"""
import pathlib
import yaml

EXP = pathlib.Path(__file__).resolve().parents[1]
C, M, G, O = "covered", "mechanism", "gap", "out"

GAPS = {
    "av_dose": "the AV model's dose programming (volumetric keys on the group): the EE has a brew switch and no doses",
    "av_clean": "the AV model's automatic cleaning cycle (CLn, keys held on the group keypad): the EE's backflush is the switch worked by hand",
    "av_preinfusion": "pre-infusion programmed by holding a group key while the main switch is turned on (AV firmware)",
    "repair": "disassembly beyond daily use: the pump bypass screw and locknut (a wrench), the shower screen and its screw (a screwdriver), the group gasket (a pick)",
    "portable_scale": "a scale with a timer on the counter or under the cup, zeroed and read: ours has none",
    "milk_bottle": "steaming the milk in its bottle or in a pitcher of water: ours steams the milk in the jug only",
    "shot_timer": "the shot timer on the machine's display (counts up during a shot): ours shows the boiler temperature",
    "out": "not an interaction to simulate",
}

# the official barista-menu walk-through (PrG → Cb on/oFF → tC 94.5 ↔ 93.6 → AP oFF/on → End), as in the Classic S tutorial videos:
# the AV's keypad sits on the group, the EE's under the machine (mechanism); our pages are the same
MENU_WALK = [(1, M, "hold the T3 key for 3 seconds"), (2, M, "press the T2 key"), (3, M, "press the T3 key"), (4, M, "press the T1 key"),
             (5, M, "press the T2 key"), (6, M, "press the T3 key"), (7, M, "press the T2 key"), (8, M, "press the T3 key"),
             (9, M, "press the T1 key twice"), (10, M, "press the T2 key twice"), (11, M, "press the T3 key"), (12, M, "press the T2 key"),
             (13, M, "press the T3 key"), (14, M, "press the T1 key"), (15, M, "press the T2 key"), (16, M, "press the T3 key"),
             (17, M, "press the T2 key"), (18, M, "press the T3 key")]
BACKFLUSH_RUNS = ["wait 15 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch", "wait 15 seconds", "press the BREW switch",
                  "wait 5 seconds", "press the BREW switch", "wait 15 seconds", "press the BREW switch"]
ON_AND_READY = ["press the T2 key", "wait until the machine is ready"]
FILL_TUB = ["move the soak tub under the hot water wand", "press the HOT WATER key", "wait until the soak tub holds 400 mL of hot water for at most 40 seconds",
            "press the HOT WATER key", "move the soak tub back where it was"]
SOAK_BOTH = ["soak the 2 cup basket in the soak tub for 30 minutes", "soak the portafilter in the soak tub for 30 minutes", "wait 30 minutes",
             "move the portafilter back where it was", "move the 2 cup basket into the basket holder"]
LOCKED = {"ledger": {"portafilter": {"flags": {"locked": True}}}, "at": {"portafilter": "group_locked"}}
LOCKED_TAMPED = {"ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"locked": True, "tamped": True}}}, "at": {"portafilter": "group_locked"},
                 "device": {"tamped_kpa": 15}}

VIDEOS = {
    "pUqou-7u9u0": dict(slug="clean_groups_s", goal="Cleaning the group (Classic S tutorial): powder into the blind filter, the portafilter locked in, the cleaning runs",
        rows=[(1, C, "pour 3 g of detergent from the detergent into the portafilter"), (2, C, "lock the portafilter into the group head"),
              (3, M, "press the BREW switch"), (4, M, "press the BREW switch")],
        prepend=["move the 2 cup basket on the top deck", "move the blind filter into the basket holder"],
        insert={3: ["wait 15 seconds"], 4: ["wait 5 seconds"] + BACKFLUSH_RUNS[1:] + ["unlock the portafilter", "move the blind filter back where it was",
                                                                                      "move the 2 cup basket into the basket holder"]}),
    "PXMrv3xW8d8": dict(slug="backflush_s", goal="Backflush cleaning (Classic S): the blind filter and powder locked in, the pump run against it, foam into the drain",
        rows=[(1, C, "pour 3 g of detergent from the detergent into the portafilter"), (2, C, "lock the portafilter into the group head"),
              (3, M, "press the BREW switch"), (4, M, "wait 15 seconds"), (5, C, "look at the drain well")],
        prepend=["move the 2 cup basket on the top deck", "move the blind filter into the basket holder"],
        insert={5: ["press the BREW switch", "wait 5 seconds"] + BACKFLUSH_RUNS[1:] + ["unlock the portafilter", "move the blind filter back where it was",
                                                                                       "move the 2 cup basket into the basket holder"]}),
    "vguDWC6ns8k": dict(slug="pump_pressure", goal="The pump pressure setting (Classic S tutorial): continuous brew on, the gauge read at 9 bar, off (the wrench work is a technician's)",
        rows=[(1, G, "repair"), (2, C, "press the BREW switch"), (3, G, "repair"), (4, G, "repair"), (5, C, "press the BREW switch"), (6, G, "repair")],
        start_state=LOCKED_TAMPED, insert={2: ["check the pressure gauge", "wait 8 seconds"]}),
    "azGCZvbUY20": dict(slug="drain_tray_pb", goal="Removing and cleaning the drain tray (Linea PB tutorial): the portafilter out, the grill off, the tray out, rinsed, back",
        rows=[(1, C, "unlock the portafilter"), (2, M, "— (one group)"), (3, C, "open the drain grill"), (4, C, "slide out the drip tray"),
              (5, M, "wash the drip tray"), (6, C, "slide in the drip tray"), (7, C, "close the drain grill"), (8, C, "lock the portafilter into the group head"),
              (9, M, "— (one group)")],
        start_state={**LOCKED, "ledger": {**LOCKED["ledger"], "drip_tray": {"contents": {"water": 200.0}}}},
        insert={4: ["pour everything from the drip tray into the sink"]}),
    "OECs0QQdfDU": dict(slug="clean_groups_classic", goal="Cleaning the groups (Linea Classic tutorial): the blind filter, powder, two runs of the brew switch, the portafilter emptied and locked back",
        rows=[(1, C, "move the blind filter into the basket holder"), (2, C, "pour 3 g of detergent from the detergent into the portafilter"),
              (3, C, "lock the portafilter into the group head"), (4, C, "press the BREW switch"), (5, C, "press the BREW switch"), (6, C, "press the BREW switch"),
              (7, C, "press the BREW switch"), (8, C, "unlock the portafilter"), (9, M, "— (the blind filter holds no water in ours)"),
              (10, C, "lock the portafilter into the group head")],
        prepend=["move the 2 cup basket on the top deck"], insert={4: ["wait 5 seconds"], 5: ["wait 3 seconds"], 6: ["wait 5 seconds"]}),
    "wBaOxqUkQ_k": dict(slug="barista_menu", goal="The barista menu (Classic S tutorial): PrG, Cb on / oFF, tC 94.5 / 93.6, AP, End — on the EE's keypad under the machine",
        rows=MENU_WALK, insert={8: ["read the display"], 18: ["read the display"]}),
    "5X8NrR5NRxg": dict(slug="linea_ee_latte", goal="A latte on a Linea EE 1-group: ground, tamped, the group flushed, the shot by the brew switch, milk steamed, poured",
        rows=[(1, M, "grind"), (2, C, "tamp the grounds firmly"), (3, M, "— (one tamp)"), (4, C, "press the BREW switch"), (5, C, "press the BREW switch"),
              (6, C, "lock the portafilter into the group head"), (7, C, "press the BREW switch"), (8, M, "move the cup under the group head"), (9, O, "out"),
              (10, M, "pour 150 mL of milk from the milk carton into the jug"), (11, C, "press the BREW switch"), (12, C, "wipe the steam wand with the cloth"),
              (13, C, "move the jug under the steam wand"), (14, C, "turn the steam knob to open"), (15, C, "turn the steam knob to closed"),
              (16, C, "move the jug beside the machine"), (17, C, "serve the cup"), (18, C, "tap the jug on the counter"),
              (19, M, "pour 120 mL of milk from the jug into the cup slowly"), (20, M, "— (the cup is on the serving spot since step 17)")],
        prepend=["move the portafilter into the grinder fork"], insert={1: ["wait until the grinder stops", "move the portafilter back where it was"], 4: ["wait 2 seconds"],
                                                                      10: ["wait until the cup holds 60 mL of espresso"], 12: ["swing out the steam wand"],
                                                                      14: ["wait until the milk reaches 65 °C"]}),
    "shnLE0wWw-M": dict(slug="linea_ee_overview", goal="A Linea EE overview: the steam valves opened and closed, the brew switches on and off, the hot water switch",
        rows=[(1, C, "turn the steam knob to open"), (2, M, "— (one wand)"), (3, C, "turn the steam knob to closed"), (4, M, "— (one wand)"), (5, M, "— (one group)"),
              (6, C, "press the BREW switch"), (7, M, "— (one group)"), (8, C, "press the BREW switch"), (9, C, "press the HOT WATER key"),
              (10, C, "press the HOT WATER key"), (11, C, "turn the steam knob to open"), (12, M, "— (one wand)")],
        insert={1: ["wait 3 seconds"], 6: ["wait 6 seconds"], 9: ["wait 3 seconds"], 12: ["wait 3 seconds", "turn the steam knob to closed"]}),
    "8iLvME66SCw": dict(slug="classic_s_tutorial_id", goal="A Classic S walk-through: the menu's temperature, the app page, the steam knob, the main switch (the AV's cleaning cycle and dose programming are not on the EE)",
        rows=[(1, M, "hold the T3 key for 3 seconds"), (2, M, "press the T2 key twice"), (3, M, "press the T3 key"), (4, M, "press the T2 key 8 times"),
              (5, M, "press the T1 key 8 times"), (6, M, "press the T3 key"), (7, G, "av_clean"), (8, G, "av_clean"), (9, M, "hold the T3 key for 3 seconds"),
              (10, G, "av_dose"), (11, G, "av_dose"), (12, G, "av_dose"), (13, G, "av_dose"), (14, M, "press the T2 key 3 times"), (15, M, "press the T1 key"),
              (16, M, "press the T2 key"), (17, C, "turn the steam knob to open"), (18, C, "turn the steam knob to closed"),
              (19, M, "— (the main switch already at 1; shown as a turn to 0 and back)")],
        insert={6: ["press the T2 key twice", "press the T3 key"], 14: ["press the T3 key"], 16: ["press the T3 key", "press the T2 key", "press the T3 key"],
                17: ["wait 2 seconds"], 19: ["turn the main switch to 0", "turn the main switch to 1"]}),
    "bk7fBPCLIDA": dict(slug="flat_white", goal="A flat white (Classic S): the cup warmed with hot water, the shot by the brew switch, the milk steamed, the wand wiped and purged, the milk poured",
        rows=[(1, M, "press the HOT WATER key"), (2, M, "press the HOT WATER key"), (3, M, "— (emptied at step 4)"), (4, C, "pour everything from the takeaway cup into the sink"),
              (5, C, "lock the portafilter into the group head"), (6, M, "move the takeaway cup under the group head"), (7, C, "press the BREW switch"),
              (8, M, "— (the jug is on the counter)"), (9, G, "milk_bottle"), (10, G, "milk_bottle"), (11, C, "pour 150 mL of milk from the milk carton into the jug"),
              (12, C, "turn the steam knob to open"), (13, C, "turn the steam knob to closed"), (14, C, "move the jug under the steam wand"),
              (15, C, "turn the steam knob to open"), (16, C, "turn the steam knob to closed"), (17, C, "move the jug beside the machine"),
              (18, C, "wipe the steam wand with the cloth"), (19, M, "turn the steam knob to open"), (20, M, "— (poured where it stands)"),
              (21, C, "swirl the jug"), (22, C, "pour 120 mL of milk from the jug into the takeaway cup slowly")],
        start_state={"variants": {"cup": "takeaway_cup"}, "ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"tamped": True}}}, "device": {"tamped_kpa": 15}},
        prepend=["move the takeaway cup under the hot water wand"],
        insert={1: ["wait 3 seconds"], 4: ["move the takeaway cup back where it was"], 7: ["wait until the takeaway cup holds 60 mL of espresso", "press the BREW switch"],
                12: ["wait 2 seconds"], 13: ["swing out the steam wand"], 15: ["wait until the milk is velvety"], 17: ["swing in the steam wand"],
                19: ["wait 2 seconds", "turn the steam knob to closed"], 21: ["tap the jug on the counter"], 22: ["serve the takeaway cup"]}),
    "jPzoy-wWwXY": dict(slug="cappuccino_pumphouse", goal="A cappuccino on a Linea (Pumphouse): beans weighed and ground, the shot by the brew switch, the milk steamed to 145 °F, latte art",
        rows=[(1, G, "portable_scale"), (2, G, "portable_scale"), (3, C, "pour 20 g of beans from the bean bag into the hopper"), (4, M, "— (ground into the portafilter at step 7)"),
              (5, C, "unlock the portafilter"), (6, C, "wipe the portafilter with the cloth"), (7, M, "grind"), (8, C, "tamp the grounds firmly"),
              (9, C, "lock the portafilter into the group head"), (10, G, "shot_timer"), (11, M, "move the latte mug under the group head"), (12, C, "press the BREW switch"),
              (13, C, "pour 150 mL of milk from the milk carton into the jug"), (14, C, "press the BREW switch"), (15, M, "turn the steam knob to open"),
              (16, C, "turn the steam knob to open"), (17, C, "turn the steam knob to closed"), (18, C, "wipe the steam wand with the cloth"),
              (19, M, "turn the steam knob to open"), (20, C, "tap the jug on the counter"), (21, M, "— (the mug is under the group with the shot)"),
              (22, M, "— (the shot was pulled straight into the mug)"), (23, M, "pour 120 mL of milk from the jug into the latte mug slowly"), (24, C, "serve the latte mug")],
        start_state={"variants": {"cup": "latte_mug"}, **LOCKED},
        prepend=["move the hopper lid on the top deck"],
        insert={3: ["move the hopper lid back where it was"], 6: ["move the portafilter into the grinder fork"], 7: ["wait until the grinder stops", "move the portafilter back where it was"],
                13: ["wait until the latte mug holds 60 mL of espresso"], 15: ["wait 2 seconds", "turn the steam knob to closed", "swing out the steam wand", "move the jug under the steam wand"],
                16: ["wait until the milk reaches 63 °C"], 17: ["move the jug beside the machine", "swing in the steam wand"], 19: ["wait 2 seconds", "turn the steam knob to closed"],
                20: ["swirl the jug"]}),
    "TU94OUy-40Y": dict(slug="backflush_allegro", goal="Backflushing (Allegro): the basket and portafilter soaked, the group scrubbed, powder in the blind filter, cycles of the brew switch, a rinse",
        rows=[(1, C, "unlock the portafilter"), (2, C, "move the 2 cup basket on the top deck"), (3, C, "soak the 2 cup basket in the soak tub"), (4, C, "press the BREW switch"),
              (5, M, "wipe the group head with the cloth"), (6, C, "press the BREW switch"), (7, C, "pour 3 g of detergent from the detergent into the portafilter"),
              (8, C, "lock the portafilter into the group head"), (9, C, "press the BREW switch"), (10, M, "press the BREW switch"), (11, C, "unlock the portafilter"),
              (12, C, "press the BREW switch"), (13, M, "wash the portafilter in the sink"), (14, C, "press the BREW switch"), (15, C, "lock the portafilter into the group head"),
              (16, M, "press the BREW switch"), (17, C, "unlock the portafilter"), (18, C, "press the BREW switch"), (19, C, "press the BREW switch"),
              (20, G, "repair"), (21, G, "repair"), (22, G, "repair"), (23, G, "repair"), (24, G, "repair"), (25, C, "move the blind filter back where it was"),
              (26, C, "lock the portafilter into the group head"), (27, C, "press the BREW switch"), (28, C, "press the BREW switch")],
        start_state=LOCKED, prepend=FILL_TUB + ["pour 10 g of detergent from the detergent into the soak tub"],
        insert={3: ["soak the portafilter in the soak tub"], 4: ["wait 3 seconds"], 6: ["move the portafilter back where it was", "move the blind filter into the basket holder"],
                9: ["wait 5 seconds"], 10: ["wait 5 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch"],
                12: ["wait 3 seconds"], 16: ["wait 5 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch", "wait 5 seconds", "press the BREW switch"],
                18: ["wait 3 seconds"], 25: ["move the 2 cup basket into the basket holder"], 27: ["wait 5 seconds"]}),
    "zWN7oSNyJtY": dict(slug="preinfusion_av", goal="Pre-infusion on an AV Classic S (a key held while the main switch goes on): on the EE only the main switch, the heating and the brew switch are ours",
        rows=[(1, C, "turn the main switch to 0"), (2, G, "av_preinfusion"), (3, C, "turn the main switch to 1"), (4, G, "av_preinfusion"), (5, C, "turn the main switch to 0"),
              (6, C, "turn the main switch to 1"), (7, M, "press the BREW switch"), (8, M, "— (group 2)"), (9, M, "— (group 3)"), (10, C, "turn the main switch to 0"),
              (11, G, "av_preinfusion"), (12, C, "turn the main switch to 1"), (13, G, "av_preinfusion"), (14, C, "turn the main switch to 0"), (15, C, "turn the main switch to 1"),
              (16, M, "press the BREW switch"), (17, M, "— (group 2)"), (18, M, "— (group 3)"), (19, M, "hold the T3 key for 3 seconds"), (20, G, "av_dose"), (21, G, "av_dose"),
              (22, G, "av_dose"), (23, M, "press the T2 key 4 times"), (24, M, "press the BREW switch"), (25, M, "— (group 2)"), (26, M, "— (group 3)")],
        start_state=LOCKED, insert={3: ON_AND_READY, 6: ON_AND_READY, 7: ["wait 5 seconds", "press the BREW switch"], 12: ON_AND_READY, 15: ON_AND_READY,
                                     16: ["wait 5 seconds", "press the BREW switch"], 23: ["press the T3 key"], 24: ["wait 5 seconds", "press the BREW switch"]}),
    "_yJBJ1HI27c": dict(slug="classic_s_full", goal="The Classic S full tutorial: the barista menu, dose programming (AV), the pump pressure, cleaning the group, soaking the parts, the steam wand, the drain tray, the gasket",
        rows=MENU_WALK + [(19, M, "hold the T3 key for 3 seconds"), (20, G, "av_dose"), (21, C, "lock the portafilter into the group head"), (22, M, "press the BREW switch"),
                          (23, M, "press the BREW switch"), (24, G, "repair"), (25, C, "press the BREW switch"), (26, G, "repair"), (27, G, "repair"), (28, C, "press the BREW switch"),
                          (29, G, "repair"), (30, C, "pour 3 g of detergent from the detergent into the portafilter"), (31, C, "lock the portafilter into the group head"),
                          (32, M, "press the BREW switch"), (33, M, "press the BREW switch"), (34, C, "unlock the portafilter"), (35, C, "move the blind filter back where it was"),
                          (36, M, "— (the parts go in after the water: steps 39–40)"), (37, G, "repair"), (38, G, "repair"), (39, C, "pour 10 g of detergent from the detergent into the soak tub"),
                          (40, C, "move the soak tub under the hot water wand"), (41, G, "repair"), (42, G, "repair"), (43, C, "lock the portafilter into the group head"),
                          (44, C, "turn the steam knob to open"), (45, C, "move the jug under the steam wand"), (46, C, "turn the steam knob to closed"),
                          (47, C, "wipe the steam wand with the cloth"), (48, C, "turn the steam knob to open"), (49, C, "open the drain grill"), (50, C, "slide out the drip tray"),
                          (51, M, "— (washed where they stand)"), (52, C, "wash the drip tray"), (53, C, "slide in the drip tray"), (54, C, "close the drain grill"),
                          (55, C, "unlock the portafilter"), (56, G, "repair"), (57, G, "repair"), (58, G, "repair"), (59, G, "repair"), (60, G, "repair"), (61, G, "repair"),
                          (62, C, "lock the portafilter into the group head")],
        start_state={"ledger": {"drip_tray": {"contents": {"water": 200.0}}}},
        insert={8: ["read the display"], 22: ["wait 10 seconds"], 23: ["press the T2 key 4 times", "press the T3 key"], 25: ["check the pressure gauge", "wait 5 seconds"],
                29: ["unlock the portafilter", "move the 2 cup basket on the top deck", "move the blind filter into the basket holder"], 32: ["wait 15 seconds"],
                33: ["wait 5 seconds"] + BACKFLUSH_RUNS[1:], 40: ["press the HOT WATER key", "wait until the soak tub holds 400 mL of hot water for at most 40 seconds",
                                                                 "press the HOT WATER key", "move the soak tub back where it was"] + SOAK_BOTH,
                44: ["wait 2 seconds", "turn the steam knob to closed", "pour 150 mL of milk from the milk carton into the jug", "swing out the steam wand"],
                45: ["turn the steam knob to open", "wait until the milk is velvety"], 46: ["move the jug beside the machine", "swing in the steam wand"],
                48: ["wait 2 seconds", "turn the steam knob to closed"], 50: ["pour everything from the drip tray into the sink"], 52: ["wash the drain grill"]}),
    "z0fpWwKoQto": dict(slug="classic_full", goal="The Linea Classic full tutorial: switching on, the PID temperature, shots and doses (AV), pre-infusion, hot water, the pump pressure, cleaning, soaking, the wand, the tray, the gasket",
        rows=[(1, C, "turn the main switch to 1"), (2, M, "press the T2 key"), (3, O, "out"), (4, O, "out"), (5, O, "out"), (6, O, "out"), (7, O, "out"), (8, C, "open the drain grill"),
              (9, M, "hold the T3 key for 3 seconds"), (10, M, "press the T3 key"), (11, C, "lock the portafilter into the group head"), (12, M, "move the cup under the group head"),
              (13, G, "av_dose"), (14, M, "press the BREW switch"), (15, M, "press the BREW switch"), (16, C, "unlock the portafilter"), (17, M, "— (one group)"),
              (18, M, "lock the portafilter into the group head"), (19, M, "— (the cup stays)"), (20, M, "press the BREW switch"), (21, M, "press the BREW switch"),
              (22, M, "press the BREW switch"), (23, C, "turn the main switch to 0"), (24, G, "av_preinfusion"), (25, C, "turn the main switch to 1"), (26, M, "turn the main switch to 0"),
              (27, M, "press the BREW switch"), (28, M, "press the BREW switch"), (29, C, "turn the main switch to 0"), (30, G, "av_preinfusion"), (31, C, "turn the main switch to 1"),
              (32, M, "turn the main switch to 0"), (33, M, "press the BREW switch"), (34, M, "press the BREW switch"), (35, C, "move the jug under the hot water wand"),
              (36, C, "press the HOT WATER key"), (37, C, "press the HOT WATER key"), (38, G, "av_dose"), (39, M, "press the HOT WATER key"), (40, M, "press the HOT WATER key"),
              (41, C, "move the jug back where it was"), (42, G, "av_dose"), (43, G, "repair"), (44, C, "press the BREW switch"), (45, G, "repair"), (46, G, "repair"),
              (47, C, "press the BREW switch"), (48, C, "move the blind filter into the basket holder"), (49, C, "pour 3 g of detergent from the detergent into the portafilter"),
              (50, C, "lock the portafilter into the group head"), (51, M, "press the BREW switch"), (52, C, "unlock the portafilter"), (53, C, "press the BREW switch"),
              (54, C, "lock the portafilter into the group head"), (55, C, "unlock the portafilter"), (56, C, "move the blind filter back where it was"),
              (57, M, "— (the parts go in after the water: step 63)"), (58, M, "— (after the water: step 63)"), (59, G, "repair"), (60, G, "repair"), (61, G, "repair"),
              (62, C, "pour 10 g of detergent from the detergent into the soak tub"), (63, C, "move the soak tub under the hot water wand"), (64, G, "repair"), (65, G, "repair"),
              (66, G, "repair"), (67, C, "lock the portafilter into the group head"), (68, C, "turn the steam knob to open"), (69, M, "move the jug under the steam wand"),
              (70, C, "turn the steam knob to open"), (71, C, "turn the steam knob to closed"), (72, C, "move the jug beside the machine"), (73, C, "wipe the steam wand with the cloth"),
              (74, C, "turn the steam knob to open"), (75, C, "open the drain grill"), (76, M, "— (lifted off at step 75)"), (77, M, "wash the drip tray"),
              (78, C, "slide in the drip tray"), (79, C, "unlock the portafilter"), (80, G, "repair"), (81, G, "repair"), (82, G, "repair"), (83, G, "repair"), (84, G, "repair"),
              (85, G, "repair"), (86, G, "repair"), (87, G, "repair"), (88, G, "repair"), (89, C, "lock the portafilter into the group head")],
        start_state={"device": {"main_on": False, "tamped_kpa": 15}, "ledger": {"portafilter": {"contents": {"grounds": 18.0}, "flags": {"tamped": True}}, "drip_tray": {"contents": {"water": 200.0}}}},
        insert={2: ["wait until the machine is ready"], 8: ["slide out the drip tray", "slide in the drip tray", "close the drain grill"],
                9: ["press the T2 key twice", "press the T3 key", "press the T2 key twice"], 10: ["press the T2 key twice", "press the T3 key"],
                14: ["wait until the cup holds 60 mL of espresso"], 20: ["wait 10 seconds"], 21: ["wait 3 seconds"], 25: ON_AND_READY,
                26: ["turn the main switch to 1"] + ON_AND_READY, 27: ["wait 5 seconds"], 31: ON_AND_READY, 32: ["turn the main switch to 1"] + ON_AND_READY, 33: ["wait 5 seconds"],
                36: ["wait 3 seconds"], 39: ["wait 5 seconds"], 44: ["check the pressure gauge", "wait 3 seconds"],
                47: ["unlock the portafilter", "move the portafilter on the knock box", "knock out the puck", "move the portafilter back where it was", "move the 2 cup basket on the top deck"],
                51: ["wait 15 seconds"] + BACKFLUSH_RUNS[1:], 53: ["wait 2 seconds", "press the BREW switch"],
                63: ["press the HOT WATER key", "wait until the soak tub holds 400 mL of hot water for at most 40 seconds", "press the HOT WATER key", "move the soak tub back where it was"] + SOAK_BOTH,
                68: ["wait 2 seconds", "turn the steam knob to closed", "wipe the steam wand with the cloth", "pour 150 mL of milk from the milk carton into the jug", "swing out the steam wand"],
                70: ["wait 3 seconds"], 72: ["swing in the steam wand"], 74: ["wait 2 seconds", "turn the steam knob to closed"], 75: ["slide out the drip tray"],
                76: ["pour everything from the drip tray into the sink"], 78: ["close the drain grill"]}),
}

# the manual's tasks → the simulation (the same statuses; `gaps` name GAPS entries)
MANUAL = {
    "first_use": {"status": C, "note": "main switch to 1, T2, the display climbs to the set temperature, the BREW light comes on"},
    "flush_after_install": {"status": C, "note": "water through the locked-in portafilter, the wand, a litre of hot water into the soak tub"},
    "shutdown": {"status": C, "note": "T3 + T2 → OFF; the main switch to 0 blanks the display"},
    "long_idle": {"status": M, "note": "the main switch to 0; the water tap and the plug are off-scene"},
    "espresso_ee": {"status": C, "note": "the dose is the grinder's 18 g (the laser mark); the switch pressed again at 60 mL"},
    "warm_portafilter": {"status": C, "note": "45 s of water through the locked-in holder, then a 2-minute wait (a time skip)"},
    "grind_adjust": {"status": M, "note": "the grinder is not in the manual; ours has a collar (1–16) and the shot's verdict (too fast / in range / choked)"},
    "steam_milk": {"status": M, "note": "the purge, the jug under the wand, 65 °C by waiting; raising and lowering the pitcher is not modelled (foam by time)"},
    "cappuccino": {"status": C, "note": "a double into the mug, thick foam, the milk poured on the shot"},
    "hot_water_tea": {"status": C, "note": "the HOT WATER key on and off at 200 mL"},
    "backflush": {"status": C, "note": "powder in the blind filter, three runs of the switch until clear, a rinse through the basket"},
    "clean_filters": {"status": C, "note": "30 minutes in the soak tub (hot water + powder), scrubbed, water through the group, a shot to clear the taste (the manual's cloth or brush)"},
    "clean_drain_tray": {"status": M, "note": "the grill lifted (4 cm, not carried off), the tray slid out and emptied, both scrubbed where they stand, the well wiped (the spoon is not modelled)"},
    "clean_body": {"status": C, "note": "the cloth over the body and the counter"},
    "clean_nozzles": {"status": C, "note": "the wand wiped, a burst of steam, the hot water wand wiped"},
    "idle_flush": {"status": C, "note": "as flush_after_install"},
    "check_pump_pressure": {"status": C, "note": "the gauge read during a shot: 9 bar on the pump scale"},
    "set_coffee_temperature": {"status": C, "note": "T3 held, PrG → Cb → tC, T3, ±0.5 °C steps, T3, End"},
    "coffee_boiler_enable": {"status": C, "note": "the Cb page toggled on / oFF"},
    "app_connect": {"status": C, "note": "the AP page toggled on / oFF (the pairing itself is off-scene)"},
}


def write():
    mapping = {"gaps": GAPS, "videos": {vid: [[n, st, tx] for n, st, tx in v["rows"]] for vid, v in VIDEOS.items()}, "manual": MANUAL}
    head = ("# Each real step (outputs/allen_espresso_room/steps/<id>.json, numbered from 1) → the Linea station's action space. GENERATED from\n"
            "# coverage/mapping_data.py (the hand-written tables; edit there). covered = one of our sentences does the same; mechanism = we do it,\n"
            "# but the machine or the hands differ; gap = nothing in the simulation does it (see `gaps`); out = not an interaction to simulate.\n")
    (EXP / "coverage" / "mapping.yaml").write_text(head + yaml.safe_dump(mapping, sort_keys=False, allow_unicode=True, width=200))
    reenact = {}
    for vid, v in VIDEOS.items():
        c = {"slug": v["slug"], "goal": v["goal"]}
        if v.get("start_state"):
            c["start_state"] = v["start_state"]
        if v.get("prepend"):
            c["prepend"] = v["prepend"]
        if v.get("insert"):
            c["insert"] = {int(k): val for k, val in v["insert"].items()}
        reenact[vid] = c
    head = ("# Each real video re-enacted as a program of our sentences (the `covered` and `mechanism` entries of coverage/mapping.yaml in the video's\n"
            "# order) plus what the video leaves implicit: the start state, sentences before the first step (prepend) and after a given real step\n"
            "# (insert). GENERATED from coverage/mapping_data.py. Programs: config/programs/real_<slug>.yaml by `python -m coverage.reenact build`.\n")
    (EXP / "config" / "reenact.yaml").write_text(head + yaml.safe_dump({"videos": reenact}, sort_keys=False, allow_unicode=True, width=200))
    n = sum(len(v["rows"]) for v in VIDEOS.values())
    print(f"mapping: {len(VIDEOS)} videos, {n} steps; reenact: {len(reenact)} programs")


if __name__ == "__main__":
    write()
