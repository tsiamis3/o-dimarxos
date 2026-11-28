/* =============================================================================
   o-dimarxos · Ποδόσφαιρο: πρόβλεψη σκορ (#/football)

   Τρία μοντέλα (Poisson + Monte Carlo, γραμμική παλινδρόμηση, νευρωνικό δίκτυο) δίνουν το καθένα ένα πλέγμα
   πιθανοτήτων 7×7 για το σκορ· από εκεί 1Χ2, over/under, γκολ-γκολ. Σύγκριση με τις αποδόσεις της αγοράς.
   Δεδομένα: football.json (scripts/football/score_models.py).
   ============================================================================= */
"use strict";
let FBD = null;
const FBUI = { lg: "all", open: null, model: "nn", rlg: "E0", all: false };
const FBM = { poisson: { n: "Poisson + MC", s: "Poisson", c: "fb-c1" }, linear: { n: "Γραμμική", s: "Γραμμ.", c: "fb-c2" }, nn: { n: "Νευρωνικό", s: "Νευρ.", c: "fb-c3" }, mkt_grid: { n: "Πλέγμα αγοράς", s: "Πλέγμα", c: "fb-c4" }, market: { n: "Αγορά", s: "Αγορά", c: "fb-cm" } };
const FBK = ["poisson", "linear", "nn"];
const FBSHORT = { E0: "EPL", SP1: "LaLiga", I1: "Serie A", D1: "BL", F1: "L1", G1: "SL" };
const p1 = (v) => (isNum(v) ? (100 * v).toFixed(1) + "%" : "–");
const f2 = (v) => (isNum(v) ? (+v).toFixed(2) : "–");
const f4 = (v) => (isNum(v) ? (+v).toFixed(4) : "–");
const sg4 = (v) => (isNum(v) ? (v > 0 ? "+" : "") + v.toFixed(4) : "–");
const gl = (i) => (i === 6 ? "6+" : String(i));
const legend = (keys) => `<div class="st-legend">${keys.map((k) => `<span><i class="fb-lg ${FBM[k].c}"></i>${esc(FBM[k].n)}</span>`).join("")}</div>`;
NAV.football = "#/football";

Views.football = () => {
  if (!FBD) { fetch("football.json?v=__BUILD__").then((r) => (r.ok ? r.json() : null)).then((x) => { FBD = x || { error: true }; if (route().view === "football") render(); }).catch(() => { FBD = { error: true }; render(); });
    return `<div class="empty">Φόρτωση…</div>`; }
  if (FBD.error) return `<div class="empty">Τα αποτελέσματα δεν βρέθηκαν.</div>`;
  const J = FBD, A = J.eval.all, best = FBK.reduce((a, k) => (A[k].ll < A[a].ll ? k : a), FBK[0]);
  const seasons = J.tests.map((s) => `${s}-${String((s + 1) % 100).padStart(2, "0")}`);
  return `<section class="card"><h2>Ποδόσφαιρο: πρόβλεψη του σκορ</h2>
    <p style="margin:0 0 10px;max-width:84ch">Τρία μοντέλα προβλέπουν <b>το σκορ</b> κάθε αγώνα στα 5 μεγάλα πρωταθλήματα και στη Super League: το καθένα δίνει πιθανότητα για κάθε σκορ (0-0, 1-0, 1-1, …), και από αυτό το πλέγμα βγαίνουν όλες οι αγορές: 1Χ2, over/under, γκολ-γκολ, ακριβές σκορ.
    Κρίνονται σε <b>${J.n_eval.toLocaleString("el-GR")}</b> αγώνες των σεζόν ${seasons[0]} έως ${seasons[seasons.length - 1]}, που κάθε μοντέλο τους προβλέπει μόνο με όσα έγιναν πριν, απέναντι στις αποδόσεις κλεισίματος (μέσος όρος bookmakers, χωρίς το περιθώριό τους).</p>
    <div class="tiles">${["market", ...FBK].map((k) => tile(f4(A[k].ll), `log-loss 1Χ2 · ${FBM[k].n}`)).join("")}${tile(p1(A.nn.acc), "σωστό 1Χ2 · νευρωνικό")}</div>
    <p style="margin:10px 0 0;max-width:84ch"><b>Με μια ματιά:</b> κανένα μοντέλο δεν ξεπερνά την αγορά (μικρότερο log-loss = καλύτερο). Το καλύτερο από τα τρία είναι το <b>${FBM[best].n.toLowerCase()}</b>, που κλείνει περίπου το ${Math.round(100 * (1 - (A[best].ll - A.market.ll) / (A.poisson.ll - A.market.ll)))}% της απόστασης του Poisson από την αγορά, κυρίως επειδή μαθαίνει μόνο του ότι οι ισοπαλίες είναι συχνότερες απ' όσο λέει η Poisson.</p></section>
  ${fbFixtures(J)}
  ${fbHow(J)}
  ${fbEval(J)}
  ${fbDist(J)}
  ${fbBets(J)}
  ${fbRatings(J)}
  <section class="card"><h2>Τι σημαίνει</h2><ol style="margin:0;max-width:84ch;line-height:1.6">
    <li><b>Η κατανομή Poisson είναι καλή πρώτη προσέγγιση.</b> Τα γκολ μιας ομάδας, δεδομένης της δύναμης των δύο ομάδων, έχουν διασπορά περίπου ίση με τον μέσο (λόγος ${f2(J.linear.disp_h)} για τους γηπεδούχους, ${f2(J.linear.disp_a)} για τους φιλοξενούμενους), όπως ακριβώς υποθέτει η Poisson.</li>
    <li><b>Η μεγάλη της αδυναμία είναι οι ισοπαλίες.</b> Υποθέτοντας ανεξάρτητα γκολ, υποεκτιμά τα 1-1 και 2-2 και υπερεκτιμά τα 1-0 και 0-1. Το νευρωνικό, που δεν υποθέτει τίποτα για το σχήμα, το διορθώνει μόνο του.</li>
    <li><b>Η αγορά ξέρει περισσότερα.</b> Τα μοντέλα βλέπουν μόνο αποτελέσματα και σουτ· η αγορά ενσωματώνει απουσίες, συνθέσεις, κίνητρα, μεταγραφές. Η διαφορά είναι μικρή ανά αγώνα, αλλά σταθερή και (στατιστικά) σίγουρη.</li>
    <li><b>Δεν υπάρχει κέρδος στα στοιχήματα</b> με αυτά τα μοντέλα, ούτε με την καλύτερη διαθέσιμη απόδοση. Η «αξία» που βλέπουν είναι σχεδόν πάντα δικό τους λάθος.</li>
    <li><b>Το πλέγμα της αγοράς</b> (Poisson με τα λ που αναπαράγουν τις αποδόσεις της) είναι η καλύτερη πρόβλεψη ακριβούς σκορ που έχουμε: χρήσιμο για αγορές που τιμολογούνται λιγότερο προσεκτικά, όπως το ακριβές σκορ ή το γκολ-γκολ.</li></ol></section>`;
};

