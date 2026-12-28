/* =============================================================================
   o-dimarxos · αρχική: τα ματς της ημέρας ανά λίγκα (#NBA, #E0…), με τα tips (αν υπάρχουν) μέσα σε κάθε αγώνα.
   «Πλήρης ανάλυση» (#analysis): όλες οι λίγκες και το ρεκόρ των προγνωστικών.
   Δεδομένα: data/home.json (scripts/build_dashboard.py) + tips.json (scripts/football/tipsters.py).
   ============================================================================= */
"use strict";
const HUI = { day: null, lg: "all", home: null, night: null };
let HOME = null, HTIPS = { items: [] }, SHOWN = [], NOTES = {}, PROPS = null, BBS = null;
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

function basketBody(g) {
  const p = g.p, tot = g.tot, ln = g.line;
  const hs = isNum(tot) && isNum(ln) ? (tot - ln) / 2 : null, as = isNum(tot) && isNum(ln) ? (tot + ln) / 2 : null;
  return `<div class="teams"><span class="nm ${p >= .5 ? "fav" : ""}">${esc(g.hn)}</span><span class="sc">${isNum(hs) ? Math.round(hs) : "–"}</span>
      <span class="nm ${p < .5 ? "fav" : ""}">${esc(g.an)}</span><span class="sc">${isNum(as) ? Math.round(as) : "–"}</span></div>
    <div><div class="pbar"><i class="h" style="width:${pc(p, 1)}"></i><i class="a" style="width:${pc(1 - p, 1)}"></i></div>
    <div class="plab"><span>${pc(p)} γηπεδούχος</span>${isNum(g.mp) ? `<span>αγορά ${pc(g.mp)}</span>` : ""}<span>${pc(1 - p)} φιλοξ.</span></div></div>
    <div class="plab"><span>Σύνολο: <b>${f1(tot)}</b>${isNum(g.mt) ? ` <span class="muted">(γραμμή ${g.mt})</span>` : ""}</span><span>Διαφορά: <b>${isNum(ln) ? sg(-ln) : "–"}</b></span></div>`;
}

function footBody(g) {
  const fav = Math.max(g.pH || 0, g.pD || 0, g.pA || 0);
  return `<div class="teams"><span class="nm ${g.pH === fav ? "fav" : ""}">${esc(g.hn)}</span><span class="sc">${f1(g.eh)}</span>
      <span class="nm ${g.pA === fav ? "fav" : ""}">${esc(g.an)}</span><span class="sc">${f1(g.ea)}</span></div>
    <div><div class="pbar"><i class="h" style="width:${pc(g.pH, 1)}"></i><i class="d" style="width:${pc(g.pD, 1)}"></i><i class="a" style="width:${pc(g.pA, 1)}"></i></div>
    <div class="plab"><span>1 ${pc(g.pH)}</span><span>Χ ${pc(g.pD)}</span><span>2 ${pc(g.pA)}</span></div></div>
    <div class="plab"><span>Over 2.5: <b>${pc(g.o25)}</b>${isNum(g.mo25) ? ` <span class="muted">(αγορά ${pc(g.mo25)})</span>` : ""}</span><span>Γκολ-γκολ: <b>${pc(g.btts)}</b></span></div>`;
}
const gameBody = (g) => (LEAGUES[g.lg]?.s === "football" ? footBody(g) : basketBody(g));

function gameCard(g, i) {
  const tips = gameTips(g, HTIPS);
  // μόνο οι επιλογές σε αγορές με θετικό ιστορικό (★)· οι υπόλοιπες με θετικό EV μόνο ως πλήθος
  const all = (g.picks || []).filter((p) => p.ev > 0).sort((a, b) => b.ev - a.ev), picks = all.filter((p) => proven(g.lg, p.k)), rest = all.length - picks.length;
  return `<article class="card game click" data-gi="${i}" tabindex="0" title="Λεπτομέρειες αγώνα"><div class="hd"><span class="tag">${esc(lgName(g.lg))}</span><span>${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span></div>
    ${gameBody(g)}
    ${picks.length ? `<div class="picks">${picks.map((p) => pickBadge(g, p)).join("")}</div>` : ""}
    <div class="muted" style="font-size:11px">${picks.length ? "" : "Καμία ★ επιλογή."}${rest ? ` ${rest} ακόμα με θετικό EV σε αγορές χωρίς κερδοφόρο ιστορικό.` : ""}</div>
    ${tips.length ? `<div class="tipsline">${tips.slice(0, 3).map((t) => tipAny(t)).join("<br>")}${tips.length > 3 ? `<br><span class="muted">+${tips.length - 3} ακόμα tips</span>` : ""}</div>` : ""}<div class="more">Λεπτομέρειες ›</div></article>`;
}

