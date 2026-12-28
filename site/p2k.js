/* =============================================================================
   o-dimarxos · poisson2k: κατανομές ενός αγώνα που παίχτηκε 1.000.000 φορές με ζάρια.
   Δεδομένα: p2k/index.json, p2k/<λίγκα>_<κωδικός>.json (scripts/betbuilder/million.py, bayes2k.py)
   p2k.html?m=GBL_1705550771
   ============================================================================= */
"use strict";

class P2kPage {
  static ST = [["πόντοι", "πόντους"], ["ριμπάουντ", "ριμπάουντ"], ["ασίστ", "ασίστ"], ["τρίποντα", "τρίποντα"]];
  static MODELS = { bayes: "Bayes", p2k: "Κλασικό" };

  constructor(el) {
    this.el = el; this.stat = 0; this.model = LS.get("p2k_model", "bayes"); this.charts = [];
    el.addEventListener("click", (e) => {
      const m = e.target.closest("[data-model]"), s = e.target.closest("[data-stat]");
      if (m) { this.model = m.dataset.model; LS.set("p2k_model", this.model); this.render(); }
      if (s) { this.stat = +s.dataset.stat; this.players(); }
    });
    el.addEventListener("change", (e) => { if (e.target.id === "pick") location.search = "?m=" + encodeURIComponent(e.target.value); });
    // άγγιγμα/ποντίκι πάνω σε γράφημα: τι πιθανότητα έχει αυτό και πάνω
    const move = (e) => { const c = e.target.closest?.("svg[data-c]"); if (c) this.read(c, e); };
    el.addEventListener("pointermove", move); el.addEventListener("pointerdown", move);
  }

  async start() {
    const I = await getJSON("p2k/index.json?v=__BUILD__").catch(() => []);
    if (!I.length) { this.el.innerHTML = `<div class="card empty">Δεν υπάρχει ακόμα προσομοίωση.</div>`; return; }
    this.list = I;
    this.id = new URLSearchParams(location.search).get("m") || `${I[0].lg}_${I[0].id}`;
    this.J = await getJSON(`p2k/${encodeURIComponent(this.id)}.json?v=__BUILD__`).catch(() => null);
    this.render();
  }

  render() {
    const J = this.J, opt = this.list.map((x) => { const id = `${x.lg}_${x.id}`; return `<option value="${esc(id)}"${id === this.id ? " selected" : ""}>${esc(lgName(x.lg))} · ${esc(shortDate(x.d))} · ${esc(x.hn)} – ${esc(x.an)}</option>`; }).join("");
    const pick = `<label class="p2pick"><span class="muted small">Αγώνας</span><select id="pick">${this.J ? "" : "<option>Διάλεξε αγώνα</option>"}${opt}</select></label>`;
    if (!J) { this.el.innerHTML = pick + `<div class="card empty">Αυτός ο αγώνας δεν βρέθηκε.</div>`; return; }
    const M = this.M = J.models[this.model] || J.models.p2k, F = J.final, N = J.n.toLocaleString("el-GR");
    this.charts = [];
    document.title = `${J.hn} – ${J.an} · poisson2k`;
    const chip = (k) => `<button class="chip" data-model="${k}" aria-pressed="${k === this.model}">${P2kPage.MODELS[k]}</button>`;
    this.el.innerHTML = `${pick}
      <div class="sec p2h"><h1>${esc(J.hn)} – ${esc(J.an)}</h1><span class="muted small">${esc(lgName(J.lg))} · ${esc(shortDate(J.d))}, ${esc(J.tm)}</span></div>
      <div class="card p2top">
        <div class="chips">${Object.keys(J.models).map(chip).join("")}</div>
        <p class="muted small">${this.model === "bayes" ? "Κάθε παίκτης ξεκινά σαν μέσος παίκτης της λίγκας. Οι πιθανότητές του ενημερώνονται μετά από κάθε ματς, και μέσα στο ματς." : "Σταθερές πιθανότητες από τους μέσους όρους κάθε παίκτη ως πριν το ματς."}</p>
        <div class="p2score"><div><b>${f1(M.h)}</b><span>${esc(J.hn)}</span></div><div><b>${f1(M.a)}</b><span>${esc(J.an)}</span></div></div>
        <div class="pbar"><i class="h" style="width:${pc(M.p, 1)}"></i><i class="a" style="width:${pc(1 - M.p, 1)}"></i></div>
        <div class="plab"><span>Νίκη ${pc(M.p, 1)}</span><span>Νίκη ${pc(1 - M.p, 1)}</span></div>
        ${F ? `<p class="p2final">Τελικό: <b>${F[0]}-${F[1]}</b></p>` : ""}
        <p class="muted small">${N} παρτίδες${F ? ", μόνο με όσα ξέραμε πριν το ματς" : ""}.${J.out.length ? ` Εκτός: ${J.out.map(esc).join(", ")}.` : ""}</p>
      </div>
      <div class="p2grid">
        ${this.card("Διαφορά", M.margin, { split: 0, act: F && F[0] - F[1], lab: (k) => (k > 0 ? `${J.hn} +${k}` : k < 0 ? `${J.an} +${-k}` : "ισοπαλία"), tail: (k, up, dn) => (k > 0 ? [`${J.hn} +${k} ή παραπάνω`, up] : [`${J.an} +${-k} ή παραπάνω`, dn]) })}
        ${this.card("Σύνολο πόντων", M.total, { c: "var(--c3)", act: F && F[0] + F[1] })}
        ${this.card(`Πόντοι ${J.hn}`, M.sh, { c: "var(--c1)", act: F && F[0] })}
        ${this.card(`Πόντοι ${J.an}`, M.sa, { c: "var(--c2)", act: F && F[1] })}
      </div>
      <div class="sec"><h2>Παίκτες</h2></div><div id="p2pl"></div>`;
    this.players();
  }

