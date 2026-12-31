# Simulator: plan

The [simulation agent plan](simulation_agent.md) covers side chat, synchronized replay and scenario editing and the Herald versus bot plates comparison.

Status · Watch and replay-backed Analyze scenes offer a Herald trade preview with editable assumptions, side-by-side playback and a sentence interpreter. See the [preview instructions](simulation_agent.md#try-the-first-preview). General route editing and full reward comparisons are planned.

## Goal

A coach asks the side chat during Watch or clicks Analyze. The recorded game plays on the left and an editable simulation plays on the right. The coach can also compare two simulated plans from the same starting moment. Example: the bot lane rotates to Herald, or stays for bot plates.

For each plan: time to get there, plates, objectives, gold, XP and level, and what was given up.

## What it is and isn't

It is a calculator with stated assumptions, not a game simulation. It estimates damage per second and damage taken, to say how long a turret or monster takes. It does not decide whether a fight is won or predict what the enemy does. The coach sets those, and can change them.

Every number carries its source, as in `viewer/AGENT.md`:

| Source | Example |
|---|---|
| Observed | Positions, levels, items, plates already taken |
| Rule | Plate gold at that minute, spawn times, minion values |
| Estimated | Stats, damage per second, seconds per plate, seconds to kill Herald. Editable, shown as a range |

## One comparison

1. Capture the replay time when the coach sends a simulation request or clicks Analyze. Carry over known positions, levels and items. Ask the coach to place missing participants.
2. Keep the replay on the left. Edit the right scene by chat or by selecting players and choosing destinations. Give each player steps such as move, take plates, take an objective, clear a wave, recall or wait.
3. Calculate each step’s start and end time. Play both maps on a shared clock.
4. Show gold, XP, levels, plates, objectives, waves missed and arrival times for the same interval. Label recorded evidence and simulated estimates.
5. To compare two hypothetical decisions, select a saved alternative on the left. Keep the recording available in the same selector.

## How each number is worked out

| Number | Method | Data needed |
|---|---|---|
| Travel time | Length of the drawn path / movement speed | Champion base speed (Data Dragon), boots from purchase events |
| Plates | Count that fit in the time, times plate value at that minute | Rules by patch, and the damage estimate below |
| Objectives | Arrival time, spawn time, assumed kill time, reward | Rules by patch |
| Minion gold and XP | Waves reaching the lane while there or away | Rules: wave timing (already in `rules.toml`), minion values |
| Level | Starting level plus XP gained | Level-up events. XP within a level is unknown, so show a range |
| Gold | Plan's gain on top of gold at the start | Each player's gold earned (built) |

Known so far for patch 26.1, to check against Riot's notes before use: plates stay all game, an outer plate is worth 120 and loses 10 a minute from 11:00 down to 80, and Herald spawns at 15:00. Older patches differ, so values go in `rules.toml` by patch.

## Damage estimate

How long a turret or monster takes comes from the players' estimated damage per second.

- **Stats:** champion base stats and level, plus item stats for the patch. Built: see `viewer/src/economy.ts`.
- **Damage per second:** basic attacks (AD, attack speed, on-hit items) plus abilities (ranks, ratios, cooldowns from Data Dragon or a short hand-written table per champion).
- **Target:** turret or monster health and resistances by patch and game minute, including plating and minions present.
- **Result:** seconds to each plate or to the kill, and health lost. Shown as a range, never one exact number.
- **Check it:** compare estimated plate times with the gaps between recorded plate events, and tune or widen the ranges from that. A champion whose estimate is far off is marked.

Not counted until added: runes, passives, stat shards, dragon buffs, ability ranks actually chosen.

## Patches

The simulator always shows two patches: the **game patch** the moment was played on and the **rules patch** the numbers come from. They match by default. The coach can switch the rules patch, for example to replay an old moment under current rules, and the screen says clearly that they differ. Observed things (positions, levels, items) still come from the game's own patch.

- Each patch's values live in `rules.toml`, with the date they were checked and the source.
- A patch with no checked values is never filled in silently. The screen names the older patch being used instead.
- Pro moments in "What pros did" are only mixed across patches whose rules for that play are the same.
- A `ghostline patch` command reports the newest patch from Data Dragon, the patches in the games and the patches the rules cover. It refreshes champion and item values from Data Dragon. Plate, objective and minion values are not in Data Dragon, so a person updates them from Riot's patch notes.
- Riot's notes call a patch 26.1 where the match data and `rules.toml` call it 16.1. The screen shows one name for both sides of the comparison: 16.1, with 26.1 beside it.

## What pros did

The part a calculator cannot do. Use the existing search to find similar pro moments, split them by what the team did next (took the plates or rotated), and show how often each happened and the team gold change 60 and 90 seconds later.

Show the number of matches. It is what happened, not proof that one choice caused it. Only compare games under the same plate rules.

## Phases

| Phase | Result |
|---|---|
| 0. Data | Gold and items per player: done. Still to check: XP, and plate timings |
| 1. Calculator | Damage estimate, pure functions and `rules.toml` values by patch, tested on made-up cases. One lane, plates against Herald |
| 2. Side by side | Two maps, one clock, the table, editable assumptions, the game and rules patches |
| 2b. Patch updates | The `ghostline patch` command and the mismatch warnings |
| 3. What pros did | The panel above |
| 4. More plays | Dragon, grubs, Baron, recalls, jungle camps |

Phases 1 and 2 are the demo. Phase 3 is what makes it more than a calculator.

## Open points

- XP does not appear in the player fields seen so far. Levels do.
- Item names Data Dragon lacks, and items that change by themselves (tear items, support item upgrades), are not tracked correctly yet.
- `viewer/AGENT.md` lists a game simulation as out of scope. Update it when phase 1 starts.
