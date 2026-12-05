"use strict";
/* Stage 4a — read-only map render for the MAPS view (web-ui migration).
 *
 * Verbatim port of the Tk render chain; source of truth = Python (D2):
 *   map_renderer.py: imageRect / draw_frame / draw_grid / draw_arena_bases
 *                    (letterbox, A-K + 1-0 grid, assault2 fallback)
 *   painter.py:      _render_elements + _dash_runs + _arrow_shape +
 *                    _get_marker_text_pos (element display-list)
 * Golden gate: test_render_parity.py pushes the same real elements through
 * painter._render_elements (RecordingCanvas) and MapView.buildDisplayList
 * (headless Chrome) and requires identical prims at 3 canvas sizes.
 *
 * DOM glue is skipped when #cv is absent (the parity harness runs on
 * about:blank). POI glyph width: golden path = Tk bbox-miss fallback
 * sz*0.8 on BOTH sides; the browser glue passes measureText (glyph width
 * + trunc(4*sc), the same formula as Tk's bbox+int(4*sc) path) so the
 * on-screen row matches real Tk metrics — that fidelity is the manual
 * visual gate, not the golden.
 *
 * Arrowhead geometry: {len, width, notch} * k, k = lw/3 — base corners at
 * len from tip, notch point recessed (len-notch) from tip; matches
 * SmTacticsOverlay.drawArrowShape (mod/src/as3/.../SmTacticsOverlay.as),
 * which was calibrated against desktop Tk (#2020).
 */

