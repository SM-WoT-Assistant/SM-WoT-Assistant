/* SM WoT Assistant — web UI (Stage 3: structure behavior + read-only /api data).
   Painting logic stays in Python (D2); Stage 4 wires canvas events. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const statusEl = $("#palStatus");

function setStatus(s) { statusEl.textContent = s; }

/* ---------------- view tabs (SETUP / MAPS) ---------------- */
function activateView(view) {
  $$(".vbtn").forEach(b => b.classList.toggle("on", b.dataset.view === view));
  $$(".view").forEach(v => v.classList.toggle("on", v.dataset.view === view));
}
$$(".vbtn").forEach(b => b.addEventListener("click", () => {
  activateView(b.dataset.view);
  setStatus("view: " + b.textContent);
}));

/* ---------------- palette: tool buttons (single active) ---------------- */
let activeTool = null;
$$(".tbtn").forEach(b => {
  if (!b.dataset.tool) return;   /* btnAll — не інструмент (select_all) */
  b.addEventListener("click", () => {
    $$(".tbtn").forEach(x => x.classList.remove("on"));
    if (activeTool === b.dataset.tool) { activeTool = null; }
    else { activeTool = b.dataset.tool; b.classList.add("on"); }
    setStatus(activeTool ? "tool: " + b.dataset.tool : "tool: off");
  });
});

/* caption counter */
const txtIn = $("#txtIn");
txtIn.addEventListener("input", () => {
  $("#txtCount").textContent = `${txtIn.value.length}/30`;
});

/* sliders live values */
$("#thRange").addEventListener("input", e => { $("#thVal").textContent = e.target.value; });
$("#szRange").addEventListener("input", e => { $("#szVal").textContent = Number(e.target.value).toFixed(1); });

/* color swatches (palette default colors, painting_palette.py:_default_colors) */
const COLORS = ["#ff0000", "#ff5500", "#ffaa00", "#ffff00",
                "#aaff00", "#00ff00", "#00ffaa", "#00ffff",
                "#0088ff", "#0000ff", "#8800ff", "#ff00ff", "#ffffff"];
let curColor = "#ffaa00";
const swWrap = $("#swatches");
COLORS.forEach((c, i) => {
  const d = document.createElement("div");
  d.className = "sw" + (c === curColor ? " on" : "");
  d.style.background = c;
  d.title = c;
  d.addEventListener("click", () => {
    $$(".sw", swWrap).forEach(x => x.classList.remove("on"));
    d.classList.add("on");
    curColor = c;
    $("#colorPrev").textContent = "\u25A0";
    $("#colorPrev").style.color = c;
    setStatus("color: " + c);
  });
  swWrap.appendChild(d);
});
$("#colorPrev").style.color = curColor;

/* inert topbar / action buttons announce themselves */
["btnNew", "btnSave", "btnLoad", "btnCommunity", "btnGear", "btnMin", "btnClose",
 "btnIdent", "btnIdentEdit", "btnDelete", "btnClear", "btnAll", "btnToken"]
 .forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener("click", () => setStatus("click: " + (el.textContent || id).trim()));
});

/* battle-mode radios: highlight + status */
$$('input[name="bmode"]').forEach(r => r.addEventListener("change", () => {
  setStatus("mode: " + r.value);
}));

/* keyboard probe (e.code = physical key, #1671) + status */
window.__KEYLOG = [];
document.addEventListener("keydown", e => {
  window.__KEYLOG.push(e.code || e.key);
  setStatus("key: " + (e.code || e.key));
});

/* drag zone hook (the shell provides native window drag) */
$("#drag").addEventListener("mousedown", () => {
  window.__DRAGS = (window.__DRAGS || 0) + 1;
});

/* ---------------- read-only data from the bridge ---------------- */
async function jget(path) {
  try {
    const r = await fetch(path, { cache: "no-store" });
    if (!r.ok) return null;
    return await r.json();
  } catch (_) { return null; }
}

