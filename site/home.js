/* =============================================================================
   o-dimarxos · αρχική: τα προγνωστικά των επόμενων αγώνων και το ρεκόρ τους.
   Δεδομένα: data/home.json (scripts/build_dashboard.py) + tips.json (scripts/football/tipsters.py).
   ============================================================================= */
"use strict";
const HUI = { day: null, lg: "all" };
let HOME = null, HTIPS = { items: [] }, SHOWN = [], NOTES = {}, PROPS = null;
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
  const L = LEAGUES[g.lg] || {}, tips = gameTips(g, HTIPS);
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
  return `<article class="card game click" data-gi="${i}" tabindex="0" title="Λεπτομέρειες αγώνα"><div class="hd"><span class="tag">${esc(lgName(g.lg))}</span><span>${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span></div>
    ${body}
    ${picks.length ? `<div class="picks">${picks.map((p) => pickBadge(g, p)).join("")}</div>` : ""}
    <div class="muted" style="font-size:11px">${picks.length ? "" : "Καμία ★ επιλογή."}${rest ? ` ${rest} ακόμα με θετικό EV σε αγορές χωρίς κερδοφόρο ιστορικό.` : ""}</div>
    ${tips.length ? `<div class="tipsline">${tips.slice(0, 3).map((t) => tipAny(t)).join("<br>")}${tips.length > 3 ? `<br><span class="muted">+${tips.length - 3} ακόμα tips</span>` : ""}</div>` : ""}<div class="more">Λεπτομέρειες ›</div></article>`;
}

// ----------------------------------------------------------------------------- picks της ημέρας
// Μία επιλογή ανά αγώνα (η καλύτερη σε EV), μόνο θετικό EV και απόδοση ως 4.5. Πρώτα όσες είναι σε αγορά με
// κερδοφόρο ιστορικό (★), μετά οι υπόλοιπες κατά EV.
const MAX_PICKS = 8, MAX_ODDS = 4.5;
function dayPicks(games) {
  const out = [];
  for (const g of games) {
    const c = (g.picks || []).filter((p) => p.ev > 0 && p.odds <= MAX_ODDS).sort((a, b) => b.ev - a.ev)[0];
    if (c) out.push({ g, p: c, star: proven(g.lg, c.k) });
  }
  return out.sort((a, b) => (b.star - a.star) || (b.p.ev - a.p.ev)).slice(0, MAX_PICKS);
}
function pickLabel(g, p) {
  if (p.k === "total") return (p.side === "over" ? "Over " : "Under ") + (g.mt || (g.o25 != null ? "2.5" : ""));
  if (p.k === "ml" || p.k === "spread") return (p.side === "home" ? g.hn : g.an) + (p.k === "spread" && isNum(g.ms) ? " " + sg(p.side === "home" ? g.ms : -g.ms, 1) : "");
  return { "1": `1 · ${g.hn}`, "Χ": "Χ · ισοπαλία", "2": `2 · ${g.an}` }[p.side] || p.side;
}
function pickCard({ g, p, star }) {
  const pm = (1 + p.ev) / p.odds;                       // πιθανότητα του μοντέλου για την επιλογή
  const pmk = p.k === "1x2" || p.k === "ml" ? "winner" : "other";
  // πρώτα τα tips της ίδιας αγοράς με το pick
  const tips = gameTips(g, HTIPS).slice().sort((a, b) => ((b.mk || "winner") === pmk) - ((a.mk || "winner") === pmk));
  return `<article class="card pick click" data-gk="${esc(g.lg + "|" + g.d + "|" + g.h + "|" + g.a)}" tabindex="0">
    <div class="hd"><span class="tag">${esc(lgName(g.lg))}</span><span>${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span>
      ${star ? '<span class="badge good">★ με ιστορικό</span>' : '<span class="badge">χωρίς ιστορικό</span>'}</div>
    <div class="pm">${esc(g.hn)} – ${esc(g.an)}</div>
    <div class="psel"><b>${esc(PICK[p.k] || p.k)}: ${esc(pickLabel(g, p))}</b><span class="odds" title="Δεκαδική απόδοση: 1€ γίνεται ${f2(p.odds)}€ αν βγει">${f2(p.odds)}</span></div>
    <div class="plab"><span>Απόδοση ${f2(p.odds)}${isNum(p.max) ? ` · καλύτερη ${f2(p.max)}` : ""} <span class="muted">(μέση στοιχηματικών)</span></span></div>
    <div class="plab"><span>Μοντέλο <b>${pc(pm)}</b></span><span>Η απόδοση «λέει» ${pc(1 / p.odds)}</span><span>EV <b class="good">${sg(100 * p.ev, 1)}%</b></span></div>
    ${NOTES[gkey(g)] ? `<p class="note clamp">${esc(NOTES[gkey(g)].t)}</p>` : ""}
    ${tips.length ? `<div class="tipsline">${tips.slice(0, 2).map((t) => tipAny(t, pmk)).join("<br>")}</div>` : ""}
  </article>`;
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
  const first = days.find((d) => d >= today) || days[days.length - 1] || null;
  if (!HUI.day || !days.includes(HUI.day)) HUI.day = first;
  $("#foot").innerHTML = `Ενημέρωση δεδομένων: ${esc(HOME.updated)} UTC · Tips: ${HTIPS.updated ? esc(HTIPS.updated) : "–"} · Δεν αποτελεί συμβουλή· παίξε υπεύθυνα, 21+.`;
  if (location.hash === "#analysis") return renderFull(el, days);
  renderPicks(el, first);
}