var MapView = (function () {
  "use strict";

  /* ---------- map_renderer.py constants ---------- */
  var GRID_BORDER = 20, GRID_COLS = 10, GRID_ROWS = 10;
  var ROW_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "K"];
  var MODE_TO_INTERNAL = {
    Standard: "ctf", Encounter: "domination", Storm: "assault",
    Onslaught: "comp7", OnslaughtLight: "comp7"
  };
  var FRAME_FILL = "#333333", GRID_COLOR = "#777777", BASE_FILL = "#cccccc";

  /* DOM-glue handle (Етап 4b): paint.js отримує st/render/loadMap через
     MapView.glue — у паритет-гарнесі (без #cv) залишається порожнім. */
  var glue = {};

  /* painter._render_elements XVM_SCALE (hex keys as decimal) */
  var XVM_SCALE = {
    43: 0.7, 45: 0.7, 46: 0.7, 58: 0.7, 59: 0.7, 63: 0.7, 66: 0.7,
    69: 0.7, 80: 0.7, 82: 0.7, 92: 0.7, 111: 0.7, 44: 0.7
  };

  /* ---------- letterbox (map_renderer.imageRect) ---------- */
  function imageRect(cw, ch) {
    var sc = Math.min(cw, ch) / 800.0;
    var border = Math.max(5, Math.trunc(GRID_BORDER * sc));
    var size = Math.min(cw, ch) - 2 * border;
    if (size <= 10) return null;
    var map_x = border;
    if (cw > ch) map_x = border + (cw - 2 * border - size) / 2;
    return { x: map_x, y: border, size: size, border: border };
  }

  /* ---------- active bbox (map_renderer._active_bbox) ---------- */
  function activeBbox(data, internalMode) {
    var rootBb = (data && data.boundingBox) || {};
    var modeData = (data && data.gameplayTypes && data.gameplayTypes[internalMode]) || {};
    var nested = modeData.boundingBox;
    if (nested && typeof nested === "object") {
      if (JSON.stringify(nested.bottomLeft) !== JSON.stringify(rootBb.bottomLeft) ||
          JSON.stringify(nested.upperRight) !== JSON.stringify(rootBb.upperRight)) {
        return nested;
      }
    }
    return rootBb;
  }

  function bboxBounds(bbox) {
    var bl = (bbox && bbox.bottomLeft) || [-500.0, -500.0];
    var ur = (bbox && bbox.upperRight) || [500.0, 500.0];
    if (!Array.isArray(bl) || bl.length < 2) bl = [-500.0, -500.0];
    if (!Array.isArray(ur) || ur.length < 2) ur = [500.0, 500.0];
    return { minX: bl[0], minZ: bl[1], maxX: ur[0], maxZ: ur[1] };
  }

  function mkToMap(b, R) {
    var w = b.maxX - b.minX, h = b.maxZ - b.minZ;
    return function (gx, gz) {
      return [R.x + (gx - b.minX) / w * R.size,
              R.y + (b.maxZ - gz) / h * R.size];
    };
  }

  /* ---------- frame (map_renderer.draw_frame) ---------- */
  function frameRects(R, cw) {
    var b = R.border, s = R.size;
    return [
      [0, R.y - b, cw, R.y],
      [0, R.y + s, cw, R.y + s + b],
      [R.x - b, R.y, R.x, R.y + s],
      [R.x + s, R.y, R.x + s + b, R.y + s]
    ];
  }

  /* ---------- grid (map_renderer.draw_grid) -> prims ---------- */
  function gridPrims(data, internalMode, R, cw, ch) {
    var out = [];
    if (!data) return out;
    var b = bboxBounds(activeBbox(data, internalMode));
    var w = b.maxX - b.minX, h = b.maxZ - b.minZ;
    if (w <= 0 || h <= 0) return out;
    var sc = Math.min(cw, ch) / 800.0;
    var border = Math.max(5, Math.trunc(GRID_BORDER * sc));
    var b2 = Math.floor(border / 2);
    var map_x = R.x, map_y = R.y, size = R.size;
    var toMap = mkToMap(b, R);
    var i, gx, gz, pt;

    frameRects(R, cw).forEach(function (r) {
      out.push({ t: "rectf", x1: r[0], y1: r[1], x2: r[2], y2: r[3], c: FRAME_FILL });
    });

    var cellW = w / GRID_COLS, cellH = h / GRID_ROWS;
    for (i = 0; i <= GRID_COLS; i++) {
      gx = b.minX + cellW * i;
      pt = toMap(gx, 0);
      if (map_x <= pt[0] && pt[0] <= map_x + size) {
        out.push({ t: "line", p: [pt[0], map_y, pt[0], map_y + size], w: 1, c: GRID_COLOR });
      }
    }
    for (i = 0; i <= GRID_ROWS; i++) {
      gz = b.maxZ - cellH * i;
      pt = toMap(0, gz);
      if (map_y <= pt[1] && pt[1] <= map_y + size) {
        out.push({ t: "line", p: [map_x, pt[1], map_x + size, pt[1]], w: 1, c: GRID_COLOR });
      }
    }
    for (i = 0; i < GRID_COLS; i++) {
      gx = b.minX + cellW * (i + 0.5);
      pt = toMap(gx, 0);
      var num = String((i + 1) % 10);
      out.push({ t: "text", x: pt[0], y: map_y - b2, s: num, f: "Arial", sz: 9, c: GRID_COLOR, b: false, rot: 0 });
      out.push({ t: "text", x: pt[0], y: map_y + size + b2, s: num, f: "Arial", sz: 9, c: GRID_COLOR, b: false, rot: 0 });
    }
    for (i = 0; i < GRID_ROWS; i++) {
      gz = b.maxZ - cellH * (i + 0.5);
      pt = toMap(0, gz);
      var L = ROW_LETTERS[i];
      out.push({ t: "text", x: map_x - b2, y: pt[1], s: L, f: "Arial", sz: 9, c: GRID_COLOR, b: false, rot: 0 });
      out.push({ t: "text", x: map_x + size + b2, y: pt[1], s: L, f: "Arial", sz: 9, c: GRID_COLOR, b: false, rot: 0 });
    }
    return out;
  }

  /* ---------- arena bases (map_renderer.draw_arena_bases) -> prims ---------- */
  function basesPrims(data, internalMode, R, cw, ch) {
    var out = [];
    if (!data) return out;
    /* bbox BEFORE the assault2 fallback — verbatim order from draw_arena_bases */
    var b = bboxBounds(activeBbox(data, internalMode));
    var w = b.maxX - b.minX, h = b.maxZ - b.minZ;
    if (w <= 0 || h <= 0) return out;
    var gt = data.gameplayTypes || {};
    var mode = internalMode;
    if (!(mode in gt)) {
      if (mode === "assault" && "assault2" in gt) mode = "assault2";
      else return out;
    }
    var modeData = gt[mode] || {};
    var toMap = mkToMap(b, R);
    var scale = Math.min(cw, ch) / 800.0;
    var baseFont = Math.max(10, Math.trunc(60 * scale));
    var spawnFont = Math.max(8, Math.trunc(30 * scale));
    var bases = [];
    (modeData.bases || []).forEach(function (c) {
      if (Array.isArray(c) && c.length >= 2) bases.push(toMap(c[0], c[1]));
    });
    if (!bases.length) return out;
    var rightmost = null;
    if (bases.length > 1) {
      rightmost = Math.max.apply(null, bases.map(function (p) { return p[0]; }));
    }
    bases.forEach(function (p) {
      var angle = (rightmost !== null && p[0] === rightmost) ? 180 : 0;
      out.push({ t: "text", x: p[0], y: p[1], s: String.fromCharCode(0x73),
                 f: "XVMSymbol", sz: baseFont, c: BASE_FILL, b: false, rot: angle });
    });
    (modeData.spawns || []).forEach(function (c) {
      if (!Array.isArray(c) || c.length < 2) return;
      var p = toMap(c[0], c[1]);
      out.push({ t: "text", x: p[0], y: p[1], s: String.fromCharCode(0x44),
                 f: "XVMSymbol", sz: spawnFont, c: BASE_FILL, b: false, rot: 0 });
    });
    return out;
  }

  /* ---------- painter._dash_runs — VERBATIM port ---------- */
  function dashRuns(points, on, off) {
    if (points.length < 4) return [];
    var runs = [], cur = null;
    var px = points[0], py = points[1];
    var need = on, onPhase = true, i = 2;
    while (i + 1 < points.length) {
      var qx = points[i], qy = points[i + 1];
      var seg = Math.sqrt((qx - px) * (qx - px) + (qy - py) * (qy - py));
      var travelled = 0.0;
      while (seg - travelled > 1e-9) {
        var step = Math.min(need, seg - travelled);
        var sx = px + (qx - px) * travelled / seg;
        var sy = py + (qy - py) * travelled / seg;
        travelled += step;
        var nx = px + (qx - px) * travelled / seg;
        var ny = py + (qy - py) * travelled / seg;
        if (onPhase) {
          if (cur === null) cur = [sx, sy];
          cur.push(nx, ny);
        }
        need -= step;
        if (need <= 1e-9) {
          if (onPhase) { runs.push(cur); cur = null; onPhase = false; need = off; }
          else { onPhase = true; need = on; cur = [nx, ny]; }
        }
      }
      px = qx; py = qy; i += 2;
    }
    if (onPhase && cur !== null && cur.length >= 4) runs.push(cur);
    return runs;
  }

  /* ---------- painter._arrow_shape — "%.1f" formatting ---------- */
  function arrowShape(lw) {
    var k = lw / 3.0;
    return (16.0 * k).toFixed(1) + " " + (20.0 * k).toFixed(1) + " " + (6.0 * k).toFixed(1);
  }

  /* ---------- painter._get_marker_text_pos ---------- */
  function markerTextPos(obj, cw, ch, sc) {
    var tc = obj.text_coords;
    if (Array.isArray(tc) && tc.length >= 2) return [tc[0] * cw, tc[1] * ch];
    var coords = obj.coords || [];
    if (obj.type === "brush" && coords.length >= 4) {
      var n = coords.length >> 1, sx = 0, sy = 0;
      for (var i = 0; i < n; i++) { sx += coords[i * 2]; sy += coords[i * 2 + 1]; }
      return [sx / n * cw, sy / n * ch - Math.trunc(10 * sc)];
    }
    if (coords.length >= 4) {
      return [(coords[0] + coords[2]) / 2 * cw,
              (coords[1] + coords[3]) / 2 * ch - Math.trunc(10 * sc)];
    }
    return null;
  }

  /* ---------- painter._render_elements -> display-list ---------- */
  function buildDisplayList(elements, cw, ch, opts) {
    opts = opts || {};
    var screenScale = (opts.screen_scale != null) ? opts.screen_scale : 1.0;
    var measure = opts.measure || null;
    var prims = [];
    if (!elements || !elements.length) return prims;
    var sc = Math.min(cw, ch) / 800.0 * screenScale;

    for (var ei = 0; ei < elements.length; ei++) {
      var obj = elements[ei];
      var objScale = (obj.scale != null) ? obj.scale : 1.0;
      var scEff = sc * objScale;
      var r12 = Math.max(3, Math.trunc(12 * scEff));
      var r4 = Math.max(2, Math.trunc(4 * scEff));
      /* товщина ліній — ЛИШЕ від thickness (фікс 04.12.2026): obj.scale
         масштабує «мальовані елементи» (коло marker, шрифти, POI), але не
         товщину; даші/наконечники стрілок похідні від lw (#2020) */
      var lw = Math.max(1, Math.trunc((obj.thickness != null ? obj.thickness : 3) * sc));
      var mtSz = Math.max(6, Math.trunc(9 * scEff));
      var poiBase = Math.max(12, Math.trunc(48 * scEff));
      var ttSz = Math.max(6, Math.trunc(10 * scEff));

      var c = obj.color;
      var coords = obj.coords || [];
      if (!coords.length && obj.x1 !== undefined) {
        coords = [obj.x1,
                  (obj.y1 != null ? obj.y1 : 0),
                  (obj.x2 != null ? obj.x2 : (obj.x1 != null ? obj.x1 : 0)),
                  (obj.y2 != null ? obj.y2 : (obj.y1 != null ? obj.y1 : 0))];
      }

      if (obj.type === "marker") {
        if (coords.length < 4) continue;
        var kx1 = coords[0] * cw, ky1 = coords[1] * ch,
            kx2 = coords[2] * cw, ky2 = coords[3] * ch;
        dashRuns([kx1, ky1, kx2, ky2], 2.6 * lw, 1.5 * lw).forEach(function (run) {
          prims.push({ t: "line", p: run, w: lw, c: c });
        });
        var md = Math.sqrt((kx2 - kx1) * (kx2 - kx1) + (ky2 - ky1) * (ky2 - ky1));
        var mash = arrowShape(lw);
        var malen = parseFloat(mash.split(" ")[0]);
        var mashArr = mash.split(" ").map(parseFloat);
        if (md > malen) {
          prims.push({ t: "seg",
            p: [kx2 - (kx2 - kx1) / md * malen, ky2 - (ky2 - ky1) / md * malen, kx2, ky2],
            w: lw, c: c, ash: mashArr, ar: "end" });
        } else if (md > 0) {
          prims.push({ t: "seg", p: [kx1, ky1, kx2, ky2],
            w: lw, c: c, ash: mashArr, ar: "end" });
        }
        prims.push({ t: "oval", cx: kx1, cy: ky1, r: r12, w: Math.max(1, lw - 1), c: c });
        prims.push({ t: "ovalf", cx: kx1, cy: ky1, r: r4, c: "white", w: 1 });
        if (obj.text) {
          var mp = markerTextPos(obj, cw, ch, sc);
          if (mp !== null) {
            prims.push({ t: "text", x: mp[0], y: mp[1], s: obj.text,
              f: "Arial", sz: mtSz, c: c, b: true, rot: 0 });
          }
        }
      } else if (obj.type === "arrow") {
        if (coords.length < 4) continue;
        var ax1 = coords[0] * cw, ay1 = coords[1] * ch,
            ax2 = coords[2] * cw, ay2 = coords[3] * ch;
        dashRuns([ax1, ay1, ax2, ay2], 2.6 * lw, 1.5 * lw).forEach(function (run) {
          prims.push({ t: "line", p: run, w: lw, c: c });
        });
        var ad = Math.sqrt((ax2 - ax1) * (ax2 - ax1) + (ay2 - ay1) * (ay2 - ay1));
        var aash = arrowShape(lw);
        var aalen = parseFloat(aash.split(" ")[0]);
        var aashArr = aash.split(" ").map(parseFloat);
        if (ad > aalen) {
          prims.push({ t: "seg",
            p: [ax2 - (ax2 - ax1) / ad * aalen, ay2 - (ay2 - ay1) / ad * aalen, ax2, ay2],
            w: lw, c: c, ash: aashArr, ar: "end" });
        } else if (ad > 0) {
          prims.push({ t: "seg", p: [ax1, ay1, ax2, ay2],
            w: lw, c: c, ash: aashArr, ar: "end" });
        }
        if (obj.text) {
          var mp2 = markerTextPos(obj, cw, ch, sc);
          if (mp2 !== null) {
            prims.push({ t: "text", x: mp2[0], y: mp2[1], s: obj.text,
              f: "Arial", sz: mtSz, c: c, b: true, rot: 0 });
          }
        }
      } else if (obj.type === "brush") {
        if (coords.length < 4) continue;
        var flat = [];
        for (var fi = 0; fi < coords.length; fi++) {
          flat.push(fi % 2 === 0 ? coords[fi] * cw : coords[fi] * ch);
        }
        dashRuns(flat, 2.6 * lw, 1.5 * lw).forEach(function (run) {
          prims.push({ t: "line", p: run, w: lw, c: c });
        });
        var bash = arrowShape(lw);
        var balen = parseFloat(bash.split(" ")[0]);
        var bashArr = bash.split(" ").map(parseFloat);
        if (obj.arrow_start && flat.length >= 4) {
          var bx0 = flat[0], by0 = flat[1], bx1 = flat[2], by1 = flat[3];
          var bd = Math.sqrt((bx1 - bx0) * (bx1 - bx0) + (by1 - by0) * (by1 - by0));
          if (bd > 0) {
            var btl = Math.min(balen, bd);
            prims.push({ t: "seg",
              p: [bx0, by0, bx0 + (bx1 - bx0) / bd * btl, by0 + (by1 - by0) / bd * btl],
              w: lw, c: c, ash: bashArr, ar: "start" });
          }
        }
        if (obj.arrow_end && flat.length >= 4) {
          var n = flat.length;
          var ex0 = flat[n - 4], ey0 = flat[n - 3],
              ex1 = flat[n - 2], ey1 = flat[n - 1];
          var ed = Math.sqrt((ex1 - ex0) * (ex1 - ex0) + (ey1 - ey0) * (ey1 - ey0));
          if (ed > 0) {
            var etl = Math.min(balen, ed);
            prims.push({ t: "seg",
              p: [ex1 - (ex1 - ex0) / ed * etl, ey1 - (ey1 - ey0) / ed * etl, ex1, ey1],
              w: lw, c: c, ash: bashArr, ar: "end" });
          }
        }
        if (obj.text) {
          var bp = markerTextPos(obj, cw, ch, sc);
          if (bp !== null) {
            prims.push({ t: "text", x: bp[0], y: bp[1], s: obj.text,
              f: "Arial", sz: mtSz, c: c, b: true, rot: 0 });
          }
        }
      } else if (obj.type === "dot") {
        if (coords.length < 2) continue;
        var dsz = Math.max(2, Math.trunc((obj.size != null ? obj.size : 2) * scEff));
        var dx = coords[0] * cw, dy = coords[1] * ch;
        prims.push({ t: "rectf", x1: dx - dsz, y1: dy - dsz, x2: dx + dsz, y2: dy + dsz, c: c });
      } else if (obj.type === "zone") {
        if (coords.length < 6) continue;
        var zflat = [];
        for (var zi = 0; zi < coords.length; zi++) {
          zflat.push(zi % 2 === 0 ? coords[zi] * cw : coords[zi] * ch);
        }
        var wz = lw - 1;
        /* Python _dash_runs(points, 2.6*wz, 1.5*wz) never terminates when
         * wz==0 (lw==1); zones are absent from current data — guard the port. */
        if (wz >= 1) {
          dashRuns(zflat.concat(zflat.slice(0, 2)), 2.6 * wz, 1.5 * wz).forEach(function (run) {
            prims.push({ t: "line", p: run, w: wz, c: c });
          });
        }
      } else if (obj.type === "text") {
        if (coords.length < 2) continue;
        var tx = coords[0] * cw, ty = coords[1] * ch;
        var poi = obj.poi || [];
        if (typeof poi === "string") {
          poi = poi.indexOf("xvm_") === 0 ? [parseInt(poi.split("_")[1], 16)] : [];
        }
        if (poi.length) {
          var items = [], totalW = 0;
          for (var pi = 0; pi < poi.length; pi++) {
            var code = poi[pi];
            if (code === "tree") {
              var tsz = Math.trunc(poiBase * 0.5);
              var tw = tsz + Math.trunc(4 * sc);
              items.push({ tree: true, sz: tsz, w: tw });
              totalW += tw;
              continue;
            }
            var gsz = Math.trunc(poiBase * (XVM_SCALE[code] != null ? XVM_SCALE[code] : 1.0));
            var gw = measure ? measure(code, gsz, sc) : gsz * 0.8;
            items.push({ code: code, sz: gsz, w: gw });
            totalW += gw;
          }
          var currX = tx - totalW / 2;
          for (var ii = 0; ii < items.length; ii++) {
            var it = items[ii];
            var cx = currX + it.w / 2;
            if (it.tree) {
              prims.push({ t: "text", x: cx, y: ty, s: String.fromCharCode(0xF18C),
                f: "FontAwesome", sz: it.sz, c: c, b: false, rot: 0 });
            } else {
              prims.push({ t: "text", x: cx, y: ty, s: String.fromCharCode(it.code),
                f: "XVMSymbol", sz: it.sz, c: "black", b: false, rot: 0 });
              prims.push({ t: "text", x: cx, y: ty, s: String.fromCharCode(it.code),
                f: "XVMSymbol", sz: it.sz - Math.max(2, Math.trunc(4 * sc)),
                c: c, b: false, rot: 0 });
            }
            currX += it.w;
          }
        }
        var caption = obj.text;
        if (caption) {
          var capY = ty + (poi.length ? Math.trunc(15 * sc) : 0);
          prims.push({ t: "text", x: tx, y: capY, s: caption, f: "Arial", sz: ttSz,
            c: c, b: true, rot: 0 });
        }
      }
    }
    return prims;
  }

  /* ---------- canvas2d renderer (display-list -> pixels) ---------- */
  function renderPrims(ctx, prims, ox, oy) {
    ctx.save();
    ctx.translate(ox, oy);
    ctx.lineJoin = "round";   /* Tk canvas joinstyle=round default */
    ctx.lineCap = "butt";     /* Tk capstyle=butt default */
    for (var i = 0; i < prims.length; i++) {
      var p = prims[i];
      if (p.t === "line") {
        ctx.beginPath();
        ctx.moveTo(p.p[0], p.p[1]);
        for (var j = 2; j < p.p.length; j += 2) ctx.lineTo(p.p[j], p.p[j + 1]);
        ctx.strokeStyle = p.c; ctx.lineWidth = p.w; ctx.stroke();
      } else if (p.t === "seg") {
        ctx.beginPath();
        ctx.moveTo(p.p[0], p.p[1]);
        ctx.lineTo(p.p[2], p.p[3]);
        ctx.strokeStyle = p.c; ctx.lineWidth = p.w; ctx.stroke();
        /* head: base corners at len from tip, notch recessed (len-notch);
         * geometry from SmTacticsOverlay.drawArrowShape (#2020) */
        var tipx = p.ar === "start" ? p.p[0] : p.p[2];
        var tipy = p.ar === "start" ? p.p[1] : p.p[3];
        var ox2 = p.ar === "start" ? p.p[2] : p.p[0];
        var oy2 = p.ar === "start" ? p.p[3] : p.p[1];
        var dx = tipx - ox2, dy = tipy - oy2;
        var dd = Math.sqrt(dx * dx + dy * dy);
        if (dd > 0) {
          var ux = dx / dd, uy = dy / dd;
          var L = p.ash[0], W = p.ash[1], N = p.ash[2];
          var half = W / 2;
          var bcx = tipx - ux * L, bcy = tipy - uy * L;
          var ncx = tipx - ux * (L - N), ncy = tipy - uy * (L - N);
          var nx = -uy, ny = ux;
          ctx.beginPath();
          ctx.moveTo(tipx, tipy);
          ctx.lineTo(bcx + nx * half, bcy + ny * half);
          ctx.lineTo(ncx, ncy);
          ctx.lineTo(bcx - nx * half, bcy - ny * half);
          ctx.closePath();
          ctx.fillStyle = p.c; ctx.fill();
        }
      } else if (p.t === "oval") {
        ctx.beginPath();
        ctx.arc(p.cx, p.cy, p.r, 0, Math.PI * 2);
        ctx.strokeStyle = p.c; ctx.lineWidth = p.w; ctx.stroke();
      } else if (p.t === "ovalf") {
        ctx.beginPath();
        ctx.arc(p.cx, p.cy, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.c; ctx.fill();
      } else if (p.t === "rectf") {
        ctx.fillStyle = p.c;
        ctx.fillRect(p.x1, p.y1, p.x2 - p.x1, p.y2 - p.y1);
      } else if (p.t === "text") {
        var sz = Math.max(1, p.sz);   /* Tk rejects size<=0; prim keeps raw (parity) */
        ctx.font = (p.b ? "bold " : "") + sz + "px " + p.f;
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        if (p.rot) {
          ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.rot * Math.PI / 180);
          ctx.fillStyle = p.c; ctx.fillText(p.s, 0, 0); ctx.restore();
        } else {
          ctx.fillStyle = p.c; ctx.fillText(p.s, p.x, p.y);
        }
      }
    }
    ctx.restore();
  }

  /* ---------- DOM glue (skipped when #cv is absent — parity harness) ---------- */
  function initGlue() {
    var cv = document.getElementById("cv");
    var stage = document.getElementById("stage");
    if (!cv || !stage) return;
    var ctx = cv.getContext("2d");
    var hint = document.getElementById("stageHint");
    var mcv = document.createElement("canvas");
    var mctx = mcv.getContext("2d");
    var st = { mapId: null, mode: "Standard", img: null, data: null,
               els: null, prims: null, primsEls: null, primsSize: -1 };

    function measureGlyph(code, sz, sc) {
      /* Tk real-bbox path: glyph bbox + int(4*sc) */
      mctx.font = sz + "px XVMSymbol";
      return mctx.measureText(String.fromCharCode(code)).width + Math.trunc(4 * sc);
    }

    /* Реальна «фарба» гліфа (ink-box), а не em: XVM-іконки займають різну
       частку em (код 45 — ~34%, код 65 — ~80%), тому ореол від font-size
       виглядав величезним навколо маленьких іконок (05.12.2026). */
    var _inkCache = {};
    function glyphInk(code, sz) {
      var key = code + ":" + sz;
      if (Object.prototype.hasOwnProperty.call(_inkCache, key)) {
        return _inkCache[key];
      }
      mctx.font = sz + "px XVMSymbol";
      var m = mctx.measureText(String.fromCharCode(code));
      var l = m.actualBoundingBoxLeft, r = m.actualBoundingBoxRight;
      var a = m.actualBoundingBoxAscent, d = m.actualBoundingBoxDescent;
      var ink = null;
      if (isFinite(l) && isFinite(r) && isFinite(a) && isFinite(d)) {
        var w = Math.abs(l) + Math.abs(r);
        var h = Math.abs(a) + Math.abs(d);
        if (w > 0 && h > 0) ink = Math.max(w, h);
      }
      _inkCache[key] = ink;
      return ink;
    }

    function currentMode() {
      var r = document.querySelector('input[name="bmode"]:checked');
      return r ? r.value : "Standard";
    }

    function getJSON(url) {
      return fetch(url).then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
    }

    /* маркер виділеного елемента (03.12.2026): НЕ рамка навколо об'єкта, а
       біло-сірі точки-маніпулятори на опорних точках (під елементами —
       користувач просив «під елементи, без кольорів»). marker/arrow —
       обидва кінці, brush — перша й остання, text/POI — одна точка.
       Повертає екранні позиції крапок для хіт-тесту (st.handles). */
    function drawSelection(sel, R, idxHint) {
      if (!sel || !sel.coords || sel.coords.length < 2) return [];
      var c = sel.coords, pts = [];
      if (sel.type === "brush") {
        if (c.length >= 4) {
          pts = [[c[0], c[1]], [c[c.length - 2], c[c.length - 1]]];
        }
      } else if (sel.type === "text") {
        pts = [[c[0], c[1]]];
      } else if (c.length >= 4) {
        pts = [[c[0], c[1]], [c[2], c[3]]];
      }
      /* Розмір крапок (04-05.12.2026): лінії — фіксовані 4px (тонкі, крапки
         видно); text з POI-іконками — кільце на 3px більше за РЕАЛЬНУ «фарбу»
         гліфа (ink-box, не em: інакше маленькі іконки потопають у великому
         колі) + світліша обводка краю.
         idxHint — для select-all (елемент передається напряму). */
      var haloR = 4, coreR = 4.5, edge = false;
      if (sel.type === "text") {
        var el = (st && st.els)
          ? (typeof sel.i === "number" ? st.els[sel.i]
             : (typeof idxHint === "number" ? st.els[idxHint] : null))
          : null;
        var poi = el && el.poi ? el.poi : [];
        if (typeof poi === "string") {
          poi = poi.indexOf("xvm_") === 0 ? [1] : [];
        }
        if (el && el.scale != null && poi && poi.length) {
          var objScale = el.scale;
          var scR = (R.size || 0) / 800.0;
          var poiBase = Math.max(12, Math.trunc(48 * scR * objScale));
          var inkMax = 0;
          for (var qi = 0; qi < poi.length; qi++) {
            var qcode = poi[qi];
            if (qcode === "tree") {
              inkMax = Math.max(inkMax, Math.trunc(poiBase * 0.5));
              continue;
            }
            var gsz = Math.trunc(poiBase *
              (XVM_SCALE[qcode] != null ? XVM_SCALE[qcode] : 1.0));
            var ink = glyphInk(qcode, gsz);
            inkMax = Math.max(inkMax, ink != null ? ink : gsz);
          }
          haloR = Math.max(4, inkMax / 2 + 3);
          edge = true;
        }
      }
      var out = [];
      for (var i = 0; i < pts.length; i++) {
        var x = R.x + pts[i][0] * R.size;
        var y = R.y + pts[i][1] * R.size;
        out.push({ x: x, y: y });
        ctx.beginPath();
        ctx.arc(x, y, haloR, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255,255,255,0.16)";
        ctx.fill();
        if (edge) {
          ctx.lineWidth = 1;
          ctx.strokeStyle = "rgba(255,255,255,0.35)";
          ctx.stroke();
        }
        ctx.beginPath();
        ctx.arc(x, y, coreR, 0, Math.PI * 2);
        ctx.fillStyle = "#f2f2f2";
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = "#8f8f8f";
        ctx.stroke();
      }
      return out;
    }

    function render() {
      var cssW = stage.clientWidth, cssH = stage.clientHeight;
      if (cssW < 10 || cssH < 10) return;
      var dpr = window.devicePixelRatio || 1;
      var pw = Math.round(cssW * dpr), ph = Math.round(cssH * dpr);
      if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, cssW, cssH);
      var R = imageRect(cssW, cssH);
      if (!R) return;
      ctx.fillStyle = FRAME_FILL;
      frameRects(R, cssW).forEach(function (r) {
        ctx.fillRect(r[0], r[1], r[2] - r[0], r[3] - r[1]);
      });
      if (st.img) {
        try { ctx.drawImage(st.img, R.x, R.y, R.size, R.size); } catch (_) {}
      }
      if (st.data) {
        var internal = MODE_TO_INTERNAL[st.mode] || "ctf";
        var layer = gridPrims(st.data, internal, R, cssW, cssH)
          .concat(basesPrims(st.data, internal, R, cssW, cssH));
        renderPrims(ctx, layer, 0, 0);
      }
      /* шар виділення — ПІД елементами (03.12.2026): крапки-маніпулятори
         видимого виділеного елемента; при select-all — на всіх елементах.
         st.handles — екранні позиції для хіт-тесту перетягування точки. */
      st.handles = [];
      if (st.sel) {
        var hs = drawSelection(st.sel, R);
        for (var hi = 0; hi < hs.length; hi++) {
          st.handles.push({ pt: hi, x: hs[hi].x, y: hs[hi].y });
        }
      } else if (st.selAll && st.els && st.els.length) {
        for (var si = 0; si < st.els.length; si++) {
          drawSelection(st.els[si], R, si);
        }
      }
      if (st.els && st.els.length) {
        if (st.primsEls !== st.els || st.primsSize !== R.size) {
          st.prims = buildDisplayList(st.els, R.size, R.size, { measure: measureGlyph });
          st.primsEls = st.els; st.primsSize = R.size;
        }
        renderPrims(ctx, st.prims, R.x, R.y);
      }
      /* прев'ю в процесі drag (Етап 4b): pts вже в CSS px (canvas.coords Tk),
         конвертуємо в нормалізовані — той самий шлях buildDisplayList */
      if (st.preview && st.preview.pts && st.preview.pts.length >= 4) {
        try {
          var pv = st.preview;
          var pvEl = {
            type: (pv.tool === "brush") ? "brush" : "arrow",
            coords: [], color: pv.color || "#ffaa00",
            thickness: pv.thickness || 3, scale: 1, text: ""
          };
          for (var pi = 0; pi < pv.pts.length; pi += 2) {
            pvEl.coords.push((pv.pts[pi] - R.x) / R.size,
                             (pv.pts[pi + 1] - R.y) / R.size);
          }
          renderPrims(ctx,
            buildDisplayList([pvEl], R.size, R.size, { measure: measureGlyph }),
            R.x, R.y);
        } catch (_) { /* прев'ю не критичне для рендеру */ }
      }
      if (hint) hint.classList.toggle("hide", !!st.img);
    }

    function loadMap(id) {
      if (!id) return;
      st.mapId = id;
      st.mode = currentMode();
      st.img = null;
      var variant = (st.mode === "Onslaught" || st.mode === "OnslaughtLight")
        ? "?variant=comp7" : "";
      var img = new Image();
      img.onload = function () { st.img = img; render(); };
      img.onerror = function () {
        if (variant) {
          var img2 = new Image();
          img2.onload = function () { st.img = img2; render(); };
          img2.onerror = function () { st.img = null; render(); };
          img2.src = "/api/map_image/" + id;
        } else { st.img = null; render(); }
      };
      img.src = "/api/map_image/" + id + variant;
      getJSON("/api/map_data/" + id).then(function (js) {
        /* endpoint returns the entry UNWRAPPED (jsonify(entry)), not {id: entry} */
        st.data = (js && typeof js === "object" && !js.error) ? js : null;
        render();
      });
      getJSON("/api/paint/display_list?map_id=" + encodeURIComponent(id)).then(function (js) {
        st.els = ((js && js.local) || []).concat((js && js.group) || []);
        st.primsEls = null;   /* force rebuild */
        render();
      });
    }

    document.querySelectorAll('input[name="bmode"]').forEach(function (r) {
      r.addEventListener("change", function () { if (st.mapId) loadMap(st.mapId); });
    });
    var mapSel = document.getElementById("mapSel");
    mapSel.addEventListener("change", function () { loadMap(mapSel.value); });
    glue.st = st;
    glue.render = render;
    glue.loadMap = loadMap;
    var mo = new MutationObserver(function () {
      if (mapSel.options.length && !st.mapId && mapSel.value) {
        loadMap(mapSel.value);
        mo.disconnect();
      }
    });
    mo.observe(mapSel, { childList: true });
    if (window.ResizeObserver) new ResizeObserver(function () { render(); }).observe(stage);
    window.addEventListener("resize", render);
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(function () { render(); });
    }
    render();
  }

  if (typeof document !== "undefined" && document.getElementById("cv")) {
    initGlue();
  }

  return {
    imageRect: imageRect,
    activeBbox: activeBbox,
    bboxBounds: bboxBounds,
    frameRects: frameRects,
    gridPrims: gridPrims,
    basesPrims: basesPrims,
    dashRuns: dashRuns,
    arrowShape: arrowShape,
    markerTextPos: markerTextPos,
    buildDisplayList: buildDisplayList,
    renderPrims: renderPrims,
    MODE_TO_INTERNAL: MODE_TO_INTERNAL,
    glue: glue
  };
})();