// ----------------------------------------------------------------------------- πλέγμα σκορ (heatmap)
function fbHeat(P, { size = 300, cls = "fb-c3", hl = null } = {}) {
  const n = 7, L = 34, T = 30, c = (size - L - 6) / n, mx = Math.max(...P.flat());
  let g = `<text x="${L + (n * c) / 2}" y="11" text-anchor="middle" class="ax">γκολ φιλοξενούμενου →</text><text transform="translate(10 ${T + (n * c) / 2}) rotate(-90)" text-anchor="middle" class="ax">γκολ γηπεδούχου →</text>`;
  for (let i = 0; i < n; i++) {
    g += `<text x="${L + c * i + c / 2}" y="${T - 5}" text-anchor="middle" class="ax">${gl(i)}</text><text x="${L - 6}" y="${T + c * i + c / 2 + 4}" text-anchor="end" class="ax">${gl(i)}</text>`;
    for (let j = 0; j < n; j++) { const p = P[i][j], a = p / mx;
      g += `<rect x="${L + c * j + 1}" y="${T + c * i + 1}" width="${c - 2}" height="${c - 2}" rx="3" class="fb-cell ${cls}" fill-opacity="${(0.06 + 0.94 * a).toFixed(3)}" ${hl && hl[0] === i && hl[1] === j ? 'stroke="var(--fg)" stroke-width="2"' : ""}><title>${gl(i)}-${gl(j)}: ${p1(p)}</title></rect>`;
      if (p >= 0.0045) g += `<text x="${L + c * j + c / 2}" y="${T + c * i + c / 2 + 4}" text-anchor="middle" class="fb-ct ${a > 0.55 ? "on" : ""}">${(100 * p).toFixed(p >= 0.1 ? 0 : 1)}</text>`; }
  }
  return `<svg viewBox="0 0 ${size} ${T + n * c + 4}" class="st-chart fb-heat" style="max-width:${size + 40}px" role="img" aria-label="Πιθανότητα κάθε σκορ">${g}</svg>`;
}
const fbTop = (P, k = 5) => P.flatMap((r, i) => r.map((p, j) => [p, i, j])).sort((a, b) => b[0] - a[0]).slice(0, k);

// ----------------------------------------------------------------------------- επόμενοι αγώνες
function fbFixtures(J) {
  const FX = J.fixtures.filter((f) => FBUI.lg === "all" || f.div === FBUI.lg), M = FBUI.model;
  const chips = [["all", "Όλες"], ...Object.entries(J.leagues)].map(([k, l]) => `<button class="btn ${FBUI.lg === k ? "primary" : ""}" data-fblg="${k}">${esc(l)}</button>`).join("");
  const mchips = ["nn", "poisson", "linear", "mkt_grid"].map((k) => `<button class="btn ${M === k ? "primary" : ""}" data-fbmodel="${k}">${esc(FBM[k].n)}</button>`).join("");
  const rows = (FBUI.all ? FX : FX.slice(0, 12)).map((f) => { const m = f.models[M] || f.models.nn, t = fbTop(m.grid, 1)[0], val = fbValue(f, M).length, id = `${f.div}|${f.home}|${f.away}`, open = FBUI.open === id;
    return `<button class="fb-row ${open ? "open" : ""}" data-fbfx="${esc(id)}"><span class="d">${dateGR(f.date, true)}${f.time ? " · " + esc(f.time) : ""}<br>${esc(FBSHORT[f.div])}</span>
      <span class="t"><b>${esc(f.home)}</b> – <b>${esc(f.away)}</b>${val ? ` <span class="fb-val">αξία ×${val}</span>` : ""}</span>
      <span class="pr">${fbBar(m)}</span><span class="sc num" title="πιθανότερο σκορ">${gl(t[1])}-${gl(t[2])}</span>
      <span class="od num muted">${["H", "D", "A"].map((k) => f2(f.odds[k])).join(" · ")}</span></button>${open ? fbDetail(f) : ""}`; }).join("");
  return `<section class="card" id="fb-fx"><h2>Επόμενοι αγώνες</h2>
    <p class="muted" style="margin:0 0 8px;font-size:13px">Πιθανότητες 1/Χ/2 του επιλεγμένου μοντέλου, το πιθανότερο σκορ και οι μέσες αποδόσεις της αγοράς. Πάτησε σε αγώνα για όλο το πλέγμα σκορ, over/under και τη σύγκριση με τις αποδόσεις.</p>
    <div class="fb-chips">${chips}</div><div class="fb-chips" style="margin-top:6px"><span class="muted" style="font-size:12px;align-self:center">μοντέλο:</span>${mchips}</div>
    <div class="fb-list">${rows || `<div class="empty">Δεν υπάρχουν επόμενοι αγώνες με αποδόσεις.</div>`}</div>
    ${FX.length > 12 ? `<div style="margin-top:8px"><button class="btn" data-fball="1">${FBUI.all ? "λιγότεροι" : `όλοι οι αγώνες (${FX.length})`}</button></div>` : ""}
    <p class="muted" style="font-size:12px;margin:8px 0 0">«Αξία»: πόσες αγορές (1Χ2, over/under 2.5) έχουν αναμενόμενη απόδοση ≥ 5% με την καλύτερη διαθέσιμη απόδοση, κατά το μοντέλο. Δες παρακάτω πώς πήγαν τέτοια στοιχήματα στο παρελθόν πριν τα πάρεις στα σοβαρά.</p></section>`;
}
const fbBar = (m) => `<span class="bar3" title="1: ${p1(m.H)} · Χ: ${p1(m.D)} · 2: ${p1(m.A)}"><i class="h" style="width:${100 * m.H}%"></i><i class="x" style="width:${100 * m.D}%"></i><i class="a" style="width:${100 * m.A}%"></i></span>
  <span class="num" style="font-size:12px">${Math.round(100 * m.H)} · ${Math.round(100 * m.D)} · ${Math.round(100 * m.A)}</span>`;
