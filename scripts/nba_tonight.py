"""
NBA απόψε: αποδόσεις ESPN (DraftKings) στους αγώνες της αρχικής + η «τριάδα της ημέρας» με το γιατί.

  NbaOdds      τελευταίες αποδόσεις pre-game από data/odds/espn_NBA.csv.gz (κάθε 3 ώρες), ταιριασμένες με τους
               αγώνες μας (κωδικοί ομάδων + ημερομηνία). Συμπληρώνει: mp (αγορά χωρίς γκανιότα), ms, mt, picks (EV).
  NbaTreble    3 επιλογές για τους αγώνες των επόμενων ~20 ωρών. Προτεραιότητα στα Over/Under (η μόνη αγορά NBA με
               θετικό ιστορικό του μοντέλου), μία ανά αγώνα, μεγαλύτερο EV· νικητής/χάντικαπ μόνο αν δεν υπάρχουν
               3 unders/overs με θετικό EV και μόνο χωρίς σημαντικές απουσίες (το μοντέλο δεν τις ξέρει).
               Για κάθε σκέλος: λόγοι σε απλά ελληνικά (διαφορά μοντέλου-αγοράς, κίνηση γραμμής, απουσίες, άμυνα/επίθεση).

Πιθανότητες: διαφορά πόντων ~ N(γραμμή μοντέλου, 12.5²), σύνολο ~ N(σύνολο μοντέλου, 17²) — τυπικά σφάλματα NBA.
"""
import math
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ODDS = ROOT / "data" / "odds" / "espn_NBA.csv.gz"
INJ = ROOT / "data" / "raw" / "NBA_injuries.csv"
ATH = ZoneInfo("Europe/Athens")
SD_MARGIN, SD_TOTAL = 12.5, 17.0
MAX_ODDS = 3.5


def Phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def r(x, n=2):
    return None if x is None or x != x else round(float(x), n)


class NbaOdds:
    def __init__(self):
        self.df = pd.read_csv(ODDS) if ODDS.exists() else pd.DataFrame()

    def latest(self):
        """Τελευταία pre-game εγγραφή ανά αγώνα, με τιμές «τώρα» (c) και «άνοιγμα» (o)."""
        if self.df.empty:
            return {}
        d = self.df[(self.df.state == "pre") & self.df.ml_h_c.notna()].sort_values("fetched_at")
        out = {}
        for x in d.drop_duplicates("eid", keep="last").itertuples():
            start = pd.Timestamp(x.start).tz_convert(ATH)
            out[(start.strftime("%Y-%m-%d"), x.home_ab, x.away_ab)] = x
        return out

    def attach(self, games):
        """Συμπληρώνει αγορά + picks σε αγώνες NBA χωρίς αποδόσεις. Επιστρέφει πόσους συμπλήρωσε."""
        L, n = self.latest(), 0
        for g in games:
            if g["lg"] != "NBA":
                continue
            x = L.get((g["d"], g["h"], g["a"]))
            if x is None:
                continue
            ih, ia = 1 / x.ml_h_c, 1 / x.ml_a_c
            g["mp"] = r(ih / (ih + ia), 3)
            g["ms"], g["mt"] = r(x.sp_c, 1), r(x.tot_c, 1)
            g["mko"] = {"ml": [r(x.ml_h_c), r(x.ml_a_c)], "sp": [r(x.sp_o, 1), r(x.sp_c, 1)], "tot": [r(x.tot_o, 1), r(x.tot_c, 1)],
                        "sp_odds": [r(x.sp_h_c), r(x.sp_a_c)], "tot_odds": [r(x.ov_c), r(x.un_c)], "src": "DraftKings",
                        "at": str(x.fetched_at)}
            p, line, tot = g["p"], g["line"], g["tot"]          # line: αρνητικό = φαβορί ο γηπεδούχος
            picks = []
            for side, pr, od in (("home", p, x.ml_h_c), ("away", 1 - p, x.ml_a_c)):
                picks.append({"k": "ml", "side": side, "odds": r(od), "p": r(pr, 3), "ev": r(pr * od - 1, 3)})
            if x.sp_c == x.sp_c:
                # γηπεδούχος καλύπτει αν (γηπ − φιλ) + sp > 0, όπου sp η γραμμή του γηπεδούχου (π.χ. −6.5)
                ph = 1 - Phi((line - x.sp_c) / SD_MARGIN)       # αναμενόμενη διαφορά γηπ. = −line
                for side, pr, od in (("home", ph, x.sp_h_c), ("away", 1 - ph, x.sp_a_c)):
                    picks.append({"k": "spread", "side": side, "odds": r(od), "p": r(pr, 3), "ev": r(pr * od - 1, 3)})
            if x.tot_c == x.tot_c:
                po = 1 - Phi((x.tot_c - tot) / SD_TOTAL)
                for side, pr, od in (("over", po, x.ov_c), ("under", 1 - po, x.un_c)):
                    picks.append({"k": "total", "side": side, "odds": r(od), "p": r(pr, 3), "ev": r(pr * od - 1, 3)})
            best = {}
            for q in picks:                                      # μία πλευρά ανά αγορά: η καλύτερη
                if q["k"] not in best or q["ev"] > best[q["k"]]["ev"]:
                    best[q["k"]] = q
            g["picks"] = [q for q in best.values() if q["odds"] and q["odds"] <= MAX_ODDS + 1]
            n += 1
        return n


