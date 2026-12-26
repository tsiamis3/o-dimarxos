/* =============================================================================
   o-dimarxos · σελίδα ομάδας (team.html?l=E&t=OLY) και παίκτη (player.html?l=E&p=P003469).
   Δεδομένα: data/prof_<λίγκα>.json, logs_, shots_ (scripts/profiles.py) + dash_<λίγκα>.json.
   ============================================================================= */
"use strict";
const ORD = (n) => (n ? n + "ο" : "–"), ORDF = (n) => (n ? n + "η" : "–");
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const P1 = (v) => pc(v, 1);
const tip = (s) => ` data-tip="${esc(s)}"`;

// διαθεσιμότητα: κλειδί -> [ετικέτα φίλτρου, κλάση]
const STATUS = { g: ["Παραπάνω χρόνος", "g"], n: ["Κανονικά", "n"], y: ["Αμφίβολοι", "y"], r: ["Δεν παίζουν", "r"] };
function statusText(p) {
  if (p.s === "r") return "Δεν παίζει";
  if (p.s === "y") return "Αμφίβολος";
  if (p.s === "g") return `+${Math.round(p.em - p.min)}′ πάνω`;
  return "Κανονικά";
}

// στατιστικά ομάδας: [κλειδί, ετικέτα, μορφή, κατεύθυνση (1 μεγαλύτερο καλύτερο, -1 μικρότερο, 0 ουδέτερο)]
const TEAM_STATS = {
  basket: [["net", "Net rating", sg, 1], ["ortg", "Επίθεση /100 κατ.", f1, 1], ["drtg", "Άμυνα /100 κατ.", f1, -1], ["efg", "Ευστοχία eFG%", P1, 1], ["o_efg", "eFG% αντιπάλων", P1, -1],
    ["p3", "Τρίποντα %", P1, 1], ["tov", "Λάθη %", P1, -1], ["orb", "Επιθ. ριμπάουντ %", P1, 1], ["ftr", "Βολές ανά σουτ", f2, 1], ["ast", "Ασίστ", f1, 1], ["stl", "Κλεψίματα", f1, 1], ["pace", "Ρυθμός", f1, 0], ["par3", "Μερίδιο τριπόντων", P1, 0]],
  football: [["ppg", "Βαθμοί/αγώνα", f2, 1], ["gfpg", "Γκολ υπέρ", f2, 1], ["gapg", "Γκολ κατά", f2, -1], ["sh", "Σουτ", f1, 1], ["o_sh", "Σουτ αντιπάλων", f1, -1], ["sot", "Στην εστία", f1, 1],
    ["o_sot", "Στην εστία αντιπάλων", f1, -1], ["cor", "Κόρνερ", f1, 1], ["o_cor", "Κόρνερ αντιπάλων", f1, -1], ["yel", "Κίτρινες", f1, -1], ["fls", "Φάουλ", f1, 0], ["o25", "Over 2.5", (v) => pc(v), 0], ["btts", "Γκολ-γκολ", (v) => pc(v), 0]],
};
// στατιστικά παίκτη για τα εκατοστημόρια
const PLAYER_STATS = {
  basket: [["pts", "Πόντοι", f1, 1], ["reb", "Ριμπάουντ", f1, 1], ["ast", "Ασίστ", f1, 1], ["stl", "Κλεψίματα", f1, 1], ["blk", "Κοψίματα", f1, 1], ["tov", "Λάθη", f1, -1], ["pir", "Αξιολόγηση (PIR)", f1, 1],
    ["ts", "Ευστοχία TS%", P1, 1], ["p3", "Τρίποντα %", P1, 1], ["m3", "Τρίποντα/αγώνα", f1, 1], ["ft", "Βολές %", P1, 1], ["usg", "Usage", P1, 0], ["pm", "+/−", sg, 1]],
  football: [["g90", "Γκολ /90′", f2, 1], ["a90", "Ασίστ /90′", f2, 1], ["sh90", "Σουτ /90′", f2, 1], ["sot90", "Στην εστία /90′", f2, 1], ["fs90", "Κέρδισε φάουλ /90′", f2, 1], ["fc90", "Έκανε φάουλ /90′", f2, -1], ["mt", "Λεπτά σεζόν", (v) => String(v), 1]],
  keeper: [["sv90", "Αποκρούσεις /90′", f2, 1], ["gc90", "Γκολ που δέχτηκε /90′", f2, -1], ["mt", "Λεπτά σεζόν", (v) => String(v), 1]],
};

// ----------------------------------------------------------------------------- tooltip: ποντίκι, πληκτρολόγιο, άγγιγμα
class Tip {
  constructor() {
    this.el = document.createElement("div"); this.el.className = "tipbox"; this.el.hidden = true; document.body.appendChild(this.el);
    const show = (e) => { const t = e.target.closest?.("[data-tip]"); t ? this.show(t) : this.hide(); };
    document.addEventListener("pointerover", show); document.addEventListener("focusin", show); document.addEventListener("click", show);
    window.addEventListener("scroll", () => this.hide(), { passive: true, capture: true });
  }
  hide() { this.el.hidden = true; }
  show(t) {
    this.el.textContent = t.dataset.tip; this.el.hidden = false;
    const r = t.getBoundingClientRect(), b = this.el.getBoundingClientRect();
    this.el.style.left = Math.max(6, Math.min(innerWidth - b.width - 6, r.left + r.width / 2 - b.width / 2)) + "px";
    this.el.style.top = (r.top - b.height - 8 > 4 ? r.top - b.height - 8 : r.bottom + 8) + "px";
  }
}

// ----------------------------------------------------------------------------- γραφήματα στο πραγματικό πλάτος του κουτιού
class Charts {
  constructor() {
    this.fns = {};
    let w = innerWidth, id;
    addEventListener("resize", () => { if (innerWidth !== w) { w = innerWidth; clearTimeout(id); id = setTimeout(() => this.draw(), 120); } });
  }
  slot(key, fn) { this.fns[key] = fn; return `<div class="cslot" data-ch="${key}"></div>`; }
  draw(key) { for (const el of $$("[data-ch]")) if (!key || el.dataset.ch === key) el.innerHTML = this.fns[el.dataset.ch](Math.max(260, el.clientWidth)); }

