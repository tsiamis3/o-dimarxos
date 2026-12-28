/* =============================================================================
   o-dimarxos · pop up αγώνα: πατάς έναν αγώνα στην αρχική και ανοίγει
   πρόβλεψη vs αγορά, σύγκριση ομάδων, φόρμα, αλληλοεπιδράσεις, παίκτες, tips.
   Δεδομένα: data/dash_<λίγκα>.json (φορτώνεται μόνο όταν ανοίξει το pop up).
   ============================================================================= */
"use strict";

class MatchPopup {
  constructor() {
    this.dlg = document.createElement("dialog");
    this.dlg.className = "mpop";
    document.body.appendChild(this.dlg);
    // κλείσιμο: ✕, κλικ έξω από το κουτί, Esc (native), κουμπί «πίσω» στο κινητό
    this.dlg.addEventListener("click", (e) => { if (e.target === this.dlg || e.target.closest("[data-close]")) this.close(); });
    this.dlg.addEventListener("close", () => { if (history.state?.mpop) history.back(); });
    window.addEventListener("popstate", () => { if (this.dlg.open) this.dlg.close(); });
  }

  close() { if (this.dlg.open) this.dlg.close(); }

  // «γιατί» για ένα σκέλος της NBA τριάδας· onFull: άνοιγμα όλων των στοιχείων του αγώνα
  why(leg, label, onFull) {
    this.dlg.innerHTML = `<div class="mbox"><header class="mhd">
        <div><span class="tag">NBA</span> <span class="muted">${esc(dayLabel(leg.d))} · ${esc(leg.tm)}</span></div>
        <button class="icon" data-close aria-label="Κλείσιμο">✕</button>
        <h3>${esc(leg.hn)} <span class="muted">–</span> ${esc(leg.an)}</h3></header>
      <section><h4>Επιλογή</h4><div class="psel"><b>${esc(label)}</b><span class="odds">${f2(leg.odds)}</span></div></section>
      <section><h4>Γιατί</h4><ul class="why">${leg.why.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></section>
      <section><button class="btn" data-full>Όλα τα στοιχεία του αγώνα →</button></section></div>`;
    this.dlg.querySelector("[data-full]").onclick = onFull;
    if (!this.dlg.open) { this.dlg.showModal(); history.pushState({ mpop: 1 }, ""); }
  }

  async open(g, tips, note, bb) {
    this.dlg.innerHTML = `<div class="mbox"><div class="empty">Φόρτωση…</div></div>`;
    if (!this.dlg.open) { this.dlg.showModal(); history.pushState({ mpop: 1 }, ""); }
    const D = await loadLeague(g.lg);
    this.dlg.innerHTML = `<div class="mbox">${this.html(g, D, tips, note, bb)}</div>`;
    this.dlg.querySelector(".mbox").scrollTop = 0;
  }

  // ------------------------------------------------------------------ κομμάτια
  html(g, D, tips, note, bb) {
    const foot = (LEAGUES[g.lg] || {}).s === "football";
    const sec = (t, body) => (body ? `<section><h4>${t}</h4>${body}</section>` : "");
    return `<header class="mhd">
        <div><span class="tag">${esc(lgName(g.lg))}</span> <span class="muted">${esc(dayLabel(g.d))}${g.tm ? " · " + esc(g.tm) : ""}</span></div>
        <button class="icon" data-close aria-label="Κλείσιμο">✕</button>
        <h3><a href="${teamUrl(g.lg, g.h)}">${esc(g.hn)}</a> <span class="muted">–</span> <a href="${teamUrl(g.lg, g.a)}">${esc(g.an)}</a></h3>
      </header>
      ${note ? sec("Σύνοψη", `<p class="note">${esc(note.t)}</p><div class="muted small">${note.src === "llm" ? "Γραμμένο αυτόματα από μικρό LLM (Qwen2.5 3B), μόνο από τα στοιχεία αυτής της σελίδας· οι αριθμοί ελέγχονται αυτόματα." : "Αυτόματο κείμενο από τα στοιχεία αυτής της σελίδας."}</div>`) : ""}
      ${sec("Bet builder", this.builders(bb))}
      ${sec("poisson2k", this.p2k(g, bb?.p2k))}
      ${sec("Πρόβλεψη μοντέλου vs αγορά", this.markets(g, foot))}
      ${D ? sec("Σύγκριση ομάδων", this.compare(g, D, foot)) : ""}
      ${D ? sec("Τελευταίοι αγώνες", this.form(g, D)) : ""}
      ${D ? sec("Μεταξύ τους φέτος", this.h2h(g, D)) : ""}
      ${D && !foot ? sec("Κορυφαίοι παίκτες", this.players(g, D)) : ""}
      ${sec("Tipsters", tips.length ? `<div class="tipsline">${tips.map((t) => tipAny(t)).join("<br>")}</div><div class="muted small">OLBG: πόσοι tipsters διάλεξαν τη δημοφιλέστερη επιλογή (σχεδόν πάντα για τον νικητή). Betarades: συγκεκριμένα tips με απόδοση· ✓/✗ = αποτέλεσμα.</div>` : "")}
      ${D ? "" : `<div class="muted">Δεν βρέθηκαν στατιστικά για αυτή τη λίγκα.</div>`}`;
  }

