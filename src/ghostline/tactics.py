"""Searchable actions at dragon and Baron, built from independent, three-valued facts."""

import json
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import polars as pl

from ghostline import config
from ghostline.behaviour_data import NAMES
from ghostline.tactic_facts import AREAS, PLACES, areas, load
from ghostline.windows import Timeline, folder

UNKNOWN, NO, YES = -1, 0, 1


@dataclass(frozen=True)
class Node:
    phrase: str
    meaning: str
    requires: tuple[str, ...] = ()
    any_of: bool = False


# Dependencies precede their parents. Search, explanations and the agent share these names.
COMPONENTS = {
    "objective_up": Node("were there with a live", "The objective was already up when the phase started"),
    "before_spawn": Node("were there before the spawn of", "The objective was due within a minute but not up yet"),
    "not_taken": Node("had not taken", "This team did not take the objective during the phase"),
    "numbers_up": Node("had more players alive at", "More living players than the opponents, anywhere on the map"),
    "numbers_down": Node("had fewer players alive at", "Fewer living players than the opponents, anywhere on the map"),
    "lost_player": Node("lost a player at", "A teammate died nearby during the phase or in the 10 s before it"),
    "no_losses": Node("lost nobody at", "No teammate died nearby during the phase or in the 10 s before it"),
    "lost_player_first": Node("had just lost a player at", "A teammate died nearby in the 10 s before the phase or its first 5 s"),
    "no_loss_first": Node("had not just lost a player at", "No teammate died nearby in the 10 s before the phase or its first 5 s"),
    "got_kill": Node("killed an opponent at", "An opponent died nearby during the phase or in the 10 s before it"),
    "used_ultimates": Node("used an ultimate at", "At least one teammate nearby used their ultimate"),
    "setup": Node("set up at", "Enough living players near the pit at the start"),
    "pressure": Node("faced nearby opponents at", "Multiple living opponents near the pit at the start"),
    "all_alive_present": Node("brought every living player to", "Every living teammate near the pit at the start"),
    "approaching": Node("approached", "Majority moved closer to the pit"),
    "pit_steady": Node("maintained distance from", "Majority kept roughly the same pit distance"),
    "not_onto_pit": Node("did not move onto", "The team as a whole did not get clearly closer to the pit"),
    "leaving": Node("moved away from", "Majority moved outward from the pit"),
    "closing": Node("closed on opponents at", "Majority moved towards opponents"),
    "enemy_steady": Node("made little progress toward or away from opponents at", "Majority had little motion along the enemy direction"),
    "withdrawing": Node("withdrew from opponents at", "Majority moved away from opponents"),
    "grouping": Node("grouped up at", "Majority moved closer to teammates"),
    "cohesion_steady": Node("maintained spacing at", "Majority kept similar spacing to teammates"),
    "spreading": Node("spread out at", "Majority moved farther from teammates"),
    "grouped": Node("stayed grouped at", "Majority close to their teammates at both ends"),
    "scattered": Node("stayed spread out at", "Majority far from their teammates at both ends"),
    "remained": Node("kept a presence at", "Majority near the pit at both ends of a continuous track"),
    "anchored": Node("held positions around", "Majority stayed near the pit with little radial or enemy-directed movement"),
    "subgroup_closing": Node("sent part of the team toward opponents at", "At least one player closed while separate teammates held near the pit"),
    "everyone_closing": Node("advanced together at", "All involved players closed on opponents"),
    "divided": Node("left some players near", "Separate groups stayed near the pit and moved out from it"),
}
BRANCHES = {
    "contest": Node("contested", "Both teams present", ("setup", "pressure")),
    "hold": Node("held at", "Kept a majority near the pit, possibly while turning", ("setup", "remained")),
    "partial_turn": Node("turned a subgroup toward opponents at", "A subgroup closed while others stayed", ("contest", "subgroup_closing")),
    "full_turn": Node("turned as a team at", "All participants advanced", ("contest", "everyone_closing")),
    "majority_turn": Node("turned toward opponents at", "Most participants advanced", ("contest", "closing")),
    "turn": Node("turned toward opponents at", "Any turn toward opponents", ("partial_turn", "full_turn", "majority_turn"), True),
    "engage": Node("moved to engage at", "An advance during a contest, without inferring damage", ("turn",)),
    "maintain_control": Node("kept a presence at", "A group held the pit through a hold or partial turn", ("hold", "partial_turn"), True),
    "split": Node("split up at", "Some stayed while others moved out", ("setup", "divided")),
    "fall_back": Node("pulled away from opponents at", "Most pulled away from nearby opponents, for any reason, and not by moving onto the pit", ("contest", "withdrawing", "not_onto_pit")),
    "back_off": Node("backed off from", "Chose to pull away: nobody on the team had just died there and they had not just taken it", ("fall_back", "no_loss_first", "not_taken")),
    "forced_retreat": Node("were forced away after losing a player at", "Pulled away right after a teammate's death", ("fall_back", "lost_player_first")),
    "coordinated_retreat": Node("retreated together from", "Withdrawal with maintained spacing", ("fall_back", "cohesion_steady")),
    "regrouping_retreat": Node("regrouped while withdrawing from", "Withdrawal while grouping", ("fall_back", "grouping")),
    "dispersed_retreat": Node("spread out while withdrawing from", "Withdrawal while spreading", ("fall_back", "spreading")),
    "break_away": Node("moved out without closing on opponents at", "Outward movement with little enemy-directed motion", ("contest", "leaving", "enemy_steady")),
    "disengage": Node("disengaged at", "Withdrawal or outward break from a contest", ("fall_back", "break_away"), True),
    "deaths": Node("were near a death at", "Someone from either team died nearby", ("lost_player", "got_kill"), True),
    "fight": Node("fought at", "Both teams present and someone died", ("contest", "deaths")),
}
NODES = COMPONENTS | BRANCHES
AXES = {
    "pit": ("leaving", "pit_steady", "approaching"),
    "enemy": ("withdrawing", "enemy_steady", "closing"),
    "cohesion": ("spreading", "cohesion_steady", "grouping"),
}
# Things one team can't do in the same phase.
EXCLUSIVE = (
    *AXES.values(), ("partial_turn", "full_turn"), ("objective_up", "before_spawn"), ("numbers_up", "numbers_down"),
    ("lost_player", "no_losses"), ("lost_player_first", "no_loss_first"), ("back_off", "forced_retreat"), ("grouped", "scattered"),
)


