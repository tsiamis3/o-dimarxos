"""
Ταίριασμα των tips (OLBG, Betarades) με τους αγώνες του σάιτ.

Το Betarades γράφει τις ομάδες στα ελληνικά με κεφαλαία («ΜΠΡΑΙΤΟΝ – ΙΠΣΟΥΙΤΣ», «ΓΙΟΥΤΑ ΤΖΑΖ»), το σάιτ στα αγγλικά
(«Brighton», «Utah Jazz») ή με ελληνικά της ΕΣΑΚΕ («Ολυμπιακος»). Λύση:
  1. φωνητική μεταγραφή ελληνικών -> λατινικά (ΜΠ->b, ΝΤ->d, ΟΥ->u, Η/Ι/Υ/ΕΙ/ΟΙ->i, ...)
  2. «σκελετός» και για τα αγγλικά (ch/sh/w/y/ph/th/ck/... στην ίδια μορφή), χωρίς διπλά γράμματα
  3. ομοιότητα (difflib) ανάμεσα σε κάθε tip και ΜΟΝΟ στους αγώνες της ίδιας ημέρας (±1) και του ίδιου αθλήματος·
     κρατάμε τον καλύτερο αν ξεπερνά το κατώφλι και απέχει αρκετά από τον δεύτερο.

    TipMatcher(games).attach()   -> κάθε g αποκτά g["tips"] = [ {src, sel, odds, ...}, ... ]
"""
import json
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TIPS = ROOT / "data" / "football" / "tips"
FOOT = {"E0", "SP1", "I1", "D1", "F1", "G1"}
BOOKS = {"stoiximan", "novibet", "superbet", "bet365", "pamestoixima.gr", "pamestoixima", "bwin", "winmasters", "elabet",
         "efbet", "interwetten", "betsson", "fonbet", "netbet", "sportingbet", "betshop", "playmobile", "sportaza", "betano"}

GR2 = [("ΜΠ", "b"), ("ΝΤ", "d"), ("ΓΚ", "g"), ("ΓΓ", "g"), ("ΟΥ", "u"), ("ΤΣ", "ts"), ("ΤΖ", "dz"), ("ΑΙ", "e"),
       ("ΕΙ", "i"), ("ΟΙ", "i"), ("ΥΙ", "i"), ("ΑΥ", "av"), ("ΕΥ", "ev")]
GR1 = dict(zip("ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ", ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o",
                                            "p", "r", "s", "t", "i", "f", "h", "ps", "o"]))
