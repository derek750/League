# Search report

Two ways to find moments that look like a sketch, compared on games neither had seen.

**Update, 27 December 2026:** a later encoder, mixed with the simple search, now beats the simple search at finding the original moment. See `encoder_trials.md`. The blind grading below decides whether we switch.

The rest of this report, apart from the grading section, is about the **first** encoder, which lost to the simple search.

## The two searches

- **Simple search:** scores every second of every game by how close each drawn player was to where the sketch puts them. Players nobody saw cost a fixed amount. Nothing is learned.
- **Encoder:** a transformer with 552,704 parameters that turns a sketch or a window into 128 numbers, so that similar ones land close together. It was trained for 12 minutes on 2025 games with simulated sketches.

Both search the same 745,828 windows. Each window is 30 seconds long, starts every 5 seconds or ends on a kill, tower or epic monster, and is stored from both teams' sides.

## Test 1: finding the original moment

1,000 simulated sketches of test games (28 March 2026 onward, LEC and LCS only), searched against 126,951 windows from both sides. Each sketch keeps 2 to 5 players with only a start and an end point, noise in position and timing, and no roles half the time.

R@10 is the share of sketches whose original moment was in the top 10.

| | Simple R@1 | Encoder R@1 | Simple R@10 | Encoder R@10 | Simple R@50 | Encoder R@50 |
|---|---|---|---|---|---|---|
| **All** | **59%** | 37% | **77%** | 60% | **84%** | 75% |
| Positions known under 40% | 46% | 36% | 66% | 59% | 77% | 74% |
| Known 40-70% | 59% | 36% | 76% | 58% | 83% | 73% |
| Known 70% or more | 65% | 40% | 83% | 64% | 89% | 78% |
| 2 players drawn | 17% | 7% | 47% | 23% | 61% | 43% |
| 3 players drawn | 55% | 27% | 80% | 54% | 87% | 74% |
| 4 players drawn | 77% | 50% | 89% | 76% | 95% | 89% |
| 5 players drawn | 90% | 67% | 94% | 90% | 96% | 96% |
| Roles given | 65% | 40% | 82% | 63% | 86% | 78% |
| No roles | 52% | 34% | 72% | 58% | 82% | 72% |

At R@10 the encoder is 16 points behind (95% interval: 13 to 20), so this isn't chance.

**For coaches:** drawing a third player helps most. It lifts the simple search from 47% to 80% at R@10.

## Test 2: similar plays, graded by a person

This is the test that matters most, and it is not done yet. It compares the simple search with the mix of simple search and version 16, using 20 realistic sketches and the top 10 from each. The results are shuffled together with no sign of which search found them. There are 283 moments to grade, because 117 were found by both.

1. Open `artifacts/grading/`. Each sketch has one picture, with the sketch first and its numbered results after it. Larger versions are in the folder of the same name.
2. In `grades.csv`, put `1` under `similar` if a coach would call it the same kind of play, or `0` if not.
3. Don't open `answer_key.json`. It says which search found what.
4. Run `uv run ghostline grade`. It prints P@10 for both and recommends one.

Blue is always "us", starting bottom-left. A hollow dot is the start and a letter is the end. Dotted lines are gaps where nobody was seen. Faded players aren't in the sketch.

## Do the vectors give away champions?

They shouldn't, or later draft analysis would be circular.

- **Reading champions from the vectors:** a classifier scored 0.48 to 0.57 for the six champions with the most ultimate casts, where 0.50 is a coin flip. Ordinary champions scored 0.50 to 0.53. Jayce is the highest at 0.57, so check Jayce before trusting draft results from the encoder.
- **Favouring their games:** games with those champions appear in results as often as chance for the simple search (1.00 times) and nearly so for the encoder (1.04 times).

## Known limits

- **Extra players aren't penalised.** A three-man dive can return a bigger fight that contains one.
- **The two sides aren't perfectly symmetric.** The pit walls differ, so a sketch drawn right at a pit can favour one side.
- **Plays longer than 30 seconds** are matched whole by the simple search, but results are still shown as 30-second windows.
- **The simple search's settings weren't tuned further.** On validation games, other settings changed R@10 by about one point, which is within noise.
