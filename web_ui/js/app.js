/* SM WoT Assistant — web UI (Stage 3: structure behavior + read-only /api data).
   Painting logic stays in Python (D2); Stage 4 wires canvas events. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const statusEl = $("#palStatus");

function setStatus(s) { statusEl.textContent = s; }

/* ---------------- view tabs (SETUP / MAPS) ---------------- */
let curView = "maps";
function activateView(view) {
  curView = view;
  $$(".vbtn").forEach(b => b.classList.toggle("on", b.dataset.view === view));
  $$(".view").forEach(v => v.classList.toggle("on", v.dataset.view === view));
  /* Stage 6: ховаємо палітру/статус-бар у SETUP (паритет із Tk ai_frame) */
  document.body.classList.toggle("v_ai", view === "ai_stats");
  if (view === "ai_stats" && typeof window.setupOnShow === "function") window.setupOnShow();
}
$$(".vbtn").forEach(b => b.addEventListener("click", () => {
  const v = b.dataset.view;
  const changed = v !== curView;
  activateView(v);
  setStatus("view: " + b.textContent);
  if (!changed) return;
  /* Stage 6: серверний стан (show_view → SSE "view" → activateView) */
  fetch("/api/view", { method: "POST", headers: { "Content-Type": "application/json" },
                       body: JSON.stringify({ name: v }) })
    .then(r => { if (!r.ok) {
      return r.json().catch(() => ({}))
        .then(d => setStatus("view error: " + ((d && d.error) || r.status)));
    } })
    .catch(() => setStatus("bridge offline"));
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

/* inert topbar / action buttons announce themselves (btnToken знято в 5e —
   він має реальний обробник: копіювання invite-коду) */
["btnDelete", "btnClear", "btnAll"]
 .forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener("click", () => setStatus("click: " + (el.textContent || id).trim()));
 });

/* battle-mode radios: highlight + status + scheme list filter (map×mode, #1942) */
$$('input[name="bmode"]').forEach(r => r.addEventListener("change", () => {
  setStatus("mode: " + r.value);
  loadSchemes();
}));

/* keyboard probe (e.code = physical key, #1671) + status */
window.__KEYLOG = [];
document.addEventListener("keydown", e => {
  window.__KEYLOG.push(e.code || e.key);
  if (e.code === "F1") { e.preventDefault(); s7OpenHelp(); return; }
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

async function loadSchemes(selectName) {
  const sel = $("#mapSel");
  const mapId = sel.value;
  if (!mapId) return;
  const mode = currentMode();
  const js = await jget(`/api/schemes?map_id=${encodeURIComponent(mapId)}` +
                        `&mode=${encodeURIComponent(mode)}`);
  const ssel = $("#schemeSel");
  const prev = ssel.value;
  suppressScheme = true;
  try {
    ssel.innerHTML = "";
    if (!js || !js.schemes || !js.schemes.length) {
      const o = document.createElement("option");
      o.textContent = "\u2014";
      ssel.appendChild(o);
      $("#elCount").textContent = "\u2014";
      $("#schemeInfo").textContent = "scheme: \u2014";
      return;
    }
    const grp = { user: [], downloaded: [], base: [] };
    js.schemes.forEach(s => {
      const g = s.is_base ? "base"
        : ((s.source === "community" || s.source === "group") ? "downloaded" : "user");
      grp[g].push(s);
    });
    const labels = { user: "My schemes", downloaded: "Downloaded", base: "Base" };
    ["user", "downloaded", "base"].forEach(key => {
      const list = grp[key];
      if (!list.length) return;
      list.sort((a, b) => String(a.scheme_name || "")
        .localeCompare(String(b.scheme_name || "")));
      const og = document.createElement("optgroup");
      og.label = labels[key];
      list.forEach(s => {
        const o = document.createElement("option");
        o.value = s.drawing_id;
        o.textContent = (s.is_default ? "\u2605 " : "") +
                        (s.scheme_name || s.map_name || "");
        o.dataset.elements = s.elements_count;
        og.appendChild(o);
      });
      ssel.appendChild(og);
    });
    /* зберегти вибір: явна назва (після save/new) > попередній id */
    let picked = false;
    if (selectName) {
      for (const o of ssel.options) {
        if (o.textContent.replace(/^\u2605 /, "") === selectName) {
          ssel.value = o.value; picked = true; break;
        }
      }
    }
    if (!picked && prev) {
      for (const o of ssel.options) {
        if (o.value === prev) { ssel.value = prev; picked = true; break; }
      }
    }
    lastSchemeId = ssel.value || "";
    const cur = ssel.selectedOptions[0];
    $("#elCount").textContent =
      (cur && cur.dataset.elements != null) ? cur.dataset.elements : "\u2014";
    $("#schemeInfo").textContent = "scheme: " + (cur ? cur.textContent : "\u2014");
  } finally {
    /* завжди знімаємо guard: виняток усередині не має назавжди глушити
       обробник зміни схеми (баг 04.12/05.12.2026: ReferenceError →
       suppressScheme=true назавжди → вибір схеми ігнорувався) */
    suppressScheme = false;
    refreshBaseInfo();   /* Stage 5e: статус/кнопки секції Base */
  }
}

/* SSE events from the bridge (view switches, battle lifecycle) */
/* ================= Stage 7: settings / identity / help / groups sync ====== */
async function s7post(path, data) {
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data || {}),
    });
    if (!r.ok) return null;
    return await r.json();
  } catch (_) { return null; }
}

function s7Minimize() { s7post("/api/web/minimize", {}); }
function s7CloseWindow() { s7post("/api/web/close", {}); }

