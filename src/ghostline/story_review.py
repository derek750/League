"""Mark by eye whether results are what a sentence asked for. A local page, then a score.

Three rankings give their best results for each sentence, all from plays with the right facts.
They are shuffled together, and the page never says which ranking found what. Nobody is asked
to name a tactic. Keep the page and the answers on this computer: they hold match data.
"""

import hashlib
import json
import tomllib
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config, gamestate, story as st, story_search
from ghostline.ask import AskError
from ghostline.behaviour_review import clip
from ghostline.geometry import from_uv, mirror_uv, to_uv
from ghostline.render import PITS, TOWERS
from ghostline.roles import ROLES
from ghostline.story import TAKES
from ghostline.story_search import Found, Stories
from ghostline.tactic_facts import _events
from ghostline.tactic_review import LANES, _champions, interval, situation
from ghostline.windows import folder

RANKINGS = ("embeddings", "distances", "shuffled")
SEARCHES = ("written", "read", "labels")  # a story written by hand, one from the language model, and the old search
SAME = 10  # seconds. A result this close to one marked before keeps its mark and isn't shown again
WORTH = {"useful": 1.0, "partly": 0.5, "not": 0.0, "unsure": None}  # unsure is left out of the score
ENOUGH = 30  # with fewer plays than this in the validation games, the training games are searched too
LONGEST = 420  # seconds of one clip. Only a runaway one is cut
LEAD = 0.10  # how much better a ranking must be to be chosen. Fixed before any answers
CENTRE = (0.5, 0.5)


def load_stories(root: Path) -> dict[str, tuple[str, st.Story]]:
    """name -> (sentence, story), for each sentence that has a story file."""
    sentences = tomllib.loads((root / "sentences.toml").read_text(encoding="utf-8"))
    return {name: (text, st.parse((root / f"{name}.json").read_text(encoding="utf-8"))) for name, text in sentences.items()}


def gather(found: dict[str, list[Found]]) -> list[dict]:
    """One entry for each moment, with every ranking that found it and its place there."""
    out = []
    for ranking, plays in found.items():
        for place, p in enumerate(plays, 1):
            same = next((m for m in out if m["game"] == p.game and m["start"] <= p.end and p.start <= m["end"]), None)
            if same is None:
                out.append({"game": p.game, "view": p.view, "start": p.start, "end": p.end, "found_by": {ranking: place}})
            else:
                same["found_by"].setdefault(ranking, place)
                if same["view"] == p.view:  # show all of what either one opened
                    same["start"], same["end"] = min(same["start"], p.start), max(same["end"], p.end)
    return out


def read_all(out: Path, sentences: dict[str, str]) -> dict[str, dict]:
    """What the language model makes of each sentence, for the new search and the old one. Each is paid for once."""
    from concurrent.futures import ThreadPoolExecutor

    from ghostline import ask, story_ask

    kept = out / "read.json"
    known = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    readers = {"read": story_ask.read, "labels": ask.read}
    todo = [(name, way) for name, text in sentences.items() for way in SEARCHES[1:] if known.get(name, {}).get(way, {}).get("of") != text]
    with ThreadPoolExecutor(2) as pool:
        for (name, way), got in zip(todo, pool.map(lambda x: readers[x[1]](sentences[x[0]]).model_dump(), todo)):
            known.setdefault(name, {})[way] = {"of": sentences[name], "asked": got}
            kept.write_text(json.dumps(known, indent=1), encoding="utf-8")
    return known