function fbValue(f, key) {
  const m = f.models[key]; if (!m) return [];
  const p = { H: m.H, D: m.D, A: m.A, O: m.o["2.5"], U: 1 - m.o["2.5"] };
  return Object.keys(p).filter((k) => f.max[k] && f.max[k] <= 5 && p[k] * f.max[k] - 1 >= 0.05);
}
function fbDetail(f) {
  const M = FBUI.model, m = f.models[M] || f.models.nn, keys = ["poisson", "linear", "nn", "mkt_grid"].filter((k) => f.models[k]);
  const mk = f.market, lines = [["H", "1 (γηπεδούχος)"], ["D", "Χ (ισοπαλία)"], ["A", "2 (φιλοξενούμενος)"], ...["0.5", "1.5", "2.5", "3.5", "4.5"].map((L) => [`o${L}`, `Over ${L}`]), ["u2.5", "Under 2.5"], ["btts", "Γκολ-γκολ"]];
  const get = (x, k) => (k.startsWith("o") ? x.o[k.slice(1)] : k === "u2.5" ? 1 - x.o["2.5"] : x[k]);
  const odd = (src, k) => ({ H: src.H, D: src.D, A: src.A, "o2.5": src.O, "u2.5": src.U })[k];
  const mkp = (k) => (mk ? { H: mk.H, D: mk.D, A: mk.A, "o2.5": mk.O, "u2.5": 1 - mk.O }[k] : null);
  const rows = lines.map(([k, lab]) => { const p = get(m, k), bo = odd(f.max, k), ev = bo && p ? p * bo - 1 : null;
    return `<tr><td>${lab}</td>${keys.map((x) => `<td class="n ${x === M ? "fb-sel" : ""}">${p1(get(f.models[x], k))}</td>`).join("")}<td class="n">${p1(mkp(k))}</td>
      <td class="n">${p ? f2(1 / p) : "–"}</td><td class="n">${f2(odd(f.odds, k))}</td><td class="n">${f2(bo)}</td>
      <td class="n" style="${ev != null && ev >= 0.05 && bo <= 5 ? "color:var(--good);font-weight:700" : ev != null && ev < 0 ? "color:var(--muted)" : ""}">${ev != null ? (ev > 0 ? "+" : "") + Math.round(100 * ev) + "%" : ""}</td></tr>`; }).join("");
  const top = fbTop(m.grid, 6);
  return `<div class="fb-detail"><div class="fb-dgrid"><div>
      <h3 style="margin:0 0 4px">${esc(FBM[M].n)}: πιθανότητα κάθε σκορ (%)</h3>${fbHeat(m.grid, { cls: FBM[M].c, hl: [top[0][1], top[0][2]] })}
      <div class="muted" style="font-size:12px">Αναμενόμενα γκολ ${f2(m.eh)} – ${f2(m.ea)}${f.lam[M] ? ` (λ = ${f2(f.lam[M][0])}, ${f2(f.lam[M][1])})` : ""}${mk ? ` · αγορά: λ = ${f2(mk.lam[0])}, ${f2(mk.lam[1])}` : ""}</div>
      <div class="fb-tops">${top.map(([p, i, j]) => `<span><b class="num">${gl(i)}-${gl(j)}</b> ${p1(p)}</span>`).join("")}</div></div>
    <div style="min-width:0"><div class="tbl"><table><thead><tr><th>Αγορά</th>${keys.map((x) => `<th class="n ${x === M ? "fb-sel" : ""}">${esc(FBM[x].s)}</th>`).join("")}<th class="n">Αγορά</th><th class="n">δίκαιη</th><th class="n">μέση</th><th class="n">καλύτ.</th><th class="n">EV</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="muted" style="font-size:12px;margin:6px 0 0">«Αγορά»: πιθανότητες από τις μέσες αποδόσεις χωρίς το περιθώριο. «Δίκαιη απόδοση» = 1 / πιθανότητα του επιλεγμένου μοντέλου. EV = πιθανότητα × καλύτερη απόδοση − 1, με πράσινο όταν ≥ 5% (και απόδοση ≤ 5).</p></div></div></div>`;
}