/* ---------------- settings (gear) ---------------- */
async function s7OpenSettings() {
  const d = await jget("/api/settings");
  if (!d || d.error) { setStatus("settings: offline"); return; }
  openModal({
    title: "Settings",
    bodyFn: (body) => {
      const mk = (label, key, value) => {
        const lab = document.createElement("label");
        lab.className = "s7chk";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !!value;
        cb.addEventListener("change", async () => {
          const r = await s7post("/api/settings", { key: key, value: cb.checked });
          if (!r || r.ok === false) {
            cb.checked = !cb.checked;
            setStatus("settings: error");
          } else {
            setStatus("settings: " + key + "=" + cb.checked);
          }
        });
        const sp = document.createElement("span");
        sp.textContent = label;
        lab.appendChild(cb);
        lab.appendChild(sp);
        body.appendChild(lab);
      };
      mk("Auto window size", "auto_window_size", d.auto_window_size);
      mk("Auto update", "auto_update", d.auto_update);
      mk("Launch on game start", "launch_on_game_start", d.launch_on_game_start);
      mk("Start minimized", "start_minimized", d.start_minimized);
      mk("Close with game", "close_with_game", d.close_with_game);

      const pr = document.createElement("div");
      pr.className = "s7path";
      const pl = document.createElement("div");
      pl.className = "dim";
      pl.textContent = "WoT path: " + (d.wot_path || "\u2014");
      const pb = document.createElement("button");
      pb.className = "alt";
      pb.textContent = "Change";
      pb.addEventListener("click", async () => {
        await s7post("/api/settings", { action: "pick_wot_path" });
        setStatus("settings: choose WoT folder in the dialog");
        setTimeout(async () => {
          const d2 = await jget("/api/settings");
          if (d2 && !d2.error) pl.textContent = "WoT path: " + (d2.wot_path || "\u2014");
        }, 2500);
      });
      pr.appendChild(pl);
      pr.appendChild(pb);
      body.appendChild(pr);

      const links = document.createElement("div");
      links.className = "s7links";
      [["Website", "https://sm-wot-assistant.web.app"],
       ["wotmapsbyyaya.com", "https://wotmapsbyyaya.com/maps"]].forEach(([txt, url]) => {
        const a = document.createElement("a");
        a.href = url;
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = txt;
        links.appendChild(a);
      });
      body.appendChild(links);
      const qr = document.createElement("div");
      qr.className = "s7path";
      const qb = document.createElement("button");
      qb.className = "alt";
      qb.textContent = "Quit application";
      qb.addEventListener("click", () => {
        openModal({
          title: "Quit",
          bodyFn: (bb) => {
            const d = document.createElement("div");
            d.textContent = "Quit SM WoT Assistant?";
            bb.appendChild(d);
          },
          buttons: [
            { label: "Quit", cls: "", value: true },
            { label: "Cancel", cls: "alt", value: null },
          ],
          onButton: async (v) => {
            if (v) await s7post("/api/app/quit", {});
            return true;
          },
        });
      });
      qr.appendChild(qb);
      body.appendChild(qr);
      const ver = document.createElement("div");
      ver.className = "dim s7ver";
      ver.textContent = "v" + (d.version || "");
      body.appendChild(ver);
    },
    buttons: [{ label: "Close", cls: "alt", value: null }],
  });
}

/* ---------------- identity ---------------- */
async function s7IdentityAction() {
  const d = await jget("/api/identity");
  if (!d || d.error) { setStatus("identity: offline"); return; }
  if (d.connected) { s7ConfirmDisconnect(); return; }
  if (d.registered) { await s7Connect(); return; }
  s7OpenAuth();
}

async function s7Connect() {
  setStatus("identity: connecting\u2026");
  const r = await s7post("/api/identity", { action: "connect" });
  if (r && r.ok) {
    setStatus("identity: connected");
    await loadState();
    return;
  }
  const msg = (r && (r.msg || r.error)) || "connect failed";
  setStatus("identity: " + msg);
  openModal({
    title: "Connect error",
    bodyFn: (b) => {
      const e = document.createElement("div");
      e.className = "merr";
      e.textContent = msg;
      b.appendChild(e);
    },
    buttons: [
      { label: "Clear & Register", cls: "alt", value: "clear" },
      { label: "Retry", cls: "", value: "retry" },
      { label: "Cancel", cls: "alt", value: null },
    ],
    onButton: async (v) => {
      if (v === "retry") { setTimeout(s7Connect, 0); return true; }
      if (v === "clear") {
        await s7post("/api/identity", { action: "clear_register" });
        setTimeout(s7OpenAuth, 0);
        return true;
      }
      return true;
    },
  });
}

function s7ConfirmDisconnect() {
  openModal({
    title: "Disconnect",
    bodyFn: (b) => {
      const d = document.createElement("div");
      d.textContent = "Disconnect from the account?";
      b.appendChild(d);
    },
    buttons: [
      { label: "Yes", cls: "", value: true },
      { label: "No", cls: "alt", value: null },
    ],
    onButton: async (v) => {
      if (v) {
        await s7post("/api/identity", { action: "disconnect" });
        setStatus("identity: disconnected");
        await loadState();
      }
      return true;
    },
  });
}

function s7OpenAuth() {
  openModal({
    title: "Account",
    bodyFn: (b) => {
      const nick = document.createElement("input");
      nick.type = "text";
      nick.id = "s7Nick";
      nick.placeholder = "Nickname";
      const pin = document.createElement("input");
      pin.type = "password";
      pin.id = "s7Pin";
      pin.placeholder = "PIN (4 digits)";
      pin.maxLength = 4;
      const err = document.createElement("div");
      err.className = "merr";
      err.id = "s7AuthErr";
      b.appendChild(nick);
      b.appendChild(pin);
      b.appendChild(err);
      let t = null;
      nick.addEventListener("input", () => {
        clearTimeout(t);
        const v = nick.value.trim();
        if (v.length < 2) { nick.style.borderColor = ""; return; }
        t = setTimeout(async () => {
          const r = await jget("/api/identity/nick_available?nick=" +
                               encodeURIComponent(v));
          if (!r || r.ok === false) { nick.style.borderColor = ""; return; }
          nick.style.borderColor = r.available ? "#446644" : "#a33";
        }, 400);
      });
      setTimeout(() => nick.focus(), 50);
    },
    buttons: [
      { label: "Login", cls: "", value: "login" },
      { label: "Register", cls: "alt", value: "register" },
      { label: "Cancel", cls: "alt", value: null },
    ],
    onButton: async (v) => {
      if (!v) return true;
      const nick = document.getElementById("s7Nick");
      const pin = document.getElementById("s7Pin");
      const err = document.getElementById("s7AuthErr");
      const n = (nick.value || "").trim();
      const p = (pin.value || "").trim();
      if (!n || !p) { err.textContent = "Nickname and PIN are required"; return false; }
      const r = await s7post("/api/identity", { action: v, nick: n, pin: p });
      if (!r || r.ok === false) {
        err.textContent = (r && (r.msg || r.error)) || "failed";
        return false;
      }
      setStatus("identity: " + (v === "login" ? "logged in" : "registered"));
      await loadState();
      return true;
    },
  });
}

async function s7OpenEdit() {
  const d = await jget("/api/identity");
  if (!d || !d.registered) { s7OpenAuth(); return; }
  openModal({
    title: "Edit account",
    bodyFn: (b) => {
      const nick = document.createElement("input");
      nick.type = "text";
      nick.id = "s7ENick";
      nick.value = d.nickname || "";
      const pin = document.createElement("input");
      pin.type = "password";
      pin.id = "s7EPin";
      pin.placeholder = "Current PIN";
      pin.maxLength = 4;
      const np = document.createElement("input");
      np.type = "password";
      np.id = "s7ENewPin";
      np.placeholder = "New PIN (optional, 4 digits)";
      np.maxLength = 4;
      const err = document.createElement("div");
      err.className = "merr";
      err.id = "s7EditErr";
      b.appendChild(nick);
      b.appendChild(pin);
      b.appendChild(np);
      b.appendChild(err);
      setTimeout(() => pin.focus(), 50);
    },
    buttons: [
      { label: "Save", cls: "", value: true },
      { label: "Cancel", cls: "alt", value: null },
    ],
    onButton: async (v) => {
      if (!v) return true;
      const n = (document.getElementById("s7ENick").value || "").trim();
      const p = (document.getElementById("s7EPin").value || "").trim();
      const np = (document.getElementById("s7ENewPin").value || "").trim();
      const err = document.getElementById("s7EditErr");
      if (!p) { err.textContent = "Current PIN is required"; return false; }
      if (np && !/^[0-9]{4}$/.test(np)) {
        err.textContent = "New PIN must be 4 digits";
        return false;
      }
      const r = await s7post("/api/identity",
                             { action: "change", nick: n, pin: p, new_pin: np });
      if (!r || r.ok === false) {
        err.textContent = (r && (r.msg || r.error)) || "failed";
        return false;
      }
      setStatus("identity: saved");
      await loadState();
      return true;
    },
  });
}

