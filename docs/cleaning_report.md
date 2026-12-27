# Cleaning report

Result of `ghostline clean` on all 745 series. The run takes about 50 seconds.

**Outcome:** 1,697 clean games. Replaying the cleaned events gives the same kills, deaths, assists, towers, objectives and winner as the feed's own final state in every game.

## Tables

Written to `artifacts/clean/`, which git ignores.

| Table | Rows | One row per |
|---|---|---|
| `games` | 1,697 | game |
| `participants` | 16,970 | player in a game, with role and confidence |
| `drafts` | 33,922 | pick or ban, after undos |
| `events` | 1,712,054 | event, with a simple `kind` such as `kill` or `dragon` |
| `positions` | 10,305,330 | player per observed game second |
| `dropped` | 37,640 | dropped item or group of items, with a reason |

## Why 1,697 games and not 1,741

| Games | Count |
|---|---|
| In the feeds | 1,783 |
| Draft only, never played | -41 |
| Start was rolled back | -1 |
| **Listed in the README** | **1,741** |
| In sessions GRID marked invalid (18 series) | -44 |
| **Kept** | **1,697** |

This matches the 1,697 valid games another team reported. Series 2885343 has two sessions: the first is kept (2 games), and the second is an invalid fragment.

## Dropped rows

Every raw row is either kept or logged as dropped, and the totals add up exactly.

| Events dropped | Rows |
|---|---|
| Invalid session | 45,420 |
| Undone by a later `!` event | 12,098 |
| The `!` events themselves, once applied | 12,098 |
| `slayDragon` duplicating a specific drake | 6,690 |
| Series or feed messages | 2,269 |
| Game never played, or rolled back | 1,022 |
| Impossible game clock | 540 |
| `!` event with nothing to undo | 11 |

| Snapshots dropped | Rows |
|---|---|
| Repeat of the same game second | 637,233 |
| Invalid session | 44,569 |
| Carried by a feed or summary message | 21,308 |
| Before the game clock started | 20,366 |
| Impossible game clock | 113 |
| Game rolled back | 100 |

Also dropped: 15 substitutes who were listed but never on the map, and 12 assists that the feed credits to the victim's own team.

## Reconciliation

| Check against the final state | Games passing, of 1,697 |
|---|---|
| Kills, deaths and assists, per player | 1,697 |
| Towers standing at the end | 1,697 |
| Dragons, Barons, Heralds, grubs, Atakhans, per team | 1,697 |
| Winner matches `meta/games.csv` | 1,697 |
| Winner destroyed the nexus | 1,696 |

The one exception (series 2781240) has no nexus event in its feed. Its winner still matches.

## Positions

- **Observed only.** Nothing in the table is interpolated. Each row has a `segment` number, and positions may only be joined up inside one segment. A new segment starts at a death, a respawn, a gap over 5 seconds, or a jump too fast to be walking.
- **Known or safe to fill in:** 51% of player-time. The rest is a real gap, and the search must treat it as missing.
- **Interpolation error:** measured by hiding real positions and predicting them. The map is about 14,850 units wide.

| Gap filled | Typical miss | 90% are at most |
|---|---|---|
| 2 s | 111 units | 313 units |
| 3 s | 142 units | 361 units |
| 4 s | 169 units | 404 units |
| 5 s | 196 units | 458 units |

- **Mirroring:** the frame is fitted to 15 pairs of matching buildings. They land 156 units apart on average. The worst case is the outer mid towers at about 700, because the map isn't symmetric there.

## Roles

Roles are inferred from early positions, farm, who shares a lane, and the same player's other games. Champion is never used.

- Every team has exactly one of each role.
- For 43 well-known pros (5,068 player-games), every role was right. The expected roles were listed by hand from general knowledge.
- 33 of 16,970 rows have a confidence below 0.9. The lowest is 0.60.

## Drafts

1,684 drafts have all 20 actions. Eight have 19 and five have 18, always because of missing bans. All 16,970 picks match the player who played the champion.
