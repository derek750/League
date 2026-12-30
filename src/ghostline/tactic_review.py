"""Check by eye whether the back-offs we find look like one. A local page, then a score.

Back-offs are mixed with other contests and the page never says which is which, so
nobody can tell what the rule said. Keep the page and the answers on this computer.
"""

import hashlib
import json
from math import sqrt
from pathlib import Path

import numpy as np
import polars as pl

from ghostline import config, gamestate
from ghostline.behaviour_review import clip
from ghostline.geometry import from_uv, mirror_uv, to_uv
from ghostline.render import PITS, TOWERS
from ghostline.roles import ROLES
from ghostline.tactic_facts import PLACES, _events
from ghostline.tactics import YES
from ghostline.windows import Timeline, folder

BEFORE = 10  # seconds shown before the part to judge
# "ongoing" is a clear view of something undecided. "unsure" is not being able to tell what happened.
ANSWERS = ("yes", "no", "ongoing", "unsure")
RECENT_S = 180  # a Baron or Elder this recent is worth mentioning
# The browser finds saved answers by these fields. Showing more about a moment must not lose them.
IDENTITY = ("id", "place", "frames", "dead", "timer", "events")
LANES = [[(0.1, 0.1), (0.9, 0.9)], [(0.1, 0.1), (0.08, 0.92), (0.9, 0.92)], [(0.1, 0.1), (0.92, 0.08), (0.9, 0.9)]]


def sample(index: pl.DataFrame, back_offs: int, others: int, seed: int) -> pl.DataFrame:
    """Random back-offs, and random contests that aren't one. One moment per validation game."""
    rng = np.random.default_rng(seed)
    pool = index.filter(
        pl.col("split") == "validation", pl.col("phase_s") >= BEFORE, pl.col("is_contest") == YES,
        pl.col("pit_known") >= 3, pl.col("enemy_known") >= 3,
    )  # fmt: skip
    flag = pl.col("is_back_off") == YES
    picks, used = [], set()
    for rule, size in ((True, back_offs), (False, others)):
        rows = pool.filter(flag if rule else ~flag)
        for i in rng.permutation(len(rows)):
            if size == 0:
                break
            row = rows.row(int(i), named=True)
            if row["game_id"] not in used:
                used.add(row["game_id"])
                picks.append({k: row[k] for k in ("game_id", "place", "side", "phase_s", "row")} | {"back_off": rule})
                size -= 1
    if not picks:
        raise SystemExit("No contests to review in the validation games")
    order = rng.permutation(len(picks))
    return pl.DataFrame([{"id": f"m{n:02}"} | picks[i] for n, i in enumerate(order, 1)])


def situation(state: gamestate.Situations, row: int, side: int) -> dict:
    """The game at one second, our team first in every pair. None where the feed doesn't say."""
    now, pair = state.read(row), lambda x: [None if v == gamestate.UNKNOWN else int(v) for v in (x[side], x[1 - side])]
    kill, start = gamestate.TAKEN.index("kill"), row - int(state.second[row])
    recent = []
    for name, count in (("Baron", state.barons), ("Elder", state.elders)):
        first = max(start, row - RECENT_S)
        for who, team in enumerate((side, 1 - side)):
            if len(gained := np.flatnonzero(np.diff(count[first : row + 1, team]) > 0)):
                recent.append([who, name, row - first - 1 - int(gained[-1])])
    return {
        "clock": int(state.second[row]),
        "gold": None if now["gold"] is None else now["gold"] * (1 if side == 0 else -1),
        "alive": pair(now["alive"]),
        "kills": pair(state.taken[row, kill] - state.taken[start, kill]),  # the count runs on over all games
        # A side's own fallen buildings are counted, so what we took is what they lost.
        "towers": pair(now["towers"])[::-1], "inhibitors": pair(now["inhibitors"])[::-1],
        "drakes": pair(now["drakes"]), "elders": pair(now["elders"]), "barons": pair(now["barons"]),
        "heralds": pair(now["heralds"]), "grubs": pair(now["grubs"]), "recent": recent,
        "monsters": [[m, gamestate.STATUS[now[m]] if now[m] >= 0 else None, now[f"{m}_in"]] for m in ("dragon", "baron")],
    }  # fmt: skip


