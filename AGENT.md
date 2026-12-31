# AGENT.md

Guide for coding agents working on Ghostline.

## What this is

A coach sketches a League of Legends play on the minimap, and Ghostline finds similar moments from pro games. The user is a busy pro coach, so favour a few core features that are fast and obvious.

Read `docs/plan.md` for the phases and design decisions. All development documents go in `docs/`, except the viewer's plan in `viewer/AGENT.md`.

## Data rules

The match data is licensed for this hackathon only. Breaking these rules can disqualify the team.

- Never commit the data, anything derived from it, or trained weights. Write all of it to `artifacts/`. Only `artifacts/assets/` is committed: it holds Riot's pictures and public numbers, so never write match data there.
- Stage files by name, never with `git add -A`, and check `git diff --cached --name-only` before each commit.
- Tests use made-up fixtures, never real excerpts.
- Don't upload the data or derived tables anywhere.
- Documents may contain totals and charts, but not extracts.
- `ghostline ask` sends the coach's sentence and fixed instructions to OpenRouter and the provider it picks, which may keep them. Never add match data, results or drawings to that request.
- Never print, log, commit or send the OpenRouter key anywhere but OpenRouter.

## Setup

The data lives in a separate clone of `stl-hackathon-2026-grid-starter`. Point to it in a `.env` file at the repo root:

```
STL_DATA_DIR=../hackathon/stl-hackathon-2026-grid-starter
OPENROUTER_API_KEY=...   # only for searching with a sentence
```

```bash
uv sync
uv run pytest
uv run ghostline profile --series 20
uv run ghostline clean --series 20
uv run ghostline windows --series 20
uv run ghostline search sketches/01_bot_dive_4man.json --series 20
uv run ghostline ask "back off from dragon and traded for baron" --series 20   # see docs/how_story_search_works.md
uv run ghostline scoreboard
uv run ghostline approaches   # sample dragon approaches into artifacts/labels/ to be labelled
uv run ghostline labels       # compare two sets of labels
uv run ghostline behaviour    # measure the three phases in each regular dragon window
uv run ghostline tactics      # index what teams did at dragon and Baron, and where every player was
uv run ghostline tactics --catalog  # print components, tactic requirements and trade recipes
uv run ghostline ask --query queries/contest_disengage_trade.json  # offline search
uv run ghostline find stories/01_dragon_for_baron.json  # facts and drawings in order, without tactic names
uv run ghostline damage       # learn how much damage players took from each other. Needed for sentences about fighting
uv run ghostline vectors      # embed every window ahead of time for find. It stops and resumes
uv run ghostline story-review # make a local page to mark results by eye. --answers FILE scores it
uv run ghostline tactic-review      # make a local page to check back-offs by eye. --answers FILE scores it
uv run ghostline strategy     # learn movement classes without the four tactic rules
uv run ghostline behaviour-trial    # frozen v16, geometry, and both. See docs/dragon_behaviour.md
uv run ghostline behaviour-review   # write an offline blind validation pack
```

The encoder steps are `train`, `embed`, `evaluate`, `grading-pack` and `grade`. A full `train` takes about 15 minutes on an M5 Mac.

`ghostline trial` compares encoder versions from `config.toml` on validation games. Send its output to `artifacts/trials/run_<name>.txt`, and `uv run ghostline progress` shows how far it is.

`uv run ghostline serve` opens the search page, with the replay viewer behind **Games**. `viewer/AGENT.md` has its setup, and made-up games to try it without the data.

Sentences use the story search, set by `[ask].search`. `docs/how_story_search_works.md` explains it. `--search labels` uses the older one.

`GHOSTLINE_LIVE=1 uv run pytest tests/test_story_live.py -s` checks how well sentences are read, and `tests/test_ask_live.py` does so for the older search. They cost money, so they are off by default.

Leave out `--series` to run on everything. Run on 20 series first.

## Layout

