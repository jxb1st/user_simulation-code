# coffee_user_simulation: pipeline figures

**Scope:** the closed-loop rollout of one episode, in plain words (overview + four stages). Left out: the presentation cut, the page player, the bake and render internals.
**Running example:** episode latte_v1-classic_novice-s37 (persona novice, seed 37) and the baseline episode's first lines.

## Figure 1. The loop, tick by tick
![Figure 1](fig1-overview.svg)
*Source: userloop/rollout.py*

Every 1.2 s tick: the scheduler may force an error, a pending assistant line is delivered, the user speaks or issues the next sentence, the assistant is asked, the simulator advances. The assistant sees frames and the dialogue only; the user sees the machine state and the dialogue only.

## Figure 2. A user turn
![Figure 2](fig2-user-turn.svg)
*Source: userloop/user_agent.py*

The user reads the machine as text, its hands, its plan, the feedback of its last commands and the dialogue, then answers with a line, a verdict on the assistant, a move and a plan edit. During a forced error its plan edits are overridden.

## Figure 3. From a sentence to frames
![Figure 3](fig3-engine.svg)
*Source: userloop/engine.py; userloop/frames.py*

A sentence is planned whole and occupies as many ticks as its motion needs. After each accepted sentence the episode's motion is re-baked and only the new ticks are rendered, one external and one first-person frame per tick; the re-bake is most of the loop's wall time.

## Figure 4. An assistant call
![Figure 4](fig4-assistant-call.svg)
*Source: userloop/assistant_agent.py*

Every second tick the assistant gets the 8 latest frames, the time, its previous reply and the dialogue, and answers with a line and an error flag; the line is heard two ticks later and triggers a user turn.

## Figure 5. A scheduled error
![Figure 5](fig5-scheduled-error.svg)
*Source: userloop/events.py; userloop/rollout.py*

When the step before the skipped one is done, the harness replaces the user's plan with a short forced block and briefs the user privately. The error is released when the user accepts a correct warning (prevented if the committing command has not been issued) or when the block has run.

## Where the examples come from
- From the run: the novice record (tick 40–48: forced skip of the tamp, the user's “Oh right, I forgot to tamp them down.”, the assistant's line at tick 42), the baseline record (tick 16: “Take the portafilter out of the group head …”, “I'm already grinding right now.”), actions[0] (the pour: 8.8 s, 8 ticks).
- Illustrative: none; the three plan-edit boxes of Figure 2 list the rule's branches.
