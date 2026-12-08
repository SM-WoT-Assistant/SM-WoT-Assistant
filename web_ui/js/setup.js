/* SM WoT Assistant — web UI Stage 6: SETUP view (tiles, filters, tank detail).
   Data comes from /api/setup/* — Python cores in stats_ai.py (D2: logic in
   Python, JS only renders). Search debounce 500ms mirrors the Tk entry trace. */
"use strict";

const S6 = {
  q: "",
  tiers: new Set(),
  classes: new Set(),
  nations: new Set(),
  filters: null,
  loaded: false,
  detail: null,
  timer: null,
};

function s6esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------------- filters row (built once from /api/setup/filters) -------- */
async function setupLoadFilters() {
  if (S6.filters) return S6.filters;
  S6.filters = await jget("/api/setup/filters");
  if (S6.filters) renderSetupFilters();
  return S6.filters;
}

function s6toggle(set, key, btn) {
  if (set.has(key)) { set.delete(key); btn.classList.remove("on"); }
  else { set.add(key); btn.classList.add("on"); }
}

function renderSetupFilters() {
  const f = S6.filters;
  const tierRow = document.getElementById("tierRow");
  const classRow = document.getElementById("classRow");
  const nationRow = document.getElementById("nationRow");
  tierRow.innerHTML = "";
  classRow.innerHTML = "";
  nationRow.innerHTML = "";

  (f.tiers || []).forEach(t => {
    const b = document.createElement("button");
    b.className = "fbtn";
    b.textContent = t.roman;
    b.title = "Tier " + t.roman;
    b.addEventListener("click", () => { s6toggle(S6.tiers, t.key, b); setupReload(); });
    tierRow.appendChild(b);
  });

  const glyphs = f.class_glyphs || {};
  (f.classes || []).forEach(c => {
    const b = document.createElement("button");
    b.className = "fbtn xvm";
    b.textContent = glyphs[c] || c;
    b.title = c;
    b.addEventListener("click", () => { s6toggle(S6.classes, c, b); setupReload(); });
    classRow.appendChild(b);
  });

  (f.nations || []).forEach(n => {
    const b = document.createElement("button");
    b.className = "fbtn";
    b.title = n.key;
    if (n.flag) {
      const sp = document.createElement("span");
      sp.className = "nflag";
      sp.style.backgroundImage = "url(/api/icons/" + n.flag + ")";
      b.appendChild(sp);
    } else {
      b.textContent = n.key.slice(0, 2);
    }
    b.addEventListener("click", () => { s6toggle(S6.nations, n.key, b); setupReload(); });
    nationRow.appendChild(b);
  });

  if (f.search_placeholder) {
    document.getElementById("tankSearch").placeholder = f.search_placeholder;
  }
}

/* ---------------- tiles ---------------- */
function setupQueryString() {
  const p = new URLSearchParams();
  if (S6.q) p.set("search", S6.q);
  if (S6.tiers.size) p.set("tier", [...S6.tiers].join(","));
  if (S6.classes.size) p.set("class", [...S6.classes].join(","));
  if (S6.nations.size) p.set("nation", [...S6.nations].join(","));
  return p.toString();
}

async function setupLoadTiles() {
  const qs = setupQueryString();
  const d = await jget("/api/setup/tiles" + (qs ? "?" + qs : ""));
  const wrap = document.getElementById("tiles");
  if (!d) { wrap.innerHTML = '<div class="tempty">BRIDGE OFFLINE</div>'; return; }
  renderSetupTiles(d);
}