  // σενάρια bet builder (site/builders.json, scripts/betbuilder/builder.py)
  builders(bb) {
    if (!bb) return "";
    const ST = { pts: "πόντοι", reb: "ριμπάουντ", ast: "ασίστ", fg3: "τρίποντα" }, R = bb.record;
    return bb.sc.map((s) => `<div class="bb"><div class="bbh"><b>${esc(s.title)}</b>${s.combo ? `<span class="badge acc">Διπλό της ημέρας</span>` : ""}<span class="odds" title="1 / πιθανότητα μοντέλου">${f1(s.fair)}</span></div>
        <p>${esc(s.t)}</p>
        <ul>${s.wn ? `<li>Νίκη ${esc(s.wn)}<span class="muted">${pc(s.pw)}</span></li>` : ""}${s.legs.map((l) => `<li>${esc(l.n)} ${l.line}+ ${ST[l.s]}<span class="muted">${l.h}/${l.of} · ${pc(l.p)}</span></li>`).join("")}</ul></div>`).join("") +
      `<div class="muted small">Ο αριθμός δεξιά είναι η δίκαιη απόδοση (1 / πιθανότητα του μοντέλου), όχι τιμή στοιχηματικής. 6/10 = πόσες φορές το έπιασε στα τελευταία 10.
        ${bb.out.length ? `Εκτός: ${bb.out.map(esc).join(", ")}. ` : ""}${bb.doubt.length ? `Αμφίβολοι: ${bb.doubt.map(esc).join(", ")}. ` : ""}Ενημέρωση ${esc(bb.updated)}.
        ${R && R.n ? `Ρεκόρ: ${R.won}/${R.n} σενάρια (αναμενόμενα ${f1(R.exp)}), ${R.legs_won}/${R.legs} σκέλη.` : ""}</div>`;
  }

  // poisson2k Bayes: ο αγώνας παιγμένος 1.000.000 φορές με ζάρια (scripts/betbuilder/bayes2k.py)
  p2k(g, k) {
    if (!k) return "";
    const L = (t) => k.pl.filter((p) => p.t === t).slice(0, 5).map((p) => `<tr><td>${esc(p.n)}</td><td><b>${f1(p.pts)}</b></td><td>${f1(p.reb)}</td><td>${f1(p.ast)}</td><td>${f1(p.fg3)}</td></tr>`).join("");
    const T = (t, n) => `<tr><th>${esc(n)}</th><th>Π</th><th>Ρ</th><th>Α</th><th>3Π</th></tr>${L(t)}`;
    return `<div class="psel"><span>${esc(g.hn)} <b>${Math.round(k.h)}</b> – <b>${Math.round(k.a)}</b> ${esc(g.an)}</span><span class="odds">${pc(k.p)}</span></div>
      <div class="tbl"><table><tbody>${T(g.h, g.hn)}${T(g.a, g.an)}</tbody></table></div>
      <div class="muted small">Το ματς παιγμένο ${(+k.n).toLocaleString("el-GR")} φορές με ζάρια${k.id ? ", έκδοση Bayes" : ""}. Το ποσοστό είναι η νίκη του γηπεδούχου. Στα 8 από τα 10 ματς το σύνολο βγήκε ${k.tot[0]}-${k.tot[1]}.</div>
      ${k.id ? `<p><a class="btn" href="p2k.html?m=${encodeURIComponent(k.id)}">Όλες οι κατανομές →</a></p>` : ""}`;
  }