def catalogue():
    c = config.load()
    return {
        "objectives": tuple(PLACES), "areas": AREAS, "phase_s": c["behaviour"]["phase_s"], "within_s": c["ask"]["within_s"],
        "evidence": c["tactics"] | {k: c["behaviour"][k] for k in ("radius", "motion_units", "min_tracks")}
                                  | {k: c["approaches"][k] for k in ("near_units", "players")},
        "components": {name: node.meaning for name, node in COMPONENTS.items()},
        "tactics": {name: {"meaning": node.meaning, "any" if node.any_of else "all": node.requires}
                    for name, node in BRANCHES.items()},
        "cross_map_response": {
            f"trade_{given}_for_{kind}": {
                "actions": [], "meanwhile": [], "state": [], "present": [],
                "taken": [{"kind": kind, "by": "us"}, {"kind": given, "by": "them"}],
            }
            for given, kinds in (("dragon", ("baron", "herald", "tower")), ("baron", ("dragon", "tower", "inhibitor")))
            for kind in kinds
        },
    }

# Giving ground. One clip can't show whether a team really left, so these are followed forward.
RETREATS = frozenset({
    "fall_back", "back_off", "forced_retreat", "coordinated_retreat", "regrouping_retreat",
    "dispersed_retreat", "break_away", "disengage",
})  # fmt: skip


class Fight(NamedTuple):
    """The whole fight that one clip belongs to, and what the team did after that clip."""

    start: int
    end: int
    stayed_away: int  # NO if they later turned back in, held the pit or took it. UNKNOWN if we can't tell