  /** ράβδοι ανά αγώνα + κινούμενος μ.ο. 5 αγώνων + οριζόντιες γραμμές αναφοράς. rows: [{v, tip, lab, c}], refs: [{v, l}] */
  static games(W, rows, { refs = [], fmt = f1, h = 210, signed = false } = {}) {
    if (!rows.length) return `<div class="empty">Κανένας αγώνας ακόμη.</div>`;
    const L = 30, R = 8, T = 12, B = 22, vs = rows.map((r) => r.v);
    let y1 = Math.max(...vs, ...refs.map((r) => r.v), 1) * 1.08, y0 = signed ? Math.min(0, ...vs) * 1.08 : Math.min(0, ...vs);
    const Y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (h - T - B), bw = (W - L - R) / rows.length, X = (i) => L + bw * (i + .5);
    const raw = (y1 - y0) / 4, mag = 10 ** Math.floor(Math.log10(raw)), step = Math.max(y1 > 4 ? 1 : 0, [1, 2, 5, 10].map((k) => k * mag).find((k) => k >= raw));
    let g = `<g class="grid">`;
    for (let v = Math.ceil(y0 / step) * step; v <= y1; v += step) g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 5}" y="${Y(v) + 3}" text-anchor="end">${+v.toFixed(1)}</text>`;
    g += `</g>`;
    const w = Math.min(22, Math.max(2, bw - 2));
    rows.forEach((r, i) => {
      const a = Y(Math.max(0, r.v)), b = Y(Math.min(0, r.v)), hh = Math.max(1.5, b - a);
      g += `<rect x="${X(i) - w / 2}" y="${a}" width="${w}" height="${hh}" rx="${Math.min(3, w / 3)}" fill="${r.c || "var(--c1)"}" fill-opacity=".45"/>`;
    });
    for (const r of refs) g += `<line x1="${L}" x2="${W - R}" y1="${Y(r.v)}" y2="${Y(r.v)}" stroke="var(--muted)" stroke-dasharray="${r.dash || "5 4"}"/>`;
    const ma = rows.map((_, i) => (i < 2 ? null : mean(vs.slice(Math.max(0, i - 4), i + 1))));
    let d = ""; ma.forEach((v, i) => { if (v != null) d += `${d ? "L" : "M"}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; });
    if (d) g += `<path class="ln" stroke="var(--c2)" d="${d}"/>`;
    const every = Math.max(1, Math.ceil(rows.length / Math.max(2, Math.floor(W / 80))));
    rows.forEach((r, i) => { if (i % every === 0) g += `<text x="${X(i)}" y="${h - 6}" text-anchor="${i ? "middle" : "start"}">${esc(r.lab)}</text>`; });
    rows.forEach((r, i) => { g += `<rect x="${X(i) - bw / 2}" y="${T}" width="${bw}" height="${h - T - B}" fill="transparent"${tip(r.tip + (ma[i] != null ? ` · μ.ο. 5 αγώνων ${fmt(ma[i])}` : ""))}/>`; });
    return `<svg class="ch" width="${W}" height="${h}" viewBox="0 0 ${W} ${h}" role="img">${g}</svg>`;
  }

  /** διασπορά λίγκας με μία έμφαση. pts: [{x, y, n, on, near}] */
  static cloud(W, pts, { xl, yl, fx = f1, fy = f1, invY = false, h = 300 } = {}) {
    if (pts.length < 3) return `<div class="empty">Λίγα δεδομένα ακόμη.</div>`;
    const L = 40, R = 12, T = 22, B = 34, xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const ext = (a) => { const lo = Math.min(...a), hi = Math.max(...a), p = (hi - lo) * .07 || 1; return [lo - p, hi + p]; };
    const [x0, x1] = ext(xs), [y0, y1] = ext(ys), X = (v) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
    const Y = (v) => { const t = (v - y0) / (y1 - y0); return T + (invY ? t : 1 - t) * (h - T - B); };
    const mx = mean(xs), my = mean(ys);
    let g = `<line x1="${X(mx)}" x2="${X(mx)}" y1="${T}" y2="${h - B}" stroke="var(--line)"/><line x1="${L}" x2="${W - R}" y1="${Y(my)}" y2="${Y(my)}" stroke="var(--line)"/>
      <text x="${L}" y="12">${esc(yl)} ↑</text><text x="${W - R}" y="${h - 4}" text-anchor="end">${esc(xl)} →</text>
      <text x="${L - 4}" y="${Y(my) + 3}" text-anchor="end">${fy(my)}</text><text x="${X(mx)}" y="${h - B + 13}" text-anchor="middle">${fx(mx)}</text>`;
    const used = [];
    for (const p of [...pts].sort((a, b) => (a.on || 0) - (b.on || 0))) {
      g += `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="${p.on ? 7 : 4}" fill="${p.on ? "var(--c2)" : "var(--c1)"}" fill-opacity="${p.on ? 1 : .35}" stroke="var(--surface)" stroke-width="${p.on ? 2 : 1}"/>`;
    }
    for (const p of [...pts].sort((a, b) => (b.on || 0) - (a.on || 0))) {
      if (!p.lab) continue;
      const w = p.lab.length * (p.on ? 7 : 5.6), rt = X(p.x) + 9 + w < W, bx = rt ? X(p.x) + 9 : X(p.x) - 9 - w, by = Y(p.y);
      if (!p.on && used.some(([a, b, c]) => bx < a + c && bx + w > a && Math.abs(by - b) < 11)) continue;
      used.push([bx, by, w]);
      g += `<text x="${rt ? bx : X(p.x) - 9}" y="${by + 3.5}" text-anchor="${rt ? "start" : "end"}" ${p.on ? 'class="lbl" style="font-size:12px"' : ""}>${esc(p.lab)}</text>`;
    }
    for (const p of pts) g += `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="11" fill="transparent"${tip(`${p.n}: ${fx(p.x)} / ${fy(p.y)}`)}/>`;
    return `<svg class="ch" width="${W}" height="${h}" viewBox="0 0 ${W} ${h}" role="img">${g}</svg>`;
  }

  /** ραντάρ. axes: [σύντομο όνομα], series: [{v: [0–100 ή null], c: χρώμα, n: όνομα, ref: 1 = διακεκομμένη αναφορά, tip: (i) => κείμενο}] */
  static radar(W, axes, series) {
    const w = Math.min(W, 460), h = w * .84, cx = w / 2, cy = h / 2 + 4, R = Math.min(w * .3, h * .37), n = axes.length;
    const at = (i, r) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; };
    const poly = (f) => axes.map((_, i) => at(i, f(i)).map((v) => v.toFixed(1)).join(",")).join(" ");
    let g = "";
    for (const k of [25, 50, 75, 100]) g += `<polygon points="${poly(() => (R * k) / 100)}" fill="none" stroke="var(--line)" stroke-width="${k === 100 ? 1.4 : 1}"/>`;
    axes.forEach((a, i) => {
      const [x, y] = at(i, R), [lx, ly] = at(i, R + 12), dx = lx - cx;
      g += `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="var(--line)"/>`;
      const L = a.length > 11 && a.includes(" ") ? [a.slice(0, a.lastIndexOf(" ")), a.slice(a.lastIndexOf(" ") + 1)] : [a], y0 = ly + (ly < cy - R * .5 ? -(L.length - 1) * 12 : ly > cy + R * .5 ? 8 : 0);
      g += L.map((t, j) => `<text x="${lx}" y="${y0 + 3 + j * 12}" text-anchor="${Math.abs(dx) < 8 ? "middle" : dx > 0 ? "start" : "end"}">${esc(t)}</text>`).join("");
    });
    for (const s of series) g += `<polygon points="${poly((i) => (R * Math.max(2, s.v[i] ?? 0)) / 100)}" fill="${s.ref ? "none" : s.c}" fill-opacity=".2" stroke="${s.c}" stroke-width="${s.ref ? 1.5 : 2}" stroke-linejoin="round"${s.ref ? ' stroke-dasharray="4 4"' : ""}/>`;
    for (const s of series) if (!s.ref) axes.forEach((_, i) => { const [x, y] = at(i, (R * Math.max(2, s.v[i] ?? 0)) / 100); g += `<circle cx="${x}" cy="${y}" r="4" fill="${s.c}" stroke="var(--surface)" stroke-width="1.5"/>`; });
    axes.forEach((a, i) => { const [x, y] = at(i, R * .72); g += `<circle cx="${x}" cy="${y}" r="${R * .3}" fill="transparent"${tip(`${a}: ` + series.map((s) => `${s.n} ${s.v[i] ?? "–"}`).join(" · "))}/>`; });
    return `<svg class="ch" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(series.map((s) => s.n + ": " + axes.map((a, i) => `${a} ${s.v[i] ?? "–"}`).join(", ")).join(". "))}">${g}</svg>`;
  }

