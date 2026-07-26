"""Автономный HTML-вьюер карты: зум, панорама, смена режима, панель провинции.

Один самодостаточный файл без внешних шрифтов и библиотек — открывается
офлайн, в том числе на Android. Клик по провинции пишет её имя в
`window.__romaSelection` и шлёт событие `roma:select`, поэтому вьюер
можно повесить в pywebview и получать выбор игрока в Python.
"""

from __future__ import annotations

import json

from .geometry import Atlas
from .render import render_svg
from .state import MODES, RELIGION_LABELS, World

_ACCESS_RU = {"land": "сухопутный", "coastal": "прибрежный", "island": "островной"}


def _province_payload(world: World, atlas: Atlas) -> dict:
    data = {}
    for prov in world:
        if prov.name not in atlas:
            continue
        data[prov.name] = {
            "name": prov.name,
            "wealth": prov.wealth,
            "unrest": prov.unrest,
            "religion": RELIGION_LABELS.get(prov.religion, prov.religion),
            "pressure": {RELIGION_LABELS.get(k, k): v for k, v in prov.pressure.items()},
            "conversion": prov.conversion,
            "integrity": prov.integrity,
            "access": _ACCESS_RU.get(prov.access, prov.access),
            "seaZone": prov.sea_zone,
            "landing": prov.landing_difficulty,
            "neighbors": prov.neighbors,
            "population": prov.population,
            "captured": prov.captured,
            "cities": [
                {
                    "name": c.get("name"),
                    "population": c.get("population", 0),
                    "type": c.get("type", ""),
                    "difficulty": c.get("difficulty", 0),
                    "captured": bool(c.get("captured")),
                }
                for c in prov.cities
            ],
        }
    return data


def build_html(world: World, atlas: Atlas, mode: str = "control", width: int = 1600) -> str:
    """Собрать автономную HTML-страницу с картой."""
    svgs = {key: render_svg(world, atlas, mode=key, width=width) for key in MODES}
    payload = {
        "provinces": _province_payload(world, atlas),
        "modes": {k: {"title": m.title, "legend": m.legend} for k, m in MODES.items()},
        "start": mode,
    }
    return _TEMPLATE.replace("__DATA__", json.dumps(payload, ensure_ascii=False)).replace(
        "__SVGS__", json.dumps(svgs, ensure_ascii=False)
    )


