# Labelling dragon approaches

You are given short descriptions of a League of Legends team, **US**, visiting the dragon pit. Say what US did there.

## Reading a description

- One line every 3 seconds: `time | dragon | US top jungle mid bot support | THEM top jungle mid bot support`.
- A player is written as distance from the dragon pit in hundreds of units, then the map direction from the pit. `18NW` is 1,800 units north-west of it. Compass directions are the same for both teams: the blue base is far south-west of the whole map and the red base far north-east.
- **Near the pit** means 30 or less. The river runs north-west to south-east through the pit.
- `?` means the position is unknown. `dead` means dead.
- Indented lines are events. `US killed THEM mid` means US got the kill.

## The labels

Pick exactly one, for US.

| Label | Meaning |
|---|---|
| `stay` | Most of US stayed near the pit: they set up or took dragon and did not leave it to deal with THEM. A fight that happens at the pit while US hold their ground is `stay`. |
| `turn` | US moved away from the pit **towards** THEM, to fight or chase. |
| `back_off` | US moved away from the pit **away from** THEM, or left without engaging. |
| `split` | At least two of US stayed while at least two others went somewhere else, whether to fight or to leave. |
| `unclear` | Too many positions are unknown to tell. |
| `other` | Positions are good enough, but none of the above fits. Say what happened in `why`. |

## Rules

1. Label **what US did, not how it turned out**. Who took dragon and who died are results.
2. **The deciding moment** is when at least two of THEM first come within about 4,000 units (`40`) while US are at the pit. Label what US did next. If THEM never come, label what US did from the moment they had three or more near the pit until the end of the description.
3. **A `?` is never leaving.** Positions are only recorded when something happens, so quiet stretches are blank. If US are seen near the pit and then nothing is seen until much later, use `unclear`.
4. Dying is not leaving. Judge the players who are alive.
5. Leaving long after dragon is taken is not `back_off`. If US took dragon from the pit and then walked away, that is `stay`.

## Answer format

One JSON object per line, one line per description, in order, with no other text:

```
{"id": "e001", "label": "stay", "sure": true, "why": "fifteen words at most"}
```

`sure` is false if another label was nearly as good.
