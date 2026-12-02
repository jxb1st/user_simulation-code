# Coffee task corpus (40 tasks) — reference for the coffee-machine exemplar plans (2026-10-19)

> Superseded on 2026-10-21 by `2026-10-21-coffee-corpus-v2.md` (the same 40 tasks written in primitives, aliases and procedures; minimal-actions design).

Design: `2026-10-19-coffee-machine-exemplar-design.md` (Part A family table, Part D). Each row becomes
`config/programs/coffee_<id>.yaml` (program_id `coffee_<id>`, scene `coffee_machine`, seed 37, `goal`, `actions`, `subgoals`,
optional `start_state`). Sentences use the family templates of the design; the implementer may add `wait` sentences and
`move … back where it was` where a prop must return home, never a sentence outside the set. `R` = rendered (12), `C` = CPU-only.
Sub-goals are written as words here; the yaml spells them as scene-graph conditions (`node`/`attr`/`is|min|max`, `edge`/`from`/`to`/`min`)
over the attributes listed at the end. Vessel rule: every rendered drink goes into **the glass cup** (transparent).

## Drinks (15)

| id | R/C | sentences (in order) | sub-goals (words) |
|---|---|---|---|
| espresso_single | C | grind into the portafilter · distribute the grounds · tamp the grounds firmly · lock the portafilter into the group head · move the glass cup under the group head · pull a single shot · move the glass cup back where it was | tamped (once) · locked (once) · 30 mL espresso in the glass cup with crema, cup home (end) |
| espresso_double | R | move the portafilter onto the scale · tare the scale · grind 18 g into the portafilter · weigh the portafilter · distribute the grounds · tamp the grounds firmly · lock the portafilter into the group head · move the glass cup under the group head · pull a double shot · move the glass cup back where it was | scale reads 18 g (once) · tamped ≥ 15 kPa (once) · 60 mL espresso in the glass cup, crema (end) |
| bean_to_cup | R | fill the hopper with 120 g of beans · set the grind size to 7 · set the dose to 16 g · grind into the dosing cup · move the dosing cup onto the scale · dose the portafilter from the dosing cup · move the dosing cup back where it was · distribute the grounds with the WDT tool · tamp the grounds with 15 kg · lock the portafilter into the group head · move the glass cup under the group head · pull a double shot · move the glass cup back where it was | hopper ≥ 180 g (once) · 16 g grounds in the dosing cup (once) · 16 g in the portafilter, distributed, tamped (once) · 60 mL in the glass cup (end) |
| ristretto | R | grind into the portafilter · distribute the grounds · tamp the grounds firmly · lock the portafilter into the group head · move the glass cup under the group head · pull a ristretto shot · move the glass cup back where it was | 20 mL espresso in the glass cup (end) |
| lungo | C | as ristretto with `pull a lungo shot` | 90 mL in the glass cup (end) |
| americano | R | (shot as espresso_double without the scale) · move the glass cup under the hot water outlet · dispense 120 mL of hot water into the glass cup · move the glass cup back where it was | 60 mL espresso (once) · 120 mL water added, 180 mL total (end) |
| long_black | C | move the glass cup under the hot water outlet · dispense 120 mL of hot water into the glass cup · (shot into the same cup) · move the glass cup back where it was | water first (once, espresso 0 while water 120) · 180 mL at the end with crema |
| iced_americano | R | add 3 scoops of ice into the glass · (double shot into the glass cup) · pour the espresso from the glass cup into the glass · pour 100 mL of water from the water pitcher into the glass · move the glass back where it was | ice in the glass (once) · espresso in the glass (once) · 100 mL water in the glass (end) |
| latte | R | pour 150 mL of milk from the milk carton into the jug · (double shot into the glass cup) · steam the milk until velvety · purge the steam wand · wipe the steam wand with the cloth · swirl the jug · tap the jug on the counter · pour 120 mL of milk slowly into the glass cup · move the glass cup back where it was | 150 mL milk in the jug (once) · foamed, velvety (once) · wand clean (once) · 120 mL milk on 60 mL espresso, rosetta (end) |
| cappuccino | R | pour 120 mL of milk … jug · (double shot) · steam the milk until thick foam · purge · wipe · swirl · tap · pour 100 mL of milk slowly into the glass cup · back | thick foam (foam_ml ≥ 60) (once) · 100 mL milk in the cup (end) |
| flat_white | R | pour 100 mL of milk … jug · (double shot) · steam the milk for 6 seconds · purge · wipe · swirl · pour 80 mL of milk slowly into the glass cup · back | foam_ml ≤ 30 (once) · 80 mL milk (end) |
| cortado | C | pour 60 mL of milk … jug · (single shot) · steam the milk for 5 seconds · purge · wipe · pour 50 mL of milk slowly into the glass cup · back | 30 mL espresso + 50 mL milk (end) |
| macchiato | C | (single shot) · pour 60 mL of milk … jug · steam the milk until thick foam · purge · wipe · pour 20 mL of milk slowly into the glass cup · back | 20 mL milk on 30 mL espresso (end) |
| iced_latte | C | add 3 scoops of ice into the glass · pour 150 mL of milk from the milk carton into the glass · (double shot into the glass cup) · pour the espresso from the glass cup into the glass · move the glass back where it was | ice + 150 mL milk (once) · 60 mL espresso in the glass (end) |
| hot_water_tea | C | move the cup under the hot water outlet · dispense 200 mL of hot water into the cup · move the cup back where it was | 200 mL water in the cup, cup home (end) |