def search_all(n, stories: Stories, ranker, wanted: dict, fresh: dict[str, str], known: dict, top: int, seed: int) -> list[dict]:
    """The moments to mark, from each search. The old search shows its certain matches first, then the possible ones, as in the viewer."""
    from ghostline.plays import Plays, Query, load_areas, load_tactics

    old = Plays(stories.states, stories.games, load_tactics(n), load_areas(n))
    rng, out = np.random.default_rng(seed), []
    split = dict(stories.games.select("game_id", "split").iter_rows())
    for name, sentence in ({k: text for k, (text, _) in wanted.items()} | fresh).items():
        told = {"written": wanted[name][1]} if name in wanted else {}
        told["read"] = st.Story.model_validate(known[name]["read"]["asked"])
        first = next(iter(told.values()))
        enough = first.steps and len(stories.find(first, ranker, ENOUGH, "validation")) >= ENOUGH
        splits = ("validation",) if enough else ("validation", "train")
        found = {way: stories.find(s, ranker, top, splits) if s.steps else [] for way, s in told.items()}
        try:
            plays = old.find(Query.model_validate(known[name]["labels"]["asked"]))
        except ValueError as error:  # it can't hold this sentence
            print(f"  the old search says: {error}")
            plays = []
        found["labels"] = sorted((p for p in plays if split[p.game] in splits), key=lambda p: not p.sure)[:top]
        moments = gather(found)
        for i in rng.permutation(len(moments)):
            out.append({"id": f"r{len(out) + 1:03}", "story": name, "sentence": sentence, "splits": list(splits), "tried": list(found)} | moments[i])
        print(f"{name}: {', '.join(f'{len(f)} {way}' for way, f in found.items())}, {len(moments)} different moments", flush=True)
    return out


def carry_over(entries: list[dict], rounds: list[Path]) -> None:
    """Give a moment the mark it got in an earlier round, if it is the same one for the same sentence."""
    before = []
    for folder_ in rounds:
        if (folder_ / "answers.json").exists():
            key = json.loads((folder_ / "key.json").read_text(encoding="utf-8"))
            marks = read_answers(json.loads((folder_ / "answers.json").read_text(encoding="utf-8")), key)[0]
            before += [(e, marks[e["id"]]) for e in key if e["id"] in marks]
    for e in entries:
        for b, mark in before:  # the latest round is last and wins
            same = all(b[x] == e[x] for x in ("sentence", "game", "view"))
            if same and abs(b["start"] - e["start"]) <= SAME and abs(b["end"] - e["end"]) <= SAME:
                e["marked"] = mark


def pick(stories: Stories, rankers: dict, wanted: dict[str, tuple[str, st.Story]], top: int, seed: int) -> list[dict]:
    """The moments to mark, grouped by sentence and shuffled within each."""
    rng, out = np.random.default_rng(seed), []
    for name, (sentence, story) in wanted.items():
        plays = len(stories.find(story, rankers["shuffled"], ENOUGH, "validation"))
        splits = ("validation",) if plays >= ENOUGH else ("validation", "train")
        found = {key: stories.find(story, r, top, splits) for key, r in rankers.items()}
        moments = gather(found)
        for i in rng.permutation(len(moments)):
            out.append({"id": f"r{len(out) + 1:03}", "story": name, "sentence": sentence, "splits": list(splits)} | moments[i])
        print(f"{name}: {len(moments)} moments from the {' and '.join(splits)} games", flush=True)
    return out


def _fell(places: pl.DataFrame | None, kind: str, side: int, row: int) -> str:
    """Which buildings a side destroyed in this second, if any."""
    if places is None or "name" not in places.columns or kind not in ("tower", "inhibitor"):
        return ""
    return " and ".join(places.filter(pl.col("kind") == kind, pl.col("side") == side, pl.col("row") == row)["name"].to_list())