function renderSetupTiles(d) {
  const wrap = document.getElementById("tiles");
  wrap.innerHTML = "";
  if (!d.items || !d.items.length) {
    wrap.innerHTML = '<div class="tempty">' + s6esc(d.empty_msg || "NO TANKS FOUND") + "</div>";
    return;
  }
  const glyphs = (S6.filters && S6.filters.class_glyphs) || {};
  d.items.forEach(it => {
    const el = document.createElement("div");
    el.className = "tile" + (it.prem ? " prem" : "");
    el.title = it.clean_name || it.name;
    const flag = it.flag
      ? '<span class="tflag" style="background-image:url(/api/icons/' + s6esc(it.flag) + ')"></span>'
      : '<span class="tflag"></span>';
    let iconHtml = "";
    if (it.icon) {
      const c = it.crop;
      if (c && (1 - c.l - c.r) > 0.02 && (1 - c.t - c.b) > 0.02) {
        /* alpha-bbox: видимий танк вписується в бокс 246x186 (contain),
           без обрізання самого танка; бокс = контент плитки 260 (padding 6) */
        const Wc = 246, Hc = 186;
        const vw = 1 - c.l - c.r;
        const vh = 1 - c.t - c.b;
        const r = (vw * 380) / (vh * 304);      /* пропорції джерела 380x304 */
        let dispW, dispH;
        if (r * Hc > Wc) { dispW = Wc; dispH = Wc / r; }
        else { dispH = Hc; dispW = Hc * r; }
        const imgW = dispW / vw;
        const imgH = dispH / vh;
        const left = (Wc - dispW) / 2 - c.l * imgW;
        const top = (Hc - dispH) / 2 - c.t * imgH;
        iconHtml = '<div class="ticonbox"><img class="ticon" src="/api/icons/'
          + s6esc(it.icon) + '" style="left:' + left.toFixed(1) + "px;top:"
          + top.toFixed(1) + "px;width:" + imgW.toFixed(1) + "px;height:"
          + imgH.toFixed(1) + 'px" onerror="this.parentNode.remove()"></div>';
      } else {
        iconHtml = '<div class="ticonbox"><img class="ticon cover" '
          + 'src="/api/icons/' + s6esc(it.icon)
          + '" onerror="this.parentNode.remove()"></div>';
      }
    }
    el.innerHTML =
      '<div class="tmeta">' + flag +
        '<span class="troman">' + s6esc(it.roman) + "</span>" +
        '<span class="tcls">' + s6esc(glyphs[it.cls] || it.cls) + "</span>" +
      "</div>" +
      '<div class="ticonwrap">' + iconHtml + "</div>" +
      '<div class="tname">' + s6esc(it.name) + "</div>";
    el.addEventListener("click", () => setupOpenTank(it.tag));
    wrap.appendChild(el);
  });
}

/* ---------------- detail ---------------- */
async function setupOpenTank(tag) {
  setStatus("setup: loading " + tag);
  const t = await jget("/api/setup/tank/" + encodeURIComponent(tag));
  if (!t || t.error) {
    setStatus("setup: " + ((t && t.error) || "load failed"));
    return;
  }
  S6.detail = tag;
  renderTankDetail(t);
  document.getElementById("tiles").hidden = true;
  document.getElementById("setupFilters").hidden = true;
  document.getElementById("tankSearch").hidden = true;
  document.getElementById("btnSetupBack").hidden = false;
  document.getElementById("tankDetail").hidden = false;
  const sv = document.getElementById("setupView");
  if (sv) sv.scrollTop = 0;
  setStatus("setup: " + (t.name || tag));
}

function setupCloseDetail() {
  S6.detail = null;
  const d = document.getElementById("tankDetail");
  d.hidden = true;
  d.innerHTML = "";
  document.getElementById("tiles").hidden = false;
  document.getElementById("setupFilters").hidden = false;
  document.getElementById("tankSearch").hidden = false;
  document.getElementById("btnSetupBack").hidden = true;
}

function setupReload() {
  if (S6.detail) setupCloseDetail();
  setupLoadTiles();
}

function s6section(title, body) {
  if (!body) return "";
  return '<div class="dsec"><div class="dsec-t">' + s6esc(title || "") + "</div>" + body + "</div>";
}

function s6itemsRow(items, num, label) {
  if (!items || !items.length) return "";
  const badges = items.map(im => {
    const cnt = im.count > 0 ? '<b class="cnt">' + im.count + "</b>" : "";
    return '<span class="li" title="' + s6esc(im.title || im.raw) + '">' +
      (im.icon ? '<img src="/api/icons/' + s6esc(im.icon) + '" alt="">' : "") + cnt + "</span>";
  }).join("");
  const head = num
    ? '<span class="lnum">' + s6esc(num) + '</span><span class="llab dim">' + s6esc(label || "") + "</span>"
    : "";
  return '<div class="lrow">' + head + badges + "</div>";
}

