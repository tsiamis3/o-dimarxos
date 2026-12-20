/* =============================================================================
   o-dimarxos · κοινά για αρχική και dashboard: μορφοποίηση, φόρτωση δεδομένων, γραφήματα SVG, tips.
   ============================================================================= */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isNum = (v) => v != null && v !== "" && Number.isFinite(+v);
const f1 = (v) => (isNum(v) ? (+v).toFixed(1) : "–");
const f2 = (v) => (isNum(v) ? (+v).toFixed(2) : "–");
const pc = (v, d = 0) => (isNum(v) ? (100 * v).toFixed(d) + "%" : "–");
const sg = (v, d = 1) => (isNum(v) ? (v > 0 ? "+" : "") + (+v).toFixed(d) : "–");
const tile = (v, l) => `<div class="tile"><div class="v">${v}</div><div class="l">${l}</div></div>`;
const LS = { get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
             set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* - */ } } };

// ----------------------------------------------------------------------------- θέμα (φωτεινό/σκοτεινό)
(function () { const t = LS.get("theme", null); if (t) document.documentElement.dataset.theme = t; })();
function themeToggle() {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next; LS.set("theme", next);
}

// ----------------------------------------------------------------------------- λίγκες
const LEAGUES = {
  NBA: { n: "NBA", s: "basket", ic: "🏀" }, E: { n: "EuroLeague", s: "basket", ic: "🏀" }, U: { n: "EuroCup", s: "basket", ic: "🏀" },
  GBL: { n: "Stoiximan GBL", s: "basket", ic: "🏀" }, WBL2: { n: "Α2 Γυναικών", s: "basket", ic: "🏀" },
  E0: { n: "Premier League", s: "football", ic: "⚽" }, SP1: { n: "La Liga", s: "football", ic: "⚽" }, I1: { n: "Serie A", s: "football", ic: "⚽" },
  D1: { n: "Bundesliga", s: "football", ic: "⚽" }, F1: { n: "Ligue 1", s: "football", ic: "⚽" }, G1: { n: "Super League", s: "football", ic: "⚽" },
};
const lgName = (c) => LEAGUES[c]?.n || c;
const DATA = {};
function loadLeague(code) {
  if (!DATA[code]) DATA[code] = fetch(`data/dash_${code}.json?v=__BUILD__`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  return DATA[code];
}
const getJSON = (u) => fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(r.status)));

// ----------------------------------------------------------------------------- ώρα
const ATH = "Europe/Athens";
function dayLabel(d) {
  if (!d) return "";
  const today = new Date().toLocaleDateString("en-CA", { timeZone: ATH });
  const tm = new Date(Date.now() + 864e5).toLocaleDateString("en-CA", { timeZone: ATH });
  const ys = new Date(Date.now() - 864e5).toLocaleDateString("en-CA", { timeZone: ATH });
  if (d === today) return "Σήμερα"; if (d === tm) return "Αύριο"; if (d === ys) return "Χθες";
  return new Date(d + "T12:00:00").toLocaleDateString("el-GR", { weekday: "short", day: "numeric", month: "short" });
}
const shortDate = (d) => (d ? new Date(d + "T12:00:00").toLocaleDateString("el-GR", { day: "numeric", month: "short" }) : "");

// ----------------------------------------------------------------------------- tips (OLBG, Betarades)
// Τα tips ανανεώνονται κάθε 6 ώρες στο repo· τα διαβάζουμε από εκεί (αλλιώς το αντίγραφο του site)
const TIPS_RAW = "https://raw.githubusercontent.com/tsiamis3/o-dimarxos/main/site/tips.json";
let TIPS = null;
function loadTips() {
  if (!TIPS) TIPS = getJSON(TIPS_RAW + "?t=" + Date.now()).catch(() => getJSON("tips.json?v=__BUILD__")).catch(() => ({ items: [] }));
  return TIPS;
}
// όνομα πρωταθλήματος στις πηγές tips -> κωδικός του σάιτ
const TIP_LG = { "NBA": "NBA", "Euroleague": "E", "EuroLeague": "E", "Euro Cup": "U", "Eurocup": "U", "England Premier League": "E0",
  "Spain La Liga": "SP1", "Spain Primera Liga": "SP1", "Italy Serie A": "I1", "Germany Bundesliga": "D1", "France Ligue 1": "F1",
  "Greece Super League": "G1", "Stoiximan Super League": "G1", "Premier League": "E0", "Α' Ισπανίας": "SP1", "Α' Ιταλίας": "I1",
  "Α' Γερμανίας": "D1", "Α' Γαλλίας": "F1", "Α' Αγγλίας": "E0", "Α' Ελλάδας": "GBL" };
