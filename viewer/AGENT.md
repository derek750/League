# Ghostline viewer: agent guide and plan

The frontend for Ghostline: a local web app to draw and edit scenes, search for similar pro moments and replay them like a spectator client.

It has two pages, built from the same code:

| Page | For |
|---|---|
| `/?search` (`index.html`, `src/search/`) | **Search.** Draw a play or describe it, look through the results, watch one. |
| `/` and `/games.html` (`src/Dashboard.tsx`) | **Games dashboard.** Search the full catalog and open a replay with `?watch=ID` |
| `/games.html?viewer` (`src/App.tsx`) | **Analysis workspace.** Scenes, analysis and replay deep links |

The search page's **Open viewer** button shows the shared replay HUD in the current browser window, with compact navy and gold panels. Returning to results keeps the drawing and playback position. **Analyze** opens `games.html#game=…&from=…&to=…&analyze=1` in the current tab for editing. Keep all app navigation in the same tab. Good/Bad match and Find similar controls are deferred in issue #24.

Read the root `AGENT.md` first. Its data rules apply here too. This file is both the plan and the guide to what is built.

## Status

| Phase | State |
|---|---|
| 0. Check the data | Not started. It needs the dataset |
| 1. Replay | Built. Opened from real search results, but not checked in full on real games |
| 2. Search | Built, and checked on all 1,697 real games: drawing search and full-screen watching. Sentence search was checked with hand-written stories in place of the language model, not yet with the real one |
| 3. Grade | Not started |
| 4. Full HUD and layers | Partly built: kill feed, pit timers and toggles. Gold and items are on the player cards. No bottom scoreboard or CS |
| 5. Practice tool | Partly built: copying a moment, wards, shapes, text, buildings, undo, simulated minions in replays. No dummies, jungle camps, elemental terrain or ward list |

## Run it

```bash
uv run ghostline demo                              # made-up games, no dataset needed
(cd viewer && npm install && npm run build)
uv run ghostline serve --demo                      # then open http://127.0.0.1:8000
```

For real games run `clean` and `windows` first, then `serve` with no flag, or `serve --series 20`. Riot's map, champion, ultimate and dragon pictures and the ultimates' base cooldowns come with the repo in `artifacts/assets/`. `uv run ghostline art` updates them after a new patch, all but the sharper map (`rift.webp`, `rift_small.webp`). Dragon icons come from CommunityDragon, a mirror of the game's files.

To check the encoder, put the trained model at `artifacts/trials/16_wrong_lengths_long/model.pt`, then choose **Best** (simple search plus encoder) or **Simple** above the results in the replay viewer. The search page always uses the best one it has. A sample loaded with `--series` uses the same model. The vectors for every game take about 3.8 GB, so start with a sample on an 8 GB machine. The first start prepares them, which took 15 minutes on a Windows PC. Later starts take seconds. Only games from 15 March 2026 are unseen by the model.

While working on the viewer, run `npm run dev` next to `serve`. After changing `schemas.py`, run `npm run types`. Check with `npm run check`, `npm test` and `uv run pytest`.