// ----------------------------------------------------------------------------- πώς δουλεύει
function fbHow(J) {
  const Pn = J.poisson, Ln = J.linear, N = J.nn;
  return `<section class="card"><h2>Πώς δουλεύει κάθε μοντέλο</h2>
    ${fbSplit(J)}
    <div class="grid" style="margin-top:12px;align-items:start">
    <div><h3><i class="fb-dot fb-c1"></i>1. Poisson + Monte Carlo</h3>
      <div class="fb-eq">λ<sub>γηπ</sub> = exp( μ + έδρα + επίθεση<sub>γηπ</sub> + άμυνα<sub>φιλ</sub> + νεοφώτιστος )<br>λ<sub>φιλ</sub> = exp( μ + επίθεση<sub>φιλ</sub> + άμυνα<sub>γηπ</sub> + νεοφώτιστος )<br>γκολ ~ Poisson(λ), ανεξάρτητα</div>
      <ul class="fb-ul"><li>Κάθε ομάδα έχει μία τιμή επίθεσης και μία άμυνας, ανά λίγκα. Προσαρμογή με μέγιστη πιθανοφάνεια στους αγώνες των τελευταίων ${Math.round(Pn.window_days / 365)} ετών, με βάρος που μειώνεται στο μισό κάθε ${Pn.half_life} ημέρες, και ridge ${Pn.ridge} (οι ομάδες με λίγα παιχνίδια μένουν κοντά στον μέσο όρο).</li>
        <li>Οι νεοφώτιστοι παίρνουν μια κοινή «ποινή» που μαθαίνεται από τους προηγούμενους νεοφώτιστους.</li>
        <li>Ξαναπροσαρμόζεται κάθε εβδομάδα, μόνο με τους αγώνες πριν από αυτήν.</li>
        <li><b>Monte Carlo:</b> για κάθε αγώνα κληρώνονται ${Pn.mc_n.toLocaleString("el-GR")} σκορ· η συχνότητα κάθε σκορ είναι η πιθανότητά του. Η μέγιστη διαφορά από τον ακριβή υπολογισμό είναι ${(100 * Pn.mc_err).toFixed(1)} ποσοστιαίες μονάδες.</li></ul></div>
    <div><h3><i class="fb-dot fb-c2"></i>2. Γραμμική παλινδρόμηση</h3>
      <div class="fb-eq">γκολ<sub>γηπ</sub> = β₀ + β₁·x₁ + … + β<sub>${J.features.length}</sub>·x<sub>${J.features.length}</sub><br>γκολ<sub>φιλ</sub> = γ₀ + γ₁·x₁ + … + γ<sub>${J.features.length}</sub>·x<sub>${J.features.length}</sub><br>σκορ ~ Poisson(πρόβλεψη)</div>
      <ul class="fb-ul"><li>Δύο εξισώσεις ελαχίστων τετραγώνων (με μικρό ridge) πάνω σε ${J.features.length} χαρακτηριστικά φόρμας πριν τον αγώνα: Elo, κινητοί μέσοι γκολ, σουτ και σουτ στην εστία (υπέρ/κατά), γκολ εντός/εκτός, μέσος όρος της λίγκας, νεοφώτιστος.</li>
        <li>Εκπαιδεύεται σε ${Ln.n_train.toLocaleString("el-GR")} αγώνες (και των 11 κατηγοριών, από το ${J.first_train}). R² = ${f2(Ln.r2_h)} / ${f2(Ln.r2_a)}: τα γκολ ενός αγώνα είναι κυρίως τύχη.</li>
        <li><b>Από τον μέσο στην κατανομή:</b> η παλινδρόμηση δίνει μόνο τα αναμενόμενα γκολ. Τα κατάλοιπα έχουν διασπορά ${f2(Ln.disp_h)}× και ${f2(Ln.disp_a)}× τον μέσο, σχεδόν ακριβώς όσο της Poisson (1×), οπότε το σκορ παίρνεται από Poisson με αυτόν τον μέσο.</li></ul>
      ${fbCoef(Ln.coef)}</div>
    <div><h3><i class="fb-dot fb-c3"></i>3. Νευρωνικό δίκτυο</h3>
      ${fbNet(J)}
      <ul class="fb-ul"><li><b>Είσοδος:</b> τα ίδια ${N.sizes[0]} χαρακτηριστικά, τυποποιημένα.</li>
        <li><b>Κρυφά επίπεδα:</b> ${N.sizes[1]} και ${N.sizes[2]} νευρώνες, ReLU.</li>
        <li><b>Έξοδος:</b> ${N.sizes[3]} νευρώνες με softmax, ένας για κάθε σκορ 0…6+ × 0…6+, που αθροίζουν σε 1. <b>Καμία υπόθεση Poisson:</b> το σχήμα της κατανομής (π.χ. περισσότερες ισοπαλίες) το μαθαίνει από τα δεδομένα.</li>
        <li><b>Εκπαίδευση:</b> cross-entropy στο σκορ που έγινε, Adam (ρυθμός ${N.lr}), παρτίδες ${N.batch}, L2 ${N.l2}· ${N.n_train.toLocaleString("el-GR")} αγώνες εκπαίδευσης, early stopping στους ${N.n_val.toLocaleString("el-GR")} της προηγούμενης σεζόν (σταματά όταν δεν βελτιώνεται για ${N.patience} εποχές).</li>
        <li><b>Σύνολο:</b> ${N.seeds} δίκτυα (${N.params.toLocaleString("el-GR")} παράμετροι το καθένα), μέσος όρος των πλεγμάτων.</li></ul>
      ${fbCurve(N.curve)}</div>
    </div></section>`;
}
function fbSplit(J) {
  const y0 = J.first_train, y1 = J.tests[J.tests.length - 1], W = 720, L = 104, cw = (W - L - 8) / (y1 - y0 + 1);
  let g = "";
  J.tests.forEach((S, r) => { const y = 18 + r * 22;
    g += `<text x="${L - 8}" y="${y + 12}" text-anchor="end" class="ax">δοκιμή ${S}</text>`;
    for (let s = y0; s <= y1; s++) { const cls = s === S ? "te" : s === S - 1 ? "va" : s < S - 1 ? "tr" : null; if (!cls) continue;
      g += `<rect x="${L + (s - y0) * cw + 1}" y="${y}" width="${cw - 2}" height="16" rx="3" class="fb-sp ${cls}"><title>${s}-${String((s + 1) % 100).padStart(2, "0")}</title></rect>`; } });
  for (let s = y0; s <= y1; s += 3) g += `<text x="${L + (s - y0) * cw + cw / 2}" y="12" text-anchor="middle" class="ax">${s}</text>`;
  return `<div class="dg-wrap"><svg viewBox="0 0 ${W} ${22 + J.tests.length * 22}" class="st-chart" style="min-width:520px" role="img" aria-label="Χωρισμός εκπαίδευσης και δοκιμής">${g}</svg></div>
    <div class="st-legend"><span><i class="fb-sw tr"></i>εκπαίδευση</span><span><i class="fb-sw va"></i>έλεγχος (early stopping του νευρωνικού· η γραμμική εκπαιδεύεται και σε αυτήν)</span><span><i class="fb-sw te"></i>δοκιμή: προβλέπεται χωρίς να έχει δει τίποτα από αυτήν</span></div>`;
}
function fbCoef(C) {
  const top = [...C].sort((a, b) => Math.max(Math.abs(b.h), Math.abs(b.a)) - Math.max(Math.abs(a.h), Math.abs(a.a))).slice(0, 10);
  const mx = Math.max(...top.flatMap((c) => [Math.abs(c.h), Math.abs(c.a)])), w = 420, L = 170, R = 8, rh = 24, X = (v) => L + ((w - L - R) * (v + mx)) / (2 * mx);
  let g = `<line x1="${X(0)}" x2="${X(0)}" y1="2" y2="${top.length * rh + 2}" stroke="var(--line)"/>`;
  top.forEach((c, i) => { const y = 4 + i * rh;
    g += `<text x="${L - 6}" y="${y + 14}" text-anchor="end" class="ml-lab">${esc(c.label)}</text>
      <rect x="${Math.min(X(0), X(c.h))}" y="${y + 2}" width="${Math.abs(X(c.h) - X(0))}" height="8" class="fb-c1"><title>γκολ γηπεδούχου: ${c.h > 0 ? "+" : ""}${c.h}</title></rect>
      <rect x="${Math.min(X(0), X(c.a))}" y="${y + 11}" width="${Math.abs(X(c.a) - X(0))}" height="8" class="fb-c2"><title>γκολ φιλοξενούμενου: ${c.a > 0 ? "+" : ""}${c.a}</title></rect>`; });
  return `<svg viewBox="0 0 ${w} ${top.length * rh + 6}" class="st-chart" role="img" aria-label="Συντελεστές γραμμικής">${g}</svg>
    <div class="st-legend"><span><i class="fb-sw fb-c1"></i>γκολ γηπεδούχου</span><span><i class="fb-sw fb-c2"></i>γκολ φιλοξενούμενου</span></div>
    <p class="muted" style="font-size:12px;margin:4px 0 0">Οι 10 μεγαλύτεροι συντελεστές, σε γκολ ανά 1 τυπική απόκλιση του χαρακτηριστικού. Τα χαρακτηριστικά συσχετίζονται (π.χ. Elo και γκολ), οπότε κάποια πρόσημα «μοιράζονται» την ίδια πληροφορία.</p>`;
}
function fbNet(J) {
  const S = J.nn.sizes, W = 460, H = 250, xs = [70, 180, 280, 380], show = [S[0], 16, 10];
  const ys = show.map((n) => Array.from({ length: n }, (_, i) => 14 + ((H - 40) * (i + 0.5)) / n));
  let g = "";
  for (let l = 0; l < 2; l++) ys[l].forEach((y1) => ys[l + 1].forEach((y2) => { g += `<line x1="${xs[l]}" y1="${y1}" x2="${xs[l + 1]}" y2="${y2}" stroke="var(--line)" stroke-width=".6"/>`; }));
  const gx = 340, gy = 50, c = 18;
  ys[2].forEach((y1) => { for (let k = 0; k < 7; k++) g += `<line x1="${xs[2]}" y1="${y1}" x2="${gx}" y2="${gy + c * k + c / 2}" stroke="var(--line)" stroke-width=".5"/>`; });
  ys.forEach((col, l) => col.forEach((y, i) => { g += `<circle cx="${xs[l]}" cy="${y}" r="${l ? 4.5 : 3.5}" class="ml-node"><title>${l === 0 ? esc(J.features[i].label) : `κρυφό επίπεδο ${l} (ReLU)`}</title></circle>`; }));
  for (let i = 0; i < 7; i++) for (let j = 0; j < 7; j++) g += `<rect x="${gx + c * j}" y="${gy + c * i}" width="${c - 2}" height="${c - 2}" rx="2" class="fb-cell fb-c3" fill-opacity="${(0.15 + 0.85 * Math.exp(-((i - 1.2) ** 2 + (j - 1) ** 2) / 3)).toFixed(2)}"><title>έξοδος: P(σκορ ${gl(i)}-${gl(j)})</title></rect>`;
  [["είσοδοι", S[0]], ["ReLU", S[1]], ["ReLU", S[2]]].forEach(([t, n], l) => { g += `<text x="${xs[l]}" y="${H - 12}" text-anchor="middle" class="ml-lab" style="font-weight:600">${t}</text><text x="${xs[l]}" y="${H}" text-anchor="middle" class="ax">${n}${show[l] < n ? " (δείγμα)" : ""}</text>`; });
  g += `<text x="${gx + 3.5 * c}" y="${H - 12}" text-anchor="middle" class="ml-lab" style="font-weight:600">softmax 7×7</text><text x="${gx + 3.5 * c}" y="${H}" text-anchor="middle" class="ax">49 σκορ</text>
    <text x="${gx + 3.5 * c}" y="${gy - 6}" text-anchor="middle" class="ax">φιλοξενούμενος 0…6+ →</text>`;
  return `<svg viewBox="0 0 ${W + 10} ${H + 6}" class="st-chart" role="img" aria-label="Αρχιτεκτονική του νευρωνικού">${g}</svg>`;
}
function fbCurve(cur) {
  const w = 420, h = 160, L = 46, R = 10, T = 8, B = 22, all = cur.flat(), lo = Math.min(...all), hi = Math.max(...all), n = cur.length;
  const X = (i) => L + ((w - L - R) * i) / Math.max(1, n - 1), Y = (v) => T + (h - T - B) * (1 - (v - lo) / (hi - lo || 1));
  const best = cur.reduce((b, x, i) => (x[1] < cur[b][1] ? i : b), 0);
  const line = (k, dash) => `<polyline fill="none" class="fb-l3" stroke-width="2" ${dash ? 'stroke-dasharray="5 4"' : ""} points="${cur.map((x, i) => `${X(i).toFixed(1)},${Y(x[k]).toFixed(1)}`).join(" ")}"/>`;
  return `<h3 style="margin:12px 0 2px;font-size:14px">Καμπύλες εκπαίδευσης (σεζόν δοκιμής ${FBD.tests[FBD.tests.length - 1]})</h3>
    <svg viewBox="0 0 ${w} ${h}" class="st-chart" role="img" aria-label="Καμπύλες εκπαίδευσης">${[lo, hi].map((v) => `<text x="${L - 4}" y="${Y(v) + 4}" text-anchor="end" class="ax">${v.toFixed(3)}</text><line x1="${L}" x2="${w - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)" stroke-dasharray="2 4"/>`).join("")}
    <line x1="${X(best)}" x2="${X(best)}" y1="${T}" y2="${h - B}" stroke="var(--muted)" stroke-dasharray="3 3"/>${line(0, true)}${line(1)}
    <text x="${L}" y="${h - 6}" class="ax">εποχή 1</text><text x="${w - R}" y="${h - 6}" class="ax" text-anchor="end">${n}</text><text x="${X(best) + 4}" y="${T + 10}" class="ax">καλύτερη: ${best + 1}</text></svg>
    <div class="st-legend"><span><i class="fb-lg fb-c3 dash"></i>εκπαίδευση</span><span><i class="fb-lg fb-c3"></i>έλεγχος (προηγούμενη σεζόν)</span><span>log-loss του σκορ (49 κατηγορίες)</span></div>`;
}

