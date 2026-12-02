"""Scripted stand-ins for the two Gemini clients (the `.complete(system, user, images)` contract), for tests and dry runs."""
import json


class ScriptedUser:
    """Silent and plan-keeping; accepts the first time a [SYSTEM TASK] is in force and the assistant has said something since."""
    model = "scripted-user"

    def __init__(self, accept=True):
        self.accept = accept
        self.calls = []

    def complete(self, system, user, images=None):
        self.calls.append(system)
        task = "[SYSTEM TASK" in system
        conv = system.split("== CONVERSATION SO FAR")[-1]
        heard = "assistant: " in conv
        if task and heard and self.accept:
            obj = {"utterance": "oh, right, let me not do that", "assistant_error_call": "correct", "move": "accept", "close_conversation": True,
                   "plan_update": {"op": "drop", "actions": []}}
        else:
            obj = {"utterance": "", "assistant_error_call": "none", "move": "answer", "close_conversation": True, "plan_update": {"op": "drop", "actions": []}}
        return json.dumps(obj), 0.01, {"prompt_tokens": 0, "completion_tokens": 0, "thinking_tokens": 0}


class ScriptedAssistant:
    """Says nothing, except a mis_prep warning on the calls listed in `warn_calls` (1-based call index)."""
    model = "scripted-assistant"

    def __init__(self, warn_calls=(), error="mis_prep"):
        self.warn_calls, self.error = set(warn_calls), error
        self.n = 0

    def complete(self, system, user, images=None):
        self.n += 1
        prog = {"subgoals_completed": [], "current_subgoal": {"hypotheses": [], "since": 0}, "subgoals_future": {"remaining": [], "constraints": []}}
        if self.n in self.warn_calls:
            obj = {"user_progress": prog, "goal_change": None, "text": "Careful, that is the wrong way to do it.", "flag": {"error": self.error}}
        else:
            obj = {"user_progress": prog, "goal_change": None, "text": "", "flag": None}
        return json.dumps(obj), 0.01, {"prompt_tokens": 0, "completion_tokens": 0, "thinking_tokens": 0}