def moment(pick: dict, timeline: Timeline, state: gamestate.Situations, acts: pl.DataFrame, champions: list[str | None]) -> dict:
    """What the page may show: movement, the game's state, and what happened. Never team or player names or our label.

    The state is from the start of the part to judge, so it can't hint at how that part ends.
    """
    c, side, start = config.load(), pick["side"], pick["row"] - BEFORE
    seconds = BEFORE + c["behaviour"]["phase_s"]
    rows, slots = slice(start, start + seconds + 1), (np.arange(10) + side * 5) % 10
    monster, taken = gamestate.MONSTERS.index(pick["place"]), gamestate.TAKEN.index(pick["place"])
    acts = acts.filter(pl.col("row").is_between(start, start + seconds))

    def told(kind: str, what: str) -> list[tuple[int, str]]:
        return [
            (row - pick["row"], f"{'Our' if slot // 5 == side else 'Enemy'} {ROLES[slot % 5]} {what}")
            for row, slot in acts.filter(kind=kind).select("row", "slot").iter_rows()
        ]

    events = told("kill", "died")
    casts = {}  # some ultimates are cast again within seconds
    for second, text in sorted(told("ultimate", "used their ultimate")):
        casts.setdefault(text, second)
    for team, who in ((side, "We"), (1 - side, "They")):
        gained = np.flatnonzero(np.diff(state.taken[rows, taken, team].astype(int)) > 0)
        events += [(int(t) + 1 - BEFORE, f"{who} took {pick['place'].capitalize()}") for t in gained]
    up = state.status[rows, monster] == gamestate.ALIVE
    return {
        "id": pick["id"], "place": pick["place"],
        "frames": clip(timeline, start, side, tuple(c["approaches"][PLACES[pick["place"]]]), seconds),
        "dead": [np.flatnonzero(~alive).tolist() for alive in timeline.alive[rows][:, slots]],
        "timer": [0 if here else int(t) for here, t in zip(up, state.timer[rows, monster])],
        "events": sorted(events), "ultimates": [(second, text) for text, second in casts.items()],
        "state": situation(state, pick["row"], side), "champions": [champions[s] for s in slots],
    }  # fmt: skip


def _ground() -> dict:
    """The drawn map around each pit, in the same units as the players."""
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    out = {}
    for place, key in PLACES.items():
        pit = config.load()["approaches"][key]
        near = lambda spots: [[round((u - pit[0]) * scale), round((v - pit[1]) * scale)] for u, v in spots]  # noqa: E731
        blue = [to_uv(*t) for t in TOWERS]
        out[place] = {
            "lanes": [near(lane) for lane in LANES], "river": near([(0.1, 0.9), (0.9, 0.1)]),
            "pits": near([to_uv(*spot) for spot in PITS.values()]),
            "towers": near([*blue, *(mirror_uv(*t) for t in blue)]),
        }  # fmt: skip
    return out


def write_page(path: Path, moments: list[dict]) -> None:
    dump = lambda x: json.dumps(x, separators=(",", ":")).replace("<", r"\u003c")  # noqa: E731
    data = dump(moments)
    key = hashlib.sha256(dump([{k: m[k] for k in IDENTITY} for m in moments]).encode()).hexdigest()[:16]
    page = PAGE.replace("@KEY@", key).replace("@BEFORE@", str(BEFORE)).replace("@ROLES@", dump(ROLES))
    path.write_text(page.replace("@GROUND@", dump(_ground())).replace("@DATA@", data), encoding="utf-8")


def _champions(clean: Path, games: list[str]) -> dict[str, list[str | None]]:
    """Each game's ten champions, blue first, in role order."""
    out = {g: [None] * 10 for g in games}
    people = pl.scan_parquet(clean / "participants.parquet").filter(pl.col("game_id").is_in(games))
    for game, side, role, champion in people.select("game_id", "side", "role", "champion").collect().iter_rows():
        out[game][ROLES.index(role) + 5 * (side == "red")] = champion
    return out


