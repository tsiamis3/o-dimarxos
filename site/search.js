/* =============================================================================
   o-dimarxos · αναζήτηση ομάδας / παίκτη στην κορυφή κάθε σελίδας.
   Ευρετήριο: data/search.json (scripts/profiles.py), φορτώνεται μόλις πατηθεί το πεδίο.
   Βρίσκει και με ελληνικά («Σλούκας», «Γιόκιτς», «Λέικερς») και με μικρά λάθη: κοινή φωνητική μορφή + ομοιότητα.
   ============================================================================= */
"use strict";
const teamUrl = (lg, t) => `team.html?l=${encodeURIComponent(lg)}&t=${encodeURIComponent(t)}`;
const playerUrl = (lg, p) => `player.html?l=${encodeURIComponent(lg)}&p=${encodeURIComponent(p)}`;

class Phonetic {
  static GR2 = [["μπ", "b"], ["ντ", "d"], ["γκ", "g"], ["γγ", "g"], ["ου", "u"], ["τσ", "ts"], ["τζ", "j"], ["αι", "e"], ["ει", "i"], ["οι", "i"], ["υι", "i"], ["αυ", "av"], ["ευ", "ev"]];
  static GR1 = Object.fromEntries([..."αβγδεζηθικλμνξοπρσςτυφχψω"].map((c, i) => [c, ["a", "v", "g", "d", "e", "z", "i", "t", "i", "k", "l", "m", "n", "ks", "o", "p", "r", "s", "s", "t", "i", "f", "h", "ps", "o"][i]]));
  static EN = [["tch", "ts"], ["ch", "ts"], ["sh", "s"], ["ph", "f"], ["th", "t"], ["ck", "k"], ["mp", "b"], ["nt", "d"], ["nd", "d"], ["ou", "u"], ["oo", "u"], ["ee", "i"], ["ea", "i"], ["ay", "ei"],
    ["ai", "ei"], ["ce", "se"], ["ci", "si"], ["cy", "si"], ["c", "k"], ["w", "u"], ["y", "i"], ["q", "k"], ["x", "ks"]];
  static plain(s) { return String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ø/g, "o").replace(/ı/g, "i").replace(/[^a-zα-ω0-9 ]/g, " ").replace(/ +/g, " ").trim(); }
  static isGreek(s) { return /[α-ω]/.test(s); }
  /** κοινή μορφή για ελληνικά και λατινικά ονόματα */
  static fold(name) {
    let s = String(name).toLowerCase();
    // σλαβικά: πριν χαθούν οι τόνοι, και κατάληξη -ic / -vic όπως ακούγεται
    s = this.plain(s.replace(/[ćč]/g, "ts").replace(/š/g, "s").replace(/ž/g, "z").replace(/đ/g, "dz").replace(/έι/g, "ei").replace(/άι/g, "ai").replace(/όι/g, "oi"));   // τονισμένο πρώτο φωνήεν: δεν είναι δίψηφο
    s = s.replace(/ic\b/g, "its").replace(/ij/g, "i").replace(/\bj(?=o[kv]|u[rs])/g, "gi");
    if (this.isGreek(s)) { for (const [a, b] of this.GR2) s = s.split(a).join(b); s = [...s].map((c) => this.GR1[c] || c).join(""); }
    else for (const [a, b] of this.EN) s = s.split(a).join(b);
    return s.replace(/(.)\1+/g, "$1");
  }
  /** μόνο σύμφωνα, σε χονδρικές κλάσεις */
  static bones(f) { return f.replace(/[aeiou]/g, "").replace(/j/g, "ts").replace(/z/g, "s").replace(/v/g, "f").replace(/h/g, "").replace(/(.)\1+/g, "$1"); }
  static sim(a, b) {           // 1 − απόσταση επεξεργασίας / μήκος
    if (!a || !b) return 0;
    let p = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const q = [i];
      for (let j = 1; j <= b.length; j++) q[j] = Math.min(p[j] + 1, q[j - 1] + 1, p[j - 1] + (a[i - 1] !== b[j - 1]));
      p = q;
    }
    return 1 - p[b.length] / Math.max(a.length, b.length);
  }
}