def follow(clips) -> dict[int, Fight]:
    """second -> its fight, for one team's clips at one pit, given as second -> facts."""
    c = config.load()
    width, gap = c["behaviour"]["phase_s"], c["tactics"]["fight_gap_s"]
    groups: list[list[int]] = []
    for second in sorted(clips):
        if groups and second - (groups[-1][-1] + width) <= gap:
            groups[-1].append(second)
        else:
            groups.append([second])
    out = {}
    for group in groups:
        for second in group:
            stayed = YES
            for later in (clips[s] for s in group if s >= second + width):  # overlapping clips are the same movement
                if later["took"] or YES in (later["is_turn"], later["is_hold"]):
                    stayed = NO
                    break
                if UNKNOWN in (later["is_turn"], later["is_hold"]):
                    stayed = UNKNOWN
            out[second] = Fight(group[0], group[-1] + width, stayed)
    return out


def evidence(row, actions):
    """Trace satisfied or missing branches. Do not claim that an alternative also occurred."""
    leaves = set()

    def visit(name):
        node = NODES[name]
        if not node.requires:
            leaves.add(name)
        else:
            for child in node.requires:
                if not node.any_of or row["is_" + child] == row["is_" + name]:
                    visit(child)

    for name in actions:
        visit(name)
    details = []
    for team, wanted in (("own", {"lost_player", "no_losses"}), ("enemy", {"got_kill"})):
        if leaves & wanted:
            details.append(f"{row[team + '_deaths']} {team} deaths nearby")
    if leaves & {"lost_player_first", "no_loss_first"}:
        details.append(f"{row['early_deaths']} own deaths just before")
    if "not_onto_pit" in leaves and row["is_not_onto_pit"] != UNKNOWN:
        details.append(f"{abs(row['pit_change']):.0f} units {'closer to' if row['pit_change'] > 0 else 'farther from'} the pit on average")
    if "used_ultimates" in leaves:
        details.append(f"{row['ultimates']} ultimates")
    if leaves & {"numbers_up", "numbers_down"}:
        details.append(f"{row['alive_count']} v {row['enemy_alive']} alive")
    if leaves & {"grouped", "scattered"}:
        for name in sorted(leaves & {"grouped", "scattered"}):
            details.append(f"{row[name + '_count']}/{row['spread_known']} tracked {name}")
    if leaves & {"setup", "all_alive_present"}:
        details.append(f"{row['near']}/{row['alive_count']} near pit")
    if "pressure" in leaves:
        details.append(f"{row['enemy_near']} opponents near pit")
    if "remained" in leaves:
        details.append(f"{row['stayed']}/{row['pit_known']} tracked near at both ends")
    if leaves & {"anchored", "subgroup_closing", "divided"}:
        details.append(f"{row['anchors']} held position")
    if "divided" in leaves:
        details.append(f"{row['moving_out']} moved out")
    if leaves & {"subgroup_closing", "everyone_closing"}:
        details.append(f"{row['closing_count']}/{row['enemy_known']} tracked closing")
    for axis, names in AXES.items():
        for name in names:
            if name in leaves:
                details.append(f"{row[name + '_count']}/{row[axis + '_known']} tracked {name.replace('_', ' ')}")
                if row["component_source"] == "multitask" and row["model_" + axis] >= 0:
                    details.append("model estimated " + NAMES[axis][row["model_" + axis]])
    missing = [name.replace("_", " ") for name in sorted(leaves) if row["is_" + name] == UNKNOWN]
    if missing:
        details.append("insufficient evidence for " + ", ".join(missing))
    return ", ".join(details)


def combine(parts, any_of=False):
    """One contrary fact defeats an AND. One confirmed child suffices for an OR."""
    values = np.stack(parts)
    yes = (values == YES).any(0) if any_of else (values == YES).all(0)
    no = (values == NO).all(0) if any_of else (values == NO).any(0)
    return np.where(yes, YES, np.where(no, NO, UNKNOWN)).astype(np.int8)


def at_least(count, missing, needed):
    """Could the missing players change the answer?"""
    return np.where(count >= needed, YES, np.where(count + missing < needed, NO, UNKNOWN)).astype(np.int8)