def pack(n: int | str | None) -> None:
    built = folder(n, "tactics") / "sequence.parquet"
    if not built.exists():
        raise SystemExit("Run ghostline tactics first")
    c, out, data = config.load(), folder(n, "tactic_review"), folder(n, "windows")
    out.mkdir(parents=True, exist_ok=True)
    picks = sample(pl.read_parquet(built), c["tactics"]["review_back_offs"], c["tactics"]["review_others"], c["seed"])
    key = out / "key.parquet"
    if key.exists() and not pl.read_parquet(key).equals(picks):
        raise SystemExit(f"The tactics changed since {out} was made. Score its answers, then move that folder away to start again.")
    games = pl.read_parquet(data / "games.parquet")
    acts, champions = _events(folder(n, "clean"), games), _champions(folder(n, "clean"), picks["game_id"].to_list())
    timeline, state = Timeline.load(data), gamestate.Situations.load(data)
    moments = [moment(p, timeline, state, acts, champions[p["game_id"]]) for p in picks.iter_rows(named=True)]
    write_page(out / "index.html", moments)
    picks.write_parquet(key)
    print(f"{len(picks)} moments. Open {out / 'index.html'} in a browser on this computer.")


def interval(yes: int, total: int) -> tuple[float, float]:
    """Wilson's 95% range for a share, which also behaves with few answers."""
    z, p = 1.96, yes / total
    middle, half = p + z * z / (2 * total), z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (middle - half) / (1 + z * z / total), (middle + half) / (1 + z * z / total)


def compare(answers: dict, key: pl.DataFrame) -> dict:
    ids = key["id"].to_list()
    if not isinstance(answers, dict) or not answers or not set(answers) <= set(ids):
        raise ValueError("These answers don't belong to this review")
    if wrong := {k: v for k, v in answers.items() if v not in ANSWERS}:
        raise ValueError(f"Answers must be one of {', '.join(ANSWERS)}: {wrong}")
    report = {"answered": len(answers), "moments": len(ids)}
    for name, rule in (("back_offs", True), ("others", False)):
        given = {i: answers[i] for i in key.filter(back_off=rule)["id"] if i in answers}
        count = {a: list(given.values()).count(a) for a in ANSWERS}
        decided = count["yes"] + count["no"]
        report[name] = count | {
            "share_yes": count["yes"] / decided if decided else None,
            "range": interval(count["yes"], decided) if decided else None,
            "disagree": [i for i, a in given.items() if a == ("no" if rule else "yes")],
        }
    return report


