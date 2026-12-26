/* =============================================================================
   o-dimarxos · dashboard: widgets ανά λίγκα, που προσθέτεις / αφαιρείς / μετακινείς / ρυθμίζεις.
   Η διάταξη αποθηκεύεται στον browser (localStorage) και μπορεί να εξαχθεί / εισαχθεί ως αρχείο JSON.
   Δεδομένα: data/dash_<λίγκα>.json (scripts/build_dashboard.py) + tips.json.

   Νέο widget: μια εγγραφή στο W = { name, desc, sports, size, opts: [...], render(D, o) -> HTML }.
   ============================================================================= */
"use strict";
const KEY = "dash_layout_v1";
let ST = null, EDIT = false, DTIPS = null, ORC = null;
const uid = () => Math.random().toString(36).slice(2, 9);

// ----------------------------------------------------------------------------- βοηθητικά ανά λίγκα
const tn = (D, c) => D.teams[c]?.n || c;
const ta = (D, c) => D.teams[c]?.ab || String(c).slice(0, 3);
const teamOpts = (D) => (D.standings || []).map((s) => [s.t, tn(D, s.t)]).sort((a, b) => a[1].localeCompare(b[1], "el"));
const isB = (D) => D.sport === "basket";
const statTable = (head, rows) => `<div class="tbl"><table><thead><tr>${head.map(([l, n]) => `<th class="${n ? "n" : ""}">${l}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;

// στατιστικά ομάδων (για scatter / πίνακες / σύγκριση): [κλειδί, ετικέτα, μορφή, μικρότερο=καλύτερο]
const BTS = [["net", "Net rating", sg, 0], ["ortg", "Επίθεση (ORtg)", f1, 0], ["drtg", "Άμυνα (DRtg)", f1, 1], ["pace", "Ρυθμός", f1, 0],
  ["efg", "eFG%", (v) => pc(v, 1), 0], ["tov", "Λάθη %", (v) => pc(v, 1), 1], ["orb", "Επιθ. ριμπ. %", (v) => pc(v, 1), 0], ["ftr", "Βολές/σουτ", f2, 0],
  ["par3", "% τριπόντων στα σουτ", (v) => pc(v, 1), 0], ["p3", "3π%", (v) => pc(v, 1), 0], ["ast", "Ασίστ", f1, 0], ["stl", "Κλεψίματα", f1, 0],
  ["blk", "Κοψίματα", f1, 0], ["o_efg", "eFG% αντιπάλων", (v) => pc(v, 1), 1], ["o_tov", "Λάθη αντιπάλων %", (v) => pc(v, 1), 0]];
const FTS = [["gfpg", "Γκολ υπέρ/αγ.", f2, 0], ["gapg", "Γκολ κατά/αγ.", f2, 1], ["sh", "Σουτ", f1, 0], ["o_sh", "Σουτ αντιπάλων", f1, 1],
  ["sot", "Σουτ στην εστία", f1, 0], ["o_sot", "Στην εστία αντιπάλων", f1, 1], ["cor", "Κόρνερ", f1, 0], ["o_cor", "Κόρνερ αντιπάλων", f1, 1],
  ["yel", "Κίτρινες", f1, 1], ["fls", "Φάουλ", f1, 1], ["o25", "Over 2.5", (v) => pc(v), 0], ["btts", "Γκολ-γκολ", (v) => pc(v), 0], ["ppg", "Βαθμοί/αγ.", f2, 0]];
const tstats = (D) => (isB(D) ? BTS : FTS);
function teamRows(D) {   // ενιαίος πίνακας ομάδων (football: + γκολ/βαθμοί από τη βαθμολογία)
  if (isB(D)) return D.team_stats || [];
  const st = Object.fromEntries((D.standings || []).map((s) => [s.t, s]));
  return (D.team_stats || []).map((t) => { const s = st[t.t] || {}; return { ...t, gfpg: s.gf / s.gp, gapg: s.ga / s.gp, ppg: s.pts / s.gp }; });
}
const BPS = [["pts", "Πόντοι"], ["reb", "Ριμπάουντ"], ["ast", "Ασίστ"], ["pir", "PIR / Valuation"], ["tpm", "Τρίποντα"], ["stl", "Κλεψίματα"],
  ["blk", "Κοψίματα"], ["ts", "TS%"], ["p3", "3π%"], ["pts36", "Πόντοι ανά 36'"], ["pm", "+/−"], ["min", "Λεπτά"], ["tov", "Λάθη"]];
const pfmt = (k) => (k === "ts" || k === "p3" ? (v) => pc(v, 1) : k === "pm" ? sg : f1);