// ----------------------------------------------------------------------------- αξιολόγηση
function fbEval(J) {
  const E = J.eval, V = J.vs_market, keys = ["market", "mkt_grid", "poisson", "linear", "nn"];
  const bestOf = (f) => Math.min(...keys.map((k) => E.all[k][f] ?? 9));
  const cell = (k, f, d = 4) => { const v = E.all[k][f]; return `<td class="n" style="${v === bestOf(f) ? "font-weight:700;color:var(--good)" : ""}">${isNum(v) ? v.toFixed(d) : "—"}</td>`; };
  const vs = (k, m) => (V[k] ? `${sg4(V[k][m].diff)} <span class="muted" style="font-size:11px">[${V[k][m].ci[0].toFixed(3)}, ${V[k][m].ci[1].toFixed(3)}]</span>` : k === "market" ? "—" : "");
  const per = (grp, cols, lab) => `<div class="tbl"><table><thead><tr><th>${lab}</th><th class="n">αγώνες</th>${keys.map((k) => `<th class="n"><i class="fb-dot ${FBM[k].c}"></i>${esc(FBM[k].s)}</th>`).join("")}</tr></thead><tbody>
    ${cols.map(([c, l]) => { const b = Math.min(...keys.map((k) => E[grp][k][c].ll));
      return `<tr><td>${esc(l)}</td><td class="n">${E[grp].market[c].n}</td>${keys.map((k) => `<td class="n" style="${E[grp][k][c].ll === b ? "font-weight:700;color:var(--good)" : ""}">${f4(E[grp][k][c].ll)}</td>`).join("")}</tr>`; }).join("")}</tbody></table></div>`;
  return `<section><h2>Αξιολόγηση: ${J.n_eval.toLocaleString("el-GR")} αγώνες που κανένα μοντέλο δεν είχε δει</h2>
    <div class="tbl"><table><thead><tr><th>Μοντέλο</th><th class="n">1Χ2 log-loss</th><th class="n">RPS</th><th class="n">Brier</th><th class="n">σωστό 1Χ2</th><th class="n">O/U 2.5 log-loss</th><th class="n">O/U Brier</th><th class="n">σκορ log-loss</th><th class="n">1Χ2 έναντι αγοράς</th><th class="n">O/U έναντι αγοράς</th></tr></thead><tbody>
    ${keys.map((k) => `<tr><td><i class="fb-dot ${FBM[k].c}"></i>${esc(J.names[k])}</td>${cell(k, "ll")}${cell(k, "rps")}${cell(k, "brier")}<td class="n">${p1(E.all[k].acc)}</td>${cell(k, "ou_ll")}${cell(k, "ou_brier")}${cell(k, "score_ll")}<td class="n">${vs(k, "x12")}</td><td class="n">${vs(k, "ou")}</td></tr>`).join("")}</tbody></table></div>
    <p class="muted" style="font-size:12px">Όλα: μικρότερο = καλύτερο. RPS (ranked probability score): το κλασικό μέτρο για 1Χ2, «τιμωρεί» λιγότερο το Χ όταν έγινε 1 παρά το 2. «Σκορ log-loss»: πόσο καλά προβλέπεται το ακριβές σκορ (49 κατηγορίες· η αγορά δεν δίνει αποδόσεις για αυτό, γι' αυτό μόνο το πλέγμα της). «Έναντι αγοράς»: διαφορά log-loss ανά αγώνα (θετικό = χειρότερο από την αγορά) με 95% διάστημα από bootstrap. Περιθώριο bookmakers στις αποδόσεις κλεισίματος: ${(100 * J.margin.x12).toFixed(1)}% στο 1Χ2, ${(100 * J.margin.ou).toFixed(1)}% στο over/under.</p>
    <div class="grid" style="margin-top:10px"><div><h3>1Χ2 log-loss ανά σεζόν</h3>${per("season", J.tests.map((s) => [String(s), `${s}-${String((s + 1) % 100).padStart(2, "0")}${s === J.tests[J.tests.length - 1] ? " (σε εξέλιξη)" : ""}`]), "Σεζόν")}</div>
      <div><h3>1Χ2 log-loss ανά λίγκα</h3>${per("league", Object.entries(J.leagues), "Λίγκα")}</div></div></section>`;
}

