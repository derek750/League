"""Standalone review of anonymous 30-second plays, ten seconds at a time."""

import hashlib
import json
from pathlib import Path

import numpy as np

from ghostline import config
from ghostline.geometry import from_uv
from ghostline.windows import MISSING, Timeline


def clip(timeline: Timeline, row: int, side: int, pit: tuple | None = None, seconds: int = 30) -> list:
    """Emit only visible points in pit-relative units, our five players first. The pit is dragon's by default."""
    if row < 0 or row + seconds >= len(timeline.state) or side not in (0, 1):
        raise ValueError("Invalid review window")
    c = config.load()
    slots = (np.arange(10) + side * 5) % 10
    rows = slice(row, row + seconds + 1)
    state = timeline.state[rows, slots]
    visible = (state != MISSING) & timeline.alive[rows, slots]
    scale = from_uv(1, 0)[0] - from_uv(0, 0)[0]
    xy = (timeline.uv[rows, slots] - (pit or c["approaches"]["pit"])) * scale
    limit = c["clean"]["jump_speed"] + c["clean"]["jump_slack"]
    linked = np.zeros_like(visible)
    linked[1:] = visible[:-1] & visible[1:] & (np.linalg.norm(np.diff(xy, axis=0), axis=-1) <= limit)
    points = np.dstack((np.rint(xy), state, linked)).astype(int).tolist()
    return [[p if seen else None for p, seen in zip(frame, mask)] for frame, mask in zip(points, visible)]