const tipLeague = (t) => TIP_LG[t.league] || null;
const normT = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9α-ω ]/g, " ").split(/\s+/).filter(Boolean);
// ίδια ομάδα: ίδιο τελευταίο όνομα (Lakers, Nuggets) ή ίδιο πρώτο (Man City, Brentford)
function sameTeam(a, b) {
  const x = normT(a), y = normT(b); if (!x.length || !y.length) return false;
  return x[x.length - 1] === y[y.length - 1] || x[0] === y[0] || x.join(" ") === y.join(" ");
}
function tipsFor(tips, lg, home, away) {
  return (tips.items || []).filter((t) => tipLeague(t) === lg && sameTeam(t.home, home) && sameTeam(t.away, away));
}
// tips ταιριασμένα στο build (home.json: g.tips), συμπαγής μορφή. forPick: ετικέτα όταν το tip είναι για άλλη αγορά
function tipLine(t, forPick) {
  if (t.src === "olbg") return `<b>${esc(t.sel === "Draw" ? "Ισοπαλία" : t.sel)}</b> ${t.n}/${t.N} tipsters (${Math.round(100 * t.n / t.N)}%) <span class="muted">· OLBG${forPick && forPick !== "winner" ? " · για τον νικητή" : ""}</span>`;
  const res = isNum(t.pl) ? ` <span class="${t.pl > 0 ? "good" : t.pl < 0 ? "bad" : ""}">${t.pl > 0 ? "✓" : "✗"}</span>` : "";
  return `<b>${esc(t.sel)}</b>${isNum(t.odds) ? " @" + f2(t.odds) : ""}${res} <span class="muted">· Betarades${t.bk ? " (" + esc(t.bk) + ")" : ""}</span>`;
}
function gameTips(g, tips) { return g.tips ? g.tips : tipsFor(tips, g.lg, g.hn, g.an); }
const tipAny = (t, forPick) => (t.src ? tipLine(t, forPick) : tipText(t));
function tipText(t) {
  if (t.source === "olbg") return `<b>${esc(t.selection)}</b> ${t.win_tips}/${t.total_tips} tipsters (${t.pct}%)${isNum(t.odds) ? " @" + f2(t.odds) : ""} <span class="muted">· OLBG</span>`;
  const res = isNum(t.profit) ? ` <span class="${t.profit > 0 ? "good" : t.profit < 0 ? "bad" : ""}">${sg(t.profit, 0)}</span>` : "";
  return `<b>${esc(t.selection)}</b>${isNum(t.odds) ? " @" + f2(t.odds) : ""}${isNum(t.stake) ? ` · stake ${t.stake}` : ""}${res} <span class="muted">· Betarades</span>`;
}

