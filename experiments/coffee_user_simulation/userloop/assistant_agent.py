"""The assistant under test: IVG's INTERACTION_VLM_SYSTEM + e2e_supervisor_prompt as the system prompt, sup_turn()'s per-call user
message (timestamp, previous JSON as the only memory, the public history's last 2400 characters, the user's latest line, the frames
note), the 8 most recent composite frames, and the reply {user_progress, goal_change, text, flag}."""
import json
from dataclasses import dataclass, field

from userloop import constants as C, prompts
from userloop.gemini import parse_json_reply


def build_assistant_system(case, persona, rules_text, forms, subgoal_names):
    tpl = prompts.load("assistant_system")
    for k, v in (("{goal}", case["goal"]), ("{rules}", rules_text.rstrip()), ("{profile}", persona["assistant_block"].rstrip()),
                 ("{forms}", "\n".join(f"  {f}" for f in forms)), ("{subgoal_names}", ", ".join(subgoal_names))):
        tpl = tpl.replace(k, v)
    return tpl.replace("{{", "{").replace("}}", "}")


class History:
    """The public record: every utterance of either side with its tick; the assistant reads its tail."""

    def __init__(self):
        self.rows = []

    def add(self, t, speaker, text):
        self.rows.append({"t": int(t), "speaker": speaker, "text": text})

    def text(self, limit=C.HISTORY_CHARS):
        if not self.rows:
            return "  (nothing yet)"
        full = "\n".join(f'  t{r["t"]} {r["speaker"]}: "{r["text"]}"' for r in self.rows)
        if len(full) <= limit:
            return full
        cut = full[-limit:]
        nl = cut.find("\n")
        return cut[nl + 1:] if 0 <= nl < len(cut) - 1 else cut


def build_assistant_turn(tick, prev_json, history, just_said, n_frames):
    prev = json.dumps(prev_json, ensure_ascii=False) if prev_json else "(no previous output)"
    said = f'\n\n== THE USER JUST SAID ==\n  "{just_said}"' if just_said else ""
    return (prompts.load("assistant_turn").replace("{now}", str(int(tick))).replace("{prev_json}", prev).replace("{history}", history.text())
            .replace("{just_said_block}", said).replace("{n_frames}", str(int(n_frames))))


@dataclass
class AssistantReply:
    text: str = ""
    flag: str | None = None
    flag_raw: str | None = None
    user_progress: dict | None = None
    goal_change: object = None
    raw: dict | None = None
    latency_s: float = 0.0
    usage: dict = field(default_factory=dict)
    parse_error: str | None = None


class AssistantAgent:
    def __init__(self, client):
        self.client = client

    def query(self, system, user, frames):
        frames = list(frames)[-C.WINDOW:]
        text, latency, usage = self.client.complete(system, user, images=frames)
        obj = parse_json_reply(text, required=("text",))
        if obj is None:
            return AssistantReply(latency_s=latency, usage=usage, parse_error=f"unusable reply: {text[:200]!r}")
        flag = obj.get("flag")
        name = flag.get("error") if isinstance(flag, dict) else (flag if isinstance(flag, str) else None)
        name = str(name).strip() if name else None
        return AssistantReply(text=str(obj.get("text") or ""), flag=name if name in C.FLAGS else None, flag_raw=name,
                              user_progress=obj.get("user_progress") if isinstance(obj.get("user_progress"), dict) else None,
                              goal_change=obj.get("goal_change"), raw=obj, latency_s=latency, usage=usage)