| Path | Purpose |
|---|---|
| `src/ghostline/demo.py` | The made-up games |
| `src/ghostline/api/library.py` | Games and clips: positions with their source, the running score, buildings, timers |
| `src/ghostline/api/finder.py` | Search from a scene. Adds the encoder when a trained one is here |
| `src/ghostline/api/feedback.py` | Good and bad marks on results, one file each in `artifacts/viewer/feedback`. Kept as data only: nothing trains on them by itself |
| `viewer/src/search/SearchPage.tsx` | The search page: the drawing, its undo history and searching |
| `viewer/src/search/ReplayViewer.tsx` | The shared game viewer with the search page's compact HUD styling |
| `viewer/src/search/Board.tsx`, `Results.tsx`, `Stage.tsx` | The map to draw on, the results, and watching one |
| `viewer/src/search/figures.tsx`, `scenery.tsx` | Players and trails, and the map with its buildings, as SVG |
| `viewer/src/search/play.ts`, `clips.ts`, `happened.ts` | The drawing, a result's movement and its events, as plain functions |
| `viewer/src/search/plays.ts` | The six starter plays, drawn by hand |
| `viewer/src/search/SearchPage.tsx`, `MomentList.tsx` | Sentence search on Search and similar moments in Analysis. See `docs/how_story_search_works.md` |
| `src/ghostline/api/scenes.py` | Saved scenes, and turning one into a sketch |
| `src/ghostline/api/rules.toml` | Spawn times and minion waves by patch |
| `viewer/src/playback.ts` | What a clip shows at one moment. The honesty rules live here |
| `viewer/src/scene.ts`, `tools.ts` | Every edit to a scene, as plain functions |
| `viewer/src/map/paint.ts` | Drawing the map |
| `viewer/src/map/terrain.ts` | Where the jungle camps are |
| `viewer/src/map/vision.ts` | What a team can see |
| `viewer/src/camps.ts` | Camp countdowns |

## Goals

1. **Replay** any clip or game with a pro-broadcast style HUD.
2. **Create and edit** scenes on the map, practice-tool style.
3. **Search** from a scene and watch the results.
4. **Judge** results: "Good match" and "Bad match" on every result, and blind grading.

The user is a busy pro coach. Draw, search and watch must be fast and obvious. Everything else can be switched off.

## UI design preferences

- Search and Games share the header in `src/Workspace.tsx`. Keep navigation in the same document. Use the custom `Picker` from `src/search/bits.tsx` for dropdowns in these views.

- Use the `frontend-design` skill when available for future interface work, while following these project preferences.
- Keep visible copy minimal. Add text only when it helps the coach make a decision or understand a state; avoid explanatory captions that repeat what controls already communicate.
- Keep secondary layer controls in **Show and hide**. Do not duplicate Jungle timers or other layer switches on the playback bar.
- Preserve the existing navy and gold visual style. Prefer compact controls, clear hierarchy and accessible names over extra visible instructions.
- Front-page and focused-viewer maps share team colours, structure icons and sizes, objective state selection, and map shading. Keep these consistent through `map/appearance.ts`, `playback.ts` and the front-page adapter in `map/objectives.ts`.

Not in scope: hosting, accounts, draft analysis, live-game features, and a real game simulation (no combat, damage or pathfinding).

## Rule one: never pass off invented data as real

Everything on screen has a source, and the UI shows it.

| Source | Meaning | Look |
|---|---|---|
| Observed | In the feed at that second | Solid |
| Interpolated | Filled inside one segment, gap of 5 s or less | Solid, dashed trail |
| Unknown | Not known | Hidden, or a faded "last seen" marker |
| Simulated | Made from game rules, such as minions | Marked SIM, separate toggle |
| User | Placed or edited by the coach | Marked as edited |

Only about half of player-time is known. Replay glides a champion across a gap of up to 10 s when both ends are alive and the distance is walkable, with the dashed ring and trail of an estimate. Never glide across a longer gap, a death, a recall or a teleport. Copies of clips and search never use these estimates: path points after a gap are still marked `gap`.

**Vision** (Blue, Red, All, on the playback bar; All means no fog) counts champions, standing towers and nexus, and wards placed in a scene, blocked by walls. Bushes are left out for now. Clips have no wards or minions, so it shows the least a team saw: players outside it are faded, never hidden. Walls are read from the black parts of Riot's map picture, so without the art nothing blocks sight.

