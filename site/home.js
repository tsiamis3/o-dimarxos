/* =============================================================================
   o-dimarxos · αρχική: τα προγνωστικά των επόμενων αγώνων και το ρεκόρ τους.
   Δεδομένα: data/home.json (scripts/build_dashboard.py) + tips.json (scripts/football/tipsters.py).
   ============================================================================= */
"use strict";
const HUI = { day: null, lg: "all" };
let HOME = null, HTIPS = { items: [] }, SHOWN = [];
const POP = new MatchPopup();

// picks με θετικό EV· «με ιστορικό» μόνο όπου το backtest του μοντέλου είναι θετικό (π.χ. NBA over/under)
function proven(lg, k) { const r = HOME.record[lg]?.[k]; return !!(r && r.n >= 30 && r.roi > 0); }
const PICK = { ml: "Νικητής", spread: "Χάντικαπ", total: "O/U", "1x2": "1Χ2" };
function pickBadge(g, p) {
  const side = p.k === "total" ? (p.side === "over" ? "Over" : "Under") + (g.mt ? " " + g.mt : g.o25 != null ? " 2.5" : "")
    : p.k === "ml" || p.k === "spread" ? (p.side === "home" ? g.hn : g.an) + (p.k === "spread" && isNum(g.ms) ? " " + sg(p.side === "home" ? g.ms : -g.ms, 1) : "") : p.side;
  const ok = proven(g.lg, p.k);
  return `<span class="badge ${ok ? "good" : "acc"}" title="EV ${sg(100 * p.ev, 1)}%${ok ? " · θετικό ιστορικό σε αυτή την αγορά" : " · χωρίς θετικό ιστορικό"}">${ok ? "★ " : ""}${esc(PICK[p.k] || p.k)}: ${esc(side)} @${f2(p.odds)}</span>`;
}

function gameCard(g, i) {
  const L = LEAGUES[g.lg] || {}, tips = tipsFor(HTIPS, g.lg, g.hn, g.an);
  let body;
  if (L.s === "football") {
    const fav = Math.max(g.pH || 0, g.pD || 0, g.pA || 0);
    body = `<div class="teams"><span class="nm ${g.pH === fav ? "fav" : ""}">${esc(g.hn)}</span><span class="sc">${f1(g.eh)}</span>
        <span class="nm ${g.pA === fav ? "fav" : ""}">${esc(g.an)}</span><span class="sc">${f1(g.ea)}</span></div>
      <div><div class="pbar"><i class="h" style="width:${pc(g.pH, 1)}"></i><i class="d" style="width:${pc(g.pD, 1)}"></i><i class="a" style="width:${pc(g.pA, 1)}"></i></div>
      <div class="plab"><span>1 ${pc(g.pH)}</span><span>Χ ${pc(g.pD)}</span><span>2 ${pc(g.pA)}</span></div></div>
      <div class="plab"><span>Over 2.5: <b>${pc(g.o25)}</b>${isNum(g.mo25) ? ` <span class="muted">(αγορά ${pc(g.mo25)})</span>` : ""}</span><span>Γκολ-γκολ: <b>${pc(g.btts)}</b></span></div>`;
  } else {
    const p = g.p, tot = g.tot, ln = g.line;
    const hs = isNum(tot) && isNum(ln) ? (tot - ln) / 2 : null, as = isNum(tot) && isNum(ln) ? (tot + ln) / 2 : null;
    body = `<div class="teams"><span class="nm ${p >= .5 ? "fav" : ""}">${esc(g.hn)}</span><span class="sc">${isNum(hs) ? Math.round(hs) : "–"}</span>
        <span class="nm ${p < .5 ? "fav" : ""}">${esc(g.an)}</span><span class="sc">${isNum(as) ? Math.round(as) : "–"}</span></div>
      <div><div class="pbar"><i class="h" style="width:${pc(p, 1)}"></i><i class="a" style="width:${pc(1 - p, 1)}"></i></div>
      <div class="plab"><span>${pc(p)} γηπεδούχος</span>${isNum(g.mp) ? `<span>αγορά ${pc(g.mp)}</span>` : ""}<span>${pc(1 - p)} φιλοξ.</span></div></div>
      <div class="plab"><span>Σύνολο: <b>${f1(tot)}</b>${isNum(g.mt) ? ` <span class="muted">(γραμμή ${g.mt})</span>` : ""}</span><span>Διαφορά: <b>${isNum(ln) ? sg(-ln) : "–"}</b></span></div>`;
  }
  // στην αρχική μόνο οι επιλογές σε αγορές με θετικό ιστορικό (★)· οι υπόλοιπες με θετικό EV μόνο ως πλήθος
  const all = (g.picks || []).filter((p) => p.ev > 0).sort((a, b) => b.ev - a.ev), picks = all.filter((p) => proven(g.lg, p.k)), rest = all.length - picks.length;
  return `<article class="card game click" data-gi="${i}" tabindex="0" title="Λεπτομέρειες αγώνα"><div class="hd"><span class="tag">${esc(lgName(g.lg))}</span><span>${esc(dayLabel(g.d))}${g.tm && g.lg !== "NBA" ? " · " + esc(g.tm) : ""}</span></div>
    ${body}
    ${picks.length ? `<div class="picks">${picks.map((p) => pickBadge(g, p)).join("")}</div>` : ""}
    <div class="muted" style="font-size:11px">${picks.length ? "" : "Καμία ★ επιλογή."}${rest ? ` ${rest} ακόμα με θετικό EV σε αγορές χωρίς κερδοφόρο ιστορικό.` : ""}</div>
    ${tips.length ? `<div class="tipsline">${tips.map(tipText).join("<br>")}</div>` : ""}<div class="more">Λεπτομέρειες ›</div></article>`;
}