/* ---------------- help overlay (F1) ---------------- */
async function s7OpenHelp() {
  const w = $("#modalWrap");
  if (w && !w.hidden) return;
  const d = await jget("/api/help");
  if (!d || d.error) { setStatus("help: offline"); return; }
  openModal({
    title: d.title || "Help",
    wide: true,
    bodyFn: (body) => {
      const wrap = document.createElement("div");
      wrap.className = "s7help";
      (d.columns || []).forEach(col => {
        const c = document.createElement("div");
        c.className = "s7hcol";
        (col || []).forEach(it => {
          let h;
          if (it.section) {
            h = document.createElement("div");
            h.className = "s7hsec";
            h.textContent = it.section;
          } else if (it.row) {
            h = document.createElement("div");
            h.className = "s7hrow";
            const k = document.createElement("span");
            k.className = "s7hk";
            k.textContent = it.row[0] || "";
            const v = document.createElement("span");
            v.className = "s7hd";
            v.textContent = it.row[1] || "";
            h.appendChild(k);
            h.appendChild(v);
          } else if (it.hint) {
            h = document.createElement("div");
            h.className = "s7hhint";
            h.textContent = it.hint;
          } else if (it.close) {
            h = document.createElement("div");
            h.className = "s7hclose";
            h.textContent = it.close;
          }
          if (h) c.appendChild(h);
        });
        wrap.appendChild(c);
      });
      const disc = document.createElement("div");
      disc.className = "s7hdisc";
      disc.textContent = d.disclaimer || "";
      wrap.appendChild(disc);
      body.appendChild(wrap);
    },
    buttons: [{ label: "Close", cls: "alt", value: null }],
  });
}

/* ---------------- group sync notifications ---------------- */
function s7OpenGroupSync(pending) {
  if (!pending || !pending.length) return;
  const first = pending[0];
  const mapName = first[3] || first[1] || "";
  const count = pending.length;
  const msg = "Scheme" + (count > 1 ? "s" : "") + " on " + mapName +
    (count > 1 ? " (+" + (count - 1) + " more)" : "") +
    " updated by " + (first[2] || "officer") + ". Download now?";
  openModal({
    title: "Scheme Update Available",
    bodyFn: (b) => {
      const d = document.createElement("div");
      d.textContent = msg;
      b.appendChild(d);
    },
    buttons: [
      { label: "Update", cls: "", value: "update" },
      { label: "Later", cls: "alt", value: null },
    ],
    onButton: async (v) => {
      if (v === "update") {
        const r = await s7post("/api/groups/sync_apply", { pending: pending });
        setStatus("groups: updated " + ((r && r.updated) || 0));
      }
      return true;
    },
  });
}

function s7OpenGroupDeleted(ids) {
  if (!ids || !ids.length) return;
  openModal({
    title: "Scheme Deleted",
    bodyFn: (b) => {
      const d = document.createElement("div");
      d.textContent = ids.length + " group scheme" + (ids.length > 1 ? "s" : "") +
        " deleted by commander.";
      b.appendChild(d);
    },
    buttons: [
      { label: "Keep local copy", cls: "alt", value: "keep" },
      { label: "Remove", cls: "", value: "remove" },
    ],
    onButton: async (v) => {
      if (v) {
        await s7post("/api/groups/sync_deleted", { action: v, ids: ids });
        setStatus("groups: " + v);
      }
      return true;
    },
  });
}

/* ---------------- topbar wiring (Stage 7) ---------------- */
document.getElementById("btnGear").addEventListener("click", () => s7OpenSettings());
document.getElementById("btnMin").addEventListener("click", () => s7Minimize());
document.getElementById("btnClose").addEventListener("click", () => s7CloseWindow());
document.getElementById("btnIdent").addEventListener("click", () => s7IdentityAction());
document.getElementById("btnIdentEdit").addEventListener("click", () => s7OpenEdit());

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
    es.addEventListener("groups_sync", e => {
      try { s7OpenGroupSync(JSON.parse(e.data).pending); } catch (_) {}
    });
    es.addEventListener("groups_deleted", e => {
      try { s7OpenGroupDeleted(JSON.parse(e.data).ids); } catch (_) {}
    });
    es.addEventListener("help", () => { s7OpenHelp(); });
    es.onerror = () => setStatus("bridge: sse reconnecting…");
  } catch (_) { /* EventSource unavailable — page still works read-only */ }
}

$("#mapSel").addEventListener("change", () => {
  setStatus("map: " + $("#mapSel").selectedOptions[0]?.textContent);
  loadSchemes();
});

/* ---------------- scheme management (Stage 5a) ----------------
   Save / Load / New: логіка — у Python (D2); тут лише збір вводу
   (модалка) і повторні запити з рішенням (load-guard). */
let suppressScheme = false;
let lastSchemeId = "";
let modalResolve = null;

function currentMode() {
  const r = $('input[name="bmode"]:checked');
  return r ? r.value : "Standard";
}

function closeModal(val) {
  const w = $("#modalWrap");
  if (!w || w.hidden) return;
  w.hidden = true;
  const r = modalResolve;
  modalResolve = null;
  if (r) r(val);
}