// ----------------------------------------------------------------------------- κατανομή
function fbDist(J) {
  const D = J.dist, K = ["poisson", "linear", "nn", "mkt_grid"];
  // σύνολο γκολ: στήλες = πραγματικά, σημεία = μοντέλα
  const w = 520, h = 230, L = 40, B = 26, T = 10, n = 8, bw = (w - L - 10) / n, mx = Math.max(...D.actual.total, ...K.flatMap((k) => D[k].total)) * 1.08, Y = (v) => T + (h - T - B) * (1 - v / mx);
  let g = [0, 0.1, 0.2].map((v) => `<text x="${L - 4}" y="${Y(v) + 4}" text-anchor="end" class="ax">${Math.round(100 * v)}%</text><line x1="${L}" x2="${w - 10}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)" stroke-dasharray="2 4"/>`).join("");
  D.actual.total.forEach((v, i) => { const x = L + i * bw;
    g += `<rect x="${x + 6}" y="${Y(v)}" width="${bw - 12}" height="${Y(0) - Y(v)}" rx="3" class="fb-act"><title>${i === 7 ? "7+" : i} γκολ: ${p1(v)} των αγώνων</title></rect><text x="${x + bw / 2}" y="${h - 8}" text-anchor="middle" class="ax">${i === 7 ? "7+" : i}</text>`;
    K.forEach((k, j) => { const p = D[k].total[i]; g += `<circle cx="${x + 12 + ((bw - 24) * j) / (K.length - 1)}" cy="${Y(p)}" r="4" class="dot fb-c${j + 1}"><title>${FBM[k].n}: ${p1(p)}</title></circle>`; }); });
  const totChart = `<svg viewBox="0 0 ${w} ${h}" class="st-chart" role="img" aria-label="Κατανομή συνολικών γκολ">${g}</svg>`;
  const diff = (a, p) => { const d = p - a; return `<td class="n" style="color:var(--${Math.abs(d) < 0.003 ? "muted" : d > 0 ? "st-b" : "st-a"})">${p1(p)}</td>`; };
  const topT = `<div class="tbl"><table><thead><tr><th>Σκορ</th><th class="n">έγιναν</th>${K.map((k) => `<th class="n"><i class="fb-dot ${FBM[k].c}"></i>${esc(FBM[k].s)}</th>`).join("")}</tr></thead><tbody>
    ${D.top.map((t) => `<tr><td class="num"><b>${t.score}</b></td><td class="n"><b>${p1(t.actual)}</b></td>${K.map((k) => diff(t.actual, t[k])).join("")}</tr>`).join("")}</tbody></table></div>`;
  const cal = (m, lab) => { const w = 260, P = 32, X = (v) => P + (w - 2 * P) * v, Yc = (v) => w - P - (w - 2 * P) * v, ks = ["market", "poisson", "linear", "nn"];
    return `<div><h3 style="font-size:14px;margin:0">${lab}</h3><svg viewBox="0 0 ${w} ${w}" class="st-chart" style="max-width:280px" role="img" aria-label="Βαθμονόμηση ${lab}">
      <line x1="${X(0)}" y1="${Yc(0)}" x2="${X(1)}" y2="${Yc(1)}" stroke="var(--line)" stroke-dasharray="4 4"/><line x1="${X(0)}" y1="${Yc(0)}" x2="${X(1)}" y2="${Yc(0)}" stroke="var(--line)"/><line x1="${X(0)}" y1="${Yc(0)}" x2="${X(0)}" y2="${Yc(1)}" stroke="var(--line)"/>
      ${[0, 0.5, 1].map((v) => `<text x="${X(v)}" y="${w - 14}" text-anchor="middle" class="ax">${pct(v)}</text><text x="${P - 5}" y="${Yc(v) + 4}" text-anchor="end" class="ax">${pct(v)}</text>`).join("")}
      ${ks.map((k) => `<polyline fill="none" class="fb-l${k === "market" ? "m" : FBK.indexOf(k) + 1}" stroke-width="1.6" points="${J.calib[k][m].map(([p, o]) => `${X(p).toFixed(1)},${Yc(o).toFixed(1)}`).join(" ")}"/>`
        + J.calib[k][m].map(([p, o, n]) => `<circle cx="${X(p)}" cy="${Yc(o)}" r="3" class="dot ${FBM[k].c}"><title>${FBM[k].n}: πρόβλεψη ${p1(p)} · έγινε ${p1(o)} · ${n} αγώνες</title></circle>`).join("")).join("")}
      <text x="${w / 2}" y="${w - 2}" text-anchor="middle" class="ax">πρόβλεψη → πόσο συχνά έγινε</text></svg></div>`; };
  return `<section class="card"><h2>Είναι σωστή η κατανομή;</h2>
    <p style="margin:0 0 8px;max-width:84ch">Αφού κάθε μοντέλο δίνει πιθανότητα για κάθε σκορ, μπορούμε να ελέγξουμε αν οι πιθανότητες «βγαίνουν»: αν το μοντέλο λέει 10% για το 1-1 σε 1.000 αγώνες, πρέπει να έρθουν περίπου 100 1-1.</p>
    <div class="grid" style="align-items:start"><div><h3>Σύνολο γκολ στον αγώνα</h3>${totChart}<div class="st-legend"><span><i class="fb-sw fb-act"></i>πραγματικά</span>${K.map((k, j) => `<span><i class="fb-sw fb-c${j + 1}" style="border-radius:50%;width:9px;height:9px"></i>${esc(FBM[k].n)}</span>`).join("")}</div>
      <p class="muted" style="font-size:12px">Μέση πρόβλεψη πάνω σε όλους τους αγώνες δοκιμής. Όλα είναι κοντά στην πραγματικότητα. Τα μοντέλα που περνούν από Poisson (και το πλέγμα της αγοράς) δίνουν λίγο περισσότερους αγώνες με 1 γκολ απ' όσους έγιναν (${p1(D.poisson.total[1])} έναντι ${p1(D.actual.total[1])} για το Poisson).</p></div>
      <div><h3>Τα 12 συχνότερα σκορ</h3>${topT}<p class="muted" style="font-size:12px">Μπλε: λιγότερο από όσο έγινε· καφέ: περισσότερο. Δες τα <b>1-1</b> και <b>2-2</b>: όλα τα μοντέλα Poisson (και το πλέγμα της αγοράς) τα υποεκτιμούν, το νευρωνικό τα πετυχαίνει. Το αντίθετο στα 1-0 και 0-1.</p></div></div>
    <h3 style="margin-top:12px">Βαθμονόμηση</h3><div class="fb-cal">${cal("H", "Νίκη γηπεδούχου")}${cal("D", "Ισοπαλία")}${cal("O", "Over 2.5")}</div>${legend(["market", "poisson", "linear", "nn"])}
    <p class="muted" style="font-size:12px">Κάθε σημείο: αγώνες με παρόμοια πρόβλεψη. Πάνω στη διαγώνιο = σωστή βαθμονόμηση. Στην ισοπαλία όλοι, ακόμα και η αγορά, μένουν σε στενό εύρος (περίπου 10%–33%): κανείς δεν ξεχωρίζει καλά ποιοι αγώνες θα λήξουν ισόπαλοι.</p></section>`;
}

