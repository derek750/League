# Ghostline plan

Ghostline lets a coach sketch a play on the minimap and get back similar moments from pro games. This plan covers the data, the search and the evaluation behind that. It does not cover building a UI, an API or draft analysis. One feature for the finished product is planned at the end.

See [game-state search](game_state_search.md) for asking about objectives and team conditions when matching plays. Its first three steps are built. [Search by sentence](how_story_search_works.md) is built, runs with a real language model on all games, and performs very well.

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

## Finished product: coaches flag mistakes

Built, on the search page. Marks are kept in `artifacts/viewer/feedback`, one file each.

Coaches can mark any result as wrong or right, the same judgement as in the blind grading. For now the marks are only kept as data. Nothing retrains automatically.

**What the coach sees**
- Two buttons on every result: **Good match** and **Bad match**. One tap, no form.
- Marking is always optional. A coach who never taps gets the same search.
- "Bad match" removes the result straight away and shows the next one, so flagging helps the coach there and then.
- A mark can be undone.

**What is saved:** the sketch, the moment shown, its place in the list, the exact search and model version, and the mark. The team isn't saved, because the app has no accounts. An unmarked result counts as unknown, never as correct.

**What a mark does for now**
- It is saved as data, and nothing else reads it.
- "Bad match" also hides that moment from the results on screen. The model and the ranking of every other search stay the same.

**Retraining is a separate step that a person chooses to run.** No schedule or number of marks starts it. If we do retrain:
- "Bad match" marks are real near misses, checked by a person. In the encoder trials we could only guess at those.
- Compare the new version with the old one on marks kept out of training and on simulated sketches. A person decides whether to switch, and the old version is kept.
- Use many marks, not a few. In a study of football scenes, people repeated their own similarity judgements only about half the time.

The first blind grading set is kept for checking new versions and never trained on.

**To decide first**
- **Who shares marks?** Sketches reveal what a team is preparing. The default is that each team's sketches and marks stay private to that team. Using them to train a model for other teams would need the team's consent.
- **When is retraining worth it?** Unknown. Look at the first real marks before deciding.
- **Which data?** Our licence ends with the hackathon, for the match data and for models trained on it. A finished product needs its own data licence.

## Data rules

The match data is licensed for this hackathon only. The data, anything derived from it and trained weights stay in `artifacts/`, which git ignores. Tests use synthetic fixtures.