function openModal(opts) {
  $("#mTitle").textContent = opts.title || "";
  const body = $("#mBody");
  body.innerHTML = "";
  const dlg = document.querySelector("#modalWrap .modal");
  if (dlg) dlg.classList.toggle("wide", !!opts.wide);
  if (opts.bodyFn) { try { opts.bodyFn(body); } catch (_) {} }
  (opts.fields || []).forEach(f => {
    const lab = document.createElement("label");
    lab.textContent = f.label;
    body.appendChild(lab);
    const inp = document.createElement("input");
    inp.type = "text";
    inp.id = f.id;
    inp.value = f.value || "";
    if (f.ph) inp.placeholder = f.ph;
    body.appendChild(inp);
  });
  if (opts.hint) {
    const h = document.createElement("div");
    h.className = "mhint";
    h.textContent = opts.hint;
    body.appendChild(h);
  }
  if (opts.error) {
    const e = document.createElement("div");
    e.className = "merr";
    e.textContent = opts.error;
    body.appendChild(e);
  }
  const foot = $("#mFoot");
  foot.innerHTML = "";
  const footBtns = [];
  (opts.buttons || []).forEach(b => {
    const btn = document.createElement("button");
    btn.textContent = b.label;
    btn.className = b.cls || "alt";
    footBtns.push(btn);
    btn.addEventListener("click", async () => {
      if (opts.onButton) {
        // Валідація ДО закриття (дзеркало Tk on_ok): onButton повертає
        // false → модалка лишається відкритою з показаною помилкою.
        if (btn.disabled) return;
        footBtns.forEach(x => { x.disabled = true; });
        let go = true;
        try { go = await opts.onButton(b.value); } catch (_) { go = false; }
        footBtns.forEach(x => { x.disabled = false; });
        if (go === false) return;
      }
      closeModal(b.value);
    });
    foot.appendChild(btn);
  });
  $("#modalWrap").hidden = false;
  const first = body.querySelector("input");
  if (first) { first.focus(); first.select(); }
  return new Promise(res => { modalResolve = res; });
}

function paintApi(action, value) {
  if (!window.PaintUI) { setStatus("bridge offline"); return Promise.resolve(null); }
  return window.PaintUI.sendPalette(action, value);
}

async function schemeDefaults() {
  const p = await paintApi("scheme_defaults", null);
  return (p && p.scheme_defaults) || null;
}

async function askNameDesc(title, defaultName, defDesc, error) {
  const v = await openModal({
    title: title,
    fields: [
      { id: "mName", label: "Scheme name *", value: defaultName || "" },
      { id: "mDesc", label: "Description *", value: defDesc || "" },
    ],
    hint: "Both fields are required; the name must be unique.",
    error: error,
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Save", cls: "ok", value: "ok" },
    ],
  });
  if (v !== "ok") return null;
  return {
    name: ($("#mName").value || "").trim(),
    desc: ($("#mDesc").value || "").trim(),
  };
}

async function askLoadGuard(defaultName, error) {
  return openModal({
    title: "Unsaved drawings",
    fields: [
      { id: "mName", label: "Save as (new scheme name) *", value: defaultName || "" },
      { id: "mDesc", label: "Description *", value: "" },
    ],
    hint: "Current drawings are not saved. Save them as a new scheme, " +
          "discard changes, or cancel loading.",
    error: error,
    buttons: [
      { label: "Cancel", cls: "alt", value: "cancel" },
      { label: "Don't save", cls: "alt", value: "discard" },
      { label: "Save", cls: "ok", value: "save" },
    ],
  });
}

async function doSave() {
  const d = await schemeDefaults();
  if (!d) return;
  if (!d.save.has_drawings) { setStatus("save: no drawings on this map"); return; }
  let name = d.save.default_name || "", desc = "", err = null;
  for (;;) {
    const vals = await askNameDesc("Save scheme", name, desc, err);
    if (!vals) return;
    name = vals.name; desc = vals.desc;
    if (!name || !desc) { err = "Both fields are required."; continue; }
    const p = await paintApi("scheme_save", { name: name, desc: desc });
    if (!p) return;
    if (p.scheme_ok) {
      setStatus("saved: " + name);
      await loadSchemes(name);
      return;
    }
    err = p.scheme_error || "Save failed";
    if (/no drawings/i.test(err)) { setStatus("save: " + err); return; }
  }
}

async function doNew() {
  const d = await schemeDefaults();
  if (!d) return;
  let name = d.new.default_name || "", desc = "", err = null;
  for (;;) {
    const vals = await askNameDesc("New scheme", name, desc, err);
    if (!vals) return;
    name = vals.name; desc = vals.desc;
    if (!name || !desc) { err = "Both fields are required."; continue; }
    const p = await paintApi("scheme_new", { name: name, desc: desc });
    if (!p) return;
    if (p.scheme_ok) {
      setStatus("new scheme: " + name);
      await loadSchemes(name);
      return;
    }
    err = p.scheme_error || "Failed to save scheme";
  }
}

async function doLoad(drawingId) {
  if (!drawingId) return;
  const p = await paintApi("scheme_load", { drawing_id: drawingId });
  if (!p) return;
  if (p.scheme_ok) {
    const cur = $("#schemeSel").selectedOptions[0];
    setStatus("loaded: " + (cur ? cur.textContent : drawingId));
    lastSchemeId = drawingId;
    await loadSchemes();
    return;
  }
  if (p.scheme_confirm) {
    let err = null;
    for (;;) {
      const c = await askLoadGuard(p.scheme_confirm.default_name, err);
      if (!c || c === "cancel") {
        restoreSchemeSel();
        setStatus("load cancelled");
        return;
      }
      if (c === "discard") {
        const p2 = await paintApi("scheme_load",
          { drawing_id: drawingId, decision: "discard" });
        if (p2 && p2.scheme_ok) {
          lastSchemeId = drawingId;
          setStatus("loaded (changes discarded)");
        } else {
          setStatus("load error: " + ((p2 && p2.scheme_error) || "?"));
          restoreSchemeSel();
        }
        await loadSchemes();
        return;
      }
      const nm = ($("#mName").value || "").trim();
      const ds = ($("#mDesc").value || "").trim();
      if (!nm || !ds) { err = "Both fields are required."; continue; }
      const p2 = await paintApi("scheme_load",
        { drawing_id: drawingId, decision: "save_as", name: nm, desc: ds });
      if (p2 && p2.scheme_ok) {
        lastSchemeId = drawingId;
        setStatus("saved + loaded");
        await loadSchemes();
        return;
      }
      err = (p2 && p2.scheme_error) || "Save failed";
      if (p2 && p2.scheme_confirm) { p.scheme_confirm = p2.scheme_confirm; continue; }
      break;
    }
    restoreSchemeSel();
    return;
  }
  restoreSchemeSel();
  if (p.scheme_error) setStatus("load error: " + p.scheme_error);
}

function restoreSchemeSel() {
  const ssel = $("#schemeSel");
  if (!ssel) return;
  if (lastSchemeId) {
    for (const o of ssel.options) {
      if (o.value === lastSchemeId) { ssel.value = lastSchemeId; return; }
    }
  }
  if (ssel.options.length) ssel.selectedIndex = 0;
}

$("#schemeSel").addEventListener("change", () => {
  if (suppressScheme) return;
  const v = $("#schemeSel").value;
  if (v) doLoad(v);
});
$("#btnSave").addEventListener("click", doSave);
$("#btnNew").addEventListener("click", doNew);
$("#btnLoad").addEventListener("click", () => {
  const v = $("#schemeSel").value;
  if (v) doLoad(v);
});
$("#mClose").addEventListener("click", () => closeModal(null));
$("#modalWrap").addEventListener("keydown", e => {
  if (e.key === "Escape") { e.preventDefault(); closeModal(null); }
  else if (e.key === "Enter") {
    // textarea (опис публікації): Enter = перенос рядка, не кнопка OK
    if (e.target && e.target.tagName === "TEXTAREA") return;
    const ok = $("#mFoot .ok");
    if (ok) { e.preventDefault(); ok.click(); }
  }
});