  /** χάρτης σουτ: μέγεθος εξαγώνου = συχνότητα, χρώμα = ευστοχία σε σχέση με τη λίγκα στο ίδιο σημείο */
  static shots(W, S, pid, nba) {
    const mine = S.players[pid]; if (!mine?.length) return `<div class="empty">Χωρίς σουτ.</div>`;
    const w = Math.min(W, 520), k = w / 15.4, h = 11.2 * k, X = (x) => (x + 7.7) * k, Y = (y) => h - (y + 1.6) * k * .9;
    const lg = Object.fromEntries(S.league.hex.map(([q, r, n, m]) => [q + "," + r, m / n])), mx = Math.max(...mine.map((x) => x[2]).sort((a, b) => a - b).slice(0, -1), 2);
    const R3 = nba ? 7.24 : 6.75, C3 = nba ? 6.7 : 6.6, yc = Math.sqrt(R3 ** 2 - C3 ** 2), P = (a) => a.map(([x, y], i) => `${i ? "L" : "M"}${X(x).toFixed(1)} ${Y(y).toFixed(1)}`).join("");
    const arc = (r, a0, a1) => Array.from({ length: 41 }, (_, i) => { const a = a0 + ((a1 - a0) * i) / 40; return [r * Math.cos(a), r * Math.sin(a)]; });
    const th = Math.asin(yc / R3);
    let g = `<g fill="none" stroke="var(--muted)" stroke-opacity=".55" stroke-width="1.2"><path d="${P([[-7.6, -1.575], [7.6, -1.575]])}"/><path d="${P([[-2.45, -1.575], [-2.45, 4.225], [2.45, 4.225], [2.45, -1.575]])}"/>
      <path d="${P([[-C3, -1.575], ...arc(R3, Math.PI - th, th), [C3, -1.575]])}"/><path d="${P(arc(1.25, 0, Math.PI))}"/><path d="${P(arc(.23, 0, 2 * Math.PI))}"/><path d="${P([[-.9, -.4], [.9, -.4]])}"/></g>`;
    for (const [q, r, n, m] of mine) {
      const x = S.hex * Math.sqrt(3) * (q + r / 2), y = S.hex * 1.5 * r, L = lg[q + "," + r] ?? .4, d = (m + 10 * L) / (n + 10) - L;   // μικρό δείγμα -> προς τη λίγκα
      const s = S.hex * k * .94 * (.32 + .68 * Math.sqrt(Math.min(1, n / mx))), c = Math.abs(d) < .04 ? "var(--muted)" : d > 0 ? "var(--c1)" : "var(--c2)";
      const pts = Array.from({ length: 6 }, (_, i) => { const a = Math.PI / 6 + (i * Math.PI) / 3; return `${(X(x) + s * Math.cos(a)).toFixed(1)},${(Y(y) + s * Math.sin(a) * .9).toFixed(1)}`; });
      g += `<polygon points="${pts.join(" ")}" fill="${c}" fill-opacity="${Math.abs(d) < .04 ? .45 : Math.min(.95, .45 + 4 * Math.abs(d))}"${tip(`${m}/${n} (${pc(m / n)}) · λίγκα ${pc(L)}`)}/>`;
    }
    return `<svg class="ch court" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img">${g}</svg>`;
  }
}

// ----------------------------------------------------------------------------- κοινή βάση των δύο σελίδων
class ProfilePage {
  constructor(D, F) {
    for (const p of F.players) p.ovr = p.rt?.o ?? null;
    this.D = D; this.F = F; this.code = F.code; this.foot = F.sport === "football"; this.ch = new Charts();
    this.byId = Object.fromEntries(F.players.map((p) => [p.id, p]));
  }
  tn(t) { return this.F.teams[t]?.n || t; }
  ab(t) { return this.F.teams[t]?.ab || String(t).slice(0, 3); }
  link(t, txt) { return this.F.teams[t] ? `<a href="${teamUrl(this.code, t)}">${esc(txt || this.tn(t))}</a>` : esc(txt || t); }
  badge(t) { const x = this.F.teams[t] || {}; return `<span class="tb" style="background:${x.c1};color:${x.fg}">${esc(x.ab)}</span>`; }
  sec(title, sub, body) { return body ? `<div class="sec"><h2>${title}</h2>${sub ? `<span class="muted small">${sub}</span>` : ""}</div>${body}` : ""; }
  teamRows() {
    if (!this.foot) return this.D.team_stats || [];
    const st = Object.fromEntries(this.D.standings.map((s) => [s.t, s]));
    return this.D.team_stats.map((t) => { const s = st[t.t]; return { ...t, gfpg: s.gf / s.gp, gapg: s.ga / s.gp, ppg: s.pts / s.gp }; });
  }
  foota() {
    const F = this.F;
    $("#foot").innerHTML = `Ενημέρωση δεδομένων: ${esc(F.updated)} UTC${F.inj_at ? ` · λίστα τραυματιών ESPN: ${esc(F.inj_at)} UTC` : ""}`;
  }
  /** πώς βγαίνουν τα χρώματα */
  how() {
    const F = this.F, p = F.play.map((x) => Math.round(100 * x));
    const src = F.src === "injury" ? "Κόκκινο και κίτρινο βγαίνουν από τη λίστα τραυματιών του ESPN, και για όσους δεν είναι σε αυτή από τις τελευταίες απουσίες."
      : `Για αυτή τη λίγκα δεν υπάρχει λίστα τραυματιών, οπότε είναι <b>εκτίμηση από τις απουσίες</b>: όποιος έλειψε σε έναν αγώνα ${this.foot ? "ήταν στην αποστολή του" : "έπαιξε στον"} επόμενο στο ${p[1]}% των περιπτώσεων (κίτρινο), μετά από δύο απουσίες στο ${p[2]}% (κόκκινο). Ένας τραυματισμός σήμερα το πρωί δεν φαίνεται.`;
    return `<details class="how"><summary>Πώς βγαίνουν τα χρώματα</summary><p>${src}</p><p>Πράσινο: αναμένεται τουλάχιστον ${F.green}′ πάνω από τον μέσο όρο του, από τα τελευταία λεπτά του${this.foot ? "" : " και τα λεπτά που αφήνουν οι απόντες"}.
      Σε φετινούς αγώνες, οι πράσινοι έπαιξαν όντως πάνω από τον μέσο όρο τους στο ${pc(F.hit)} των περιπτώσεων (όλοι οι παίκτες: ${pc(F.base)}).</p></details>`;
  }
}