  // πίνακας: αγορά | μοντέλο | αγορά (χωρίς γκανιότα) | απόδοση | EV
  markets(g, foot) {
    const P = {}; for (const p of g.picks || []) P[p.k + ":" + p.side] = p;
    const row = (lab, m, mk, p, cls = "") => {
      const ev = p && isNum(p.ev) ? `<b class="${p.ev > 0 ? "good" : "bad"}">${sg(100 * p.ev, 1)}%</b>${p.ev > 0 && proven(g.lg, p.k) ? " ★" : ""}` : "–";
      return `<tr class="${cls}"><td>${lab}</td><td><b>${m}</b></td><td>${mk}</td><td>${p ? f2(p.odds) : "–"}</td><td>${ev}</td></tr>`;
    };
    let rows;
    if (foot) {
      rows = [
        row(`1 · ${esc(g.hn)}`, pc(g.pH), pc(g.mH), P["1x2:1"]),
        row("Χ · ισοπαλία", pc(g.pD), pc(g.mD), P["1x2:Χ"]),
        row(`2 · ${esc(g.an)}`, pc(g.pA), pc(g.mA), P["1x2:2"]),
        row("Over 2.5", pc(g.o25), pc(g.mo25), P["total:over"]),
        row("Under 2.5", pc(isNum(g.o25) ? 1 - g.o25 : null), pc(isNum(g.mo25) ? 1 - g.mo25 : null), P["total:under"]),
        row("Γκολ-γκολ", pc(g.btts), "–", null),
        row("Αναμενόμενο σκορ", `${f2(g.eh)} – ${f2(g.ea)}`, "–", null),
      ];
    } else {
      const ln = g.line;   // αρνητικό = φαβορί ο γηπεδούχος
      rows = [
        row(`Νίκη ${esc(g.hn)}`, pc(g.p), pc(g.mp), P["ml:home"]),
        row(`Νίκη ${esc(g.an)}`, pc(isNum(g.p) ? 1 - g.p : null), pc(isNum(g.mp) ? 1 - g.mp : null), P["ml:away"]),
        row(`Χάντικαπ ${esc(g.hn)}`, isNum(ln) ? sg(ln) : "–", isNum(g.ms) ? sg(g.ms) : "–", P["spread:home"] || P["spread:away"]),
        row("Σύνολο πόντων", f1(g.tot), isNum(g.mt) ? g.mt : "–", P["total:over"] || P["total:under"]),
      ];
    }
    return `<div class="tbl"><table><thead><tr><th></th><th>Μοντέλο</th><th>Αγορά</th><th>Απόδ.</th><th>EV</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table></div>
      <div class="muted small">Η «αγορά» είναι η πιθανότητα από τις αποδόσεις χωρίς το περιθώριο της στοιχηματικής. ★ = θετικό EV σε αγορά με κερδοφόρο ιστορικό.</div>`;
  }

  // σύγκριση δίπλα-δίπλα· πράσινο όποια ομάδα είναι καλύτερη σε κάθε γραμμή
  compare(g, D, foot) {
    const idx = (t) => (D.standings || []).findIndex((s) => s.t === t);
    const sH = D.standings?.[idx(g.h)], sA = D.standings?.[idx(g.a)];
    const tH = (D.team_stats || []).find((s) => s.t === g.h), tA = (D.team_stats || []).find((s) => s.t === g.a);
    if (!sH && !tH) return "";
    const per = (s, k) => (s && s.gp ? s[k] / s.gp : null);
    // [ετικέτα, τιμή γηπ., τιμή φιλ., κατεύθυνση (+1 μεγαλύτερο καλύτερο, -1 μικρότερο, 0 τίποτα), μορφή]
    const R = [["Θέση", idx(g.h) + 1 || null, idx(g.a) + 1 || null, -1, (v) => (v ? v + "η" : "–")]];
    if (foot) {
      R.push(
        ["Βαθμοί", sH?.pts, sA?.pts, 1, (v) => v ?? "–"],
        ["Ν-Ι-Η", sH ? `${sH.w}-${sH.dr}-${sH.l}` : null, sA ? `${sA.w}-${sA.dr}-${sA.l}` : null, 0, (v) => v ?? "–"],
        ["Γκολ υπέρ / αγώνα", per(sH, "gf"), per(sA, "gf"), 1, f2],
        ["Γκολ κατά / αγώνα", per(sH, "ga"), per(sA, "ga"), -1, f2],
        ["Σουτ", tH?.sh, tA?.sh, 1, f1], ["Σουτ στο τέρμα", tH?.sot, tA?.sot, 1, f1],
        ["Σουτ αντιπάλου στο τέρμα", tH?.o_sot, tA?.o_sot, -1, f1],
        ["Κόρνερ", tH?.cor, tA?.cor, 1, f1], ["Κίτρινες", tH?.yel, tA?.yel, 0, f1],
        ["Over 2.5", tH?.o25, tA?.o25, 0, (v) => pc(v)], ["Γκολ-γκολ", tH?.btts, tA?.btts, 0, (v) => pc(v)],
        ["Χωρίς παθητικό", sH?.cs, sA?.cs, 1, (v) => v ?? "–"],
      );
    } else {
      R.push(
        ["Νίκες-Ήττες", sH ? `${sH.w}-${sH.l}` : null, sA ? `${sA.w}-${sA.l}` : null, 0, (v) => v ?? "–"],
        ["Εντός / Εκτός", sH?.home, sA?.away, 0, (v) => v ?? "–"],
        ["Πόντοι υπέρ", sH?.pf, sA?.pf, 1, f1], ["Πόντοι κατά", sH?.pa, sA?.pa, -1, f1],
        ["Net rating", tH?.net, tA?.net, 1, (v) => sg(v)], ["Επίθεση (ORtg)", tH?.ortg, tA?.ortg, 1, f1],
        ["Άμυνα (DRtg)", tH?.drtg, tA?.drtg, -1, f1], ["Ρυθμός", tH?.pace, tA?.pace, 0, f1],
        ["eFG%", tH?.efg, tA?.efg, 1, (v) => pc(v, 1)], ["Λάθη (TOV%)", tH?.tov, tA?.tov, -1, (v) => pc(v, 1)],
        ["Επιθ. ριμπάουντ", tH?.orb, tA?.orb, 1, (v) => pc(v, 1)], ["3P%", tH?.p3, tA?.p3, 1, (v) => pc(v, 1)],
        ["Σερί", sH?.streak, sA?.streak, 0, (v) => v ?? "–"],
      );
    }
    const form = foot ? [sH?.form, sA?.form] : [sH?.l10, sA?.l10];
    const cell = (v, best) => `<span class="${best ? "best" : ""}">${v}</span>`;
    const rows = R.filter(([, a, b]) => a != null || b != null).map(([l, a, b, dir, fmt]) => {
      const win = dir && isNum(a) && isNum(b) && a !== b ? ((a > b) === (dir > 0) ? "h" : "a") : "";
      return `<div class="cr">${cell(fmt(a), win === "h")}<em>${l}</em>${cell(fmt(b), win === "a")}</div>`;
    }).join("");
    return `<div class="mcmp"><div class="cr ch"><span>${esc(g.hn)}</span><em></em><span>${esc(g.an)}</span></div>${rows}
      <div class="cr"><span>${dots(form[0])}</span><em>Φόρμα</em><span>${dots(form[1])}</span></div></div>`;
  }