_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Roma Aeterna — Tabula Provinciarum</title>
<style>
  :root{
    --sea:#0e1a24; --sea-deep:#08111a; --porphyry:#4a1626; --gold:#c9a227;
    --gold-dim:#8a7020; --ink:#e8dfc8; --ink-dim:#8d8674; --rule:#26313c;
  }
  *{box-sizing:border-box}
  html,body{height:100%;margin:0}
  body{
    background:var(--sea-deep); color:var(--ink);
    font:15px/1.5 Georgia,"Times New Roman",serif;
    display:grid; grid-template-columns:1fr 340px; grid-template-rows:auto 1fr;
    overflow:hidden;
  }
  header{
    grid-column:1/-1; display:flex; align-items:baseline; gap:22px; flex-wrap:wrap;
    padding:12px 20px; background:linear-gradient(180deg,var(--porphyry),#2a0d16);
    border-bottom:1px solid var(--gold-dim);
  }
  h1{margin:0; font-size:17px; font-weight:normal; letter-spacing:.34em; text-transform:uppercase; color:var(--gold)}
  .modes{display:flex; gap:2px; flex-wrap:wrap}
  .modes button{
    font:inherit; font-size:12px; letter-spacing:.14em; text-transform:uppercase;
    color:var(--ink-dim); background:transparent; border:1px solid transparent;
    padding:5px 11px; cursor:pointer; border-radius:2px;
  }
  .modes button:hover{color:var(--ink); border-color:var(--rule)}
  .modes button[aria-pressed="true"]{color:#1a0a10; background:var(--gold); border-color:var(--gold)}
  .modes button:focus-visible{outline:2px solid var(--gold); outline-offset:2px}
  #stage{position:relative; overflow:hidden; background:var(--sea); cursor:grab}
  #stage.dragging{cursor:grabbing}
  #canvas{position:absolute; transform-origin:0 0}
  #canvas svg{display:block}
  .province{transition:opacity .12s}
  .province:hover{opacity:.82}
  .province.sel{stroke:var(--gold); stroke-width:3}
  aside{
    background:#101922; border-left:1px solid var(--rule);
    padding:18px 20px; overflow-y:auto;
  }
  aside h2{
    margin:0 0 2px; font-size:19px; font-weight:normal;
    letter-spacing:.2em; text-transform:uppercase; color:var(--gold);
  }
  .sub{margin:0 0 16px; font-size:12px; letter-spacing:.1em; color:var(--ink-dim); text-transform:uppercase}
  .stat{display:flex; justify-content:space-between; gap:12px; padding:5px 0; border-bottom:1px solid var(--rule)}
  .stat dt{color:var(--ink-dim); font-size:13px}
  .stat dd{margin:0; font-family:ui-monospace,"DejaVu Sans Mono",monospace; font-size:13px}
  dl{margin:0 0 18px}
  h3{
    margin:20px 0 8px; font-size:11px; letter-spacing:.22em;
    text-transform:uppercase; color:var(--ink-dim); font-weight:normal;
  }
  .city{display:grid; grid-template-columns:1fr auto; gap:2px 10px; padding:4px 0}
  .city b{font-weight:normal}
  .city span{font-family:ui-monospace,"DejaVu Sans Mono",monospace; font-size:12px; color:var(--ink-dim)}
  .bar{grid-column:1/-1; height:2px; background:var(--rule)}
  .bar i{display:block; height:100%; background:var(--gold-dim)}
  .city.taken b{color:var(--gold)}
  .city.taken .bar i{background:var(--gold)}
  .legend{
    position:absolute; left:16px; bottom:16px; background:rgba(8,17,26,.86);
    border:1px solid var(--rule); padding:10px 13px; font-size:12px;
  }
  .legend div{display:flex; align-items:center; gap:8px; padding:2px 0}
  .legend i{width:14px; height:10px; display:block}
  .hint{position:absolute; right:16px; bottom:16px; font-size:12px; color:var(--ink-dim)}
  .empty{color:var(--ink-dim); font-size:14px}
  @media (max-width:820px){
    body{grid-template-columns:1fr; grid-template-rows:auto 1fr auto}
    aside{border-left:none; border-top:1px solid var(--rule); max-height:44vh}
  }
  @media (prefers-reduced-motion:reduce){ .province{transition:none} }
</style>
</head>
<body>
<header>
  <h1>Tabula Provinciarum</h1>
  <nav class="modes" id="modes" aria-label="Режим карты"></nav>
</header>

<div id="stage">
  <div id="canvas"></div>
  <div class="legend" id="legend"></div>
  <div class="hint">колесо — масштаб, перетаскивание — сдвиг</div>
</div>

<aside id="panel"><p class="empty">Выбери провинцию на карте.</p></aside>

<script>
const DATA = __DATA__;
const SVGS = __SVGS__;

const stage = document.getElementById('stage');
const canvas = document.getElementById('canvas');
const panel = document.getElementById('panel');
const legend = document.getElementById('legend');
let mode = DATA.start, selected = null;
let scale = 1, tx = 0, ty = 0;

function drawModes(){
  const nav = document.getElementById('modes');
  nav.innerHTML = '';
  for (const [key, m] of Object.entries(DATA.modes)){
    const b = document.createElement('button');
    b.textContent = m.title;
    b.setAttribute('aria-pressed', key === mode);
    b.onclick = () => { mode = key; drawMap(); drawModes(); };
    nav.appendChild(b);
  }
}

function drawLegend(){
  legend.innerHTML = DATA.modes[mode].legend
    .map(([c, label]) => `<div><i style="background:${c}"></i>${label}</div>`).join('');
}

function drawMap(){
  canvas.innerHTML = SVGS[mode];
  drawLegend();
  for (const path of canvas.querySelectorAll('.province')){
    path.addEventListener('click', e => { e.stopPropagation(); select(path.dataset.name); });
  }
  markSelection();
}

function markSelection(){
  for (const p of canvas.querySelectorAll('.province')){
    p.classList.toggle('sel', p.dataset.name === selected);
  }
}

function select(name){
  selected = name;
  markSelection();
  showPanel(DATA.provinces[name]);
  window.__romaSelection = name;
  window.dispatchEvent(new CustomEvent('roma:select', {detail:{province:name}}));
}

function stat(label, value){
  return `<div class="stat"><dt>${label}</dt><dd>${value}</dd></div>`;
}

function showPanel(p){
  if (!p){ panel.innerHTML = '<p class="empty">Нет данных по этой провинции.</p>'; return; }
  const cap = p.cities.find(c => c.type === 'столица');
  const maxPop = Math.max(...p.cities.map(c => c.population), 1);
  const pressure = Object.entries(p.pressure)
    .sort((a,b) => b[1]-a[1]).map(([k,v]) => `${k} ${v}%`).join(' · ');

  panel.innerHTML = `
    <h2>${p.name}</h2>
    <p class="sub">${cap ? cap.name : '—'} · ${p.access}${p.seaZone ? ' · ' + p.seaZone : ''}</p>
    <dl>
      ${stat('Богатство', p.wealth)}
      ${stat('Волнения', p.unrest)}
      ${stat('Население', p.population)}
      ${stat('Города взяты', p.captured + ' / ' + p.cities.length)}
      ${stat('Вера', p.religion)}
      ${stat('Устойчивость', p.integrity)}
      ${stat('Обращение', p.conversion + '%')}
      ${p.landing != null ? stat('Сложность высадки', p.landing) : ''}
    </dl>
    <h3>Давление вер</h3>
    <p style="margin:0 0 4px;font-size:13px">${pressure}</p>
    <h3>Соседи</h3>
    <p style="margin:0;font-size:13px">${p.neighbors.join(' · ') || '—'}</p>
    <h3>Города — ${p.cities.length}</h3>
    ${p.cities.map(c => `
      <div class="city${c.captured ? ' taken' : ''}">
        <b>${c.name}</b><span>${c.population} · ур.${c.difficulty}</span>
        <div class="bar"><i style="width:${Math.round(100*c.population/maxPop)}%"></i></div>
      </div>`).join('')}
  `;
  panel.scrollTop = 0;
}

function applyTransform(){
  canvas.style.transform = `translate(${tx}px,${ty}px) scale(${scale})`;
}

stage.addEventListener('wheel', e => {
  e.preventDefault();
  const rect = stage.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const factor = e.deltaY < 0 ? 1.12 : 1/1.12;
  const next = Math.max(0.35, Math.min(9, scale * factor));
  tx = mx - (mx - tx) * (next / scale);
  ty = my - (my - ty) * (next / scale);
  scale = next;
  applyTransform();
}, {passive:false});

let drag = null;
stage.addEventListener('pointerdown', e => {
  drag = {x:e.clientX - tx, y:e.clientY - ty};
  stage.classList.add('dragging');
  stage.setPointerCapture(e.pointerId);
});
stage.addEventListener('pointermove', e => {
  if (!drag) return;
  tx = e.clientX - drag.x; ty = e.clientY - drag.y; applyTransform();
});
stage.addEventListener('pointerup', () => { drag = null; stage.classList.remove('dragging'); });

function fit(){
  const svg = canvas.querySelector('svg');
  if (!svg) return;
  const w = svg.viewBox.baseVal.width, h = svg.viewBox.baseVal.height;
  const rect = stage.getBoundingClientRect();
  scale = Math.min(rect.width / w, rect.height / h);
  tx = (rect.width - w * scale) / 2;
  ty = (rect.height - h * scale) / 2;
  applyTransform();
}

drawModes();
drawMap();
fit();
window.addEventListener('resize', fit);
window.romaSelect = select;
</script>
</body>
</html>
"""