/* ---------------- import / export (Stage 5b) ----------------
   Дані будуються в Python (tactics_manager cores); браузер лише
   віддає файл на download і надсилає вибраний JSON у bridge. */
function downloadBlob(filename, data) {
  const blob = new Blob([JSON.stringify(data, null, 2)],
                        { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename || "tactics.json";
  document.body.appendChild(a);
  a.click();
  setTimeout(function () {
    try { URL.revokeObjectURL(a.href); } catch (_) {}
    if (a.parentNode) a.parentNode.removeChild(a);
  }, 1500);
}

async function doExport(all) {
  const url = all ? "/api/tactics/export_all"
    : ("/api/tactics/export_current?map_id=" +
       encodeURIComponent($("#mapSel").value || ""));
  try {
    const r = await fetch(url);
    if (!r.ok) {
      setStatus("export: " + (r.status === 404
        ? "no drawings on this map" : "error " + r.status));
      return;
    }
    const j = await r.json();
    downloadBlob(j.filename, j.data);
    setStatus("exported: " + (j.filename || "tactics.json"));
  } catch (_) { setStatus("export: bridge error"); }
}

async function postImport(content, decision) {
  try {
    const r = await fetch("/api/tactics/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: content, decision: decision || "" }),
    });
    return await r.json();
  } catch (_) { return null; }
}

function importInfoText(pv) {
  if (pv.kind === "all") {
    return (pv.info || "") + "\n\n" + (pv.choice_msg || "");
  }
  let t = "";
  if (pv.mismatch) {
    t += "Created for '" + (pv.src_map_name || pv.src_map_id || "?") +
         "'. Import to '" + (pv.dst_map || "?") + "'?\n\n";
  }
  t += "Items: " + (pv.items != null ? pv.items : "?") + ". " +
       (pv.choice_msg || "");
  return t;
}

async function onImportFile() {
  const f = $("#impFile").files[0];
  if (!f) return;
  const text = await f.text();
  $("#impFile").value = "";
  const p = await postImport(text, "");
  if (!p) { setStatus("import: bridge error"); return; }
  if (p.elements && window.PaintUI) window.PaintUI.applyPaint(p);
  if (!p.import_preview) {
    setStatus("import error: " + (p.import_error || "unknown"));
    return;
  }
  const pv = p.import_preview;
  const choice = await openModal({
    title: "Import drawings",
    fields: [],
    hint: importInfoText(pv),
    buttons: [
      { label: "Cancel", cls: "alt", value: "cancel" },
      { label: "Merge", cls: "alt", value: "merge" },
      { label: "Replace", cls: "ok", value: "replace" },
    ],
  });
  if (!choice || choice === "cancel") { setStatus("import cancelled"); return; }
  const p2 = await postImport(text, choice);
  if (!p2) { setStatus("import: bridge error"); return; }
  if (p2.elements && window.PaintUI) window.PaintUI.applyPaint(p2);
  if (p2.import_ok) {
    const res = p2.import_result || {};
    if (res.kind === "all") {
      setStatus("imported " + res.src_maps + " maps (total " +
                res.total + " items)");
    } else {
      setStatus("imported " + res.items + " items");
    }
    await loadSchemes();
  } else {
    setStatus("import error: " + (p2.import_error || "unknown"));
  }
}

/* ---------------- community download (Stage 5c) ----------------
   Список і застосування — в Python (painting_palette cores); сторінка
   лише показує фільтри/вибір і повторює download-запити. */
function mkSelect(allLabel, values) {
  const s = document.createElement("select");
  s.className = "sel sm csel";
  const o = document.createElement("option");
  o.value = "";
  o.textContent = allLabel;
  s.appendChild(o);
  values.forEach(function (v) {
    const op = document.createElement("option");
    op.value = v;
    op.textContent = v;
    s.appendChild(op);
  });
  return s;
}

function buildCommunityBody(body, items, selected) {
  const maps = [...new Set(items.map(i => i.map_name).filter(Boolean))].sort();
  const authors = [...new Set(items.map(i => i.author).filter(Boolean))].sort();
  const sources = [...new Set(items.map(i => i.source_name).filter(Boolean))].sort();
  const f = document.createElement("div");
  f.className = "mfilter";
  const sMap = mkSelect("All maps", maps);
  const sAuth = mkSelect("All authors", authors);
  const sSrc = mkSelect("All sources", sources);
  f.appendChild(sMap);
  f.appendChild(sAuth);
  f.appendChild(sSrc);
  body.appendChild(f);
  const list = document.createElement("div");
  list.className = "mlist";
  body.appendChild(list);
  const count = document.createElement("div");
  count.className = "mhint";
  body.appendChild(count);
  function rebuild() {
    list.innerHTML = "";
    let shown = 0;
    items.forEach(function (it) {
      if (sMap.value && it.map_name !== sMap.value) return;
      if (sAuth.value && it.author !== sAuth.value) return;
      if (sSrc.value && it.source_name !== sSrc.value) return;
      shown += 1;
      const row = document.createElement("label");
      row.className = "mrow";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = selected.has(it.scheme_id);
      cb.addEventListener("change", function () {
        if (cb.checked) selected.add(it.scheme_id);
        else selected.delete(it.scheme_id);
        count.textContent = "shown: " + shown + " / " + items.length +
          "; selected: " + selected.size;
      });
      const txt = document.createElement("span");
      txt.textContent = it.map_name + " \u00b7 " + (it.author || "?") +
        " \u00b7 " + (it.comment || "") + " (" + (it.el_count || 0) + ")";
      row.appendChild(cb);
      row.appendChild(txt);
      list.appendChild(row);
    });
    count.textContent = "shown: " + shown + " / " + items.length +
      "; selected: " + selected.size;
  }
  sMap.addEventListener("change", rebuild);
  sAuth.addEventListener("change", rebuild);
  sSrc.addEventListener("change", rebuild);
  rebuild();
}

async function runCommunityDownloads(items) {
  let done = 0;
  for (const it of items) {
    const action = await openModal({
      title: "Download scheme",
      hint: it.map_name + " \u00b7 " + (it.author || "?") +
            "\n" + (it.comment || "") + "\nElements: " + (it.el_count || 0),
      buttons: [
        { label: "Cancel", cls: "alt", value: null },
        { label: "Save to PC", cls: "alt", value: "save_pc" },
        { label: "Add", cls: "alt", value: "add" },
        { label: "Replace", cls: "ok", value: "replace" },
      ],
    });
    if (!action) continue;
    let r = null;
    try {
      const resp = await fetch("/api/community/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scheme_id: it.scheme_id, action: action }),
      });
      r = await resp.json();
    } catch (_) { r = null; }
    if (!r) { setStatus("community: bridge error"); continue; }
    if (r.elements && window.PaintUI) window.PaintUI.applyPaint(r);
    if (r.download_file) downloadBlob(r.download_file.filename, r.download_file.data);
    if (r.download_ok) done += 1;
    else if (r.download_error) setStatus("community: " + r.download_error);
  }
  setStatus("community: downloaded " + done + " scheme(s)");
  if (done) await loadSchemes();
}