"(double shot into the glass cup)" = grind into the portafilter · distribute the grounds · tamp the grounds firmly · lock the
portafilter into the group head · move the glass cup under the group head · pull a double shot; "(single shot)" the same with
`pull a single shot`. The portafilter starts empty and unlocked in every drink.

## Preparation (7)

| id | R/C | sentences | sub-goals |
|---|---|---|---|
| grind_dial_dose | C | set the dose to 16 g · set the grind size to 6 · grind into the portafilter · move the portafilter back where it was | dose dial 16 g, size 6 (once) · 16 g grounds in the portafilter (end) |
| dosing_cup | C | grind 15 g into the dosing cup · move the dosing cup onto the scale · weigh the dosing cup · dose the portafilter from the dosing cup · move the dosing cup back where it was | 15 g in the dosing cup (once) · scale reads 15 g (once) · 15 g in the portafilter, dosing cup empty (end) |
| weigh_tare | C | move the portafilter onto the scale · tare the scale · grind 18 g into the portafilter · weigh the portafilter · move the portafilter back where it was | scale 0 after tare (once) · scale reads 18 g (once) |
| distribute_tamp | C | grind into the portafilter · distribute the grounds with the WDT tool · tamp the grounds with 15 kg · move the portafilter back where it was | distributed (once) · tamped_kpa 15 (end) |
| program_shot | C | turn the machine on · program the 2 CUP shot to 45 mL · grind into the portafilter · tamp the grounds firmly · lock the portafilter into the group head · move the glass cup under the group head · press the 2 CUP key · wait 10 seconds · stop the shot · move the glass cup back where it was | programmed_ml[2 cup] = 45 (once) · last_shot stopped early, < 45 mL in the cup (end) |
| double_wall | C | select the double wall filter · grind into the portafilter · tamp the grounds lightly · lock the portafilter into the group head · move the glass cup under the group head · pull a double shot · move the glass cup back where it was | filter = double (once) · tamped_kpa 5 (once) · 60 mL (end) |
| preheat | C | preheat the glass cup · preheat the cup | glass cup warm, cup warm, both empty (end) |

## Maintenance (18)

| id | R/C | start_state | sentences | sub-goals |
|---|---|---|---|---|
| purge_group | C | — | turn the machine on · purge the group head for 3 seconds | tray + 45 mL, group_dirty false (end) |
| purge_wipe_wand | C | wand_dirty true | purge the steam wand for 2 seconds · wipe the steam wand with the cloth | wand purged (once) · wand_dirty false, cloth home (end) |
| knock_out_rinse | C | spent puck in the portafilter, locked | remove the portafilter · knock out the puck · rinse the portafilter under the hot water outlet · move the portafilter back where it was | unlocked (once) · 1 puck in the knock box (once) · portafilter clean and empty, home (end) |
| empty_tray | C | tray 400 mL | empty the drip tray into the sink | tray 0, tray closed (end) |
| empty_knock_box | C | 3 pucks | empty the knock box into the sink | knock box 0, home (end) |
| refill_tank | C | tank 300 mL | refill the water tank | tank 2000 mL, tank in (end) |
| replace_filter | C | filter_age 60 | replace the water filter | filter_age 0, tank in, old cartridge in the sink (end) |
| backflush | R | group_dirty true | backflush the group head 5 times | 5 cycles counted (once) · group_dirty false, disc out, portafilter home (end) |
| clean_cycle | C | clean_light on | run the cleaning cycle | clean_light off, disc and tablet consumed (end) |
| descale | R | descale_light on, tank 1000 mL | descale the machine | descaler in the tank (once) · descale_light off, tank in (end) |
| clean_grinder | R | hopper 60 g | empty the hopper into the bean bag · clean the grinder | hopper 0 (once) · burr off and brushed (once) · hopper and burr back on, grinder_clean (end) |
| empty_hopper | C | hopper 60 g | empty the hopper into the bean bag | hopper 0, bean bag + 60 g, hopper on (end) |
| wipe_machine | C | — | wipe the machine with the cloth · wipe the counter with the cloth | machine wiped, counter wiped, cloth home (end) |
| rinse_jug | C | jug dirty | rinse the jug under the hot water outlet | jug clean, empty, home (end) |
| rinse_cup | C | glass cup dirty | rinse the glass cup under the hot water outlet | glass cup clean, empty, home (end) |
| start_of_day | C | power off | turn the machine on · wait 30 seconds · purge the group head for 3 seconds · purge the steam wand for 2 seconds · preheat the glass cup | power on (once) · group and wand purged (once) · glass cup warm (end) |
| end_of_day | R | spent puck locked in, wand dirty, tray 300 mL, 2 pucks, tank 400 mL | remove the portafilter · knock out the puck · rinse the portafilter under the hot water outlet · move the portafilter back where it was · purge the steam wand · wipe the steam wand with the cloth · empty the drip tray into the sink · empty the knock box into the sink · refill the water tank · wipe the machine with the cloth · turn the machine off | puck out (once) · wand clean (once) · tray 0 (once) · knock box 0 (once) · tank 2000 (once) · power off, everything home (end) |
| weekly | C | group_dirty, tray 200 mL, tank 500 mL | backflush the group head 3 times · empty the drip tray into the sink · wipe the drip tray with the cloth · refill the water tank | group clean (once) · tray 0 and wiped (once) · tank 2000 (end) |