function pickLabel(g, p) {
  if (p.k === "total") return (p.side === "over" ? "Over " : "Under ") + (g.mt || (g.o25 != null ? "2.5" : ""));
  if (p.k === "ml" || p.k === "spread") return (p.side === "home" ? g.hn : g.an) + (p.k === "spread" && isNum(g.ms) ? " " + sg(p.side === "home" ? g.ms : -g.ms, 1) : "");
  return { "1": `1 · ${g.hn}`, "Χ": "Χ · ισοπαλία", "2": `2 · ${g.an}` }[p.side] || p.side;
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
  renderNight(el);
}

// ----------------------------------------------------------------------------- αρχική: η αγωνιστική μέρα μιας λίγκας
// Μία «βραδιά» = από τις 10:00 έως τις 10:00 της επόμενης (ώρα Ελλάδας), ώστε τα ματς μετά τα μεσάνυχτα να μένουν μαζί.
const NIGHT_H = 10, addDays = (d, n) => new Date(Date.parse(d + "T12:00:00Z") + n * 864e5).toISOString().slice(0, 10);
const nightOf = (g) => (g.tm && +g.tm.slice(0, 2) < NIGHT_H ? addDays(g.d, -1) : g.d);
function nights(lg) {
  const at = (ms) => new Date(ms).toLocaleString("sv-SE", { timeZone: ATH }).slice(0, 16);      // «2026-12-26 05:13»
  const from = at(Date.now() - 3 * 36e5), today = at(Date.now()).slice(0, 10), N = {};
  for (const g of HOME.games) if (g.lg === lg) (N[nightOf(g)] ||= []).push(g);
  // από τη βραδιά που έχει ακόμη αγώνα σε εξέλιξη ή μπροστά της· έως δύο (η επόμενη μπορεί να μην έχει όλα τα ματς)
  return Object.keys(N).sort().filter((n) => N[n].some((g) => `${g.d} ${g.tm || "23:59"}` >= from)).slice(0, 2)
    .map((n) => ({ n, games: N[n], label: n < today ? "Ξημερώματα" : n === today ? (lg === "NBA" ? "Απόψε" : "Σήμερα") : n === addDays(today, 1) ? "Αύριο" : dayLabel(n) }));
}
function legLabel(l) {
  if (l.k === "total") return `${l.side === "over" ? "Over" : "Under"} ${l.line}`;
  const who = l.side === "home" ? l.hn : l.an;
  return l.k === "ml" ? `Νίκη ${who}` : `${who} ${sg(l.line, 1)}`;
}
const STAT_GR = { pts: "πόντους", reb: "ριμπάουντ", ast: "ασίστ" };
/** όλα τα tips ενός αγώνα: μοντέλο (μόνο αγορές με κερδοφόρο ιστορικό ★ ή σκέλος της τριάδας), παίκτες, tipsters */
function nightTips(g) {
  const out = [], li = (HOME.nba_treble?.legs || []).findIndex((l) => l.lg === g.lg && l.d === g.d && l.h === g.h && l.a === g.a), leg = HOME.nba_treble?.legs?.[li];
  const p = (g.picks || []).filter((x) => x.ev > 0 && proven(g.lg, x.k)).sort((a, b) => b.ev - a.ev)[0];
  if (leg) out.push(`<b>${esc(legLabel(leg))}</b> @${f2(leg.odds)} <span class="muted">· μοντέλο</span> <button class="lnk" data-leg="${li}">γιατί</button>`);
  else if (p) out.push(`<b>${esc(pickLabel(g, p))}</b> @${f2(p.odds)} <span class="muted">· μοντέλο, EV ${sg(100 * p.ev, 1)}%</span>`);
  for (const t of gameTips(g, HTIPS)) out.push(tipAny(t));
  for (const o of (g.lg === "NBA" && PROPS?.outliers) || []) {
    if (o.d !== g.d || !((o.team === g.h && o.opp === g.a) || (o.team === g.a && o.opp === g.h))) continue;
    const v = Object.keys(PROPS.mae || {}).filter((k) => isNum(o[k])).map((k) => o[k]);
    if (v.length) out.push(`<b>${esc(o.player)}</b> για ${f1(v.reduce((a, b) => a + b, 0) / v.length)} ${STAT_GR[o.stat] || esc(o.stat)} <span class="muted">(μ.ο. ${f1(o.avg)}) · μοντέλο παικτών</span>`);
  }
  return out;
}
function nightCard(g, i) {
  const T = nightTips(g), bb = gameBB(g);
  return `<article class="card game click" data-gi="${i}" tabindex="0" title="Λεπτομέρειες αγώνα"><div class="hd"><b class="num ko">${esc(g.tm || "–")}</b>${T.length ? `<span class="badge acc">${T.length} tip${T.length > 1 ? "s" : ""}</span>` : ""}</div>
    ${gameBody(g)}
    ${T.length ? `<ul class="gtips">${T.map((t) => `<li>${t}</li>`).join("")}</ul>` : ""}${bb?.sc.length ? `<div class="bbtag"><b>${bb.sc.length} bet builder</b>${bb.sc.some((s) => s.combo) ? ` <span class="badge acc">στο διπλό της ημέρας</span>` : ""}</div>` : ""}<div class="more">Λεπτομέρειες ›</div></article>`;
}
/** λίγκα χωρίς προβλέψεις ακόμη: σκέτο πρόγραμμα της επόμενης αγωνιστικής */
function fixtures(lg) {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: ATH }), F = (HOME.next?.[lg] || []).filter((g) => g.d >= today);
  if (!F.length) return `<div class="card empty">Δεν υπάρχει προγραμματισμένος αγώνας.</div>`;
  return `<div class="card"><p class="muted small">Επόμενη αγωνιστική. Οι προβλέψεις βγαίνουν πιο κοντά στους αγώνες.</p>${F.map((g) => `<div class="mrow fx"><span class="muted">${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span>
    <span><a href="${teamUrl(lg, g.h)}">${esc(g.hn)}</a> – <a href="${teamUrl(lg, g.a)}">${esc(g.an)}</a></span></div>`).join("")}</div>`;
}
/** λίγκα της αρχικής: από τη διεύθυνση (#E0), αλλιώς η τελευταία που είδε ο χρήστης, αλλιώς NBA */
function homeLeague() {
  const h = decodeURIComponent(location.hash.slice(1));
  if (LEAGUES[h]) { if (h !== HUI.home) HUI.night = null; LS.set("home_lg", h); return (HUI.home = h); }
  const s = HUI.home || LS.get("home_lg", "NBA");
  return (HUI.home = LEAGUES[s] ? s : "NBA");
}
function renderNight(el) {
  const lg = homeLeague(), N = nights(lg), cur = N.find((x) => x.n === HUI.night) || N[0];
  SHOWN = cur ? [...cur.games].sort((a, b) => (a.d + a.tm).localeCompare(b.d + b.tm)) : [];
  // αριθμός δίπλα στη λίγκα: αγώνες σήμερα (και όσοι παίζονται ακόμη από τα ξημερώματα)
  const today = new Date().toLocaleDateString("en-CA", { timeZone: ATH });
  const cnt = (c) => nights(c).filter((x) => x.n <= today).reduce((a, x) => a + x.games.length, 0);
  const chips = (sp) => Object.keys(LEAGUES).filter((c) => LEAGUES[c].s === sp).map((c) => { const k = cnt(c); return `<a class="chip${k ? "" : " off"}" href="#${c}"${c === lg ? ' aria-current="page"' : ""}>${esc(lgName(c))}${k ? `<span class="ct">${k}</span>` : ""}</a>`; }).join("");
  el.innerHTML = `<nav class="lgs" aria-label="Λίγκες"><div class="chips"><span class="ic">🏀</span>${chips("basket")}</div><div class="chips"><span class="ic">⚽</span>${chips("football")}</div></nav>
    <div class="sec"><h1>${esc(lgName(lg))}</h1><div class="chips">${N.map((x) => `<button class="chip" data-night="${x.n}" aria-pressed="${x === cur}">${esc(x.label)}<span class="ct">${x.games.length}</span></button>`).join("")}</div><span class="muted small">ώρες Ελλάδας</span></div>
    ${SHOWN.length ? `<div class="games">${SHOWN.map(nightCard).join("")}</div>` : fixtures(lg)}
    <div class="go">
      <a class="card cta" href="#analysis"><div><h2>Όλες οι λίγκες μαζί</h2><p>Οι αγώνες όλων των πρωταθλημάτων ανά μέρα, και το ρεκόρ των προγνωστικών.</p></div><span class="btn">Πλήρης ανάλυση →</span></a>
      <a class="card cta alt" href="dashboard.html"><div><h2>Dashboard</h2><p>Βαθμολογίες, ratings ομάδων, κορυφαίοι παίκτες, φόρμα, τάσεις. Στήσ' το όπως θέλεις.</p></div><span class="btn">Άνοιγμα →</span></a>
      <a class="card cta alt" href="p2k.html"><div><h2>poisson2k</h2><p>Ματς παιγμένα 1.000.000 φορές με ζάρια: κατανομές για το σκορ και κάθε παίκτη.</p></div><span class="btn">Άνοιγμα →</span></a>
    </div>`;
}