**Camps:** the feed records scuttle kills. Blue Buff, Red Buff, Gromp, Wolves, Raptors and Krugs can also show an estimated countdown from nearby gold gains during a covered window. For kited clears, the extended sighting radius excludes lane wave paths. Assign a reward to one compatible camp using group progress and recent approach distance. Multi-monster camps use full-group reward evidence. From patch 25.19 onward, a definite large-monster kill plus an observed departure and ten seconds without further observed fighting can also infer that leftover monsters despawned. A large-monster kill alone is insufficient. Estimates use a tilde. A recording gap leaves existing countdowns running. For delayed jungle gold, the previous observed position can support a complete unambiguous payout only with live observations at both ends of the window and no intervening respawn. Confirm at reward time. A bounded interpolated position is usable only when its confirming observation arrives; passive-income updates do not erase partial groups. Numeric camp timers appear only during the last 15 seconds before spawning, including first spawns. A detected clear hides the camp marker until the final countdown; at respawn the dot returns. Disabling numeric timers still keeps cleared camps hidden. Spawn and respawn durations come from the game's patch rules for standard Summoner's Rift, not Swiftplay. Every map uses Riot's primary monster spawn locators in `map/terrain.ts`, shared by rendering and clear detection; do not add visual offsets or move camps by eye.

**Analyze:** Scenes copied from games use the original replay clock for camps, objectives, kill and action feed, and event ticks. Camp estimates follow the original game clock. A saved scene reloads the original game's events from its origin. Blank scenes have no original game.

**Patches:** Click the version under the replay clock or by the scene's start time. It shows the match version, the first spawns from the timer rules and the stats version. Game search matches both 16.1 and 26.1 exactly. The server selects rules by the recorded game version, never by whether an objective was killed.


**Gold and items:** gold is each player's own, from the feed. Items are rebuilt from item events and the patch's recipes, because the feed never says a part was used up. Against the games' final inventories (20 series) about 9 in 10 items match; items that change by themselves don't. Stats are an estimate from base stats, level and items; right-click a player card to see them. Without `ghostline art` there are no items or stats.

**Which way round:** the map is never mirrored, on either page. Blue is always bottom-left. On the search page a drawing only finds moments with the same sides (`same_sides`): blue diving red never finds red diving blue. To find red plays, draw red. A sentence doesn't say which side we are, so it finds both, as does Analyze in the replay viewer. When one of those matched the red team, the coach's drawing is turned to match. The search page asks for every clip with `view=0`, so "us" is always blue in it, and `lay` in `search/play.ts` turns the drawing. The team that made the play has its name in its own colour. Results were once turned to line up with the drawing, but the map looked wrong that way.

## What we can show

"Recorded" means the pipeline already reads it. "Check" means the raw feed may have it, but nobody has verified that for this plan. Phase 0 settles those.

| Item | Status |
|---|---|
| Champion positions, alive or dead | Recorded |
| Champions, players, teams, picks and bans, roles (inferred) | Recorded |
| Kills, assists, deaths, kill feed | Recorded |
| Towers, plates, inhibitors, nexus | Recorded |
| Dragons, Baron, Herald, grubs, Atakhan, scuttle | Recorded |
| Ultimate casts | Recorded |
| CS over time | Check. Only early farm totals are used now |
| Gold, items, level, XP, health, respawn countdown | Check |
| Summoner spells, wards placed, other abilities | Not recorded (`docs/data_profile.md`) |
| Minion and jungle monster positions | Not used by the pipeline, so plan on simulating |
| Objective and camp timers | Derived from events plus game rules |

Game rules change between patches, and the data spans 2025 and 2026. Keep spawn times, wave timing and minion speed in one rules file **keyed by patch**, checked against patch notes. Do not hard-code them.

## HUD

Modelled on pro broadcast and in-game spectate. Confirm the layout against 2026 match VODs before building it: the references found so far are third-party overlays.

| Area | Contents |
|---|---|
| Top bar | Team names, series score, kills, gold and gold lead, towers, grubs, dragons, game clock |
| Top left | Next objective timers, Baron and Elder buff time |
| Left and right | Five champions each: portrait, role, level, K/D/A, ultimate used, dead or alive |
| Bottom | Scoreboard by lane: items, CS, gold difference |
| Side | Kill and objective feed |
| Bottom edge | Timeline with event markers and striped recording gaps. Hover or play through a gap to see its full duration. Play, pause, speed, previous and next event (step one second in scenes) |

A field with no data is left out. It is never shown as zero.