class SearchIndex {
  // υποκοριστικά που δεν βγαίνουν φωνητικά: [ό,τι γράφει ο χρήστης, κομμάτι του ονόματος]
  static NICK = { "παο": "panathinaikos", "οσφπ": "olympiakos", "psg": "paris sg", "λα": "los angeles", "γιουναιτεντ": "manchester united", "σιτι": "manchester city", "ερυθρος αστερας": "crvena zvezda", "σιξερς": "philadelphia", "νικς": "new york knicks" };
  // συντομευμένα ονόματα του football-data -> πλήρη
  static FULL = { "Man City": "Manchester City", "Man United": "Manchester United", "Nott'm Forest": "Nottingham Forest", "Paris SG": "Paris SG Saint Germain", "Ath Madrid": "Atletico Madrid",
    "Ath Bilbao": "Athletic Bilbao", "M'gladbach": "Borussia Monchengladbach Gladbach", "Dortmund": "Borussia Dortmund", "Ein Frankfurt": "Eintracht Frankfurt", "Sociedad": "Real Sociedad", "Betis": "Real Betis",
    "Vallecano": "Rayo Vallecano", "Santander": "Racing Santander", "La Coruna": "Deportivo La Coruna", "FC Koln": "FC Koln Cologne", "Leverkusen": "Bayer Leverkusen" };
  constructor(rows) {
    this.rows = rows.map(([type, lg, id, n, team, w]) => {
      const full = type === "t" && SearchIndex.FULL[n] ? n + " " + SearchIndex.FULL[n] : n, pl = Phonetic.plain(full), raw = pl.split(" ");
      // αγγλικό u που ακούγεται «α» (Curry, Butler): και δεύτερη μορφή της λέξης
      const words = Phonetic.fold(full).split(" ").concat(raw.filter((x) => /^[a-z]*[^aeiouq]u[^aeiou]/.test(x)).map((x) => Phonetic.fold(x.replace(/([^aeiouq])u(?=[^aeiou])/, "$1a"))));
      return { type, lg, id, n, team, w, pl, words: words.map((x) => [x, Phonetic.bones(x)]) };
    });
  }
  word(q, qb, r) {             // πόσο ταιριάζει μία λέξη του ερωτήματος στο όνομα
    let best = 0;
    for (const [w, b] of r.words) {
      let s = w === q ? 1 : w.startsWith(q) ? .95 : q.length > 2 && w.includes(q) ? .8 : 0;
      if (!s && q.length > 3) {
        // μισογραμμένη λέξη: σύγκριση με την αρχή του ονόματος
        const cut = w.slice(0, q.length + 1);
        const v = Math.max(Phonetic.sim(q, w), .97 * Phonetic.sim(q, cut)), c = qb.length > 1 ? Phonetic.sim(qb, b) : 0;
        s = .9 * (.55 * v + .45 * c);
        if (s < .6) s = 0;
      }
      if (s > best) best = s;
    }
    return best;
  }
  find(text, n = 10) {
    let q = Phonetic.plain(text); if (q.length < 2) return [];
    q = SearchIndex.NICK[q] || q;
    const isGr = Phonetic.isGreek(q), ws = Phonetic.fold(isGr ? q : text === q ? q : SearchIndex.NICK[Phonetic.plain(text)] || text).split(" ").filter(Boolean).map((x) => [x, Phonetic.bones(x)]);
    const out = [];
    for (const r of this.rows) {
      let s = 0;
      if (!isGr && (r.pl.startsWith(q) || r.pl.includes(" " + q))) s = 1.05;
      else { let sum = 0; for (const [w, b] of ws) { const x = this.word(w, b, r); if (!x) { sum = 0; break; } sum += x; } s = sum / ws.length; }
      if (s) out.push([s + (r.type === "t" ? .06 : 0) + Math.min(r.w, 40) / 500, r]);
    }
    out.sort((a, b) => b[0] - a[0]);
    const top = out.length ? out[0][0] : 0;
    return out.filter((x) => x[0] > top - (top > .95 ? .2 : .3)).slice(0, n).map((x) => x[1]);
  }
}

