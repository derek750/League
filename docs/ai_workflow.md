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

## 27 December 2026: game-state search proposal

**People decided**
- The purpose: search by the situation as well as the movement.
- To build it in steps, without settling every detail first.

**AI did**
- Reviewed the proposal against the code and the data, then reorganised it into four steps.

**Checked along the way**
- The proposal assumed spawn timers had to be worked out for each patch. The feed already has them.
- The AI first reviewed the proposal as if it were a final specification. People pointed out that open questions can wait for the step they affect.

## 27 December 2026: game-state search, steps 1 to 3

**People decided**
- To build steps 1 and 2 unsupervised, and step 3 only if both passed. Step 4 waits for coaches.
- The pass marks, and that the game state must not read the snapshots used to grade it.

**AI did**
- Built the scoreboard first, then the game state, the situation line, the filters, situation-only search and preferences.
- Made the choices listed in `game_state_search.md`, each with its reason.

**Checked along the way**
- The snapshot listed benched substitutes as alive. The answer key now counts the ten players in the game.
- The feed sets a new countdown one line before the kill. A snapshot between them still shows the monster alive, so a kill now counts when its own line arrives.
- Countdowns set before the game run a few seconds ahead in snapshots. The AI first read this as its own error.
- With no situation asked, the 20 sketches give the same 200 results and scores as before.

**Found in review, then fixed**
- A preferred spawn timer gave a live monster partial credit.
- With nothing drawn, a `clock` range missed situations that had begun before it.
- The write-up said all three steps passed the scoreboard. It only scores the first two.

## 27 December 2026: gold lead and what each team has

**People decided**
- To add the gold difference and each team's objectives before naming what a team is doing.

**AI did**
- Added the gold lead, objective totals and inhibitors to the situation, the filters, the preferences and the scoreboard.

**Checked along the way**
- The plan named `netWorth` for gold. It falls when items are used up, so gold earned is used instead.
- The scoreboard's saved answer key was from before these facts. It now rebuilds itself when a fact is missing.
- The 20 saved sketches give the same top 50 results and scores as before.
## 27 December 2026: viewer

**People decided**
- To build a frontend to replay, edit and search scenes, with a spectator-style HUD and practice-tool toggles, and to plan it before building.

- To start building it, one commit per feature.

**AI did**
- Wrote the plan in `viewer/AGENT.md`: what the data can show, the API, and the phases.
- Built replay, the scene editor and search from a scene, tested on made-up games because the dataset wasn't on that computer.

**Mistakes caught by checks**
- The encoder's search crashed on an M1 Mac, whose graphics chip lacks one operation. Rewritten with the same result.

## 27 December 2026: fixes after merging the viewer into game-state search

**People decided**
- To fix the problems the merge left, before pushing anything further.

**AI did**
- Let sketches carry `times` again, which the viewer sends.
- Updated the made-up games for the game state: the new event columns, and building ids that name the side that lost them.

**Checked along the way**
- Git reported no conflict for either problem. The tests showed both.

## 28 December 2026: smoother, quieter viewer

**People decided**
- To take the smooth playback from other replay tools, and to remove the small text scattered around the screen.

**AI did**
- Let replay glide across walkable gaps of up to 10 s, drawn as estimates. This changes the plan's earlier rule of never gliding across a gap.
- Moved explanations into tooltips, and made a player's row show or hide them.
- Added previous and next event buttons and a 16x speed.

**Checked along the way**
- On one real game, a moment where all ten players had faded out now shows nine of them.

## 28 December 2026: viewer HUD like a replay review tool

**People decided**
- To restyle the viewer along the lines of postgame.lol, with turrets and ultimates, and to leave minions out because the data has none.
- To keep the 10 s gliding limit and show a status during longer gaps.

**AI did**
- Added player levels, ultimate icons that count down, turret and dragon icons, a series score and a "No data" status.
- Took cooldowns from Riot's base values, since the data has none. Ability haste and resets are not counted.

**Checked along the way**
- The data has no pings, basic abilities, summoner spells or minion positions.

## 28 December 2026: policy check before a 3D view

**People decided**
- To check Riot's rules on a look-alike map before planning a 3D view further.

**AI did**
- Read Riot's legal notice, its developer general policies and the hackathon rules.

**Checked along the way**
- The hackathon rules require Riot's developer policies, which bar products that closely resemble Riot's games in style or function.
- The repository has no license file, which the rules require.

## 28 December 2026: bushes, vision and camp timers

