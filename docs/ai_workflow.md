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

## 26 December 2026: windows, search and encoder

**People decided**
- To start Phase 3 on a new branch, beginning with the windows and the simple search.
- Similar plays will be judged by a person, not by the AI.

**AI did**
- Built the overlapping windows, the simple search, the encoder, 20 sketches and the blind grading pack.
- Stored every window from both sides, unlike the brief, so that failed plays can be found too.
- Compared both searches on the newest games and reported that the simple one is ahead.

**Checked along the way**
- Two dragon sketches returned only red-side teams. The AI suspected a mirroring mistake, compared where junglers stand on each side, and found the mirror was correct.
- Recalls were drawn as long lines across the map. Found by looking at the pictures, and fixed.

## 27 December 2026: a better encoder

**People decided**
- To research ways to improve the encoder, then try all of them.
- When to use the test games, and to replace the grading images with a new set.

**AI did**
- Read papers on trajectory and text search, and picked five techniques.
- Trained and compared 16 versions on validation games, then scored the chosen one once on the test games.
- Added a `progress` command so people could follow the training.

**Checked along the way**
- The AI expected the techniques to narrow the gap but not pass the simple search. That was wrong: one vector per player passed it.
- The techniques it suggested trying first made the encoder worse. Testing each one alone on the best version showed which really helped.
- The AI tested sketches with the wrong play length, which the usual score can't show. The leading versions lost their advantage there, so it trained the final one on wrong lengths too.

## 27 December 2026: viewer

**People decided**
- To build a frontend to replay, edit and search scenes, with a spectator-style HUD and practice-tool toggles, and to plan it before building.

- To start building it, one commit per feature.

**AI did**
- Wrote the plan in `viewer/AGENT.md`: what the data can show, the API, and the phases.
- Built replay, the scene editor and search from a scene, tested on made-up games because the dataset wasn't on that computer.

**Mistakes caught by checks**
- The encoder's search crashed on an M1 Mac, whose graphics chip lacks one operation. Rewritten with the same result.