| Path | Purpose |
|---|---|
| `config.toml` | Every tunable setting |
| `src/ghostline/feed.py` | Streaming, sessions, state merging, `!` reversals |
| `src/ghostline/geometry.py` | The fixed map frame and side mirroring |
| `src/ghostline/profile.py` | Phase 1: what the data contains |
| `src/ghostline/clean.py` | Phase 2: Parquet tables, dropped rows, reconciliation |
| `src/ghostline/positions.py` | Track segments and interpolation |
| `src/ghostline/roles.py` | Role inference |
| `src/ghostline/windows.py` | Phase 3: per-second timeline, overlapping windows, date splits |
| `src/ghostline/sketch.py` | The sketch JSON format |
| `src/ghostline/search.py` | The simple search, filters, and merging of overlapping hits |
| `src/ghostline/gamestate.py` | The situation at every second, from cleaned events only |
| `src/ghostline/situation.py` | Which seconds are in the situation a sketch asks for |
| `src/ghostline/plays.py` | Search for a play described in steps. The only reader of the tactic labels |
| `src/ghostline/ask.py` | Turns a sentence into those steps, through OpenRouter |
| `src/ghostline/story.py` | The form of a story: facts, and drawings in order. No tactic names |
| `src/ghostline/story_search.py` | Follows each game forward to where a story fits |
| `src/ghostline/story_rank.py` | Compares drawings with moments: embeddings, distances or random |
| `src/ghostline/damage.py` | Estimates damage taken from the other team every 5 s, learned from the feed's totals |
| `src/ghostline/story_ask.py` | Turns a sentence into a story, through OpenRouter |
| `src/ghostline/story_review.py` | The page to mark results by eye, and its score |
| `stories/` | 11 sentences and their stories, written by hand |
| `src/ghostline/scoreboard.py` | Grades the game state and the search by situation |
| `src/ghostline/approaches.py` | Dragon approaches to label, and comparing the labels. Rubric in `docs/dragon_labels.md` |
| `src/ghostline/behaviour*.py` | Movement measurements, weak supervision, frozen v16 experiments and blind review |
| `src/ghostline/tactic_facts.py`, `tactics.py` | Per-player evidence, areas of the map, and searchable tactics at dragon and Baron. See `docs/tactics.md` |
| `src/ghostline/tactic_review.py` | The page to check back-offs by eye, and its score |
| `src/ghostline/strategy.py` | Named movement prototypes fitted on distinct training phases |
| `src/ghostline/distance.py` | Straight-line distance. Add walking distance here |
| `src/ghostline/tokens.py` | Encoder inputs and simulated sketches |
| `src/ghostline/encoder.py` | The learned search |
| `src/ghostline/teacher.py` | The simple search's costs in bulk, for the encoder to copy |
| `src/ghostline/trials.py` | Compares encoder versions |
| `src/ghostline/progress.py` | Live view of the trials |
| `src/ghostline/evaluate.py` | Comparison of the first encoder and the simple search |
| `src/ghostline/grading.py` | Blind grading of the simple search against the mix |
| `src/ghostline/render.py` | Minimap pictures |
| `src/ghostline/api/`, `viewer/` | The viewer's server and web app. See `viewer/AGENT.md` |
| `sketches/` | 20 realistic sketches, written by hand |
| `artifacts/clean/` | Cleaned tables and `summary.json` (ignored by git) |

## Easy mistakes

- **Never normalise with a game's own `map.bounds`.** It comes in two versions. Use `geometry.to_uv`.
- **Mirror with `geometry.mirror_uv`.** A 180 degree turn swaps the dragon and Baron pits.
- **Order by game clock**, not by line order or `occurredAt`.
- **Never join positions across segments.** Use `positions.position_at`, which returns nothing when a position isn't known. About half of player-time is unknown.
- **Tune and pick models on validation games only.** The test games are the newest ones.
- **Never feed champion, player, team or patch into the encoder.** They are filters only. Snapshot density also hints at the champion, so thin dense windows.
- **Join on IDs**, never on names.
- **Keep the answer key apart.** Only `scoreboard.py` reads the feed's full-state snapshots. The code that builds game state must never read them.
- **Gold means gold earned** (`totalMoneyEarned`), not `netWorth`, which falls when items are used up.
- **A countdown can be set before 0:00.** It counts from 0:00, not from the clock it was set at.
- **Don't invent field names or fill gaps silently.** If the data disagrees with the plan, say so.

## Working style

- One CLI command per step, fixed seeds, settings in `config.toml`.
- Small commits on a branch. Merge into `main` once the tests and a full run pass.
- Add a short entry to `docs/ai_workflow.md` after each piece of work.
