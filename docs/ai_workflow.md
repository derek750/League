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

## 28 December 2026: labelling dragon approaches

**People decided**
- To learn what teams do with machine learning instead of writing a rule per situation, and to have subagents label examples and check them.

**AI did**
- Cut 10,998 dragon approaches from train and validation games and wrote a rubric.
- Twelve subagents labelled 300 of them twice, a thirteenth settled 29 disagreements, and the AI running them labelled 24 blind.

**Checked along the way**
- The readers agreed on 90% (kappa 0.74), but the blind check matched none of the 3 agreed `turn` labels. No person has checked any label.

### Dragon movement measurements

The user asked to combine measured movement with frozen player embeddings. Added per-player
distance, movement, separation and coverage measurements. The timeline can now retain the
original segment IDs so an interval across a recall or missing track contributes no displacement.

Ran `ghostline behaviour` on 20 series and then train and validation games. Hiding
30% of observed seconds removed 4,920 of 10,674 provisional tactic labels. Three
switched classes. This check holds interval boundaries fixed.

The user requested the same 30 s windows as movement search. Replaced the pilot
intervals with existing regular window IDs. Each team gets three ordered phases
within one input. Synthetic tests cover game boundaries, masking and mirrored
views. Earlier pilot totals above apply only to the superseded sampling method.

Added training-only clustering, direct, component and joint heads and a local blind
review. On validation games the geometry joint model reproduced the rule labels
with macro F1 0.603. No human judgements were used. The review samples one
window per game and reports random and targeted cases separately.

Checked repeated phases across overlapping search windows. Added a second
report and ordered output using only the last phase in each 30 s window. Checked
that 30,235 phase starts were unique by game, side and clock, with only four
distinct validation back-offs under the provisional rules.

Regenerated a 400-step v16 checkpoint on 20 series and froze it for both
comparisons. The combined joint model scored 0.655 macro F1 against automatic
labels on distinct validation phases. Verified the 48-game review key and
phase mask, checked the local page in Edge and ran the suite (201 passed).
Independent human assessment is pending.

### Blind AI evaluation, 29 December

The user requested AI evaluation and a hierarchical alternative in the local
TODO. Three readers independently assessed 62 anonymous phases. Scored each
reader and the majority against saved predictions, separating random and
targeted games. On the random sample the combined joint model matched all
13 majority holds and missed seven non-holds. No human answers were supplied.

### Discovering strategies from movement

The user allowed alternatives to the four rule labels. Added net displacement
and deviation from team movement to the measured features. Rebuilt both the
20-series and full train/validation measurements and retained the corresponding
masked measurements for a second check on the new classifier.

Added `ghostline strategy` to learn eight movement patterns without the previous
tactic votes. Checked stability on disjoint training games and missing positions.
Three blind AI readers assessed one movement from each of 48 additional validation
games. The nearest prototype matched 22 of 44 in-scope majority decisions. Search
remains unchanged.

### Component-based tactic search

The user asked to use independent movement components and an inspectable
definition tree for agent search. Added phase-level evidence and overlapping
predicates. Checked alignment with existing search windows, side changes,
unknown tracks, partial turns inside the pit and optional multi-task predictions.

Separated holding the area from keeping a fixed position after checking older
reviews. The agent can combine components within one phase or order tactics
across phases. Added offline JSON examples and verified trades against cleaned
events. Start conditions now apply before pruning alternative sequences.
Added a regression test for a missing player who could occupy either of two
roles but cannot fill both. Added opt-in sentence checks for the JSON examples.