class NbaTreble:
    def __init__(self, games, dash):
        self.games = [g for g in games if g["lg"] == "NBA" and g.get("mko")]
        self.D = dash or {}
        inj = pd.read_csv(INJ) if INJ.exists() else pd.DataFrame(columns=["player", "team", "status"])
        self.out = inj[inj.status == "Out"]

    def _key_out(self, team):
        """Απόντες ανάμεσα στους 6 κορυφαίους σκόρερ της ομάδας."""
        P = sorted([p for p in self.D.get("players", []) if p["t"] == team and p["gp"] >= 3], key=lambda p: -p["pts"])[:6]
        names = set(self.out[self.out.team == team].player)
        return [(p["n"], p["pts"]) for p in P if p["n"] in names]

    def _team(self, t):
        st = {s["t"]: (i + 1, s) for i, s in enumerate(self.D.get("standings", []))}
        return st.get(t, (None, {}))

    def reasons(self, g, q):
        hn, an, m = g["hn"], g["an"], g["mko"]
        R = []
        if q["k"] == "total":
            d = g["tot"] - g["mt"]
            R.append(f"Το μοντέλο περιμένει {g['tot']:.0f} πόντους συνολικά, η αγορά έχει γραμμή {g['mt']}: "
                     f"{abs(d):.1f} πόντοι {'κάτω' if d < 0 else 'πάνω'}.")
            o, c = m["tot"]
            if o is not None and c is not None and o != c:
                R.append(f"Η γραμμή άνοιξε στο {o} και είναι τώρα στο {c}" +
                         (" — κινήθηκε προς την αντίθετη μεριά, άρα παίρνουμε καλύτερη τιμή από το άνοιγμα."
                          if (c > o) == (q["side"] == "under") else " — κινήθηκε προς τη μεριά μας (την ίδια γνώμη έχει και η αγορά)."))
            for t, nm in ((g["h"], hn), (g["a"], an)):
                pos, s = self._team(t)
                if s:
                    R.append(f"{nm}: {s['pf']:.1f} πόντοι υπέρ και {s['pa']:.1f} κατά ανά αγώνα ({pos}η θέση).")
        else:
            who = hn if q["side"] == "home" else an
            pm = q["p"]
            R.append(f"Το μοντέλο δίνει {round(100 * pm)}% στη {who}, η απόδοση {q['odds']:.2f} «λέει» {round(100 / q['odds'])}%.")
            R.append(f"Αναμενόμενη διαφορά κατά το μοντέλο: {abs(g['line']):.1f} πόντοι υπέρ "
                     f"{hn if g['line'] < 0 else an}· γραμμή αγοράς {m['sp'][1]} για τη {hn}.")
        for t, nm in ((g["h"], hn), (g["a"], an)):
            ko = self._key_out(t)
            if ko:
                R.append(f"Εκτός {nm}: " + ", ".join(f"{n} ({p:.1f} π.)" for n, p in ko) +
                         (" — λιγότεροι βασικοί σκόρερ συνήθως σημαίνουν λιγότερους πόντους." if q["k"] == "total" and q["side"] == "under"
                          else " — το μοντέλο ΔΕΝ το ξέρει, η αγορά ναι."))
        R.append(f"Πιθανότητα κατά το μοντέλο {round(100 * q['p'])}%, EV {q['ev'] * 100:+.1f}% (αποδόσεις {m['src']}).")
        return R

    def build(self, now=None):
        now = now or datetime.now(ATH)
        lo, hi = now.strftime("%Y-%m-%d %H:%M"), (now + timedelta(hours=20)).strftime("%Y-%m-%d %H:%M")
        G = [g for g in self.games if g.get("tm") and lo <= f"{g['d']} {g['tm']}" <= hi]
        cand = []
        for g in G:
            injured = self._key_out(g["h"]) or self._key_out(g["a"])
            for q in g.get("picks", []):
                if q["ev"] <= 0 or q["odds"] > MAX_ODDS:
                    continue
                if injured and (q["k"] != "total" or q["side"] == "over"):
                    continue                                     # απουσίες: το μοντέλο δεν τις ξέρει· μόνο under επιτρέπεται
                cand.append((q["k"] == "total", q["ev"], g, q))
        cand.sort(key=lambda z: (-z[0], -z[1]))
        legs, used = [], set()
        for _, _, g, q in cand:
            if id(g) in used:
                continue
            used.add(id(g))
            legs.append({"lg": g["lg"], "d": g["d"], "tm": g["tm"], "h": g["h"], "a": g["a"], "hn": g["hn"], "an": g["an"],
                         "k": q["k"], "side": q["side"], "odds": q["odds"], "p": q["p"], "ev": q["ev"],
                         "line": g["mt"] if q["k"] == "total" else (g["ms"] if q["side"] == "home" else -g["ms"]),
                         "why": self.reasons(g, q)})
            if len(legs) == 3:
                break
        if not legs:
            return None
        odds = math.prod(l["odds"] for l in legs)
        pm = math.prod(l["p"] for l in legs)
        return {"legs": legs, "odds": round(odds, 2), "p": round(pm, 3), "pi": round(1 / odds, 3),
                "at": max(g["mko"]["at"] for g in G), "n_games": len(G)}