def moment(entry: dict, stories: Stories, acts: pl.DataFrame, champions: list[str | None], first: int, last: int) -> dict:
    """What the page may show. Never team or player names, the ranking, or how the sentence was read."""
    lead, side, states = config.load()["story"]["clip_lead_s"], entry["view"], stories.states
    end = min(entry["end"] + lead, last)
    start = max(entry["start"] - lead, 0, end - LONGEST)
    rows, slots = slice(first + start, first + end + 1), (np.arange(10) + side * 5) % 10
    kills = acts.filter(pl.col("kind") == "kill", pl.col("row").is_between(rows.start, rows.stop - 1)).select("row", "slot").rows()
    events = [
        (row - first, f"{'Our' if slot // 5 == side else 'Enemy'} {ROLES[slot % 5]} died")
        for row, slot in kills
    ]
    for i, kind in enumerate(gamestate.TAKEN):
        for team, who in ((side, "We"), (1 - side, "They")):
            if kind != "kill":
                gained = np.flatnonzero(np.diff(states.taken[rows, i, team].astype(int)) > 0)
                elder = {int(row) - first for row in stories.takes["elder", team]} if kind == "dragon" else ()
                for at in (start + gained + 1).tolist():
                    fell = _fell(stories.places, kind, team, first + at)
                    events.append((at, f"{who} destroyed {'their' if team == side else 'our'} {fell}" if fell else f"{who} {TAKES['elder' if at in elder else kind]}"))
    return {
        "id": entry["id"], "sentence": entry["sentence"], "start": start,
        "frames": clip(stories.timeline, first + start, side, CENTRE, end - start),
        "dead": [np.flatnonzero(who).tolist() for who in ~stories.alive[rows][:, slots]],
        "events": sorted(events), "state": situation(states, first + start, side), "champions": [champions[s] for s in slots],
    }  # fmt: skip


def _ground() -> dict:
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    near = lambda spots: [[round((u - 0.5) * scale), round((v - 0.5) * scale)] for u, v in spots]  # noqa: E731
    blue = [to_uv(*t) for t in TOWERS]
    return {
        "size": round(scale / 2), "lanes": [near(lane) for lane in LANES], "river": near([(0.1, 0.9), (0.9, 0.1)]),
        "pits": near([to_uv(*spot) for spot in PITS.values()]), "towers": near([*blue, *(mirror_uv(*t) for t in blue)]),
    }  # fmt: skip


def write_page(path: Path, moments: list[dict]) -> None:
    dump = lambda x: json.dumps(x, separators=(",", ":")).replace("<", r"\u003c")  # noqa: E731
    key = hashlib.sha256(dump([[m["id"], m["sentence"], m["frames"]] for m in moments]).encode()).hexdigest()[:16]
    page = PAGE.replace("@KEY@", key).replace("@ROLES@", dump(ROLES)).replace("@GROUND@", dump(_ground()))
    path.write_text(page.replace("@DATA@", dump(moments)), encoding="utf-8")


def chosen(wanted: dict, only: str | None) -> dict:
    """The sentences whose names start with any of these, such as "06,07". All of them if nothing is said."""
    starts = tuple(s.strip() for s in only.split(",") if s.strip()) if only else ("",)
    if missing := [s for s in starts if not any(name.startswith(s) for name in wanted)]:
        raise SystemExit(f"No sentence starts with {', '.join(missing)}. There are: {', '.join(wanted)}")
    return {name: x for name, x in wanted.items() if name.startswith(starts)}


def pack(n: int | str | None, only: str | None = None, searches: bool = False, root: Path = config.ROOT / "stories") -> None:
    c, out, wanted = config.load(), folder(n, "story_review"), chosen(load_stories(root), only)
    stories = story_search.load(n)
    top, seed = c["story"]["review_top"], c["seed"]
    try:
        if searches:
            fresh = {} if only else tomllib.loads((root / "new_sentences.toml").read_text(encoding="utf-8"))
            known = read_all(out, {name: text for name, (text, _) in wanted.items()} | fresh)
            entries = search_all(n, stories, story_search.ranker(n, stories), wanted, fresh, known, top, seed)
            carry_over(entries, sorted(out.parent.glob(f"{out.name}_round*")))
        else:
            entries = pick(stories, {name: story_search.ranker(n, stories, name) for name in RANKINGS}, wanted, top, seed)
    except (AskError, ValueError) as error:
        raise SystemExit(str(error)) from None
    if not entries:
        raise SystemExit("No play has the right facts for any of the sentences")
    key = out / "key.json"
    if key.exists() and json.loads(key.read_text(encoding="utf-8")) != entries:
        raise SystemExit(f"The results changed since {out} was made. Score its answers, then move that folder away to start again.")
    games = {g["game_id"]: g for g in stories.games.iter_rows(named=True)}
    acts = _events(folder(n, "clean"), stories.games)
    shown = [e for e in entries if "marked" not in e]
    champions = _champions(folder(n, "clean"), list({e["game"] for e in shown}))
    moments = [
        moment(e, stories, acts, champions[e["game"]], games[e["game"]]["offset"], games[e["game"]]["duration_s"]) for e in shown
    ]
    write_page(out / "index.html", moments)
    key.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    if len(shown) < len(entries):
        print(f"{len(entries) - len(shown)} were marked before and keep their mark.")
    print(f"{len(shown)} moments. Open {out / 'index.html'} in a browser on this computer.")