class SiteSearch {
  static index = null;
  static load() { return (this.index ||= getJSON("data/search.json?v=__BUILD__").then((r) => new SearchIndex(r)).catch(() => null)); }
  constructor(host, { ph = "Ομάδα ή παίκτης…", id = "srch-list", key = true } = {}) {
    this.el = document.createElement("div");
    this.el.className = "srch";
    this.el.innerHTML = `<input type="search" placeholder="${ph}" aria-label="${ph}" autocomplete="off" autocorrect="off" spellcheck="false" enterkeyhint="search"
      role="combobox" aria-expanded="false" aria-controls="${id}"><div class="sres" id="${id}" role="listbox" hidden></div>`;
    host.appendChild(this.el);
    this.inp = $("input", this.el); this.box = $(".sres", this.el); this.at = 0; this.hits = [];
    this.inp.addEventListener("focus", () => { SiteSearch.load(); if (this.inp.value) this.run(); });
    this.inp.addEventListener("input", () => this.run());
    this.inp.addEventListener("keydown", (e) => this.key(e));
    document.addEventListener("click", (e) => { if (!this.el.contains(e.target)) this.hide(); });
    if (key) document.addEventListener("keydown", (e) => { if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); this.inp.focus(); } });
  }
  hide() { this.box.hidden = true; this.inp.setAttribute("aria-expanded", "false"); }
  async run() {
    const text = this.inp.value, ix = await SiteSearch.load();
    if (text !== this.inp.value) return;
    if (text.trim().length < 2) return this.hide();
    this.hits = ix ? this.pick(ix, text) : []; this.at = 0; this.draw(ix);
  }
  draw(ix) {
    this.box.hidden = false; this.inp.setAttribute("aria-expanded", "true");
    this.box.innerHTML = this.hits.length ? this.hits.map((r, i) => `<a role="option" aria-selected="${i === this.at}" href="${this.url(r)}"><span class="si">${LEAGUES[r.lg]?.ic || ""}</span>
        <span class="sn"><b>${esc(r.n)}</b><small>${r.type === "t" ? "Ομάδα" : esc(r.team)}</small></span><span class="tag">${esc(lgName(r.lg))}</span></a>`).join("")
      : `<div class="empty">${ix ? "Δεν βρέθηκε ομάδα ή παίκτης." : "Η αναζήτηση δεν φόρτωσε."}</div>`;
  }
  pick(ix, text) { return ix.find(text); }
  url(r) { return r.type === "t" ? teamUrl(r.lg, r.id) : playerUrl(r.lg, r.id); }
  key(e) {
    if (e.key === "Escape") { this.hide(); return; }
    if (e.key === "Enter" && this.hits[this.at] && !this.box.hidden) { e.preventDefault(); location.href = this.url(this.hits[this.at]); return; }
    const d = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!d || !this.hits.length) return;
    e.preventDefault(); this.at = (this.at + d + this.hits.length) % this.hits.length; this.draw(true);
    $$("a", this.box)[this.at]?.scrollIntoView({ block: "nearest" });
  }
}
/** επιλογή δεύτερου παίκτη μπάσκετ για σύγκριση: ανοίγει την ίδια σελίδα με &vs=λίγκα:κωδικός */
class PlayerPicker extends SiteSearch {
  constructor(host, lg, id) { super(host, { ph: "Σύγκριση με παίκτη…", id: "cmp-list", key: false }); this.lg = lg; this.id = id; }
  pick(ix, text) { return ix.find(text, 60).filter((r) => r.type === "p" && LEAGUES[r.lg]?.s === "basket" && !(r.lg === this.lg && r.id === this.id)).slice(0, 8); }
  url(r) { return `${playerUrl(this.lg, this.id)}&vs=${encodeURIComponent(r.lg + ":" + r.id)}#rate`; }
}
new SiteSearch($(".top .wrap"));
