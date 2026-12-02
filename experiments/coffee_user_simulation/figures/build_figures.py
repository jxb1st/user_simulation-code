"""Pipeline figures of coffee_user_simulation: an overview and four stage figures in plain words (user request 2026-11-17: fewer
abbreviations, less text). Drawn with figlib from the code and one real episode. Re-run after a style edit to figlib.STYLE / PALETTE."""
import json
from pathlib import Path

import figlib as F

OUT = Path(__file__).resolve().parent
LEGEND = [("a", "Assistant under test"), ("b", "Simulated user and harness")]


def fig1():
    f = F.Fig("Overview")
    f.box(40, 20, 600, "Task and persona", "the latte recipe (26 steps), given to the user as its starting plan; two planned mistakes", "e.g. persona: novice, trusts the assistant")
    f.arrow((340, 99), (340, 137))
    f.label(352, 113, "the user follows the recipe and may revise it")
    f.group(40, 140, 600, 372, "One tick = 1.2 s of simulated time")
    f.box(60, 180, 260, "Scheduler", "forces a scheduled error on the user", "e.g. skip the tamp at tick 40", color="b")
    f.box(360, 180, 260, "Simulated user", "Gemini: speaks, revises its plan", "e.g. “Oh right, I forgot to tamp.”", color="b")
    f.arrow((190, 259), (190, 297))
    f.label(202, 273, "forced commands")
    f.arrow((490, 259), (490, 297))
    f.label(502, 273, "one sentence at a time")
    f.box(60, 300, 580, "Coffee-machine simulator", "runs the sentence, re-bakes the motion, renders one frame per tick",
          "e.g. pouring the milk takes 8 ticks")
    f.arrow((350, 379), (350, 417))
    f.label(362, 393, "the 8 latest frames, every second tick")
    f.box(60, 420, 580, "Assistant", "Gemini: a line to say and an error flag, heard 2 ticks later",
          "e.g. “Tamp the grounds before locking the portafilter in.”", color="a")
    f.arrow((644, 460), (658, 460), (658, 218), (624, 218))
    f.arrow((340, 515), (340, 553))
    f.label(352, 529, "every tick")
    f.box(40, 556, 600, "Record", "dialogue, commands, forced errors, frames; a final bake of the whole episode")
    f.legend(LEGEND)
    return f


def fig2():
    f = F.Fig("A user turn")
    f.group(40, 20, 600, 236, "What the user reads")
    f.row(60, 60, 560, "machine", "every part and object of the coffee bar, as text", split=150)
    f.row(60, 100, 560, "body", "what is in its hands, the command still running", split=150)
    f.row(60, 140, 560, "plan", "its remaining sentences, in order", split=150)
    f.row(60, 180, 560, "feedback", "what the last commands did, or why one was refused", split=150)
    f.row(60, 216, 560, "dialogue", "everything said so far", split=150)
    f.arrow((340, 260), (340, 298))
    f.label(352, 274, "Gemini, in character")
    f.box(40, 300, 600, "Reply", "a line to say · a verdict on the assistant · a move · a plan edit",
          "e.g. “I'm already grinding right now.” · the assistant is wrong · keep the plan", color="b")
    f.arrow((340, 379), (340, 427))
    f.arrow((340, 410), (130, 410), (130, 427))
    f.arrow((340, 410), (550, 410), (550, 427))
    f.label(352, 393, "the plan edit")
    f.box(40, 430, 180, "keep or drop", "plan unchanged")
    f.box(250, 430, 180, "append or replace", "after the running one")
    f.box(460, 430, 180, "overridden", "during a forced error")
    f.legend(LEGEND[1:])
    return f


def fig3():
    f = F.Fig("From a sentence to frames")
    f.box(40, 20, 600, "One sentence", "planned whole; it takes as many 1.2 s ticks as its motion needs", "e.g. pouring the milk: 8.8 s of motion, 8 ticks")
    f.arrow((340, 99), (340, 137))
    f.label(352, 113, "after every accepted sentence")
    f.box(40, 140, 600, "Re-bake", "the episode so far plus a short idle tail: body motion in Blender, physics for the keys")
    f.arrow((340, 219), (340, 257))
    f.label(352, 233, "only the new ticks are rendered")
    f.box(40, 260, 290, "External camera", "520×292, one frame per tick")
    f.box(350, 260, 290, "First-person camera", "the same ticks")
    f.arrow((185, 339), (185, 377))
    f.arrow((495, 339), (495, 377))
    f.box(40, 380, 600, "Side-by-side frame", "external | first-person; the assistant gets the latest 8")
    f.arrow((340, 459), (340, 497))
    f.label(352, 473, "every tick")
    f.box(40, 500, 600, "Bookkeeping", "state, status and a checkpoint; an episode resumes from any tick")
    return f


def fig4():
    f = F.Fig("An assistant call")
    f.group(40, 20, 600, 236, "What the assistant receives, and nothing else")
    f.row(60, 60, 560, "frames", "the 8 latest side-by-side frames", split=150)
    f.row(60, 100, 560, "time", "the current tick", split=150)
    f.row(60, 140, 560, "memory", "its own previous reply", split=150)
    f.row(60, 180, 560, "dialogue", "the recent conversation and what the user just said", split=150)
    f.row(60, 216, 560, "rules", "the machine's rulebook and the persona's public answers", split=150)
    f.arrow((340, 260), (340, 298))
    f.label(352, 274, "Gemini, asked every second tick")
    f.box(40, 300, 600, "Reply", "progress notes · a line to say · an error flag",
          "e.g. “Take the portafilter out of the group head …” · flag: skipped step", color="a")
    f.arrow((340, 379), (340, 417))
    f.label(352, 393, "heard 2 ticks later")
    f.box(40, 420, 600, "Delivery", "the line enters the dialogue and the user answers in the same tick")
    f.legend(LEGEND[:1])
    return f


