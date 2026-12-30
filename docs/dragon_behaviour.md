# Dragon behaviour experiments

The coach's question is how a team moved at dragon. A team can hold, turn and
then retreat in one play. We keep the three phases in order and record each
team separately. A kill or a dragon take is an outcome and never defines a turn.
These experiments leave drawing search and its rankings unchanged.
The [tactic tree](tactics.md) uses these per-player measurements and optionally
the multi-task predictions for sentence and offline JSON search.

## Run locally

Start from matching clean and windows artifacts. Use the same `--series 20` on
each command for the small run. Omit it for all training and validation games.

```sh
uv run ghostline behaviour --series 20
uv run ghostline behaviour-trial --series 20
uv run ghostline behaviour-review --series 20
```

The trial reads the chosen version's `model.pt` from the corresponding trials
folder. Use `--checkpoint PATH` for another local v16 checkpoint. To generate
the small checkpoint from scratch, run `uv run ghostline trial 16_wrong_lengths_long --series 20`
before the behaviour trial. Use `--geometry-only` on the trial and review
commands to work without weights.

For the full comparison with the small encoder, run

```sh
uv run ghostline behaviour
uv run ghostline behaviour-trial --checkpoint artifacts/trials_20/16_wrong_lengths_long/model.pt
uv run ghostline behaviour-review
```

## What the model sees

1. Select regular 30 s rows in `windows.parquet` at the usual 5 s stride. Keep
   the original window ID and side. Exclude extra event-aligned rows to avoid
   sampling fights and takes more often. Keep windows with at least one phase
   starting during an approach found by `approaches.find`, with dragon alive
   or due within 60 s at the window end. This excludes visits too close to a take
   to observe a full phase. One- and two-player setups remain outside this study.
2. Measure 0–10, 10–20 and 20–30 s within the same input. A participant has
   a living position within 4,500 units of the pit at either endpoint.
   Displacement requires living endpoints from the same track segment. Missing
   values have masks. The per-player measurements keep role order. Enemy movement
   is our own displacement projected towards the closest visible living opponent
   within 4,500 units at the start. It measures direction and cannot prove intent.
   Cohesion uses change in mean distance to the same tracked teammates.
3. Keep a phase for supervision when it starts during an approach and at least
   three participants can be tracked. Other phases can supply context. The
   geometry input includes player measurements, coverage and team alive counts.
   The frozen v16 input uses the same window from our side with ten player vectors.
   A player without sampled observations is masked and has a zero vector.
4. Fit feature scaling and eight clusters on training windows for each input.
   Keep assignments, representatives and phase means to check whether clusters
   separate movement or observation density. Fit a direct tactic head, three
   component heads together, and a joint model with all four tasks. Each model
   has one shared hidden layer and separate logits for each phase. Omit unknown
   labels from each loss independently. No player identity or outcome fields
   enter the classifier. All three phases can use the whole 30 s of movement,
   so these are retrospective descriptions.

## What the automatic labels mean

A component requires three valid measurements and a strict majority of involved
players in one direction. The neutral band includes changes up to 500 units in
either direction. Positive pit, enemy and cohesion mean approaching, closing and
grouping. Negative means leaving, withdrawing and spreading.

Tactic votes require three tracked players starting within 3,000 units. Staying
means ending within 3,000. Leaving means ending beyond 3,500 and moving outward
by more than 500. Two staying and two leaving count as split first. Otherwise
a majority staying means hold. A majority leaving with projection over 500
towards the enemy means turn. A majority leaving with projection below −500
means back off. Anything else is unknown. These cutoffs are provisional.
The original 300 AI labels are never used to train or evaluate these models.

## Reading the outputs

Keep the files local under `artifacts/behaviour/` or `artifacts/behaviour_20/`.
The trial writes to `comparison/` or `geometry/`. Repeating a run replaces that
run's outputs. The original approach labels live elsewhere.

- `measurement.json` counts windows and label changes after dropping 30% of
  observed seconds and rebuilding interpolation within the original segments.
  The original windows stay fixed. This measures conditional robustness only.
- `report.json` records the checkpoint hash, class order, training and validation
  counts, clusters and agreement with automatic labels. Scores pool labelled
  phases. Coverage in each score is the fraction of slots with labels among
  selected validation windows. Macro F1 averages classes present in the reference.