async function openCommunityDialog() {
  setStatus("community: loading\u2026");
  let data = null;
  try {
    const r = await fetch("/api/community/schemes", { cache: "no-store" });
    data = r.ok ? await r.json() : null;
  } catch (_) { data = null; }
  if (!data) { setStatus("community: bridge error"); return; }
  const items = data.schemes || [];
  if (!items.length) { setStatus("community: no schemes"); return; }
  const selected = new Set();
  const v = await openModal({
    title: "Community schemes",
    wide: true,
    bodyFn: function (body) { buildCommunityBody(body, items, selected); },
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Download", cls: "ok", value: "dl" },
    ],
  });
  if (v !== "dl") return;
  if (!selected.size) { setStatus("community: nothing selected"); return; }
  await runCommunityDownloads(items.filter(s => selected.has(s.scheme_id)));
}

/* ---------------- publish (Stage 5d) ---------------- */
const PUB_ERR = {
  register_first: "register first",
  not_officer: "only officer can publish",
  no_group: "select a group first",
  no_map: "no map selected",
  no_drawings: "nothing on this map",
  no_drawings_all: "no drawings on any map",
  desc_required: "description required",
  duplicate: "duplicate description for this map",
  publish_failed: "publish failed",
  timeout: "publish timeout",
  bad_scope: "bad scope",
};

async function openPublishDialog(scope) {
  let info = null;
  try {
    const r = await fetch("/api/paint/publish_info", { cache: "no-store" });
    info = r.ok ? await r.json() : null;
  } catch (_) { info = null; }
  if (!info) { setStatus("publish: bridge error"); return; }
  if (!info.registered) { setStatus("publish: register first"); return; }
  const n = scope === "map" ? (info.count_map || 0) : (info.count_all || 0);
  if (!n) {
    setStatus(scope === "map" ? "publish: nothing on this map"
                              : "publish: no drawings anywhere");
    return;
  }
  const title = scope === "map" ? "Publish map" : "Publish all";
  let hint = scope === "map" ? ("Publishing: " + (info.map_name || ""))
                             : ("Publishing " + n + " map(s)");
  if (info.group) {
    hint += "\nGroup: " + info.group.name +
            " (role: " + (info.group.role || "member") + ")";
  }
  await openModal({
    title: title,
    hint: hint,
    bodyFn: function (body) {
      const ta = document.createElement("textarea");
      ta.id = "mDesc";
      ta.rows = 3;
      ta.placeholder = "Description (required)";
      body.appendChild(ta);
      const e = document.createElement("div");
      e.className = "merr";
      e.id = "mDescErr";
      e.style.display = "none";
      body.appendChild(e);
    },
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Publish", cls: "ok", value: "pub" },
    ],
    onButton: async function (val) {
      if (val !== "pub") return true;
      const ta = document.getElementById("mDesc");
      const errEl = document.getElementById("mDescErr");
      function showErr(m) {
        if (!errEl) return;
        errEl.textContent = m || "";
        errEl.style.display = m ? "block" : "none";
      }
      const desc = ta ? ta.value.trim() : "";
      if (!desc) { showErr("Description required"); return false; }
      showErr("");
      setStatus("publish: publishing…");
      let r = null;
      try {
        const resp = await fetch("/api/paint/publish", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scope: scope, description: desc }),
        });
        r = await resp.json();
      } catch (_) { r = null; }
      if (!r) { setStatus("publish: bridge error"); return true; }
      if (r.publish_ok) {
        setStatus("publish: " + (r.publish_msg || "published"));
        return true;
      }
      const key = String(r.publish_error || "");
      setStatus("publish: " +
                (PUB_ERR[key] || r.publish_msg || key || "failed"));
      return true;   // як у Tk: помилка публікації — діалог закривається
    },
  });
}

$("#btnCommunity").addEventListener("click", openCommunityDialog);
$("#btnPublish").addEventListener("click", () => openPublishDialog("map"));
$("#btnPublishAll").addEventListener("click", () => openPublishDialog("all"));
$("#btnImport").addEventListener("click", () => $("#impFile").click());
$("#impFile").addEventListener("change", onImportFile);
$("#btnExport").addEventListener("click", () => doExport(false));
$("#btnExportAll").addEventListener("click", () => doExport(true));

/* ---------------- Stage 5e: base schemes + groups + linked ----------------
   Логіка у Python (D2): base → /api/paint/base*, групи → /api/groups,
   linked-hide → palette action linked_hide. Тут — збір вводу, модалки,
   рендер списків. Діалоги повторюють Tk-поведінку (create/join/manage,
   confirm перед delete). */
let baseCache = null;   /* остання відповідь /api/paint/base_info */
let groupsCache = { active_id: "public", groups: [], token: null };

async function jpost(path, body) {
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    let j = null;
    try { j = await r.json(); } catch (_) { j = null; }
    return { status: r.status, data: j };
  } catch (_) { return { status: 0, data: null }; }
}

/* ---- linked-схеми активної групи (payload.linked → #linked) ---- */
function renderLinked(items) {
  const box = $("#linked");
  if (!box) return;
  if (!items || !items.length) {
    box.className = "dim";
    box.textContent = "no linked schemes";
    return;
  }
  box.className = "";
  box.innerHTML = "";
  items.forEach(it => {
    const row = document.createElement("div");
    row.className = "lrow" + (it.hidden ? " hid" : "");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !it.hidden;   /* checked = показано (як у Tk) */
    cb.title = "show / hide";
    cb.addEventListener("change", async function () {
      const p = await paintApi("linked_hide",
        { sid: it.sid, hidden: !cb.checked });
      if (p && p.linked_error) {
        setStatus("linked: " + p.linked_error);
        cb.checked = !cb.checked;   /* відкат стану */
      } else if (p && p.linked) {
        renderLinked(p.linked);     /* синхронізувати решту рядків */
      }
    });
    const lab = document.createElement("span");
    lab.textContent = it.map_name + " · " + it.updated_at +
                      (it.hidden ? " (hidden)" : "");
    row.appendChild(cb);
    row.appendChild(lab);
    box.appendChild(row);
  });
}
window.UIRenderLinked = renderLinked;

/* ---- group selector (topbar) + token button ---- */