function recordCard(lg, rec) {
  if (!rec) return "";
  const L = LEAGUES[lg] || {};
  const rows = Object.entries(rec).filter(([k, v]) => k !== "winner" && v && v.n).map(([k, v]) =>
    `<div class="row"><span>${esc(v.name)} <span class="muted">· ${v.n} picks, ${v.won}-${v.lost ?? v.n - v.won}</span></span>
      ${spark(v.curve)}<b class="${v.roi > 0 ? "good" : "bad"}">${sg(100 * v.roi, 1)}%</b></div>`).join("");
  const w = rec.winner;
  if (!rows && !(w && w.n)) return "";
  return `<div class="card rec"><h3>${L.ic || ""} ${esc(lgName(lg))}${L.s === "football" ? ' <span class="muted" style="font-size:11px;font-weight:500">(όλα τα πρωταθλήματα μαζί)</span>' : ""}</h3>
    ${w && w.n ? `<div class="tiles" style="margin-bottom:8px">${tile(pc(w.acc, 1), `σωστός νικητής (${w.n})`)}${tile(isNum(w.acc30) ? pc(w.acc30, 1) : "–", "τελευταίες 30 μέρες")}${tile(f1(w.mae_margin), "μέσο λάθος διαφοράς")}</div>` : ""}
    ${rows || `<div class="muted" style="font-size:12px">Δεν υπάρχουν αποδόσεις για picks σε αυτή τη λίγκα.</div>`}</div>`;
}

function tipsterRecord() {
  const t = (HTIPS.items || []).filter((x) => x.source === "betarades" && isNum(x.profit));
  if (!t.length) return `<div class="card rec"><h3>Tipsters</h3><div class="muted" style="font-size:13px">Τα αποτελέσματα των tipsters συλλέγονται από τις ${HTIPS.runs ? "πρώτες ενημερώσεις" : "επόμενες ενημερώσεις"} (OLBG, Betarades).</div></div>`;
  const by = {};
  for (const x of t) { const k = tipLeague(x) || x.league; (by[k] ||= { n: 0, won: 0, st: 0, pl: 0 }); by[k].n++; by[k].won += x.profit > 0; by[k].st += +x.stake || 0; by[k].pl += +x.profit; }
  return `<div class="card rec"><h3>Betarades <span class="muted" style="font-size:11px;font-weight:500">(τελευταίες 7 μέρες)</span></h3>
    ${Object.entries(by).sort((a, b) => b[1].n - a[1].n).map(([k, v]) => `<div class="row"><span>${esc(lgName(k))} <span class="muted">· ${v.won}/${v.n}</span></span><span></span><b class="${v.pl > 0 ? "good" : "bad"}">${sg(v.pl, 0)} μον.</b></div>`).join("")}</div>`;
}