// πλήρης ανάλυση: όλοι οι αγώνες ανά μέρα/λίγκα και το ρεκόρ
function renderFull(el, days) {
  const dayGames = HOME.games.filter((g) => g.d === HUI.day);
  const lgs = [...new Set(dayGames.map((g) => g.lg))];
  if (HUI.lg !== "all" && !lgs.includes(HUI.lg)) HUI.lg = "all";
  const list = dayGames.filter((g) => HUI.lg === "all" || g.lg === HUI.lg);
  SHOWN = list;
  el.innerHTML = `<div class="sec"><a class="btn" href="#${HUI.home || ""}">← Αγώνες</a><h2>Πλήρης ανάλυση</h2><div class="chips">${days.map((d) => `<button class="chip" data-day="${d}" aria-pressed="${d === HUI.day}">${esc(dayLabel(d))}<span class="ct">${HOME.games.filter((g) => g.d === d).length}</span></button>`).join("")}</div></div>
    <div class="chips" style="margin-bottom:12px"><button class="chip" data-lg="all" aria-pressed="${HUI.lg === "all"}">Όλες</button>${lgs.map((l) => `<button class="chip" data-lg="${l}" aria-pressed="${HUI.lg === l}">${LEAGUES[l]?.ic || ""} ${esc(lgName(l))}<span class="ct">${dayGames.filter((g) => g.lg === l).length}</span></button>`).join("")}</div>
    ${list.length ? `<div class="games">${list.map((g, i) => gameCard(g, i)).join("")}</div>` : `<div class="card empty">Κανένας αγώνας.</div>`}
    <div class="sec"><h2>Ρεκόρ προγνωστικών</h2><span class="muted" style="font-size:13px">picks με θετικό EV, 1 μονάδα το καθένα, απόδοση κλεισίματος</span></div>
    <div class="recs">${["NBA", "E", "U", "GBL", "WBL2"].map((l) => recordCard(l, HOME.record[l])).join("")}${recordCard("E0", HOME.record.E0)?.replace("Premier League", "Ποδόσφαιρο")}${tipsterRecord()}</div>`;
}

