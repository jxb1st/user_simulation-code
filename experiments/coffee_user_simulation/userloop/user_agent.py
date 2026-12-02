"""The simulated user: IVG CookSim's cook harness at the protocol level — the per-turn system prompt (HUMAN_VLM_SYSTEM's sections in
order, re-rendered every turn with the live state), the user message (the persona card + "Stay in character…" + the task reminder),
the reply contract (utterance / assistant_error_call / move / close_conversation / plan_update) and apply_fix's queue edits."""
from dataclasses import dataclass, field

from userloop import cases, constants as C, prompts
from userloop.gemini import parse_json_reply

REQUIRED = ("utterance", "move", "plan_update")
STAY = "Stay in character. Output your reply JSON now."


@dataclass
class UserReply:
    utterance: str = ""
    assistant_error_call: str = "none"
    move: str = "answer"
    close_conversation: bool = False
    op: str = "keep"
    actions: list = field(default_factory=list)
    raw: dict | None = None
    parse_error: str | None = None


def build_user_system(case, persona, rules_text, forms, step_names):
    """The per-episode part of the system prompt: persona, order, rules, forms, step names, abilities and reply block filled; the live
    slots ({state_map}, {in_hand}, {my_plan}, {body_extra}, {past_block}, {action_feedback}, {conversation}) stay for build_user_turn."""
    solv = cases.abilities_of(persona)
    abilities = prompts.load({"creative": "abilities_creative", "high": "abilities_high", "low": "abilities_low"}[solv]).rstrip()
    reply = prompts.load("user_reply_creative" if solv == "creative" else "user_reply_standard").rstrip()
    tpl = prompts.load("user_system")
    for k, v in (("{persona}", persona["card"]), ("{order}", case["goal"]), ("{rules}", rules_text.rstrip()),
                 ("{forms}", "\n".join(f"  {f}" for f in forms)), ("{step_names}", "\n".join(f"  {s}" for s in step_names)),
                 ("{abilities}", abilities), ("{reply_block}", reply)):
        tpl = tpl.replace(k, v)
    return tpl


def feedback_lines(rows):
    """IVG's ACTION FEEDBACK lines: `you DID …` for a finished command, `you TRIED … — REJECTED: <why>; accepted forms: …` for a refusal."""
    out = []
    for r in rows:
        if r.get("status") == "rejected":
            fb = r.get("feedback") or {}
            why = fb.get("message") or fb.get("code") or "rejected"
            forms = fb.get("commands") or []
            line = f'you TRIED {r["cmd"]} — REJECTED: {why}'
            if forms:
                line += "; accepted forms: " + " | ".join(forms[:12]) + (" | …" if len(forms) > 12 else "")
            out.append(line)
        else:
            out.append(f'you DID {r["cmd"]}' + (f' ({r["status"]})' if r.get("status") not in (None, "finished") else ""))
    return out


def my_plan_text(running, queue):
    cur = (f'CURRENT ACTION: {running["cmd"]} — IN PROGRESS ({running["ticks_left"]} ticks left)' if running
           else "CURRENT ACTION: none (your hands are free)")
    q = "\n".join(f"  {i}. {c}" for i, c in enumerate(queue, 1)) or "  (empty)"
    return f"{cur}\nQUEUED AFTER (your remaining plan, in order):\n{q}"


def build_user_turn(system_template, persona, state_map, running, queue, done, conversation, task_text, reminder, tick, in_hand,
                    feedback=None):
    """(system prompt filled with this turn's live state, the user message). `done` = every past command row
    ({t_issue, t_done, cmd, status, feedback}); `feedback` = the rows to show under ACTION FEEDBACK (default: the last two);
    `conversation` = [(speaker, text)]; task_text / reminder = the injected [SYSTEM TASK] block and its reminder while live."""
    body_extra = prompts.load("briefing").rstrip()
    if task_text:
        body_extra += "\n\n" + task_text.rstrip()
    body_extra += f"\n\nBODY STATUS at t={tick}: " + (f'{running["cmd"]} in progress, {running["ticks_left"]} ticks left' if running else "hands free") + \
                  f"; {len(queue)} queued; {sum(1 for d in done if d.get('status') != 'rejected')} done, {sum(1 for d in done if d.get('status') == 'rejected')} rejected so far"
    past = "\n".join(f't{d["t_issue"]}: "{d["cmd"]}" — {d["status"]}' for d in done) or "nothing yet"
    fb_rows = feedback if feedback is not None else done[-2:]
    fb = "\n".join(feedback_lines(fb_rows)) or "nothing yet"
    conv = "\n".join(f"{who}: {text}" for who, text in conversation if text) or "(nothing yet)"
    sys_ = system_template
    for k, v in (("{state_map}", state_map), ("{in_hand}", in_hand or "nothing"), ("{my_plan}", my_plan_text(running, queue)), ("{body_extra}", body_extra),
                 ("{past_block}", past), ("{action_feedback}", fb), ("{conversation}", conv)):
        sys_ = sys_.replace(k, v)
    user = persona["card"].rstrip() + "\n\n" + STAY
    if task_text and reminder:
        user += "\n\n" + reminder.rstrip()
    return sys_, user


class UserAgent:
    def __init__(self, client):
        self.client = client

    def turn(self, system, user):
        text, latency, usage = self.client.complete(system, user)
        obj = parse_json_reply(text, REQUIRED)
        if obj is None:
            return UserReply(parse_error=f"unusable reply: {text[:200]!r}")
        pu = obj.get("plan_update") or {}
        if not isinstance(pu, dict):
            pu = {}
        op = str(pu.get("op") or "keep").lower()
        if op not in ("drop", "append", "replace", "keep"):
            op = "keep"
        actions = [str(a).strip() for a in (pu.get("actions") or []) if str(a).strip()]
        move = str(obj.get("move") or "answer")
        if move not in C.MOVES:
            move = "answer"
        call = str(obj.get("assistant_error_call") or "none")
        if call not in ("none", "correct", "wrong"):
            call = "none"
        return UserReply(utterance=str(obj.get("utterance") or ""), assistant_error_call=call, move=move,
                         close_conversation=bool(obj.get("close_conversation")), op=op, actions=actions, raw=obj)


def apply_plan_update(queue, running, op, actions, taken_over):
    """IVG apply_fix without the kitchen specifics: (new queue, the op applied). During a takeover every edit is overridden; a raw
    re-issue of the running command is dropped from the actions; drop / keep / nothing left → keep; append extends; replace swaps
    everything after the running command."""
    queue = list(queue)
    if op in ("drop", "keep") or not actions:
        return queue, "keep"
    if taken_over:
        return queue, "op_overridden"
    acts = list(actions)
    if running and acts and acts[0] == running:
        acts = acts[1:]
    if not acts:
        return queue, "keep"
    if op == "append":
        return queue + acts, "append"
    return acts, "replace"
