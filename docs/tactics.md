# Searching tactics at dragon and Baron

Search for a named tactic, its components or a sequence of actions and
outcomes, with "then" and "while". A team can hold the area and make a partial turn in the same phase.
The two searches can return the same moment.

## Six components that combine freely

A play doesn't have to fit one category. Each part of a sentence is a separate
component, and named tactics are shortcuts for common combinations.

| Component | What it says | Where it is in a query |
|---|---|---|
| Game state | Gold, players alive, drakes, towers and more | `state`, for the whole play or for one step |
| Objective | Dragon or Baron, up or about to spawn | `at`, with `objective_up` and `before_spawn` |
| Participation | How many players, or which role, are in an area | `present` |
| Movement | Toward or away from the pit and the opponents | Actions such as `closing` and `leaving` |
| Cohesion | How far apart the team is, and how that changes | `grouped`, `scattered`, `grouping`, `spreading` |
| Fighting | Deaths nearby, ultimates and numbers advantage | `lost_player`, `no_losses`, `got_kill`, `used_ultimates`, `numbers_up`, `numbers_down` |

What each team took stays separate as the outcome.

"We backed off from dragon while they took a tower, then took Baron while 2k
ahead with two of them bot" becomes two steps:

| Step | `actions` | `meanwhile` | `taken` | `state` | `present` |
|---|---|---|---|---|---|
| 1 | We `back_off` at dragon | Their tower | | | |
| 2 | | | Our Baron | Our gold lead, 2,000 or more | Them, bot, 2 or more |

- **Then** starts a new step, which must finish within 120 s of the one before.
- **While** stays in the same step. `meanwhile` must happen during the movement,
  give or take 5 s, because movements are only cut every 5 s. `state` and
  `present` are read when the step starts.
- The areas are both pits, the three lanes, each base, and the jungle with the
  river. Every player is in exactly one. A pit counts up to 3,000 units away.
- A player nobody has seen could be anywhere, so "exactly three" is only
  confirmed when everyone else is accounted for.
- Lanes have areas but no actions. A lane has no single point to approach or leave.

## Run locally

Start from matching clean and windows artifacts. Add `--series 20` for the small
run. The full run takes about a minute. No model or API key is needed for these commands.

```sh
uv run ghostline tactics
uv run ghostline tactics --catalog
uv run ghostline ask --query queries/partial_turn.json
uv run ghostline ask --query queries/closing_and_grouping.json
uv run ghostline ask --query queries/contest_disengage_trade.json
uv run ghostline ask --query queries/back_off_while_they_take_dragon.json
uv run ghostline ask --query queries/dragon_with_two_of_them_bot.json
```

`queries/` has more examples.

`--catalog` prints the names, definitions, dependencies, thresholds and trade
recipes without loading any games. The sentence reader gets the static vocabulary.
The viewer and CLI run the same local search. Restart the viewer server after
rebuilding the index. [Search by sentence](text_search.md) explains the optional
OpenRouter call.

## What the tree can see

A visit is three or more of one team near a pit while its objective is up or due
within a minute. Each visit is cut into 10 s phases, one every 5 s, and each is
indexed once. The phase in which someone takes the objective counts. Later ones
don't. Positions must belong to one continuous track for movement. Sparse tracks
and visits by one or two players go unrepresented.

Each condition has three possible values. A confirmed condition has enough
evidence. A contradiction rules out the branch. An unknown means the missing
evidence could change the result. For an AND, one contradiction is enough to
rule it out. For an OR, one confirmed child is enough to confirm the parent.
Search shows counts and any missing conditions alongside each step.

| Evidence | Default interpretation |
|---|---|
| Participation | `setup` requires three living teammates within 3,000 units of the pit at phase start. `pressure` requires two living opponents within 4,000. `contest` requires both. |
| Pit movement | Change in distance to the pit. Positive means approaching. |
| Opponent movement | Project our displacement onto the direction to the closest observed living opponent within 4,500 units at the start. Positive means closing. |
| Cohesion | Change in mean distance to the same tracked teammates. Positive means grouping. This captures spacing, with no specific formation inferred. |
| Spacing | `grouped` means a mean distance to teammates of up to 1,500 units at both ends, `scattered` more than 3,000. |
| Deaths | Within 4,500 units of the pit, during the phase or in the 10 s before it. Every recorded kill has a position. |
| Ultimates | Used within 4,500 units of the pit during the phase. |
| Presence | `hold` requires setup and a majority near at both ends. `anchored` also requires little change in pit distance and little motion along the enemy direction or little total displacement. |