function renderTankDetail(t) {
  const el = document.getElementById("tankDetail");
  const glyphs = (S6.filters && S6.filters.class_glyphs) || {};
  const flag = t.flag
    ? '<span class="tflag" style="background-image:url(/api/icons/' + s6esc(t.flag) + ')"></span>'
    : '<span class="tflag"></span>';

  /* hero: великий образ танка + назва/метаданные (паритет з Tk-деталкою) */
  let h = '<div class="dhero">' +
    (t.icon
      ? '<div class="dhero-img"><img src="/api/icons/' + s6esc(t.icon) + '" alt=""></div>'
      : "") +
    '<div class="dhero-info">' +
      '<div class="dname">' + s6esc(t.name) + "</div>" +
      '<div class="dmeta">' + flag +
        '<span class="droman">' + s6esc(t.roman) + "</span>" +
        '<span class="dcls">' + s6esc(glyphs[t.cls] || t.cls) + "</span>" +
        (t.prem ? '<span class="dprem">PREM</span>' : "") +
        '<span class="dtier dim">Tier ' + s6esc(t.roman) + "</span>" +
      "</div>" +
    "</div></div>";

  let tth = "";
  if (t.tth_rows && t.tth_rows.length) {
    tth = '<div class="dgrid">' + t.tth_rows.map(r =>
      '<div class="trow" title="' + s6esc(r.label) + '">' +
        (r.icon ? '<img src="/api/icons/' + s6esc(r.icon) + '" alt="">' : "") +
        '<span class="tlab dim">' + s6esc(r.label) + "</span>" +
        '<span class="tval">' + s6esc(r.value) + "</span>" +
      "</div>").join("") + "</div>";
  }

  const loadout = s6section((t.sections || {}).equipment,
    s6itemsRow(t.equipment_1, "1", t.loadout_main) +
    s6itemsRow(t.equipment_2, "2", t.loadout_alt)) +
    s6section((t.sections || {}).consumables,
      s6itemsRow(t.consumables_1, "1", t.loadout_main) +
      s6itemsRow(t.consumables_2, "2", t.loadout_alt)) +
    s6section((t.sections || {}).ammo, s6itemsRow(t.ammo, "", ""));

  h += '<div class="dcols"><div>' + tth + "</div><div>" + loadout + "</div></div>";

  let crewH = "";
  const crew = t.crew || [];
  if (crew.length) {
    crewH = s6section((t.sections || {}).crew, crew.map(cd => {
      const role = cd.role_icon
        ? '<img class="crole" src="/api/icons/' + s6esc(cd.role_icon) + '" alt="">'
        : '<span class="dim">' + s6esc(cd.role) + "</span>";
      const also = (cd.also_icons || []).map(x =>
        '<img class="calso" src="/api/icons/' + s6esc(x) + '" alt="">').join("");
      const perks = (cd.primary || []).map(sk =>
        '<span class="li perk" title="' + s6esc(sk.title || sk.raw) + '">' +
          (sk.icon ? '<img src="/api/icons/' + s6esc(sk.icon) + '" alt="">' : "") +
        "</span>").join("") +
        (cd.secondary || []).map(sk =>
          '<span class="li perk sec" title="' + s6esc(sk.title || sk.raw) + '">' +
            (sk.icon ? '<img src="/api/icons/' + s6esc(sk.icon) + '" alt="">' : "") +
          "</span>").join("");
      return '<div class="crow"><div class="chead">' + role + also +
        '</div><div class="cperks">' + perks + "</div></div>";
    }).join(""));
  }

  let fmH = "";
  const fms = t.field_mods || [];
  if (fms.length) {
    fmH = s6section((t.sections || {}).field_mod, fms.map(fm => {
      const li = fm.left || {};
      const ri = fm.right || {};
      const cell = (im, on) =>
        '<span class="fmi' + (on ? " on" : "") + '" title="' + s6esc(im.icon || "") + '">' +
          (im.icon ? '<img src="/api/icons/' + s6esc(im.icon) + '" alt="">' : "") + "</span>";
      return '<div class="fmrow">' + cell(li, !!li.sel) + cell(ri, !!ri.sel) + "</div>";
    }).join(""));
  }

  if (crewH || fmH) {
    h += '<div class="dcols"><div>' + crewH + "</div><div>" + fmH + "</div></div>";
  }

  el.innerHTML = h;
}

/* ---------------- boot / hooks ---------------- */
window.setupOnShow = async function setupOnShow() {
  await setupLoadFilters();
  if (!S6.loaded) {
    S6.loaded = true;
    await setupLoadTiles();
  }
};

document.addEventListener("DOMContentLoaded", () => {
  const search = document.getElementById("tankSearch");
  search.addEventListener("input", e => {
    clearTimeout(S6.timer);
    S6.timer = setTimeout(() => {
      S6.q = e.target.value.trim();
      setupReload();
    }, 500);
  });
  document.getElementById("btnSetupBack").addEventListener("click", () => {
    setupCloseDetail();
    setupLoadTiles();
  });
});