function applyGroups(d) {
  if (!d) return;
  if (d.active_id) groupsCache.active_id = d.active_id;
  if (d.groups) groupsCache.groups = d.groups;
  if (d.token !== undefined) groupsCache.token = d.token;
  const sel = $("#groupSel");
  if (!sel) return;
  sel.innerHTML = "";
  const list = (groupsCache.groups && groupsCache.groups.length)
    ? groupsCache.groups
    : [{ id: "public", label: "Public" }];
  list.forEach(g => {
    const o = document.createElement("option");
    o.value = g.id;
    o.textContent = g.label;
    sel.appendChild(o);
  });
  sel.value = groupsCache.active_id || "public";
  if (sel.selectedIndex < 0 && list.length) sel.value = list[0].id;
  updateTokenBtn();
}

function updateTokenBtn() {
  const btn = $("#btnToken");
  if (!btn) return;
  const t = groupsCache.token;
  if (t && t.role === "officer") {
    btn.hidden = false;
    btn.textContent = "\u{1F4CB} " + (t.code ? t.code.slice(0, 8) : "------");
    btn.style.color = "#ffaa00";
  } else if (t) {
    btn.hidden = false;
    btn.textContent = "\u{1F512}";   /* member — locked */
    btn.style.color = "#666";
  } else {
    btn.hidden = true;               /* Public active — як Tk */
  }
}

async function loadGroups() {
  const st = await jget("/api/groups");
  if (st) applyGroups(st);
}

$("#groupSel").addEventListener("change", async function () {
  const gid = this.value;
  const r = await jpost("/api/groups", { action: "select", group_id: gid });
  const d = r.data;
  if (!d || !d.group_ok) {
    setStatus("group: " + ((d && d.group_error) || "select failed"));
    const sel = $("#groupSel");
    if (sel) sel.value = groupsCache.active_id || "public";
    return;
  }
  applyGroups(d);
  /* елементи перефільтровані у Python (_source) — payload у відповіді */
  if (d.elements && window.PaintUI) window.PaintUI.applyPaint(d);
  if (window.PaintUI && window.PaintUI.refreshMapSel) {
    window.PaintUI.refreshMapSel();   /* список мап з урахуванням групи */
  }
  await loadSchemes();
  const opt = $("#groupSel").selectedOptions[0];
  setStatus("group: " + (opt ? opt.textContent : gid));
});

$("#btnToken").addEventListener("click", async function () {
  const t = groupsCache.token;
  if (!t) return;
  if (t.role !== "officer") { setStatus("group: locked"); return; }
  let code = t.code;
  if (!code) {
    const r = await jpost("/api/groups", { action: "token" });
    const d = r.data;
    if (!d || !d.group_ok) {
      setStatus("group: " + ((d && d.group_error) || "token failed"));
      return;
    }
    code = d.code;
    t.code = code;
    updateTokenBtn();
  }
  try {
    await navigator.clipboard.writeText(code);
    setStatus("group: invite code copied");
  } catch (_) {
    setStatus("group: code " + code);
  }
});

/* ---- Create / Join / Manage ---- */
$("#btnGroupCreate").addEventListener("click", async function () {
  await openModal({
    title: "Create group",
    bodyFn: function (body) {
      const mk = (id, lab) => {
        const l = document.createElement("label");
        l.textContent = lab;
        body.appendChild(l);
        const inp = document.createElement("input");
        inp.type = "text";
        inp.id = id;
        body.appendChild(inp);
      };
      mk("gName", "Group name *");
      mk("gDesc", "Description");
      const e = document.createElement("div");
      e.className = "merr";
      e.id = "gErr";
      e.style.display = "none";
      body.appendChild(e);
    },
    hint: "Closed group: members join by invite code.",
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Create", cls: "ok", value: "ok" },
    ],
    onButton: async function (val) {
      if (val !== "ok") return true;
      const errEl = document.getElementById("gErr");
      const groupErr = m => {
        if (errEl) {
          errEl.textContent = m || "";
          errEl.style.display = m ? "block" : "none";
        }
      };
      const name = (document.getElementById("gName").value || "").trim();
      const desc = (document.getElementById("gDesc").value || "").trim();
      if (name.length < 2) {
        groupErr("Name must be at least 2 characters");
        return false;
      }
      groupErr("");
      const r = await jpost("/api/groups",
        { action: "create", name: name, desc: desc });
      const d = r.data;
      if (!d || !d.group_ok) {
        if (r.status === 0) { setStatus("group: bridge error"); return true; }
        groupErr((d && d.group_error) || "Create failed");
        return false;
      }
      applyGroups(d);
      setStatus("group: created \"" + name + "\" — invite code " + d.code);
      return true;
    },
  });
});

$("#btnGroupJoin").addEventListener("click", async function () {
  await openModal({
    title: "Join group",
    bodyFn: function (body) {
      const l = document.createElement("label");
      l.textContent = "Invite code";
      body.appendChild(l);
      const inp = document.createElement("input");
      inp.type = "text";
      inp.id = "gCode";
      inp.placeholder = "e.g. 3F9A2B";
      body.appendChild(inp);
      const e = document.createElement("div");
      e.className = "merr";
      e.id = "gErr";
      e.style.display = "none";
      body.appendChild(e);
    },
    hint: "Enter the invite code from the group officer.",
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Join", cls: "ok", value: "ok" },
    ],
    onButton: async function (val) {
      if (val !== "ok") return true;
      const errEl = document.getElementById("gErr");
      const groupErr = m => {
        if (errEl) {
          errEl.textContent = m || "";
          errEl.style.display = m ? "block" : "none";
        }
      };
      const code = (document.getElementById("gCode").value || "").trim();
      if (code.length < 3) {
        groupErr("Enter a valid invite code");
        return false;
      }
      groupErr("");
      const r = await jpost("/api/groups", { action: "join", code: code });
      const d = r.data;
      if (!d || !d.group_ok) {
        if (r.status === 0) { setStatus("group: bridge error"); return true; }
        groupErr((d && d.group_error) || "Invalid code");
        return false;
      }
      applyGroups(d);
      setStatus("group: joined \"" + (d.name || "") + "\"");
      return true;
    },
  });
});