For the three movement axes, changes up to 500 units in either direction count
as steady. Measured team votes require at least three usable measurements and
a strict majority even allowing for missing participants. A player seen beyond
4,500 units at both ends is excluded. Players can disagree enough that no
direction has a majority.

### How a tactic matches

- A **partial turn** requires a contest, at least one player closing by more
  than 500 units and at least two other players anchoring. Everyone can stay
  inside the pit area. A **full turn** requires every participant to close.
  **Turn** accepts either child or a majority closing during a contest.
- **Engage** uses turn as a movement proxy. The tracks alone cannot establish
  damage, objective attacks, vision, intent or control of an area.
- **Split** requires setup, two anchors and two separate players moving outward
  from near the pit. **Maintain control** accepts a hold or partial turn.
- **Fall back** requires a contest and a majority withdrawing from opponents, for
  any reason. A team that on average gets more than 500 units closer to the pit
  isn't falling back: its nearest opponent was behind it. The coordinated, regrouping and dispersed retreat branches
  distinguish maintained spacing, grouping and spreading.
- **Back off** is falling back by choice: no teammate had just died there, and the
  team hadn't just taken the objective. **Forced retreat** is falling back right
  after a teammate's death. A death counts from 10 s before the phase to 5 s into
  it. Later than that, the team was already leaving, so add `no_losses` to a
  back-off to ask for one where nobody died at all. Of 2,216 confirmed
  fall-backs, 1,493 were back-offs and 444 were forced.
- **Disengage** accepts any fall-back, or a break away from the pit with little
  motion along the enemy direction.
- **Fight** requires a contest and a death nearby on either team.
- Cross-map responses use recorded outcomes. The catalogue includes exchanging
  dragon for Baron, Herald or a tower, and Baron for dragon, a tower or an inhibitor.
  Pressure elsewhere without a recorded outcome remains outside the tree.

### How a play matches

The [trade query](../queries/contest_disengage_trade.json) checks that the enemy
has exactly three elemental drakes when the play starts. We contest dragon and
then disengage. After the disengage phase ends, both their dragon and our Baron
must occur within 120 seconds, in either order. Each new step has its own
120 s limit. Successive movement phases can overlap by 5 s. Actions in the
same step must share the same phase, including actions by opposing teams.

The search checks both perspectives. A possible result needs a confirmed event
and missing evidence elsewhere. Contradictions exclude the phase. Nearby starts
merge within 60 s with confirmed results preferred. The tree uses no later
outcomes to classify movement. The search does look forward, as described below. The one thing it reads about the take is whether
the team itself took the objective during the phase, which rules out backing off. A successful trade is a separate search condition.

### Following a fight forward

One 10 s clip can't show whether a team really left. So the search joins a team's
clips at one pit into a fight, as long as they are at most 30 s apart, and follows
any kind of retreat to the end of it. Each result then says one of three things:

- they didn't go back in
- they went back in later: turned on the opponents, held the pit or took the objective
- there are too few positions to tell

If a team steps back, goes in again and then leaves for good, the search returns
the last one. Nothing is thrown out for going back in, because teams often step back
and forth while they set up. If the query says what the team does there next, such as "we backed off, then
turned on them", the result leaves this out.