def read_answers(given: dict, key: list[dict]) -> tuple[dict, dict, dict]:
    """The marks, the comment on each moment and the comment on each sentence. The first pages saved only marks."""
    if not isinstance(given, dict) or "marks" not in given:
        return given, {}, {}
    marks, comments, sentences = (given.get(x) or {} for x in ("marks", "comments", "sentences"))
    if not all(isinstance(x, dict) for x in (marks, comments, sentences)):
        raise ValueError("These answers don't belong to this review")
    if not set(comments) <= {e["id"] for e in key} or not set(sentences) <= {e["sentence"] for e in key}:
        raise ValueError("These comments don't belong to this review")
    return marks, comments, sentences


def compare(answers: dict, key: list[dict]) -> dict:
    """How useful each ranking's results were, for each sentence and in all."""
    ids = {e["id"] for e in key if "marked" not in e}
    if not isinstance(answers, dict) or not answers or not set(answers) <= ids:
        raise ValueError("These answers don't belong to this review")
    if wrong := {k: v for k, v in answers.items() if v not in WORTH}:
        raise ValueError(f"Answers must be one of {', '.join(WORTH)}: {wrong}")
    report = {"answered": len(answers), "moments": len(ids), "rankings": {}, "sentences": {}}
    answers = {e["id"]: e["marked"] for e in key if "marked" in e} | answers
    names = SEARCHES if any("tried" in e for e in key) else RANKINGS
    marks = lambda ranking, story=None: [  # noqa: E731
        WORTH[answers[e["id"]]] for e in key
        if e["id"] in answers and ranking in e["found_by"] and story in (None, e["story"]) and WORTH[answers[e["id"]]] is not None
    ]
    mean = lambda values: sum(values) / len(values) if values else None  # noqa: E731
    for ranking in names:
        given = marks(ranking)
        useful = sum(m == 1 for m in given)
        report["rankings"][ranking] = {
            "marked": len(given), "score": mean(given), "useful": useful,
            "useful_range": interval(useful, len(given)) if given else None,
        }  # fmt: skip
    for story in dict.fromkeys(e["story"] for e in key):
        report["sentences"][story] = {r: mean(marks(r, story)) for r in names}
    report["decision"] = decide(report) if names is RANKINGS else decide_search(report, key)
    return report


def decide(report: dict) -> str:
    """The rules in tasks/todo.md, fixed before anyone marked anything."""
    if report["answered"] < report["moments"]:
        return "unfinished"
    a, b, c = (report["rankings"][r]["score"] for r in RANKINGS)
    if None in (a, b, c):
        return "unfinished"
    if max(a, b) < c + LEAD - 1e-9:
        return "rethink"
    both = [(s["embeddings"], s["distances"]) for s in report["sentences"].values() if None not in (s["embeddings"], s["distances"])]
    ahead = sum(x > y for x, y in both) > sum(x < y for x, y in both)
    return "embeddings" if a >= b + LEAD - 1e-9 and ahead else "distances"


