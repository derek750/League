# Search by movement and game state

**Status:** Steps 1 to 3 are built and pass `ghostline scoreboard`. Step 4 is not started, because it needs coaches. Coaches have not yet seen steps 1 to 3 either, so we don't know whether they are useful. See [Results](#results) and [Decisions](#decisions).

## Why

Our goal is to help coaches find and compare how pro teams respond to the same tactical situation. A coach can sketch a movement, specify which facts must match and review different decisions and outcomes side by side. For example, with the enemy on three drakes, when did teams keep attacking dragon, turn to fight or back away? Including failed attempts lets coaches study the choices teams made even when nobody secured the objective.

A drawn path says where players moved, not why. The same four players walking into river could be setting up for dragon, contesting it, or chasing after a fight.

A coach wants to ask:

> "Show me how teams enter river with four players when dragon spawns in about 30 seconds and the enemy has already taken two drakes."

That should include attempts where the team backs off and nobody takes dragon.

Today's filters can't express this. `clock` limits when a window starts, and `contains: ["dragon"]` requires a dragon kill inside the window, which hides the failed setups.

## The steps

| Step | What the coach gets | Changes the ranking? |
|---|---|---|
| 1. Show the situation | Every result says what was going on | No |
| 2. Filter by situation | Only plays from the situation they ask for | No, it only removes results |
| 3. Rank by situation | Close matches when exact ones are rare | Yes |
| 4. Recognise behaviour | "Stayed on Baron" or "turned to fight" | To be decided |

A sketch that asks for no situation gives the same results as before in every step.

## Step 1: show the situation

Add one line to each result:

> At 18:00 · Dragon in 40s · Drakes 1-2 · Alive 5-5

Below it, list who took what during the window, such as "18:12 · They took dragon" and "18:17 · We destroyed a tower".

**Where it comes from.** `ghostline windows` replays each game's cleaned events once and keeps the state for every second.

| Signal | Source |
|---|---|
| Dragon, Baron and Herald: alive, or time until spawn | Spawn events and countdowns in the feed |
| Elemental drakes per side | Drake kills, leaving out Elder |
| Players alive per side | Kills and respawns |
| Towers down per side | Tower kills, minus nexus towers that respawn |
| Objectives and towers taken | The cleaned `events` table |
| Gold difference | `netWorth` for both teams in the feed. Can come later |

**The feed already has spawn timers**, so we don't need to work out the rules for each patch. In 200 series (487 games, before cleaning):
- Every dragon, Baron and Herald kill had a spawn event before it.
- Of about 2,250 elemental drake spawns, 25 had no countdown. Show "unknown" for those.
- On respawns, the spawn event comes about 6 seconds before the countdown ends for dragons, and 20 seconds before for Baron.
- `clean.py` keeps the countdown's monster and seconds in the `events` table.

**Keep every signal as a plain value**, such as 3 drakes or 30 seconds, not as a vector. Then it can be checked exactly and shown beside the result. Vectors are only for movement.

**Rules**
- Use only events before the second being described. Never look ahead to the next kill.
- Show "unknown" rather than guess.
- Swap the team values when the search is from red's side.

**Done when** the line is right on a set of moments checked by hand, and coaches say it helps them judge a result.

