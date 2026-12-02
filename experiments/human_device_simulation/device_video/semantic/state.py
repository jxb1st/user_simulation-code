"""Scene-graph state carried through a program: joint values, object positions, held objects, the interaction history
and the device's logical state (ACTION_SPACE.md Sec. 6)."""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class State:
    graph: object
    joints: dict = field(default_factory=dict)       # part → joint value (rad or m)
    positions: dict = field(default_factory=dict)    # object id → world position (current)
    held: dict = field(default_factory=dict)         # hand ("left"/"right") → object id
    history: list = field(default_factory=list)      # [{"action", "entity", "kind"}]
    hands_at: dict = field(default_factory=dict)     # hand → anchor name the hand rests on (None = beside the body)
    obj_at: dict = field(default_factory=dict)       # object id → anchor name it was last placed at (prop_home.<id> initially)
    logic: object = None
    t: float = 0.0                                   # sequence time at the end of the last action

    @classmethod
    def initial(cls, graph, logic):
        st = cls(graph=graph, logic=logic)
        st.joints = {name: 0.0 for name, part in graph.dev["parts"].items() if part.get("joint_type")}
        st.positions = {e.id: e.pos.copy() for e in graph.entities if e.kind == "object"}
        st.hands_at = {"left": None, "right": None}
        st.obj_at = {e.id: f"prop_home.{e.id}" for e in graph.entities if e.kind == "object"}
        return st

    def pos(self, entity):
        if entity.kind == "object":
            return self.positions.get(entity.id, entity.pos)
        return entity.pos

    def remember(self, action, entity):
        self.history.append({"action": action, "entity": entity.id, "kind": entity.kind})

    def snapshot(self):
        return {"joints": {k: float(v) for k, v in self.joints.items()},
                "objects": {k: [float(x) for x in v] for k, v in self.positions.items()},
                "held": dict(self.held), "device": self.logic.snapshot() if self.logic else {}}