// ----------------------------------------------------------------------------- στοιχήματα
function fbBets(J) {
  const B = J.bets, pc = (x) => (isNum(x) ? `<span style="color:var(--${x >= 0 ? "good" : "bad"})">${x >= 0 ? "+" : ""}${(100 * x).toFixed(1)}%</span>` : "–");
  const c = (b) => (b.n ? `<td class="n">${b.n.toLocaleString("el-GR")}</td><td class="n">${pc(b.roi)} <span class="muted" style="font-size:11px">[${Math.round(100 * b.ci[0])}%, ${Math.round(100 * b.ci[1])}%]</span></td>` : `<td class="n">0</td><td class="n">–</td>`);
  // καμπύλη: σωρευτικές μονάδες με την καλύτερη απόδοση, 1Χ2
  const S = FBK.map((k, i) => ({ pts: B[k].best["1x2"].curve || [], cls: `fb-l${i + 1}`, k }));
  const all = S.flatMap((s) => s.pts), t = all.map((p) => Date.parse(p[0])), v = all.map((p) => p[1]);
  const w = 720, h = 240, L = 50, R = 10, T = 10, Bm = 24, t0 = Math.min(...t), t1 = Math.max(...t), lo = Math.min(0, ...v), hi = Math.max(0, ...v);
  const X = (d) => L + ((w - L - R) * (Date.parse(d) - t0)) / (t1 - t0 || 1), Y = (x) => T + (h - T - Bm) * (1 - (x - lo) / (hi - lo || 1));
  const st = [10, 20, 50, 100, 200, 500].find((x) => (hi - lo) / x <= 6) || 1000, ticks = [];
  for (let x = Math.ceil(lo / st) * st; x <= hi; x += st) ticks.push(x);
  const chart = `<svg viewBox="0 0 ${w} ${h}" class="st-chart" role="img" aria-label="Σωρευτικό κέρδος">${ticks.map((x) => `<text x="${L - 4}" y="${Y(x) + 4}" text-anchor="end" class="ax">${Math.round(x)}</text><line x1="${L}" x2="${w - R}" y1="${Y(x)}" y2="${Y(x)}" stroke="var(--line)" ${x ? 'stroke-dasharray="2 4"' : ""}/>`).join("")}
    ${S.map((s) => `<polyline fill="none" class="${s.cls}" stroke-width="2" points="${s.pts.map(([d, x]) => `${X(d).toFixed(1)},${Y(x).toFixed(1)}`).join(" ")}"/>`).join("")}
    ${J.tests.map((s) => `<text x="${X(`${s}-08-15`)}" y="${h - 6}" class="ax">${s}-${String((s + 1) % 100).padStart(2, "0")}</text>`).join("")}</svg>`;
  return `<section class="card"><h2>Στοιχήματα: υπάρχει κέρδος;</h2>
    <p style="margin:0 0 8px;max-width:84ch">Κανόνας: 1 μονάδα σε κάθε αποτέλεσμα (1, Χ, 2, over 2.5, under 2.5) όπου η αναμενόμενη απόδοση κατά το μοντέλο είναι <b>≥ 5%</b> και η απόδοση ≤ 5. Δύο σενάρια: με τη μέση απόδοση κλεισίματος, και με την <b>καλύτερη</b> απόδοση της αγοράς λίγες μέρες πριν το ματς (σαν να είχαμε λογαριασμό σε όλους τους bookmakers).</p>
    <div class="tbl"><table><thead><tr><th rowspan="2">Μοντέλο</th><th colspan="2" class="n">κλείσιμο · 1Χ2</th><th colspan="2" class="n">κλείσιμο · O/U 2.5</th><th colspan="2" class="n">καλύτερη · 1Χ2</th><th colspan="2" class="n">καλύτερη · O/U 2.5</th></tr>
      <tr>${"<th class='n'>στοιχ.</th><th class='n'>ROI (95%)</th>".repeat(4)}</tr></thead><tbody>
      ${FBK.map((k) => `<tr><td><i class="fb-dot ${FBM[k].c}"></i>${esc(J.names[k])}</td>${c(B[k].close["1x2"])}${c(B[k].close.ou)}${c(B[k].best["1x2"])}${c(B[k].best.ou)}</tr>`).join("")}</tbody></table></div>
    <h3 style="margin-top:12px">Σωρευτικό κέρδος σε μονάδες (καλύτερη απόδοση, 1Χ2)</h3>${chart}${legend(FBK)}
    <p class="muted" style="font-size:12px">${fbBetsText(B)} Τα μοντέλα βρίσκουν «αξία» σε χιλιάδες στοιχήματα: όταν διαφωνούν με την αγορά, συνήθως κάνουν λάθος εκείνα (π.χ. δεν ξέρουν για έναν τραυματισμό ή μια αλλαγή προπονητή).</p></section>`;
}