// ----------------------------------------------------------------------------- widgets
const NUM = (k, l, d, mn = 1, mx = 50) => ({ k, l, t: "num", d, mn, mx });
const SEL = (k, l, o, d) => ({ k, l, t: "sel", o, d });
const TEAM = (k, l) => ({ k, l, t: "team" });
const W = {
  facts: { name: "Με μια ματιά", desc: "Τα βασικά νούμερα της σεζόν", sports: ["basket", "football"], size: 2, opts: [],
    render(D) {
      const F = D.facts || {};
      if (!isB(D)) return `<div class="tiles">${tile(F.games, "αγώνες")}${tile(f2(F.goals), "γκολ/αγώνα")}${tile(pc(F.o25), "Over 2.5")}${tile(pc(F.btts), "γκολ-γκολ")}${tile(pc(F.home), "νίκες γηπεδούχων")}${tile(pc(F.draw), "ισοπαλίες")}${tile(pc(F.away), "νίκες φιλοξ.")}${tile(pc(F.nil), "0-0")}</div>`;
      const g = (x) => (x ? `${ta(D, x.h)} ${x.hs}-${x.as} ${ta(D, x.a)}` : "–");
      return `<div class="tiles">${tile(F.games, "αγώνες")}${tile(F.left, "απομένουν")}${tile(f1(F.avg_tot), "πόντοι/αγώνα")}${tile(pc(F.home_win), "νίκες γηπεδούχων")}${tile(pc(F.close), "κρίθηκαν στο ≤5")}</div>
        <div class="muted" style="font-size:12px;margin-top:8px">Μεγαλύτερη διαφορά: <b>${esc(g(F.blowout))}</b> · Περισσότεροι πόντοι: <b>${esc(g(F.highest))}</b></div>`;
    } },

  standings: { name: "Βαθμολογία", desc: "Νίκες, διαφορά, εντός/εκτός, φόρμα", sports: ["basket", "football"], size: 2,
    opts: [NUM("n", "Ομάδες", 20, 3, 40), SEL("sort", "Ταξινόμηση", [["rank", "Θέση"], ["diff", "Διαφορά"], ["form", "Φόρμα (5)"], ["off", "Επίθεση"], ["def", "Άμυνα"]], "rank")],
    render(D, o) {
      let s = [...(D.standings || [])];
      const f5 = (x) => (isB(D) ? x.l10.slice(-5).reduce((a, b) => a + b, 0) : x.form.reduce((a, r) => a + (r === "W" ? 3 : r === "D" ? 1 : 0), 0));
      if (o.sort === "diff") s.sort((a, b) => (isB(D) ? b.diff - a.diff : b.gd - a.gd));
      if (o.sort === "form") s.sort((a, b) => f5(b) - f5(a));
      if (o.sort === "off") s.sort((a, b) => (isB(D) ? b.pf - a.pf : b.gf / b.gp - a.gf / a.gp));
      if (o.sort === "def") s.sort((a, b) => (isB(D) ? a.pa - b.pa : a.ga / a.gp - b.ga / b.gp));
      s = s.slice(0, o.n);
      if (isB(D)) return statTable([["#"], ["Ομάδα"], ["Ν-Η", 1], ["%", 1], ["Υπέρ", 1], ["Κατά", 1], ["Διαφ.", 1], ["Εντός", 1], ["Εκτός", 1], ["Φόρμα"], ["Σερί", 1]],
        s.map((x, i) => `<tr><td class="muted">${i + 1}</td><td><a href="${teamUrl(D.code, x.t)}">${esc(tn(D, x.t))}</a></td><td class="n">${x.w}-${x.l}</td><td class="n">${f2(x.pct).slice(1)}</td><td class="n">${f1(x.pf)}</td><td class="n">${f1(x.pa)}</td>
          <td class="n ${x.diff > 0 ? "good" : "bad"}">${sg(x.diff)}</td><td class="n">${x.home}</td><td class="n">${x.away}</td><td>${dots(x.l10)}</td><td class="n">${x.streak}</td></tr>`));
      return statTable([["#"], ["Ομάδα"], ["Αγ", 1], ["Ν-Ι-Η", 1], ["Γκολ", 1], ["ΔΓ", 1], ["Β", 1], ["Φόρμα"], ["Χωρίς παθ.", 1]],
        s.map((x, i) => `<tr><td class="muted">${i + 1}</td><td><a href="${teamUrl(D.code, x.t)}">${esc(x.t)}</a></td><td class="n">${x.gp}</td><td class="n">${x.w}-${x.dr}-${x.l}</td><td class="n">${x.gf}:${x.ga}</td>
          <td class="n ${x.gd > 0 ? "good" : x.gd < 0 ? "bad" : ""}">${sg(x.gd, 0)}</td><td class="n"><b>${x.pts}</b></td><td>${dots(x.form)}</td><td class="n">${x.cs}</td></tr>`));
    } },

  ratings: { name: "Χάρτης ομάδων", desc: "Δύο στατιστικά σε scatter (π.χ. επίθεση vs άμυνα)", sports: ["basket", "football"], size: 2,
    opts: [{ k: "x", l: "Άξονας x", t: "stat", d: "ortg" }, { k: "y", l: "Άξονας y", t: "stat", d: "drtg" }, TEAM("hl", "Έμφαση σε ομάδα")],
    render(D, o) {
      const S = Object.fromEntries(tstats(D).map((s) => [s[0], s]));
      const x = S[o.x] ? o.x : tstats(D)[1][0], y = S[o.y] ? o.y : tstats(D)[2][0];
      const pts = teamRows(D).filter((t) => isNum(t[x]) && isNum(t[y])).map((t) => ({ id: t.t, n: tn(D, t.t), lab: ta(D, t.t), x: +t[x], y: +t[y], c: t.t === o.hl ? "var(--c2)" : "var(--c1)" }));
      return scatter(pts, { xl: S[x][1], yl: S[y][1], invY: !!S[y][3], hl: o.hl ? [o.hl] : null, fx: S[x][2], fy: S[y][2] });
    } },

  teamtable: { name: "Στατιστικά ομάδων", desc: "Four factors / σουτ, κόρνερ, κάρτες κ.ά.", sports: ["basket", "football"], size: 3,
    opts: [{ k: "sort", l: "Ταξινόμηση", t: "stat", d: "net" }],
    render(D, o) {
      const S = tstats(D), key = S.find((s) => s[0] === o.sort) || S[0];
      const rows = [...teamRows(D)].sort((a, b) => (key[3] ? a[key[0]] - b[key[0]] : b[key[0]] - a[key[0]]));
      const cols = isB(D) ? ["ortg", "drtg", "net", "pace", "efg", "tov", "orb", "ftr", "p3", "o_efg"] : ["gfpg", "gapg", "sh", "sot", "o_sot", "cor", "yel", "o25", "btts"];
      const C = cols.map((c) => S.find((s) => s[0] === c));
      return statTable([["Ομάδα"], ...C.map((c) => [c[0] === key[0] ? `<b>${c[1]}</b>` : c[1], 1])],
        rows.map((t) => `<tr><td>${esc(tn(D, t.t))}</td>${C.map((c) => `<td class="n">${c[2](t[c[0]])}</td>`).join("")}</tr>`));
    } },

  leaders: { name: "Κορυφαίοι παίκτες", desc: "Ανά στατιστικό, με ελάχιστο συμμετοχών", sports: ["basket"], size: 1,
    opts: [SEL("st", "Στατιστικό", BPS, "pts"), NUM("n", "Παίκτες", 10, 3, 40), NUM("gp", "Ελάχ. αγώνες", 5, 1, 82), NUM("mn", "Ελάχ. λεπτά", 15, 0, 40), TEAM("tm", "Μόνο ομάδα")],
    render(D, o) {
      const asc = o.st === "tov";
      const p = (D.players || []).filter((x) => x.gp >= o.gp && x.min >= o.mn && isNum(x[o.st]) && (!o.tm || x.t === o.tm))
        .sort((a, b) => (asc ? a[o.st] - b[o.st] : b[o.st] - a[o.st])).slice(0, o.n);
      return hbars(p.map((x) => ({ n: x.n, s: ta(D, x.t), v: x[o.st] })), { fmt: pfmt(o.st), max: o.st === "pm" ? null : undefined });
    } },

  tops: { name: "Κορυφαίες εμφανίσεις", desc: "Οι καλύτερες ατομικές βραδιές της σεζόν", sports: ["basket"], size: 1,
    opts: [SEL("st", "Στατιστικό", [["pts", "Πόντοι"], ["reb", "Ριμπάουντ"], ["ast", "Ασίστ"], ["pir", "PIR"], ["tpm", "Τρίποντα"]], "pts"), NUM("n", "Πόσες", 10, 3, 25)],
    render(D, o) {
      const t = (D.tops?.[o.st] || []).slice(0, o.n);
      return hbars(t.map((x) => ({ n: x.n, s: `${ta(D, x.t)} · ${shortDate(x.d)}`, v: x.v })), { fmt: (v) => String(v), color: "var(--c3)" });
    } },

  upcoming: { name: "Επόμενοι αγώνες", desc: "Πρόβλεψη μοντέλου, αγορά και επιλογές με αξία", sports: ["basket", "football"], size: 2,
    opts: [NUM("n", "Αγώνες", 10, 1, 60), SEL("only", "Δείξε", [["all", "Όλους"], ["value", "Μόνο με επιλογή αξίας"]], "all")],
    render(D, o) {
      let g = D.upcoming || [];
      if (o.only === "value") g = g.filter((x) => (x.picks || []).some((p) => p.ev > 0));
      g = g.slice(0, o.n);
      if (!g.length) return `<div class="empty">Κανένας αγώνας.</div>`;
      const pk = (x) => (x.picks || []).filter((p) => p.ev > 0).map((p) => `<span class="badge acc">${p.k === "total" ? (p.side === "over" ? "O" : "U") : p.k === "1x2" ? p.side : p.side === "home" ? "1" : "2"}${p.k === "spread" ? " χ/κ" : ""} @${f2(p.odds)}</span>`).join(" ");
      if (isB(D)) return statTable([["Ημ."], ["Αγώνας"], ["Γηπ.", 1], ["Αγορά", 1], ["Σκορ", 1], ["Αξία"]],
        g.map((x) => { const hs = (x.tot - x.line) / 2, as = (x.tot + x.line) / 2;
          return `<tr><td class="muted">${esc(shortDate(x.d))}</td><td>${esc(ta(D, x.h))} – ${esc(ta(D, x.a))}</td><td class="n"><b>${pc(x.p)}</b></td><td class="n muted">${isNum(x.mp) ? pc(x.mp) : "–"}</td>
            <td class="n">${isNum(hs) ? Math.round(hs) + "-" + Math.round(as) : "–"}</td><td>${pk(x)}</td></tr>`; }));
      return statTable([["Ημ."], ["Αγώνας"], ["1", 1], ["Χ", 1], ["2", 1], ["xG", 1], ["O2.5", 1], ["Αξία"]],
        g.map((x) => `<tr><td class="muted">${esc(shortDate(x.d))}</td><td>${esc(x.h)} – ${esc(x.a)}</td><td class="n">${pc(x.pH)}</td><td class="n">${pc(x.pD)}</td><td class="n">${pc(x.pA)}</td>
          <td class="n">${f1(x.eh)}-${f1(x.ea)}</td><td class="n">${pc(x.o25)}</td><td>${pk(x)}</td></tr>`));
    } },

  results: { name: "Αποτελέσματα", desc: "Οι πιο πρόσφατοι αγώνες", sports: ["basket", "football"], size: 1,
    opts: [NUM("n", "Αγώνες", 12, 1, 60), TEAM("tm", "Μόνο ομάδα")],
    render(D, o) {
      const r = (D.results || []).filter((x) => !o.tm || x.h === o.tm || x.a === o.tm).slice(0, o.n);
      return statTable([["Ημ."], ["Γηπεδούχος"], ["Σκορ", 1], ["Φιλοξενούμενος"]],
        r.map((x) => `<tr><td class="muted">${esc(shortDate(x.d))}</td><td class="${x.hs > x.as ? "" : "muted"}">${esc(tn(D, x.h))}</td><td class="n"><b>${x.hs}-${x.as}</b></td><td class="${x.as > x.hs ? "" : "muted"}">${esc(tn(D, x.a))}</td></tr>`));
    } },

  form: { name: "Φόρμα", desc: "Ποιος είναι «ζεστός» και ποιος «κρύος»", sports: ["basket", "football"], size: 1,
    opts: [SEL("dir", "Δείξε", [["hot", "Καλύτερη φόρμα"], ["cold", "Χειρότερη φόρμα"]], "hot"), NUM("n", "Ομάδες", 8, 3, 30)],
    render(D, o) {
      const s = (D.standings || []).map((x) => (isB(D) ? { t: x.t, v: x.l10.reduce((a, b) => a + b, 0) / Math.max(1, x.l10.length), seq: x.l10, st: x.streak }
        : { t: x.t, v: x.form.reduce((a, r) => a + (r === "W" ? 3 : r === "D" ? 1 : 0), 0) / Math.max(1, 3 * x.form.length), seq: x.form, st: "" }));
      s.sort((a, b) => (o.dir === "cold" ? a.v - b.v : b.v - a.v));
      return `<div class="hb">${s.slice(0, o.n).map((x) => `<div class="nm">${esc(tn(D, x.t))}</div><div>${dots(x.seq)}</div><div class="vv">${isB(D) ? esc(x.st) : pc(x.v)}</div>`).join("")}</div>`;
    } },

  trends: { name: "Τάσεις ανά εβδομάδα", desc: "Σύνολο πόντων/γκολ, έδρα, ισορροπία", sports: ["basket", "football"], size: 2,
    opts: [SEL("m", "Μέγεθος", [["tot", "Μέσο σύνολο"], ["hw", "% νικών γηπεδούχου"], ["close", "% «κλειστών» αγώνων / ισοπαλιών"]], "tot")],
    render(D, o) {
      const t = (D.trends || []).filter((x) => x.n >= 2);
      const fm = o.m === "tot" ? (isB(D) ? f1 : f2) : (v) => pc(v);
      return lineChart([{ c: "var(--c1)", pts: t.map((x, i) => [i, x[o.m]]) }], { fmt: fm, labels: t.map((x) => shortDate(x.wk)) }) +
        `<div class="muted" style="font-size:11px">${o.m === "close" ? (isB(D) ? "κλειστός = διαφορά ≤ 5 πόντων" : "ισοπαλίες") : ""}</div>`;
    } },

  record: { name: "Ρεκόρ μοντέλου", desc: "Πόσο έχουν βγει τα προγνωστικά", sports: ["basket", "football"], size: 1,
    opts: [SEL("m", "Καμπύλη κέρδους", [["total", "Over/Under"], ["ml", "Νικητής"], ["spread", "Χάντικαπ"], ["1x2", "1Χ2 (ποδόσφαιρο)"], ["ou", "O/U 2.5 (ποδόσφαιρο)"]], "total")],
    render(D, o) {
      const R = D.record || {}, w = R.winner;
      const rows = Object.entries(R).filter(([k, v]) => k !== "winner" && v && v.n);
      const cur = R[o.m] || rows[0]?.[1];
      return `${w && w.n ? `<div class="tiles">${tile(pc(w.acc, 1), `σωστός νικητής (${w.n})`)}${tile(isNum(w.acc30) ? pc(w.acc30, 1) : "–", "30 μέρες")}${tile(f1(w.mae_total), "λάθος συνόλου")}</div>` : ""}
        ${rows.map(([, v]) => `<div class="rec"><div class="row"><span>${esc(v.name)} <span class="muted">· ${v.n}</span></span><span class="muted">${v.all_leagues ? "όλες οι λίγκες" : ""}</span><b class="${v.roi > 0 ? "good" : "bad"}">${sg(100 * v.roi, 1)}%</b></div></div>`).join("")}
        ${cur && cur.curve ? lineChart([{ c: "var(--c3)", pts: cur.curve.map((p, i) => [i, p[1]]) }], { h: 140, zero: true, fmt: (v) => v.toFixed(0) }) : rows.length ? "" : `<div class="muted" style="font-size:12px">Χωρίς αποδόσεις για picks σε αυτή τη λίγκα.</div>`}`;
    } },

  tips: { name: "Tips tipsters", desc: "OLBG (ψήφοι κοινότητας) και Betarades", sports: ["basket", "football"], size: 1,
    opts: [NUM("n", "Πόσα", 10, 1, 40)],
    render(D, o) {
      const t = (DTIPS?.items || []).filter((x) => tipLeague(x) === D.code).sort((a, b) => (b.kickoff || "").localeCompare(a.kickoff || "")).slice(0, o.n);
      if (!t.length) return `<div class="empty">Κανένα tip για αυτή τη λίγκα (ακόμα).</div>`;
      return `<div style="display:flex;flex-direction:column;gap:8px;font-size:13px">${t.map((x) => `<div><div class="muted" style="font-size:11px">${esc(dayLabel((x.kickoff || "").slice(0, 10)))} · ${esc(x.event)}</div>${tipText(x)}</div>`).join("")}</div>`;
    } },

  oracle: { name: "Oracle: μοντέλα vs αγορά", desc: "Οι ειδικοί, ο συνδυασμός τους και η αγορά, με χρονοσειρές", sports: ["basket", "football"], size: 2,
    opts: [SEL("v", "Προβολή", [["sum", "Σύγκριση μοντέλων"], ["ts", "Χρονοσειρά ανά μήνα"], ["bets", "Κέρδος απέναντι στην αγορά"], ["w", "Βάρη ειδικών"]], "sum"),
      SEL("met", "Μέτρο (χρονοσειρά)", [["ll", "Log-loss (↓ καλύτερο)"], ["acc", "Σωστός νικητής"], ["mae", "Λάθος διαφοράς"]], "ll"),
      SEL("mk", "Αγορά (κέρδος)", [["ml", "Νικητής / 1Χ2"], ["spread", "Χάντικαπ"], ["total", "Σύνολο"]], "ml")],
    render(D, o) {
      const L = ORC?.leagues?.[D.code];
      if (!L) return `<div class="empty">${ORC ? "Το Oracle δεν έχει δεδομένα για αυτή τη λίγκα." : "Φόρτωση…"}</div>`;
      const NM = { base: "Μέσος όρος λίγκας", elo: "Elo", ratings: "Ratings επίθ./άμυνας", form: "Φόρμα", market: "Αγορά", model: "Oracle χωρίς αγορά", oracle: "Oracle" };
      const COL = { market: "var(--muted)", model: "var(--c2)", oracle: "var(--c1)", elo: "var(--c3)", ratings: "var(--c4)" };
      if (o.v === "ts") {
        const ms = L.monthly.filter((x) => x.n >= 5), mods = ["oracle", "model", "market"];
        const fm = o.met === "acc" ? (v) => pc(v, 0) : o.met === "mae" ? f1 : f2;
        return lineChart(mods.map((m) => ({ c: COL[m], pts: ms.map((x, i) => [i, x[m]?.[o.met]]).filter((p) => isNum(p[1])) })).filter((s) => s.pts.length), { fmt: fm, labels: ms.map((x) => x.m.slice(2).replace("-", "/")) })
          + `<div class="st-legend" style="display:flex;gap:12px;font-size:11px;color:var(--muted)">${mods.map((m) => `<span><b style="color:${COL[m]}">━</b> ${NM[m]}</span>`).join("")}</div>`;
      }
      if (o.v === "bets") {
        const b = L.bets?.[o.mk];
        if (!b) return `<div class="empty">Χωρίς αποδόσεις για αυτή την αγορά.</div>`;
        return `<div class="tiles">${tile(b.n, "picks (EV > " + pc(ORC.ev_min) + ")")}${tile(`<span class="${b.roi > 0 ? "good" : "bad"}">${sg(100 * b.roi, 1)}%</span>`, "ROI")}${tile(sg(b.units, 0), "μονάδες")}${tile(f2(b.avg_odds), "μέση απόδοση")}</div>`
          + lineChart([{ c: b.units >= 0 ? "var(--good)" : "var(--bad)", pts: b.curve.map((p, i) => [i, p[1]]) }], { h: 160, zero: true, fmt: (v) => v.toFixed(0), labels: b.curve.map((p) => p[0].slice(2, 7).replace("-", "/")) })
          + `<div class="muted" style="font-size:11px">Picks του Oracle χωρίς την αγορά, με αποδόσεις κλεισίματος, 1 μονάδα το καθένα. Ανά σεζόν: ${Object.entries(b.by_season).map(([s, v]) => `${s}: ${sg(100 * v, 1)}%`).join(" · ")}</div>`;
      }
      if (o.v === "w") {
        return ["win", "margin", "total"].map((t) => L.weights?.[t] ? `<div style="margin-bottom:10px"><div class="muted" style="font-size:11px;margin-bottom:4px">${{ win: "Νικητής", margin: "Διαφορά", total: "Σύνολο" }[t]}</div>${hbars(Object.entries(L.weights[t]).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ n: NM[k] || k, v, c: COL[k] })), { fmt: (v) => pc(v, 0), max: 1 })}</div>` : "").join("")
          + `<div class="muted" style="font-size:11px">Πόσο εμπιστεύεται σήμερα το Oracle κάθε ειδικό (Hedge με εξάτμιση).</div>`;
      }
      const S = L.vs_market || L.all, ord = Object.entries(S).filter(([, v]) => v && isNum(v.logloss)).sort((a, b) => a[1].logloss - b[1].logloss);
      return `<div class="muted" style="font-size:11px;margin-bottom:6px">${L.vs_market ? `Στους ${S.market?.n} αγώνες με αποδόσεις` : `Σε ${L.games} αγώνες (χωρίς αποδόσεις)`} · log-loss, μικρότερο = καλύτερο</div>`
        + hbars(ord.map(([k, v]) => ({ n: NM[k] || k, s: `σωστός ${pc(v.acc, 0)}`, v: v.logloss, c: COL[k] })), { fmt: (v) => (+v).toFixed(3), base: ord[0][1].logloss * 0.97 })
        + `<div class="muted" style="font-size:11px;margin-top:6px">Οι μπάρες ξεκινούν από κοντά στο καλύτερο, για να φαίνονται οι διαφορές.</div>`;
    } },

  team: { name: "Κάρτα ομάδας", desc: "Όλα για μία ομάδα", sports: ["basket", "football"], size: 2, opts: [TEAM("tm", "Ομάδα")],
    render(D, o) {
      const tm = o.tm || D.standings?.[0]?.t; if (!tm) return `<div class="empty">Διάλεξε ομάδα.</div>`;
      const pos = (D.standings || []).findIndex((s) => s.t === tm), s = D.standings[pos] || {};
      const T = teamRows(D).find((t) => t.t === tm) || {};
      const rank = (k, asc) => { const v = teamRows(D).map((t) => t[k]).filter(isNum).sort((a, b) => (asc ? a - b : b - a)); return isNum(T[k]) ? v.indexOf(T[k]) + 1 : "–"; };
      const last = (D.results || []).filter((x) => x.h === tm || x.a === tm).slice(0, 6);
      const head = isB(D) ? `${tile(`${s.w}-${s.l}`, `${pos + 1}η θέση`)}${tile(sg(T.net), `net rating · #${rank("net")}`)}${tile(f1(T.ortg), `επίθεση · #${rank("ortg")}`)}${tile(f1(T.drtg), `άμυνα · #${rank("drtg", 1)}`)}${tile(f1(T.pace), `ρυθμός · #${rank("pace")}`)}${tile(esc(s.streak || "–"), "σερί")}`
        : `${tile(s.pts, `${pos + 1}η θέση · βαθμοί`)}${tile(`${s.w}-${s.dr}-${s.l}`, "Ν-Ι-Η")}${tile(`${s.gf}:${s.ga}`, "γκολ")}${tile(pc(T.o25), "Over 2.5")}${tile(pc(T.btts), "γκολ-γκολ")}${tile(f1(T.sot), "σουτ στην εστία")}`;
      const pl = isB(D) ? (D.players || []).filter((p) => p.t === tm && p.gp >= 3).sort((a, b) => b.pts - a.pts).slice(0, 6) : [];
      return `<div class="tiles">${head}</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-top:10px">
          ${pl.length ? `<div>${hbars(pl.map((p) => ({ n: p.n, s: `${f1(p.reb)}ρ ${f1(p.ast)}α`, v: p.pts })))}</div>` : ""}
          <div>${statTable([["Ημ."], ["Αντίπαλος"], ["Σκορ", 1]], last.map((x) => { const h = x.h === tm, my = h ? x.hs : x.as, op = h ? x.as : x.hs;
            return `<tr><td class="muted">${esc(shortDate(x.d))}</td><td>${h ? "vs" : "@"} ${esc(tn(D, h ? x.a : x.h))}</td><td class="n ${my > op ? "good" : my < op ? "bad" : ""}"><b>${my}-${op}</b></td></tr>`; }))}</div></div>`;
    } },

  compare: { name: "Σύγκριση ομάδων", desc: "Δύο ομάδες δίπλα-δίπλα", sports: ["basket", "football"], size: 2, opts: [TEAM("a", "Ομάδα Α"), TEAM("b", "Ομάδα Β")],
    render(D, o) {
      const R = teamRows(D), a = o.a || D.standings?.[0]?.t, b = o.b || D.standings?.[1]?.t;
      const A = R.find((t) => t.t === a), B = R.find((t) => t.t === b);
      if (!A || !B) return `<div class="empty">Διάλεξε δύο ομάδες.</div>`;
      const rows = tstats(D).filter((s) => isNum(A[s[0]]) && isNum(B[s[0]])).map(([k, l, fm, low]) => {
        const all = R.map((t) => t[k]).filter(isNum), lo = Math.min(...all), hi = Math.max(...all), sc = (v) => 8 + (92 * (v - lo)) / (hi - lo || 1);
        const wa = low ? A[k] < B[k] : A[k] > B[k], wb = low ? B[k] < A[k] : B[k] > A[k];
        return `<b class="${wa ? "good" : ""}" style="text-align:right">${fm(A[k])}</b><div class="bl"><i style="width:${sc(A[k])}%"></i></div><div class="l">${l}</div><div class="br"><i style="width:${sc(B[k])}%"></i></div><b class="${wb ? "good" : ""}">${fm(B[k])}</b>`; });
      return `<div class="cmp"><b style="text-align:right;color:var(--c1)">${esc(ta(D, a))}</b><span></span><span class="l">${esc(tn(D, a))} – ${esc(tn(D, b))}</span><span></span><b style="color:var(--c2)">${esc(ta(D, b))}</b>${rows.join("")}</div>`;
    } },
};