def grade(n: int | str | None, answers: Path) -> None:
    out = folder(n, "tactic_review")
    if not (out / "key.parquet").exists():
        raise SystemExit("Run ghostline tactic-review first")
    given = json.loads(answers.read_text(encoding="utf-8"))
    report = compare(given, pl.read_parquet(out / "key.parquet"))
    (out / "answers.json").write_text(json.dumps(given, indent=2), encoding="utf-8")
    (out / "scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Answered {report['answered']} of {report['moments']}")
    for name, title in (("back_offs", "Moments the rule calls a back-off"), ("others", "Other contests")):
        r = report[name]
        print(f"{title}: {r['yes']} yes, {r['no']} no, {r['ongoing']} still going, {r['unsure']} unsure")
        if r["range"]:
            print(f"  yes in {r['share_yes']:.0%} of the decided ones (likely between {r['range'][0]:.0%} and {r['range'][1]:.0%})")
        if r["disagree"]:
            print("  you disagreed with the rule on", ", ".join(str(int(i[1:])) for i in r["disagree"]))


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Did we back off?</title>
<style>
*{box-sizing:border-box}
body{background:#10181e;color:#ebf1f4;font:16px/1.5 system-ui;margin:0 auto;padding:20px 16px;max-width:1080px}
main{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(280px,1fr);gap:28px}
canvas{width:100%;display:block;border-radius:12px;border:3px solid #2b3d47}canvas.judge{border-color:#ffe190}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:20px 0 4px}p{margin:6px 0}ul{margin:4px 0;padding-left:20px}
button{background:#243740;color:inherit;border:1px solid #436272;border-radius:8px;padding:9px 14px;cursor:pointer;font:inherit}
button:hover{border-color:#89edcf}button[aria-pressed=true]{background:#29665b;border-color:#89edcf}button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #ffe190;outline-offset:2px}
.row{display:flex;align-items:center;gap:10px;margin:10px 0;flex-wrap:wrap}.row input{flex:1;min-width:120px}
#answers button{flex:1;padding:14px 6px;font-weight:600;white-space:nowrap}
.us{color:#5aa9ff}.them{color:#ff8a7f}.quiet{color:#b4c5ce;font-size:14px}#now{font-weight:600}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:3px 8px 3px 0;text-align:left;font-weight:400}
thead th{font-weight:600}tbody th{color:#b4c5ce}tbody tr{border-top:1px solid #243740}#gold{font-size:18px;font-weight:600}
@media(max-width:800px){main{display:block}}
</style>
<main><section>
<div class="row" style="justify-content:space-between;margin-top:0"><span id="now"></span><span id="objective"></span></div>
<canvas width="1000" height="1000" id="map" aria-label="Player movement around the pit"></canvas>
<div class="row"><button id="play">Pause</button><input type="range" min="-@BEFORE@" max="10" step="0.1" id="time" aria-label="Second">
<button id="speed"></button><button id="closer" aria-label="Zoom in">+</button><button id="wider" aria-label="Zoom out">−</button></div>
<p><b class="us">Blue is us.</b> <b class="them">Red is the enemy.</b>
<span class="quiet">T top, J jungle, M mid, B bot, S support. A hollow circle is a position worked out between two sightings.</span></p>
<p class="quiet" id="missing"></p>
<h2>What happened</h2><ul id="events"></ul>
</section><section>
<h1 id="heading"></h1>
<p class="quiet" id="progress"></p>
<h2>Did we back off from <span id="pit"></span>?</h2>
<p>Judge the 10 seconds with the yellow border. The 10 before are only there to show what led up to it.</p>
<div class="row" id="answers">
<button value="yes">Yes</button><button value="no">No</button><button value="ongoing">Still going</button><button value="unsure">Unsure</button></div>
<p><b>Yes:</b> most of us chose to give ground to the enemy.</p>
<p><b>No:</b> we held, set up, went in or split up. Also no if we left because someone had just died, or because we had just taken it.</p>
<p><b>Still going:</b> the fight or standoff isn't settled when the 10 seconds end, so it's too early to call.</p>
<p><b>Unsure:</b> you can't tell what happened, for example because too few players are visible.</p>
<div class="row"><button id="prev">Previous</button><button id="next">Next</button><button id="blank">Next unanswered</button></div>
<h2>The game when the 10 seconds start</h2>
<p id="gold"></p><p id="extra"></p>
<table><thead><tr><th></th><th class="us">Us</th><th class="them">Enemy</th></tr></thead><tbody id="state"></tbody></table>
<div class="row"><button id="save">Download answers</button></div>
<p class="quiet" id="status">Answers are saved in this browser as you go. You can stop and come back, and download at any point.</p>
<p class="quiet">Keys: Y, N, S (still going), U to answer, arrows to move, space to play.</p>
</section></main>
<script type="application/json" id="moments">@DATA@</script>
<script>
const $=id=>document.getElementById(id), moments=JSON.parse($('moments').textContent), ground=@GROUND@, roles=@ROLES@;
const BEFORE=@BEFORE@, END=10, SIZE=1000, ctx=$('map').getContext('2d'), key='back-off-@KEY@', speeds=[1,2,4], views=[2500,4500,9000];
let answers={}, index=0, t=-BEFORE, playing=true, last=null, speed=1, view=1;
try{answers=JSON.parse(localStorage.getItem(key))||{}}catch{}
const px=p=>[SIZE/2+p[0]*SIZE/2/views[view], SIZE/2-p[1]*SIZE/2/views[view]];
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
  const a=Math.floor(when),f=when-a,p=m.frames[a+BEFORE][i],q=f?m.frames[a+BEFORE+1][i]:null;
  return p&&q&&q[3]?[p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f,q[2]]:p;
}
function draw(){
  const m=moments[index], g=ground[m.place], unit=SIZE/2/views[view], judged=t>=0;
  ctx.fillStyle='#1d2a24';ctx.fillRect(0,0,SIZE,SIZE);
  path(g.river,'#24475a',1200*unit);g.lanes.forEach(l=>path(l,'#33463c',640*unit));
  g.pits.forEach(p=>dot(p,600*unit,'#2c5a72','#4b7d99',3));
  g.towers.forEach(p=>{const [x,y]=px(p);ctx.fillStyle='#8a9a92';ctx.fillRect(x-7,y-7,14,14)});
  ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='600 20px system-ui';ctx.fillStyle='#cfe6f1';
  ctx.fillText(m.place==='dragon'?'Dragon':'Baron',SIZE/2,SIZE/2);
  const hidden=[],off=[],frame=Math.min(Math.floor(t),END)+BEFORE;
  for(let i=9;i>=0;i--){
    const us=i<5,color=us?'#5aa9ff':'#ff6b5e',name=(us?'our ':'enemy ')+roles[i%5];
    for(let s=-BEFORE;s<t;s++){
      const a=m.frames[s+BEFORE][i],b=at(m,i,Math.min(s+1,t)),q=m.frames[s+BEFORE+1][i];
      if(a&&b&&q&&q[3])path([a,b],color+(s>=0?'dd':'44'),s>=0?6:4);
    }
    const p=at(m,i,t);
    if(!p){if(!m.dead[frame].includes(i))hidden.push(name);continue}
    const [x,y]=px(p);
    if(x<0||y<0||x>SIZE||y>SIZE){off.push(name);continue}
    dot(p,17,p[2]===1?color:'#1d2a24',p[2]===1?'#10181e':color,4);
    ctx.fillStyle=p[2]===1?'#10181e':color;ctx.font='700 18px system-ui';ctx.fillText('TJMBS'[i%5],x,y+1);
  }
  const clock=(t<0?'−':'+')+Math.abs(Math.trunc(t))+' s', wait=m.timer[frame], dead=m.dead[frame].map(i=>(i<5?'our ':'enemy ')+roles[i%5]);
  $('map').className=judged?'judge':'';$('time').value=t;
  $('now').textContent=clock+(judged?' · Judge this part':' · Before');
  $('objective').textContent=(m.place==='dragon'?'Dragon':'Baron')+(wait?' in '+wait+' s':' is up');
  $('missing').textContent=[['Dead',dead],['Not seen',hidden],['Off this view',off]].filter(x=>x[1].length).map(x=>x[0]+': '+x[1].join(', ')).join(' · ')||'Everyone is on the map.';
}
const time=s=>Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
function rows(list){
  return list.map(cells=>{
    const tr=document.createElement('tr');
    cells.forEach((text,i)=>{const cell=document.createElement(i?'td':'th');cell.textContent=text??'unknown';tr.append(cell)});
    return tr;
  });
}
function about(m){
  const s=m.state, g=s.gold, monster=x=>x==='dragon'?'Dragon':'Baron';
  $('gold').textContent=time(s.clock)+' · '+(g===null?'Gold unknown':g===0?'Gold even':Math.abs(g).toLocaleString('en')+' gold '+(g>0?'ahead':'behind'));
  $('gold').className=g>0?'us':g<0?'them':'';
  $('extra').textContent=[
    ...s.monsters.filter(x=>x[0]!==m.place).map(([name,status,wait])=>monster(name)+(status==='alive'?' is up':status==='upcoming'&&wait>=0?' in '+time(wait):status==='gone'?' is gone':': unknown')),
    ...s.recent.map(([who,name,ago])=>(who?'They':'We')+' took '+name+' '+time(ago)+' ago')].join(' · ');
  const lines=[['Players alive',s.alive],['Kills',s.kills],['Towers destroyed, still down',s.towers],['Drakes',s.drakes],['Barons',s.barons],
    ['Inhibitors destroyed, still down',s.inhibitors],['Elders',s.elders],['Heralds',s.heralds],['Grubs',s.grubs]];
  const always=6, shown=lines.filter(([,v],i)=>i<always||v.some(x=>x));
  $('state').replaceChildren(...rows([...shown.map(([name,v])=>[name,...v]),
    ...roles.map((r,i)=>[r[0].toUpperCase()+r.slice(1),m.champions[i],m.champions[i+5]])]));
}
function step(now){
  if(playing){
    if(last!==null)t=Math.min(END,t+(now-last)/1000*speeds[speed]);
    if(t>=END)playing=false;
    draw();label();
  }
  last=now;requestAnimationFrame(step);
}
function label(){$('play').textContent=playing?'Pause':t>=END?'Replay':'Play'}
function toggle(){if(!playing&&t>=END)t=-BEFORE;playing=!playing;label()}
function show(i){
  index=i;t=-BEFORE;playing=true;last=null;
  const m=moments[i],done=moments.filter(x=>answers[x.id]).length,did=[...m.events,...m.ultimates].sort((a,b)=>a[0]-b[0]);
  about(m);
  $('heading').textContent='Moment '+(i+1)+' of '+moments.length;$('pit').textContent=m.place==='dragon'?'dragon':'Baron';
  $('progress').textContent=done+' answered';
  $('events').replaceChildren(...(did.length?did:[[null,'No deaths, ultimates or takes']]).map(([s,text])=>{
    const li=document.createElement('li');li.textContent=(s===null?'':(s<0?'−':'+')+Math.abs(s)+' s: ')+text;return li}));
  for(const b of $('answers').children)b.setAttribute('aria-pressed',answers[m.id]===b.value);
  $('prev').disabled=!i;$('next').disabled=i===moments.length-1;$('blank').disabled=done===moments.length;$('save').disabled=!done;
  if(done===moments.length)$('status').textContent='All answered. Download the answers.';
  draw();label();
}
function answer(value){
  answers[moments[index].id]=value;
  try{localStorage.setItem(key,JSON.stringify(answers))}
  catch{$('status').textContent='This browser can\\'t save. Download the answers before you close the page.'}
  show(Math.min(index+1,moments.length-1));
}
$('answers').onclick=e=>{if(e.target.value){answer(e.target.value);e.target.blur()}};
$('time').oninput=()=>{playing=false;t=Number($('time').value);draw();label()};
$('play').onclick=toggle;
$('speed').onclick=()=>{speed=(speed+1)%speeds.length;$('speed').textContent=speeds[speed]+'× speed'};
function zoom(by){view+=by;$('closer').disabled=!view;$('wider').disabled=view===views.length-1;draw()}
$('closer').onclick=()=>zoom(-1);$('wider').onclick=()=>zoom(1);
$('prev').onclick=()=>show(index-1);$('next').onclick=()=>show(index+1);
$('blank').onclick=()=>show(moments.findIndex(m=>!answers[m.id]));
$('save').onclick=()=>{
  const link=document.createElement('a');
  link.href='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(answers,null,2));
  link.download='back_off_answers.json';link.click();
};
onkeydown=e=>{
  if(e.ctrlKey||e.metaKey||e.altKey)return;
  const pick={y:'yes',n:'no',s:'ongoing',u:'unsure'}[e.key.toLowerCase()];
  if(pick&&!e.repeat)answer(pick);
  else if(e.target.id==='time')return;
  else if(e.key==='ArrowLeft'&&index)show(index-1);
  else if(e.key==='ArrowRight'&&index<moments.length-1)show(index+1);
  else if(e.key===' '&&e.target.tagName!=='BUTTON'){e.preventDefault();toggle()}
};
$('speed').textContent=speeds[speed]+'× speed';
show(Math.max(0,moments.findIndex(m=>!answers[m.id])));requestAnimationFrame(step);
</script></html>"""