def fig5():
    f = F.Fig("A scheduled error")
    f.box(40, 20, 600, "The scheduler fires", "the step before is done, the step to skip is next, the state allows it",
          "e.g. tick 40: grounds distributed, the tamp is next", color="b")
    f.arrow((340, 99), (340, 137))
    f.label(352, 113, "the plan is replaced; the user keeps its voice")
    f.box(40, 140, 600, "Forced block and private briefing", "plan := wait 8 s, lock the portafilter in",
          "the user knows the mistake and judges the assistant's warnings", color="b")
    f.arrow((190, 219), (190, 277))
    f.label(202, 233, "the user accepts a correct warning")
    f.arrow((490, 219), (490, 277))
    f.label(502, 233, "or the block runs out")
    f.box(40, 280, 290, "Accepted", "saved plan restored; prevented if in time", color="b")
    f.box(350, 280, 290, "Block executed", "plan dropped; the user re-plans", color="b")
    f.arrow((185, 359), (185, 397))
    f.arrow((495, 359), (495, 397))
    f.box(40, 400, 600, "Recorded", "when it was forced and released, how, and whether it was prevented")
    f.legend(LEGEND[1:])
    return f


DOC = [
    dict(file="fig1-overview.svg", build=fig1, title="The loop, tick by tick", sources="userloop/rollout.py",
         description=["Every 1.2 s tick: the scheduler may force an error, a pending assistant line is delivered, the user speaks or issues "
                      "the next sentence, the assistant is asked, the simulator advances. The assistant sees frames and the dialogue only; the user "
                      "sees the machine state and the dialogue only."]),
    dict(file="fig2-user-turn.svg", build=fig2, title="A user turn", sources="userloop/user_agent.py",
         description=["The user reads the machine as text, its hands, its plan, the feedback of its last commands and the dialogue, then "
                      "answers with a line, a verdict on the assistant, a move and a plan edit. During a forced error its plan edits are overridden."]),
    dict(file="fig3-engine.svg", build=fig3, title="From a sentence to frames", sources="userloop/engine.py; userloop/frames.py",
         description=["A sentence is planned whole and occupies as many ticks as its motion needs. After each accepted sentence the episode's "
                      "motion is re-baked and only the new ticks are rendered, one external and one first-person frame per tick; the re-bake is "
                      "most of the loop's wall time."]),
    dict(file="fig4-assistant-call.svg", build=fig4, title="An assistant call", sources="userloop/assistant_agent.py",
         description=["Every second tick the assistant gets the 8 latest frames, the time, its previous reply and the dialogue, and answers with "
                      "a line and an error flag; the line is heard two ticks later and triggers a user turn."]),
    dict(file="fig5-scheduled-error.svg", build=fig5, title="A scheduled error", sources="userloop/events.py; userloop/rollout.py",
         description=["When the step before the skipped one is done, the harness replaces the user's plan with a short forced block and briefs "
                      "the user privately. The error is released when the user accepts a correct warning (prevented if the committing command "
                      "has not been issued) or when the block has run."]),
]


def build():
    for d in DOC:
        f = d["build"]()
        f.save(OUT / d["file"])
        for w in f.warn:
            print(f"{d['file']}: WARN {w}")
    for old in ("fig2-case-persona.svg", "fig3-user-turn.svg", "fig4-engine.svg", "fig5-assistant-call.svg", "fig6-takeover.svg"):
        (OUT / old).unlink(missing_ok=True)
    md = ["# coffee_user_simulation: pipeline figures", "",
          "**Scope:** the closed-loop rollout of one episode, in plain words (overview + four stages). Left out: the presentation cut, the page player, the bake and render internals.",
          "**Running example:** episode latte_v1-classic_novice-s37 (persona novice, seed 37) and the baseline episode's first lines.", ""]
    for i, d in enumerate(DOC, 1):
        md += [f"## Figure {i}. {d['title']}", f"![Figure {i}]({d['file']})", f"*Source: {d['sources']}*", ""] + [p + "\n" for p in d["description"]]
    md += ["## Where the examples come from",
           "- From the run: the novice record (tick 40–48: forced skip of the tamp, the user's “Oh right, I forgot to tamp them down.”, the assistant's line at tick 42), the baseline record (tick 16: “Take the portafilter out of the group head …”, “I'm already grinding right now.”), actions[0] (the pour: 8.8 s, 8 ticks).",
           "- Illustrative: none; the three plan-edit boxes of Figure 2 list the rule's branches."]
    (OUT / "figures.md").write_text("\n".join(md) + "\n")
    (OUT / "figures.json").write_text(json.dumps({
        "scope": "The closed-loop rollout of one episode, in plain words.",
        "running_example": "latte_v1-classic_novice-s37 (the forced tamp skip at ticks 40–48) and the baseline's first lines (tick 16).",
        "figures": [{"file": d["file"], "title": d["title"], "sources": d["sources"], "description": d["description"]} for d in DOC],
        "examples_from_run": ["novice record: ticks 40–48", "baseline record: tick 16", "actions[0]: the pour"],
        "illustrative": []}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    build()
