# Searching dragon tactics

Search for a named tactic, its component movements or a sequence of actions and
outcomes. A team can hold the area and make a partial turn in the same phase.
The two searches can return the same moment.

## Run locally

Start from matching clean and windows artifacts. Add `--series 20` to each
data command for the small run. No model or API key is needed for these commands.

```sh
uv run ghostline behaviour
uv run ghostline tactics
uv run ghostline tactics --catalog
uv run ghostline ask --query queries/partial_turn.json
uv run ghostline ask --query queries/closing_and_grouping.json
uv run ghostline ask --query queries/contest_disengage_trade.json
```

`--catalog` prints the names, definitions, dependencies, thresholds and trade
recipes without loading any games. The sentence reader gets the static vocabulary.
The viewer and CLI run the same local search. Restart the viewer server after
rebuilding the index. [Search by sentence](text_search.md) explains the optional
OpenRouter call.

## What the tree can see

Keep the [existing 30 s windows](dragon_behaviour.md), 5 s stride and three
ordered 10 s phases. Overlapping windows can describe the same phase. Index
each active team phase once, using the window ending with that phase. Positions
must belong to one continuous track for movement. The scope is team approaches
with dragon available or due soon. Sparse tracks, small setups and visits ending
just before a take can go unrepresented.

Each condition has three possible values. A confirmed condition has enough
evidence. A contradiction rules out the branch. An unknown means the missing
evidence could change the result. For an AND, one contradiction is enough to
rule it out. For an OR, one confirmed child is enough to confirm the parent.
Search shows counts and any missing conditions alongside each step.

| Evidence | Default interpretation |
|---|---|
| Participation | `setup` requires three living teammates within 3,000 units of dragon at phase start. `pressure` requires two living opponents within 4,000. `contest` requires both. |
| Pit movement | Change in distance to the pit. Positive means approaching. |
| Opponent movement | Project our displacement onto the direction to the closest observed living opponent within 4,500 units at the start. Positive means closing. |
| Cohesion | Change in mean distance to the same tracked teammates. Positive means grouping. This captures spacing, with no specific formation inferred. |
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
- **Back off** requires a contest and a majority withdrawing from opponents.
  The coordinated, regrouping and dispersed retreat branches distinguish
  maintained spacing, grouping and spreading. **Disengage** also accepts a
  break away from the pit with little motion along the enemy direction.
- Cross-map responses use recorded outcomes. The catalogue includes exchanging
  dragon for Baron, Herald or a tower. Movement at Baron and pressure elsewhere
  without a recorded outcome remain outside the tree.

### How a play matches

The [trade query](../queries/contest_disengage_trade.json) checks that the enemy
has exactly three elemental drakes when the play starts. We contest dragon and
then disengage. After the disengage phase ends, both their dragon and our Baron
must occur within 120 seconds, in either order. Each new step has its own
120 s limit. Successive movement phases can overlap by 5 s. Actions in the
same step must share the same phase, including actions by opposing teams.

The search checks both perspectives. A possible result needs a confirmed event
and missing evidence elsewhere. Contradictions exclude the phase. Nearby starts
merge within 60 s with confirmed results preferred. The tree uses no subsequent
outcomes to classify movement. A successful trade is a separate search condition.

## Choosing the component source

`[tactics].component_source = "measured"` keeps the per-player counts directly
inspectable. For learned components, first run the [behaviour trial](dragon_behaviour.md#run-locally),
set the source to `"multitask"` and rebuild with `ghostline tactics`. It uses
the saved combined frozen v16 and geometry predictions when available, otherwise
the geometry trial. Only pit, enemy and cohesion votes change. Subgroups still
require distinct player tracks. The learned votes can use the entire 30 s input.

Local output goes to `artifacts/tactics/sequence.parquet` and `report.json`.
The report records settings, definitions and per-split counts. The older four
labels remain available through `[ask].use_tree = false` or when the tree is
absent. Tree-only requests then give a build instruction. Neither the direct
classifier nor the eight discovery clusters constrain the vocabulary.

## Checks on 29 December 2026

Built 771 team phases for 20 series and 30,235 for training and validation.
Movement searches exclude the 288 newest games out of 1,697. After merging
nearby starts, partial turn returned 923 moments and closing while grouping
returned 924. The worked trade returned **2 confirmed and 3 possible**.
All five had the required starting drakes, sides, event order and timing.
The three possible plays lacked decisive movement evidence.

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
retreats with coaches. No live sentence translation was tested in this run.

## Next: six components that combine freely

Designed on 29 December 2026. The goal is a search such as "we backed off from
dragon, then took Baron **while** two of them were bot". A play shouldn't have
to fit one category, so each part of the sentence becomes a separate component,
and named tactics stay as shortcuts for common combinations.

| Component | What it says | Example |
|---|---|---|
| Game state | Gold, players alive, drakes and towers, at any step | "while 2k ahead" |
| Objective | Which one, and whether it is up or about to spawn | "before dragon spawned" |
| Participation | How many players are where, and which roles | "with only three", "their jungler was top" |
| Movement | Toward or away from the objective and the opponents | "backed off" |
| Cohesion | How close together the team is, and how that changes | "while staying grouped" |
| Fighting | Deaths near the objective, ultimates and numbers advantage | "without losing anyone" |

What each team took or lost stays separate as the outcome. A component is
confirmed, contradicted or unknown. Missing positions are never a guess.

**Then and while.** Steps happen in order. Everything inside one step describes
the same moment. "While they took a tower" must mean during the movement, not
within the 120 seconds allowed between steps.

**Backing off is a choice.** `back_off` should require that nobody on the team
just died there. Leaving after a death becomes its own tactic.

### Order of work

1. Make "while" a real overlap, and allow game state on every step.
2. Add participation, spacing and fighting. Use deaths to separate backing off
   from leaving a lost fight.
3. Measure actions at Baron as well as dragon. Lanes get participation first,
   because a lane has no single point to approach or leave.
4. Use ML where the rules fail on plays a coach has checked: estimating
   components with missing tracks, finding unnamed patterns and ranking similar
   plays. It must not be trained on copies of these rules.

The feed has no ward placements, summoner spells or abilities other than
ultimates, so vision and intent stay out.
