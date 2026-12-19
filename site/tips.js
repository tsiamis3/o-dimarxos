/* =============================================================================
   o-dimarxos · Tips από tipsters (#/tips)

   Ενδεικτική σελίδα για να φαίνεται ότι τα δεδομένα ανανεώνονται: για κάθε αγώνα η επιλογή με τα περισσότερα
   tips, πόσοι την προτείνουν, η απόδοση και πώς άλλαξε η συναίνεση από το πρώτο στιγμιότυπο.
   Δεδομένα: tips.json (scripts/football/tipsters.py).
   ============================================================================= */
"use strict";
let TPD = null;
const TPUI = { lg: "England Premier League" };
NAV.tips = "#/tips";
// Πρώτα το τελευταίο commit στο GitHub (το workflow «Tips» το ανανεώνει κάθε λίγες ώρες, χωρίς νέο deploy),
// αλλιώς το αντίγραφο του site.
const TP_RAW = "https://raw.githubusercontent.com/tsiamis3/o-dimarxos/main/site/tips.json";
const tpGet = (u) => fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(r.status)));
const tpLoad = () => tpGet(TP_RAW + "?t=" + Date.now()).catch(() => tpGet("tips.json?v=__BUILD__"));

const tpTime = (iso) => { if (!iso) return "–"; const d = new Date(iso.replace("Z", ":00Z"));
  return d.toLocaleString("el-GR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Athens" }); };
const tpAgo = (iso) => { const h = (Date.now() - new Date(iso.replace("Z", ":00Z"))) / 36e5;
  return h < 1 ? `${Math.max(1, Math.round(h * 60))} λεπτά` : h < 48 ? `${Math.round(h)} ώρες` : `${Math.round(h / 24)} μέρες`; };

Views.tips = () => {
  if (!TPD) { tpLoad().then((x) => { TPD = x || { error: true }; if (route().view === "tips") render(); }).catch(() => { TPD = { error: true }; render(); });
    return `<div class="empty">Φόρτωση…</div>`; }
  if (TPD.error || !TPD.items || !TPD.items.length) return `<div class="empty">Δεν υπάρχουν ακόμα tips (τρέξε το workflow «Tips»).</div>`;
  const J = TPD, lgs = Object.keys(J.leagues);
  if (!lgs.includes(TPUI.lg)) TPUI.lg = lgs[0] || "";
  const now = new Date().toISOString().slice(0, 16) + "Z";
  const rows = J.items.filter((x) => x.league === TPUI.lg);
  const up = rows.filter((x) => !x.kickoff || x.kickoff >= now), past = rows.filter((x) => x.kickoff && x.kickoff < now).reverse();
  const tr = (x) => { const h = x.hist, f = h[0], p0 = isNum(f[1]) ? Math.round((100 * f[1]) / Math.max(1, f[2])) : null, d = isNum(x.pct) && p0 != null ? x.pct - p0 : 0, impl = x.odds ? 100 / x.odds : null;
    return `<tr><td class="muted" style="white-space:nowrap">${tpTime(x.kickoff)}</td>
      <td><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.event)}</a> <span class="muted" style="font-size:11px">${esc(x.source === "olbg" ? "OLBG" : "Betarades")}</span></td>
      <td><b>${esc(x.selection)}</b> ${x.market && x.market !== x.selection ? `<span class="muted" style="font-size:12px">${esc(x.market)}</span>` : ""}</td>
      <td class="n">${isNum(x.odds) ? (+x.odds).toFixed(2) : "–"}</td>
      <td class="n">${isNum(x.win_tips) ? `${x.win_tips}/${x.total_tips}` : isNum(x.stake) ? `stake ${x.stake}` : "–"}</td>
      <td class="n">${isNum(x.pct) ? `<b>${x.pct}%</b>` : isNum(x.profit) ? `<b style="color:var(--${x.profit > 0 ? "good" : x.profit < 0 ? "bad" : "muted"})">${x.profit > 0 ? "+" : ""}${x.profit}</b>` : `<span class="muted">εκκρεμεί</span>`}</td>
      <td class="n muted">${impl ? impl.toFixed(0) + "%" : "–"}</td>
      <td class="n">${x.experts || ""}</td>
      <td class="n" title="${h.length} στιγμιότυπα από ${tpTime(x.first_seen)}">${h.length > 1 ? `<span style="color:var(--${d > 0 ? "good" : d < 0 ? "bad" : "muted"})">${d > 0 ? "+" : ""}${d}</span> <span class="muted">(${h.length})</span>` : `<span class="muted">νέο</span>`}</td></tr>`; };
  const tbl = (list) => list.length ? `<div class="tbl"><table><thead><tr><th>Ώρα (Ελλάδα)</th><th>Αγώνας</th><th>Επιλογή σμήνους</th><th class="n">Απόδ.</th><th class="n">Tips / Stake</th><th class="n">Συναίνεση / Αποτ.</th><th class="n">Αγορά</th><th class="n">Experts</th><th class="n">Μεταβολή</th></tr></thead>
      <tbody>${list.map(tr).join("")}</tbody></table></div>` : `<div class="empty">Κανένας αγώνας.</div>`;
  return `<section class="card"><h2>Tips από tipsters</h2>
    <p style="margin:0 0 10px;max-width:84ch">Για κάθε αγώνα: η επιλογή με τα περισσότερα tips της κοινότητας της OLBG, και τα προγνωστικά του Betarades.gr με το stake και το αποτέλεσμά τους (σε μονάδες). Κάθε run του workflow κρατά ένα στιγμιότυπο, οπότε η στήλη «Μεταβολή» δείχνει πόσες μονάδες άλλαξε η συναίνεση από την πρώτη φορά που είδαμε τον αγώνα. «Αγορά» = η πιθανότητα που αντιστοιχεί στην απόδοση.</p>
    <div class="tiles">${tile(J.updated ? tpAgo(J.updated) : "–", "από την τελευταία ενημέρωση")}${tile(J.runs, "στιγμιότυπα συνολικά")}${tile(J.items.length, "αγώνες (7 μέρες)")}${tile(lgs.length, "πρωταθλήματα")}</div>
    <p style="margin:10px 0 0"><label>Πρωτάθλημα <select id="tp-lg">${lgs.map((l) => `<option ${l === TPUI.lg ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <span class="muted" style="font-size:12px"> · τελευταία ενημέρωση ${tpTime(J.updated)}</span></p></section>
  <section class="card"><h2>Επόμενοι αγώνες</h2>${tbl(up)}</section>
  ${past.length ? `<section class="card"><h2>Έχουν ήδη παιχτεί</h2>${tbl(past)}</section>` : ""}`;
};
Views.tips.bind = (el) => { const s = $("#tp-lg", el); if (s) s.addEventListener("change", () => { TPUI.lg = s.value; render(); }); };