// ----------------------------------------------------------------------------- γραφήματα (SVG, χωρίς βιβλιοθήκες)
function hbars(rows, { fmt = f1, color = "var(--c1)", max = null, base = 0 } = {}) {
  if (!rows.length) return `<div class="empty">Κανένα στοιχείο.</div>`;
  const vals = rows.map((r) => (+r.v || 0) - base), mx = max ?? Math.max(...vals.map(Math.abs), 1e-9);
  return `<div class="hb">${rows.map((r) => `<div class="nm" title="${esc(r.n)}">${esc(r.n)}${r.s ? `<small>${esc(r.s)}</small>` : ""}</div>
    <div class="tr"><i style="width:${Math.max(2, (100 * Math.abs((+r.v || 0) - base)) / mx).toFixed(1)}%;background:${r.c || color}"></i></div><div class="vv">${fmt(r.v)}</div>`).join("")}</div>`;
}
function lineChart(series, { h = 180, fmt = f1, zero = false, labels = null } = {}) {
  const pts = series.flatMap((s) => s.pts);
  if (!pts.length) return `<div class="empty">Χωρίς δεδομένα.</div>`;
  const W = 600, L = 38, R = 10, T = 10, B = 22;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  let y0 = Math.min(...ys), y1 = Math.max(...ys); if (zero) { y0 = Math.min(0, y0); y1 = Math.max(0, y1); }
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const pad = (y1 - y0) * 0.08; y0 -= pad; y1 += pad;
  const x0 = Math.min(...xs), x1 = Math.max(...xs) || 1;
  const X = (x) => L + ((x - x0) / Math.max(1e-9, x1 - x0)) * (W - L - R), Y = (y) => T + (1 - (y - y0) / (y1 - y0)) * (h - T - B);
  let g = `<g class="grid">`;
  for (let i = 0; i <= 3; i++) { const v = y0 + ((y1 - y0) * i) / 3; g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 4}" y="${Y(v) + 3}" text-anchor="end">${fmt(v)}</text>`; }
  g += `</g>`;
  if (zero && y0 < 0 && y1 > 0) g += `<line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--muted)" stroke-dasharray="3 3"/>`;
  if (labels) { const n = labels.length, step = Math.max(1, Math.ceil(n / 6)); labels.forEach((lb, i) => { if (i % step === 0) g += `<text x="${X(i)}" y="${h - 6}" text-anchor="middle">${esc(lb)}</text>`; }); }
  for (const s of series) {
    g += `<path class="ln" stroke="${s.c}" d="${s.pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("")}"/>`;
    const last = s.pts[s.pts.length - 1]; if (last) g += `<circle cx="${X(last[0])}" cy="${Y(last[1])}" r="3" fill="${s.c}"/>`;
  }
  return `<svg class="ch" viewBox="0 0 ${W} ${h}" role="img">${g}</svg>`;
}
function scatter(points, { xl = "", yl = "", invY = false, h = 300, hl = null, fx = f1, fy = f1 } = {}) {
  if (!points.length) return `<div class="empty">Χωρίς δεδομένα.</div>`;
  const W = 600, L = 40, R = 12, T = 12, B = 30;
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)], [y0, y1] = [Math.min(...ys), Math.max(...ys)];
  const px = (x1 - x0) * 0.08 || 1, py = (y1 - y0) * 0.08 || 1;
  const X = (x) => L + ((x - x0 + px) / (x1 - x0 + 2 * px)) * (W - L - R);
  const Y = (y) => { const t = (y - y0 + py) / (y1 - y0 + 2 * py); return T + (invY ? t : 1 - t) * (h - T - B); };
  const mx = xs.reduce((a, b) => a + b, 0) / xs.length, my = ys.reduce((a, b) => a + b, 0) / ys.length;
  let g = `<line x1="${X(mx)}" x2="${X(mx)}" y1="${T}" y2="${h - B}" stroke="var(--line)" stroke-dasharray="4 4"/><line x1="${L}" x2="${W - R}" y1="${Y(my)}" y2="${Y(my)}" stroke="var(--line)" stroke-dasharray="4 4"/>`;
  g += `<text x="${W - R}" y="${h - 6}" text-anchor="end">${esc(xl)} →</text><text x="${L}" y="${T - 2}">${esc(yl)} ${invY ? "↓ καλύτερο" : "↑"}</text>`;
  for (const p of points) {
    const on = hl && hl.includes(p.id);
    g += `<g><circle cx="${X(p.x)}" cy="${Y(p.y)}" r="${on ? 6 : 4.5}" fill="${p.c || "var(--c1)"}" fill-opacity="${on || !hl ? 0.9 : 0.35}"><title>${esc(p.n)}: ${fx(p.x)} / ${fy(p.y)}</title></circle>
      <text class="lbl" x="${X(p.x) + 6}" y="${Y(p.y) + 3}" style="font-size:9px">${esc(p.lab)}</text></g>`;
  }
  return `<svg class="ch" viewBox="0 0 ${W} ${h}" role="img">${g}</svg>`;
}
const spark = (curve, { w = 120, h = 30 } = {}) => {
  if (!curve || curve.length < 2) return "";
  const ys = curve.map((p) => p[1]), y0 = Math.min(0, ...ys), y1 = Math.max(0, ...ys) || 1, n = curve.length - 1;
  const X = (i) => (i / n) * w, Y = (y) => h - 2 - ((y - y0) / (y1 - y0 || 1)) * (h - 4);
  const last = ys[ys.length - 1], c = last >= 0 ? "var(--good)" : "var(--bad)";
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><line x1="0" x2="${w}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--line)"/><path d="${curve.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join("")}" fill="none" stroke="${c}" stroke-width="1.6"/></svg>`;
};
const dots = (seq) => `<span class="dots">${(seq || []).map((x) => `<i class="${x === 1 ? "w1" : x === 0 ? "" : x}"></i>`).join("")}</span>`;