- `assignments.parquet` aligns model rows with `predictions.npz`. Rows with no
  eligible phase are left out. A class index of −1 means insufficient evidence.
- `sequence.parquet` keeps one row per active phase start, including gaps.
  It uses the last phase of the window ending at that time, so each movement
  gets one prediction even when it appears in three windows. The `last_phase`
  scores use this convention. Adjacent phases still overlap by 5 s.
- Open `review/index.html` locally to inspect movements. The page withholds
  predictions, team identities, selection group and explicit outcomes. It
  shows only phases eligible for scoring and saves progress in the browser.
  After downloading answers, keep them local and run
  `uv run ghostline behaviour-review --answers PATH` with the same series and
  geometry options. Keep answers and their review key together.

The review takes at most one window per validation game. The first half comes
from a random ordering of eligible windows. The second targets minority rule
labels and different geometry clusters. Scores for these groups stay separate.
`unclear` and `other` are counted separately from the four model classes.
Coverage shows which in-scope human labels received a prediction. Compare the
rules and models on the same subset with `on_rule_cases`. This small audit
cannot estimate performance across all games.

## Run on 28 December 2026

The v16 weights used for earlier search experiments were unavailable locally.
We trained the same architecture for 400 steps on the 20-series sample. The
search validation check selected step 400. We froze that checkpoint for the
full behaviour comparison. Game splits matched across both runs. The encoder
has seen much less training than the 9,000-step version described in the
search report.

Across 1,409 train and validation games, 9,592 of 10,998 approaches had
eligible windows. There were 49,079 team windows, of which 22,282 training
and 2,945 validation windows had at least one usable phase.

Counting each phase start once, 13,029 of 30,235 active phases had enough
tracked players. Of these, 8,833 received a rule label. Hiding 30% of observed
seconds removed 3,962 labels and changed two.

| Rule | Distinct phase starts | Validation | Lost when hidden | Switched when hidden |
|---|---:|---:|---:|---:|
| Hold | 8,492 | 1,012 | 3,809 | 0 |
| Turn | 157 | 16 | 76 | 0 |
| Back off | 54 | 4 | 13 | 0 |
| Split | 130 | 14 | 64 | 2 |

One back-off changes validation recall by 25 percentage points. The blind
review covers 62 usable phases from 48 games. Human agreement is still unknown.

### Agreement with provisional rules

These are validation macro F1 scores. Direct predicts tactics alone. Joint also
predicts the three movement components. The majority baseline always predicted
hold and scored 0.246 on distinct phases.

| Input | Direct, distinct phases | Joint, distinct phases | Direct, all slots | Joint, all slots |
|---|---:|---:|---:|---:|
| Geometry | 0.534 | 0.622 | 0.528 | 0.603 |
| Frozen v16 | 0.447 | 0.409 | 0.470 | 0.462 |
| Both | 0.520 | 0.655 | 0.508 | 0.619 |

The combined joint model matched 1,002 holds, 15 turns, 2 back-offs and 4 splits
on distinct phases. The geometry-only joint model had the highest individual
component scores (pit 0.857, enemy 0.883, cohesion 0.938). With component-only
training on geometry these were 0.859, 0.882 and 0.934. Geometry is also the
source of the rule labels, so high agreement is expected.

The clusters partly separate observation patterns. Across the eight geometry
clusters the mean share of known living endpoints ranged from 48% to 96%.
Do not treat cluster IDs as tactic names. Keep search unchanged until a person
checks the actions, especially split and back off, on the blind review.

## Blind AI evaluation, 29 December 2026

Three fresh AI readers independently labelled the same anonymous validation
pack. They saw pit-relative movement charts or coordinates with interpolation
marked. They did not see predictions, events, identities or sampling groups.
They used the review page's six choices. The local AI answers and scores live
under `comparison/review/ai_20261229/`, separate from human grading.

The readers were unanimous on 41 phases, split two to one on 17 and gave three
different answers on four. Pairwise agreement ranged from 66% to 89% (Cohen's
kappa 0.54–0.85). Four disputed phases and nine majority votes for other were
excluded from the four-class scores. The readers can share errors. This is an
AI consistency check and still needs independent coach review.