// ----------------------------------------------------------------------------- διάταξη
function defaults() {
  const w = (t, lg, o = {}, s) => ({ id: uid(), t, lg, o: { ...optDefaults(t), ...o }, s: s || W[t].size });
  return { leagues: ["NBA", "E", "GBL", "E0"], widgets: [
    w("facts", "NBA"), w("upcoming", "NBA"), w("ratings", "NBA", { x: "ortg", y: "drtg" }), w("standings", "NBA", { n: 15 }),
    w("leaders", "NBA", { st: "pts" }), w("form", "NBA"), w("tops", "NBA"), w("trends", "NBA", {}, 2), w("oracle", "NBA", { v: "sum" }), w("oracle", "NBA", { v: "ts" }), w("oracle", "E", { v: "bets" }),
    w("standings", "E", { n: 20 }), w("ratings", "E", { x: "pace", y: "net" }), w("leaders", "E", { st: "pir", gp: 4 }),
    w("standings", "GBL"), w("leaders", "GBL", { st: "pts", gp: 3 }), w("compare", "GBL"),
    w("standings", "E0"), w("ratings", "E0", { x: "gfpg", y: "gapg" }), w("upcoming", "E0", { n: 10 }), w("teamtable", "E0", { sort: "o25" }, 3) ] };
}
function optDefaults(t) { return Object.fromEntries(W[t].opts.map((o) => [o.k, o.d ?? ""])); }
function save() { LS.set(KEY, ST); }
function load() {
  const s = LS.get(KEY, null);
  if (!s || !Array.isArray(s.widgets)) return defaults();
  s.widgets = s.widgets.filter((w) => W[w.t]).map((w) => ({ ...w, o: { ...optDefaults(w.t), ...(w.o || {}) } }));
  return s;
}

