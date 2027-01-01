# How the story search works

A coach types a play in their own words and gets moments from pro games to watch. This page explains how that is done
and how we got there. Every setting, test and score is in [text_search.md](text_search.md).

**It performs very well.** The person who marked its results uses it on all 1,697 games and says it works insanely well.
In two rounds of blind marking it scored 73% and 74%. It is the default search.

## The idea

**The language model imagines the play. Ordinary code finds it.**

Our first search needed a name for every play, such as `back_off`. Real plays don't fit into names, so for "back off from
dragon and traded for baron" it found no certain matches, and 46 it couldn't be sure of. A finer set of names found 9 and 36.

The story search names nothing. The model turns the sentence into two kinds of things:

| Kind | Example | What it does |
|---|---|---|
| **Facts** the game records | They took dragon, we took Baron, they had more gold | A play with a wrong fact is removed |
| **Everything else** | Where players stood, how much damage was taken, how many were alive | Only moves a play up or down the list |

That split is what makes it work. Facts are reliable, so they can be strict. Positions are known only about half the
time and words are vague, so those never remove a play.

## From sentence to clips

```
sentence ──language model, through OpenRouter──> story ──search on this computer──> clips, best first
```

Take "enemy team was up gold and contested dragon, we backed off and traded baron".

### 1. The model writes a story

It gets the sentence and [fixed instructions](../src/ghostline/story_ask.py), and nothing else. No match data is sent.
It must answer in a [strict form](../src/ghostline/story.py), so the answer can always be searched or is refused.

| Step | Drawn | Must be true | Only ranks |
|---|---|---|---|
| 1. Both teams are close to dragon | 3 versions, 15 s | They are ahead in gold | |
| 2. We move away from dragon | 3 versions, 20 s | | |
| 3. They take dragon and we take Baron | | Both, in either order | Little fighting at either pit |

- **Vague words are drawn.** "Contested" and "backed off" become player positions on the map, like a coach's sketch.
  Several versions are drawn, and the best match counts.
- **Coach words are explained once, in the instructions.** A trade means each side takes one thing and nobody fights
  over either. The search itself has never heard of a trade.
- **Anything it can't search is listed** as "Not searched", so nothing is dropped silently.

### 2. The facts narrow it down

Games without the needed takes are skipped. In the rest, the code marks every second where each step could start with
its facts right. Both teams are tried as "us". For this example, 147 plays are left in the training and validation games.

### 3. Each step is scored

| What | How it is scored |
|---|---|
| A drawing | How far each player was from where they were drawn. It is compared with 20,000 random moments, and a full score means at most 1 in 1,000 is closer |
| Fighting | Estimated damage the teams took from each other near that place |
| Number of players | How close the count of living players is to the number asked for |
| A kill's place | How near it was to where the coach put it |

Nothing here is yes or no. Three players in a "four-man dive" still count, but for less.

### 4. The game is followed forward

A play isn't one clip. The walk away from dragon and the Baron take can be two minutes apart. So the code goes from the
last step back to the first. At every second it works out the best way the rest of the story could still happen, with up
to 120 s between steps. The best start then leads to the best whole play, in order, inside one game.

### 5. The list is made

Every thing asked for counts the same, and the **fit** is the average of them. Overlapping plays in one game become one
result. Each result lists what happened and when, with the real numbers, so a coach can see why it is there.

## Where the numbers come from

- **Who is alive** comes from kill and respawn events. Positions aren't enough: 29% of the time someone was dead, the
  feed showed nobody.
- **Damage** isn't in the feed second by second, only as totals about every 4 minutes. A small model fills in every 5 s,
  and learns from its guesses having to add up to those totals. It was checked against players' health, which it never saw.
- **Drawings** are compared by plain distance. We also tried our trained encoder. It scored about the same, so the
  simpler way is used.

## How we got there

Most of the big steps came from a person watching clips and saying what was wrong.

| What the person said | What changed |
|---|---|
| Stop sorting plays into categories. Search in plain language and follow plays forward | Tactic names were dropped. Facts and drawings in order replaced them |
| A trade means nobody fought | The instructions explain the word |
| No rules for what a fight is. Use damage and abilities | The yes-or-no rule for fights became an amount of damage |
| Dead players matter, and "four of us" was often three | Living players are counted, in a place, in a group or in all |
| "It's not always mid where they group" | "They group mid" now means mid only |
| Most "catches" were won teamfights | Deaths between two steps now count |

Three habits kept us honest:

- **Blind marking.** Results from each way of ranking were mixed with random ones on one page, without saying which was
  which. 166 clips were marked this way.
- **Rules before results.** What would win, and by how much, was written down before anyone marked a clip.
- **Tests on made-up games.** They cover order, time limits, swapped sides, deaths and missing positions.

| Score by marks | Round 1, 118 clips | Round 2, 48 clips |
|---|---|---|
| Distances (used) | 73% | 74% |
| Encoder | 75% | 74% |
| Drawings compared at random, the rest the same | 61% | 60% |

Without real drawings the score is still about 60%, so the facts and the amounts do much of the work. Drawings add 12 to 14 points.

## How well it works

- **In use:** it performs very well on real games with typed sentences. That is the verdict of the person who marked the
  clips, on 30 December 2026 and again on 1 January 2027.
- **In blind marking:** 73% and 74%, against 61% and 60% with the drawings compared at random. In the second round "they
  group mid" scored 100%, against 38%.
- **Reading sentences:** it covered every part of all 14 typed sentences we tried. The old search skipped parts of most.

A blind page that compares it with the old search is built but not marked, so there is no number for the difference.

**Where it can still improve**

- **Weakest sentence:** "we pull them bot, then take Baron". Useful clips for it rank no better than chance.
- **The same sentence can be read a little differently each time.** Check "Understood as" first when results look wrong.

## Use it

Do this once, after `clean` and `windows`: `uv run ghostline damage`, about 6 minutes. Without it, sentences about
fighting give an error. An OpenRouter key goes in `.env`.

```bash
uv run ghostline serve                                     # the viewer. Open http://127.0.0.1:8000
uv run ghostline ask "four of us dive bot"                 # the same search in the terminal
uv run ghostline ask "four of us dive bot" --search labels # the old search, to compare
uv run ghostline find stories/07_bot_dive_four.json        # a story written by hand. No key needed
```

A search takes about 10 to 20 s over all 1,697 games, plus the time to read the sentence, and cost 3 to 5 cents when
measured. The very first start of the viewer took 15 minutes, because it prepares the encoder for searching by drawing.
Later starts take seconds.

## Where the code is

| File | Part |
|---|---|
| `src/ghostline/story_ask.py` | The instructions, and reading a sentence |
| `src/ghostline/story.py` | The form of a story |
| `src/ghostline/story_search.py` | Facts, scores, and following the game forward |
| `src/ghostline/story_rank.py` | Comparing a drawing with every moment |
| `src/ghostline/damage.py` | Estimating damage |
| `src/ghostline/story_review.py` | The blind marking page and its score |
| `config.toml`, `[story]` | Every number above that can be tuned |