**People decided**
- To show bushes, a vision toggle and camp timers on the 2D map.

**AI did**
- Placed bushes by eye from the League wiki's diagram and read walls from the map picture in the browser.
- Added team vision, camp countdowns that the coach starts with a click, and mirrored the terrain in the red view.

**Checked along the way**
- The data has no ordinary jungle camp kills and no wards. Its scuttle spawns agree with the camp rules used.

## 28 December 2026: vision and brush styled after postgame.lol

**People decided**
- Vision as Blue, Red and All, with postgame.lol as the model.

**AI did**
- Moved vision to the playback bar, gave the time slider its own row, drew bushes as stepped green patches along their paths and camp countdowns as dark pills.

**Then, asked for the same quality as postgame.lol**
- AI enlarged the map and redrew its wall edges cleanly, softened the fog, retraced the brush by eye, shaded the turrets, put both teams beside the map in narrow windows, and restyled the controls and feed. The Geist font (open licence) was added.
- Working out vision took 27 ms a frame at first. Looking brush up in a grid made it fast enough to play smoothly.

**People decided**
- The bigger layout and the round dark brush were worse: keep the earlier sizes, draw brush lighter and squarer, and drop the "See it as red" button.

**Then**
- The bushes still didn't look right, so they were taken out and moved to an issue.

## 28 December: planning the simulator

- The idea came from a person: compare two plans side by side, such as staying for bot plates or rotating to Herald.
- AI checked what the cleaned tables record and wrote `docs/simulator.md`. Nothing is built.

## 28 December: gold, items and stats per player

**People decided**
- Track each player's gold, so their items and stats can be followed. The simulator should estimate damage.

**AI did**
- Found per-player gold in the raw feed, added `gold` and `items` tables, fetched item and champion numbers by patch, and showed gold, items and stats on the player cards. Added the damage estimate to `docs/simulator.md`.

**Checked**
- Player gold adds up to the team totals in all 45 sample games.
- The first item list kept every part ever bought. With recipes applied, about 9 in 10 items match the games' final inventories.

**Then**
- People asked for a layout like postgame.lol's. AI arranged the player cards (gold under the portrait, six item slots and a trinket) and paired the objective counts across the top, with its own icons and styling.
- Summoner spells were asked for too. The feed records only ultimate casts, so they are left out.
- A doubled support item was fixed by allowing only one.
- Seen on screen, only the player badges and the time controls were worth copying, so the earlier scoreboard came back, with gold.

## 29 December: a smaller scoreboard

- People asked for a scoreboard that takes less room, with icons for the counts. AI put each side on two lines, using the game's own icons fetched by `ghostline art`.

## 29 December: a stat panel, and the red nexus

- People asked for right-click on a player card to show their stats as the game does. AI added the panel, marked as an estimate.
- People saw the red nexus was off centre. AI moved both to where the feed records them falling.

## 29 December: one map orientation, camp spots and timers

- People saw some search results flipped. Results now show the real map, and the drawing is turned to match.
- AI put each camp dot and pit countdown in the middle of its clearing or pool, checked against the map picture, and gave jungle timers their own switch.
- A screenshot showed the red top inner turret on a wall. AI first centred the markers, then checked Postgame's demo after feedback and restored the lane offsets. Kill matching uses the original game positions.

## 29 December: Analyze a replay

- The coach asked to put editing, macro planning and search together before building the simulator. AI moved Analyze to the playback bar and added a way to clear movement, try another route and search other games.
- AI checked search, opening a result, resuming the analysis and undoing a route change in the viewer.

## 29 December: replay context and patches

- The coach asked to keep timers and the feed in Analyze. AI linked them to the source clock and checked that a manual clear and a kill carried over.
- After the coach spotted Atakhan, AI checked the recorded patch against game metadata and added visible patch labels, exact patch search and a panel showing which rules supply the timers and stats.

## 29 December: simplify map drawing

- The coach reported that arrows overlapped the replay. AI removed the extra tools, kept Red and Blue freehand drawing in Analyze, and made champion paths dotted without arrowheads or start rings.
- The coach clarified that Blue and Red label the two teams. AI renamed the team panels and gave Draw a single yellow pen.
- The coach noticed future paths at the start of Analyze. AI clipped each dotted trail to the current position and added tests for rewinding, gaps and late sightings.
- The coach asked to see how long a cut lasts. AI marked recording gaps on the replay and Analyze timelines using the map's “No data” rule. The label shows the full gap even in a shorter scene.