def decide_search(report: dict, key: list[dict]) -> str:
    """Fixed before anyone marked these. A search that finds fewer than it may show gets nothing for the empty places."""
    top = config.load()["story"]["review_top"]
    for way, r in report["rankings"].items():
        r["places"] = top * len({e["story"] for e in key if way in e["tried"]})
        r["points"] = (r["score"] or 0) * r["marked"]
        r["share"] = r["points"] / r["places"] if r["places"] else None
    if report["answered"] < report["moments"]:
        return "unfinished"
    new, old = (report["rankings"][way]["share"] for way in ("read", "labels"))
    return "switch" if new >= old + LEAD - 1e-9 else "stay" if old >= new + LEAD - 1e-9 else "even"


MEANS = {
    "switch": "The new search is better on typed sentences. Make it the default.",
    "stay": "The old search is better on typed sentences. Keep it as the default.",
    "even": "Neither search is 10 points better. Read the comments before choosing.",
    "embeddings": "Rank with embeddings.", "distances": "Rank with distances, which are simpler.",
    "rethink": "The ranking didn't help enough over a random order. Rethink it before going on.",
    "unfinished": "Mark every moment before deciding.",
}  # fmt: skip


def grade(n: int | str | None, answers: Path) -> None:
    out = folder(n, "story_review")
    if not (out / "key.json").exists():
        raise SystemExit("Run ghostline story-review first")
    try:
        given = json.loads(answers.read_text(encoding="utf-8"))
        key = json.loads((out / "key.json").read_text(encoding="utf-8"))
        given_marks, comments, sentences = read_answers(given, key)
        report = compare(given_marks, key)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
    (out / "answers.json").write_text(json.dumps(given, indent=2), encoding="utf-8")
    (out / "scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    percent = lambda x: "-" if x is None else f"{x:.0%}"  # noqa: E731
    print(f"Marked {report['answered']} of {report['moments']}. Partly useful counts as half.")
    for name, r in report["rankings"].items():
        sure = f", useful {r['useful']} of {r['marked']} (likely {r['useful_range'][0]:.0%} to {r['useful_range'][1]:.0%})" if r["marked"] else ""
        places = f", {r['points']:g} points of {r['places']}" if "places" in r else ""
        print(f"  {name:<11}{percent(r['score']):>5}{sure}{places}")
    names = list(report["rankings"])
    print("By sentence: " + ", ".join(names))
    for name, r in report["sentences"].items():
        print(f"  {name:<26}" + "".join(f"{percent(r[x]):>6}" for x in names))
    print(MEANS[report["decision"]])
    for sentence in dict.fromkeys(e["sentence"] for e in key):
        said = [f"  {e['id']} ({given_marks.get(e['id'], 'not marked')}): {comments[e['id']]}" for e in key if e["sentence"] == sentence and e["id"] in comments]
        if said or sentence in sentences:
            print("\n".join([f"\nComments on \"{sentence}\"", *([f"  In all: {sentences[sentence]}"] if sentence in sentences else []), *said]))


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Is this what you searched for?</title>
<style>
*{box-sizing:border-box}
body{background:#10181e;color:#ebf1f4;font:16px/1.5 system-ui;margin:0 auto;padding:20px 16px;max-width:1120px}
main{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(280px,1fr);gap:28px}
canvas{width:100%;display:block;border-radius:12px;border:3px solid #2b3d47}
h1{font-size:23px;line-height:1.35;margin:4px 0 14px}h2{font-size:17px;margin:20px 0 4px}p{margin:6px 0}
ul{margin:4px 0;padding:0;list-style:none}li button{background:none;border:0;padding:2px 0;text-align:left}li.past{color:#8fa3ad}
button{background:#243740;color:inherit;border:1px solid #436272;border-radius:8px;padding:9px 14px;cursor:pointer;font:inherit}
button:hover{border-color:#89edcf}button[aria-pressed=true]{background:#29665b;border-color:#89edcf}button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #ffe190;outline-offset:2px}
.row{display:flex;align-items:center;gap:10px;margin:10px 0;flex-wrap:wrap}.row input{flex:1;min-width:120px}
textarea{display:block;width:100%;min-height:62px;resize:vertical;background:#18242c;color:inherit;border:1px solid #436272;border-radius:8px;padding:8px 10px;font:inherit}label{display:block;margin:12px 0 4px}
#answers{display:grid;grid-template-columns:1fr 1fr}#answers button{padding:14px 6px;font-weight:600}
.us{color:#5aa9ff}.them{color:#ff8a7f}.quiet{color:#b4c5ce;font-size:14px}#now{font-weight:600;font-size:18px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:3px 8px 3px 0;text-align:left;font-weight:400}
thead th{font-weight:600}tbody th{color:#b4c5ce}tbody tr{border-top:1px solid #243740}
@media(max-width:800px){main{display:block}}
</style>
<main><section>
<div class="row" style="justify-content:space-between;margin-top:0"><span id="now"></span><span id="gold"></span></div>
<canvas width="1000" height="1000" id="map" aria-label="Where every player is"></canvas>
<div class="row"><button id="play">Pause</button><input type="range" min="0" step="0.1" id="time" aria-label="Time"><button id="speed"></button></div>
<p><b class="us">Blue is us.</b> <b class="them">Red is the enemy.</b>
<span class="quiet">T top, J jungle, M mid, B bot, S support. A hollow circle is a position worked out between two sightings. A faint one is where they were last seen.</span></p>
<p class="quiet" id="missing"></p>
</section><section>
<p class="quiet" id="progress"></p>
<p>You searched for:</p>
<h1 id="sentence"></h1>
<label for="comment">What is right or wrong with this one? <span class="quiet">Optional. Write it before you mark, as marking opens the next one.</span></label>
<textarea id="comment" maxlength="2000"></textarea>
<h2>Would you want this result?</h2>
<div class="row" id="answers">
<button value="useful">Useful</button><button value="partly">Partly</button><button value="not">Not useful</button><button value="unsure">Can't tell</button></div>
<p><b>Useful:</b> this is the kind of play you meant.</p>
<p><b>Partly:</b> some of it fits, or it opens too early or too late.</p>
<p><b>Not useful:</b> you'd skip it.</p>
<p><b>Can't tell:</b> too few players are visible.</p>
<div class="row"><button id="prev">Previous</button><button id="next">Next</button><button id="blank">Next unmarked</button></div>
<label for="overall">Anything about all the results for this sentence? <span class="quiet">Optional</span></label>
<textarea id="overall" maxlength="2000"></textarea>
<h2>What happened</h2><ul id="events"></ul>
<h2>The game when this starts</h2>
<table><thead><tr><th></th><th class="us">Us</th><th class="them">Enemy</th></tr></thead><tbody id="state"></tbody></table>
<div class="row"><button id="save">Download answers</button></div>
<p class="quiet" id="status">Marks and comments are saved in this browser as you go. You can stop and come back.</p>
<p class="quiet">Keys: 1 useful, 2 partly, 3 not useful, 4 can't tell, arrows to move, space to play.</p>
</section></main>
<script type="application/json" id="moments">@DATA@</script>
<script>
const $=id=>document.getElementById(id), moments=JSON.parse($('moments').textContent), ground=@GROUND@, roles=@ROLES@;
const SIZE=1000, ctx=$('map').getContext('2d'), key='story-@KEY@', speeds=[2,4,8,16], unit=SIZE/2/ground.size;
let answers={}, comments={}, sentences={}, index=0, t=0, playing=true, last=null, speed=1;
try{({marks:answers={},comments={},sentences={}}=JSON.parse(localStorage.getItem(key))||{})}catch{}
const all=()=>({marks:answers,comments,sentences});
const px=p=>[SIZE/2+p[0]*unit, SIZE/2-p[1]*unit], end=()=>moments[index].frames.length-1;
function path(points,color,width){
  ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(...px(p)):ctx.moveTo(...px(p)));
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineJoin=ctx.lineCap='round';ctx.stroke();
}
function dot(p,r,fill,stroke,width){
  ctx.beginPath();ctx.arc(...px(p),r,0,7);if(fill){ctx.fillStyle=fill;ctx.fill()}
  if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke()}
}
// Where a player is at a time between two seconds. Null when not seen, and no gliding over a gap.
function at(m,i,when){
  const a=Math.floor(when),f=when-a,p=m.frames[a][i],q=f?m.frames[a+1][i]:null;
  return p&&q&&q[3]?[p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f,q[2]]:p;
}
const time=s=>Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
function draw(){
  const m=moments[index], frame=Math.floor(t);
  ctx.fillStyle='#1d2a24';ctx.fillRect(0,0,SIZE,SIZE);
  path(ground.river,'#24475a',1200*unit);ground.lanes.forEach(l=>path(l,'#33463c',640*unit));
  ground.pits.forEach(p=>dot(p,600*unit,'#2c5a72','#4b7d99',2));
  ground.towers.forEach(p=>{const [x,y]=px(p);ctx.fillStyle='#8a9a92';ctx.fillRect(x-5,y-5,10,10)});
  ctx.textAlign='center';ctx.textBaseline='middle';
  const hidden=[];
  for(let i=9;i>=0;i--){
    const us=i<5,color=us?'#5aa9ff':'#ff6b5e',name=(us?'our ':'enemy ')+roles[i%5];
    for(let s=Math.max(0,frame-12);s<t;s++){
      const a=m.frames[s][i],b=at(m,i,Math.min(s+1,t)),q=m.frames[s+1]&&m.frames[s+1][i];
      if(a&&b&&q&&q[3])path([a,b],color+'88',4);
    }
    const p=at(m,i,t);
    if(!p){
      if(m.dead[frame].includes(i))continue;
      hidden.push(name);
      let s=frame;while(s>=0&&frame-s<=20&&!m.frames[s][i]&&!m.dead[s].includes(i))s--;
      if(s>=0&&frame-s<=20&&m.frames[s][i]){  // where they were last seen, fading
        const [x,y]=px(m.frames[s][i]);ctx.globalAlpha=.55-.02*(frame-s);
        dot(m.frames[s][i],15,null,color,2);ctx.fillStyle=color;ctx.font='600 16px system-ui';ctx.fillText('TJMBS'[i%5],x,y+1);ctx.globalAlpha=1;
      }
      continue;
    }
    const [x,y]=px(p);
    dot(p,15,p[2]===1?color:'#1d2a24',p[2]===1?'#10181e':color,3);
    ctx.fillStyle=p[2]===1?'#10181e':color;ctx.font='700 17px system-ui';ctx.fillText('TJMBS'[i%5],x,y+1);
  }
  $('time').value=t;$('now').textContent=time(m.start+frame);
  const dead=m.dead[frame].map(i=>(i<5?'our ':'enemy ')+roles[i%5]);
  $('missing').textContent=[['Dead',dead],['Not seen',hidden]].filter(x=>x[1].length).map(x=>x[0]+': '+x[1].join(', ')).join(' · ')||'Everyone is on the map.';
  [...$('events').children].forEach((li,i)=>li.className=m.events[i]&&m.events[i][0]>m.start+t?'':'past');
}
function about(m){
  const s=m.state,g=s.gold;
  $('gold').textContent=g===null?'Gold unknown':g===0?'Gold even':'We are '+Math.abs(g).toLocaleString('en')+' gold '+(g>0?'ahead':'behind')+' at the start';
  const lines=[['Players alive',s.alive],['Kills',s.kills],['Towers destroyed, still down',s.towers],['Drakes',s.drakes],['Barons',s.barons]];
  $('state').replaceChildren(...[...lines.map(([n,v])=>[n,...v]),...roles.map((r,i)=>[r[0].toUpperCase()+r.slice(1),m.champions[i],m.champions[i+5]])].map(cells=>{
    const tr=document.createElement('tr');
    cells.forEach((text,i)=>{const cell=document.createElement(i?'td':'th');cell.textContent=text??'unknown';tr.append(cell)});return tr}));
  $('events').replaceChildren(...(m.events.length?m.events:[[null,'No deaths or takes']]).map(([s,text])=>{
    const li=document.createElement('li');
    if(s===null){li.textContent=text;return li}
    const b=document.createElement('button');b.textContent=time(s)+' · '+text;b.onclick=()=>{t=Math.max(0,s-m.start-3);draw();label()};li.append(b);return li}));
}
function step(now){
  if(playing){
    if(last!==null)t=Math.min(end(),t+(now-last)/1000*speeds[speed]);
    if(t>=end())playing=false;
    draw();label();
  }
  last=now;requestAnimationFrame(step);
}
function label(){$('play').textContent=playing?'Pause':t>=end()?'Replay':'Play'}
function toggle(){if(!playing&&t>=end())t=0;playing=!playing;label()}
function show(i){
  index=i;t=0;playing=true;last=null;
  const m=moments[i],done=moments.filter(x=>answers[x.id]).length,same=moments.filter(x=>x.sentence===m.sentence);
  $('time').max=end();about(m);$('sentence').textContent='“'+m.sentence+'”';
  $('progress').textContent='Result '+(same.indexOf(m)+1)+' of '+same.length+' for this sentence · '+done+' of '+moments.length+' marked in all';
  for(const b of $('answers').children)b.setAttribute('aria-pressed',answers[m.id]===b.value);
  $('prev').disabled=!i;$('next').disabled=i===moments.length-1;$('blank').disabled=done===moments.length;$('comment').value=comments[m.id]||'';$('overall').value=sentences[m.sentence]||'';
  $('save').disabled=!done&&!Object.keys(comments).length&&!Object.keys(sentences).length;
  if(done===moments.length)$('status').textContent='All marked. Download the answers.';
  draw();label();
}
function store(){
  try{localStorage.setItem(key,JSON.stringify(all()))}
  catch{$('status').textContent='This browser can\\'t save. Download the answers before you close the page.'}
}
function write(box,into,name){  // an emptied box is no comment
  const text=box.value.trim();if(text)into[name]=text;else delete into[name];
  $('save').disabled=false;store();
}
function answer(value){
  answers[moments[index].id]=value;store();
  show(Math.min(index+1,moments.length-1));
}
$('answers').onclick=e=>{if(e.target.value){answer(e.target.value);e.target.blur()}};
$('comment').oninput=e=>write(e.target,comments,moments[index].id);
$('overall').oninput=e=>write(e.target,sentences,moments[index].sentence);
$('time').oninput=()=>{playing=false;t=Number($('time').value);draw();label()};
$('play').onclick=toggle;
$('speed').onclick=()=>{speed=(speed+1)%speeds.length;$('speed').textContent=speeds[speed]+'× speed'};
$('prev').onclick=()=>show(index-1);$('next').onclick=()=>show(index+1);
$('blank').onclick=()=>show(moments.findIndex(m=>!answers[m.id]));
$('save').onclick=()=>{
  const link=document.createElement('a');
  link.href='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(all(),null,2));
  link.download='story_answers.json';link.click();
};
onkeydown=e=>{
  if(e.ctrlKey||e.metaKey||e.altKey||e.target.tagName==='TEXTAREA')return;
  const pick={1:'useful',2:'partly',3:'not',4:'unsure'}[e.key];
  if(pick&&!e.repeat)answer(pick);
  else if(e.target.id==='time')return;
  else if(e.key==='ArrowLeft'&&index)show(index-1);
  else if(e.key==='ArrowRight'&&index<moments.length-1)show(index+1);
  else if(e.key===' '&&e.target.tagName!=='BUTTON'){e.preventDefault();toggle()}
};
$('speed').textContent=speeds[speed]+'× speed';
show(Math.max(0,moments.findIndex(m=>!answers[m.id])));requestAnimationFrame(step);
</script></html>"""