window.addEventListener("hashchange", () => { if (!history.state?.mpop) { render(); window.scrollTo(0, 0); } });
document.addEventListener("click", (e) => {
  const d = e.target.closest("[data-day]"); if (d) { HUI.day = d.dataset.day; HUI.lg = "all"; render(); return; }
  const l = e.target.closest("[data-lg]"); if (l) { HUI.lg = l.dataset.lg; render(); return; }
  const n = e.target.closest("[data-night]"); if (n) { HUI.night = n.dataset.night; render(); return; }
  const lg = e.target.closest("[data-leg]");
  if (lg) {
    const l = HOME.nba_treble.legs[+lg.dataset.leg], key = [l.lg, l.d, l.h, l.a].join("|");
    POP.why(l, legLabel(l), () => { const g = HOME.games.find((x) => gkey(x) === key); if (g) POP.open(g, gameTips(g, HTIPS), NOTES[key], gameBB(g)); });
    return;
  }
  const c = e.target.closest("[data-gi]"); if (c) { openGame(+c.dataset.gi); return; }
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const c = e.target.closest?.("[data-gi]");
  if (c && e.target === c) { e.preventDefault(); openGame(+c.dataset.gi); }
});
/** σενάρια bet builder ενός αγώνα, με σήμανση όσων είναι στο διπλό της ημέρας */
function gameBB(g) {
  const k = gkey(g), b = BBS?.games?.[k];
  if (!b) return null;
  const cb = (BBS.combo?.legs || []).filter((x) => x[0] === k).map((x) => x[1]);
  return { ...b, sc: b.sc.map((s, i) => ({ ...s, combo: cb.includes(i) })), updated: BBS.updated, record: BBS.record };
}
const gkey = (g) => [g.lg, g.d, g.h, g.a].join("|");
function openGame(i) { const g = SHOWN[i]; if (g) POP.open(g, gameTips(g, HTIPS), NOTES[gkey(g)], gameBB(g)); }
$("#theme").addEventListener("click", themeToggle);
Promise.all([getJSON("data/home.json?v=__BUILD__").catch(() => null), loadTips(), getJSON("notes.json?v=__BUILD__").catch(() => null),
  getJSON("props.json?v=__BUILD__").catch(() => null), getJSON("builders.json?v=__BUILD__").catch(() => null)])
  .then(([h, t, n, p, b]) => { BBS = b; HOME = h; HTIPS = t || { items: [] }; NOTES = n?.notes || {}; PROPS = p; render(); });