The kill and objective feed starts with recent events. **Show history** expands it into a scrollable list from game start through the current playback time, newest first. It never shows future events. Selecting an event before the selected moment switches to whole-game playback and seeks to it.

## Layers and toggles

Each can be switched on or off, and the choice is remembered: champions, names, trails, last-seen markers, structures, objectives, minions (SIM), jungle camps (SIM), timers, ranges, grid, wards (user-placed), coaching marks, HUD panels, and each player or team.

Choose **Analyze** at the right end of the replay bar to edit the next 30 seconds or the selected search window. **Plan** shows the editable roster, map and original replay events. **Similar plays** searches visible players across matches and can exclude the source game. Selecting a result places the matched replay beside the scene with a shared clock offset and camera. The roster moves behind **Players**. Open the matched replay for the full HUD and choose **Analysis** to return. Each timeline marks its own recording gaps and events. By default, scrubbing either one seeks both maps. Click **Synced** to play or seek each track independently. The highlighted track receives playback shortcuts and speed changes. Click **Unsynced** to align the match to the scene again. **Notes** opens the same overlay in both views. Save scene persists its text with the plan.

## Editing

- Draw freehand in yellow. Blue and Red identify the two teams. Dotted paths stop at the current playback time in Analyze and search comparisons. Seeking back shortens them. Gaps stay disconnected.
- Add, remove, or change the role or champion of a player. At most five a side, one of each role.
- Place wards, dummies and notes, and set objective and tower states.
- Hold the middle mouse button to pan and scroll to zoom.
- Undo and redo.
- **Fork a clip:** open any real moment as an editable scene. The original never changes.

## Borrowed from RiftKit

Looked at on 27 December 2026 (`map.riftkit.net`, version 2.0.1w). It is a static planner: it showed no timeline or playback in what we looked at.

| Feature | What we do with it | Phase |
|---|---|---|
| Freehand drawing | Coaching marks over a scene, or a copy of a clip. Ink is not searched. | 2 |
| Playback and drawing shortcuts | Space plays, Ctrl or Cmd + Z undoes a stroke and Shift with that shortcut redoes it | 2 |
| Team lists with hide buttons | Hide one player or a whole team. A hidden player is left out of the search, and the UI says so | 2 |
| Structures mini-map | Click towers and inhibitors on or off, with "all blue" and "all red". Replays set it from events | 5 |
| Elemental rift | Switch the terrain by dragon type. Replays could set it from dragon events | 5 |
| Ward list | Every placed ward, listed beside the map | 5 |
| Notes per game | Notes attached to each scene | 2 |
| Save and load | Already covered by scenes | 2 |
| Import from match history | Already covered by forking a clip | 5 |
| Download map image | Export a picture to share with players. A picture of a real moment is derived data, so it stays on the machine unless the licence allows sharing | Later |

Left out: live collaboration, accounts, Discord and adverts. The app is local only.

Marks, shapes and notes are part of a scene. They are tied to a time range, so they appear and disappear during playback.

## Scenes and search

A **scene** is what the editor saves: entities, timed keyframes, map state and notes. A **sketch** is the smaller format search already reads (`src/ghostline/sketch.py`). The server converts a scene to a sketch.

- Sketch coordinates are `u, v` from 0 to 1, with (0, 0) at the blue base. Screen y is flipped.
- "Us" always starts bottom-left.
- Path points are spread evenly over `seconds`, unless a player has `times`. Scenes always send times.
- Only champion paths and roles are searched, plus the `clock` and `contains` filters. With `every_event`, a moment must have all the chosen events, not just one. With `same_sides`, blue must do what the scene's us does. The UI must say that wards, minions and champion choice don't affect results.
- A result with `view = 1` has red as "us". Show the real map, and turn the drawing with `otherSide` (see "Which way round" above).

## Architecture

```
viewer/ (Vite, React, TypeScript)  ->  HTTP on 127.0.0.1  ->  src/ghostline/api/ (FastAPI)  ->  artifacts/
```

