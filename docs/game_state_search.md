# Search by movement and game state

**Status:** Steps 1 and 2 are built and pass `ghostline scoreboard`. Step 3 is built and has unit tests, but the scoreboard has no score for it and its blind grading hasn't been done. Step 4 is not started, because it needs coaches. Coaches have not seen any of it, so we don't know whether it is useful. See [Results](#results) and [Decisions](#decisions).

## Why

Our goal is to help coaches find and compare how pro teams respond to the same tactical situation. A coach can sketch a movement, specify which facts must match and review different decisions and outcomes side by side. For example, with the enemy on three drakes, when did teams keep attacking dragon, turn to fight or back away? Including failed attempts lets coaches study the choices teams made even when nobody secured the objective.

To ask in plain words instead of JSON, see [search by sentence](text_search.md).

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

> At 18:00 · Gold -1.2k · Dragon in 40s · Drakes 1-2 · Alive 5-5 · Towers lost 2-1 · Grubs 0-3

Below it, list who took what during the window, such as "18:12 · They took dragon" and "18:17 · We destroyed a tower".

**Where it comes from.** `ghostline windows` replays each game's cleaned events once and keeps the state for every second.

| Signal | Source |
|---|---|
| Dragon, Baron and Herald: alive, or time until spawn | Spawn events and countdowns in the feed |
| Elemental drakes per side | Drake kills, leaving out Elder |
| Players alive per side | Kills and respawns |
| Towers down per side | Tower kills, minus nexus towers that respawn |
| Inhibitors down per side | Inhibitor kills, minus those that respawn |
| Barons, Heralds, grubs, Atakhan and Elders per side | Their kills |
| Gold lead | Each team's `totalMoneyEarned`, sent with nearly every event |
| Objectives and towers taken during the play | The cleaned `events` table |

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

### First labelling round (dragon)

Can AI readers label what a team did at dragon, well enough to train a model? Only partly so far.

`ghostline approaches` found 10,998 times that three or more of one team came near the dragon pit (train and validation games), and picked 300 at random. Two sets of AI subagents each labelled all 300 with [the rubric](dragon_labels.md), without seeing each other's answers. A third settled their disagreements. `ghostline labels` compares them.

| | |
|---|---|
| Two readers agree | 90% (271 of 300), Cohen's kappa 0.74 |
| Agreement when both were sure (190) | 100% |
| Agreement when either had doubts (110) | 74% |
| Third reader sure of its verdict | 4 of 29 |

**The labels are mostly one class.** The two readers both said `stay` for 220, `back_off` for 32, `unclear` for 9, `turn` for 8 and `split` for 2. Nobody used `other`. A model that always says `stay` would agree with them about three times in four, so a classifier has to beat that.

**Agreeing is not the same as being right.** The AI that ran the round then labelled 24 of the agreed ones without seeing the answers, drawn mostly from the rarer labels:

| Agreed label | The check matched |
|---|---|
| `stay` | 10 of 10 |
| `split` | 2 of 2 |
| `back_off` | 3 of 6 |
| `unclear` | 1 of 3 |
| `turn` | 0 of 3 |

On a second look, the readers were right in 3 of the 8 misses and the other 5 could go either way. No person has checked any of these labels.

**Where the rubric fails.** The readers kept hitting the same gaps. Proposed changes, not yet tested:
- A player has left only when more than 3,500 units from the pit on two lines running, and the team has moved only when half of those alive have.
- If the team leaves while dragon is still up and the enemy is close, that is `back_off`, however long they held first.
- With under 15 s of positions after the deciding moment and no later dragon or kill, say `unclear`.
- `split` needs two players near and two clearly elsewhere.

**Not covered:** approaches by one or two players, and Baron. Labels are in `artifacts/labels/`, which is not committed.

**Follow-up.** The [dragon behaviour experiments](dragon_behaviour.md) use three phases within the existing 30 s search window. The first 300 labels remain separate. Search by drawing still has no tactic filter. [Search by sentence](text_search.md) and offline JSON queries can use the [tactic tree](tactics.md) to combine movement with starting conditions and later outcomes.

## Maybe later: team formation

One vector per team could help find similar formations. Try it only if movement search misses matches that look obvious to a coach. A coach often draws two or three players, and one vector would sum up all five. The first encoder had a similar problem with one vector for all ten players: it found the original moment in the top 10 for 60% of test sketches, against 85% for v16. See `encoder_trials.md`.

## Results

`ghostline scoreboard` on all train and validation games. The test games were not used.

### Facts right

Compared with 13,327 full-state snapshots that the feed sent during play, in 1,409 games. The code that builds the game state never reads them.

| Fact | Before | Now | Wrong | Unknown |
|---|---|---|---|---|
| Elemental drakes per side | 0% (all unknown) | 100% | 0 | 0 |
| Players alive per side | 0% | 100% | 0 | 0 |
| Towers down per side | 0% | 100% | 0 | 0 |
| Barons, Heralds, grubs, Elders and Atakhan per side | 0% | 100% | 0 | 0 |
| Inhibitors down per side | 0% | 100% | 0 | 0 |
| Gold lead, to the exact gold | 0% | 100% | 0 | 0 |
| Dragon: on the map or not | 0% | 99.62% | 51 | 0 |
| Baron: on the map or not | 0% | 99.05% | 126 | 0 |
| Herald: on the map or not | 0% | 99.97% | 4 | 0 |
| Spawn time, within 2 s of the spawn event plus its offset (10,249 spawns) | 0% | 99.04% | 1 | 97 |

- **Objective counts and inhibitors are graded only where either side of the comparison isn't zero**, because two zeros agree too easily. That leaves 1,605 checks for Baron, 5,536 for Herald, 15,053 for grubs, 3,357 for Atakhan, 213 for Elder and 553 for inhibitors.
- **Gold is graded against the snapshots' own `moneyDifference`**, which ordinary events never carry. A snapshot comes right after an event, so this shows the number is right when the feed speaks. Between events we repeat the last lead. After 6 to 30 s of silence, the next lead differs by 75 to 100 gold in the median case, and by no more than about 300 nine times in ten. We say "unknown" after 30 s, which is 1.5% of game time.
- **Every status miss falls between the spawn event and the end of the countdown.** In each, the feed has already sent the spawn event and its snapshot calls the monster alive, while its countdown is still running, so we say it is seconds away. This is the difference in what "spawned" means, not a missed kill or spawn.

  | Misses | Count | Seconds left on our countdown |
  |---|---|---|
  | Dragon | 51 of 51 in that gap | 1 to 7 |
  | Baron | 126 of 126 in that gap | 1 to 20 |
  | Herald | 4 of 4 in that gap | 1 to 2 |
- **The 97 unknown timers are elemental drakes with no countdown** (1.5% of elemental drake spawns). All appear exactly 5:00 after a kill. We show "timer unknown" until the spawn event.
- **Baron status and spawn times pass by little.** A change that loses a few hundred of them would fail.
- **Snapshot countdowns:** those started after a kill agree with ours within 2 s every time. Those started before the game (first dragon, Baron and Herald) run about 5 to 8 s ahead of ours. The spawn events agree with ours, so we take the snapshots' countdown to start before 0:00. This is not part of the pass.
- **Random moments** were checked too, because snapshots cluster around monster kills. See below.

### Random moments, checked against the raw feed

Eight validation games picked at random (seed 2024), each at a random second from 5:00 on. The AI read them, not a person. For each, a separate script listed the raw feed lines up to that second, without the code that builds game state, apart from its rule for which monsters share a pit. Its lists were compared with our values:

| Our value | Compared with |
|---|---|
| Drakes per side | The drake kill lines and who made them |
| Dragon and Baron: alive, or seconds until spawn | The last countdown set for that pit: its clock plus its seconds, minus the moment |
| Herald: gone, or seconds until spawn | A Herald kill line, or else its countdown |
| Players alive per side | Kill lines with no respawn line after them |
| Towers lost per side | The destroyed-tower lines |

All eight moments agreed on every value. None of them had a reversal line, a missing countdown or a Herald that left unkilled, so those cases are covered by tests and snapshots only. The output is in `artifacts/scoreboard/hand_check.txt`, which is not committed.

### Play found and play kept

2,000 simulated sketches of validation games, each searched without and with a situation: the dragon (status, and the timer give or take 10 s) and the enemy's elemental drakes, read at the hidden play's true start.

Before the situation existed, movement alone scored 80.4% on the same sketches.

| | Top 10 |
|---|---|
| Movement alone | 80.4% |
| Movement and situation | 89.6% |
| Gain | +9.2 points (95% interval +7.8 to +10.6) |

The filter kept the hidden play for 2,000 of 2,000 sketches. **Read that narrowly:** the situation is taken from the hidden play itself, so this shows the filter reads it at the right second. It does not show what happens when a coach misremembers the timer by more than 10 s or the drake count.

### What this does not show

Whether coaches find the situation helpful, or the other results similar. Only people can judge that.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Does "spawned" mean the spawn event or the end of the countdown? | End of the countdown | Countdowns end at the game's published spawn times (dragon 5:00, grubs 6:00, Baron 20:00 or 25:00). Spawn events come 3 to 20 s earlier. Not checked against video. |
| Countdown set before 0:00 | Counts from 0:00 | One series sets them at -198, and normal games at about -5. From 0:00 both give the published times. |
| Drake with no countdown | Upcoming, timer unknown, until its spawn event | Show "unknown" rather than apply a rule of our own. |
| Unkilled Herald | Gone 15 s before Baron's first spawn | It leaves with no event. This is the game's rule, using Baron's time from the feed. |
| Kill and countdown in the same second | The monster is dead once its kill line arrives | The feed sets the countdown one line before the kill. |
| `elemental_drakes: 2` | Exactly two. `[2, 4]` for a range | Two and three drakes are different situations. A range covers "at least". |
| Grubs, and any `taken_by` | `us` means we took at least one, whatever they did | Both sides often take grubs. Asking for both `us` and `them` finds the split. |
| "Neither" took it | Nobody took one during the play | |
| Events at the edges of a play | Taken at the start second: already part of the situation. At the last second: counts | Otherwise one kill would be both "before" and "during". |
| Elder | Shares the dragon pit, not counted as an elemental drake | |
| Status of dragon and Baron | `alive` or `upcoming`. Only Herald can be `gone` | |
| Nothing drawn | One result for each stretch where the situation holds, at its first second, newest games first | Otherwise one long stretch fills the top 10. Hits from one game within 60 s still merge. |
| `clock` and `contains` with a drawing | Unchanged: they apply to the window | No change to existing sketches. |
| `clock` with nothing drawn | Limits the moment returned. A situation that began earlier counts from the first second inside the range | Otherwise a game is missed although the situation holds in the range. `contains` still applies to the window. |
| Preferred counts and timers | One away scores a half, two away a third. A timer scores nothing 60 s outside the range, and nothing for a live monster | Simple enough to explain. A live monster has no spawn timer. Not tuned. |
| Which gold | Gold earned, not `netWorth`. The lead is ours minus theirs | `netWorth` falls when a team uses up items. The snapshots' own gold difference is gold earned. |
| `gold_lead` | Always a range, below zero when behind | A lone number would match almost nothing. |
| Preferred gold lead | Scores nothing 2,000 gold outside the range | A first guess, like the other weights. |
| Inhibitors | `inhibitors_down` counts those down now. One that respawned is standing again | The same as for towers. |
| Situation line | Baron and Herald timers only when up or within 60 s. Towers lost as us-them. Other objectives only once a team has one | Keep it to one line. |
| Which search | The simple search | Version 16's weights are not on the machine this was built on. The filters act on the simple search's cost, so a mix would filter the same way. It would still need to report the simple search's matched start. |

## Try it

```bash
uv run ghostline clean
uv run ghostline windows       # also works out the situation for every second
uv run ghostline search my_sketch.json
uv run ghostline scoreboard    # the three scores above
```

A sketch can leave out `us` and `them` and ask only for a situation:

```json
{"state": {"dragon": {"status": "upcoming", "spawn_in_s": [0, 30]}, "them": {"elemental_drakes": 3}}}
```

Misspelt fields are refused. `state` and `prefer` take `dragon`, `baron`, `herald` (`status`, `spawn_in_s`) and `us`, `them` (`elemental_drakes`, `players_alive`, `towers_down`). `prefer` takes no `status`.

`us` and `them` also take `inhibitors_down`, `barons`, `heralds`, `grubs`, `atakhans`, `elders` and `gold_lead`. This finds us 2,000 to 5,000 gold behind, when they have already taken a Baron:

```json
{"state": {"us": {"gold_lead": [-5000, -2000]}, "them": {"barons": [1, 5]}}}
```

Not possible yet: who has Baron buff right now, and which tower or inhibitor is down.

`outcomes` take `kind` (`dragon`, `baron`, `herald`, `grub`, `atakhan`, `tower`, `inhibitor`, `kill`) and `taken_by`.

## Still needs a person

- **Coaches** to say whether the line helps them judge a result, and whether filtered and preferred results are what they meant.
- **A blind grading for step 3:** does "prefer" put more results that match both movement and situation in the top ten?
- **A check of spawn times against video.**
- **Step 4**, which needs coaches' examples of each behaviour.
- **The mix with encoder v16**, on a machine that has its weights. It should keep the simple search's matched start.

## Data rules

Tests use made-up games. State timelines and any trained weights stay in `artifacts/`.