EN = [("ch", "ts"), ("sh", "s"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("w", "u"), ("y", "i"), ("j", "dz"), ("q", "k"),
      ("oo", "u"), ("ee", "i"), ("ou", "u"), ("ai", "e"), ("ei", "i"), ("th", "t"), ("h", ""), ("x", "ks")]
# λίγα ονόματα που η μεταγραφή δεν τα πιάνει
ALIAS = {"man united": "mantsester giunaitent", "man utd": "mantsester giunaitent", "man city": "mantsester siti",
         "nott m forest": "notingam forest", "nottm forest": "notingam forest", "ath madrid": "atletiko madritis",
         "real madrid": "real madritis", "ath bilbao": "atletik bilbao", "inter": "inter", "milan": "milan",
         "m gladbach": "menxengklant", "ein frankfurt": "aintraxt frankfurt", "bayern munich": "bagern monaxou",
         "psg": "pari sen zermen", "paris sg": "pari sen zermen", "olympiakos": "olimpiakos", "olympiacos": "olimpiakos"}


def strip_acc(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if unicodedata.category(c) != "Mn")


def skeleton(name):
    """Κοινή φωνητική μορφή για ελληνικά και αγγλικά ονόματα."""
    s = strip_acc(name).strip()
    low = re.sub(r"[^a-z0-9α-ω ]", " ", s.lower())
    low = ALIAS.get(" ".join(low.split()), low)
    if re.search(r"[α-ω]", low):                         # ελληνικά
        u = low.upper()
        for a, b in GR2:
            u = u.replace(a, b)
        low = "".join(GR1.get(c, c.lower()) for c in u)
        low = low.replace("θ", "th")
    for a, b in EN:
        low = low.replace(a, b)
    low = re.sub(r"(.)\1+", r"\1", low)                  # διπλά γράμματα
    return " ".join(low.split())


def sim(a, b):
    x, y = skeleton(a), skeleton(b)
    if not x or not y:
        return 0.0
    full = SequenceMatcher(None, x, y).ratio()
    # μία λέξη αρκεί αν είναι χαρακτηριστική (π.χ. «Vallecano» ~ «ΡΑΓΙΟ ΒΑΓΙΕΚΑΝΟ», «Jazz» ~ «ΓΙΟΥΤΑ ΤΖΑΖ»)
    words = max((SequenceMatcher(None, p, q).ratio() for p in x.split() for q in y.split() if len(p) > 3 and len(q) > 3),
                default=0)
    return max(full, 0.9 * words)


class TipMatcher:
    def __init__(self, games):
        self.games = games

    @staticmethod
    def _sport(t):
        u, lg = str(t.get("url", "")), str(t.get("league", ""))
        if "nba" in u or lg in ("NBA",):
            return "NBA"
        if "basket" in u or "euroleague" in lg.lower() or "eurocup" in lg.lower():
            return "basket"
        if "podosfairo" in u or lg in ("Ποδόσφαιρο", "Πρέμιερ Λιγκ", "Stoiximan Super League") or "football" in u.lower():
            return "football"
        return None                                       # value-bets: οτιδήποτε

    def _cands(self, t):
        ko = str(t.get("kickoff", ""))[:10]
        if not ko:
            return []
        d0 = date.fromisoformat(ko)
        days = {(d0 + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}
        sp = self._sport(t)
        out = []
        for g in self.games:
            if g["d"] not in days:
                continue
            foot = g["lg"] in FOOT
            if sp == "football" and not foot or sp in ("basket", "NBA") and foot or sp == "NBA" and g["lg"] != "NBA":
                continue
            out.append(g)
        return out

    def match(self, t):
        if not isinstance(t.get("home"), str) or not isinstance(t.get("away"), str):
            return None
        best = []
        for g in self._cands(t):
            s = (sim(t["home"], g["hn"]) + sim(t["away"], g["an"])) / 2
            best.append((s, g))
        best.sort(key=lambda z: -z[0])
        if best and best[0][0] >= 0.62 and (len(best) == 1 or best[0][0] - best[1][0] >= 0.08):
            return best[0][1]
        return None

    # ------------------------------------------------------------------ όλα τα tips
    @staticmethod
    def load():
        items = []
        o = TIPS / "olbg.csv"
        if o.exists():
            d = pd.read_csv(o).sort_values("fetched_at").drop_duplicates("event_id", keep="last")
            items += d.to_dict("records")
        b = TIPS / "betarades.csv"
        if b.exists():
            items += pd.read_csv(b).to_dict("records")
        return items

    @staticmethod
    def compact(t):
        num = lambda v: None if v is None or v != v else round(float(v), 2)
        if t["source"] == "olbg":
            return {"src": "olbg", "sel": t["selection"], "mk": "winner", "n": int(t["win_tips"]), "N": int(t["total_tips"])}
        sel = str(t["selection"])
        one = {"άσσος": "Άσσος (νίκη γηπεδούχου)", "1": "Άσσος (νίκη γηπεδούχου)", "διπλό": "Διπλό (νίκη φιλοξενούμενου)",
               "2": "Διπλό (νίκη φιλοξενούμενου)", "χ": "Ισοπαλία", "x": "Ισοπαλία", "ισοπαλία": "Ισοπαλία"}
        if sel.strip().lower() in one:
            sel, mk = one[sel.strip().lower()], "winner"
        else:
            mk = "winner" if any(sim(sel, x) > 0.8 for x in (t.get("home") or "", t.get("away") or "")) else "other"
        return {"src": "betarades", "sel": sel, "mk": mk, "odds": num(t.get("odds")), "bk": t["bookmaker"] if str(t.get("bookmaker")).lower() in BOOKS else None,
                "stake": num(t.get("stake")), "pl": num(t.get("profit"))}

    def attach(self):
        n = 0
        for g in self.games:
            g["tips"] = []
        for t in self.load():
            if t.get("source") == "olbg" and not (t.get("total_tips") == t.get("total_tips") and t.get("total_tips")):
                continue
            g = self.match(t)
            if g is not None:
                g["tips"].append(self.compact(t))
                n += 1
        return n


if __name__ == "__main__":
    h = json.loads((ROOT / "site" / "data" / "home.json").read_text())
    tm = TipMatcher(h["games"])
    for t in tm.load():
        if t["source"] == "betarades":
            g = tm.match(t)
            if g or str(t.get("kickoff", ""))[:10] >= min(x["d"] for x in h["games"]):
                print(f"{str(t.get('home'))[:22]:22s} – {str(t.get('away'))[:22]:22s} -> {(g['hn'] + ' – ' + g['an']) if g else '—'}")
