# How AI was used

A running log for the hackathon. The AI is Claude Code, working from a written brief. People set the goals, approve each phase and make the final calls.

## 26 December 2026: data profile and cleaning

**People decided**
- The product idea, the three phases, the evaluation rules and the name Ghostline.
- Windows should overlap enough that a play is not cut in half.
- To go ahead with cleaning after reviewing the plan.

**AI did**
- Checked the real data before planning, and changed the plan where the data disagreed with the brief. The main case was `map.bounds`, which would have put the same spot in two places.
- Wrote the feed reader, profiler, cleaner, role inference and tests.
- Checked the cleaned games against each feed's own final state.

**Mistakes caught by checks**
- A synthetic test showed players marked dead too early when a line arrived late. Fixed by working in game-clock order.
- Six games had more assists than their final state. The AI first guessed teammates were killing each other. The data ruled that out. The feed was crediting the victim's own team.
