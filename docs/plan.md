# Ghostline plan

Ghostline lets a coach sketch a play on the minimap and get back similar moments from pro games. This plan covers the data, the search and the evaluation behind that. It does not cover a UI, an API or draft analysis.

## Status

| Phase | State |
|---|---|
| 1. Profile the data | Done. See `data_profile.md` |
| 2. Clean the data | Done. See `cleaning_report.md` |
| 3. Windows, search and encoder | Built. Waiting for blind grading. See `search_report.md` and `encoder_trials.md` |

## Design decisions

1. **One fixed map frame.** Towers have identical coordinates in every game, but `map.bounds` comes in two versions. Normalising each game by its own bounds would put the same spot in two places and break mirroring. Positions are normalised with one square frame fitted to the tower and nexus landmarks. Raw positions and the original bounds are kept.
2. **One snapshot per game second.** Every in-game event carries all 10 players' positions, refreshed about once a second. Champions with spammable ultimates trigger hundreds of extra events, so dense windows are also thinned. Otherwise the encoder could learn the champion from timing alone.
3. **Game clock, not timestamps.** `occurredAt` keeps running during pauses, and some lines arrive a few seconds late, so order and gaps come from the game clock.
4. **Windows overlap.** They are 30 s long and start every 5 s, so any play up to 25 s is whole in at least one window. Extra windows end at each kill, tower and epic monster.
5. **Results are distinct moments.** Hits from the same game within 60 s merge into one.
6. **Sketches can be loose.** Roles are optional, and timing can slide by up to 10 s, because a coach draws order rather than exact seconds.
7. **Baseline first.** The distance-based search is a usable tool by itself. The encoder is recommended only if it beats the baseline.
8. **Gaps are normal.** Only about half of player-time has a known or safely interpolated position. The search scores what was observed and treats the rest as missing.
9. **Both sides of every window.** The brief indexed both views only when no team was clearly acting. That would hide failed plays: when defenders win a dive, the window would only exist from their side. Every window is stored from both sides, and the acting team is a label.
10. **No circular inputs.** Champion, player, team, patch and anything after the window are filters, never encoder inputs. What ended the window is also only a filter.

## Phase 1: profile

- Report event types, where positions appear, position gaps by game phase, clock behaviour, and what is not recorded.
- Run a dive coverage test on 50 early bot-lane dives chosen from kill and tower events only.
- Output: `docs/data_profile.md`.

## Phase 2: clean

- Merge partial states by ID within each feed session, and apply `!` events as reversals.
- Drop invalid sessions and games that never started. Log every dropped row with a reason.
- Rebuild alive state from kill and respawn events.
- Count each dragon once when it arrives as both `slayDragon` and a specific drake.
- Give each team exactly one of each role, with a confidence value.
- Never interpolate across a death, respawn, recall, teleport or a gap over 5 s. Flag anything interpolated.
- Reconcile kills, towers, objectives and winners against each game's final state.
- Output: `games`, `participants`, `drafts`, `events` and `positions` as Parquet, plus `docs/cleaning_report.md`.

## Phase 3: windows, search, encoder

1. Store a per-second timeline for each game and treat windows as slices of it.
2. Build the baseline search with a swappable distance function, role matching and time slack. Sketches longer than 30 s compare a longer slice of the timeline.
3. Write 20 realistic sketches and fix obvious failures before training.
4. Train a small transformer (under 1M parameters, 128-dimensional output) contrastively on simulated sketches.
5. Split by whole series and date:

   | Set | Dates | Series |
   |---|---|---|
   | Train | all of 2025 | 526 |
   | Validation | January to 1 March 2026 | 97 |
   | Test | 28 March 2026 onward | 105 |

   Counts are series with at least one valid game. There are no LCK games in 2026, so the test set covers only the LEC and LCS.
6. Export the top 10 from each method, shuffled and unlabelled, for blind grading. Then compute P@10.

## Data rules

The match data is licensed for this hackathon only. The data, anything derived from it and trained weights stay in `artifacts/`, which git ignores. Tests use synthetic fixtures.