Three blind AI reviewers assessed 32 fresh validation games. Recorded
component coverage and agreement separately from tactic agreement in
[the evaluation](tactics.md#checks-on-29-december-2026). The older review
showed a gap on splits. The offline suite passed with 301 tests and the four
live translation checks skipped.

## 28 December 2026: searching with a sentence

**People decided**
- A coach should be able to type "back off from dragon and traded for baron". Version 1 ignores the drawing.
- Claude reads the sentence, reached through OpenRouter with a key. It is fine if they keep the sentences.
- "Traded" usually means we took Baron while giving them dragon.

**AI did**
- Built the search over steps, the reader, the command, the server call and the search box, in a separate worktree.
- Kept moments with too few positions in their own "possible" group instead of guessing.

**Checked along the way**
- The example has 0 certain matches and 46 possible ones, because the rules label only 54 phases as backing off.
- Who took what matched the cleaned events in all 60 plays compared. The 20 sketches give the same results as before. The first comparison was void, because the script had crashed on both sides, so it was fixed and run again.
- No sentence has been sent to a real model yet. That check needs a key.

## 29 December 2026: components that combine

**People decided**
- A search should read like "backed off from dragon, then ... while ...", built from components of the game instead of one category per play.
- Participation and cohesion are components of their own.
- Test the sentence reader with an agent in place of the paid model, then compare the games it finds with public records.

**AI did**
- Added game state, participation, spacing, deaths, ultimates and Baron to the tactic tree, and "while" to the search, in a separate worktree.
- Split backing off by choice from being forced away after a death.

**Checked along the way**
- All 30,235 earlier dragon phases kept every fact except `back_off`, which changed on purpose.
- The first stand-in reader got 20 of the original 30 sentences right, because the new instructions put "backed off and took Baron" in one step. After a fix, a fresh reader got all 58, including 12 it was not tuned on.
- Tests caught that "while nobody died" was never applied.
- gol.gg matched 24 of 25 objectives and 44 of 45 kills in one final. The official feed is missing the other two events.
- No coach has reviewed the new components, and no sentence has been sent to the real model.

## 29 December 2026: labels from AI readers, public reports and the raw feed

**People decided**
- Try AI readers and online sources for labels instead of waiting for a coach, and look in the raw data too.

**AI did**
- Had nine subagents label 129 moments blind, over three rounds on different games.
- Fixed the two mistakes the first round found in falling back.
- Searched for reports of 13 games. One described a move around an objective at a known time.

**Checked along the way**
- The scoring for each round was written before its answers were read.
- On unseen moments, agreement on `back_off` rose from 26 of 45 to 34 of 44.
- A third change looked good on the moments it was tuned on and gained nothing on new ones, so it was removed.
- About half to two thirds of confirmed back-offs look like one to the readers. A coach still has to check them.

## 29 December 2026: a page to check back-offs by eye

**People decided**
- Merge the components, then have a person judge about 30 back-offs before any more tuning or ML.

**AI did**
- Added `ghostline tactic-review`: a local page that replays the moments, and a score for the answers.
- Mixed in 10 other contests, so the page doesn't give the rule's answer away.

**Checked along the way**
- Answering, saving, downloading and drawing every moment work in a real browser.
## 29 December 2026: the first 40 human answers

**People decided**
- Judged all 40 moments: 15 yes, 4 no and 21 still going.
- Forcing plays into categories removes nuance. The direction gets rethought around components and learned encodings.
- A search should follow a play forward through the next clips.

**AI did**
- Joined clips into fights. A result now says whether a team that gave ground went back in.

**Checked along the way**
- Dropping every retreat that didn't last removed the worked trade example, so nothing is dropped. The result says it instead.

## 29 December 2026: search by story, without tactic names

**People decided**
- The goal is searching in plain language, not classifying tactics. Plays are followed forward, and quiet stretches get no label.
- Embeddings may stand for how a play looks.
- Build it in a worktree and merge only when told to.

**AI did**
- Added a search that keeps recorded facts exact and only ranks by movement, with drawings in order along the game.
- Built two rankings and a page that mixes them with random results, with the rule for choosing fixed beforehand.
- Wrote 10 sentences and their stories by hand, before looking at any results.

**Checked along the way**
- Tests written first showed two timing mistakes in the label search. A request gave results or none depending on its order, and a situation that already held was missed. Both are fixed there too.
- All 147 plays found for the example had the right takes. A person then pointed out that a trade means no fight over either objective, and most of them did have one.
- Nobody has marked the results.

**After a person corrected it**
- A trade now needs no fight at either pit, which leaves 25 plays. "Fight for elder dragon" finds fights that end in Elder, and no other dragon.
- Whether there was a fight is counted from deaths and from how many players of each team used an ultimate nearby.
- Sentences went to the real model for the first time. It read them well, and showed a mistake in the search: "we take Baron while it is up" found nothing, because the situation was read just after Baron died. That is fixed.

**After a second correction**
- A person asked for no rules about fights, and for damage taken and abilities used instead. The rule from the first correction is gone, and so are its counts.
- The feed's damage totals had never been used. A model now spreads them over time, and the amount only ranks. It was checked against players' health, which it never saw.
- What "traded" means is now only in the instructions to the language model.

**After the first marks**
- A person marked 118 results and wrote notes. Distances and embeddings came out about even, so the simpler one is used, as agreed beforehand.
- The notes showed that dead players were ignored. The search now counts living players near a place, in a group or in all, and ranks by how close that is to what was asked. No rule removes a play.
- The page has a comment box for each result and each sentence, as the person had asked.
- The AI had said the OpenRouter credit was used up. It wasn't. It had sent too many requests at once, and the code hid the reason. The code now waits and tries again.

**After the second marks**
- The person marked 48 more results, now with comments. Embeddings and distances tied again.
- The AI had read "it's not always mid where they group" as wanting groups anywhere. The marks showed it meant mid only.
- Comments said most catches were won teamfights. The search had missed deaths that fell between two steps, which is fixed.
- The person decides on merging and does it.

**After trying it, 30 December 2026**
- The person asked the AI to merge the branch, tried the search, and was very happy with the results.
- They made the story search the default before the blind comparison with the old search was marked. That comparison is still open.
- Two tests failed after the switch, because they relied on the old default. They now say which search they test.
- The AI wrote `docs/how_story_search_works.md`.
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

## Merge Analyze with tactic search

- Kept sentence search and its confirmed and possible results in Watch, with scene search in Analyze. Both result lists show patch labels. Replays keep a fixed map orientation.
- Ran the tactic and story tests with the rest of the backend suite. Updated one test to move its GPU result to the CPU before comparing it with NumPy.

## 30 December: draft of the search screen

- The coach asked for a look at similar tools and a quick frontend draft. AI read about Chalkboarding, SportSense, ggViz and STATS Edge, and built a clickable page, `docs/ui_draft.html`: draw or describe a play on the left, results as small maps on the right, and watch one with the drawing on top.
- The coach asked for a realistic map, role icons and a League look. AI rendered the Rift from the game's own map files in our map frame. Riot's pictures stay in `artifacts/assets`, so without them the page draws a plain map with letters.
- The games and the search in the draft are made up. AI checked drawing, zooming, watching, marking and typing in a browser.
- The coach reviewed the draft: more visual and less text, paths that fade with time, the red nexus in its place, removing pins, number keys for the roles, "Bad match" instead of "Not this", lists that fit the theme, and a full-screen view like the team's replay viewer. AI rebuilt the page with all of these. The gold, items and scores in the full-screen view are made up, and a script checked that they agree with each other in all 84 games.

## 31 December: the search screen, for real

- The coach asked to turn the draft into the real screen, joined to the sentence search and the drawing search. AI built it as the viewer's first page and moved the team's replay viewer to its own page, one click away.
- Results are turned to line up with the drawing, with a button to show the real sides. The replay viewer still never turns its map.
- The server now says when each play starts and ends, which steps it read in a sentence, and keeps "Good match" and "Bad match" as data. Nothing is retrained by them.
- AI checked it in a browser on a sample and then on all 1,697 games. The first drawing search took about 2 s and later ones under 1 s.
- There was no OpenRouter key on this machine, so AI tested sentences with the team's hand-written stories in place of the language model. The real model still needs a try.
- `docs/ui_draft.html` stays as a record of the draft. Its games are made up.

## 31 December: the map is never flipped

- The coach said the map doesn't look right when results are flipped to match the drawing. AI removed it. Every result now shows the real map, and the drawing is turned instead when red side made the play, as in the replay viewer.
- "Find similar" keeps the real sides too, so a play by red side becomes a drawing for red side.

## 31 December: results keep the drawn sides

- The coach drew blue diving red and also got red diving blue. AI made a drawing find only moments with the same sides. Sentences still find both, because "we" doesn't say which side.

## 31 December: the pictures come with the repo

- The coach asked for Riot's pictures to be in the repo, so everyone gets the same look without a download. Only `artifacts/assets/` is shared. AI checked that it holds no match data; everything else in `artifacts/` stays ignored.


## Viewer inside the browser window

- The coach asked for the search result's expand button to open the game viewer without putting the browser into fullscreen. Kept the focused replay layout with player cards, scoreboard, feed and playback controls; removed native fullscreen requests and renamed the control to Open viewer. Escape and Back to results restore the search layout.
- All 72 viewer tests and the production build passed. Browser checks on invented games confirmed that clicking Open viewer or pressing F shows the replay layout, and Back to results or Escape restores the search without resetting playback. No browser console errors were recorded.

## Compact search replay with the full game HUD

- The coach asked for smaller panels and the game viewer's features in the navy and gold redesign. Search now opens the shared ClipView with all ten player cards, items, gold, ultimates, stats, kill/objective feed, objective and jungle timers, vision, layer switches, event markers, playback speeds and whole-game playback. The detailed map keeps the original minimap wall mask for vision. Analyze opens the selected moment in the scene editor.
- Removed Good match, Bad match and Find similar from search cards, playback controls and shortcuts. Follow-up work is recorded in GitHub issue #24; existing feedback data and API endpoints are retained.
- Verified the compact HUD at 1280×720 on invented games: cards do not overflow, both kills appear in the feed, timers fit, feed visibility toggles, whole-game playback reaches the full 1,500-second fixture, and returning preserves the paused clock. Checked the Analyze route at the end of a moment. Production build, 72 viewer tests and 522 Python tests passed (49 skipped). The real local server remains at port 8000; the temporary demo server was stopped.

## Viewer layer menu above the scoreboard

- Raised the viewer heading's stacking order so the Show and hide dropdown covers the scoreboard instead of having team names drawn over its first options. Production build passed; visually verified the open menu on invented games.

## Expandable feed through the current replay time

- Added Show history / Recent only to the shared kill and objective feed. History is scrollable, newest first, and includes every recorded feed event from game start through the current playback second. Seeking backward removes later events; future events are never included in the feed. Clicking an older event outside the selected moment switches to whole-game playback and seeks to it.
- Production build and all 72 viewer tests passed. Browser checks on invented games verified history at 10:43 includes events back to 5:10, excludes the upcoming 10:48 dragon, and shrinks to only the 5:10 event after jumping backward. The temporary demo server was stopped; the main local server stays on port 8000.

## Reduce viewer copy and duplicate controls

- Removed the expanded feed's game-start/order caption and the playback bar's duplicate Jungle timers button. The timer switch remains in Show and hide. Recorded the coach's preference for minimal visible copy and secondary controls in the layer menu in the viewer guide.
- Installed Anthropic's frontend-design skill locally for future UI work. Production build passed.

## Match focused-viewer map visuals to the front page

- Applied the frontend-design skill within the existing navy and gold design. The focused game viewer now uses the front page's structure assets, team colours, champion rings, fading movement trails with estimated segments, objective icons/countdown pills, map shade and diamond frame corners. Shared the visual constants and objective state selection between both renderers; kept vision and layer controls functional.
- Production build and all 72 viewer tests passed. Visually checked the focused map on invented games, exercised vision and the buildings toggle, and found no browser console errors. Stopped the temporary demo server and left the real local server on port 8000.

## Replay objective and camp timers

- The coach wanted pit markers to show live objectives. Added Dragon, Herald and Baron icons while they are up and countdowns on the recorded kill second. The shared top pit switches to Baron's first countdown after Herald is taken.

- Replaced manual camp marks with estimated Blue Buff, Red Buff and Gromp timers. A nearby gold increase is checked against the camp bounty, passive income, position coverage and other recorded payouts. Recording gaps preserve existing countdowns and never start a new estimate. [Riot’s jungle quest rewards](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/) · [Blue Sentinel](https://wiki.leagueoflegends.com/en-us/Blue_Sentinel) · [Red Brambleback](https://wiki.leagueoflegends.com/en-us/Red_Brambleback) · [Gromp](https://wiki.leagueoflegends.com/en-us/Gromp)

## Merge main's objective and camp timers into the redesigned viewer

- Resolved conflicts with main while preserving the compact HUD, feed history and front-page map styling. Retained main's inferred Blue/Red Buff and Gromp timers, recorded scuttle timers, recording-gap checks and live objective lifecycle. Removed the search wrapper's obsolete manual camp state. Both front-page and focused objective renderers now use main's shared pit state selection.
- Checked every camp with a labelled overlay on the public Rift artwork. Moved both Krug markers from the adjoining paths into their rendered clearings and added a placement regression test. The existing inference and rewind tests are retained. Updated the front-page objective fixture to represent Herald's recorded end and main's countdown behavior.
- Production build, 75 viewer tests and 523 backend tests passed (49 skipped). Browser checks on invented games confirmed camp first-spawn countdowns in the redesigned viewer and no console errors. The calibration page was temporary and contains no match data.

## Centre all camp markers and reveal only the final 15 seconds

- Recalibrated all detailed-map camp markers to the centres of their rendered clearings, independently of the positions used to detect clears. Muted markers replace early countdown numbers; numeric timers appear only with 1–15 seconds left, for initial spawns and respawns alike.
- Extended clear inference to Wolves, Raptors and Krugs by tracking complete monster-reward groups across covered gold updates. Handles batched rewards, split kills and pet gold; incomplete groups, ambiguous payouts, other payouts and recording gaps cannot create a clear. All camp countdowns still use the API's patch-specific rules; scuttle uses its recorded kill events.
- Verified 2025/2026 first-spawn times against [Riot's 26.1 notes](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/). The 120-second small-camp respawn change there is Swiftplay-only; the standard rules remain 135 seconds for small camps, 300 for buffs and 150 for scuttle. Reward groups checked against the [Wolves](https://wiki.leagueoflegends.com/en-us/Greater_Murk_Wolf), [Raptors](https://wiki.leagueoflegends.com/en-us/Raptor) and [Krugs](https://wiki.leagueoflegends.com/en-us/Krug) references.
- Production build, 91 viewer tests and all 21 library tests passed. Tests cover both sides and mirrored clips for all six inferred camp types, the 16/15-second boundary, incomplete clears, recording gaps and ambiguous pet rewards. Browser checks on invented games confirmed centred markers, no early numbers at 0:00 and the 0:15 reveal at 0:40. No match data was used in tests or screenshots.

## Restore the original viewer's camp coordinates

- The coach confirmed that the original viewer has the correct camp positions. Restored `map/terrain.ts` exactly from main, including both Krug locations, and removed the separate visual-marker offsets. All canvas views now draw camps from the same original `camp.spot`; mirrored views transform that point once. The earlier visual calibration was incorrect and is superseded by this restoration.
- Retained the final-15-second countdown display and all-camp clear detection. Production build and all 91 viewer tests passed. Checked that the terrain file exactly matches main's original viewer implementation.

## Hide cleared camp dots and replace rounded centres with spawn locators

- The coach clarified that a taken camp's dot must disappear. Fixed the renderer so a detected clear hides the dot throughout the cooldown, displays a numeric countdown only at 15 seconds or less, and restores the dot at respawn. The underlying down state survives turning off numeric timers; rewinding restores the earlier state.
- The original viewer's centres were rounded approximations. Replaced them with the primary monster MapLocator positions in the locally available public CommunityDragon 16.9 Map11 data (`/tmp/ghostline-map11-169.json`), including the exact Golem/Krug and Vulture/Raptor locators. Rendering and detection use the same normalized point; no image offsets. This supersedes the earlier by-eye calibration and restoration.
- Checked timer calculation locally on the game identified by the coach. The available gold/position evidence supports few inferred clears before the shown time; the display fix does not make those missing clear events known. Only aggregate diagnostics were printed. Production build and all 92 viewer tests passed, including dot disappearance, the 15-second reveal, respawn, rewinding and timer-toggle behavior.

## Commit exact camp position fixes separately

- Replaced rounded camp centres and incorrect Krug placements with Riot Map11 primary monster spawn locators. Rendering and clear inference share these points. Position regression checks cover the game-to-map transform and mirroring. Timer detection and dot visibility changes are excluded from this commit.

## Centre the full Raptor groups

- The coach's screenshot showed the large Raptor's locator lying on the edge of the camp. Changed both Raptor coordinates to the centroid of Riot's six Vultures spawn locators, rather than Vultures1 alone. Added independent group-centre regression checks. Timer changes remain excluded from the position commits.

## Prove detected clears disappear in the canvas renderer

- Added canvas-call regression checks through the actual paint() function for all twelve regular camps, both viewer styles and numeric timers disabled. Tests assert that a detected clear draws neither a dot nor text, the final 15 seconds draw only the countdown, respawn draws the dot again, and rewinding restores earlier state.
- Captured each second of an invented buff-clear fixture through campsAt() and paint(), then used Matplotlib to plot the resulting draw calls in artifacts/debug/camp-render-proof/. The captured trace has a dot at 99s, no drawing at 100–384s, countdown-only at 385–399s, and a dot again at 400s. This verifies rendering after detection; it does not verify that every real clear is detected. Production build and all 94 viewer tests passed.

## Reproduce and fix the reported lingering Wolves dot

- The prior renderer proof did not establish that the reported real clear was detected. Matched the coach's screenshot to the local replay using its two visible objective countdowns, then traced the Wolves reward sequence locally. The detector rejected sparse gold intervals over four seconds, erased group progress on passive-income updates with missing positions, and required the player to remain too close while kiting.
- Bounded sparse reward windows at 20 seconds, required fresh reward-time camp sightings, retained partial groups through passive income, and allowed a 900-unit kiting radius. Sparse snapshots retain a bounded reward range for passive-income timing; a complete unambiguous group remains required. Added an invented sparse-update/kiting regression that runs through the actual canvas renderer.
- The reported replay frame now produces an estimated Wolves clear and zero camp-dot draw calls. Only aggregate outcomes were printed; replay material stays local under artifacts/debug/. Build and all 95 viewer tests passed. Timer/detection edits remain uncommitted, separate from the committed position fixes.

## Broaden camp-clear coverage across the loaded library

- Compared the detector on all 45 loaded games using aggregate-only local diagnostics. Baseline: 826 inferred clears. Final: 995 (about 20% more): Gromp 188→189, Raptors 101→161, Wolves 91→134, Red Buff 167→167, Krugs 97→160 and Blue Buff 182→184. These are coverage counts, not measured recall or accuracy against a labelled answer key. Raw clips and diagnostic code remain local in artifacts/debug/camp-coverage/.
- Accept bounded bridged position gaps only after the confirming observation becomes known, never backdating a clear with future evidence. Recognize a definitely killed large monster followed by a recorded departure and the leftover-monster despawn grace when no further fighting is observed. This follows the [monster despawn rule](https://wiki.leagueoflegends.com/en-us/Monster), with a guard before patch 25.19 where a relevant despawn bug existed. The unguarded experimental count of 1,295 was superseded by the patch-aware final count of 995.
- Added invented regressions for delayed confirmation, long recording cuts, continued fighting, unseen departures, leftover despawn and the patch boundary. Production build and all 101 viewer tests passed. The detector remains an estimate where regular-camp kill events are absent.

## Account for kited camps

- Used [Riot’s leash distances](https://www.leagueoflegends.com/en-us/news/game-updates/patch-12-22-notes/) for regular camps in the supported seasons. Added an estimated 500 units for attack reach and 200 for sample timing. The extended area excludes positions within 700 units of the viewer’s wave paths. Reward evidence is still required.
- Resolve overlapping camps by continuing a partial group first, then comparing closest observed approaches over the past four seconds. Use the expanded range for leftover combat checks too.
- On 45 local games, inferred clears increased from 995 to 1,323. No labelled ground truth was available. All 106 viewer tests and the production build passed, including checks for mirrored pulls, overlap, mid lane farming and delayed despawn.

## Check delayed jungle rewards against opening level-ups

- Audited the local feed. Neutral kill counts appeared only in full snapshots. Used HUD level-ups as a cross-check independent of the detector. Across the loaded games, 45 jungler openings had a first buff-sized net reward (90 ± 4), level two at the preceding gold sample, and a buff within 1,350 units at that sample. The nearest buff was down at reward time in 4 of 45 before and 41 of 45 after. These selected cases are a diagnostic proxy, not measured accuracy.
- Allow a complete, unambiguous reward within three gold at the prior observed position when both endpoints are alive and observed, with no intervening respawn. Confirm only on receipt of the reward. Prioritize precise payouts over broad sparse-window matches and exclude a player's already cleared camps until respawn. Exclude the [26.1 post-quest bonus](https://www.leagueoflegends.com/en-us/news/game-updates/patch-26-1-notes/) during the first minute after buff spawn. The cutoff is conservative because quest completion is not tracked.
- Inferred clears rose from 1,323 to 1,883 across 45 games. The viewer build, 110 viewer tests and 21 library tests passed.

## Diagnose split Wolves payouts

- Compared the previous and updated detector across 45 local replays. Selected 125 jungler windows with an observation within 800 units of Wolves, about 30 net gold followed by a patch-compatible large wolf payout within 20 seconds, and a matching total. The detector started a Wolves timer on the last payment in 32 windows before and 104 after. All 32 previous matches were retained. This checks a specific reward pattern, not accuracy against recorded kills.
- Prefer close Wolves payouts over speculative sparse amounts. A delayed final payment can finish an older sequence even if the same amount could start a shorter one. Equally long partial interpretations still block confirmation. Opposing team payouts no longer interrupt the sequence.
- Added invented regressions for both views, an enemy plate, missing small wolf and ambiguous large wolf gold. All 114 viewer tests and the production build passed.

## Simplify the replay map frame

- Removed the two decorative corner diamonds from the full game viewer. Kept the gold border and timeline event markers.

## Remove map corner decorations across views

- Removed the shared board corner diamonds from the start page and other search views. Kept selection indicators and timeline markers.

## Games dashboard

- Used the library search and filter pattern in [Hudl](https://www.hudl.com/support/club-volleyball/guides/navigate-your-video) and the date and duration columns in [Games of Legends](https://gol.gg/tournament/list/). Compared a full-width draft list with a split lineup preview using invented games. Implemented the list for direct replay access.
- Added a local catalog endpoint with role-ordered picks. The dashboard filters the complete index and renders 40 rows at a time. Whole games reuse the focused replay viewer. Play, result ranges and analysis links retain their existing behavior.
- Verified the browser flow on demo games, including responsive widths from 320 to 1440 pixels, winner visibility, filtering, returning from a full replay and opening Analyze. Viewer tests passed (116), Python tests passed (524, 49 skipped) and production build succeeded.

## Refine the Games match list

- Chose the full-width draft list. Fixed each role to its own column with sticky role icons, moved team names outside the two drafts, and highlighted matching players and champions. Kept Play and replay styling unchanged.
- Checked alignment and horizontal overflow on all 45 local games at 13 viewport widths from 320 to 1680 pixels. Demo browser checks covered matching picks, spoiler controls, replay navigation and Analyze. All 116 viewer tests and the production build passed.

## Shared Search and Games navigation

- Kept the Games header across both views. Search and Games switch in the current document with browser history and direct URLs. The query sits above the results on desktop and before the map on mobile.
- Checked both entry points with demo games, including query and filter retention, Back and Forward, a single connected header and a single tab.

## Custom Games dropdowns

- Reused the Search time picker for league, patch and sort. Long menus scroll, highlight the selected option and support keyboard navigation. The time picker keeps its range indicators.
- Exercised all three menus with invented options across five browser widths, including 320 px. Verified Home, End, Escape, outside dismissal, filtering and the Search time picker. All 116 viewer tests and the production build passed.

## Games first

- Games is the first navigation item and default view. Search remains directly available at `/?search`. Verified both landing URLs, tab order, filter retention, Back and Forward with demo games. All 116 viewer tests and the production build passed.

## Scenes and analysis

- Combined the single-map plan and side-by-side comparison designs. Selecting a similar play links the two maps by elapsed time and camera. Both layouts use one Notes drawer that opens over the workspace and saves with the scene.
- Checked demo search, linked stepping and zoom, team visibility, undo and redo, and saving and reopening notes in Chromium. Fixed narrow screens retaining the previous canvas width. Checked layouts down to 320 px. All 116 viewer tests and the production build passed.

## Replay links and timeline cuts

- Removed the old analysis sidebar and its duplicate game and sentence searches. Game links and replays opened from Analysis now use the shared game viewer. Games and Search remain in the header.
- Added synchronized Scene and Match tracks with separate events and recording gaps. A gap crossing the visible window keeps its full duration label. Tested clipped and trailing gaps, previous and next events, whole-game switching, replay return and linked seeking with synthetic demo data. All 118 viewer tests and the production build passed.

## UI review fixes

- Verified with a mocked scene API that a delayed save cannot overwrite a different scene or clear subsequent edits. Opened, edited and reloaded a synthetic roster with duplicate and unassigned roles.
- Checked stale and valid dashboard filters against the demo catalog. Kept the drawing, all 24 expanded results, selected card and paused timestamp through Games, whole-game replay, Results and browser Back/Forward in Chromium.
- Production build passed. All 119 viewer tests passed. Python had 524 passes and 49 skips.

## Comparison playback

- Added independent playback to the two analysis timelines. Rejoining follows the scene clock and speed. Checked paused and playing transitions in Chromium with demo recordings and verified the toggle stays in place from 320 to 1440 px. The viewer build and all 119 tests passed.