  players() {
    const J = this.J, M = this.M, s = this.stat;
    this.charts = this.charts.filter((c) => !c.pl);
    // κοινός άξονας για όλους, ώστε να συγκρίνονται με το μάτι
    const top = Math.max(4, ...M.pl.map((p) => { const h = p.h[s]; let i = h.p.length - 1; while (i > 0 && h.p[i] < 0.002) i--; return Math.max(h.o + i, J.P[p.pid].act?.[s] ?? 0); }));
    const row = (p) => {
      const P = J.P[p.pid], h = p.h[s], q = this.range(h), a = P.act;
      return `<div class="p2row"><div class="p2n"><b>${esc(P.n)}</b><span class="muted small">${Math.round(P.min)}′</span></div>
        <div class="p2v"><span><b>${f1(p.mu[s])}</b> μέση τιμή</span><span>${q[0]}-${q[1]} στα 8/10</span>${J.final ? `<span class="act">${a ? `έκανε <b>${a[s]}</b>` : "δεν έπαιξε"}</span>` : ""}</div>
        ${this.svg(h, { c: p.t ? "var(--c2)" : "var(--c1)", act: a?.[s], lo: 0, hi: top, h: 74, past: P.past[s], pl: true, unit: P2kPage.ST[s][0] })}
        ${p.trail && s !== 1 && s !== 2 ? this.trail(p, s) : ""}</div>`;
    };
    const team = (t) => `<div class="card"><h3>${esc(t ? J.an : J.hn)}</h3>${[...M.pl].filter((p) => p.t === t).sort((a, b) => b.mu[s] - a.mu[s]).map(row).join("")}</div>`;
    $("#p2pl", this.el).innerHTML = `<div class="chips p2st">${P2kPage.ST.map((x, i) => `<button class="chip" data-stat="${i}" aria-pressed="${i === s}">${x[0][0].toUpperCase() + x[0].slice(1)}</button>`).join("")}</div>
      <p class="muted small">Μπάρες: τι έβγαλε η προσομοίωση. Τελείες κάτω: τα πραγματικά φετινά ματς του παίκτη πριν από αυτό.${J.final ? " Γραμμή: τι έκανε σε αυτό το ματς." : ""} Άγγιξε ένα γράφημα για πιθανότητες.</p>
      <div class="p2grid">${team(0)}${team(1)}</div>`;
  }

  range(h) { let c = 0, a = null, b = null; h.p.forEach((x, i) => { c += x; if (a == null && c >= .1) a = h.o + i; if (b == null && c >= .9) b = h.o + i; }); return [a, b ?? h.o + h.p.length - 1]; }

  card(t, h, o) { const q = this.range(h); return `<div class="card"><h3>${esc(t)}</h3>${this.svg(h, { ...o, h: 130, trim: true })}<p class="muted small">Στα 8 από τα 10: ${o.split === 0 ? `από ${esc(o.lab(q[0]))} έως ${esc(o.lab(q[1]))}` : `${q[0]}-${q[1]}`}</p></div>`; }