function renderManageBody(body, info) {
  /* invite code → clipboard */
  const codeRow = document.createElement("div");
  codeRow.className = "row";
  const codeBtn = document.createElement("button");
  codeBtn.className = "mini blu wide";
  codeBtn.textContent = "Copy invite: " + (info.invite_code || "------");
  codeBtn.addEventListener("click", async () => {
    if (!info.invite_code) return;
    try {
      await navigator.clipboard.writeText(info.invite_code);
      setStatus("group: invite code copied");
    } catch (_) {
      setStatus("group: code " + info.invite_code);
    }
  });
  codeRow.appendChild(codeBtn);
  body.appendChild(codeRow);

  /* members */
  const mh = document.createElement("div");
  mh.className = "mhint";
  mh.textContent = "Members (" + info.members.length + ")";
  body.appendChild(mh);
  info.members.forEach(m => {
    const row = document.createElement("div");
    row.className = "lrow";
    const sp = document.createElement("span");
    sp.textContent = m.nickname + (m.role === "officer" ? " · officer" : "");
    row.appendChild(sp);
    if (m.role !== "officer") {
      const kb = document.createElement("button");
      kb.className = "mini";
      kb.textContent = "Remove";
      kb.addEventListener("click", async () => {
        const rr = await jpost("/api/groups", { action: "kick", uid: m.uid });
        if (rr.data && rr.data.group_ok) {
          row.remove();
          setStatus("group: removed " + m.nickname);
        } else {
          setStatus("group: " +
            ((rr.data && rr.data.group_error) || "remove failed"));
        }
      });
      row.appendChild(kb);
    }
    body.appendChild(row);
  });

  /* group schemes */
  const sh = document.createElement("div");
  sh.className = "mhint";
  sh.textContent = "Group schemes (" + info.schemes.length + ")";
  body.appendChild(sh);
  info.schemes.forEach(s => {
    const row = document.createElement("div");
    row.className = "lrow";
    const sp = document.createElement("span");
    sp.textContent = s.map_name + " · " + s.updated +
                     (s.comment ? " · " + s.comment : "");
    row.appendChild(sp);
    const db = document.createElement("button");
    db.className = "mini";
    db.textContent = "Remove";
    db.addEventListener("click", async () => {
      const rr = await jpost("/api/groups",
        { action: "delete_scheme", sid: s.sid });
      if (rr.data && rr.data.group_ok) {
        row.remove();
        setStatus("group: scheme removed");
      } else {
        setStatus("group: " +
          ((rr.data && rr.data.group_error) || "remove failed"));
      }
    });
    row.appendChild(db);
    body.appendChild(row);
  });
}

$("#btnGroupManage").addEventListener("click", async function () {
  const r = await jpost("/api/groups", { action: "manage_info" });
  const info = r.data;
  if (!info || !info.group_ok) {
    setStatus("group: " + ((info && info.group_error) || "manage failed"));
    return;
  }
  const v = await openModal({
    title: "Manage — " + info.name,
    wide: true,
    hint: info.description || "",
    bodyFn: function (body) { renderManageBody(body, info); },
    buttons: [
      { label: "Close", cls: "alt", value: null },
      { label: "Delete group", cls: "ok", value: "del" },
    ],
  });
  if (v !== "del") return;
  /* окрема модалка підтвердження (одна #modalWrap — вкладених немає) */
  const c = await openModal({
    title: "Delete group",
    hint: "Delete \"" + info.name + "\" and all its schemes? " +
          "This cannot be undone.",
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Delete", cls: "ok", value: "yes" },
    ],
  });
  if (c !== "yes") return;
  const rd = await jpost("/api/groups", { action: "delete_group" });
  const d = rd.data;
  if (!d || !d.group_ok) {
    setStatus("group: " + ((d && d.group_error) || "delete failed"));
    return;
  }
  applyGroups(d);
  if (d.elements && window.PaintUI) window.PaintUI.applyPaint(d);
  if (window.PaintUI && window.PaintUI.refreshMapSel) {
    window.PaintUI.refreshMapSel();
  }
  await loadSchemes();
  setStatus("group: deleted");
});

/* ---- Base: MAKE/REMOVE/DELETE обраної схеми ---- */
async function refreshBaseInfo() {
  const info = $("#baseInfo");
  const tg = $("#btnBaseToggle");
  const del = $("#btnBaseDelete");
  if (!info) return;
  const sel = $("#schemeSel");
  const did = sel ? sel.value : "";
  baseCache = null;
  if (!did || did === "\u2014") {
    info.textContent = "select a scheme";
    info.className = "dim";
    if (tg) { tg.disabled = true; tg.textContent = "MAKE BASE"; }
    if (del) del.disabled = true;
    return;
  }
  let bi = null;
  try {
    const resp = await fetch("/api/paint/base_info?drawing_id=" +
      encodeURIComponent(did), { cache: "no-store" });
    bi = resp.ok ? await resp.json() : null;
  } catch (_) { bi = null; }
  if (!bi || !bi.found) {
    info.textContent = (bi && bi.base_error) ? bi.base_error : "scheme not found";
    info.className = "dim";
    if (tg) { tg.disabled = true; tg.textContent = "MAKE BASE"; }
    if (del) del.disabled = true;
    return;
  }
  baseCache = bi;
  info.textContent = (bi.is_base ? "base scheme: " : "scheme: ") +
                     (bi.name || did) + (bi.admin ? "" : " · admin only");
  info.className = bi.is_base ? "" : "dim";
  if (tg) {
    tg.disabled = !bi.admin;
    tg.textContent = bi.is_base ? "REMOVE FROM BASE" : "MAKE BASE";
  }
  if (del) del.disabled = false;
}

$("#btnBaseToggle").addEventListener("click", async function () {
  const sel = $("#schemeSel");
  const did = sel ? sel.value : "";
  if (!did || !baseCache) return;
  const r = await jpost("/api/paint/base",
    { drawing_id: did, action: "toggle" });
  const d = r.data;
  if (!d || !d.base_ok) {
    setStatus("base: " + ((d && d.base_error) || "toggle failed"));
    return;
  }
  setStatus("base: " + (d.is_base ? "added: " : "removed: ") +
            (d.name || ""));
  await loadSchemes(d.name || null);
});

$("#btnBaseDelete").addEventListener("click", async function () {
  const sel = $("#schemeSel");
  const did = sel ? sel.value : "";
  if (!did || did === "\u2014") return;
  const cur = sel.selectedOptions[0];
  const name = cur ? cur.textContent.replace(/^\u2605 /, "") : did;
  const v = await openModal({
    title: "Delete scheme",
    hint: "Delete \"" + name + "\"? This cannot be undone.",
    buttons: [
      { label: "Cancel", cls: "alt", value: null },
      { label: "Delete", cls: "ok", value: "del" },
    ],
  });
  if (v !== "del") return;
  const r = await jpost("/api/paint/base",
    { drawing_id: did, action: "delete" });
  const d = r.data;
  if (!d || !d.base_ok) {
    setStatus("delete: " + ((d && d.base_error) || "failed"));
    return;
  }
  setStatus("deleted: " + name);
  await loadSchemes();
  /* Tk після видалення вантажить наступну обрану схему — web робить те саме
     через власний load-guard (ядро auto-load не містить) */
  const sel2 = $("#schemeSel");
  if (sel2 && sel2.value && sel2.value !== "\u2014") {
    await doLoad(sel2.value);
  }
});

/* boot */
(async () => {
  await loadState();
  await loadGroups();     /* Stage 5e: groupSel + token button */
  await loadMaps();
  await loadSchemes();
  connectEvents();
})();
