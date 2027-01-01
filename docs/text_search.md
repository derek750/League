# Search by sentence

There are two searches behind the same sentence. **Story** has no tactic names and is the default since 30 December 2026.
**Labels**, described from "Why" down, is the older one. For how story works and how it was built, start with
[how_story_search_works.md](how_story_search_works.md). This page has the details, checks and scores.

**Story performs very well.** The person who marked its results uses it on all 1,697 games and says it works insanely
well. It scored 73% and 74% in two rounds of [blind marking](#which-ranking-is-better).

## Story search

A coach's words become facts and drawings, and each game is followed forward to see where they fit.

"Enemy team was up gold and contested dragon, we backed off and traded baron" becomes:

| Step | Only ranks | Must be true |
|---|---|---|
| 1 | Both teams close to dragon | Their gold lead is above 0 when this starts |
| 2 | We walk away from dragon | |
| 3 | Little damage between the teams at both pits | They take dragon and we take Baron, in either order |

- **No moment is judged alone.** Each step may start up to 120 s after the one before ended, wherever all of them
  fit best together. A play can open at the walk to dragon and end at the take two minutes later.
- **Nothing is labelled.** "Contested" is only a drawing made for this search. Quiet stretches have no name.
- **Facts are exact.** A wrong one removes the play. One event never counts for two requests.
- **Fighting is an amount.** It only ranks, by estimated damage. For something taken it looks from 45 s before to 15 s after.
- **Drawings only rank.** Each step has several versions, and the best match counts. The fit says how few random
  moments match better: 100% means at most 1 in 1,000 do.
- **Unseen players lower the fit** and never hide a play. Each result says how many positions were known.
- **Everything asked for counts the same** in the ranking: each drawing, each kill that is only nice to have, how near
  a kill was to where the coach put it, and how many players were somewhere.

### Who is alive, and how many

A story can ask how many **living** players of a team are near a place, together in one group anywhere, or alive at all.
The closer a play comes to the number, the higher it ranks. Nothing is removed. A player further from the place counts
for less, without an edge, and half at 15% of the map. Alive means the fewest alive at once. For something taken it is
read from 120 s before, as long as a step may wait, so a fight between two steps counts even if everyone is back. It is
also read at the end: someone caught who is back again is no longer missing.

| Words | What is asked for |
|---|---|
| "four of us dive bot" | 4 of us near their bot tower. Three fits half as well |
| "we pull them bot, then take Baron" | 3 of them bot side, also when Baron falls. All 5 alive and none near Baron |
| "catch someone, then Baron" | 1 of them near, 3 of us, little fighting. Then 4 of them alive |
| "they group mid" | 4 of them near mid. "They group up" is 4 of them together, wherever that is |

Deaths come from the kill and respawn events. Positions only say so while a player is seen, and 29% of the time someone
was dead the feed showed nobody. The drawings, the damage and the marking page use the events too. The encoder is told
who is dead only for players who are seen, so it can miss deaths.

### Fighting, disengaging and trading

Nothing in the search decides whether there was a fight. It estimates **how much damage the teams took from each other**
near a place, and ranks by it. "Fight for elder dragon" finds every Elder and puts the most damage first. A trade asks
for little damage at both pits, so the clean swaps come first and the brawls last. No play is removed for it.

The search has no idea what a trade is. The language model turns the word into who took what, with little fighting.

**Where the damage comes from.** The feed gives running totals of the damage each player has taken, but only when a
monster falls, about every 4 minutes. `ghostline damage` trains a small model to fill in every 5 seconds from who was
near, who used an ultimate and who died. It learns only from its guesses having to add up to the real totals. Camps,
towers and Baron hurt too, so what counts is the guess minus the guess with no enemies around.

| Check on validation games | Result |
|---|---|
| Share of the variation in damage between two totals it explains | 63%. Without enemies, ultimates and deaths: 47% |
| Finding players under half health when a monster falls, which it never saw. 0.5 is guessing | 0.72. Counting deaths: 0.62 |
| The same where nobody had died | 0.65 |
| The same with its guess from 2 minutes earlier | 0.50, as it should be |

| On training and validation games | Deaths near the pits, in each fifth of the ranking |
|---|---|
| Fight for Elder, 139 plays | 5.2, 2.9, 2.0, 0.6, 0.0 |
| Dragon traded for Baron, 273 plays | 0.2, 2.0, 2.8, 2.6, 3.9 |

The model is given deaths, so the second table shows that the ranking works, not that the damage is right. The health
check is the independent one.

### Try it

```bash
uv run ghostline find stories/01_dragon_for_baron.json          # a story written by hand, no key needed
uv run ghostline find stories/02_win_dragon_fight.json --rank-by distances --split validation
uv run ghostline ask "we win a fight at dragon and take it"     # needs an OpenRouter key. --search labels uses the old one
uv run ghostline damage                                         # learn the damage. About 6 minutes, once
uv run ghostline vectors                                        # embed every window ahead. Stops and resumes
```

`[story].rank_by = "embeddings"` needs the full encoder at `artifacts/trials/16_wrong_lengths_long/model.pt`.
A missing encoder is an error. It is never swapped for something else. The vectors take 3.4 GB in `artifacts/story/`.
A search embeds the windows it needs if they aren't there yet, which is slow for a story without facts.

`[ask].search` in `config.toml` picks the search for the viewer and for `ask`: `story` or `labels`. Story has no "possible" group.

### Which ranking is better

Two ways of comparing a drawing are built: `embeddings` (version 16, one vector per player) and `distances` (how far
each player was from the drawing, as in the simple search). **Distances are used**, chosen by the rule below.

One person marked all 118 results on 29 December 2026, before players were counted:

| | Score | Useful |
|---|---|---|
| Embeddings | 75% | 35 of 53 |
| Distances | 73% | 35 of 54 |
| Random order | 61% | 24 of 53 |

The random order is random only for the drawings. It has the right facts and still ranks by fighting. So the drawings
add about 12 points. Embeddings weren't the 10 points ahead they needed.

The person's notes said more than the marks. Results for "pull them bot" and "catch someone" were won teamfights, and
"four of us" was often three. That led to counting living players. On the same marks, a useful clip is placed above a
less useful one this often. 50% is chance:

| Distances | Before | With the counts |
|---|---|---|
| All six sentences that changed, 228 pairs | 65% | 71% |
| Early dragon setup | 73% | 78% |
| Pull them bot | 41% | 44% |
| Four-man dive | 80% | 80% |
| Dance around Baron | 65% | 73% |
| Catch someone, 14 pairs | 50% | 43% |
| They group mid | 78% | 90% |

"Catch someone" went down because the clips marked useful there were won teamfights, the best on offer. The person said
none was a catch. These marks also led to the change, so only new marks can show that it helped.

| Top 10 in validation games | Before | With the counts |
|---|---|---|
| Pull them bot: enemies we killed during the play | 2.8 | 0.9 |
| Pull them bot: enemies alive when we take Baron | 4.3 | 4.8 |
| Catch someone: enemies we killed during the play | 2.2 | 1.5 |
| Four-man dive: how many of us were at the tower | 2.8 | 3.2 |

**The second round,** 48 clips for the five sentences with complaints: embeddings 74%, distances 74%, random order 60%.
They tied again. With distances, "pull them bot" went from 30% to 50%, the dive from 90% to 100%, dancing around Baron
from 62% to 75% and "they group mid" from 80% to 100%. "Catch someone" went from 50% to 40%: the comments called most of
them won teamfights. That was because deaths between two steps were missed beyond 45 s. With the change above, useful
clips for it are placed above less useful ones 93% of the time in round 1 and 76% in round 2, on 31 pairs. For "pull
them bot" it is still about chance.

### Comparing it with the old search

Story is the default because it performs very well in use, and it covers every part of sentences the old search only
partly reads. The page below would put a number on the difference. It is optional, and isn't marked.

```bash
uv run ghostline story-review --searches                        # needs an OpenRouter key. Each sentence is paid for once
```

This page mixes the top 3 of three searches: the hand-written stories, the language model's own stories, and the old
label search. It adds three sentences from `stories/new_sentences.toml`, which have no hand-written story and nothing
like them in the instructions. The instructions do mention some of the other sentences, so watch these three. A moment
marked in an earlier round keeps its mark. Move a scored page to `story_review_round3` and so on to keep it.

The rule, fixed beforehand: whichever is 10 points ahead is the default. A search that finds fewer than 3 gets nothing
for the empty places.

### Checked on 29 December 2026

| Check | Result |
|---|---|
| Facts against the cleaned events, for the example on training and validation games | All 147 plays found have the right takes. Ranking puts the ones that look like a trade first |
| Distances against the simple search | Same costs on random positions with gaps and deaths, from both sides |
| Following a play, sides swapped, order, limits, game ends, missing positions | Pass, on made-up games |
| Vectors on disk | 3,000 random ones embedded again match the stored ones |
| Time on this PC | A few seconds for a story with facts. About 20 s over all games for one without any, such as "they group mid" |
| The page | Marking, commenting and drawing every moment work in Chrome |
| Reading sentences with the real model | All 11 sentences and 5 new ones gave the right facts, amounts of fighting and numbers of players, about 3 to 5 cents each. Run it again with `GHOSTLINE_LIVE=1 uv run pytest tests/test_story_live.py -s` |
| The viewer, on 30 December 2026 | Its server answers a story on all 1,697 games in 12 to 16 s, not counting reading the sentence. A person then used it and says it works insanely well |
| Whether people want the results | Yes. One person marked two rounds blind, 73% and 74%, and says it performs very well in use |

### Limits

- The 11 stories were written by hand, by an AI, without looking at results. The real model may draw worse ones, and nobody has compared them.
- The same sentence can be read slightly differently each time. "Dance around Baron before anyone goes in" came back
  with and without a fight at the end.
- For 42% of the time the feed shows nobody, usually for 7 s. The page fades players out where they were last seen.
- Damage is an estimate. The feed has no damage events, and ultimates are the only abilities it records.
- Damage dealt can't be used, because it includes minions and monsters.
- A search also returns plays that fit badly, at the end of the list.
- Someone unseen is placed on a line between two sightings, so the number of players near a place is an estimate.
- OpenRouter holds back credit for every request that is running. Many at once are refused, so Ghostline waits and tries again.
- The encoder saw the training games. For the one sentence that uses them, that could favour it slightly.
- Teams, champions, wards, items and reasons can't be searched. They are listed as not searched.

# The label search

**29 December 2026.** The [tactic tree](tactics.md) supports simultaneous
components and overlapping tactics at dragon and Baron, with "then" and "while".
Run `ghostline tactics` to build it. Use `ask --query` to search locally without a
key. The model behind the search box is still untested. A stand-in for it, a
separate Claude agent given only the instructions, the schema and the sentences,
read all 58 test sentences as intended ([details](#a-stand-in-for-the-model)).

## Why

Coaches can search by drawing, or by writing a JSON situation. They think in sentences:

> "back off from dragon and traded for baron"

This adds a search box where a sentence finds the moments. Version 1 uses **only the sentence**. The drawing is ignored, and combining the two comes later.

## Decisions

| Question | Decision |
|---|---|
| How is the sentence understood? | Claude turns it into a strict query, reached through OpenRouter. It also decides what words like "traded" mean |
| How does Ghostline get access? | An OpenRouter key, `OPENROUTER_API_KEY`, in the `.env` file at the repo root. Coaches never sign in |
| May OpenRouter and the model's provider keep the sentence? | Yes. No privacy limits on routing |
| What does "traded" usually mean? | Each side takes one: we took Baron while giving them dragon |
| Where does the coach type it? | The viewer and the command line |
| How are tactics defined? | The [catalogue](tactics.md) describes each branch and the movement evidence it needs. Coaches have yet to review them. |

## How it works

```
sentence ──Claude, through OpenRouter──> query (fixed fields) ──local search──> moments
```

Only the sentence and our fixed instructions are sent. Match data, results and drawings never leave the computer.

"Back off from dragon and traded for Baron" becomes:

| Step | What must happen |
|---|---|
| 1 | We `back_off` at dragon |
| 2, any order, within 120 s of step 1 | We take Baron **and** they take dragon |

The coach sees this above the results, so a misreading is visible:

> **Understood as:** we backed off from dragon → we took Baron and they took dragon
> **Not searched:** any part of the sentence we can't search, such as "through the jungle"

"Backed off and took Baron" has no "traded", so step 2 needs only our Baron.

## Results with the tactic tree

The two-step back-off and trade above returned **9 matches and 36 possible**
with measured components, before `back_off` came to exclude deaths. The [three-step example](../queries/contest_disengage_trade.json)
asks for a contest followed by disengaging and trading, with the enemy
starting on three drakes. It returns **1 match and 4 possible**.
Each result includes movement counts, missing evidence and times. A
contradiction excludes that phase even when another condition is unknown.

## Earlier four-label baseline

Measured on 28 December 2026 on every game, with `sequence.parquet` from `ghostline behaviour-trial --geometry-only`:

| Search | Matches | Possible |
|---|---|---|
| We backed off from dragon → we took Baron and they took dragon | **0** | 46 |
| We backed off from dragon → we took Baron | 1 | 245 |
| We backed off from dragon | 50 | not shown |
| We took Baron and they took dragon, with no tactic | 353 | 0 |
| We held at dragon → we took dragon | 2,250 | 1,941 |

The baseline confirmed no matches for the example. It labelled 54 of 30,235 movement phases as `back_off`. Missing positions left 17,206 phases with too few tracked players to label at all.

Results come in two groups, never mixed:
1. **Matches**: every part is confirmed.
2. **Possible**: the rest of the play is confirmed and we were at dragon, but the data can't tell what we did there. Each says so.

A visit whose last phase is `hold`, `turn` or `split` is never "possible" for a back-off search. A search for a tactic alone has no "possible" group, because nothing about those moments would be confirmed.

The trained geometry models label more back-offs (184 to 216 phases) and give the example 1 match and 44 possible. They were trained to copy the movement rules. For this baseline only, set `[ask].use_tree = false` and choose the label column with `[ask].tactics`.

Labels cover train and validation games only, so searches with a tactic leave out the 288 newest games, and say so. Searches for objectives alone cover every game.

## Build

### 1. The query and local search: new `src/ghostline/plays.py`

- Pydantic `Query`:
  - `steps` in order. Each has `actions` (who, component or tactic, at dragon or Baron) and `taken` (kind, by `us`, `them`, `either` or `neither`). Tree actions in a step must share one phase. Takes can occur in either order.
  - Each step also has `meanwhile` (taken during its actions), `state` and `present` (team, role, area and how many), both read when the step starts. Empty lists when unused.
  - `state`: team conditions, such as "enemy on three drakes".
  - `from_minute`, `to_minute`: a game-time range.
  - `ignored`: words that couldn't be searched.
- `load_tactics(n)` prefers `artifacts/tactics/sequence.parquet`. If absent or disabled, it reads the four original actions from `artifacts/behaviour/<tactics_from>/sequence.parquet`. A tree-only action then gives a build instruction.
- `Plays(states, games, tactics).find(query)`: checks both sides of every game.
  - Each step must finish within `within_s` of the one before. Nothing crosses into another game.
  - Two starts that lead to the same ending count once, keeping a confirmed start over an unclear one, then the later. Plays of one game that start within `merge_s` (60 s) are one moment, as in the other searches.
  - Movement phases overlap by 5 s, so a team's next move may start up to one phase before its last one ended.
  - Newest games first, the existing rule when nothing is drawn.
- Reuse `Situations.taken` for who took what, `sketch.parse_state` and `situation.fits` for conditions (read when the play starts), and `search.TOOK` and `search.clock` for wording.
- Asking for a tactic at Baron without the tree says that it isn't worked out. It is never quietly dropped.

Each play has its game, side, start and end. A later version can turn those into rows for `Baseline` to filter on, the way `situation.happened` works now, to combine text with a drawing.

### 2. Reading the sentence: new `src/ghostline/ask.py`

- `read(sentence) -> Query`: one `httpx` POST to `https://openrouter.ai/api/v1/chat/completions`. `httpx` moves from a test dependency to a normal one. At most 300 characters. Repeated sentences are remembered while the server runs.
- Model `anthropic/claude-opus-5.6` at low reasoning effort, both set in `config.toml`. OpenRouter lists hundreds of others, so trying a different one is a settings change plus another live reading check.
- **The form:** `response_format` with a strict JSON schema made from `Query`. OpenRouter says some providers treat a schema only as a strong hint, so:
  - Send `require_parameters: true`, which skips providers that don't support it.
  - Check every reply against `Query` ourselves. One that doesn't fit is an error, never a guess.
- **Routing:** any provider of the model that supports the form, so a search still works when one is down. On 28 December 2026 those were Anthropic, AWS, Google and Azure.
- Never send the optional `HTTP-Referer` header. It creates a public page for the app on OpenRouter.
- The instructions define each tactic and objective, "we" as the searching team, "traded" as each side taking one, and that anything it can't express goes in `ignored`.
- The key comes from the environment, or else from `.env`, the way `config.data_dir` finds `STL_DATA_DIR`. It is sent only to OpenRouter, and never printed, logged or sent to the viewer.
- Clear messages for: no key, a rejected key (401), no credits (402), blocked or over the key's limit (403), too many requests (429), model down (502), no provider available (503), no internet, a declined, cut-off or invalid answer, and nothing searchable.

### 3. Command line

```bash
uv run ghostline ask "back off from dragon and traded for baron" -k 10 --series 20
uv run ghostline ask --query queries/contest_disengage_trade.json
```

It prints what was understood, then both groups with the time of each step.

### 4. Server

- `POST /api/ask` with `{text, k}` returns `understood`, `ignored`, `matches`, `possible`, the total of each, and `unchecked_games`: how many have no tactic labels.
- `Moment` gains `steps`, such as "21:14 We backed off from dragon". `score` may be empty, because nothing was drawn.
- Files: `api/schemas.py`, `api/app.py`, `api/finder.py`. `/api/search` keeps the same behaviour.

### 5. Viewer

- New `AskBox.tsx` at the top of the sidebar: a text box, Enter to search, and a note that the sentence is sent to Claude through OpenRouter and the drawing isn't used.
- `MomentList.tsx` shows "Understood as", "Not searched", the two groups and each moment's steps.
- Clicking a moment opens the replay from just before step 1 to just after the last step.
- `App.tsx` must allow a result with no scene behind it. Then run `npm run types`.

### 6. Settings and documents

- `[ask]` in `config.toml`: `model`, `effort`, `max_tokens`, `timeout_s`, `longest`, `within_s = 120`, `lead_s = 5`, `tactics_from`, `tactics`. The 120 s is a first guess.
- Update `AGENT.md`, `viewer/AGENT.md`, `game_state_search.md` and `ai_workflow.md`. State plainly that the sentence goes to OpenRouter and the provider it picks, and may be kept.

## Not in version 1

Drawing plus text, team or player names, exact spawn timers, and follow-up questions. Except for the drawing, asking for one puts it under "Not searched".

## Done when

1. **Search tests pass**, on made-up games with no network: the example sentence's query, the trade in either order, Baron too late, Baron before the back-off, sides swapped, "neither", unclear goes to "possible", `hold` never does, two starts with one ending, the end of a game, and missing label files.
2. **Reading tests pass** with a fake client: each error message, the length limit, that only the sentence and the fixed instructions are sent, and that the key never appears in an error or a reply to the viewer.
3. **A live reading check passes.** 30 hand-written sentences with expected queries, including the example and rewordings of it. The example and its rewordings must all be right, 27 of 30 overall, and no condition lost without being listed. It is skipped unless switched on with `GHOSTLINE_LIVE=1`, because it costs money (estimated at about a cent a sentence).
4. **Real data agrees**, on 20 series first, then all. The example should give the counts above. Found plays are compared with the cleaned events: who took what, and when.
5. **The viewer works**: `npm run check`, `npm test`, then the sentence typed in the running app and a result opened.
6. **Nothing else moved**: the full `uv run pytest` passes, and the 20 sketches give the same results as before.

## Results

| Check | Result on 28 December 2026 |
|---|---|
| 1. Search tests | Pass |
| 2. Reading tests, with a stand-in for OpenRouter | Pass |
| 3. Live reading check | **Not run.** It needs a key: `GHOSTLINE_LIVE=1 uv run pytest tests/test_ask_live.py -s` |
| 4. Real data | Who took dragon and Baron, and when, matched the cleaned events in all 60 plays compared: the 46 for the example and 14 others |
| 5. Viewer | Works in Chrome with real games. The model's reply was a stand-in |
| 6. Nothing else moved | All other tests pass. The top 10 for each of the 20 sketches are identical on 20 series |

The live checks also cover three new sentences corresponding to the offline
query examples. Until check 3 passes, we don't know how well sentences are
understood. Coaches have not tried it.

### A stand-in for the model

On 29 December 2026 two separate Claude agents took the model's place. Each saw only what
would be sent: the instructions, the schema and the sentences.

| Reader | Original 30 | Tactic tree 3 | New combined sentences |
|---|---:|---:|---:|
| First, with the instructions as first written | 20 | 3 | 12 of 13 |
| Second, a fresh one, after clarifying them | 30 | 3 | 25 of 25 |

The first run mostly failed one way: "backed off **and** took Baron" became one moment instead of
two steps. The instructions now say that something taken after an action is a new step. Twelve of
the second reader's sentences were new, with the expected answers written beforehand.

This shows the instructions can be followed. It isn't the live check, which also tests the
model, its settings and the provider. The sentences are all in `tests/test_ask_live.py`.

## Needed first

- **An API key**, for the live check and real use. Everything else can be built and tested without it.
  1. Create an account at https://openrouter.ai, add credits and create a key.
  2. Add it to `.env` at the repo root, next to `STL_DATA_DIR`:

     ```
     OPENROUTER_API_KEY=your-key-here
     ```

  Git ignores `.env`. Never put the key in code, documents, the viewer or a chat. Set a low credit limit on the key, and give each person who runs Ghostline their own key, so one can be cancelled without affecting the others.

A separate worktree needs its own `.env`.

Checked against OpenRouter's documentation and model list on 28 December 2026. No request has been sent yet.