// NBA απόψε: η τριάδα με το «γιατί» σε pop up
function legLabel(l) {
  if (l.k === "total") return `${l.side === "over" ? "Over" : "Under"} ${l.line}`;
  const who = l.side === "home" ? l.hn : l.an;
  return l.k === "ml" ? `Νίκη ${who}` : `${who} ${sg(l.line, 1)}`;
}
function trebleCard(T) {
  if (!T || !T.legs?.length) return "";
  const at = T.at ? new Date(T.at.replace("Z", ":00Z")).toLocaleTimeString("el-GR", { timeZone: ATH, hour: "2-digit", minute: "2-digit" }) : "";
  return `<section class="card treble">
    <div class="th"><h2>🏀 NBA απόψε · ${T.legs.length === 3 ? "τριάδα" : T.legs.length + " επιλογές"}</h2><span class="odds">${f2(T.odds)}</span></div>
    <div class="tl">${T.legs.map((l, i) => `<button class="leg" data-leg="${i}">
        <span class="lt">${esc(l.tm)}</span><span class="lm">${esc(l.hn)} – ${esc(l.an)}<b>${esc(legLabel(l))}</b></span>
        <span class="lo">${f2(l.odds)}</span><span class="lw">γιατί ›</span></button>`).join("")}</div>
    <div class="muted small">Μοντέλο: πιάνει ${pc(T.p)} · η απόδοση «λέει» ${pc(T.pi)}. Αποδόσεις DraftKings${at ? " (" + at + ")" : ""}· στις ελληνικές στοιχηματικές θα διαφέρουν λίγο.
      Προτεραιότητα στα Over/Under, τη μόνη αγορά NBA όπου το μοντέλο έχει θετικό ιστορικό (μικρό δείγμα). Παίξε μικρά ποσά.</div>
  </section>`;
}