  name(D, t) { return D.teams?.[t]?.n || t; }

  // τελευταίοι 5 αγώνες κάθε ομάδας (Ν/Ι/Η από τη μεριά της)
  form(g, D) {
    const col = (t, nm) => {
      const L = (D.results || []).filter((x) => x.h === t || x.a === t).slice(0, 5);
      if (!L.length) return "";
      return `<div><div class="mtl">${esc(nm)}</div>${L.map((x) => {
        const home = x.h === t, my = home ? x.hs : x.as, op = home ? x.as : x.hs;
        const res = my > op ? "W" : my < op ? "L" : "D";
        return `<div class="mrow"><span class="res ${res}">${{ W: "Ν", L: "Η", D: "Ι" }[res]}</span>
          <span>${home ? "" : "@ "}${esc(this.name(D, home ? x.a : x.h))}</span><b>${my}-${op}</b><span class="muted">${esc(shortDate(x.d))}</span></div>`;
      }).join("")}</div>`;
    };
    const a = col(g.h, g.hn), b = col(g.a, g.an);
    return a || b ? `<div class="mcols">${a}${b}</div>` : "";
  }

  h2h(g, D) {
    const L = (D.results || []).filter((x) => (x.h === g.h && x.a === g.a) || (x.h === g.a && x.a === g.h));
    if (!L.length) return `<div class="muted small">Δεν έχουν παίξει μεταξύ τους φέτος.</div>`;
    return L.map((x) => `<div class="mrow"><span class="muted">${esc(shortDate(x.d))}</span>
      <span>${esc(this.name(D, x.h))} – ${esc(this.name(D, x.a))}</span><b>${x.hs}-${x.as}</b><span></span></div>`).join("");
  }

  // μπάσκετ: οι 4 πρώτοι σκόρερ κάθε ομάδας (τουλάχιστον 3 αγώνες)
  players(g, D) {
    const col = (t, nm) => {
      const P = (D.players || []).filter((p) => p.t === t && p.gp >= 3).sort((a, b) => b.pts - a.pts).slice(0, 4);
      if (!P.length) return "";
      return `<div><div class="mtl">${esc(nm)}</div>${P.map((p) => `<div class="mrow pl"><a href="${playerUrl(D.code, p.id)}">${esc(p.n)}</a>
        <b>${f1(p.pts)}</b><span class="muted">${f1(p.reb)} ρ · ${f1(p.ast)} α</span></div>`).join("")}
        <div class="muted small">πόντοι · ριμπάουντ · ασίστ ανά αγώνα</div></div>`;
    };
    const a = col(g.h, g.hn), b = col(g.a, g.an);
    return a || b ? `<div class="mcols">${a}${b}</div>` : "";
  }
}