- **Map:** Canvas 2D for the moving layers, ordinary HTML for the HUD. Move to PixiJS only if it is measurably slow.
- **Playback:** the API sends a clip once. The browser animates it, so scrubbing makes no requests.
- **Python stays the source of truth** for geometry, sketch rules and search. Don't reimplement search in TypeScript.
- **Startup:** load the timeline and windows once. The best encoder's vectors for all windows take about 3.8 GB, so cache them to disk, and fall back to the simple search when there is no model. `ghostline embed` only covers the first encoder today.
- New commands: `serve`, `demo` and `art`.

## API

| Method and path | Does |
|---|---|
| `GET /api/health` | What is loaded: data, search methods, optional fields |
| `GET /api/games?text=` | List and filter by league, team, date, patch |
| `GET /api/map` | Every building, for an empty scene |
| `GET /api/games/{game_id}/clip?start=&end=&view=` | Per-second positions with their source, events, HUD state |
| `POST /api/search` | Sketch, method, k and filters. Returns moments with score, coverage, events and when the play itself starts and ends |
| `POST /api/ask` | A sentence and k. Returns how it was understood (each step, with what must be true and what is better), what wasn't searched, and the certain and possible moments. The drawing isn't used |
| `GET`, `POST /api/scenes` | List and create scenes |
| `GET`, `PUT`, `DELETE /api/scenes/{id}` | Read, save and delete one |
| `POST /api/feedback`, `DELETE /api/feedback/{id}` | Mark a result good or bad, or undo |
| `GET /api/grading` | Not built. Blind items: sketch and moment, never which search found it |
| `PUT /api/grading/{sketch}/{image}` | Not built. Save 1 or 0 into `grades.csv` |

Define request and response types once with Pydantic and generate the TypeScript types from the OpenAPI schema.

## Data and asset rules

- The server binds to `127.0.0.1` only. Don't deploy it, tunnel it or load match data into a hosted service.
- Scenes forked from real games, feedback and grades are derived data. Save them under `artifacts/viewer/`, never in git.
- No analytics or error reporting that sends anything out. The one thing sent is a sentence typed into the search box, which goes from the server to OpenRouter. The browser never gets the key.
- UI tests use made-up fixtures.
- Champion icons and the map are Riot's. They are committed in `artifacts/assets/`. Keep a plain fallback like `render.py`, in case they have to come out. Check Riot's fan content policy and the hackathon rules before using them, and show Riot's notice.

## Phases

Each phase ends with something usable. Merge when tests and a run on 20 series pass.

| Phase | Builds | Done when |
|---|---|---|
| 0. Check the data | Inventory of raw feed fields, then the final HUD contents | Every "Check" row above is Recorded or Not recorded |
| 1. Replay | API for games and clips, map, playback, top bar, champion panels | A coach can open a game and scrub it, with gaps shown honestly |
| 2. Search | Scene editor for champion paths, search, result list, freehand marks, notes, hide buttons, tool keys | Draw, search and watch a result without leaving the page |
| 3. Grade | Blind grading screen | Grades match what `ghostline grade` reads |
| 4. Full HUD and layers | Scoreboard, feed, timers, toggles, fields found in phase 0 | Presets work |
| 5. Practice tool | Forking, wards, dummies, shapes and labels, structure and rift controls, SIM minions and camps, undo | A forked clip can be edited, saved and searched |
| Later | A map of the encoder vectors, per-player match highlighting | |

**The grading screen needs a change first.** `answer_key.json` holds only ranks, not which window each image shows. `grading-pack` must also write a `moments.json` (window and view), and list it in `OURS` in `grading.py`. Never regenerate a pack that already has grades. If grading is urgent, do it from the pictures now and don't wait for this.

## Open questions

1. Is phase 3 worth building, or will grading be finished from the pictures first?
2. Do the hackathon rules allow Riot art?
3. Who has the dataset and trained models? The viewer was built without either.
4. Is one coach on one laptop enough? The plan assumes yes.
