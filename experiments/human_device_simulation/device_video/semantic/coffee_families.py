"""The coffee machine's expander: parses sentences with the device's own family set (config/families/coffee_machine.yaml,
via family_set.parse_with) and runs them like the generic Expander. Each coffee family is a `fam_<id>` method that only
sequences motion (presses, dial turns, moves, pours, device waits); its preconditions and state changes live in
device_logic.CoffeeMachineLogic. All 35 coffee families of the table have their `fam_*` (Tasks 6–9)."""
import copy
import re
import numpy as np

from device_video import display as display_mod
from device_video import motion as motion_mod
from device_video.semantic import quantities as Q
from device_video.semantic.families import POUR_RATE, SUBSTANCE_KEYS, ActionRequest, ActionResult, Expander, _Reject
from device_video.semantic.family_set import load_set, parse_with
from device_video.semantic.device_logic import WaitRefused


class CoffeeExpander(Expander):
    """The coffee machine's expander after the minimal-actions re-cut (design 2026-10-21): the 17 primitives (the generic ones plus
    wait until / read / pour with levels and manners / grind / distribute / tamp / knock / swirl / tap / wipe) and the 12 aliases
    (ALIASES: the computed ones build a primitive request from the state). Procedures never reach it. The helpers below are the
    primitives' motion expansions; the former macro families (steam, descale, backflush …) are config/procedures/coffee_machine.yaml.

    Helpers the primitives share:

    _move_to(obj, anchor, res, lift_m=None, hand=None, twist_rad=None) -> str
        Carry the prop entity `obj` to the place anchor `anchor` (a region's anchor such as "cradle_rest", "deck_place",
        "hot_water_place", or its own home "prop_home.<id>"): emits the look_at + pick_place exactly as fam_move does for that
        object and place (Expander._move_prop: the occupancy, door and device checks, the 6 cm lift of a prop resting high, the
        group-head twist), updates the state and sets res.hand. `lift_m` overrides the carry lift (the hopper lid moves with
        0.06 both ways: a 12 cm lift is past the arm, job 373376); `twist_rad` gives the carry a twist (a filter cartridge onto /
        off its seat). Returns the move's feedback, with the note the device adds to it (the knock box's "knocked the spent puck
        into the knock box").
    _set_part(part_id, frac, res, hand=None) -> bool
        Swing / slide a part (steam_wand, water_tank) fully open (frac 1) or closed (frac 0), or to a fraction between, through the
        generic Expander._open_close path (the part's own travel, grip and timing) unless it already stands there; sets res.hand
        when it moves. Returns whether it moved.
    _dial(part_id, setting_text, res, hand=None) -> Setting
        Turn the dial `part_id` to a setting given as text ("hot water", "off", "7", "fine", "16 g"): Expander._turn_to on the
        angle the setting maps to (quantities.parse_setting + _setting_to_angle); sets res.hand, returns the parsed Setting.
    _press_key(control_id, res, times=1, hand=None, hold_s=None) -> None
        Press a key `times` times (Expander._press_entity), held `hold_s` seconds when given (up to CYCLE_HOLD_MAX_S); sets res.hand.
    _run_chunks(chunks, name) -> [notes]
        A wait the device runs (logic.wait_plan / grind_plan chunks): the raised hands retreat, the chunks become idle steps
        (Expander._emit_chunks, shared with fam_wait), then the logic's clock is advanced by their total.
    _use_tool(tool_id, anchor, motion, params, motion_s, res, hand=None, level=None, lift_m=0.10, state_fx=None) -> None
        Pick a tool at its home, run a sub-motion (stir / press_down / stroke / twist) over a place anchor and set it back home
        (one use_tool step, motion.act_use_tool) with the free hand nearest the anchor; `level` entries run over the motion window,
        `state_fx` switches at the step's end (the cloth hides the wand's milk film), `lift_m` is the carry lift. Sets res.hand.
    _handle_prop(obj, motion, params, motion_s, res, hand, state_fx=None) -> None
        Pick a prop where it stands, swirl / tap it in place, set it down (one handle_prop step); the hand that just set it there
        does it without retreating first. Sets res.hand.
    _pour_out(obj, res, hand=None) -> (moved, via)
        Pour everything the prop holds into the sink (empty / rinse / preheat): from where it stands over the basin when the executor's
        reach check passes, else over its near edge (sink_edge), else — liquids only — the vessel is first set under the hot water
        outlet (one pick_place; via = "hot_water_place"), from where the basin is reachable; pucks the sink cannot take are refused.
        Returns what moved and where it was poured from (None: where it stood). Nothing goes into the drip tray (whole-plan review,
        Important 7).
    _hot_rinse(obj, cid, seconds, name, res, hand=None) -> (mL, notes, into)
        Hot water over a container under the outlet, what it then holds poured into the sink, the container home (preheat / rinse).
    _hopper_off(res, hand=None) -> bool / _hopper_on(res, lid_was_on) -> None
        The hopper lid onto the top deck and the hopper twisted off onto the scale / back on its seat and the lid back (clean_grinder,
        empty_hopper).
    _blind_basket_in(disc, res, hand=None, tablet=False) / _blind_basket_out(disc, res) / _cycle(kind, name, res) -> notes
        The cleaning disc (and a tablet) into the portafilter's basket and the portafilter locked in / unlocked and the disc home; one
        cleaning cycle: its key held, the machine's run (backflush, clean_cycle, descale).

    The helpers write into a scratch ActionResult; the family composes the command's own feedback. A refused command restores
    the state, the logic and the raised hands as they were (run): a composite family may refuse after its first sub-steps."""
    LID_LIFT_M = 0.06
    PRESS_HOLD_S = (0.05, 10.0)            # a typed press on the coffee machine may be held 10 s: the manual run and the cycle holds (minimal-actions design Part A row 4)
    CYCLE_HOLD_MAX_S = 10.0                # the longest cycle hold (backflush: 1 CUP 10 s); a typed press holds up to PRESS_HOLD_S[1] = 10 s too (minimal-actions)

    def __init__(self, graph, state, logic):
        super().__init__(graph, state, logic)
        self.fs = load_set(graph.dev["device_id"])
        if self.fs is None:
            raise FileNotFoundError(f"no family table for device {graph.dev['device_id']!r}")

    def parse(self, text):
        return parse_with(self.fs, text)

    def run(self, req):
        saved = self._save()
        if req.alias in self.ALIASES:                                     # a computed alias: the primitive request from the state (or a no-op / a refusal)
            try:
                out = self.ALIASES[req.alias](self, req)
            except _Reject as e:
                res = ActionResult(text=req.text, family=req.family, args=dict(req.args), hand=req.hand, alias=req.alias, status="rejected",
                                   feedback=f"{e.code}: {e.msg}")
                return res
            if isinstance(out, str):
                res = ActionResult(text=req.text, family=req.family, args=dict(req.args), hand=req.hand, alias=req.alias, status="planned", feedback=out)
                res.t_start = res.t_end = self.t
                return res
            req = out
        res = super().run(req)
        if res.status == "rejected":
            self._restore(saved)
        return res

    # ---- the computed aliases (config/families/coffee_machine.yaml `aliases`, computed: true): id → the primitive request, a no-op's
    # feedback (str) or a _Reject
    def _alias_power(self, req):
        want = req.args["on_off"].lower() == "on"
        if self.logic.power == want:
            return f"the machine is already {'on' if want else 'off'}"
        return ActionRequest(text=req.text, family="press", args={"ref": "the POWER key"}, hand=req.hand, alias="power")

    def _alias_select_filter(self, req):
        want = req.args["filter"].lower().split()[0]
        if self.logic.filter == want:
            return f"the {want} wall filter is already selected"
        return ActionRequest(text=req.text, family="press", args={"ref": "the FILTER SIZE key"}, hand=req.hand, alias="select_filter")

    def _alias_stop(self, req):
        sh = self.logic.shot
        if not (sh and not sh["done"]):
            raise _Reject("precondition_failed", "no shot is running")
        return ActionRequest(text=req.text, family="press", args={"ref": f"the {sh['key'].upper()} key"}, hand=req.hand, alias="stop")

    def _alias_unlock(self, req):
        if not self.logic.locked:
            raise _Reject("precondition_failed", "portafilter is not locked in the group head")
        return ActionRequest(text=req.text, family="move", args={"obj": "the portafilter", "back": "back where it was"}, hand=req.hand, alias="unlock")

    def _alias_latte_art(self, req):
        cid, reason = self.logic.latte_art_cup()
        if reason:
            raise _Reject("precondition_failed", reason)
        return ActionRequest(text=req.text, family="pour", args={"pourqty": "everything", "substance": "milk", "src": "the jug",
                                                                  "dst": f"the {cid.replace('_', ' ')}", "manner": "slowly"}, hand=req.hand, alias="latte_art")

    ALIASES = {"power": _alias_power, "select_filter": _alias_select_filter, "stop": _alias_stop, "unlock": _alias_unlock, "latte_art": _alias_latte_art}

    _KEEP = {"state": ("graph", "logic"), "logic": ("dev", "displays")}

    def _save(self):
        """The state, the logic, the raised hands and the emitted steps as they are now (run's rollback, _pour_out's retry)."""
        return {"state": copy.deepcopy({k: v for k, v in vars(self.state).items() if k not in self._KEEP["state"]}),
                "logic": copy.deepcopy({k: v for k, v in vars(self.logic).items() if k not in self._KEEP["logic"]}),
                "raised": dict(self.pending_retreat), "n_steps": len(self.steps), "t": self.t}

    def _restore(self, saved):
        for name in ("state", "logic"):
            obj = getattr(self, name)
            for k in [k for k in vars(obj) if k not in saved[name] and k not in self._KEEP[name]]:
                delattr(obj, k)
            vars(obj).update(copy.deepcopy(saved[name]))
        self.pending_retreat = dict(saved["raised"])
        del self.steps[saved["n_steps"]:]
        self.t = saved["t"]

    # ---- move: the twist a seat asks for (design Part A row 7); a prop already home is "back where it was" as a no-op
    TWIST_RAD = {"prop_home.hopper": 0.5, "tank_filter_seat": 0.5, "prop_home.filter_cartridge": 0.5, "prop_home.filter_holder": 0.5}   # + into the seat, − out of it; the group head keeps motion.LOCK_TWIST_RAD

    def fam_move(self, req, res):
        if req.args.get("back"):
            obj = self.ground(req.args["obj"], ("object",), res, "object")
            if self.state.obj_at[obj.id] == f"prop_home.{obj.id}":
                res.feedback = f"{obj.id} is already back in its place"
                return
        super().fam_move(req, res)

    def _move_prop(self, obj, place_anchor, place_pos, on_prop, hand_pref, res, lift_m=None, twist_rad=None):
        if twist_rad is None:
            origin = self.state.obj_at.get(obj.id, f"prop_home.{obj.id}")
            if place_anchor in self.TWIST_RAD:
                twist_rad = self.TWIST_RAD[place_anchor]
            elif origin in self.TWIST_RAD:
                twist_rad = -self.TWIST_RAD[origin]
            if twist_rad is not None and obj.id == "hopper" and hand_pref is None:
                hand_pref = "right"                                       # the twist off / onto the seat at 1.42 m: the left hand is 1 mm short of it
        return super()._move_prop(obj, place_anchor, place_pos, on_prop, hand_pref, res, lift_m=lift_m, twist_rad=twist_rad)

    SEAT_OF = {"basket_seat": "BASKETS", "funnel_seat": "dosing_funnel"}
    PORTAFILTER_WORDS = ("portafilter", "filter holder", "handle", "basket", "portafilter basket", "basket seat", "basket holder")

    def _place_target(self, req, res, obj):
        """coffee_manual_coverage batch 1: a filter basket "into the portafilter" goes onto the basket seat, the dosing funnel "onto the
        portafilter" onto its rim (the generic rule would pick the first place on the portafilter, the tamper's)."""
        place = re.sub(r"^(?:the|a)\s+", "", (req.args.get("place") or "").strip().lower())
        seat = "basket_seat" if obj.id in self.logic.BASKETS else ("funnel_seat" if obj.id == "dosing_funnel" else None)
        if seat and not req.args.get("back") and place in self.PORTAFILTER_WORDS:
            r = next(x for x in self.g.of_kind("region") if x.anchor == seat)
            if float(np.linalg.norm((self.state.pos(self.g.by_id["portafilter"]) - self.g.by_id["portafilter"].extra["home"])[:2])) > 0.02:
                raise _Reject("precondition_failed", f"portafilter is not at its home spot (it is {self.state.obj_at.get('portafilter')}); its {seat} is defined there")
            res.grounded["place"] = {"phrase": req.args["place"], "ok": True, "entity": r.id, "candidates": [], "reason": "", "frame": "scene"}
            home = self.g.by_id[obj.id].extra["home"]
            if float(np.linalg.norm(r.pos - home)) < 0.005:              # the basket whose home is the seat: back home
                return f"prop_home.{obj.id}", home, None
            return seat, r.pos, "portafilter"
        return super()._place_target(req, res, obj)

    def _riders(self, obj):
        """Props resting on `obj` ride along (Expander._riders), and so does a prop whose home is a place on `obj` while it is at home: the
        basket seated in the portafilter (batch 1) goes with it into the cradle and the group head."""
        riders = set(super()._riders(obj))
        on_obj = [np.asarray(self.g.anchors[r.anchor]["position"], float) for r in self.g.of_kind("region") if r.extra.get("on_object") == obj.id]
        if on_obj:
            here = self.state.pos(obj)
            for o in self.g.of_kind("object"):
                if o.id != obj.id and self.state.obj_at.get(o.id) == f"prop_home.{o.id}" and any(np.linalg.norm(a - o.extra["home"]) < 0.005 for a in on_obj) \
                        and float(np.linalg.norm((self.state.pos(o) - here)[:2])) < 0.02 and self.state.pos(o)[2] > here[2]:
                    riders.add(o.id)
        return sorted(riders)

    # ---- helpers
    def _move_to(self, obj, anchor, res, lift_m=None, hand=None, twist_rad=None):
        if obj.id in self.state.held.values():
            raise _Reject("precondition_failed", f"{obj.id} is already in a hand")
        if anchor == f"prop_home.{obj.id}":
            pos, on_prop = self.g.by_id[obj.id].extra["home"], None
        else:
            places = [r for r in self.g.of_kind("region") if r.anchor == anchor]
            if len(places) != 1:
                raise KeyError(f"_move_to: {anchor!r} is not a place of the scene nor {obj.id}'s home")
            pos, on_prop = places[0].pos, places[0].extra.get("on_object")
        sub = ActionResult(text=res.text, family="move")
        self._move_prop(obj, anchor, pos, on_prop, hand, sub, lift_m=lift_m, twist_rad=twist_rad)
        res.hand = sub.hand
        return sub.feedback

    def _set_part(self, part_id, frac, res, hand=None):
        e = self.g.by_id[part_id]
        c = e.control
        if abs(self.state.joints.get(e.part, 0.0) - (c["closed"] + frac * (c["open"] - c["closed"]))) < 1e-3:
            return False
        args = {"ref": f"the {part_id.replace('_', ' ')}"}
        if 1e-9 < frac < 1.0 - 1e-9:
            args["frac"] = f"{frac * 100:g}%"
        sub = ActionResult(text=res.text, family="open")
        self._open_close(ActionRequest(text=res.text, family="open", args=args, hand=hand), sub, closing=frac <= 1e-9)
        if sub.grounded["target"]["entity"] != part_id:
            raise RuntimeError(f"_set_part: {args['ref']!r} grounded to {sub.grounded['target']['entity']}, not {part_id}")
        res.hand = sub.hand
        return True

    def _dial(self, part_id, setting_text, res, hand=None):
        e = self.g.by_id[part_id]
        if e.kind != "control" or e.control.get("type") not in ("knob", "dial"):
            raise KeyError(f"_dial: {part_id} is not a dial")
        setting = Q.parse_setting(setting_text, e.control)
        sub = ActionResult(text=res.text, family="turn")
        self._turn_to(e, self._setting_to_angle(e, setting), sub, ActionRequest(text=res.text, family="turn", args={}, hand=hand), setting.label)
        res.hand = sub.hand
        return setting

    def _press_key(self, control_id, res, times=1, hand=None, hold_s=None):
        args = {"times": f"{times} times"} if times > 1 else {}
        if hold_s is not None:
            args["hold"] = f"{hold_s:g} s"
        sub = ActionResult(text=res.text, family="press", args=args)
        self._press_entity(self.g.by_id[control_id], ActionRequest(text=res.text, family="press", args=args, hand=hand), sub, hold_max_s=self.CYCLE_HOLD_MAX_S)
        res.hand = sub.hand

    def _key(self, label):
        keys = [e for e in self.g.of_kind("control") if (e.label or "").upper() == label.upper()]
        if len(keys) != 1:
            raise KeyError(f"no single {label} key on {self.g.device_id}")
        return keys[0]

    def _run_chunks(self, chunks, name):
        self._flush_retreat()
        notes, _ = self._emit_chunks(chunks, name)
        self.logic.tick(sum(ch["duration_s"] for ch in chunks))
        return notes

    def _use_tool(self, tool_id, anchor, motion, params, motion_s, res, hand=None, level=None, lift_m=0.10, state_fx=None):
        tool = self.g.by_id[tool_id]
        if self.state.obj_at[tool_id] != f"prop_home.{tool_id}":
            raise _Reject("precondition_failed", f"put {tool_id} back in its place first")
        hand = self._hand_for(self.g.anchors[anchor]["position"], hand)     # the work site picks the hand: the WDT tool's home is left of the
                                                                            # body, the basket right; the left arm cannot reach the basket
        self._flush_retreat()
        self._emit({"id": f"look_{tool_id}", "action": "look_at", "target": f"prop_home.{tool_id}", "duration_s": 0.6, "overlap": True})
        step = {"id": f"{motion}_{tool_id}", "action": "use_tool", "hand": hand, "prop": tool_id, "grasp": self._grasp_for(tool, hand),
                "anchor": anchor, "motion": motion, "params": dict(params), "motion_s": round(motion_s, 3),
                "duration_s": round(sum(display_mod.TOOL_PHASES.values()) + motion_s, 3), "lift_m": lift_m, "mechanism": "assisted_grasp",
                "subject": anchor, "subject_kind": "place"}
        if level:
            step["level"] = list(level)                                      # motion.py runs it over the step's t_motion0 / t_motion1
        if state_fx:
            step["state_fx"] = list(state_fx)
        self._emit(step)
        self.pending_retreat[hand] = f"prop_home.{tool_id}"
        self.state.remember("use_tool", tool)
        res.hand = hand

    def _handle_prop(self, obj, motion, params, motion_s, res, hand, state_fx=None):
        anchor = self.state.obj_at[obj.id]
        self._flush_retreat(except_hand=hand, except_panel=True)          # the hand that set it down stays at it
        self.pending_retreat.pop(hand, None)
        step = {"id": f"{motion}_{obj.id}", "action": "handle_prop", "hand": hand, "prop": obj.id, "grasp": self._grasp_for(obj, hand),
                "motion": motion, "params": dict(params), "motion_s": round(motion_s, 3),
                "duration_s": round(sum(display_mod.TOOL_PHASES.values()) + motion_s, 3), "mechanism": "assisted_grasp",
                "subject": anchor, "subject_kind": "container"}
        if state_fx:
            step["state_fx"] = list(state_fx)
        self._emit(step)
        self.pending_retreat[hand] = anchor
        res.hand = hand

    SINK_TARGETS = (("prop_home.sink", None), ("sink_edge", 0.0))       # over the basin (the sink's own pour point, rim 0.12 m up), then over
                                                                          # its near-right corner at rim height (scene anchor sink_edge)
    UNDER_OUTLET = "hot_water_place"      # where a vessel the sink is out of reach for is set first: the basin is reachable from there (_hot_rinse)

    def _pour_out(self, obj, res, hand=None):
        """Returns (amount, via): via is UNDER_OUTLET when the vessel was set there first (whole-plan review, Important 7: the Task 9
        drip-tray fallback is gone; nothing poured "into the sink" ends in the drip tray)."""
        cid = self.logic.container_of(obj)
        counted = self.logic.ledger.unit[cid] not in POUR_RATE             # pucks: the knock box (16 × 15 cm) does not fit under the outlet
        saved = self._save()
        step = self._pour_all(obj, "sink", res, hand, counted)
        if self._aim_at_sink(step, obj):
            return step["amount"], None
        if counted:
            raise _Reject("precondition_failed", f"sink is out of reach for {obj.id}")
        self._restore(saved)
        if self.state.obj_at[obj.id] == self.UNDER_OUTLET:
            raise RuntimeError(f"{obj.id} reaches the sink from neither its basin nor its edge from under the hot water outlet")
        self._move_to(obj, self.UNDER_OUTLET, res, hand=hand)
        step = self._pour_all(obj, "sink", res, None, counted)
        if not self._aim_at_sink(step, obj):
            raise RuntimeError(f"{obj.id} reaches the sink neither from where it stood nor from under the hot water outlet")
        return step["amount"], self.UNDER_OUTLET

    def _aim_at_sink(self, step, obj):
        """Aim the emitted pour step over the basin, else over the sink's near edge, whichever the executor reaches first; False if neither."""
        for over, over_z in self.SINK_TARGETS:
            if over != step["over"]:
                self._retarget(step, obj, over, over_z)
            if self._reach_error(step) is None:
                return True
        return False

    def _pour_all(self, obj, into, res, hand, counted):
        """One pour step of everything `obj` holds into the ledger row `into` (logic.emptying), aimed at the sink; the stream effect is
        left out for a prop without a stream mesh (the knock box, the portafilter, the glass). Returns the step."""
        held = self.logic.ledger.contents[self.logic.container_of(obj)]
        sub = ActionResult(text=res.text, family="pour")
        self.logic.emptying = into
        try:
            self._pour(ActionRequest(text=res.text, family="pour", args={}, hand=hand), sub, obj, self.g.by_id["sink"], max(held, key=held.get), None,
                       carrier=None, rate=self.logic.COUNT_POUR_RATE if counted else None, tilt_deg=self.logic.DUMP_TILT_DEG if counted else None)
        finally:
            self.logic.emptying = None
        step = self.steps[-1]
        if step["fx"] not in self.logic.prop_fx_ids():
            del step["fx"]
        res.hand = sub.hand
        return step

    def _retarget(self, step, obj, over, over_z):
        """Aim an emitted pour step at another anchor (rim height `over_z`; None keeps it): the hand nearest the prop and the new pour
        point pours (_hand_for), with its grasp; the raised hand and the step's subject follow."""
        pos = self.g.anchors[over]["position"]
        self.pending_retreat.pop(step["hand"], None)
        hand = self._hand_for(self.state.pos(obj), None, also=[pos])
        step.update({"hand": hand, "grasp": self._grasp_for(obj, hand), "over": over})
        if over_z is not None:
            step["over_z"] = float(over_z)
        if self._subject_camera:
            step["subject"], step["subject_kind"] = over, self._subject_kind(over)
        self.pending_retreat[hand] = over

    def _reach_error(self, step):
        """The executor's reach check of one step (motion.reach_error: the step compiled alone with the props where they stand)."""
        at = {pid: a for pid, a in self.state.obj_at.items() if not a.startswith("prop_home.")}
        return motion_mod.reach_error([step], self.g.scene_name, self.g.info, initial_at=at)


    def _amount(self, qty_text, substance, src_cid, unit):
        """Expander._amount plus counts in a counted unit ("1 tablet", "2 pucks"): what the tablet tub and the knock box hold."""
        m = re.fullmatch(r"(\d+)\s+(tablet|puck)s?", qty_text or "")
        if m and m.group(2) == unit:
            return float(m.group(1)), unit
        return super()._amount(qty_text, substance, src_cid, unit)

    def _check(self, reason):
        if reason:
            raise _Reject("precondition_failed", reason)

    def _object(self, req, res, slot="target"):
        return self.ground(req.args["ref"], ("object",), res, slot)

    @staticmethod
    def _grams(text):
        q = Q.parse_quantity(text)
        if q.kind != "mass" or q.base <= 0:
            raise ValueError(f"{text!r}: give an amount of grams above 0")
        return q.base

    # ---- minimal-actions plan Task 4: the primitives that read the logic's conditions and readings
    def _fam_wait_timed(self, req, res):
        """wait <dur> (the generic wait), or wait until <cond> (for at most <dur>): the logic's wait_until slices the wait at the condition's
        crossing; a condition nothing running can bring about, or one not reached within the cap (60 s unless given), is refused and the
        world restored (CoffeeExpander.run)."""
        if "cond" not in req.args:
            return super().fam_wait(req, res)
        cond = " ".join(req.args["cond"].split())
        cap = Q.parse_duration(req.args["dur"]) if "dur" in req.args else self.logic.WAIT_CAP_S
        try:
            chunks = self.logic.wait_until(cond, cap)
        except WaitRefused as e:
            raise _Reject("precondition_failed", str(e))
        total = sum(ch["duration_s"] for ch in chunks)
        said = self.logic.condition_id_text(cond)
        res.normalized.update({"condition": cond, "duration_s": round(total, 3), "cap_s": cap})
        if not chunks:
            res.feedback = f"{said} already holds: no wait"
            return
        self._flush_retreat()
        notes, all_effects = self._emit_chunks(chunks, "wait")
        self.logic.tick(total)
        res.feedback = f"waited {total:g} s until {said}" + (f"; {'; '.join(notes)}" if notes else "") + (f"; effects {all_effects}" if all_effects else "")

    def fam_read(self, req, res):
        """read / check <ref>: look at it and say what it reads; nothing changes."""
        words, values, anchor, cid = self.logic.read(req.args["ref"])
        if cid is not None and cid in self.g.by_id:                       # the thing read is grounded like any target (the record, the pair matrix)
            res.grounded["target"] = {"phrase": req.args["ref"], "ok": True, "entity": cid, "candidates": [cid], "reason": "", "frame": "reading"}
        self._flush_retreat()
        self._emit({"id": "read_look", "action": "look_at", "target": anchor, "duration_s": 0.8})
        self._emit({"id": "read_hold", "action": "idle", "duration_s": 0.6})
        res.normalized.update({"reading": values, "anchor": anchor})
        res.feedback = words

    def fam_turn(self, req, res):
        """The generic turn, plus the state effects the logic attaches to the dial's final position (the milk film on the wand when the
        steam dial leaves steam after foaming) on the last rotate step."""
        super().fam_turn(req, res)
        fx = self.logic.knob_state_fx()
        if fx:
            last = next((st for st in reversed(self.steps) if st["action"] == "rotate"), self.steps[-1] if self.steps else None)
            if last is not None:
                last["state_fx"] = last.get("state_fx", []) + fx

    # ---- families 1–9 (design 2026-10-19-coffee-machine-exemplar-design.md, table rows 1–9)
    # ---- pour (design Part A row 8): amounts, "everything", "half", "up to <level>", "slowly"; the sink empties; a slid-out tray / tank is tipped
    PART_ROWS = ("drip_tray", "water_tank")                               # device parts that are ledger rows: slid out, tipped where they stand
    TRAY_EMPTY_S = 2.0                                                    # the drip tray is tipped out over the sink in ≈ 2 s (plan 3 Task 1)

    def fam_pour(self, req, res):
        a = req.args
        qty, substance, manner = a.get("pourqty"), a.get("substance"), a.get("manner")
        if substance is not None:
            substance = re.sub(r"^(?:the|some)\s+", "", substance.strip().lower()) or None      # "half of the milk": the article is not part of the substance
        src = self.ground(a["src"], ("object", "part"), res, "source")
        dst = self.ground(a["dst"], ("object", "region"), res, "destination")
        L = self.logic.ledger
        if src.kind == "part":
            return self._tip_part(src, dst, qty, res)
        src_cid, dst_cid = self.logic.container_of(src), self.logic.container_of(dst)
        if dst_cid == "water_tank" and self.logic.parts_open.get("water_tank", 0.0) < 0.5:
            raise _Reject("precondition_failed", "slide water_tank out first")
        if dst.id == "sink":
            if qty not in (None, "everything", "all"):
                raise _Reject("unsupported", "a pour into sink empties the source: say everything")
            if src_cid is None or L.amount(src_cid) <= 1e-9:
                raise _Reject("precondition_failed", f"{src.id} is empty")
            held = L.words(src_cid)
            moved, via = self._pour_out(src, res, hand=req.hand)
            self.logic.on_emptied(src_cid)
            res.normalized.update({"moved": round(moved, 3), "via": via})
            res.feedback = (f"set {src.id} under the hot water outlet (sink is out of reach from where it stood) and " if via else "") + \
                f"poured {held} from {src.id} into sink: {src.id} is empty"
            return
        if qty in ("everything", "all"):
            qty_text = None
        elif qty == "half":
            qty_text = "half"
        elif qty and qty.startswith("up to "):
            if dst_cid is None:
                raise _Reject("unsupported", f"{dst.id} is not a container")
            level = Q.parse_quantity(qty[6:])
            have, unit = L.amount(dst_cid), L.unit[dst_cid]
            need = level.base - have
            if need <= 1e-9:
                raise _Reject("precondition_failed", f"{dst.id if dst.id in self.g.by_id else self.logic.container_words(dst_cid)} already holds {have:g} {unit}")
            qty_text = f"{need:g} {unit}"
            res.normalized["level"] = level.base
        else:
            qty_text = qty
        rate = tilt = over_z = None
        if src_cid is not None and L.unit[src_cid] not in POUR_RATE:          # counted units (tablets, pucks) leave one per second
            rate = self.logic.COUNT_POUR_RATE
        if src.id == "descaler":
            tilt = self.logic.DESCALER_TILT_DEG
        if dst_cid == "water_tank":
            over_z = self.state.joints["water_tank"]                          # the pour point rises with the slid-out tank
        rosetta = False
        if manner == "slowly":
            rate, tilt = self.logic.MILK_POUR_MLS, self.logic.MILK_TILT_DEG
            if src.id == "jug" and dst_cid is not None:
                rosetta = self.logic.plan_rosetta(dst_cid)
        self._pour(req, res, src, dst, substance, qty_text, carrier=None, rate=rate, tilt_deg=tilt, over_z=over_z)
        if manner == "slowly":
            res.normalized["rosetta"] = rosetta
            res.feedback = res.feedback.replace("poured", "poured slowly", 1) + ("; a rosetta on the crema" if rosetta else "")

    def _tip_part(self, part, dst, qty, res):
        """The drip tray or the water tank, slid out, tipped into the sink where it stands (the executor cannot lift a part off its
        slide: an abstraction accepted in plan 2): the person holds it out for the pour's time while the ledger empties it."""
        cid = part.id
        if cid not in self.PART_ROWS:
            raise _Reject("unsupported", f"{cid} holds nothing to pour")
        if self.logic.parts_open.get(cid, 0.0) < 0.5:
            raise _Reject("precondition_failed", f"slide {cid} out first")
        if dst.id != "sink":
            raise _Reject("unsupported", f"{cid} is tipped out into sink only")
        if qty not in (None, "everything", "all"):
            raise _Reject("unsupported", f"{cid} is tipped out whole: say everything")
        L = self.logic.ledger
        if L.amount(cid) <= 1e-9:
            raise _Reject("precondition_failed", f"{cid} is already empty")
        held = L.words(cid)
        moved, levels = self.logic.empty_part(cid)
        step = {"id": f"empty_{cid}", "action": "idle", "duration_s": round(max(1.0, moved / POUR_RATE["mL"]), 2), "look": "sink_in"}
        if cid == "drip_tray":
            step["duration_s"] = self.TRAY_EMPTY_S
            if self._subject_camera:
                step["subject"], step["subject_kind"] = "tray_lip", self._subject_kind("tray_lip")
        if levels:
            step["level"] = levels
        self._flush_retreat()
        self._emit(step)
        res.normalized.update({"container": cid, "moved": round(moved, 3)})
        res.feedback = f"tipped {held} from {cid} into sink: {cid} is empty"

    def fam_add(self, req, res):
        """add <qty> of <substance> into <dst>: the generic add (ice with the scoop, beans, milk, water, grounds from their own containers), plus
        cleaning tablets from the tub — a counted unit, one tablet per second."""
        substance = re.sub(r"^(?:the|some)\s+", "", req.args["substance"].strip().lower())
        if SUBSTANCE_KEYS.get(substance, substance) == "tablet":
            dst = self.ground(req.args["dst"], ("object", "region"), res, "destination")
            res.grounded["source"] = {"phrase": substance, "ok": True, "entity": "tablet_tub", "candidates": [], "reason": "", "frame": "substance"}
            self._pour(req, res, self.g.by_id["tablet_tub"], dst, "tablet", req.args.get("qty"), carrier=None, rate=self.logic.COUNT_POUR_RATE)
            return
        super().fam_add(req, res)

    # ---- grind (design Part A row 11): the push against the cradle switch; the dial dose runs by itself, an amount is held
    GRIND_PUSH = {"lift_m": 0.01, "taps": 1}                              # one nudge of the basket in the cradle: the switch

    def fam_grind(self, req, res):
        target = next((pid for pid in ("portafilter", "dosing_cup") if self.state.obj_at.get(pid) == "cradle_rest"), None)
        if target is None:
            raise _Reject("precondition_failed", "set portafilter or dosing_cup in the grinder cradle first")
        g = self._grams(req.args["qty"]) if "qty" in req.args else None
        self._check(self.logic.check_grind(target, g if g is not None else self.logic.dose_g()))
        obj = self.g.by_id[target]
        hand = self._hand_for(self.state.pos(obj), req.hand)
        self.logic.arm_dose(target)
        self._handle_prop(obj, "tap", dict(self.GRIND_PUSH), 0.5, res, hand)
        L = self.logic.ledger
        if g is None:
            res.normalized.update({"dose_g": round(self.logic.dose_g(), 3)})
            res.feedback = f"pushed {target} against the grinder cradle switch: the grinder doses {self.logic.dose_g():g} g by itself"
            return
        chunks = self.logic.grind_plan(g, target)
        notes, _ = self._emit_chunks(chunks, "grind")                     # the hand holds the basket in: no retreat first
        self.logic.tick(sum(ch["duration_s"] for ch in chunks))
        res.normalized.update({"grams": round(g, 3), "ground_g": round(L.amount(target, "grounds"), 3)})
        res.feedback = f"held {target} against the grinder cradle switch for {g / self.logic.GRIND_RATE_G_S:g} s: ground {L.amount(target, 'grounds'):g} g into it; " \
                       f"hopper holds {L.amount('hopper', 'beans'):g} g of beans"

    # ---- knock (design Part A row 14): the portafilter on the knock box bar, tapped twice
    def fam_knock(self, req, res):
        self._check(self.logic.check_knock())
        pf = self.g.by_id["portafilter"]
        fx = self.logic.on_knock()
        hand = self._hand_for(self.state.pos(pf), req.hand)
        self._handle_prop(pf, "tap", {"lift_m": 0.03, "taps": 2}, 2 * 0.4, res, hand, state_fx=fx or None)
        n = self.logic.knock_box_pucks()
        res.normalized.update({"knock_box_pucks": n})
        res.feedback = f"tapped portafilter twice on the knock box: the puck dropped into knock_box ({n:g} puck{'s' if n != 1 else ''})"

    # ---- families 10–18 (design table rows 10–18): portafilter and brewing
    # The tools over the basket (whole-plan review, Critical 1): tamp_on_basket is the basket rim at the portafilter's home; the grounds
    # column stands on the basket floor GROUNDS_FLOOR_M under the rim (build_props.portafilter: the column from z0 + 0.006 to the rim at
    # z0 + 0.031), its height the level entry's height_m × amount / capacity (22 mm at 22 g). The working ends are the props' origins:
    # the tamper's base, the WDT tool's needle tips (32 mm needles, the handle from 30 mm up).
    GROUNDS_FLOOR_M = 0.025              # the basket floor under the rim
    TAMPER_START_M = 0.003               # the tamper base starts its press just above the rim
    WDT_DEPTH = 0.5                      # the needle tips stir at half the heap's height (18 g: rim − 16 mm)

    def _column_m(self, lv, v):
        """The grounds column's top relative to the rim (tamp_on_basket), for `v` g in the level entry `lv`'s container."""
        return lv["height_m"] * v / lv["capacity"] - self.GROUNDS_FLOOR_M

    def fam_distribute(self, req, res):
        """distribute the grounds (with the WDT tool): stir three 12 mm circles in the basket with the WDT tool, its needle tips at half
        the heap's height (in the grounds), put it back."""
        self._check(self.logic.check_distribute())
        turns = 3
        lv = self.logic.level_entry("portafilter", self.logic.ledger.amount("portafilter", "grounds"), 0.0)
        tips = -self.GROUNDS_FLOOR_M + self.WDT_DEPTH * (self._column_m(lv, lv["v0"]) + self.GROUNDS_FLOOR_M)
        self._use_tool("wdt_tool", "tamp_on_basket", "stir", {"radius_m": 0.012, "turns": turns, "above_m": round(tips, 4)}, turns * 0.6, res,
                       hand=req.hand)
        self.logic.on_distribute()
        res.normalized.update({"turns": turns})
        res.feedback = f"distributed the {self.logic.ledger.amount('portafilter', 'grounds'):g} g of grounds in portafilter with wdt_tool and put it back"

    WASH_STROKE = {"axis": [1.0, 0.0, 0.0], "length_m": 0.05, "strokes": 3}
    WASH_PART_SITES = {"drip_tray": ("tray_lip", {"above_m": 0.012}), "water_tank": ("tank_fill", {"above_m": 0.0, "shift_xy_m": [0.0, -0.02]})}
    SKIP_SHOWN_S = 3.0                   # a time skip is one short idle step in the video, the clock jumps (the record keeps skip_s)

    def fam_wash(self, req, res):
        """wash / scrub <object> (with the brush): a prop goes onto the wash spot in front of the machine, the brush scrubs it with three
        strokes and it goes back to its place; a slid-out part is scrubbed where it stands (coffee_manual_coverage batch 2)."""
        e = self.ground(req.args["ref"], ("object", "part"), res, "target")
        pid = e.part if e.kind == "part" else e.id
        self._check(self.logic.check_wash(pid))
        strokes = self.WASH_STROKE["strokes"]
        if e.kind == "part":
            anchor, place = getattr(self.logic, "WASH_PART_SITES", self.WASH_PART_SITES)[pid]
            fx = self.logic.on_wash(pid)
            self._use_tool("grinder_brush", anchor, "stroke", {**place, **self.WASH_STROKE}, strokes * 0.5, res, hand=req.hand, state_fx=fx or None)
            res.feedback = f"scrubbed {pid} with grinder_brush ({strokes} strokes) where it stands and put the brush back"
            return
        prev = self.state.obj_at[e.id]                                     # from wherever it stands (a pried-out basket beside the machine), and back there
        self._move_to(e, "wash_spot", res)
        fx = self.logic.on_wash(e.id)
        height = float(e.extra["size"][2])
        self._use_tool("grinder_brush", "wash_spot", "stroke", {"above_m": round(height, 4), **self.WASH_STROKE}, strokes * 0.5, res, state_fx=fx or None)
        self._move_to(e, prev, res)
        res.normalized.update({"strokes": strokes})
        res.feedback = f"washed {e.id}: scrubbed it with grinder_brush in front of the machine ({strokes} strokes) and put it back"

    def fam_soak(self, req, res):
        """soak <object> in <vessel> (for <dur>): the prop dropped into the vessel's water; it is clean when lifted out after the time."""
        e = self.ground(req.args["ref"], ("object",), res, "target")
        vessel = self.ground(req.args["dst"], ("object",), res, "place")
        self._check(self.logic.check_soak(e.id, vessel.id))
        need = Q.parse_duration(req.args["dur"]) if req.args.get("dur") else None
        self._move_to(e, self.logic.soak_place(vessel.id), res)
        need = self.logic.on_soak(e.id, vessel.id, need)
        res.normalized.update({"vessel": vessel.id, "need_s": need})
        res.feedback = f"{e.id} soaks in {vessel.id}: it is clean once lifted out after {need / 60:g} minutes (wait {need / 60:g} minutes, then move it)"

    def fam_wait(self, req, res):
        if "cond" not in req.args:
            dur = Q.parse_duration(req.args["dur"])
            if dur >= self.logic.SKIP_MIN_S and self.logic.check_skip() is None:   # batch 2: a long wait with the machine idle is a time skip;
                res.normalized.update({"duration_s": dur, "skip_s": dur})               # with something running it is the timed wait as before
                self._flush_retreat()
                self._emit({"id": "skip", "action": "idle", "duration_s": self.SKIP_SHOWN_S, "skip_s": float(dur), "caption": f"{dur / 60:g} minutes later"})
                self.logic.skip_time(dur)
                res.feedback = f"{dur / 60:g} minutes pass (the machine idle; shown as {self.SKIP_SHOWN_S:g} s)"
                return
        return self._fam_wait_timed(req, res)

    def fam_press_together(self, req, res):
        """press <k1> and <k2> (and <k3>) together (for <dur>): the keys pressed one per hand (a third key by the right hand after its
        first), each held <dur>; the logic decides the mode (coffee_manual_coverage batch 4)."""
        keys = [self.ground(re.sub(r"\s+keys?$", " key", req.args[k].strip()), ("control",), res, k) for k in ("k1", "k2", "k3") if req.args.get(k)]
        labels = [(e.label or "").lower() for e in keys]
        if len(set(labels)) != len(labels):
            raise ValueError("name different keys to press together")
        hold = Q.parse_duration(req.args["dur"]) if req.args.get("dur") else 0.3
        if not 0.05 <= hold <= 10.0:
            raise ValueError(f"keys are held together 0.05–10 s, not {hold:g} s")
        self._check(self.logic.check_press(keys[0]))
        note = self.logic.on_press_combo(labels, hold)
        order = sorted(keys, key=lambda e: float(e.pos[0]))
        hands = ["left"] + ["right"] * (len(order) - 1)
        self._flush_retreat()
        for e, hand in zip(order, hands):
            name = e.id.replace("key_", "")
            depth = max(0.0005, e.control["activation_m"] - 0.0001)
            self._approach(hand, e, "index_point", 0.05, 0.012, name)
            step = {"id": f"press_{name}", "action": "press", "hand": hand, "target": e.anchor, "depth_m": round(depth, 4), "duration_s": 0.4,
                    "hold_s": round(hold, 2), "mechanism": "contact_dynamics", "device_part": e.part}
            fx = self.logic.press_state_fx() if hasattr(self.logic, "press_state_fx") else []
            if fx:
                step["state_fx"] = fx
            changes = self.logic._scale_display() if e is order[-1] and hasattr(self.logic, "_scale_display") else {}   # the combination's display change
            self._emit(self._display(step, changes))
            self._release(hand, e, name)
            self.state.remember("press", e)
        res.hand = hands[-1]
        res.normalized.update({"keys": labels, "hold_s": hold})
        res.feedback = f"pressed {' + '.join(l.upper() for l in labels)} together for {hold:g} s: {note}"

    def fam_date_dial(self, req, res):
        """set the date dial <n> months ahead: the holder's ring twisted where it stands in the slid-out tank (batch 3)."""
        self._check(self.logic.check_date_dial())
        n = int(str(req.args["n"]).strip())
        if not 1 <= n <= 12:
            raise ValueError(f"the date ring is set 1 to 12 months ahead, not {n}")
        holder = self.g.by_id["filter_holder"]
        hand = self._hand_for(self.state.pos(holder), req.hand or "left")    # the left hand unless told otherwise: the right one's wrist ended
        self._handle_prop(holder, "twist", {"angle_rad": round(0.52 * n, 3)}, 0.8, res, hand)   # 5 cm past the arm turning the ring in the slid-out tank (bake 552471)
        self.logic.on_date_dial(n)
        res.normalized.update({"months": n})
        res.feedback = f"set filter_holder's date ring {n} months ahead"

    def fam_trim(self, req, res):
        """trim the dose (with the Razor): the Razor's shoulders on the basket rim, one twist of the blade across the tamped puck, the excess
        over the basket's dose scraped off (the grounds column sinks to the dose), the Razor put back (coffee_manual_coverage batch 1)."""
        self._check(self.logic.check_trim())
        nominal = self.logic.nominal_g()
        excess, level = self.logic.on_trim()
        self._use_tool("razor", "tamp_on_basket", "twist", {"angle_rad": 0.8, "above_m": 0.0}, 1.4, res, hand=req.hand, level=level or None)
        res.normalized.update({"excess_g": round(excess, 3), "dose_g": nominal})
        res.feedback = f"trimmed the puck in portafilter to {nominal:g} g with razor ({excess:g} g scraped into knock_box) and put it back"

    def fam_tamp(self, req, res):
        """tamp the grounds lightly / firmly / with <N> kg: press the tamper down on the basket, from just above the rim through the heap
        top to the tamped puck's top (the column sinks to it over the descent + hold, motion.py t_level1), hold, put it back."""
        kpa = self.logic.tamp_pressure(req.args["pressure"])
        self._check(self.logic.check_tamp())
        level = self.logic.on_tamp(kpa)
        hold = 0.6
        puck = self._column_m(level[0], level[0]["v1"])                     # 18 g firmly: 14.73 mm over the floor = rim − 10.3 mm
        params = {"depth_m": round(self.TAMPER_START_M - puck, 4), "hold_s": hold, "above_m": self.TAMPER_START_M}
        self._use_tool("tamper", "tamp_on_basket", "press_down", params, hold + 0.6, res, hand=req.hand, level=level)
        res.normalized.update({"kpa": kpa, "puck_g_level": level[0]["v1"]})
        res.feedback = f"tamped the grounds in portafilter at {kpa:g} kPa with tamper and put it back"

    # ---- families 20–28 (design table rows 20–28): milk and water
    WAND_AXIS = [-0.3746, 0.0, 0.9272]   # up the steam wand at rest: 22° from vertical, leaning toward the machine (build_coffee_machine.py)
    _WIPE = {"wand": ("steam_wand", "wand_wipe", {"axis": WAND_AXIS, "above_m": 0.0}),
             "tray": ("drip_tray", "tray_lip", {"axis": [1.0, 0.0, 0.0], "above_m": 0.012}),
             "machine": ("machine", "deck_place", {"axis": [1.0, 0.0, 0.0], "above_m": 0.005, "shift_xy_m": [0.030, 0.005]}),
             "counter": ("counter", "counter_wipe", {"axis": [1.0, 0.0, 0.0], "above_m": 0.0}),
             "portafilter": ("portafilter", "tamp_on_basket", {"axis": [1.0, 0.0, 0.0], "above_m": 0.0}),          # batch 6: the rim and the basket, dried
             "group": ("group_head", "group_locked", {"axis": [1.0, 0.0, 0.0], "above_m": 0.045}),                  # the shower screen (the portafilter's basket-top height)
             # allen_espresso_room (2026-12-03): the Linea station's hot water wand, the drain well under the slid-out tray, the lifted grill
             "hot_water_wand": ("hot_water_wand", "hot_water_place", {"axis": [0.0, 0.0, 1.0], "above_m": 0.070, "length_m": 0.05}),
             "drain_well": ("drain_well", "drain_well", {"axis": [1.0, 0.0, 0.0], "above_m": 0.0}),
             "grill": ("drain_grill", "grill_handle", {"axis": [1.0, 0.0, 0.0], "above_m": 0.0, "shift_xy_m": [0.0, 0.05]})}
    WIPE_SITES = {"steam wand": _WIPE["wand"], "wand": _WIPE["wand"], "drip tray": _WIPE["tray"], "tray": _WIPE["tray"],
                  "machine": _WIPE["machine"], "coffee machine": _WIPE["machine"], "counter": _WIPE["counter"],
                  "portafilter": _WIPE["portafilter"], "portafilter rim": _WIPE["portafilter"], "rim": _WIPE["portafilter"], "basket": _WIPE["portafilter"],
                  "filter basket": _WIPE["portafilter"], "2 cup basket": _WIPE["portafilter"], "1 cup basket": _WIPE["portafilter"], "portafilter dry": _WIPE["portafilter"],
                  "basket dry": _WIPE["portafilter"], "group head": _WIPE["group"], "shower screen": _WIPE["group"], "group": _WIPE["group"],
                  "hot water wand": _WIPE["hot_water_wand"], "hot water nozzle": _WIPE["hot_water_wand"], "hot-water wand": _WIPE["hot_water_wand"],
                  "hot water spout": _WIPE["hot_water_wand"], "tea wand": _WIPE["hot_water_wand"], "drain well": _WIPE["drain_well"], "drain": _WIPE["drain_well"],
                  "tray well": _WIPE["drain_well"], "drain grill": _WIPE["grill"], "grill": _WIPE["grill"], "tray grill": _WIPE["grill"], "grate": _WIPE["grill"]}
    # wipe <surface> → (logic target, the anchor, the stroke's axis / placement). The cloth's working end is its underside = its origin
    # (whole-plan review, Critical 1 / 2): wand_wipe is the stroke's centre beside the wand (the tip + 2 cm up its axis, 7 cm toward the
    # person: the flat 12 cm cloth's +Y edge 3 mm off the milk film, never through the wand), the stroke runs up and down the wand's
    # own axis; on the drip tray grid (tray_lip is the lip's front, the grid top 12 mm higher: cup_place); on the cup-warming deck's
    # side rails (deck_place + 5 mm), 3 cm right of the deck's centre and 5 mm back so it clears the cleaning disc at the deck's left
    # end and the seated hopper; on the counter (counter_wipe, clear of the WDT tool's home)
    WIPE_STROKE = {"length_m": 0.08, "strokes": 3}                       # design row 22: stroke ×3 (0.5 s each)
    WIPE_IDS = {"machine": "coffee_machine", "group_head": "the group head"}                              # the entity a wiped target is named by (the session humanizes ids)

    def _handle_vessel(self, req, res, motion, params, motion_s):
        """swirl / tap: the jug (or, batch 6, a cup or glass holding a drink) picked up where it stands and handled in place (one
        handle_prop step); a hand raised elsewhere retreats first, the hand that just set it down does it straight away."""
        obj = self.ground(req.args.get("ref") or "the jug", ("object",), res, "target") if req.args.get("ref") and "milk" not in req.args["ref"] else self.g.by_id["jug"]
        if obj.id == "jug":
            self._check(self.logic.check_handle_jug())
        elif obj.id not in self.logic.CUPS:
            raise _Reject("unsupported", f"swirl or tap the jug, a cup or a glass, not {obj.id}")
        elif self.logic.ledger.amount(obj.id) <= 1e-9:
            raise _Reject("precondition_failed", f"{obj.id} is empty")
        hand = self._hand_for(self.state.pos(obj), req.hand)
        if self.pending_retreat.get(hand) not in (None, self.state.obj_at[obj.id]):
            self._flush_retreat()
        self._handle_prop(obj, motion, params, motion_s, res, hand)
        return obj.id

    def fam_swirl(self, req, res):
        """swirl the jug (a cup, a glass): two 15 mm circles where it stands (the foam smooths into the milk)."""
        turns = 2
        cid = self._handle_vessel(req, res, "swirl", {"radius_m": 0.015, "turns": turns}, turns * 0.5)
        if cid == "jug":
            self.logic.on_swirl()
        res.feedback = f"swirled {cid} twice where it stands" + (": the foam is smooth" if cid == "jug" else "")

    def fam_tap(self, req, res):
        """tap the jug (a cup, a glass) on the counter: lift it 3 cm and tap it down twice where it stands (the big bubbles pop)."""
        taps = 2
        cid = self._handle_vessel(req, res, "tap", {"lift_m": 0.03, "taps": taps}, taps * 0.4)
        if cid == "jug":
            self.logic.on_tap()
        res.feedback = f"tapped {cid} twice on counter" + (": the big bubbles are gone" if cid == "jug" else "")

    TIP_TWIST_RAD = 1.2                                                     # the spanner's turn on the wand tip, either way

    def fam_unscrew_tip(self, req, res):
        """unscrew the steam wand tip (with the cleaning tool): the tool's spanner twists the tip off at the wand (batch 5)."""
        self._check(self.logic.check_tip("unscrew"))
        fx = self.logic.on_tip(False)
        self._use_tool("cleaning_tool", "wand_tip_seat", "twist", {"angle_rad": -self.TIP_TWIST_RAD, "above_m": 0.0}, 1.2, res, hand=req.hand, state_fx=fx or None)
        res.feedback = "unscrewed the steam wand's tip with cleaning_tool and put the tool back"

    def fam_screw_tip(self, req, res):
        """screw the tip back on: the left hand by default. Each hand turns the spanner toward the body (the right hand -1.2 rad to
        unscrew, the left +1.2 to screw on); the right hand turning +1.2 rad at the wand left its wrist 2.3 cm short (bake 552347)."""
        self._check(self.logic.check_tip("screw"))
        fx = self.logic.on_tip(True)
        self._use_tool("cleaning_tool", "wand_tip_seat", "twist", {"angle_rad": self.TIP_TWIST_RAD, "above_m": 0.0}, 1.2, res, hand=req.hand or "left", state_fx=fx or None)
        res.feedback = "screwed the steam wand's tip back on with cleaning_tool and put the tool back"

    def fam_serve(self, req, res):
        """serve <vessel>: the drink's vessel set down on the serving spot at the counter's front (coffee_sim_realism Task 5, 2026-12-02)."""
        e = self.ground(req.args["ref"], ("object",), res, "target")
        if e.id not in self.logic.CUPS:
            raise _Reject("precondition_failed", f"{e.id} is not a drink's vessel (a cup, the glass cup or the glass)")
        if self.logic.ledger.amount(e.id) <= 1e-9:
            raise _Reject("precondition_failed", f"{e.id} is empty: nothing to serve")
        self._move_to(e, "serve_spot", res)
        res.feedback = f"served {e.id}: set down on the serving spot"

    def fam_clear_tip(self, req, res):
        self._check(self.logic.check_tip("clear"))
        self.logic.on_tip_cleared()
        self._use_tool("cleaning_tool", "wand_tip_seat", "stir", {"radius_m": 0.002, "turns": 3, "above_m": 0.0}, 1.5, res, hand=req.hand)
        res.feedback = "worked cleaning_tool's pin through the steam wand tip's holes and put the tool back: the wand is clear"

    def fam_wipe(self, req, res):
        """wipe <surface> (with the cloth): three strokes of the cloth over the steam wand (swung in), the drip tray, the machine or the
        counter; the brush forms: the grinder brush through the throat with the hopper and the upper burr out."""
        if "ref" not in req.args:
            return self._brush(req, res)
        phrase = re.sub(r"^(?:the|a)\s+", "", " ".join(req.args["ref"].lower().split()))
        if phrase not in self.WIPE_SITES:
            raise ValueError(f"cannot wipe {req.args['ref']!r}: the cloth wipes the steam wand, the drip tray, the machine, the counter, the portafilter or the group head")
        target, anchor, place = self.WIPE_SITES[phrase]
        if target == "steam_wand" and getattr(self.logic, "WAND_AXIS", None):    # allen_espresso_room: the Linea's wand leans the other way
            place = {**place, "axis": list(self.logic.WAND_AXIS)}
        if target == "steam_wand" and self.logic.parts_open.get("steam_wand", 0.0) > 0.05:
            raise _Reject("precondition_failed", "swing steam_wand in first")
        self._check(self.logic.check_wipe(target))
        fx = self.logic.on_wipe(target)
        strokes = self.WIPE_STROKE["strokes"]
        self._use_tool("cloth", anchor, "stroke", {**copy.deepcopy(place), **self.WIPE_STROKE}, strokes * 0.5, res, hand=req.hand, state_fx=fx)
        res.normalized.update({"target": target, "anchor": anchor, "strokes": strokes})
        res.feedback = f"wiped {self.WIPE_IDS.get(target, target)} with cloth ({strokes} strokes) and put it back" + ("; the milk film is gone" if fx else "")

    def _brush(self, req, res):
        self._check(self.logic.check_brush())
        fx = self.logic.on_grinder_cleaned()
        strokes = 3
        self._use_tool("grinder_brush", "burr_seat", "stroke", {**copy.deepcopy(self.BRUSH_IN_THROAT), "strokes": strokes}, strokes * 0.5, res, hand=req.hand,
                       state_fx=fx)
        res.normalized.update({"strokes": strokes})
        res.feedback = f"brushed the grinder throat with grinder_brush ({strokes} strokes) and put it back: the grinder is clean"

    PART_ROWS = ("drip_tray", "water_tank")                               # device parts that are ledger rows: slid out to be emptied
    TRAY_EMPTY_S = 2.0                                                    # the drip tray is tipped out over the sink in ≈ 2 s (plan 3 Task 1), not mL / 60

    BRUSH_IN_THROAT = {"axis": [1.0, 0.0, 0.0], "length_m": 0.03, "above_m": 0.0247, "shift_xy_m": [0.0158, 0.0], "tilt_rotvec": [0.0, -0.7854, 0.0]}