  /** ιστόγραμμα· split: χρώμα ανά πλευρά, act: πραγματικό αποτέλεσμα, past: τελείες από πραγματικά ματς */
  svg(h, o) {
    let lo = o.lo ?? h.o, hi = o.hi ?? h.o + h.p.length - 1;
    if (o.trim) { const m = Math.max(...h.p) * 0.01; let i = 0, j = h.p.length - 1; while (h.p[i] < m) i++; while (h.p[j] < m) j--; lo = h.o + i; hi = h.o + j; if (o.act != null) { lo = Math.min(lo, o.act); hi = Math.max(hi, o.act); } }
    const W = 340, H = o.h, B = o.past ? 26 : 18, T = o.act != null ? 14 : 4, n = hi - lo + 1, w = W / n, at = (k) => h.p[k - h.o] || 0;
    let mx = 0; for (let k = lo; k <= hi; k++) mx = Math.max(mx, at(k));
    const Y = (v) => (H - B - T) * v / mx, X = (k) => (k - lo) * w;
    let g = "";
    for (let k = lo; k <= hi; k++) { const y = Y(at(k)); if (y > 0.05) g += `<rect x="${(X(k) + w * .08).toFixed(2)}" y="${(H - B - y).toFixed(2)}" width="${(w * .84).toFixed(2)}" height="${y.toFixed(2)}" fill="${o.split === 0 ? (k > 0 ? "var(--c1)" : "var(--c2)") : o.c}"/>`; }
    const step = [1, 2, 5, 10, 20, 25, 50].find((x) => n / x <= 8) || 50;
    for (let k = Math.ceil(lo / step) * step; k <= hi; k += step) g += `<text x="${Math.min(W - 8, Math.max(6, X(k) + w / 2)).toFixed(1)}" y="${H - B + 12}" text-anchor="middle">${o.split === 0 ? Math.abs(k) : k}</text>`;
    if (o.past) { const c = {}; for (const v of o.past) if (v >= lo && v <= hi) { const i = (c[v] = (c[v] || 0) + 1) - 1; if (i < 3) g += `<circle cx="${(X(v) + w / 2).toFixed(1)}" cy="${H - 9 + i * 3.4}" r="1.6" fill="var(--fg)" opacity=".55"/>`; } }
    if (o.act != null) { const x = X(o.act) + w / 2; g += `<line x1="${x}" x2="${x}" y1="${T}" y2="${H - B}" stroke="var(--fg)" stroke-width="2"/><text class="ac" x="${Math.min(W - 12, Math.max(12, x))}" y="${T - 3}" text-anchor="middle">${o.split === 0 ? Math.abs(o.act) : o.act}</text>`; }
    const i = this.charts.push({ h, o, lo, w }) - 1; this.charts[i].id = `c${this.seq = (this.seq || 0) + 1}`; this.charts[i].pl = o.pl;
    return `<svg class="p2c" data-c="${this.charts[i].id}" viewBox="0 0 ${W} ${H}" role="img" aria-label="κατανομή">${g}</svg><div class="p2r small" aria-live="polite"></div>`;
  }

  read(el, e) {
    const c = this.charts.find((x) => x.id === el.dataset.c); if (!c) return;
    const b = el.getBoundingClientRect(), k = c.lo + Math.floor((e.clientX - b.left) / b.width * 340 / c.w), p = (i) => c.h.p[i - c.h.o] || 0;
    let up = 0, dn = 0; c.h.p.forEach((v, i) => { if (c.h.o + i >= k) up += v; if (c.h.o + i <= k) dn += v; });
    const [t, v] = c.o.tail ? c.o.tail(k, up, dn) : [`${k}+${c.o.unit ? " " + c.o.unit : ""}`, up];
    el.nextElementSibling.innerHTML = `<b>${esc(t)}: ${pc(v, 1)}</b> <span class="muted">· ακριβώς: ${pc(p(k), 1)}</span>`;
  }

  /** Bayes: πώς άλλαξε η γνώμη του μοντέλου μετά από κάθε ματς */
  trail(p, s) {
    const T = p.trail, three = s === 3, y = T.map((x) => (three ? x[1] : x[0])), last = y[y.length - 1];
    const u = three ? "% στα τρίποντα" : " πόντοι στα 30′";
    return `<details><summary class="small">Πώς έμαθε: ${f1(y[0])} → ${f1(last)}${u}</summary>${lineChart([{ c: p.t ? "var(--c2)" : "var(--c1)", pts: y.map((v, i) => [i, v]) }], { h: 130, labels: y.map((_, i) => (i ? `${i}ο` : "αρχή")) })}</details>`;
  }
}

$("#theme").addEventListener("click", themeToggle);
$("#foot").innerHTML = "Προσομοίωση, όχι βεβαιότητα. Δεν αποτελεί συμβουλή· παίξε υπεύθυνα, 21+.";
new P2kPage($("#view")).start();