def certain(values):
    """A fact read from the recorded events. Not a guess, though the feed itself can miss one."""
    return np.where(values, YES, NO).astype(np.int8)


def evaluate(index, v, *, source="measured"):
    """One row per team and phase. Subgroup predicates always use distinct player tracks."""
    c = config.load()
    tactics, behaviour = c["tactics"], c["behaviour"]
    motion, minimum = behaviour["motion_units"], behaviour["min_tracks"]
    radius, players = c["approaches"]["near_units"], c["approaches"]["players"]
    start, end = v["start_distance"], v["end_distance"]
    near, seen = (start <= radius).sum(1), np.isfinite(start).sum(1)
    alive = index["alive_count"].to_numpy()
    missing = np.maximum(0, alive - seen)
    opposed = index["enemy_near"].to_numpy()
    unseen = np.maximum(0, index["enemy_alive"].to_numpy() - index["enemy_seen"].to_numpy())
    enemy_alive = index["enemy_alive"].to_numpy()
    ultimates, up = index["ultimates"].to_numpy(), index["up"].to_numpy()
    facts = {
        "objective_up": certain(up), "before_spawn": certain(~up), "not_taken": certain(~index["took"].to_numpy()),
        "numbers_up": certain(alive > enemy_alive), "numbers_down": certain(alive < enemy_alive),
        "lost_player": certain(index["own_deaths"].to_numpy() > 0),
        "no_losses": certain(index["own_deaths"].to_numpy() == 0),
        "lost_player_first": certain(index["early_deaths"].to_numpy() > 0),
        "no_loss_first": certain(index["early_deaths"].to_numpy() == 0),
        "got_kill": certain(index["enemy_deaths"].to_numpy() > 0),
        "used_ultimates": at_least(ultimates, index["ultimates_unplaced"].to_numpy(), 1),
        "setup": at_least(near, missing, players),
        "pressure": at_least(opposed, unseen, tactics["contest_players"]),
        "all_alive_present": at_least(near, missing, np.maximum(alive, 1)),
    }
    # A player known to be far at both ends cannot change the vote.
    outside = ((start > behaviour["radius"]) & (end > behaviour["radius"])).sum(1)
    involved = v["involved"].sum(1)
    potential = np.maximum(involved, alive - outside)
    counts = {"near": near, "seen": seen, "involved": involved}
    if source not in ("measured", "multitask"):
        raise ValueError("Unknown tactic component source")

    def majority(votes, known, *, tracked=None):
        # Confirm only if a majority holds even with every unseen participant included.
        # For a possible majority, missing players could all vote in favour.
        coverage = known if tracked is None else tracked
        yes = (coverage >= minimum) & (votes * 2 > potential)
        no = (potential < minimum) | ((votes + potential - known) * 2 <= potential)
        return np.where(yes, YES, np.where(no, NO, UNKNOWN)).astype(np.int8)

    for axis, names in AXES.items():
        x = v[axis]
        known = np.isfinite(x).sum(1)
        counts[axis + "_known"] = known
        for i, mask in enumerate((x < -motion, abs(x) <= motion, x > motion)):
            name = names[i]
            counts[name + "_count"] = mask.sum(1)
            facts[name] = majority(mask.sum(1), known)
            if source == "multitask":
                pred = index["model_" + axis].to_numpy()
                facts[name] = np.where((known >= minimum) & (pred >= 0), pred == i, UNKNOWN).astype(np.int8)

    # The nearest opponent can be behind someone who runs onto the pit. That isn't a retreat.
    known = np.isfinite(v["pit"]).sum(1)
    onto = np.nansum(v["pit"], axis=1) > motion * known
    facts["not_onto_pit"] = np.where(known < minimum, UNKNOWN, np.where(onto, NO, YES)).astype(np.int8)
    counts["pit_change"] = np.nansum(v["pit"], axis=1) / np.maximum(known, 1)

    # How far apart they are, as well as how that changes. Both ends use the same teammates.
    apart = np.stack([v["spread"], v["spread"] - v["cohesion"]])
    known = np.isfinite(apart).all(0).sum(1)
    counts["spread_known"] = known
    for name, mask in (("grouped", (apart <= tactics["grouped_units"]).all(0)),
                       ("scattered", (apart > tactics["scattered_units"]).all(0))):
        counts[name + "_count"] = mask.sum(1)
        facts[name] = majority(mask.sum(1), known)

    # An anchor cannot also count as a closer or an outward mover.
    moving = v["enemy"] > motion
    stayed = (start <= radius) & (end <= radius) & np.isfinite(v["pit"])
    steady = stayed & (abs(v["pit"]) <= motion)
    anchor = steady & ((abs(v["enemy"]) <= motion) | (v["displacement"] <= motion))
    outward = (start <= radius) & (v["pit"] < -motion)
    support = tactics["support_players"]
    n_anchor, n_close, n_out = anchor.sum(1), moving.sum(1), outward.sum(1)
    counts.update(anchors=n_anchor, moving_out=n_out, stayed=stayed.sum(1))
    missing_tracks = potential - counts["pit_known"]
    missing_enemy = potential - counts["enemy_known"]
    uncertain_anchor = steady & ~anchor & ~np.isfinite(v["enemy"])
    # Someone seen starting away from the pit cannot have held it throughout.
    unknown_near = np.minimum(missing_tracks, ((start <= radius) & ~np.isfinite(v["pit"])).sum(1) + missing)
    unknown_anchor = unknown_near + uncertain_anchor.sum(1)
    facts["remained"] = majority(counts["stayed"], potential - unknown_near, tracked=counts["pit_known"])
    facts["anchored"] = majority(n_anchor, potential - unknown_anchor, tracked=counts["pit_known"])
    facts["everyone_closing"] = at_least(n_close, missing_enemy, np.maximum(potential, minimum))

    def separate(n, possible, required, shared):
        # A missing player could fill either role, but cannot fill both.
        candidates = n + possible + n_anchor + unknown_anchor - shared
        separate_slots = np.minimum(candidates, potential) >= support + required
        return combine([separate_slots, at_least(n, possible, required), at_least(n_anchor, unknown_anchor, support)])

    # Every potential anchor without an enemy projection is already in missing_enemy.
    shared = unknown_anchor + (anchor & ~np.isfinite(v["enemy"])).sum(1)
    facts["subgroup_closing"] = separate(n_close, missing_enemy, 1, shared)
    facts["divided"] = separate(n_out, unknown_near, support, unknown_near)
    for name, node in BRANCHES.items():
        facts[name] = combine([facts[key] for key in node.requires], node.any_of)
    return index.with_columns(**counts, **{"is_" + k: v for k, v in facts.items()}, component_source=pl.lit(source))


def run(n, catalog=False):
    if catalog:
        print(json.dumps(catalogue(), indent=2))
        return
    index, values = load(n)
    source = config.load()["tactics"]["component_source"]
    if source == "multitask" and "absent" in index["model_source"].unique():
        raise SystemExit("Run ghostline behaviour-trial for multitask components first")
    table = evaluate(index, values, source=source)
    out = folder(n, "tactics")
    table.write_parquet(out / "sequence.parquet")
    np.save(out / "areas.npy", areas(Timeline.load(folder(n, "windows"))))
    report = {"source": source, "phases": dict(table["place"].value_counts().sort("place").iter_rows()), "catalogue": catalogue()}
    for split in ("train", "validation"):
        report[split] = {}
        for place in PLACES:
            rows = table.filter(split=split, place=place)
            report[split][place] = {
                name: {"yes": int((rows["is_" + name] == YES).sum()), "unknown": int((rows["is_" + name] == UNKNOWN).sum())}
                for name in NODES
            }
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(f"{len(table)} team phases in {out / 'sequence.parquet'}")
    print("Validation matches at", " and ".join(PLACES))
    for name in BRANCHES:
        print(f"  {name}:", " and ".join(str(report["validation"][place][name]["yes"]) for place in PLACES))