// ----------------------------------------------------------------------------- σχεδίαση
function optControl(D, w, o) {
  const v = w.o[o.k];
  if (o.t === "num") return `<input type="number" min="${o.mn}" max="${o.mx}" value="${esc(v)}" data-opt="${o.k}">`;
  let list = o.t === "sel" ? o.o : o.t === "stat" ? tstats(D).map((s) => [s[0], s[1]]) : [["", "—"], ...teamOpts(D)];
  return `<select data-opt="${o.k}">${list.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
}
async function fill(card, w) {
  const D = await loadLeague(w.lg), bd = $(".bd", card), set = $(".set", card);
  if (!D) { bd.innerHTML = `<div class="empty">Δεν υπάρχουν δεδομένα για ${esc(lgName(w.lg))}.</div>`; return; }
  if (!W[w.t].sports.includes(D.sport)) { bd.innerHTML = `<div class="empty">Το widget δεν ισχύει για αυτή τη λίγκα.</div>`; return; }
  try { bd.innerHTML = W[w.t].render(D, w.o); } catch (e) { console.error(e); bd.innerHTML = `<div class="empty">Σφάλμα στο widget.</div>`; }
  if (set) set.innerHTML = W[w.t].opts.map((o) => `<label>${esc(o.l)}${optControl(D, w, o)}</label>`).join("") +
    `<label>Λίγκα<select data-lgsel>${Object.keys(LEAGUES).filter((l) => W[w.t].sports.includes(LEAGUES[l].s)).map((l) => `<option value="${l}" ${l === w.lg ? "selected" : ""}>${esc(lgName(l))}</option>`).join("")}</select></label>
     <label>Θέση<span style="display:flex;gap:4px"><button class="btn sm" data-mv="-1">↑ πριν</button><button class="btn sm" data-mv="1">↓ μετά</button></span></label>`;
  $(".sub", card).textContent = D.updated ? `${D.season}-${String((D.season + 1) % 100).padStart(2, "0")} · ενημ. ${D.updated.slice(5, 10).split("-").reverse().join("/")}` : "";
}
function widgetHTML(w) {
  return `<section class="card w s${w.s}" data-id="${w.id}">
    <div class="wh"><span class="icon grip" title="Σύρε για μετακίνηση" draggable="true">⠿</span><span class="tag">${esc(LEAGUES[w.lg]?.ic || "")} ${esc(lgName(w.lg))}</span><h3>${esc(W[w.t].name)}</h3>
      <span class="tools"><button class="icon" data-act="set" title="Ρυθμίσεις">⚙</button><button class="icon" data-act="size" title="Μέγεθος">⤢</button><button class="icon" data-act="del" title="Αφαίρεση">✕</button></span></div>
    <div class="sub"></div>
    <div class="set" hidden></div>
    <div class="bd"><div class="empty">Φόρτωση…</div></div></section>`;
}
function render() {
  const el = $("#view"), on = new Set(ST.leagues), vis = ST.widgets.filter((w) => on.has(w.lg));
  el.innerHTML = `<div class="sec" style="margin-top:4px"><h2>Dashboard</h2><span class="muted" style="font-size:13px">${vis.length} widgets · ${ST.leagues.length} λίγκες</span></div>
    <div class="bar"><div class="chips">${Object.entries(LEAGUES).map(([c, L]) => `<button class="chip" data-tog="${c}" aria-pressed="${on.has(c)}">${L.ic} ${esc(L.n)}</button>`).join("")}</div></div>
    <div class="bar"><button class="btn primary" data-act="add">+ Widget</button><button class="btn" data-act="edit" aria-pressed="${EDIT}">${EDIT ? "✓ Τέλος επεξεργασίας" : "✎ Επεξεργασία"}</button>
      <span class="sp"></span><button class="btn ghost sm" data-act="export">Εξαγωγή διάταξης</button><label class="btn ghost sm">Εισαγωγή<input type="file" accept=".json" id="imp" hidden></label><button class="btn ghost sm" data-act="reset">Επαναφορά</button></div>
    ${vis.length ? `<div class="grid ${EDIT ? "edit" : ""}" id="grid">${vis.map(widgetHTML).join("")}</div>`
      : `<div class="card empty">Δεν υπάρχουν widgets για τις λίγκες που διάλεξες. Πάτα <b>+ Widget</b>.</div>`}`;
  for (const w of vis) fill($(`[data-id="${w.id}"]`, el), w);
  if (EDIT) $$(".set", el).forEach((s) => (s.hidden = false));
}
const byId = (id) => ST.widgets.find((w) => w.id === id);
function rerender(w) { const c = $(`[data-id="${w.id}"]`); if (!c) return render(); c.className = `card w s${w.s}`; fill(c, w); }

// ----------------------------------------------------------------------------- προσθήκη widget
function openAdd() {
  const dlg = $("#dlg"), lgs = ST.leagues.length ? ST.leagues : Object.keys(LEAGUES);
  let lg = lgs[0];
  const draw = () => {
    const sp = LEAGUES[lg].s;
    dlg.innerHTML = `<div class="dh"><b style="flex:1">Νέο widget</b><button class="icon" data-x>✕</button></div><div class="db">
      <div class="chips" style="margin-bottom:12px">${Object.keys(LEAGUES).map((c) => `<button class="chip" data-alg="${c}" aria-pressed="${c === lg}">${LEAGUES[c].ic} ${esc(lgName(c))}</button>`).join("")}</div>
      <div class="cat">${Object.entries(W).filter(([, d]) => d.sports.includes(sp)).map(([k, d]) => `<button data-add="${k}"><b>${esc(d.name)}</b><span>${esc(d.desc)}</span></button>`).join("")}</div></div>`;
  };
  draw();
  dlg.onclick = (e) => {
    if (e.target === dlg || e.target.closest("[data-x]")) return dlg.close();
    const a = e.target.closest("[data-alg]"); if (a) { lg = a.dataset.alg; draw(); return; }
    const b = e.target.closest("[data-add]");
    if (b) { const t = b.dataset.add; ST.widgets.unshift({ id: uid(), t, lg, o: optDefaults(t), s: W[t].size });
      if (!ST.leagues.includes(lg)) ST.leagues.push(lg); save(); dlg.close(); render(); window.scrollTo({ top: 0, behavior: "smooth" }); }
  };
  dlg.showModal();
}

// ----------------------------------------------------------------------------- συμβάντα
document.addEventListener("click", (e) => {
  const tg = e.target.closest("[data-tog]");
  if (tg) { const c = tg.dataset.tog; ST.leagues = ST.leagues.includes(c) ? ST.leagues.filter((x) => x !== c) : [...ST.leagues, c]; save(); render(); return; }
  const mv = e.target.closest("[data-mv]");
  if (mv) { const id = mv.closest(".w").dataset.id, i = ST.widgets.findIndex((w) => w.id === id), j = i + +mv.dataset.mv;
    if (j >= 0 && j < ST.widgets.length) { [ST.widgets[i], ST.widgets[j]] = [ST.widgets[j], ST.widgets[i]]; save(); render(); } return; }
  const act = e.target.closest("[data-act]"); if (!act) return;
  const a = act.dataset.act, card = act.closest(".w"), w = card && byId(card.dataset.id);
  if (a === "add") openAdd();
  if (a === "edit") { EDIT = !EDIT; render(); }
  if (a === "reset" && confirm("Επαναφορά της αρχικής διάταξης; Οι αλλαγές σου θα χαθούν.")) { ST = defaults(); save(); render(); }
  if (a === "export") { const b = new Blob([JSON.stringify(ST, null, 1)], { type: "application/json" }), u = URL.createObjectURL(b);
    const l = Object.assign(document.createElement("a"), { href: u, download: "o-dimarxos-dashboard.json" }); l.click(); URL.revokeObjectURL(u); }
  if (a === "set" && card) { const s = $(".set", card); s.hidden = !s.hidden; }
  if (a === "size" && w) { w.s = (w.s % 4) + 1; save(); rerender(w); }
  if (a === "del" && w) { ST.widgets = ST.widgets.filter((x) => x !== w); save(); card.remove(); }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "imp") { const f = e.target.files[0]; if (!f) return;
    f.text().then((t) => { try { const s = JSON.parse(t); if (!Array.isArray(s.widgets)) throw 0; LS.set(KEY, s); ST = load(); render(); } catch (x) { alert("Μη έγκυρο αρχείο διάταξης."); } }); return; }
  const card = e.target.closest(".w"); if (!card) return;
  const w = byId(card.dataset.id); if (!w) return;
  if (e.target.matches("[data-lgsel]")) { w.lg = e.target.value; if (!ST.leagues.includes(w.lg)) ST.leagues.push(w.lg);
    const tmKeys = W[w.t].opts.filter((o) => o.t === "team" || o.t === "stat").map((o) => o.k); tmKeys.forEach((k) => (w.o[k] = optDefaults(w.t)[k]));
    save(); card.outerHTML = widgetHTML(w); const c = $(`[data-id="${w.id}"]`); $(".set", c).hidden = false; $(".tag", c).textContent = `${LEAGUES[w.lg].ic} ${lgName(w.lg)}`; fill(c, w); return; }
  const k = e.target.dataset.opt; if (!k) return;
  const o = W[w.t].opts.find((x) => x.k === k);
  w.o[k] = o.t === "num" ? Math.max(o.mn, Math.min(o.mx, +e.target.value || o.d)) : e.target.value;
  save(); fill(card, w);
});
// μετακίνηση με σύρσιμο (από τη λαβή ⠿)
let DRAG = null;
document.addEventListener("dragstart", (e) => { const c = e.target.closest?.(".w"); if (!c) return; DRAG = c.dataset.id; c.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", DRAG); });
document.addEventListener("dragend", () => { $$(".w").forEach((c) => c.classList.remove("dragging", "over")); DRAG = null; });
document.addEventListener("dragover", (e) => { const c = e.target.closest?.(".w"); if (!DRAG || !c) return; e.preventDefault(); $$(".w.over").forEach((x) => x !== c && x.classList.remove("over")); c.classList.add("over"); });
document.addEventListener("drop", (e) => {
  const c = e.target.closest?.(".w"); if (!DRAG || !c || c.dataset.id === DRAG) return; e.preventDefault();
  const from = ST.widgets.findIndex((w) => w.id === DRAG), [m] = ST.widgets.splice(from, 1), to = ST.widgets.findIndex((w) => w.id === c.dataset.id);
  ST.widgets.splice(to + (from <= to ? 1 : 0), 0, m); save(); render();
});
$("#theme").addEventListener("click", themeToggle);

ST = load();
Promise.all([loadTips().then((t) => { DTIPS = t; }), getJSON("data/oracle.json?v=__BUILD__").then((o) => { ORC = o; }).catch(() => {})]).finally(render);