Of 1,493 confirmed back-offs, 535 stayed away, 532 came back and 426 can't be
told. The blind AI labels [below](#blind-ai-labels-at-both-pits) support the split: readers called it a back-off
in 16 of 21 that stayed away, 5 of 13 that came back and 11 of 18 that can't be told.
They saw only the clip, not what followed.

## Choosing the component source

`[tactics].component_source = "measured"` keeps the per-player counts directly
inspectable. Learned components exist for dragon only. First run the [behaviour trial](dragon_behaviour.md#run-locally),
set the source to `"multitask"` and rebuild with `ghostline tactics`. It uses
the saved combined frozen v16 and geometry predictions when available, otherwise
the geometry trial. Phases it hasn't read are unknown. Only pit, enemy and cohesion votes change. Subgroups still
require distinct player tracks. The learned votes can use the entire 30 s input.

Local output goes to `artifacts/tactics/`: `sequence.parquet`, `report.json` and
`areas.npy`, the area each player is in every second.
The report records settings, definitions and per-split counts. The older four
labels remain available through `[ask].use_tree = false` or when the tree is
absent. Tree-only requests then give a build instruction. Neither the direct
classifier nor the eight discovery clusters constrain the vocabulary.

## Checks on 29 December 2026

Built 36,403 team phases at dragon and 23,535 at Baron for training and validation.
Movement searches exclude the 288 newest games out of 1,697. After merging
nearby starts, partial turn returned 1,150 moments and closing while grouping
returned 1,061. The worked trade returned **1 confirmed and 4 possible**.
All five had the required starting drakes, sides, event order and timing.
The four possible plays lacked decisive movement evidence. One of them was
confirmed until moving onto the pit stopped counting as disengaging. It is a close
call: that team got 560 units closer on average, mostly through one player.

The first version had 30,235 dragon phases. All of them are still there, and every
fact is unchanged on them except falling back, backing off, disengaging and the
three kinds of retreat, which changed on purpose. The rest are mostly the phases in
which the objective falls. A search takes 1 to 3 seconds after loading.

The review below is of that first version, where back off was what is now fall
back. The later review [below](#blind-ai-labels-at-both-pits) covers both pits.

Three AI reviewers independently judged anonymised positions at 2 s intervals,
without the predictions, for one contested phase in each of 32 validation
games excluded from earlier reviews. Each phase had at least three enemy
direction measurements. Sampling deliberately included eight predicted partial
turns and eight predicted back-offs, plus 16 random remaining examples.
Each fraction counts agreement only where the majority and classifier both
gave a definite answer.

| Question | Reviewer majorities out of 32 | Measured | v16 + geometry multi-task |
|---|---:|---:|---:|
| Pit direction | 29 | 14/19 | 17/29 |
| Opponent direction | 23 | 12/16 | 13/23 |
| Cohesion | 28 | 15/24 | 17/28 |
| Partial turn | 31 | 26/29 | 26/29 |
| Back off | 27 | 23/27 | 22/27 |

The measured tree agreed on eight of nine reviewer-positive partial turns
and eight of eleven reviewer-positive back-offs among comparable decisions.
The learned model answered more component questions. Partial turns use the
same measured subgroup evidence under both settings. The sample is small
and selected, and AI reviewers cannot establish coach accuracy.

An older review helped refine the distinction between holding the area and
anchoring. The revised tree covered 22 of 22 previously labelled holds, 12
of 16 turns, two of six back-offs and none of five splits. Those labels forced
a single choice. Use these misses to prioritise a fresh review of splits and
retreats with coaches.

### Blind AI labels at both pits

Three AI readers labelled moments from validation games without seeing our
labels. There were three rounds with new games and new readers each time. Most
moments were picked because a rule had flagged them, and 42 were random contests.

| Round | Moments | Label shared by 2 of 3 | By all 3 |
|---|---:|---:|---:|
| 1. Find mistakes | 48 | 46 | 32 |
| 2. Test the fixes | 45 | 45 | 30 |
| 3. Test one more rule | 36 | 34 | 30 |

Round 1 found two mistakes in falling back, both now fixed:

- **Running onto the pit counted as a retreat** when the nearest opponent was behind the team.
- **A death at the end of the 10 s made the retreat forced,** though the team was already leaving.

Round 2 compared the rules before and after on the same unseen moments:

| Rule | Agreed before | Agreed after |
|---|---:|---:|
| Fall back | 26 of 44 | 32 of 44 |
| Back off | 26 of 45 | 34 of 44 |
| Forced retreat | 41 of 44 | 44 of 45 |

Eight of the 45 were picked because the fix had changed them, so the gain over all
moments is smaller than this.

**Back off is still too loose.** The readers agreed with 9 of the 18 back-offs
sampled in round 2 and, on new games, 11 of the 17 in round 3. They mostly saw the
others as holding, setting up or splitting. So expect about half to two thirds
of confirmed back-offs to look like one. The random moments had too few back-offs
to say how many the rule misses.

A further rule, that the team as a whole must move away from the middle of the
opponents, looked better on the 93 moments it was tuned on. On round 3 it agreed
no more often (27 of 33 either way) and lost as many real back-offs as false
ones, so it was left out.

These are AI opinions from positions alone, and the readers were sure of only 166
of their 387 labels. They are good enough to find mistakes in the rules. They are too
few and too uncertain to train a model on, and they don't replace a coach.

The feed also sends every player's health when a dragon or Baron falls. The
readers were given it where it was close enough (22 of 81 moments in rounds 2 and 3).
In round 2 they said it helped little, mostly because it came after the moment.
Building the game state still never reads it.

### Against public match records

The [gol.gg](https://gol.gg/game/stats/75058/page-timeline/) timelines of the four
games of the LCS Lock-In final, LYON v Cloud9 on 1 March 2026, give an outside
check on the recorded facts:

| Fact | Matched within a second |
|---|---:|
| Dragon and Baron takes, with the team | 24 of 25 |
| Kills around objectives, with the player who died | 44 of 45 |

Both misses are 31 s apart in game 3. The feed never sent that kill or that
dragon, and its own final score leaves them out, so no check inside the data can
see it. A count such as "their third drake" can therefore be one short.

One search result could be followed all the way through: "they were forced off
dragon after losing someone and we took it" returned game 1 at 20:00. gol.gg
shows four Cloud9 deaths from 20:06 and LYON taking the dragon at 20:55. Public
records have no positions, so they can't confirm backing off, spacing or who was where.

Written reports don't fill that gap. Out of 13 games searched for in several languages,
one had a readable report of a move around an objective that could be matched to a
game time ([team-aaa](https://www.team-aaa.com/fr/actualite/lec-versus-2026-une-karmine-corp-chirurgicale-atomise-fnatic-et-garde-son-trone_135404),
Fnatic v Karmine Corp). Several sites refused automated reading, and video captions couldn't be read.

## Check back-offs by eye

```bash
uv run ghostline tactic-review                                   # makes the page
uv run ghostline tactic-review --answers back_off_answers.json   # scores what you downloaded
```

Open `artifacts/tactic_review/index.html`. It replays 40 validation moments from 40
games and asks "did we back off?". 30 are random moments our rule calls a back-off.
10 are random contests it doesn't. The page doesn't say which is which.

Beside the replay are the clock, gold lead, players alive, kills, towers, drakes,
Barons and champions. They are from the start of the 10 seconds to judge, so they
can't hint at how those end. Deaths, ultimates and takes are listed with their
times. Team and player names are left out, so a favourite team can't sway the answer.

Answer yes, no, still going or unsure. "Still going" is for a fight or standoff that
isn't settled when the 10 seconds end. Fights often last longer than that, so it is a
finding about the rule's short view and not a yes or a no. "Unsure" is for not being
able to see what happened. The score counts both apart.

The score gives the share of our back-offs you agreed with among the yes and no
answers, and the range it is likely in. With 30 answers that range is wide: 20 yes out of 30 means somewhere from
49% to 81%. The 10 others can show that the rule misses back-offs, not how many.

**First answers, 29 December 2026.** The project's owner judged all 40:

| | Yes | No | Still going |
|---|---:|---:|---:|
| 30 back-offs by our rule | 13 | 1 | 16 |
| 10 other contests | 2 | 3 | 5 |

More than half were still going. A yes or no about 10 seconds is often the wrong
question: many of these moments are teams setting up or stepping back and forth, and
not a decision to leave. Of the 7 back-offs after which the team stayed away, 5 were a yes.
Of the 8 after which it came back, 1 was. The other 15 can't be followed for lack of
positions.

Keep the page and the answers on this computer. They hold match data. If the rules
change, the command stops instead of replacing a review you have started.

## What comes next

- Someone who knows the game should check back-offs first: they are the least reliable
  name here. Then forced retreats and spacing at both pits.
- Use those answers to put the clearest back-offs first, instead of a stricter rule.
- Use ML where the rules fail on plays a coach has checked: estimating components
  with missing tracks, finding unnamed patterns and ranking similar plays. It must
  not be trained on copies of these rules. About half of dragon phases have too few
  tracks to tell whether the team fell back.
- The feed has no ward placements, summoner spells or abilities other than
  ultimates, so vision and intent stay out.
