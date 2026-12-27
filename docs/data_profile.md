# Data profile

What the League of Legends feeds really contain, measured on all 745 series (1,792,202 events). Reproduce with `ghostline profile`.

**Verdict: the data is good enough to continue.** In all 1,200 early bot-lane dives, the victim and at least three attackers have a real position within 5 seconds of the kill. The target was 70%. The weaker part is the approach to a play, where about a third of dives have a gap of more than 5 seconds.

## Positions

- **Every in-game event carries all 10 players' positions**, not only those involved. Out of 1.7 million events with a running clock, 30 had none.
- **Positions are fresh.** They refresh about once a second. Several events in the same second usually repeat the same snapshot.
- **They arrive only with events.** The median game has a snapshot in 30% of its seconds.

Gaps between snapshots, in game-clock seconds. All 10 players share the same snapshots, so these are also the gaps per player.

| Phase | Median gap | 90% of gaps are at most | Gaps of 10 s or more | Game time inside those gaps |
|---|---|---|---|---|
| Before 14:00 | 2 s | 8 s | 6.3% | 29% |
| 14:00 to 25:00 | 2 s | 7 s | 4.6% | 19% |
| After 25:00 | 2 s | 7 s | 4.7% | 21% |
| All | 2 s | 7 s | 5.3% | 24% |

So the report that gaps of 10+ seconds are common is half right. Few gaps are that long, but they cover about a quarter of game time.

Snapshot density depends partly on champions. The only ability events are ultimates, and champions with spammable ones produce hundreds of extra snapshots. A model could learn the champion from timing alone, so dense windows must be thinned.

## Dive coverage test

Dives are kills before 14:00 with at least two assists, within 30 seconds of the same team taking a bot tower or plate. They are chosen from kill and tower events only, so missing positions can't hide.

| Measure | Random 50 | All 1,200 |
|---|---|---|
| Positions within 5 s of the kill | 100% | 100% |
| Same, ignoring the kill's own second | 96% | 99% |
| Positions in the 5 s before the kill | 96% | 95% |
| No gap over 5 s in the 15 s before the kill | 70% | 66% |
| No gap over 10 s in the 15 s before the kill | 98% | 97% |

The first row is easy to pass, because the kill event itself carries all 10 positions. The rows below it are the more honest test.

## Game clock and timestamps

- The game clock is a whole number of seconds and matches `occurredAt` to within a second, except during pauses.
- **Pauses:** 475 in total, with a median of 61 seconds. The longest is 34 minutes. The game clock stops, so gaps are measured on it.
- **Late lines:** some lines arrive a few seconds late, so both clocks step back slightly. Sorting by game clock fixes this. There are no rewinds of the game itself.
- **Impossible clocks:** 728 `player-lost-statusEffect` events show a game time over two hours. They are dropped.
- **Negative clocks:** events before the game starts. Harmless, and dropped from positions.

## What is and isn't recorded

| Item | Recorded? |
|---|---|
| Kills and assists | Yes. The kill event lists who assisted |
| Towers, plates, inhibitors, dragons, Baron, Herald, grubs, Atakhan | Yes |
| Ultimates | Yes, but no other abilities |
| Wards placed | No. Only ward purchases, ward kill totals and vision score |
| Recalls and teleports | No. They can only be inferred from sudden jumps in position |
| Summoner spells | No |
| Player roles | No. They have to be inferred |

## Surprises

- **`map.bounds` comes in two versions**, but towers have the same coordinates in every game. Normalising by each game's own bounds would put the same spot in two places and break mirroring. Ghostline uses one fixed frame instead.
- **Dragons are usually recorded twice**, as `slayDragon` and as the specific drake.
- **Nexus towers respawn**, so tower events can outnumber the towers down at the end.
- **Six files have no `grid-started-feed`**, and feed start and end events claim a full state but carry none.
- **42 games in the feeds never started.** They hold only a draft.