// ============================================================================= ΟΜΑΔΑ
class TeamPage extends ProfilePage {
  constructor(D, F, t) {
    super(D, F); this.t = t; this.T = F.teams[t];
    this.roster = F.players.filter((p) => p.t === t); this.only = null; this.sort = "min"; this.asc = false;
    this.st = D.standings.find((s) => s.t === t); this.rank = D.standings.findIndex((s) => s.t === t) + 1;
  }
  render(el) {
    document.title = `${this.T.n} · ${lgName(this.code)}`;
    el.innerHTML = `${this.head()}${this.next()}
      ${this.sec("Ρόστερ", this.roster.length ? "για τον επόμενο αγώνα" : "", this.roster.length ? `<div id="ros">${this.table()}</div>${this.how()}` : `<div class="card empty">Για αυτή τη λίγκα η πηγή δίνει μόνο αποτελέσματα, όχι στατιστικά παικτών.</div>`)}
      ${this.sec("Σε σύγκριση με τη λίγκα", "κάθε κουκκίδα είναι μία ομάδα· δεξιά είναι το καλύτερο", this.strips())}
      <div class="duo">${this.map()}${this.depth()}</div>
      ${this.sec(this.foot ? "Διαφορά γκολ ανά αγώνα" : "Διαφορά πόντων ανά αγώνα", "", `<div class="card">${this.legend([["var(--c1)", "νίκη"], ...(this.foot ? [["var(--muted)", "ισοπαλία"]] : []), ["var(--bad)", "ήττα"], ["var(--c2)", "μ.ο. 5 αγώνων", 1]])}${this.trend()}</div>`)}
      ${this.sec("Τελευταίοι αγώνες", "", this.results())}`;
    this.ch.draw(); this.foota();
  }
  legend(L) { return `<div class="lgd">${L.map(([c, l, ln]) => `<span><i class="${ln ? "ln" : ""}" style="background:${c}"></i>${l}</span>`).join("")}</div>`; }
  head() {
    const s = this.st, T = this.T, x = this.teamRows().find((r) => r.t === this.t);
    const tiles = !s ? "" : this.foot
      ? [tile(ORDF(this.rank), "θέση"), tile(s.pts, "βαθμοί"), tile(`${s.w}-${s.dr}-${s.l}`, "Ν-Ι-Η"), tile(`${s.gf}:${s.ga}`, "γκολ"), tile(s.cs, "χωρίς παθητικό")]
      : [tile(ORDF(this.rank), "θέση"), tile(`${s.w}-${s.l}`, "νίκες-ήττες"), tile(sg(s.diff), "διαφορά/αγώνα"), tile(f1(s.pf), "πόντοι υπέρ"), tile(f1(s.pa), "πόντοι κατά"), ...(x ? [tile(sg(x.net), "net rating")] : [])];
    return `<section class="card phd" style="--tc:${T.c1}">${this.badge(this.t)}<div><h1>${esc(T.n)}</h1><div class="muted">${esc(lgName(this.code))}${s ? ` · ${dots(this.foot ? s.form : s.l10)}` : ""}</div></div>
      <div class="tiles">${tiles.join("")}</div></section>`;
  }
  next() {
    const g = this.T.next; if (!g) return "";
    const out = (t) => this.F.players.filter((p) => p.t === t && p.s === "r" && p.gp >= 3).length, has = this.roster.length;
    const prob = isNum(g.p) ? (this.foot ? `<span>Νίκη <b>${pc(g.p)}</b></span><span>Ισοπαλία <b>${pc(g.pd)}</b></span><span>Ήττα <b>${pc(1 - g.p - g.pd)}</b></span>`
      : `<span>Πιθανότητα νίκης <b>${pc(g.p)}</b></span>${isNum(g.line) ? `<span>Αναμενόμενη διαφορά <b>${sg(-g.line)}</b></span>` : ""}${isNum(g.tot) ? `<span>Σύνολο <b>${f1(g.tot)}</b></span>` : ""}`) : `<span class="muted">Η πρόβλεψη βγαίνει πιο κοντά στον αγώνα.</span>`;
    return `<section class="card nxt"><div><span class="muted small">Επόμενος αγώνας · ${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span>
      <div class="nm">${g.h ? "Εντός με" : "Εκτός με"} ${this.link(g.o)}</div></div><div class="np">${prob}${has ? `<span>Δεν παίζουν: <b>${out(this.t)}</b> εδώ, <b>${out(g.o)}</b> στον αντίπαλο</span>` : ""}</div></section>`;
  }
  cols() {
    return this.foot ? [["gp", "Αγ.", (v) => v, "Συμμετοχές"], ["min", "Λεπτά", f1, "Μέσος όρος στις αποστολές που ήταν"], ["em", "Αναμ.", (v) => (v ? f1(v) : "0"), "Αναμενόμενα λεπτά στον επόμενο"], ["g", "Γκολ", (v) => v], ["a", "Ασίστ", (v) => v], ["sh", "Σουτ", (v) => v], ["sot", "Εστία", (v) => v, "Σουτ στην εστία"], ["yc", "Κίτρ.", (v) => v], ["rc", "Κόκκ.", (v) => v]]
      : [...(this.F.cards ? [["ovr", "Βαθμ.", (v) => `<b>${v}</b>`, "Συνολική βαθμολογία, έως 99"]] : []), ["gp", "Αγ.", (v) => v, "Αγώνες"], ["min", "Λεπτά", f1, "Μέσος όρος"], ["em", "Αναμ.", (v) => (v ? f1(v) : "0"), "Αναμενόμενα λεπτά στον επόμενο"], ["pts", "Πόντ.", f1], ["reb", "Ριμπ.", f1], ["ast", "Ασίστ", f1], ["stl", "Κλεψ.", f1], ["blk", "Κοψ.", f1], ["pir", "PIR", f1, "Αξιολόγηση"], ["ts", "TS%", P1, "Αποτελεσματικότητα στο σουτ"], ["p3", "3π%", P1], ["usg", "Usage", P1, "Μερίδιο φάσεων όταν είναι στο γήπεδο"]];
  }
  table() {
    const cnt = (k) => this.roster.filter((p) => p.s === k).length, C = this.cols();
    const v = (p) => (this.sort === "n" ? p.n : p[this.sort]);
    const rows = this.roster.filter((p) => !this.only || p.s === this.only).sort((a, b) => {
      const x = v(a), y = v(b); if (x == null || y == null) return (x == null) - (y == null);
      return (typeof x === "string" ? x.localeCompare(y, "el") : x - y) * (this.asc ? 1 : -1);
    });
    const th = (k, l, t) => `<th class="${k === "n" ? "" : "n"}" aria-sort="${this.sort === k ? (this.asc ? "ascending" : "descending") : "none"}"><button data-sort="${k}"${t ? ` title="${esc(t)}"` : ""}>${l}${this.sort === k ? (this.asc ? " ↑" : " ↓") : ""}</button></th>`;
    return `<div class="chips fl"><button class="chip" data-only="" aria-pressed="${!this.only}">Όλοι<span class="ct">${this.roster.length}</span></button>${Object.entries(STATUS).map(([k, [l]]) => `<button class="chip" data-only="${k}" aria-pressed="${this.only === k}"><i class="sd ${k}"></i>${l}<span class="ct">${cnt(k)}</span></button>`).join("")}</div>
      <div class="card ros"><div class="tbl"><table><thead><tr>${th("n", "Παίκτης")}${C.map(([k, l, , t]) => th(k, l, t)).join("")}</tr></thead>
      <tbody>${rows.map((p) => `<tr class="s-${p.s}"><td><a href="${playerUrl(this.code, p.id)}">${esc(p.n)}</a><small>${p.s === "n" ? "" : `<b class="st ${p.s}">${statusText(p)}</b>`}${p.why ? ` ${esc(p.why)}` : p.pos ? ` ${esc(p.pos)}` : ""}</small></td>
        ${C.map(([k, , f]) => `<td class="n">${p[k] == null ? "–" : f(p[k])}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${C.length + 1}" class="muted">Κανένας παίκτης.</td></tr>`}</tbody></table></div></div>`;
  }
  strips() {
    const R = this.teamRows(), me = R.find((r) => r.t === this.t); if (!me) return "";
    const S = TEAM_STATS[this.foot ? "football" : "basket"];
    const row = ([k, l, f, dir]) => {
      const a = R.filter((r) => isNum(r[k])), vs = a.map((r) => r[k]), lo = Math.min(...vs), hi = Math.max(...vs), av = mean(vs);
      const X = (v) => { const x = hi > lo ? (v - lo) / (hi - lo) : .5; return (100 * (dir < 0 ? 1 - x : x)).toFixed(1); };
      const rk = 1 + a.filter((r) => (dir < 0 ? r[k] < me[k] : r[k] > me[k])).length;
      return `<div class="sr"><span class="sl">${l}</span><div class="strip"><u style="left:${X(av)}%"></u>${a.filter((r) => r !== me).map((r) => `<i style="left:${X(r[k])}%"${tip(`${this.tn(r.t)}: ${f(r[k])}`)}></i>`).join("")}<i class="me" style="left:${X(me[k])}%"${tip(`${this.T.n}: ${f(me[k])} · μ.ο. λίγκας ${f(av)}`)}></i></div>
        <b class="num">${f(me[k])}</b><span class="rk">${dir ? ORDF(rk) : "–"}</span></div>`;
    };
    return `<div class="card strips">${S.filter((s) => s[3]).map(row).join("")}<div class="sh">Στυλ παιχνιδιού (δεξιά = περισσότερο, όχι καλύτερο)</div>${S.filter((s) => !s[3]).map(row).join("")}
      <div class="lgd"><span><i class="dot me"></i>${esc(this.T.n)}</span><span><i class="dot"></i>άλλες ομάδες</span><span><i class="tick"></i>μέσος όρος</span></div></div>`;
  }
  map() {
    const R = this.teamRows(); if (R.length < 3) return "";
    const [x, y, xl, yl] = this.foot ? ["gfpg", "gapg", "Γκολ υπέρ", "Καλύτερη άμυνα (γκολ κατά)"] : ["ortg", "drtg", "Επίθεση /100 κατ.", "Καλύτερη άμυνα /100 κατ."], f = this.foot ? f2 : f1;
    return `<div class="card"><h3>Επίθεση και άμυνα</h3><p class="muted small">Πάνω δεξιά: καλές και στα δύο.</p>${this.ch.slot("map", (W) => Charts.cloud(W, R.map((r) => ({ x: r[x], y: r[y], n: this.tn(r.t), lab: this.ab(r.t), on: r.t === this.t ? 1 : 0 })), { xl, yl, fx: f, fy: f, invY: true }))}</div>`;
  }
  /** πώς μοιράζεται το σκοράρισμα: ο 1ος, 2ος… σκόρερ της ομάδας απέναντι στον αντίστοιχο μέσο της λίγκας */
  depth() {
    if (!this.roster.length) return "";
    const N = 8, k = this.foot ? "ga" : "pts", val = (p) => (this.foot ? p.g + p.a : p.pts), mg = this.foot ? 1 : Math.max(3, Math.round((this.st?.gp || 0) * .25));
    const top = (t) => this.F.players.filter((p) => p.t === t && p.gp >= mg && isNum(val(p))).sort((a, b) => val(b) - val(a)).slice(0, N);
    const all = Object.keys(this.F.teams).map(top).filter((x) => x.length), me = top(this.t), av = Array.from({ length: N }, (_, i) => mean(all.filter((x) => x[i]).map((x) => val(x[i]))));
    const mx = Math.max(...me.map(val), ...av) || 1, fm = this.foot ? (v) => String(v) : f1;
    return `<div class="card"><h3>${this.foot ? "Γκολ και ασίστ" : "Πόντοι ανά αγώνα"}</h3><p class="muted small">Η γραμμή είναι ο μέσος αντίστοιχος παίκτης της λίγκας (1ος, 2ος… ${this.foot ? "σε γκολ+ασίστ" : "σκόρερ"} κάθε ομάδας).</p>
      <div class="dep">${me.map((p, i) => `<a href="${playerUrl(this.code, p.id)}">${esc(p.n)}</a><div class="tr"${tip(`${p.n}: ${fm(val(p))} · ${ORD(i + 1).replace("ο", "ος")} στη λίγκα κατά μ.ο. ${f1(av[i])}`)}><i style="width:${(100 * val(p)) / mx}%"></i><u style="left:${(100 * av[i]) / mx}%"></u></div><b class="num">${fm(val(p))}</b>`).join("")}</div></div>`;
  }
  mine() { return this.D.results.filter((g) => g.h === this.t || g.a === this.t).map((g) => { const h = g.h === this.t; return { d: g.d, o: h ? g.a : g.h, h, f: h ? g.hs : g.as, c: h ? g.as : g.hs }; }); }
  trend() {
    const G = this.mine().reverse();
    return this.ch.slot("trend", (W) => Charts.games(W, G.map((g) => ({ v: g.f - g.c, lab: shortDate(g.d), c: g.f > g.c ? "var(--c1)" : g.f < g.c ? "var(--bad)" : "var(--muted)", tip: `${shortDate(g.d)} ${g.h ? "με" : "στην έδρα:"} ${this.tn(g.o)} ${g.f}-${g.c}` })), { signed: true, fmt: sg }));
  }
  results() {
    return `<div class="card">${this.mine().slice(0, 10).map((g) => `<div class="mrow"><span class="res ${g.f > g.c ? "W" : g.f === g.c ? "D" : ""}">${g.f > g.c ? "Ν" : g.f === g.c ? "Ι" : "Η"}</span><span>${g.h ? "εντός" : "εκτός"} · ${this.link(g.o)}</span><b class="num">${g.f}-${g.c}</b><span class="muted">${esc(shortDate(g.d))}</span></div>`).join("") || `<div class="empty">Κανένας αγώνας.</div>`}</div>`;
  }
  click(e) {
    const o = e.target.closest("[data-only]"), s = e.target.closest("[data-sort]");
    if (o) this.only = o.dataset.only || null;
    else if (s) { const k = s.dataset.sort; if (this.sort === k) this.asc = !this.asc; else { this.sort = k; this.asc = k === "n"; } }
    else return;
    const x = $("#ros .tbl")?.scrollLeft || 0; $("#ros").innerHTML = this.table(); $("#ros .tbl").scrollLeft = x;
  }
}

// ============================================================================= ΠΑΙΚΤΗΣ
class PlayerPage extends ProfilePage {
  constructor(D, F, id, logs, shots, vs) {
    super(D, F); this.p = this.byId[id]; this.shots = shots; this.vs = vs; this.radar = "style"; this.samePos = false;
    this.L = (logs?.logs[id] || []).map((r) => Object.fromEntries(logs.cols.map((c, i) => [c, r[i]])));
    this.keeper = this.p.pos === "Τερματοφύλακας"; this.stat = this.foot ? (this.keeper ? "sv" : "min") : "pts";
    const mg = Math.max(...F.players.map((x) => x.gp));
    this.pool = F.players.filter((x) => (this.foot ? x.mt >= 270 && (x.pos === "Τερματοφύλακας") === this.keeper : x.min >= 10 && x.gp >= mg * .25));
  }
  render(el) {
    const p = this.p; document.title = `${p.n} · ${this.tn(p.t)}`;
    if (!this.L.length) { el.innerHTML = `${this.head()}<div class="card empty">Δεν έχει αγωνιστεί φέτος σε αυτή τη λίγκα.</div>`; this.foota(); return; }
    el.innerHTML = `${this.head()}
      ${this.F.cards ? `<div id="rate">${this.sec("Βαθμολογία και στιλ", "", this.rating())}</div>` : ""}
      ${this.sec("Ανά αγώνα", "", `<div class="card" id="tr">${this.trend()}</div>`)}
      ${this.sec("Σε σύγκριση με τη λίγκα", "", `<div class="card" id="pct">${this.percentiles()}</div>`)}
      <div class="duo">${this.cloud()}${this.court()}</div>
      ${this.sec("Πού αποδίδει", "μέσοι όροι ανά κατηγορία αγώνα", this.splits())}
      ${this.sec("Αγώνες", `${this.L.length} φέτος`, this.log())}`;
    this.ch.draw(); this.foota();
    if ($("#cmp")) new PlayerPicker($("#cmp"), this.code, p.id);
    if (location.hash === "#rate") $("#rate")?.scrollIntoView();
  }
  /** κάρτα βαθμολογίας: συνολική, επιμέρους, ρόλος, ραντάρ (στιλ / ποιότητα) και σύγκριση με δεύτερο παίκτη (vs: {p, F}) */
  rating() {
    const p = this.p, r = p.rt, C = this.F.cards, V = this.vs, v = V?.p.rt;
    if (!r) return `<div class="card empty">Χρειάζονται περισσότερα λεπτά για βαθμολογία και ραντάρ.</div>`;
    const Q = this.F.players.filter((x) => x.rt?.q), rk = (a) => 1 + a.filter((x) => x.rt.o > r.o).length, role = C.roles[r.role[0][0]], same = Q.filter((x) => x.rt.role[0][0] === r.role[0][0]);
    const W = (x) => Math.max(3, ((x - 40) / 59) * 100), avg = C.subs.map((_, i) => mean(Q.map((x) => x.rt.r[i]).filter(isNum)));
    const bars = C.subs.map((n, i) => (r.r[i] == null ? "" : `<span class="sl">${n}</span><div class="tr2${v ? " two" : ""}"${tip(`${n}: ${p.n} ${r.r[i]}${v ? ` · ${V.p.n} ${v.r[i] ?? "–"}` : ""} · μ.ο. λίγκας ${Math.round(avg[i])}`)}><i style="width:${W(r.r[i])}%"></i>${v ? `<i class="v" style="width:${v.r[i] == null ? 0 : W(v.r[i])}%"></i>` : ""}<u style="left:${W(avg[i])}%"></u></div><b class="num">${r.r[i]}${v ? `<span class="vs"> / ${v.r[i] ?? "–"}</span>` : ""}</b>`)).join("");
    const mix = r.role.length > 1 ? ` <span class="muted">(και ${esc(C.roles[r.role[1][0]].n)})</span>` : "";
    const big = (x, lg, cls) => `<div class="ovr ${cls}"><b>${x.rt ? x.rt.o : "–"}</b><span>${esc(x.n)}<small>${esc(lgName(lg))}</small></span></div>`;
    return `<div class="duo rt"><div class="card">
        <div class="ovrs">${big(p, this.code, "a")}${V ? big(V.p, V.F.code, "b") : ""}</div>
        <p>${r.q ? `<b>${rk(Q)}ος</b> από ${Q.length} στη λίγκα και <b>${rk(same)}ος</b> από ${same.length} στον ρόλο του.` : `<span class="warn">Λίγα λεπτά φέτος: βγαίνει κυρίως από προηγούμενες σεζόν.</span>`}</p>
        <p><b>${esc(role.n)}</b>${mix}<br><span class="muted small">${esc(role.d)}</span></p>
        ${r.tags.length ? `<div class="chips">${r.tags.map((i) => `<span class="badge acc">${esc(C.tags[i])}</span>`).join("")}</div>` : ""}
        <div class="subs">${bars}</div><p class="muted small">Η κάθετη γραμμή είναι ο μέσος όρος της λίγκας.</p></div>
      <div class="card"><div id="cmp"></div>${V ? `<p class="small">Σύγκριση με <a href="${playerUrl(V.F.code, V.p.id)}">${esc(V.p.n)}</a> · <a href="${playerUrl(this.code, p.id)}#rate">καθαρισμός</a>${v ? "" : ` <span class="warn">Δεν έχει αρκετά λεπτά για βαθμολογία.</span>`}</p>` : ""}
        <div id="rad">${this.radarBox()}</div>
        <h3>Πιο όμοιοι στο στιλ</h3><div class="sims">${r.sim.map(([n, l, s, k, id]) => `<div><span>${s === C.season && LEAGUES[l] ? `<a href="${playerUrl(l, id)}">${esc(n)}</a>` : esc(n)}</span><span class="muted">${esc(lgName(l))} ${s}-${String(s + 1).slice(2)}</span><b class="num">${k}%</b></div>`).join("")}</div></div></div>
      <details class="how"><summary>Πώς βγαίνει η βαθμολογία</summary><p>Κάθε επιμέρους βαθμός συνδυάζει πόσο συχνά κάνει κάτι και πόσο καλά, σε σχέση με τη λίγκα. Η συνολική τα ζυγίζει ανάλογα με τον ρόλο του, και μετρούν και οι προηγούμενες σεζόν του (φετινό μερίδιο: ${pc(r.sh)}). Οι λίγκες έχουν διορθωθεί για το επίπεδό τους, ώστε να συγκρίνονται μεταξύ τους κατά προσέγγιση.</p>
        <p>Στον έλεγχο με EuroLeague και EuroCup εξηγεί περίπου το ${pc(C.r2)} της πραγματικής επιρροής των παικτών στο σκορ. Η <b>άμυνα</b> βγαίνει μόνο από κλεψίματα, κοψίματα και φάουλ, οπότε είναι το πιο χονδρικό κομμάτι.${this.code === "GBL" ? " Στην GBL δεν υπάρχουν θέσεις σουτ, γι’ αυτό λείπουν η μέση απόσταση και το «δικό του σουτ», και το «Τελείωμα» είναι λιγότερο ακριβές." : ""}</p></details>`;
  }
  radarBox() {
    const p = this.p, r = p.rt, C = this.F.cards, V = this.vs, v = V?.p.rt, st = this.radar === "style", role = C.roles[r.role[0][0]];
    const val = (x) => (st ? x.ax : x.r.map((k) => (k == null ? null : Math.round(((k - 40) / 59) * 100)))), nm = st ? C.short : C.subs;
    const I = nm.map((_, i) => i).filter((i) => val(r)[i] != null && (!v || val(v)[i] != null)), cut = (a) => I.map((i) => a[i]);
    const Q = this.F.players.filter((x) => x.rt?.q), avg = nm.map((_, i) => Math.round(mean(Q.map((x) => val(x.rt)[i]).filter(isNum)) ?? 0));
    const S = v ? [{ v: cut(val(r)), c: "var(--c1)", n: p.n }, { v: cut(val(v)), c: "var(--c2)", n: V.p.n }]
      : [{ v: cut(st ? role.c : avg), c: "var(--muted)", n: st ? `τυπικός «${role.n}»` : "μ.ο. λίγκας", ref: 1 }, { v: cut(val(r)), c: "var(--c1)", n: p.n }];
    return `<div class="chips"><button class="chip" data-rad="style" aria-pressed="${st}">Στιλ</button><button class="chip" data-rad="skill" aria-pressed="${!st}">Ποιότητα</button></div>
      <p class="muted small">${st ? "Πώς παίζει, όχι πόσο καλός είναι: πόσο συχνά κάνει το καθένα σε σχέση με τους άλλους παίκτες." : "Πόσο καλός είναι σε κάθε κομμάτι, από τις επιμέρους βαθμολογίες."}</p>
      <div class="lgd">${S.map((s) => `<span><i class="${s.ref ? "ds" : ""}" ${s.ref ? "" : `style="background:${s.c}"`}></i>${esc(s.n)}</span>`).join("")}</div>
      ${this.ch.slot("rad", (W) => Charts.radar(W, cut(nm), S))}`;
  }
  head() {
    const p = this.p, T = this.F.teams[p.t] || {}, bio = [p.pos, p.age ? p.age + " ετών" : "", p.h ? (p.h / 100).toFixed(2) + " μ." : ""].filter(Boolean).join(" · ");
    const nx = T.next, t = !p.gp ? [] : this.foot ? [tile(p.gp, `συμμετοχές (${p.gs} βασικός)`), tile(p.mt, "λεπτά"), ...(this.keeper ? [tile(p.sv, "αποκρούσεις"), tile(p.gc, "γκολ που δέχτηκε")] : [tile(p.g, "γκολ"), tile(p.a, "ασίστ"), tile(p.sh, "σουτ")])]
      : [tile(f1(p.pts), "πόντοι"), tile(f1(p.reb), "ριμπάουντ"), tile(f1(p.ast), "ασίστ"), tile(f1(p.pir), "PIR"), tile(f1(p.min), "λεπτά"), tile(P1(p.ts), "TS%"), tile(p.gp, "αγώνες")];
    const em = p.s === "r" || !isNum(p.em) || !p.gp ? "" : ` · ${p.s === "y" ? "αν παίξει, " : ""}αναμένονται <b>${Math.round(p.em)}′</b> (μ.ο. ${Math.round(p.min)}′)`;
    return `<section class="card phd" style="--tc:${T.c1}">${this.badge(p.t)}<div><h1>${esc(p.n)}</h1><div class="muted">${this.link(p.t)} · ${esc(lgName(this.code))}${bio ? " · " + esc(bio) : ""}</div>
        ${(p.also || []).map(([l, id]) => `<a class="btn sm" href="${playerUrl(l, id)}">Στατιστικά ${esc(lgName(l))} →</a>`).join(" ")}</div>
      <div class="avail s-${p.s}"><b class="st ${p.s}">${statusText(p)}</b><span>${nx ? `${esc(dayLabel(nx.d))} ${nx.h ? "με" : "εκτός με"} ${this.link(nx.o)}` : "επόμενος αγώνας"}${em}${p.why ? `<br><span class="muted">${esc(p.why)}</span>` : ""}</span></div>
      ${t.length ? `<div class="tiles">${t.join("")}</div>` : ""}</section>${this.how()}`;
  }
  statOpts() { return this.foot ? (this.keeper ? [["sv", "Αποκρούσεις"], ["gc", "Γκολ που δέχτηκε"], ["min", "Λεπτά"]] : [["min", "Λεπτά"], ["sh", "Σουτ"], ["g", "Γκολ"], ["a", "Ασίστ"]]) : [["pts", "Πόντοι"], ["reb", "Ριμπάουντ"], ["ast", "Ασίστ"], ["pir", "PIR"], ["m3", "Τρίποντα"], ["min", "Λεπτά"]]; }
  trend() {
    const k = this.stat, vs = this.L.map((g) => g[k]), av = mean(vs), nm = this.statOpts().find((o) => o[0] === k)[1];
    const lg = this.foot ? null : mean(this.pool.map((x) => x[k]).filter(isNum)), refs = [{ v: av }, ...(isNum(lg) ? [{ v: lg, dash: "1 4" }] : [])];
    return `<div class="chips">${this.statOpts().map(([a, l]) => `<button class="chip" data-stat="${a}" aria-pressed="${a === k}">${l}</button>`).join("")}</div>
      <div class="lgd"><span><i style="background:var(--c1);opacity:.5"></i>${nm}</span><span><i class="ln" style="background:var(--c2)"></i>μ.ο. 5 αγώνων</span><span><i class="ds"></i>μ.ο. σεζόν ${f1(av)}</span>${isNum(lg) ? `<span><i class="dt"></i>μ.ο. λίγκας ${f1(lg)}</span>` : ""}</div>
      ${this.ch.slot("tr", (W) => Charts.games(W, this.L.map((g) => ({ v: g[k], lab: shortDate(g.d), tip: `${shortDate(g.d)} ${g.h ? "με" : "στην έδρα:"} ${this.tn(g.o)}: ${Math.round(g[k])}` })), { refs }))}`;
  }
  percentiles() {
    const S = PLAYER_STATS[this.foot ? (this.keeper ? "keeper" : "football") : "basket"], p = this.p, pool = this.samePos && p.pos ? this.pool.filter((x) => x.pos === p.pos) : this.pool;
    const rows = S.filter(([k]) => isNum(p[k])).map(([k, l, f, dir]) => {
      const a = pool.map((x) => x[k]).filter(isNum), lo = a.filter((v) => (dir < 0 ? v > p[k] : v < p[k])).length, eq = a.filter((v) => v === p[k]).length, q = Math.min(99, Math.max(1, Math.round((100 * (lo + eq / 2)) / Math.max(1, a.length))));
      return `<span class="sl">${l}</span><div class="tr"${tip(`Καλύτερα από το ${q}% · μ.ο. ${f(mean(a))}`.replace("Καλύτερα", dir ? "Καλύτερα" : "Περισσότερο"))}><i class="${dir ? (q >= 75 ? "hi" : q < 25 ? "lo" : "") : ""}" style="width:${q}%"></i><u style="left:50%"></u></div><b class="num">${f(p[k])}</b><span class="rk">${q}</span>`;
    }).join("");
    const inPool = this.pool.includes(p);
    return `${p.pos && !this.keeper ? `<div class="chips"><button class="chip" data-pos="0" aria-pressed="${!this.samePos}">Όλη η λίγκα</button><button class="chip" data-pos="1" aria-pressed="${this.samePos}">Ίδια θέση: ${esc(p.pos)}</button></div>` : ""}
      ${rows ? `<p class="muted small">Ο δεξιός αριθμός (0–100) λέει από πόσους στους 100 παίκτες είναι καλύτερος· η γραμμή στη μέση είναι ο διάμεσος. Σύγκριση με ${pool.length} παίκτες${this.foot ? " με τουλάχιστον 270 λεπτά" : " με 10+ λεπτά και αρκετούς αγώνες"}.</p>
      ${inPool ? "" : `<p class="warn">Έχει παίξει λίγο φέτος, οπότε οι θέσεις είναι ενδεικτικές.</p>`}<div class="pctl">${rows}</div>` : `<div class="empty">Λίγα λεπτά για σύγκριση (χρειάζονται 180).</div>`}`;
  }
  cloud() {
    const p = this.p, [x, y, xl, yl, fx, fy, t, s] = this.foot ? (this.keeper ? ["sv90", "gc90", "Αποκρούσεις /90′", "Λιγότερα γκολ /90′", f2, f2, "Αποκρούσεις και παθητικό", "Κάθε κουκκίδα είναι ένας τερματοφύλακας."] : ["sh90", "ga90", "Σουτ /90′", "Γκολ+ασίστ /90′", f2, f2, "Σουτ και παραγωγή", "Κάθε κουκκίδα είναι ένας παίκτης της λίγκας."])
      : ["usg", "ts", "Usage (μερίδιο φάσεων)", "TS%", P1, P1, "Όγκος και αποτελεσματικότητα", "Πάνω δεξιά: παίρνουν πολλές φάσεις και τις τελειώνουν καλά."];
    if (!isNum(p[x]) || !isNum(p[y])) return "";
    const A = this.pool.filter((q) => isNum(q[x]) && isNum(q[y])); if (!A.includes(p)) A.push(p);
    const best = new Set([...A].sort((a, b) => b[x] - a[x]).slice(0, 6));
    const last = (n) => n.split(" ").filter((w) => !/^(Jr\.?|II|III|IV)$/.test(w)).pop();
    return `<div class="card"><h3>${t}</h3><p class="muted small">${s}</p>${this.ch.slot("cl", (W) => Charts.cloud(W, A.map((q) => ({ x: q[x], y: q[y], n: q.n, lab: q === p || best.has(q) ? last(q.n) : "", on: q === p ? 1 : 0 })), { xl, yl, fx, fy, invY: this.keeper, h: W > 420 ? 440 : 300 }))}</div>`;
  }
  court() {
    const p = this.p;
    if (this.shots?.players[p.id]) {
      const Z = ["Στο καλάθι", "Ρακέτα", "Μέση απόσταση", "Γωνία 3π", "Υπόλοιπα 3π"], z = this.shots.pzones[p.id], l = this.shots.league.zones, n = z.reduce((a, b) => a + b[0], 0), N = l.reduce((a, b) => a + b[0], 0);
      return `<div class="card"><h3>Χάρτης σουτ</h3><div class="lgd"><span><i style="background:var(--c1)"></i>πάνω από τη λίγκα</span><span><i style="background:var(--muted);opacity:.5"></i>ίδια</span><span><i style="background:var(--c2)"></i>κάτω</span><span>μεγαλύτερο = πιο συχνό</span></div>${this.ch.slot("ct", (W) => Charts.shots(W, this.shots, p.id, this.code === "NBA"))}
        <div class="tbl"><table><thead><tr><th>Ζώνη</th><th class="n">Εύστ.</th><th class="n">%</th><th class="n">Λίγκα</th><th class="n">Συχν.</th><th class="n">Λίγκα</th></tr></thead><tbody>${Z.map((nm, i) => `<tr><td>${nm}</td><td class="n">${z[i][1]}/${z[i][0]}</td><td class="n"><b>${z[i][0] ? pc(z[i][1] / z[i][0]) : "–"}</b></td><td class="n muted">${pc(l[i][1] / l[i][0])}</td><td class="n">${pc(z[i][0] / n)}</td><td class="n muted">${pc(l[i][0] / N)}</td></tr>`).join("")}</tbody></table></div></div>`;
    }
    if (this.foot) return "";
    // χωρίς θέσεις σουτ (GBL): δίποντα, τρίποντα, βολές από τα box scores
    const sum = (k) => this.L.reduce((a, g) => a + (g[k] || 0), 0), lgv = (k) => mean(this.pool.map((x) => x[k]).filter(isNum));
    return `<div class="card"><h3>Σουτ</h3><p class="muted small">Η πηγή αυτής της λίγκας δεν δίνει θέσεις σουτ.</p><div class="tbl"><table><thead><tr><th></th><th class="n">Εύστ.</th><th class="n">%</th><th class="n">Μ.ο. λίγκας</th></tr></thead><tbody>${[["Δίποντα", "m2", "a2", "p2"], ["Τρίποντα", "m3", "a3", "p3"], ["Βολές", "mf", "af", "ft"]].map(([n, m, a, k]) => `<tr><td>${n}</td><td class="n">${sum(m)}/${sum(a)}</td><td class="n"><b>${sum(a) ? pc(sum(m) / sum(a)) : "–"}</b></td><td class="n muted">${pc(lgv(k))}</td></tr>`).join("")}</tbody></table></div></div>`;
  }
  splits() {
    const G = this.L, K = this.foot ? (this.keeper ? [["min", "Λεπτά"], ["sv", "Αποκρ."], ["gc", "Γκολ κατά"]] : [["min", "Λεπτά"], ["g", "Γκολ"], ["a", "Ασίστ"], ["sh", "Σουτ"]]) : [["min", "Λεπτά"], ["pts", "Πόντ."], ["reb", "Ριμπ."], ["ast", "Ασίστ"], ["pir", "PIR"]];
    const S = [["Σεζόν", () => 1], ["Εντός", (g) => g.h], ["Εκτός", (g) => !g.h], ["Στις νίκες", (g) => g.ts > g.os], ["Στις ήττες", (g) => g.ts < g.os], ["Βασικός", (g) => g.st], ["Από τον πάγκο", (g) => !g.st]];
    const row = (n, a) => (a.length ? `<tr><td>${n}</td><td class="n muted">${a.length}</td>${K.map(([k]) => `<td class="n">${this.foot && k !== "min" ? f2(mean(a.map((g) => g[k]))) : f1(mean(a.map((g) => g[k])))}</td>`).join("")}</tr>` : "");
    return `<div class="card"><div class="tbl"><table><thead><tr><th></th><th class="n">Αγ.</th>${K.map(([, l]) => `<th class="n">${l}</th>`).join("")}</tr></thead><tbody>${row(S[0][0], G)}${row("Τελευταίοι 5", G.slice(-5))}${S.slice(1).map(([n, f]) => row(n, G.filter(f))).join("")}</tbody></table></div></div>`;
  }
  log() {
    const C = this.foot ? [["min", "Λεπτά"], ...(this.keeper ? [["sv", "Αποκρ."], ["gc", "Γκολ κατά"]] : [["g", "Γκολ"], ["a", "Ασίστ"], ["sh", "Σουτ"], ["sot", "Εστία"]]), ["yc", "Κίτρ."], ["rc", "Κόκκ."]] : [["min", "Λεπτά"], ["pts", "Πόντ."], ["reb", "Ριμπ."], ["ast", "Ασίστ"], ["stl", "Κλεψ."], ["blk", "Κοψ."], ["tov", "Λάθη"], ["pir", "PIR"], ["pm", "+/−"]].filter(([k]) => k !== "pm" || this.L.some((g) => isNum(g.pm)));
    const sh = (g) => `<td class="n">${g.m2 + g.m3}/${g.a2 + g.a3}</td><td class="n">${g.m3}/${g.a3}</td>`;
    return `<div class="card ros"><div class="tbl"><table><thead><tr><th>Αγώνας</th>${C.map(([, l]) => `<th class="n">${l}</th>`).join("")}${this.foot ? "" : `<th class="n">Σουτ</th><th class="n">3π</th>`}</tr></thead><tbody>${[...this.L].reverse().map((g) => `<tr><td>${g.h ? "" : "@ "}${this.link(g.o)}<small><b class="${g.ts > g.os ? "good" : g.ts < g.os ? "bad" : ""}">${g.ts > g.os ? "Ν" : g.ts < g.os ? "Η" : "Ι"}</b> ${g.ts}-${g.os} · ${esc(shortDate(g.d))}</small></td>${C.map(([k]) => `<td class="n">${k === "pm" ? sg(g[k], 0) : isNum(g[k]) ? Math.round(g[k]) : "–"}</td>`).join("")}${this.foot ? "" : sh(g)}</tr>`).join("")}</tbody></table></div></div>`;
  }
  click(e) {
    const r = e.target.closest("[data-rad]");
    if (r) { this.radar = r.dataset.rad; $("#rad").innerHTML = this.radarBox(); this.ch.draw("rad"); return; }
    const s = e.target.closest("[data-stat]"), q = e.target.closest("[data-pos]");
    if (s) { this.stat = s.dataset.stat; $("#tr").innerHTML = this.trend(); this.ch.draw("tr"); }
    if (q) { this.samePos = q.dataset.pos === "1"; $("#pct").innerHTML = this.percentiles(); }
  }
}

// ----------------------------------------------------------------------------- εκκίνηση
(async () => {
  $("#theme").addEventListener("click", themeToggle);
  const q = new URLSearchParams(location.search), l = q.get("l"), id = q.get("t") || q.get("p"), el = $("#view"), isTeam = document.body.dataset.page === "team";
  const gone = (m) => { el.innerHTML = `<div class="card empty"><p>${m}</p><p>Βρες ομάδα ή παίκτη από την αναζήτηση στην κορυφή.</p></div>`; };
  if (!LEAGUES[l] || !id) return gone("Δεν έχει επιλεγεί " + (isTeam ? "ομάδα." : "παίκτης."));
  const J = (n) => getJSON(`data/${n}.json?v=__BUILD__`).catch(() => null);
  const [D, F, logs] = await Promise.all([loadLeague(l), J("prof_" + l), isTeam ? null : J("logs_" + l)]);
  if (!D || !F) return gone("Τα δεδομένα δεν φόρτωσαν. Δοκίμασε ξανά σε λίγο.");
  let page;
  if (isTeam) { if (!F.teams[id]) return gone("Η ομάδα δεν βρέθηκε."); page = new TeamPage(D, F, id); }
  else {
    if (!F.players.some((p) => p.id === id)) return gone("Ο παίκτης δεν βρέθηκε στη φετινή σεζόν.");
    // &vs=E:P003469: δεύτερος παίκτης, και από άλλη λίγκα
    const [vl, vp] = (q.get("vs") || "").split(":"), ok = F.cards && vp && LEAGUES[vl]?.s === "basket" && !(vl === l && vp === id);
    const [shots, VF] = await Promise.all([F.shots ? J(`shots_${l}${F.season}`) : null, !ok ? null : vl === l ? F : J("prof_" + vl)]);
    const vsp = VF?.players.find((p) => p.id === vp);
    page = new PlayerPage(D, F, id, logs, shots, vsp ? { p: vsp, F: VF } : null);
  }
  new Tip(); page.render(el); el.addEventListener("click", (e) => page.click(e));
})();
