/* SM WoT Assistant — web UI, Stage 4b: pointer/key/palette -> Python.
 *
 * D2 (docs/web-ui-migration.md): Python лишається джерелом істини — JS
 * надсилає ПОДІЇ у web_bridge, малює painter.py; відповідь (payload з
 * elements/preview/palette) застосовується одним applyPaint — той самий
 * шлях для HTTP-відповідей та SSE 'paint' (глобальні hotkeys ctrl+z /
 * ctrl+a у Python).
 *
 * Паритет-гард:
 *  - координати = CSS px відносно #cv (той самий простір, що й Tk canvas;
 *    _WebCanvasProxy робить winfo_width/height рівним розміру канваса);
 *  - V/Del/Esc/Alt/Ctrl+C/Ctrl+V → /api/paint/key; Ctrl+Z/Ctrl+A НЕ
 *    дублюємо (робить глобальний keyboard lib, головний потік Tk);
 *  - фокус у INPUT/TEXTAREA = V друкує текст (гард як _clipboard_focus_in_field);
 *  - контекстне меню (Edit/Delete) малює HTML — Python-модалка на
 *    прихованому вікні зависла би (_confirm_delete замінено у web-режимі).
 */
"use strict";

(function () {
  var cv = document.getElementById("cv");
  var stage = document.getElementById("stage");
  if (!cv || !stage) return;

  var seq = 0;
  var opQueue = Promise.resolve();   /* серіалізація: press→drag→release */
  var pressing = false;
  var dragSlot = null;   /* найновіше положення, ще не відправлене (drag) */
  var dragBusy = false;  /* drag-запит у польоті — рівно ОДИН за раз */
  var lastW = 0, lastH = 0;
  var ctxMenu = null, ctxIdx = -1;
  var epDrag = null;   /* Phase 3: перетягування однієї опорної точки */

  /* debug-хук для E2E (прецедент: spike __KEYLOG) — не читається UI */
  window.__paint = { seq: 0, sent: [], applied: 0, paletteSent: [], ver: 3 };

  /* ---------------- transport ---------------- */
  function enqueue(fn) {
    opQueue = opQueue.then(fn, fn);
    return opQueue;
  }

  function postJSON(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      if (!r.ok) {
        /* C2: 503/таймаут мають бути видні в консолі (раніше мовчки → null) */
        console.error("[paint] HTTP", r.status, path);
        return null;
      }
      return r.json();
    }).catch(function (err) {
      console.error("[paint] fetch failed", path, err);
      return null;
    });
  }

  function sendEvent(t, x, y, ctrl, shift) {
    /* seq рахується ВСЕРЕДИНІ черги: відповідь на press може підняти seq
       до серверного (last_seq) — наступна подія має взяти ВЖЕ нове
       значення, інакше drag/release їдуть зі старим і падають у duplicate */
    var label = t + ":" + Math.round(x) + "," + Math.round(y);
    return enqueue(function () {
      seq += 1;
      window.__paint.seq = seq;
      window.__paint.sent.push(label);
      return postJSON("/api/paint/event", {
        t: t, x: Math.round(x), y: Math.round(y),
        ctrl: !!ctrl, shift: !!shift, seq: seq,
      }).then(applyPaint);
    });
  }

  /* ---- drag-коалесинг (04.12.2026): один drag у польоті, новіші
     положення ЗАМІНЮЮТЬ очікуюче, а не додаються в чергу. Раніше кожен
     pointermove ставив запит у серіалізовану чергу: при повільній
     відповіді черга росла і елемент відставав від курсора на секунди. */
  function sendDragNow(d) {
    var label = "drag:" + Math.round(d.x) + "," + Math.round(d.y);
    enqueue(function () {
      seq += 1;
      window.__paint.seq = seq;
      window.__paint.sent.push(label);
      return postJSON("/api/paint/event", {
        t: "drag", x: Math.round(d.x), y: Math.round(d.y),
        ctrl: !!d.ctrl, shift: !!d.shift, seq: seq,
      }).then(function (p) { applyPaint(p); dragBusy = false; flushDrag(); });
    });
  }

  function flushDrag() {
    if (dragBusy || !dragSlot) return;
    var d = dragSlot;
    dragSlot = null;
    dragBusy = true;
    sendDragNow(d);
  }

  function sendKey(code, ctrl, shift, phase) {
    return enqueue(function () {
      return postJSON("/api/paint/key", {
        code: code, ctrl: !!ctrl, shift: !!shift, phase: phase || "down",
      }).then(applyPaint);
    });
  }

  function sendPalette(action, value, extra) {
    var body = { action: action, value: value };
    if (extra) for (var k in extra) body[k] = extra[k];
    return enqueue(function () {
      return postJSON("/api/paint/palette", body).then(function (p) {
        applyPaint(p);
        return p;   /* Етап 5a: scheme_* відповіді читає app.js */
      });
    });
  }

  function sendResize() {
    var w = stage.clientWidth, h = stage.clientHeight;
    if (w < 10 || h < 10 || (w === lastW && h === lastH)) return;
    lastW = w; lastH = h;
    enqueue(function () {
      return postJSON("/api/paint/resize", { w: w, h: h }).then(applyPaint);
    });
  }

  /* ---------------- payload -> UI (єдиний шлях) ---------------- */
  function applyPaint(p) {
    if (!p || typeof p !== "object") return;
    /* адаптація seq: сервер — істинний лічильник (reload сторінки скидає
       локальний у 0 — без адаптації всі події падали б у duplicate) */
    if (typeof p.last_seq === "number" && p.last_seq > seq) seq = p.last_seq;
    window.__paint.applied += 1;
    var g = (window.MapView && window.MapView.glue) || null;
    var st = g && g.st;
    /* ВИДІЛЕННЯ — ДО рендера (фікс 04.12.2026): раніше st.sel присвоювався
       ПІСЛЯ g.render(), тому відповідь на видалення малювала крапки зі
       СТАРОГО sel (ghost-handles до наступного кліку). */
    if (st && p.sel !== undefined) st.sel = p.sel;
    if (st && p.palette) {
      /* tool/selAll — для хіт-тесту крапок (select) і шару select-all */
      st.tool = p.palette.tool || null;
      st.selAll = !!p.palette.select_all;
    }
    /* Stage 5e: linked-схеми активної групи (hide/show-список у палітрі) */
    if (p.linked !== undefined && window.UIRenderLinked) {
      window.UIRenderLinked(p.linked);
    }
    var rendered = false;
    if (st && p.moved) {
      /* slim-дельта руху елемента (04.12.2026): патчимо лише переміщені
         coords, без повного списку/palette (повний payload руху = 24 КБ
         і p50 76 мс — елемент відставав від курсора). */
      var mels = (st.els || []).slice();
      for (var mi = 0; mi < p.moved.length; mi++) {
        var mv = p.moved[mi];
        if (!mv || typeof mv.i !== "number" || !mels[mv.i]) continue;
        var patched = Object.assign({}, mels[mv.i], { coords: mv.coords });
        if (mv.text_coords) patched.text_coords = mv.text_coords;
        mels[mv.i] = patched;
      }
      st.els = mels;
      st.primsEls = null;
      if (g.render) { g.render(); rendered = true; }
    }
    if (st && p.elements) {
      var els = (p.elements.local || []).concat(p.elements.group || []);
      st.els = els;
      st.primsEls = null;          /* force rebuild */
      st.preview = p.preview || null;
      /* бойовий автосинк у Tk може перемкнути мапу/режим — слідуємо */
      if (p.map_id && st.mapId !== p.map_id) {
        var sel = document.getElementById("mapSel");
        if (sel) {
          var opt = null;
          for (var i = 0; i < sel.options.length; i++) {
            if (sel.options[i].value === p.map_id) { opt = sel.options[i]; break; }
          }
          if (opt) sel.value = p.map_id;
        }
        if (g.loadMap) g.loadMap(p.map_id);
      } else {
        if (p.mode && st.mode !== p.mode) {
          st.mode = p.mode;
          var r = document.querySelector(
            'input[name="bmode"][value="' + p.mode + '"]');
          if (r) r.checked = true;
        }
        if (g.render) g.render();
      }
      rendered = true;
      var elCount = document.getElementById("elCount");
      if (elCount) elCount.textContent = String(els.length);
    } else if (st && p.preview !== undefined) {
      /* A3 slim-drag: тільки прев'ю — елементи/palette не відправлялись */
      st.preview = p.preview || null;
      if (g.render) { g.render(); rendered = true; }
    }
    /* лише sel змінився (deselect/undo без елементів) — перемалювати крапки */
    if (st && p.sel !== undefined && !rendered && g.render) g.render();
    if (p.palette) syncPalette(p.palette);
    if (p.mode) {
      var rr = document.querySelector('input[name="bmode"][value="' + p.mode + '"]');
      if (rr) rr.checked = true;
    }
  }

  function syncPalette(pal) {
    /* tool buttons: _active_tool_code (str | int POI) */
    var code = pal.tool_code;
    var want = null;
    if (typeof code === "number") want = "x" + code.toString(16);
    else if (typeof code === "string") want = code;
    var btns = document.querySelectorAll(".tbtn");
    for (var i = 0; i < btns.length; i++) {
      btns[i].classList.toggle("on", want !== null && btns[i].dataset.tool === want);
    }
    /* color */
    if (pal.color) {
      var sws = document.querySelectorAll("#swatches .sw");
      for (var j = 0; j < sws.length; j++) {
        sws[j].classList.toggle("on", sws[j].title === pal.color);
      }
      var cp = document.getElementById("colorPrev");
      if (cp) { cp.textContent = "\u25A0"; cp.style.color = pal.color; }
    }
    /* sliders (не чіпаємо, коли користувач тягне) */
    var th = document.getElementById("thRange");
    if (th && document.activeElement !== th && pal.thickness != null) {
      th.value = String(pal.thickness);
      var thVal = document.getElementById("thVal");
      if (thVal) thVal.textContent = String(pal.thickness);
    }
    var sz = document.getElementById("szRange");
    if (sz && document.activeElement !== sz && pal.size != null &&
        Math.abs(parseFloat(sz.value) - pal.size) > 0.05) {
      sz.value = String(pal.size);
      var szVal = document.getElementById("szVal");
      if (szVal) szVal.textContent = Number(pal.size).toFixed(1);
    }
    /* text */
    var ti = document.getElementById("txtIn");
    if (ti && document.activeElement !== ti && (pal.text || "") !== ti.value) {
      ti.value = pal.text || "";
      var tc = document.getElementById("txtCount");
      if (tc) tc.textContent = ti.value.length + "/30";
    }
    /* class checkboxes (command= у Tk — синхронізуємо станом з payload) */
    if (pal.edit && pal.edit.classes) {
      var cls = pal.edit.classes;
      var cbs = document.querySelectorAll("input[data-pcls]");
      for (var k = 0; k < cbs.length; k++) {
        cbs[k].checked = cls.indexOf(cbs[k].dataset.pcls) !== -1;
      }
    }
    /* arrow checkboxes (brush) */
    var as = document.getElementById("arrStart");
    var ae = document.getElementById("arrEnd");
    if (as && pal.edit) as.checked = !!pal.edit.arrow_start;
    if (ae && pal.edit) ae.checked = !!pal.edit.arrow_end;
    /* select-all / delete */
    var all = document.getElementById("btnAll");
    if (all) all.classList.toggle("on", !!pal.select_all);
    var del = document.getElementById("btnDelete");
    if (del) {
      var has = pal.edit_idx >= 0 || !!pal.in_edit ||
                (pal.multi_sel && pal.multi_sel.length > 0) ||
                !!pal.select_all;
      del.disabled = !has;
      del.classList.toggle("dis", !has);
    }
  }

  /* ---------------- pointer ---------------- */
  function evXY(e) {
    var r = cv.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  cv.addEventListener("pointerdown", function (e) {
    if (e.button !== 0) return;
    hideCtx();
    /* Phase 3 (03.12.2026): перетягування ОДНІЄЇ опорної точки виділеного
       елемента. Лише select/без інструмента (щоб marker/arrow не блокував
       малювання) і лише коли крапки видимі (st.sel). press НЕ шлеться —
       локальний рух, commit одним ep_up на pointerup. */
    var g0 = window.MapView && window.MapView.glue;
    var st0 = g0 && g0.st;
    if (st0 && st0.sel && st0.handles && st0.handles.length
        && (st0.tool === null || st0.tool === "select")
        && st0.sel.i !== undefined && st0.sel.i !== null) {
      var c0 = evXY(e);
      var hit = null;
      for (var hi = 0; hi < st0.handles.length; hi++) {
        var h = st0.handles[hi];
        if (Math.hypot(c0.x - h.x, c0.y - h.y) <= 9) { hit = h; break; }
      }
      if (hit) {
        var which = (st0.sel.type === "brush")
          ? (hit.pt === 0 ? "first" : "last")
          : ((st0.sel.type === "text") ? "pt"
             : (hit.pt === 0 ? "start" : "end"));
        epDrag = {
          pt: hit.pt, which: which, i: st0.sel.i,
          orig: (st0.sel.coords || []).slice(),
          coords: (st0.sel.coords || []).slice(),
        };
        try { cv.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ }
        e.preventDefault();
        return;
      }
    }
    try { cv.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ }
    pressing = true;
    var c = evXY(e);
    sendEvent("press", c.x, c.y, e.ctrlKey, e.shiftKey);
  });

  cv.addEventListener("pointermove", function (e) {
    if (epDrag) {
      var gd = window.MapView && window.MapView.glue;
      var st = gd && gd.st;
      if (!st || !gd.render) return;
      var R = window.MapView.imageRect(stage.clientWidth, stage.clientHeight);
      if (!R) return;
      var cd = evXY(e);
      var nx = (cd.x - R.x) / R.size, ny = (cd.y - R.y) / R.size;
      nx = Math.max(0, Math.min(1, nx));
      ny = Math.max(0, Math.min(1, ny));
      var co = epDrag.coords.slice();
      if (epDrag.which === "end" || epDrag.which === "last") {
        co[co.length - 2] = nx; co[co.length - 1] = ny;
      } else {
        co[0] = nx; co[1] = ny;
      }
      epDrag.coords = co;
      st.sel = { type: st.sel.type, coords: co.slice(), i: epDrag.i };
      var els = (st.els || []).slice();
      if (els[epDrag.i]) {
        els[epDrag.i] = Object.assign({}, els[epDrag.i],
                                      { coords: co.slice() });
        st.els = els;
        st.primsEls = null;   /* force rebuild display list */
      }
      gd.render();
      return;
    }
    if (!pressing) return;
    var c = evXY(e);
    dragSlot = { x: c.x, y: c.y, ctrl: e.ctrlKey, shift: e.shiftKey };
    flushDrag();
  });

  function cancelEpDrag() {
    if (!epDrag) return false;
    var g0 = window.MapView && window.MapView.glue;
    var st0 = g0 && g0.st;
    if (st0 && st0.sel) {
      var co0 = epDrag.orig.slice();
      st0.sel = { type: st0.sel.type, coords: co0, i: epDrag.i };
      var els0 = (st0.els || []).slice();
      if (els0[epDrag.i]) {
        els0[epDrag.i] = Object.assign({}, els0[epDrag.i],
                                       { coords: co0.slice() });
        st0.els = els0;
        st0.primsEls = null;
      }
      if (g0.render) g0.render();
    }
    epDrag = null;
    return true;
  }

  function finishDrag(e) {
    if (epDrag) {
      var d0 = epDrag;
      epDrag = null;
      var c0 = evXY(e);
      enqueue(function () {
        seq += 1;
        window.__paint.seq = seq;
        window.__paint.sent.push(
          "ep_up:" + Math.round(c0.x) + "," + Math.round(c0.y));
        return postJSON("/api/paint/event", {
          t: "ep_up", which: d0.which,
          x: Math.round(c0.x), y: Math.round(c0.y), seq: seq,
        }).then(applyPaint);
      });
      return;
    }
    if (!pressing) return;
    pressing = false;
    if (dragSlot) {
      /* очікуючий drag — у чергу ПЕРЕД release (порядок збережено) */
      var d0m = dragSlot;
      dragSlot = null;
      sendDragNow(d0m);
    }
    var c = evXY(e);
    sendEvent("release", c.x, c.y, e.ctrlKey, e.shiftKey);
  }

  cv.addEventListener("pointerup", finishDrag);
  cv.addEventListener("pointercancel", function (e) {
    if (cancelEpDrag()) return;
    finishDrag(e);
  });

  /* right-click: hit-test на сервері → HTML-меню */
  cv.addEventListener("contextmenu", function (e) {
    e.preventDefault();
    var c = evXY(e);
    seq += 1;
    enqueue(function () {
      return postJSON("/api/paint/event", {
        t: "rclick", x: Math.round(c.x), y: Math.round(c.y), seq: seq,
      }).then(function (p) {
        if (p && p.idx >= 0) showCtx(e.clientX, e.clientY, p.idx);
        else hideCtx();
      });
    });
  });

  function ensureCtx() {
    if (ctxMenu) return ctxMenu;
    ctxMenu = document.createElement("div");
    ctxMenu.id = "ctxMenu";
    ctxMenu.style.cssText =
      "position:fixed;z-index:60;display:none;flex-direction:column;" +
      "background:#1a1a1a;border:1px solid #444;min-width:110px;" +
      "font:11px Arial;color:#ddd;box-shadow:0 4px 12px rgba(0,0,0,.6);";
    ["Edit", "Delete"].forEach(function (label) {
      var b = document.createElement("button");
      b.textContent = label;
      b.style.cssText =
        "background:none;border:0;color:inherit;font:inherit;" +
        "text-align:left;padding:7px 12px;cursor:pointer;";
      b.onmouseenter = function () { b.style.background = "#333"; };
      b.onmouseleave = function () { b.style.background = "none"; };
      b.onclick = function () {
        var idx = ctxIdx;
        hideCtx();
        if (idx < 0) return;
        if (label === "Edit") {
          sendPalette("edit_at", idx);
        } else if (window.confirm("Delete element?")) {
          sendPalette("delete_at", idx);
        }
      };
      ctxMenu.appendChild(b);
    });
    document.body.appendChild(ctxMenu);
    return ctxMenu;
  }

  function showCtx(x, y, idx) {
    var m = ensureCtx();
    ctxIdx = idx;
    m.style.display = "flex";
    m.style.left = Math.min(x, window.innerWidth - 120) + "px";
    m.style.top = Math.min(y, window.innerHeight - 80) + "px";
  }

  function hideCtx() {
    ctxIdx = -1;
    if (ctxMenu) ctxMenu.style.display = "none";
  }

  document.addEventListener("pointerdown", function (e) {
    if (ctxMenu && ctxMenu.style.display !== "none" &&
        !ctxMenu.contains(e.target)) hideCtx();
  }, true);

  /* ---------------- keyboard ---------------- */
  document.addEventListener("keydown", function (e) {
    var tag = (e.target && e.target.tagName) || "";
    var inField = tag === "INPUT" || tag === "TEXTAREA";
    if (inField) {
      if (e.code === "Escape") e.target.blur();
      return;   /* V у полі = текст (гард як _clipboard_focus_in_field) */
    }
    if (epDrag) {
      /* Esc під час перетягування крапки = локальний відкат (сервер не
         мутувався, тож стан на диску недоторканий) */
      cancelEpDrag();
      e.preventDefault();
      return;
    }
    var ctrl = e.ctrlKey || e.metaKey;
    /* Ctrl+Z / Ctrl+A: раніше їх ковтав ГЛОБАЛЬНИЙ keyboard lib (suppress=True)
       — система втрачала комбінації скрізь, поки застосунок у трей (фікс
       19.12.2026). Тепер JS шле на сервер сам; браузерне приглушуємо, щоб не
       було подвійного виконання. У полях тексту (inField вище) — нативна
       поведінка без sendKey. */
    if (ctrl && (e.code === "KeyZ" || e.code === "KeyA")) {
      e.preventDefault();
      sendKey(e.code, true, e.shiftKey);
      return;
    }
    if (e.code === "KeyV") {
      e.preventDefault();
      sendKey("KeyV", ctrl, e.shiftKey);
    } else if (e.code === "KeyC" && ctrl) {
      e.preventDefault();
      sendKey("KeyC", true, e.shiftKey);
    } else if (e.code === "Delete") {
      e.preventDefault();
      sendKey("Delete", false, false);
    } else if (e.code === "Escape") {
      hideCtx();
      sendKey("Escape", false, false);
    } else if (e.code === "AltLeft" || e.code === "AltRight") {
      e.preventDefault();
      sendKey(e.code, false, false, "down");
    }
  });

  document.addEventListener("keyup", function (e) {
    if (e.code === "AltLeft" || e.code === "AltRight") {
      var tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      sendKey(e.code, false, false, "up");
    }
  });

  /* ---------------- palette wiring (POST поверх локальних UI-обробників) --- */
  document.addEventListener("click", function (e) {
    var t = e.target.closest ? e.target.closest(".tbtn") : null;
    if (t && t.dataset.tool) {
      window.__paint.paletteSent.push("tool:" + t.dataset.tool);
      sendPalette("tool", t.dataset.tool);
    }
  });

  var swWrap = document.getElementById("swatches");
  if (swWrap) {
    swWrap.addEventListener("click", function (e) {
      var d = e.target.closest(".sw");
      if (d && d.title) sendPalette("color", d.title);
    });
  }

  var th = document.getElementById("thRange");
  if (th) th.addEventListener("input", function () {
    sendPalette("thickness", parseInt(th.value, 10));
  });

  var sz = document.getElementById("szRange");
  if (sz) sz.addEventListener("input", function () {
    sendPalette("size", parseFloat(sz.value));
  });

  var ti = document.getElementById("txtIn");
  if (ti) ti.addEventListener("input", function () {
    sendPalette("text", ti.value);
  });

  var cbs = document.querySelectorAll("input[data-pcls]");
  for (var ci = 0; ci < cbs.length; ci++) {
    (function (cb) {
      cb.addEventListener("change", function () {
        sendPalette("class", cb.dataset.pcls, { checked: cb.checked });
      });
    })(cbs[ci]);
  }

  var arrS = document.getElementById("arrStart");
  if (arrS) arrS.addEventListener("change", function () {
    sendPalette("arrow", null, { field: "start", checked: arrS.checked });
  });
  var arrE = document.getElementById("arrEnd");
  if (arrE) arrE.addEventListener("change", function () {
    sendPalette("arrow", null, { field: "end", checked: arrE.checked });
  });

  var btnAll = document.getElementById("btnAll");
  if (btnAll) btnAll.addEventListener("click", function () {
    sendPalette("select_all", null);
  });

  var btnDel = document.getElementById("btnDelete");
  if (btnDel) btnDel.addEventListener("click", function () {
    if (!btnDel.disabled) sendPalette("delete", null);
  });

  var btnClr = document.getElementById("btnClear");
  if (btnClr) btnClr.addEventListener("click", function () {
    if (window.confirm("Clear ALL elements on this map?")) {
      sendPalette("clear", null);
    }
  });

  /* map combo → той самий шлях що Tk-комбобокс (map_var → on_map_select) */
  var mapSel = document.getElementById("mapSel");
  if (mapSel) {
    mapSel.addEventListener("change", function () {
      var opt = mapSel.selectedOptions[0];
      sendPalette("set_map", mapSel.value, {
        label: opt ? opt.textContent : "",
      });
    });
  }

  /* battle-mode radios → selected_battle_mode + _on_battle_mode_changed */
  Array.prototype.forEach.call(
    document.querySelectorAll('input[name="bmode"]'),
    function (r) {
      r.addEventListener("change", function () {
        sendPalette("battle_mode", r.value).then(function () {
          /* C1: фільтр мап змінився у Python — оновити web-комбо,
             зберігши поточний вибір, якщо мапа лишилась у списку */
          refreshMapSel();
        });
      });
    }
  );

  function refreshMapSel() {
    var sel = document.getElementById("mapSel");
    if (!sel) return;
    var prev = sel.value;
    fetch("/api/maps").then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var maps = d && d.maps;
        if (!maps || !maps.length) return;
        sel.innerHTML = "";
        maps.forEach(function (m) {
          var o = document.createElement("option");
          o.value = m.id;
          o.textContent = m.name;
          sel.appendChild(o);
        });
        var found = false;
        for (var i = 0; i < sel.options.length; i++) {
          if (sel.options[i].value === prev) { found = true; break; }
        }
        if (!found && sel.options.length) {
          /* мапа випала з фільтра нового режиму — перейти на першу */
          sel.value = sel.options[0].value;
          sel.dispatchEvent(new Event("change"));
        }
      }).catch(function () { /* офлайн — лишаємо старий список */ });
  }

  /* ---------------- resize (проксі-геометрія) ---------------- */
  var rsTimer = 0;
  function scheduleResize() {
    if (rsTimer) clearTimeout(rsTimer);
    rsTimer = setTimeout(function () { rsTimer = 0; sendResize(); }, 120);
  }
  window.addEventListener("resize", scheduleResize);
  if (window.ResizeObserver) new ResizeObserver(scheduleResize).observe(stage);

  /* ---------------- boot: state + own SSE ---------------- */
  (function () {
    sendResize();
    enqueue(function () {
      return fetch("/api/paint/state")
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(applyPaint)
        .catch(function () {});
    });
    try {
      var es = new EventSource("/events");
      es.addEventListener("paint", function (ev) {
        try { applyPaint(JSON.parse(ev.data)); } catch (_) {}
      });
    } catch (_) { /* SSE недоступний — HTTP-відповідей досить */ }
  })();

  /* Етап 5a: схеми (save/load/new) керуються з app.js через цей API;
     Етап 5e: refreshMapSel — ресинк комбо мап після зміни групи/режиму */
  window.PaintUI = {
    sendPalette: sendPalette,
    sendKey: sendKey,
    applyPaint: applyPaint,
    refreshMapSel: refreshMapSel,
  };
})();