// NBA props: παίκτες όπου τα μοντέλα περιμένουν αισθητά πάνω από τον μέσο όρο τους + props των tipsters
const STAT_GR = { pts: "πόντοι", reb: "ριμπάουντ", ast: "ασίστ" };
function propsCard(P) {
  if (!P?.outliers?.length) return "";
  const models = Object.keys(P.mae || {}).filter((k) => k !== "Μέσος όρος σεζόν");
  const rows = P.outliers.slice(0, 12).map((o) => `<tr>
      <td><b>${esc(o.player)}</b><br><span class="muted">${STAT_GR[o.stat] || o.stat} · ${esc(o.team)}–${esc(o.opp)} ${o.d ? esc(dayLabel(o.d)) + " " : ""}${esc(o.time)}</span></td>
      <td>${f1(o.avg)}</td><td>${f1(o.l5)}</td>
      ${models.map((m) => `<td class="${o[m] - o.avg >= 1.5 ? "good" : ""}">${f1(o[m])}</td>`).join("")}
      <td>${o.agree}/${models.length}</td></tr>
      ${o.abs ? `<tr class="abs"><td colspan="${4 + models.length}">απόντες ${esc(o.team)}: ${esc(o.abs)}</td></tr>` : ""}`).join("");
  const tips = (HOME.games || []).filter((g) => g.lg === "NBA").flatMap((g) => (g.tips || []).filter((t) => t.src === "betarades" && t.mk === "other")
    .map((t) => `<li><b>${esc(t.sel)}</b>${isNum(t.odds) ? " @" + f2(t.odds) : ""} <span class="muted">· ${esc(g.hn)} – ${esc(g.an)}</span></li>`));
  const mae = P.mae ? Object.entries(P.mae).map(([k, v]) => `${esc(k)} ${f2(v[0])}` +
      (P.diff?.[k] ? ` (${sg(P.diff[k][0][0], 2)} ± ${f2(P.diff[k][0][1])})` : "")).join(" · ") : "";
  return `<section class="card propsc">
    <div class="th"><h2>🏀 NBA props απόψε</h2><span class="muted small">${esc(P.made || "")}</span></div>
    <p class="muted small">Παίκτες όπου τα μοντέλα περιμένουν αισθητά περισσότερα από τον μέσο όρο σεζόν, κυρίως λόγω απόντων συμπαικτών.
      Προτάσεις, όχι ελεγμένες με αποδόσεις: σύγκρινε με τη γραμμή της στοιχηματικής σου.</p>
    <div class="tbl"><table><thead><tr><th>Παίκτης</th><th>Μ.Ο.</th><th>Τελ. 5</th>${models.map((m) => `<th>${esc(m === "Χρονοσειρά" ? "ΧΣ" : m === "Feedforward" ? "FF" : m)}</th>`).join("")}<th>Συμφ.</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${tips.length ? `<h3>Props από tipsters (Betarades)</h3><ul class="ptips">${tips.join("")}</ul>` : ""}
    <div class="muted small">Μέσο λάθος πόντων σε αγώνες που τα μοντέλα δεν είχαν δει${P.n_eval ? ` (${P.n_eval} εμφανίσεις, τελευταίες 8 εβδομάδες)` : ""}: ${mae}.
      ${P.diff ? "Σε παρένθεση: διαφορά από τον μέσο όρο σεζόν ± σφάλμα (αρνητικό = καλύτερο)." : ""}</div>
  </section>`;
}

// πρώτη σελίδα: τα picks της ημέρας και το κουμπί για την πλήρη ανάλυση
function renderPicks(el, day) {
  const games = HOME.games.filter((g) => g.d === day);
  const P = dayPicks(games);
  SHOWN = P.map((x) => x.g);
  const nStar = P.filter((x) => x.star).length;
  el.innerHTML = `<section class="card phero">
      <h1>Picks της ημέρας</h1>
      <p>${esc(dayLabel(day))} · ώρες Ελλάδας · ${games.length} αγώνες σε ${new Set(games.map((g) => g.lg)).size} λίγκες. Η καλύτερη επιλογή ανά αγώνα όπου η πιθανότητα του μοντέλου
        ξεπερνάει την τιμή της αγοράς (θετικό EV). <b>★</b> = αγορά όπου το μοντέλο έχει βγάλει κέρδος στο παρελθόν.</p>
      ${P.length && !nStar ? `<p class="warn">Σήμερα καμία επιλογή δεν είναι σε αγορά με κερδοφόρο ιστορικό· οι παρακάτω είναι ενδεικτικές, όχι αποδεδειγμένες.</p>` : ""}
    </section>
    ${trebleCard(HOME.nba_treble)}
    ${propsCard(PROPS)}
    ${P.length ? `<div class="picks-grid">${P.map(pickCard).join("")}</div>` : `<div class="card empty">Καμία επιλογή με θετικό EV σήμερα.</div>`}
    <div class="go">
      <a class="card cta" href="#analysis"><div><h2>Πλήρης ανάλυση</h2><p>Όλοι οι αγώνες με πιθανότητες, σκορ, tips και λεπτομέρειες ανά αγώνα, και το ρεκόρ των προγνωστικών.</p></div><span class="btn">Πλήρης ανάλυση →</span></a>
      <a class="card cta alt" href="dashboard.html"><div><h2>Dashboard</h2><p>Βαθμολογίες, ratings ομάδων, κορυφαίοι παίκτες, φόρμα, τάσεις. Στήσ' το όπως θέλεις.</p></div><span class="btn">Άνοιγμα →</span></a>
    </div>`;
}