function fbBetsText(B) {
  const all = FBK.flatMap((k) => ["close", "best"].flatMap((bk) => ["1x2", "ou"].map((m) => ({ k, bk, m, ...B[k][bk][m] })))).filter((x) => x.n);
  const pos = all.filter((x) => x.roi > 0), sure = all.filter((x) => x.ci[1] < 0).length, top = all.reduce((a, x) => (x.roi > a.roi ? x : a), all[0]);
  const lab = (x) => `${FBM[x.k].n.toLowerCase()}, ${x.bk === "best" ? "καλύτερη απόδοση" : "κλείσιμο"}, ${x.m === "ou" ? "over/under" : "1Χ2"}`;
  return pos.length ? `${pos.length} από τα ${all.length} σενάρια έχουν θετικό ROI, αλλά μόνο αν το διάστημα είναι όλο πάνω από το 0 υπάρχει ένδειξη κέρδους.`
    : `Και τα ${all.length} σενάρια χάνουν· στα ${sure} η απώλεια είναι στατιστικά σίγουρη.${top.ci[1] >= 0 ? ` Το καλύτερο (${lab(top)}: ${(100 * top.roi).toFixed(1)}%, διάστημα έως +${(100 * top.ci[1]).toFixed(0)}%) δεν δείχνει σίγουρη ζημιά, αλλά ούτε κέρδος.` : ""}`;
}

// ----------------------------------------------------------------------------- ratings
function fbRatings(J) {
  const R = J.poisson.ratings[FBUI.rlg], mxa = Math.max(...R.teams.map((t) => t.att)), mxd = Math.max(...R.teams.map((t) => 1 / t.def));
  const chips = Object.entries(J.leagues).map(([k, l]) => `<button class="btn ${FBUI.rlg === k ? "primary" : ""}" data-fbrlg="${k}">${esc(l)}</button>`).join("");
  const bar = (v, mx, cls) => `<span class="fb-hb"><i class="${cls}" style="width:${(100 * v) / mx}%"></i></span>`;
  return `<section class="card" id="fb-rat"><h2>Δύναμη ομάδων (Poisson, σήμερα)</h2>
    <div class="fb-chips">${chips}</div>
    <p class="muted" style="font-size:13px;margin:8px 0">Πολλαπλασιαστές πάνω στον μέσο όρο της λίγκας (${f2(R.mu)} γκολ ανά ομάδα εκτός έδρας, ×${f2(R.home)} για τον γηπεδούχο). <b>Επίθεση</b> 1.30 = σκοράρει 30% περισσότερο από μια μέση ομάδα· <b>άμυνα</b> 0.70 = δέχεται 30% λιγότερα (μικρότερο = καλύτερο). Νεοφώτιστοι (Ν): ×${f2(R.new_att)} στην επίθεση, ×${f2(R.new_def)} στην άμυνα, ήδη μέσα στις τιμές.</p>
    <div class="tbl"><table><thead><tr><th>#</th><th>Ομάδα</th><th class="n">αγ.</th><th class="n">επίθεση</th><th></th><th class="n">άμυνα</th><th></th><th class="n">αναμ. σκορ με μέση ομάδα (έδρα)</th></tr></thead><tbody>
    ${R.teams.map((t, i) => `<tr><td class="muted num">${i + 1}</td><td>${esc(t.team)}${t.new ? ' <span class="muted" title="νεοφώτιστος">Ν</span>' : ""}</td><td class="n">${t.n}</td><td class="n">${f2(t.att)}</td><td style="width:22%">${bar(t.att, mxa, "fb-c1")}</td><td class="n">${f2(t.def)}</td><td style="width:22%">${bar(1 / t.def, mxd, "fb-c3")}</td>
      <td class="n num">${f2(R.mu * R.home * t.att)} – ${f2(R.mu * t.def)}</td></tr>`).join("")}</tbody></table></div></section>`;
}

// ----------------------------------------------------------------------------- αλληλεπίδραση
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-fblg],[data-fbmodel],[data-fbfx],[data-fbrlg],[data-fball]"); if (!b || !FBD) return;
  if (b.dataset.fball) FBUI.all = !FBUI.all;
  const y = window.scrollY;
  if (b.dataset.fblg) FBUI.lg = b.dataset.fblg;
  if (b.dataset.fbmodel) FBUI.model = b.dataset.fbmodel;
  if (b.dataset.fbfx) FBUI.open = FBUI.open === b.dataset.fbfx ? null : b.dataset.fbfx;
  if (b.dataset.fbrlg) { FBUI.rlg = b.dataset.fbrlg; $("#fb-rat").outerHTML = fbRatings(FBD); window.scrollTo(0, y); return; }
  $("#fb-fx").outerHTML = fbFixtures(FBD); window.scrollTo(0, y);
});