## Family × task coverage (every family in at least one task)

power: program_shot, purge_group, start_of_day, end_of_day · program_shot: program_shot · select_filter: double_wall · preheat:
preheat, start_of_day · fill_hopper: bean_to_cup · set_grind_size: bean_to_cup, grind_dial_dose · set_dose: bean_to_cup,
grind_dial_dose · grind: all drinks, dosing_cup, weigh_tare, distribute_tamp · dose: bean_to_cup, dosing_cup · distribute: drinks,
distribute_tamp · tamp: drinks, distribute_tamp, double_wall · lock / unlock: drinks, knock_out_rinse, end_of_day · purge_group:
purge_group, start_of_day · brew: drinks · stop: program_shot · weigh / tare: espresso_double, dosing_cup, weigh_tare · knock_out:
knock_out_rinse, end_of_day · pour: milk drinks, iced drinks · steam: milk drinks · purge_wand: latte…, purge_wipe_wand,
start_of_day, end_of_day · wipe: milk drinks, purge_wipe_wand, wipe_machine, end_of_day, weekly · swirl: latte, cappuccino,
flat_white · tap: latte, cappuccino · pour_milk: milk drinks · hot_water: americano, long_black, hot_water_tea · refill_tank:
refill_tank, end_of_day, weekly · replace_filter: replace_filter · empty: empty_tray, empty_knock_box, end_of_day, weekly · rinse:
knock_out_rinse, rinse_jug, rinse_cup, end_of_day · backflush: backflush, weekly · clean_cycle: clean_cycle · descale: descale ·
clean_grinder: clean_grinder · empty_hopper: clean_grinder, empty_hopper · open / close: fill_hopper inside bean_to_cup (lid), plus
the sweeps keep `swing out the steam wand to 40°` (the lid is a lift-off prop now) · press / turn / set / move / wait / look at: throughout.

## Scene-graph attributes the sub-goals use (names fixed here; Plan 2 Task "state machine" creates them)

device: `power` (bool), `filter` ("single" | "double"), `programmed_ml` ({"1 cup": mL, "2 cup": mL}), `group_dirty`, `wand_dirty`,
`tray_ml`, `knock_box_pucks`, `tank_ml`, `filter_age`, `clean_light`, `descale_light`, `grinder_clean`, `hopper_on`, `burr_on`,
`locked` (portafilter), `last_shot` ({key, target_ml, ml, stopped, elapsed_s}), `backflush_cycles`, `busy`.
portafilter (container): `grounds_g`, `tamped_kpa` (0 when not tamped), `distributed` (bool), `puck` (bool), `clean` (bool).
jug: `milk_ml`, `foam_ml`, `milk_temp_c`, `swirled`, `tapped`, `clean`. cup / glass cup / glass: `espresso_ml`, `milk_ml`,
`water_ml`, `ice_scoops`, `crema`, `rosetta`, `warm`, `clean`. hopper: `beans_g`. dosing_cup: `grounds_g`. drip tray: `tray_ml`
(device) and `open` (part). water tank: `tank_ml` (device), `open` (part), `cartridge` ("old" | "new"). scale display:
`display:scale text`. Every attribute also appears in `graph_changes` so `outcome_lines` on the sweeps page prints it.