async function loadState() {
  const st = await jget("/api/state");
  if (!st) { setStatus("bridge offline"); return; }
  /* identity (compact, mirrors ui_manager identity bar states) */
  const idn = st.identity || {};
  const nick = idn.nickname || "";
  if (idn.connected) {
    $("#nick").textContent = nick;
    $("#nick").classList.remove("dim");
    $("#btnIdent").textContent = "DISCONNECT";
    $("#btnIdent").style.background = "#553333";
  } else if (idn.registered && nick) {
    $("#nick").textContent = nick;
    $("#nick").classList.add("dim");
    $("#btnIdent").textContent = "CONNECT";
    $("#btnIdent").style.background = "#334455";
  } else {
    $("#nick").textContent = "\u2014";
    $("#btnIdent").textContent = "LOG IN";
  }
  /* battle mode + view from live state */
  const bm = st.battle_mode;
  if (bm) {
    const r = $(`input[name="bmode"][value="${bm}"]`);
    if (r) r.checked = true;
  }
  if (st.view) activateView(st.view);
  $("#groupSel").innerHTML = `<option>${st.group === "public" ? "Public" : st.group}</option>`;
}

async function loadMaps() {
  const d = await jget("/api/maps");
  const maps = d && d.maps;
  if (!maps || !maps.length) return;
  const sel = $("#mapSel");
  sel.innerHTML = "";
  maps.forEach(m => {
    const o = document.createElement("option");
    o.value = m.id;
    o.textContent = m.name;
    sel.appendChild(o);
  });
}

async function loadSchemes() {
  const sel = $("#mapSel");
  const mapId = sel.value;
  if (!mapId) return;
  const js = await jget(`/api/schemes?map_id=${encodeURIComponent(mapId)}`);
  const ssel = $("#schemeSel");
  ssel.innerHTML = "";
  if (!js || !js.schemes || !js.schemes.length) {
    const o = document.createElement("option");
    o.textContent = "\u2014";
    ssel.appendChild(o);
    $("#elCount").textContent = "\u2014";
    $("#schemeInfo").textContent = "scheme: \u2014";
    return;
  }
  js.schemes.forEach(s => {
    const o = document.createElement("option");
    o.value = s.drawing_id;
    o.textContent = `${s.scheme_name}${s.is_base ? " · base" : ""}`;
    o.dataset.elements = s.elements_count;
    ssel.appendChild(o);
  });
  const first = js.schemes[0];
  $("#elCount").textContent = first.elements_count != null ? first.elements_count : "\u2014";
  $("#schemeInfo").textContent = "scheme: " + first.scheme_name;
}

/* SSE events from the bridge (view switches, battle lifecycle) */
function connectEvents() {
  try {
    const es = new EventSource("/events");
    es.addEventListener("hello", () => setStatus("bridge: connected"));
    es.addEventListener("view", e => {
      try { activateView(JSON.parse(e.data).name); } catch (_) {}
    });
    es.addEventListener("battle_start", () => {
      $("#hangar").textContent = "[BATTLE]";
      $("#hangar").classList.add("battle");
      setStatus("event: battle_start");
    });
    es.addEventListener("battle_countdown", () => setStatus("event: battle_countdown"));
    es.addEventListener("battle_end", () => {
      $("#hangar").textContent = "[HANGAR]";
      $("#hangar").classList.remove("battle");
      setStatus("event: battle_end");
    });
    es.onerror = () => setStatus("bridge: sse reconnecting…");
  } catch (_) { /* EventSource unavailable — page still works read-only */ }
}

$("#mapSel").addEventListener("change", () => {
  setStatus("map: " + $("#mapSel").selectedOptions[0]?.textContent);
  loadSchemes();
});

/* boot */
(async () => {
  await loadState();
  await loadMaps();
  await loadSchemes();
  connectEvents();
})();