**Decided:** "spawned" means the end of the countdown. See [Decisions](#decisions).

## Step 2: filter by situation

Let the coach ask for a situation. Everything under `state` must match. Results that don't fit, or where the value is unknown, are removed, like the existing `clock` and `contains` filters.

```json
{
  "seconds": 15,
  "us": [
    {"role": "jungle", "path": [[0.55, 0.41], [0.65, 0.33]]},
    {"role": "support", "path": [[0.79, 0.22], [0.68, 0.32]]}
  ],
  "state": {
    "dragon": {"status": "upcoming", "spawn_in_s": [20, 40]},
    "them": {"elemental_drakes": 2}
  }
}
```

The coach can also ask who took something during the play. This finds trades of a tower for dragon:

```json
{
  "outcomes": [
    {"kind": "dragon", "taken_by": "them"},
    {"kind": "tower", "taken_by": "us"}
  ]
}
```

All conditions must hold, in any order. `taken_by` is `us`, `them`, `either` or `neither`. Without `outcomes`, successful and failed attempts both appear.

### Which second do we check?

A result is a 30-second window, but the coach's play is often shorter and can begin partway through it.

| Game time | What happens | Time until dragon |
|---|---|---|
| 18:00 | The window starts | 40 s |
| **18:10** | **The matched play starts** | **30 s** |
| 18:25 | The matched play ends | 15 s |
| 18:30 | The window ends | 10 s |

The coach means the time when the play starts, so the right answer is 30 s. Reading it at the window's start gives 40 s, and a filter for 25 to 35 seconds would wrongly drop this result.

The search tries many starts inside each window but only returns the best score, not which start won. So step 2 has to:
- **Keep the start.** Return it with the score, and read the state there.
- **Agree on one start.** The mix adds the simple search and the encoder, and each may prefer a different start. The simplest choice is to use the simple search's, since it tries every second.
- **Check the filter before picking the best start**, so a start that fits isn't hidden by a slightly better one that doesn't.
- **Keep the matched length.** The simple search also tries plays at 0.67 and 1.5 times the drawn speed, so the play's end depends on which speed won. `outcomes` needs that end.

Step 1 avoids all this by describing the start of the window and saying so. From step 2 the line describes the start of the play.

**Done when** the example at the top returns setups that fit, including ones where nobody took dragon.

**Decided:** `elemental_drakes: 2` means exactly two, and `[2, 4]` means two to four. For grubs, `us` means we took at least one, whatever they did. See [Decisions](#decisions).

**Tests:** a trade between two sides, an event exactly at the start or end of a play, an event inside the window but outside the play, a tower that respawned, an unknown timer, and swapped sides. Reject misspelt fields, which `sketch.py` ignores today. Changing later events must never change an earlier state.

## Step 3: rank by situation

Step 2 only knows "must match". This step adds "would be nice", for when exact matches are rare or the coach is flexible. Build it if step 2 often returns too few results, or coaches ask for it.

`prefer` takes the same fields as `state`, except an objective's status, which is always strict. A live dragon never appears when the coach asked for an upcoming one.

```json
{
  "state": {"them": {"elemental_drakes": 3}},
  "prefer": {"us": {"elemental_drakes": 2}}
}
```

Here the enemy must have three drakes, and we would ideally have two. For plays with equally good movement:

| Drakes, us-them | Result |
|---|---|
| 2-3 | First. Matches exactly |
| 1-3 | Lower. One drake away |
| 2-2 | Removed, however well the paths match |

Timers work the same way: if the coach prefers 20 to 40 seconds, a dragon spawning in 45 seconds still appears, lower down. Unknown values count as no match and are shown as unknown.

Start with a simple score that a coach could follow:

```text
score = 0.7 × movement similarity + 0.3 × situation similarity
```

- **Movement** is whichever search we use after the blind grading: the simple search, or its mix with encoder v16. Its cost must first be converted to a 0 to 1 scale.
- **Situation** is the average over the preferred conditions only. Conditions under `state` have already done their job as filters.
- **The weights are a first guess** and have not been tuned. With no preferences, the score is skipped and the ranking is the old one.

Keep the situation out of the encoder, so it doesn't need retraining. A learned situation vector is worth trying only if this simple score falls short.

**Still open:** what to tune the weights on. Simulated sketches have no situation of their own, and one copied from the hidden moment would only reward asking about it. Coaches' judgements are the honest source.

**Done when** a blind grading asks "does the movement match?" and "does the situation match?", and more of the top ten satisfy both than with movement alone, without making the movement matches worse.

## Step 4: recognise behaviour

The longer-term goal:

> "Show me teams that stay on Baron as the enemy approaches. Then show me teams that leave the pit and turn to fight."

| Behaviour | What it looks like |
|---|---|
| Stay | Most of the team remains in the pit as the enemy closes in |
| Turn | Players leave the pit towards the enemy |
| Back off | Players leave the pit away from the enemy |
| Split | Some stay while others go to fight |

**Start small.** Describe what players did, using simple movement rules. Have coaches check examples of each behaviour. Other actions, such as flanking or contesting dragon, can be added the same way.

**Later, with enough labels,** a small classifier could predict a probability for each action:
- Train it on top of encoder v16 with v16 frozen, so movement search doesn't change.
- It may also read plain values from the start of the play, such as drake counts.
- v16's vectors cover the whole window. To say what a team is already doing when the play starts, use only positions from before that moment.
- Add it to the ranking only if it beats movement plus filters on the same searches, reviewed by coaches.

**What the data can't tell us**
- **Monster health isn't recorded**, so standing in the pit may or may not mean attacking Baron.
- **Intent isn't visible.** A bait and a real attempt that turns into a fight can look the same. Leave "bait" as a label for coaches.
- **Quiet moments are seen less.** Positions arrive only with events, so fights are recorded better than a team quietly holding the pit. Rules could find too many turns and too few stays. Missing positions must never count as leaving the pit.

| 15 seconds before a | Seconds with positions (median) | No gap over 5 s |
|---|---|---|
| Baron kill | 34% | 39% |
| Dragon kill | 31% | 44% |
| Champion kill | 50% | 66% |

Measured on a sample of 20 series.

**Decide in this step:** whether enough approaches are visible for this to work. Check that before building anything.

## Maybe later: team formation

One vector per team could help find similar formations. Try it only if movement search misses matches that look obvious to a coach. A coach often draws two or three players, and one vector would sum up all five. The first encoder had a similar problem with one vector for all ten players: it found the original moment in the top 10 for 60% of test sketches, against 85% for v16. See `encoder_trials.md`.

@RESULTS@
## Data rules

Tests use made-up games. State timelines and any trained weights stay in `artifacts/`.