// πλήρης ανάλυση: όλοι οι αγώνες ανά μέρα/λίγκα και το ρεκόρ
function renderFull(el, days) {
  const dayGames = HOME.games.filter((g) => g.d === HUI.day);
  const lgs = [...new Set(dayGames.map((g) => g.lg))];
  if (HUI.lg !== "all" && !lgs.includes(HUI.lg)) HUI.lg = "all";
  const list = dayGames.filter((g) => HUI.lg === "all" || g.lg === HUI.lg);
  SHOWN = list;
  el.innerHTML = `<div class="sec"><a class="btn" href="#">← Picks της ημέρας</a><h2>Πλήρης ανάλυση</h2><div class="chips">${days.map((d) => `<button class="chip" data-day="${d}" aria-pressed="${d === HUI.day}">${esc(dayLabel(d))}<span class="ct">${HOME.games.filter((g) => g.d === d).length}</span></button>`).join("")}</div></div>
    <div class="chips" style="margin-bottom:12px"><button class="chip" data-lg="all" aria-pressed="${HUI.lg === "all"}">Όλες</button>${lgs.map((l) => `<button class="chip" data-lg="${l}" aria-pressed="${HUI.lg === l}">${LEAGUES[l]?.ic || ""} ${esc(lgName(l))}<span class="ct">${dayGames.filter((g) => g.lg === l).length}</span></button>`).join("")}</div>
    ${list.length ? `<div class="games">${list.map((g, i) => gameCard(g, i)).join("")}</div>` : `<div class="card empty">Κανένας αγώνας.</div>`}
    <div class="sec"><h2>Ρεκόρ προγνωστικών</h2><span class="muted" style="font-size:13px">picks με θετικό EV, 1 μονάδα το καθένα, απόδοση κλεισίματος</span></div>
    <div class="recs">${["NBA", "E", "U", "GBL", "WBL2"].map((l) => recordCard(l, HOME.record[l])).join("")}${recordCard("E0", HOME.record.E0)?.replace("Premier League", "Ποδόσφαιρο")}${tipsterRecord()}</div>`;
}

window.addEventListener("hashchange", () => { if (!history.state?.mpop) { render(); window.scrollTo(0, 0); } });
document.addEventListener("click", (e) => {
  const d = e.target.closest("[data-day]"); if (d) { HUI.day = d.dataset.day; HUI.lg = "all"; render(); return; }
  const l = e.target.closest("[data-lg]"); if (l) { HUI.lg = l.dataset.lg; render(); return; }
  const c = e.target.closest("[data-gi]"); if (c) { openGame(+c.dataset.gi); return; }
  const lg = e.target.closest("[data-leg]");
  if (lg) {
    const l = HOME.nba_treble.legs[+lg.dataset.leg], key = [l.lg, l.d, l.h, l.a].join("|");
    POP.why(l, legLabel(l), () => { const g = HOME.games.find((x) => gkey(x) === key); if (g) POP.open(g, gameTips(g, HTIPS), NOTES[key]); });
    return;
  }
  const k = e.target.closest("[data-gk]"); if (k) openKey(k.dataset.gk);
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const c = e.target.closest?.("[data-gi]"), k = e.target.closest?.("[data-gk]");
  if (c || k) { e.preventDefault(); c ? openGame(+c.dataset.gi) : openKey(k.dataset.gk); }
});
const gkey = (g) => [g.lg, g.d, g.h, g.a].join("|");
function openKey(key) { const g = HOME.games.find((x) => gkey(x) === key); if (g) POP.open(g, gameTips(g, HTIPS), NOTES[key]); }
function openGame(i) { const g = SHOWN[i]; if (g) POP.open(g, gameTips(g, HTIPS), NOTES[gkey(g)]); }
$("#theme").addEventListener("click", themeToggle);
Promise.all([getJSON("data/home.json?v=__BUILD__").catch(() => null), loadTips(), getJSON("notes.json?v=__BUILD__").catch(() => null),
  getJSON("props.json?v=__BUILD__").catch(() => null)])
  .then(([h, t, n, p]) => { HOME = h; HTIPS = t || { items: [] }; NOTES = n?.notes || {}; PROPS = p; render(); });