function render() {
  const el = $("#view");
  if (!HOME) { el.innerHTML = `<div class="empty">Τα δεδομένα δεν βρέθηκαν.</div>`; return; }
  const days = [...new Set(HOME.games.map((g) => g.d))].sort();
  const today = new Date().toLocaleDateString("en-CA", { timeZone: ATH });
  if (!HUI.day || !days.includes(HUI.day)) HUI.day = days.find((d) => d >= today) || days[days.length - 1] || null;
  const dayGames = HOME.games.filter((g) => g.d === HUI.day);
  const lgs = [...new Set(dayGames.map((g) => g.lg))];
  if (HUI.lg !== "all" && !lgs.includes(HUI.lg)) HUI.lg = "all";
  const list = dayGames.filter((g) => HUI.lg === "all" || g.lg === HUI.lg);
  SHOWN = list;
  const nVal = HOME.games.filter((g) => (g.picks || []).some((p) => p.ev > 0 && proven(g.lg, p.k))).length;
  el.innerHTML = `<section class="hero">
      <div class="card"><h1>Τα προγνωστικά της ημέρας</h1>
        <p>Μοντέλο για NBA, EuroLeague, EuroCup, GBL, Α2 γυναικών και 6 ποδοσφαιρικά πρωταθλήματα, μαζί με τη γνώμη των tipsters. Το <b>★</b> σημαίνει επιλογή με αξία σε αγορά όπου το μοντέλο έχει βγάλει κέρδος στο παρελθόν.</p>
        <div class="tiles">${tile(HOME.games.length, "αγώνες στις επόμενες μέρες")}${tile(nVal, "με ★ επιλογή")}${tile(HOME.leagues.length, "λίγκες")}${tile(esc(HOME.updated.slice(5, 16).replace("-", "/")), "ενημέρωση (UTC)")}</div></div>
      <a class="card cta" href="dashboard.html"><div><h2>Dashboard</h2><p>Βαθμολογίες, ratings ομάδων, κορυφαίοι παίκτες, φόρμα, τάσεις και πολλά ακόμα. Διάλεξε λίγκες και widgets και στήσε το όπως θέλεις.</p></div><span class="btn">Άνοιγμα →</span></a>
    </section>
    <div class="sec"><h2>Προγνωστικά</h2><div class="chips">${days.map((d) => `<button class="chip" data-day="${d}" aria-pressed="${d === HUI.day}">${esc(dayLabel(d))}<span class="ct">${HOME.games.filter((g) => g.d === d).length}</span></button>`).join("")}</div></div>
    <div class="chips" style="margin-bottom:12px"><button class="chip" data-lg="all" aria-pressed="${HUI.lg === "all"}">Όλες</button>${lgs.map((l) => `<button class="chip" data-lg="${l}" aria-pressed="${HUI.lg === l}">${LEAGUES[l]?.ic || ""} ${esc(lgName(l))}<span class="ct">${dayGames.filter((g) => g.lg === l).length}</span></button>`).join("")}</div>
    ${list.length ? `<div class="games">${list.map((g, i) => gameCard(g, i)).join("")}</div>` : `<div class="card empty">Κανένας αγώνας.</div>`}
    <div class="sec"><h2>Ρεκόρ προγνωστικών</h2><span class="muted" style="font-size:13px">picks με θετικό EV, 1 μονάδα το καθένα, απόδοση κλεισίματος</span></div>
    <div class="recs">${["NBA", "E", "U", "GBL", "WBL2"].map((l) => recordCard(l, HOME.record[l])).join("")}${recordCard("E0", HOME.record.E0)?.replace("Premier League", "Ποδόσφαιρο")}${tipsterRecord()}</div>`;
  $("#foot").innerHTML = `Ενημέρωση δεδομένων: ${esc(HOME.updated)} UTC · Tips: ${HTIPS.updated ? esc(HTIPS.updated) : "–"} · Δεν αποτελεί συμβουλή· παίξε υπεύθυνα, 21+.`;
}

document.addEventListener("click", (e) => {
  const d = e.target.closest("[data-day]"); if (d) { HUI.day = d.dataset.day; HUI.lg = "all"; render(); return; }
  const l = e.target.closest("[data-lg]"); if (l) { HUI.lg = l.dataset.lg; render(); return; }
  const c = e.target.closest("[data-gi]"); if (c) openGame(+c.dataset.gi);
});
document.addEventListener("keydown", (e) => { const c = e.target.closest?.("[data-gi]"); if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openGame(+c.dataset.gi); } });
function openGame(i) { const g = SHOWN[i]; if (g) POP.open(g, tipsFor(HTIPS, g.lg, g.hn, g.an)); }
$("#theme").addEventListener("click", themeToggle);
Promise.all([getJSON("data/home.json?v=__BUILD__").catch(() => null), loadTips()]).then(([h, t]) => { HOME = h; HTIPS = t || { items: [] }; render(); });