| Model | Random matches | Random macro F1 | Targeted matches | Targeted macro F1 |
|---|---:|---:|---:|---:|
| Always hold | 13/20 | 0.197 | 9/29 | 0.118 |
| Geometry direct | 13/20 | 0.203 | 15/29 | 0.317 |
| Geometry joint | 13/20 | 0.203 | 16/29 | 0.417 |
| Encoder direct | 12/20 | 0.194 | 14/29 | 0.356 |
| Encoder joint | 13/20 | 0.210 | 14/29 | 0.358 |
| Combined direct | 13/20 | 0.203 | 18/29 | 0.506 |
| Combined joint | 13/20 | 0.203 | 15/29 | 0.437 |

The combined joint model matched all 13 random holds and missed four turns,
two back-offs and one split. It also missed all three unanimous random non-holds.
The rules voted hold on all 18 random cases they covered, including five of
the seven non-holds. The rules abstained on the other two.

The targeted sample deliberately includes rare rule votes. On the 28 targeted
cases where the rules voted, rules matched 21, combined direct 18 and combined
joint 15. Selection favours cases the rules can recognise. These counts cannot
establish a winner across all games. Check the definition of hold and the
out-of-scope movements before relying on a model trained to copy those votes.

## Alternative strategy classifier, 29 December

Run `uv run ghostline behaviour` to regenerate movement measurements and
`uv run ghostline strategy` to classify them. Both accept `--series 20`.
The original four-label experiments still work independently. This alternative
reads the window index and movement measurements only. It needs no v16 weights,
automatic tactic votes, AI answers or outcome labels.

The existing approach detector still defines the study population. Each
30 s search window has three ordered phase slots. For each active slot take the
team mean of five measurements in map units, requiring three valid participants
for each. These are movement towards the pit, own movement towards each player's
closest nearby opponent at the start, change in teammate separation, net
displacement magnitude and distance of each movement vector from the team mean.
Moving around the pit can now change the classification even if nobody crosses
the old 3,500-unit departure threshold.

Fit k-means on the last slot of training windows to count each phase once.
The number of patterns is configurable. We tried six, eight and ten on training
movements and chose eight for the distinction between moving out towards
opponents and moving out away from them. Eight seeded starts compete on training
distance. Each phase takes the nearest centre. Descriptive names use the two
largest directional changes at each centre, with a local movement name for
the lowest displacement pattern when directional changes are also small.
Names describe typical movements. An individual member may differ or contain
players moving in opposing directions. A label implies no claim about intent.

`artifacts/strategy/windows.parquet` has the three names and IDs for each
window and team. `sequence.parquet` keeps each active phase once, with measured
values and unknowns (null name, ID −1). `report.json` pairs the fitted centres
with validation means, counts and stability checks. IDs belong to a particular
fit and can change with the data. No tactic filter is enabled.

| Pattern in the full run | Training phases | Validation phases |
|---|---:|---:|
| Pull away from opponents and the pit | 919 | 113 |
| Group up toward the pit | 1,358 | 168 |
| Spread out away from the pit | 608 | 78 |
| Reposition locally | 2,709 | 425 |
| Spread out while closing on opponents | 1,567 | 199 |
| Converge while closing on opponents | 975 | 116 |
| Advance on opponents together | 1,852 | 250 |
| Close on opponents away from the pit | 988 | 98 |

Of 3,776 validation phase starts, 1,447 had enough evidence. Hiding 30% of
observed seconds left 742 unchanged, removed 677 and switched 28. Two fits on
disjoint halves of training games had an adjusted Rand index of 0.675 on the
same validation phases. This measures consistency of group membership.

Six of the seven missed random actions in the original review received a
pattern other than local repositioning. The categories differ, so a direct
accuracy comparison would be misleading.

### Fresh blind AI check

Shuffled classified validation phases, excluded the previous 48 games and kept
the first phase for each of 48 distinct games. Three AI readers saw
anonymous pit-relative positions every two seconds and descriptions of the
eight patterns. They could also choose none or insufficient evidence. They
did not see the predictions. Of 48 decisions, 34 were unanimous, 13 had a
two-reader majority and one had no majority. Three majorities chose none.

The classifier matched 22 of 44 majorities within the eight patterns. All
eight majority local repositioning cases matched. None of the seven phases
classified as pulling away from both pit and opponents got that majority label.
Check the initial nearest-opponent reference and the distinction between
grouping and advancing before treating these names as reliable coach labels.
Review files are local in `artifacts/strategy/review/`.
