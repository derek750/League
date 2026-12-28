# Encoder trials

The first encoder lost to the simple search. We tried five techniques from published work to improve it, in 16 versions.

**Result:** the best version beats the simple search on test games, and mixing the two does better still. One change did most of the work: giving each player their own vector instead of one vector for the whole window.

The switch isn't made yet. This test only measures finding the original moment from a simulated sketch. Whether the other results are *similar plays* is up to the blind grading in `search_report.md`.

## Test games

1,000 simulated sketches, searched against 126,951 windows from 28 March 2026 onward. These games were not used to train or choose between versions. R@10 is the share of sketches whose original moment was in the top 10.

| | R@1 | R@10 | R@50 | R@10 against simple (95% interval) |
|---|---|---|---|---|
| First encoder | 37.3% | 60.3% | 75.0% | -16.4 points (-19.6 to -13.4) |
| Simple search | 58.6% | 76.7% | 84.2% | |
| Version 16 | 67.5% | 85.1% | 92.1% | +8.4 points (+6.2 to +10.6) |
| **Mixed** | **70.1%** | **87.1%** | **93.0%** | **+10.4 points (+8.4 to +12.4)** |

"Mixed" is the simple search's cost plus 0.3 times version 16's.

| R@10 | Simple | Version 16 | Mixed |
|---|---|---|---|
| 2 players drawn | 47% | 63% | 64% |
| 3 players drawn | 80% | 87% | 90% |
| 4 players drawn | 89% | 95% | 97% |
| 5 players drawn | 94% | 97% | 98% |
| Positions known under 40% | 66% | 81% | 83% |
| No roles given | 72% | 82% | 84% |
| Sketch half the real length (500 sketches) | 72% | 82% | 83% |
| Sketch 1.5 times the real length (500 sketches) | 77% | 85% | 86% |

- **Champion leaks:** a classifier reading champions from the vectors scored 0.50 to 0.57, where 0.50 is a coin flip. Jayce is highest at 0.57, the same as for the first encoder. Games with champions who cast many ultimates appear in results as often as chance (0.96 times for version 16, 1.00 for the mix).
- **Speed over all 745,828 windows:** the mix takes 0.43 s on median and 1.02 s at worst. The simple search takes 0.22 s and 0.97 s.
- **Memory:** version 16 stores ten vectors per window from both sides, about 3.8 GB.

## The techniques

| Technique | Idea from | Verdict |
|---|---|---|
| One vector per player, matched player to player | ColBERT | The big win |
| Several start times: try the play at 0, 5, 10, 15 and 20 s into the window | The simple search | Small gain |
| Movement: speed and direction as inputs | MovSemCL | Small gain alone, none on top of several starts |
| Copy the simple search's ranking | TSMini, Margin-MSE | Better R@1, no clear change at R@10 |
| Train on near misses | ANCE | No gain |
| Use more of the known positions | | No gain, either as 10 snapshots or as whole paths |
| Train on sketches of the wrong length | Added during the trials | Fixed a real weakness |

**Why one vector per player helps:** a coach can draw any 2 to 5 of the 10 players. A single vector must sum up all ten without knowing who will be asked about.

**A flaw it also fixed:** without role labels, the first encoder couldn't tell which start point belonged to which end point, so it lost each player's movement.

**Wrong lengths:** the versions we checked (8, 11, 14 and 15) lost most of their lead when the sketch was well short of the real play length. At half the real length, version 14 fell from 86% to 70%, no better than the simple search. Coaches will often guess the length wrong. Version 16 trains on sketches up to twice too long or too short, and holds 81%.

## All versions, on validation games

2,000 sketches. Each version had 3,000 training steps, except version 16 with 9,000.

| Version | R@1 | R@10 | R@10 against simple |
|---|---|---|---|
| Simple search | 62.1% | 80.5% | |
| 1. First encoder | 36.6% | 62.7% | -17.7 |
| 2. Whole paths | 28.6% | 55.6% | -24.8 |
| 3. 2 + several starts | 27.4% | 53.9% | -26.6 |
| 4. 3 + near misses | 23.5% | 49.4% | -31.1 |
| 5. 4 + copying the simple search | 25.9% | 51.1% | -29.3 |
| 6. 5 + one vector per player | 63.0% | 82.2% | +1.8 |
| 7. 6 + movement | 62.0% | 82.2% | +1.8 |
| 8. **1 + one vector per player** | 67.4% | 86.5% | +6.0 |
| 9. 6 without copying | 62.1% | 82.5% | +2.0 |
| 10. 8 + movement | 68.0% | 87.7% | +7.2 |
| 11. 8 + several starts | 69.9% | 88.0% | +7.6 |
| 12. 8 + near misses | 66.8% | 85.9% | +5.4 |
| 13. 8 + copying the simple search | 69.5% | 86.9% | +6.4 |
| 14. 8 + movement + several starts | 71.0% | 87.8% | +7.3 |
| 15. 14 + 10 snapshots | 70.3% | 88.1% | +7.7 |
| 16. **14 + wrong lengths, trained longer** | 72.2% | 88.2% | +7.8 |

## Limits

- **Each version was trained once.** Gaps of a point or two between versions could change with a retrain.
- **Versions 2 to 5 also changed how paths are read**, so they don't show what near misses or copying would do for the first encoder on its own.
- **Near misses halve the number of sketches per batch** to keep the cost equal, which may hide a gain.
- **Version 16 changed two things at once.** The gain on wrong lengths fits the new training, but longer training may have helped too.
- **Simulated sketches are not coaches' sketches.** They are real positions with noise added.

## Run it

```bash
uv run ghostline trial 16_wrong_lengths_long               # train and score on validation games
uv run ghostline progress                                  # watch it
uv run ghostline trial 16_wrong_lengths_long --lengths     # sketches of the wrong length
uv run ghostline trial 16_wrong_lengths_long --all-games   # speed and champion bias
uv run ghostline trial 16_wrong_lengths_long --test        # test games
```

Versions are listed in `config.toml`. Models and results go to `artifacts/trials/`, apart from the first encoder in `artifacts/encoder/`.

## Sources

[ColBERT](https://arxiv.org/abs/2004.12832), [limits of single vectors](https://arxiv.org/abs/2508.21038), [ANCE](https://arxiv.org/abs/2007.00808), [TSMini](https://arxiv.org/abs/2502.00285), [Margin-MSE](https://arxiv.org/abs/2010.02666), [MovSemCL](https://arxiv.org/abs/2511.12061).
