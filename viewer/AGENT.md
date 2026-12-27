# Ghostline viewer: agent guide and plan

The frontend for Ghostline: a local web app to draw and edit scenes, search for similar pro moments and replay them like a spectator client.

Read the root `AGENT.md` first. Its data rules apply here too. This file is a plan: **no viewer code exists yet**.

## Goals

1. **Replay** any clip or game with a pro-broadcast style HUD.
2. **Create and edit** scenes on the map, practice-tool style.
3. **Search** from a scene and watch the results.
4. **Judge** results: blind grading now, "Not this" and "Good match" later (`docs/plan.md`).

The user is a busy pro coach. Draw, search and watch must be fast and obvious. Everything else can be switched off.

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

Only about half of player-time is known. Never glide a champion across a gap, death, recall or teleport.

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
| Bottom edge | Timeline with event markers, play, pause, speed, step one second |

A field with no data is left out. It is never shown as zero.

## Layers and toggles

Each can be switched on or off, and the choice is remembered: champions, names, trails, last-seen markers, structures, objectives, minions (SIM), jungle camps (SIM), timers, ranges, grid, wards (user-placed), coaching marks, HUD panels, and each player or team.

Two presets: **Spectate** (HUD on, editing off) and **Practice** (editing tools on).

## Editing

- Drag champions, and draw or record a path with timing.
- Add, remove, or change the role or champion of a player. At most five a side, one of each role.
- Place wards, dummies and notes, and set objective and tower states.
- Draw, label and erase over the map (see the next section).
- Undo and redo.
- **Fork a clip:** open any real moment as an editable scene. The original never changes.

## Borrowed from RiftKit

Looked at on 27 December 2026 (`map.riftkit.net`, version 2.0.1w). It is a static planner: it showed no timeline or playback in what we looked at.

| Feature | What we do with it | Phase |
|---|---|---|
| Freehand drawing | Coaching marks over any scene or clip. Ink is not searched, but a line can be turned into a player's path | 2 |
| Shapes and text labels | Arrows, circles and labels on the map | 5 |
| Eraser | Removes marks and placed objects, never recorded data | 2 |
| One key per tool | `Space` or middle button pans, `Ctrl` moves, `t` text, `s` shapes, `w` wards, `e` eraser. Show the key in each tooltip | 2 |
| Team lists with hide buttons | Hide one player or a whole team. A hidden player is left out of the search, and the UI says so | 2 |
| Structures mini-map | Click towers and inhibitors on or off, with "all blue" and "all red". Replays set it from events | 5 |
| Elemental rift | Switch the terrain by dragon type. Replays could set it from dragon events | 5 |
| Ward list | Every placed ward, listed beside the map | 5 |
| Notes per game | Notes attached to each scene and clip | 2 |
| Save and load | Already covered by scenes | 2 |
| Import from match history | Already covered by forking a clip | 5 |
| Download map image | Export a picture to share with players. A picture of a real moment is derived data, so it stays on the machine unless the licence allows sharing | Later |

Left out: live collaboration, accounts, Discord and adverts. The app is local only.

Marks, shapes and notes are part of a scene. They are tied to a time range, so they appear and disappear during playback.

## Scenes and search

A **scene** is what the editor saves: entities, timed keyframes, map state and notes. A **sketch** is the smaller format search already reads (`src/ghostline/sketch.py`). The viewer converts a scene to a sketch.

- Sketch coordinates are `u, v` from 0 to 1, with (0, 0) at the blue base. Screen y is flipped.
- "Us" always starts bottom-left.
- Path points are spread evenly over `seconds`. So resample keyframes evenly, or extend `parse` to accept times.
- Only champion paths and roles are searched, plus the `clock` and `contains` filters. The UI must say that wards, minions and champion choice don't affect results.
- A result with `view = 1` has red as "us". Show it mirrored with `geometry.mirror_uv`, so it lines up with the sketch. Offer a toggle to the real sides.

## Architecture

```
viewer/ (Vite, React, TypeScript)  ->  HTTP on 127.0.0.1  ->  src/ghostline/api/ (FastAPI)  ->  artifacts/
```

- **Map:** Canvas 2D for the moving layers, ordinary HTML for the HUD. Move to PixiJS only if it is measurably slow.
- **Playback:** the API sends a clip once. The browser animates it, so scrubbing makes no requests.
- **Python stays the source of truth** for geometry, sketch rules and search. Don't reimplement search in TypeScript.
- **Startup:** load the timeline and windows once.
- One new command: `uv run ghostline serve`.

## API

| Method and path | Does |
|---|---|
| `GET /api/health` | What is loaded |
| `GET /api/games` | List and filter by league, team, date, patch |
| `GET /api/games/{game_id}` | Teams, players, roles, champions, draft, result |
| `GET /api/games/{game_id}/clip?from=&to=&view=` | Per-second positions with their source, events, HUD state |
| `POST /api/search` | Scene, k and filters. Returns moments with score, coverage and events |
| `GET`, `POST /api/scenes` | List and create scenes |
| `GET`, `PUT`, `DELETE /api/scenes/{id}` | Read, save and delete one |
| `POST /api/feedback`, `DELETE /api/feedback/{id}` | Mark a result, or undo |
| `GET /api/grading` | Blind items: sketch and moment, never which search found it |
| `PUT /api/grading/{sketch}/{image}` | Save 1 or 0 into `grades.csv` |

Define request and response types once with Pydantic and generate the TypeScript types from the OpenAPI schema.

## Data and asset rules

- The server binds to `127.0.0.1` only. Don't deploy it, tunnel it or load match data into a hosted service.
- Scenes forked from real games, feedback and grades are derived data. Save them under `artifacts/viewer/`, never in git.
- No analytics or error reporting that sends anything out.
- UI tests use made-up fixtures.
- Champion icons and the map are Riot's. Don't commit them: fetch them into `artifacts/assets/`, and keep a plain fallback like `render.py`. Check Riot's fan content policy and the hackathon rules before using them, and show Riot's notice.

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
| Later | "Not this" feedback, per-player match highlighting | |

**The grading screen needs a change first.** `answer_key.json` holds only ranks, not which window each image shows. `grading-pack` must also write a `moments.json` (window and view), and list it in `OURS` in `grading.py`. Never regenerate a pack that already has grades. If grading is urgent, do it from the pictures now and don't wait for this.

## Open questions

1. Is phase 3 worth building, or will grading be finished from the pictures first?
2. Do the hackathon rules allow Riot art?
3. Who has the dataset and trained models? This plan was written without either.
4. Is one coach on one laptop enough? The plan assumes yes.