def write_page(path: Path, timeline: Timeline, rows: list[int], sides: list[int], ids: list[str],
               usable: np.ndarray | None = None) -> None:
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Review needs unique IDs and at least one play")
    plays = [[key, clip(timeline, r, s)] for key, r, s in zip(ids, rows, sides, strict=True)]
    data = json.dumps(plays, separators=(",", ":")).replace("<", r"\u003c")
    if usable is None:
        usable = np.ones((len(ids), 3), dtype=bool)
    if usable.shape != (len(ids), 3) or not usable.any(1).all():
        raise ValueError("Each play needs at least one reviewable phase")
    order = json.dumps(np.flatnonzero(usable).tolist())
    key = hashlib.sha256((data + order).encode()).hexdigest()[:16]
    path.write_text(PAGE.replace("@KEY@", key).replace("@ORDER@", order).replace("@DATA@", data), encoding="utf-8")


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dragon movement review</title>
<style>
body{background:#10181e;color:#ebf1f4;font:16px/1.45 system-ui;margin:3vh auto;padding:0 16px;max-width:1020px}
main{display:grid;grid-template-columns:1.3fr 1fr;gap:26px}canvas, input{width:100%}
canvas{background:#17262f;border-radius:14px}h1{font-size:22px;margin:0 0 10px}
button{background:#243740;color:inherit;border:1px solid #436272;border-radius:8px;padding:9px;cursor:pointer;font:inherit}
button:hover,button[aria-pressed=true]{background:#29665b;border-color:#89edcf}button:disabled{opacity:.45}
#choices button{width:100%;text-align:left;margin:3px 0}b{color:#79efe2}strong{color:#ffb577}
small{display:block;color:#c1d1da;margin:8px 0}.row{display:flex;align-items:center;gap:10px;margin:10px 0}
@media(max-width:740px){main{display:block}}
</style>
<main><section>
<h1 id="heading"></h1>
<canvas width="700" height="700" id="map" aria-label="Movement relative to dragon"></canvas>
<div class="row"><button id="play">Play</button><input type="range" min="0" max="10" id="time" aria-label="Second">
<output id="clock"></output><button id="zoom">Wider</button></div>
<b>Us 1–5</b> &nbsp; <strong>Enemy 1–5</strong> &nbsp; ● Observed &nbsp; ○ Interpolated
<small id="absent"></small><small id="outside"></small>
</section><section>
<h1>What did our team do?</h1>
Judge the selected ten seconds around dragon. The rings are 1,000 units apart.
Missing players and broken trails are never evidence of leaving.
<div id="choices">
<button value="hold">Hold · Most stayed near the pit.</button>
<button value="turn">Turn · Most moved out towards enemies.</button>
<button value="back_off">Back off · Most moved out away from enemies.</button>
<button value="split">Split · At least two stayed and two left.</button>
<button value="unclear">Unclear · Too little movement was visible to tell.</button>
<button value="other">Other · Visible movement fits none of these.</button>
</div>
<small>Choose split first if it applies. Select a label to advance. Go back to revise.</small>
<div class="row"><button id="prev">Previous</button><button id="next">Next</button><button id="skip">Next blank</button></div>
<p id="progress"></p><button id="save">Download answers</button>
<small id="status">Choices saved in this browser. Keep this page and the answers local.</small>
</section></main>
<script type="application/json" id="clips">@DATA@</script>
<script>
const $=id=>document.getElementById(id), clips=JSON.parse($('clips').textContent);
const ctx=$('map').getContext('2d'), key='dragon-@KEY@', order=@ORDER@, total=order.length;
let answers=Array(total).fill(null), index=0, timer, scale=0.06;
try { answers=JSON.parse(localStorage.getItem(key)) || answers; } catch {}
function circle(x,y,r,color,fill) {
  ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2);
  if(fill){ctx.fillStyle=fill;ctx.fill()}
  ctx.strokeStyle=color;ctx.stroke();
}
function draw(){
  const phase=order[index], frames=clips[Math.floor(phase/3)][1], start=phase%3*10, end=start+Number($('time').value);
  const absent=[],outside=[];
  $('clock').textContent=end+'s';
  ctx.clearRect(0,0,700,700);ctx.lineWidth=1;ctx.textAlign='center';ctx.font='bold 16px system-ui';
  for(let r=1000;r*scale<350;r+=1000) circle(350,350,r*scale,'#35515d');
  circle(350,350,6,'#ffe190','#ffe190');ctx.fillStyle='#ffe190';ctx.fillText('Dragon',350,332);
  for(let t=start;t<=end;t++) frames[t].forEach((p,i)=>{
    const color=i<5?'#79efe2':'#ffb577', label=(i<5?'Us ':'Enemy ')+(i%5+1);
    if(!p){if(t===end)absent.push(label);return}
    const x=350+p[0]*scale,y=350-p[1]*scale;
    if(t===end && Math.max(Math.abs(x-350),Math.abs(y-350))>335) outside.push(label);
    ctx.lineWidth=3;
    if(t>start && p[3]){
      const last=frames[t-1][i];
      ctx.strokeStyle=color+'99';ctx.beginPath();ctx.moveTo(350+last[0]*scale,350-last[1]*scale);
      ctx.lineTo(x,y);ctx.stroke();
    }
    const observed=p[2]===1;
    circle(x,y,t===end?14:3,color,observed?color:'#17262f');
    if(t===end){ctx.fillStyle=observed?'#102028':color;ctx.fillText(i%5+1,x,y+6)}
  });
  $('absent').textContent='No position · '+(absent.join(', ')||'none');
  $('outside').textContent='Outside view · '+(outside.join(', ')||'none');
}
function stop(){clearInterval(timer);timer=null;$('play').textContent='Play'}
function show(i){
  stop();index=i;$('time').value=10;
  const start=order[i]%3*10, count=answers.filter(Boolean).length;
  $('heading').textContent='Play '+(1+Math.floor(order[i]/3))+' of '+clips.length+'  ·  '+start+'–'+(start+10)+'s';
  $('progress').textContent=count+' of '+total+' intervals labelled';
  $('prev').disabled=!i;$('next').disabled=i===total-1;
  $('save').disabled=count<total;$('skip').disabled=count===total;
  for(const b of $('choices').children)b.setAttribute('aria-pressed',answers[i]===b.value);
  draw();
}
$('choices').onclick=e=>{
  if(!e.target.value)return;
  answers[index]=e.target.value;
  try{localStorage.setItem(key,JSON.stringify(answers))}
  catch{$('status').textContent='Browser storage unavailable. Finish and download before closing.'}
  show(Math.min(index+1,total-1));
};
$('time').oninput=()=>{stop();draw()};
$('play').onclick=()=>{
  if(timer)return stop();
  if($('time').value==='10')$('time').value=0;
  $('play').textContent='Pause';draw();
  timer=setInterval(()=>{$('time').stepUp();draw();if($('time').value==='10')stop()},500);
};
$('zoom').onclick=()=>{scale=scale===0.06?0.024:0.06;$('zoom').textContent=scale===0.06?'Wider':'Closer';draw()};
$('prev').onclick=()=>show(index-1);
$('next').onclick=()=>show(index+1);
$('skip').onclick=()=>show(answers.indexOf(null));
$('save').onclick=()=>{
  const aligned=Array(clips.length*3).fill(null);
  order.forEach((phase,i)=>aligned[phase]=answers[i]);
  const out=Object.fromEntries(clips.map(([id],i)=>[id,aligned.slice(3*i,3*i+3)]));
  const link=document.createElement('a');
  link.href='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(out,null,2));
  link.download='answers.json';link.click();
};
show(Math.max(0,answers.indexOf(null)));
</script></html>"""
