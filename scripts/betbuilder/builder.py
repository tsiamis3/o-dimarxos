"""
Bet builder ανά αγώνα NBA: 3 σενάρια απόδοσης παικτών, και ένα «διπλό της ημέρας» (2 σενάρια από διαφορετικά ματς).

  Data        box scores φέτος, πρόγραμμα, τραυματίες ESPN + χειροκίνητες διορθώσεις (data/betbuilder/overrides/<ημ/νία>.json)
  Projection  αναμενόμενη τιμή ανά παίκτη/στατιστικό (πόντοι, ριμπάουντ, ασίστ, τρίποντα): μείγμα σεζόν, τελ. 10, τελ. 5,
              με αύξηση όταν λείπουν συμπαίκτες της rotation. Κατανομή: αρνητική διωνυμική, διασπορά από τα δεδομένα.
  Joint       κοινή πιθανότητα όλων των σκελών (gaussian copula): οι συσχετίσεις (ίδιος παίκτης, συμπαίκτες, αντίπαλοι,
              διαφορά σκορ) μετρώνται στα φετινά ματς. Τα σκέλη ΔΕΝ είναι ανεξάρτητα, άρα δεν πολλαπλασιάζονται.
  Scenarios   φαβορί / μονομαχία των σταρ / ανατροπή, το καθένα με δίκαιη απόδοση γύρω στο 20-35, ώστε ΔΥΟ μαζί να
              δίνουν 500-1000 (οι αποδόσεις δύο builder στο ίδιο δελτίο πολλαπλασιάζονται).
  poisson2k   ο αγώνας παιγμένος 6000 φορές κατοχή-κατοχή με ζάρια (poisson2k.py), για το pop up του αγώνα
  Ledger      βαθμολόγηση παλιών προτάσεων: τι βγήκε και πόσα περίμενε το μοντέλο -> data/betbuilder/history.json

Οι αποδόσεις είναι ΔΙΚΑΙΕΣ (1/πιθανότητα μοντέλου), όχι τιμές στοιχηματικής.

    python scripts/betbuilder/builder.py                 # αγώνες των επόμενων 20 ωρών -> site/builders.json
    python scripts/betbuilder/builder.py --backtest 35   # έλεγχος στις τελευταίες 35 μέρες

overrides/<ημ/νία βραδιάς>.json (ημερομηνία ΗΠΑ): {"out": ["Naz Reid"], "in": ["Stephen Curry"], "notes": {"NBA|2026-12-28|MIA|CHA|fav": "κείμενο"}}
"""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy.stats import nbinom, norm

from bayes2k import Prior
from million import Engine, Page, load
from poisson2k import League

ROOT = Path(__file__).resolve().parents[2]
RAW, BB, OUT = ROOT / "data" / "raw", ROOT / "data" / "betbuilder", ROOT / "site" / "builders.json"
ATH, ET = ZoneInfo("Europe/Athens"), ZoneInfo("America/New_York")
SEASON = max(int(p.name[3:7]) for p in RAW.glob("NBA20*_box.csv.gz"))
ST = ["pts", "reb", "ast", "fg3"]
GR = {"pts": "πόντοι", "reb": "ριμπάουντ", "ast": "ασίστ", "fg3": "τρίποντα"}
LINES = {"pts": [10, 15, 20, 25, 30, 35], "reb": [4, 6, 8, 10, 12, 14], "ast": [4, 6, 8, 10, 12], "fg3": [2, 3, 4, 5]}
SD_MARGIN = 12.5
TARGET = (18, 35)                 # δίκαιη απόδοση κάθε σεναρίου
COMBO = (500, 1000)               # δίκαιη απόδοση του διπλού
MAX_LEGS, N_SIM = 8, 60_000
SHRINK = 0.97                     # τα σκέλη διαλέγονται ανάμεσα σε πολλά υποψήφια, άρα βγαίνουν λίγο αισιόδοξα (backtest)


def mins(s):
    try:
        m, sec = str(s).split(":")
        return int(m) + int(sec) / 60
    except ValueError:
        return 0.0


def flip(s):
    return " ".join(reversed(str(s).split(", ")))


class Data:
    def __init__(self, night=None):
        b = pd.read_csv(RAW / f"NBA{SEASON}_box.csv.gz")
        self.games = pd.read_csv(RAW / f"NBA{SEASON}_games.csv")
        self.games["played"] = self.games.played.astype(str).str.lower().isin(["true", "1"])
        g = self.games.rename(columns={"gameCode": "Gamecode"})
        b = b.merge(g[["Gamecode", "date", "homecode", "homescore", "awayscore"]], on="Gamecode")
        b["min"] = b.Minutes.map(mins)
        b = b.rename(columns={"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast", "FieldGoalsMade3": "fg3",
                              "Player_ID": "pid"})
        b["name"] = b.Player.map(flip)
        b["margin"] = np.where(b.Team == b.homecode, 1, -1) * (b.homescore - b.awayscore)
        self.box = b[b["min"] > 0].sort_values(["date", "Gamecode"]).reset_index(drop=True)
        self.name = self.box.drop_duplicates("pid", keep="last").set_index("pid").name
        inj = pd.read_csv(RAW / "NBA_injuries.csv")
        self.inj_at = str(inj.fetched_at.max())
        self.out, self.doubt = set(inj[inj.status == "Out"].pid), set(inj[inj.status != "Out"].pid)
        self.notes, self.checked = {}, False
        f = BB / "overrides" / f"{night}.json"
        if night and f.exists():
            o = json.loads(f.read_text(encoding="utf-8"))
            self.checked, self.notes = True, o.get("notes", {})
            for key in ("out", "in"):
                for n in o.get(key, []):
                    ids = set(self.name[self.name.str.lower() == n.lower()].index)
                    if not ids:
                        print(f"  ΠΡΟΣΟΧΗ: δεν βρέθηκε παίκτης «{n}» (overrides)")
                    self.out = self.out | ids if key == "out" else self.out - ids
                    self.doubt = self.doubt - ids

    def odds(self):
        """(ημ/νία Ελλάδας, γηπ., φιλ.) -> πιθανότητα νίκης γηπεδούχου χωρίς γκανιότα."""
        o = pd.read_csv(ROOT / "data" / "odds" / "espn_NBA.csv.gz")
        o = o[(o.state == "pre") & o.ml_h_c.notna() & o.ml_a_c.notna()].sort_values("fetched_at").drop_duplicates("eid", keep="last")
        return {(pd.Timestamp(x.start).tz_convert(ATH).strftime("%Y-%m-%d"), x.home_ab, x.away_ab):
                (1 / x.ml_h_c) / (1 / x.ml_h_c + 1 / x.ml_a_c) for x in o.itertuples()}


class Projection:
    """Αναμενόμενες τιμές με ό,τι προηγείται της `day`."""
    W = (0.45, 0.30, 0.25)
    BUMP = 0.35                   # πόσο από το μερίδιο λεπτών των απόντων περνά στους υπόλοιπους

    def __init__(self, box, day):
        self.b = box[box.date < day]
        self.byp = {p: x for p, x in self.b.groupby("pid")}
        last = self.b.drop_duplicates("pid", keep="last").set_index("pid")
        self.team = last.Team

    def roster(self, team):
        """rotation: >=5 αγώνες, >=15 λεπτά στα τελευταία 10."""
        ids = self.team[self.team == team].index
        return [p for p in ids if len(self.byp[p]) >= 5 and self.byp[p]["min"].tail(10).mean() >= 15]

    def mu(self, team, out):
        rot = self.roster(team)
        td = sorted(self.b[self.b.Team == team].Gamecode.unique())[-8:]
        # μόνο όσοι έλειπαν ΛΙΓΟ: όποιος λείπει καιρό είναι ήδη μέσα στους μέσους όρους των άλλων
        miss = sum(self.byp[p]["min"].tail(10).mean() * self.byp[p].Gamecode.isin(td).sum() / max(1, len(td))
                   for p in rot if p in out)
        k = 1 + self.BUMP * miss / max(120, 240 - miss)
        res = {}
        for p in rot:
            if p in out:
                continue
            x = self.byp[p][ST].to_numpy(float)
            res[p] = k * (self.W[0] * x.mean(0) + self.W[1] * x[-10:].mean(0) + self.W[2] * x[-5:].mean(0))
        return res


class Joint:
    """Διασπορά και συσχετίσεις από walk-forward υπόλοιπα (normal scores)."""

    def __init__(self, box, until=None):
        days = sorted(d for d in box.date.unique() if until is None or d < until)
        rows = []
        for d in days[21:]:
            pr, day = Projection(box, d), box[box.date == d]
            for (gc, team), tb in day.groupby(["Gamecode", "Team"]):
                here = set(tb.pid)
                m = pr.mu(team, {p for p in pr.roster(team) if p not in here})
                for x in tb.itertuples():
                    if x.pid in m:
                        rows.append((d, gc, team, x.pid, x.margin, *m[x.pid], x.pts, x.reb, x.ast, x.fg3))
        c = ["d", "gc", "team", "pid", "margin"] + ["m_" + s for s in ST] + ST
        self.r = r = pd.DataFrame(rows, columns=c)
        self.phi = {s: max(1.05, float((((r[s] - r["m_" + s]) ** 2).sum()) / r["m_" + s].sum())) for s in ST}
        self.bias = {s: float(r[s].sum() / r["m_" + s].sum()) for s in ST}
        rng = np.random.default_rng(0)
        for s in ST:                                   # τυχαιοποιημένο PIT -> κανονική κλίμακα
            hi, lo = self.cdf(s, r["m_" + s], r[s]), self.cdf(s, r["m_" + s], r[s] - 1)
            r["z_" + s] = norm.ppf(np.clip(lo + (hi - lo) * rng.random(len(r)), 1e-4, 1 - 1e-4))
        Z = ["z_" + s for s in ST]
        self.own = r[Z].corr().to_numpy()
        self.wm = np.array([np.corrcoef(r[z], r.margin)[0, 1] for z in Z])
        same, opp = [], []
        for _, g in r.groupby("gc"):
            z, t, p = g[Z].to_numpy(), g.team.to_numpy(), len(g)
            i, j = np.triu_indices(p, 1)
            eq = t[i] == t[j]
            same.append((z[i[eq]].T @ z[j[eq]], eq.sum()))
            opp.append((z[i[~eq]].T @ z[j[~eq]], (~eq).sum()))
        f = lambda L: (lambda M: (M + M.T) / 2)(sum(x[0] for x in L) / sum(x[1] for x in L))
        self.same, self.opp = f(same), f(opp)

    def cdf(self, s, mu, k):
        mu = np.maximum(np.asarray(mu, float), 0.05)
        return nbinom.cdf(k, mu / (self.phi[s] - 1), 1 / self.phi[s])

    def p_leg(self, s, mu, line):
        return float(1 - self.cdf(s, mu, line - 1))

    def simulate(self, keys, seed=0):
        """keys: [(pid, team, stat)] · επιστρέφει z (N x len(keys)+1), τελευταία στήλη: διαφορά υπέρ της ομάδας keys[0]."""
        n = len(keys)
        C, t0 = np.eye(n + 1), keys[0][1]
        for i, (p, t, s) in enumerate(keys):
            a = ST.index(s)
            C[i, n] = C[n, i] = self.wm[a] * (1 if t == t0 else -1)
            for j in range(i):
                q, u, v = keys[j]
                M = self.own if q == p else self.same if u == t else self.opp
                C[i, j] = C[j, i] = M[a, ST.index(v)]
        w, V = np.linalg.eigh(C)
        C = (V * np.clip(w, 1e-3, None)) @ V.T
        d = np.sqrt(np.diag(C))
        return np.random.default_rng(seed).standard_normal((N_SIM, n + 1)) @ np.linalg.cholesky(C / np.outer(d, d)).T


class Scenarios:
    KIND = {"fav": "Το φαβορί επιβάλλεται", "duel": "Μονομαχία των σταρ", "dog": "Ανατροπή"}

    def __init__(self, joint):
        self.J = joint

    def cands(self, pr, team, out, doubt):
        L = []
        for p, m in pr.mu(team, out).items():
            if p in doubt:
                continue
            h = pr.byp[p].tail(10)
            for a, s in enumerate(ST):
                mu = m[a] * self.J.bias[s] * SHRINK
                ok = [(ln, self.J.p_leg(s, mu, ln)) for ln in LINES[s]]
                ok = [x for x in ok if 0.42 <= x[1] <= 0.74]
                if not ok:
                    continue
                ln, pp = min(ok, key=lambda x: abs(x[1] - 0.57))
                star = mu / {"pts": 20, "reb": 9, "ast": 7, "fg3": 3}[s]      # πόσο «πρωταγωνιστής» είναι σε αυτό
                L.append({"pid": p, "team": team, "s": s, "line": ln, "p": pp, "mu": mu, "h10": int((h[s] >= ln).sum()),
                          "n10": len(h), "star": star})
        return sorted(L, key=lambda x: -x["star"])

    def build(self, pH, home, away, cH, cA):
        fav, dog = (home, away) if pH >= 0.5 else (away, home)
        cf, cd = (cH, cA) if fav == home else (cA, cH)
        pf = max(pH, 1 - pH)
        mix = [x for ab in zip(cf[:12], cd[:12]) for x in ab]
        plan = {"fav": (fav, pf, cf[:6] + cd[:2] + cf[6:]), "duel": (None, None, mix), "dog": (dog, 1 - pf, cd[:5] + cf[:2] + cd[5:])}
        res = []
        for k, (win, pw, pool) in plan.items():
            x = self.grow(win, pw, pool)
            if x:
                res.append({"k": k, "title": self.KIND[k], "win": win, "pw": pw, **x})
        return res

    def grow(self, win, pw, pool):
        pick, per = [], {}
        for c in pool:                                    # έως 2 σκέλη ανά παίκτη, όχι πόντοι+τρίποντα του ίδιου
            mine = per.setdefault(c["pid"], [])
            if len(mine) >= 2 or {c["s"], *mine} >= {"pts", "fg3"}:
                continue
            mine.append(c["s"]), pick.append(c)
        pick = pick[:MAX_LEGS + 3]
        if len(pick) < 4:
            return None
        z = self.J.simulate([(c["pid"], c["team"], c["s"]) for c in pick])
        ok = np.ones(len(z), bool)
        if win:
            sg = 1 if win == pick[0]["team"] else -1
            ok &= sg * z[:, -1] > norm.ppf(1 - pw)
        legs = []
        for i, c in enumerate(pick):
            new = ok & (z[:, i] > norm.ppf(1 - c["p"]))
            if new.mean() < 1 / TARGET[1]:                # θα ξεπερνούσε τον στόχο: δοκίμασε το επόμενο σκέλος
                continue
            ok = new
            legs.append(c)
            if ok.mean() <= 1 / TARGET[0] or len(legs) >= MAX_LEGS:
                break
        return {"legs": legs, "p": float(ok.mean())} if len(legs) >= 3 else None


class Night:
    def __init__(self, hours=20):
        self.now = datetime.now(ATH)
        self.us = (datetime.now(ET) - timedelta(hours=5)).strftime("%Y-%m-%d")      # αγωνιστική μέρα ΗΠΑ
        self.D, self.hours = Data(self.us), hours

    def run(self):
        D = self.D
        J, odds = Joint(D.box), D.odds()
        S, pr = Scenarios(J), Projection(D.box, "9999")
        L2, B2, E2, box2 = League(D.box), Prior("NBA", SEASON - 1), Engine(), load("NBA", SEASON)[0]
        games, missing = {}, []
        for g in D.games[~D.games.played].itertuples():
            t = datetime.fromisoformat(f"{g.date}T{g.time}").replace(tzinfo=ET).astimezone(ATH)
            if not (self.now < t <= self.now + timedelta(hours=self.hours)):
                continue
            d = t.strftime("%Y-%m-%d")
            pH = odds.get((d, g.homecode, g.awaycode))
            if pH is None:
                missing.append(f"{g.awayteam} – {g.hometeam}")
                continue
            c = [S.cands(pr, x, D.out, D.doubt) for x in (g.homecode, g.awaycode)]
            nm = {g.homecode: g.hometeam, g.awaycode: g.awayteam}
            key = f"NBA|{d}|{g.homecode}|{g.awaycode}"
            sc = [self.pack(x, nm, D.notes.get(f"{key}|{x['k']}")) for x in S.build(pH, g.homecode, g.awaycode, *c)]
            gone = [D.name[p] for x in (g.homecode, g.awaycode) for p in pr.roster(x) if p in D.out]
            # 1.000.000 παρτίδες poisson2k και Bayes -> site/p2k/, σύνοψη στο pop up
            J2 = Page.save("NBA", g, box2, L2, D.name, B2, {p for p in D.out if L2.team.get(p) in (g.homecode, g.awaycode)}, tm=t.strftime("%H:%M"), d=d, E=E2)
            games[key] = {"gc": int(g.gameCode), "tm": t.strftime("%H:%M"), "hn": g.hometeam, "an": g.awayteam, "out": gone,
                          "p2k": self.brief(J2, (g.homecode, g.awaycode)),
                          "doubt": [D.name[p] for x in (g.homecode, g.awaycode) for p in pr.roster(x) if p in D.doubt], "sc": sc}
        combo, led = self.combo(games), Ledger(D.box, D.games)
        was = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
        if was.get("night") == self.us and any(k not in games for k, _ in (was.get("combo") or {}).get("legs", [])):
            combo = was["combo"]                      # το διπλό έχει ήδη αρχίσει: δεν αλλάζει
        led.grade()
        led.add(games, combo)
        old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
        shown = {**(old.get("games", {}) if old.get("night") == self.us else {}), **games}    # όσα άρχισαν ήδη μένουν ορατά
        out = {"updated": self.now.strftime("%Y-%m-%d %H:%M"), "inj_at": D.inj_at, "checked": D.checked, "night": self.us,
               "games": shown, "combo": combo, "record": led.record(), "no_odds": missing}
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        led.save()
        return out

    @staticmethod
    def brief(J, codes):
        m, q = J["models"]["bayes"], J["models"]["bayes"]["total"]
        c = np.cumsum(q["p"])
        return {"id": f"NBA_{J['id']}", "p": m["p"], "p0": J["models"]["p2k"]["p"], "h": m["h"], "a": m["a"], "n": J["n"],
                "tot": [q["o"] + int(np.searchsorted(c, z)) for z in (.1, .9)],
                "pl": sorted([{"n": J["P"][x["pid"]]["n"], "t": codes[x["t"]], **dict(zip(("pts", "reb", "ast", "fg3"), x["mu"]))} for x in m["pl"]], key=lambda x: -x["pts"])}

    def pack(self, x, nm, note):
        legs = [{"pid": c["pid"], "n": self.D.name[c["pid"]], "t": c["team"], "s": c["s"], "line": c["line"], "p": round(c["p"], 3),
                 "mu": round(c["mu"], 1), "h": c["h10"], "of": c["n10"]} for c in x["legs"]]
        top = sorted([c for c in x["legs"] if x["win"] in (None, c["team"])], key=lambda c: -c["star"])[:2]
        who = " και ".join(dict.fromkeys(self.D.name[c["pid"]] for c in top))
        auto = {"fav": f"Κερδίζουν οι {nm.get(x['win'])} με οδηγό {who}.", "dog": f"Έκπληξη από τους {nm.get(x['win'])}, με μεγάλη βραδιά από {who}.",
                "duel": f"Ανοιχτό ματς, οι σταρ και των δύο ομάδων πιάνουν τα νούμερά τους ({who})."}[x["k"]]
        return {"k": x["k"], "title": x["title"], "win": x["win"], "wn": nm.get(x["win"]), "pw": round(x["pw"], 3) if x["pw"] else None,
                "legs": legs, "p": round(x["p"], 4), "fair": round(1 / x["p"], 1), "t": note or auto}

    def combo(self, games):
        """Δύο σενάρια από διαφορετικά ματς, γινόμενο 500-1000· προτιμά όσα επιβεβαιώνονται από τα τελευταία 10 ματς."""
        A = [(k, i, s, np.mean([l["h"] / l["of"] for l in s["legs"]])) for k, g in games.items() for i, s in enumerate(g["sc"]) if s["k"] != "dog"]
        best = None
        for i, a in enumerate(A):
            for b in A[i + 1:]:
                f = a[2]["fair"] * b[2]["fair"]
                if a[0] != b[0] and COMBO[0] <= f <= COMBO[1] and (best is None or a[3] + b[3] > best[0]):
                    best = (a[3] + b[3], a, b, f)
        return {"legs": [[best[1][0], best[1][1]], [best[2][0], best[2][1]]], "fair": round(best[3])} if best else None


class Ledger:
    F = BB / "history.json"

    def __init__(self, box, games):
        self.box, self.done = box, set(games[games.played].gameCode)
        self.h = json.loads(self.F.read_text(encoding="utf-8")) if self.F.exists() else []

    def grade(self):
        for e in self.h:
            if e.get("hit") is not None or e["gc"] not in self.done:
                continue
            b = self.box[self.box.Gamecode == e["gc"]]
            if b.empty:
                continue
            P, res = b.drop_duplicates("pid").set_index("pid"), []
            for l in e["legs"]:
                l["act"] = int(P.loc[l["pid"], l["s"]]) if l["pid"] in P.index else None      # None: δεν έπαιξε, άκυρο
                res.append(None if l["act"] is None else l["act"] >= l["line"])
            win = True if not e["win"] else bool(b[b.Team == e["win"]].margin.iloc[0] > 0)
            e["void"] = None in res
            e["hit"] = bool(win and all(x is not False for x in res))
            e["legs_hit"] = int(sum(x is True for x in res) + (win if e["win"] else 0))

    def add(self, games, combo):
        """Αποθηκεύει ό,τι δείχνει το σάιτ. Νεότερο run της ίδιας βραδιάς αντικαθιστά το προηγούμενο, μόνο πριν το τζάμπολ."""
        cb = {tuple(x) for x in (combo or {}).get("legs", [])}
        self.h = [e for e in self.h if e["key"] not in games]
        for k, g in games.items():
            for i, s in enumerate(g["sc"]):
                self.h.append({"key": k, "gc": g["gc"], "k": s["k"], "win": s["win"], "p": s["p"], "combo": (k, i) in cb, "hit": None,
                               "legs": [{x: l[x] for x in ("pid", "n", "s", "line", "p")} for l in s["legs"]]})

    def record(self):
        d = [e for e in self.h if e.get("hit") is not None and not e["void"]]
        L = [l for e in d for l in e["legs"]]
        return {"n": len(d), "won": sum(e["hit"] for e in d), "exp": round(sum(e["p"] for e in d), 2),
                "legs": len(L), "legs_won": sum(l["act"] >= l["line"] for l in L), "legs_exp": round(sum(l["p"] for l in L), 1)}

    def save(self):
        BB.mkdir(parents=True, exist_ok=True)
        self.F.write_text(json.dumps(self.h, ensure_ascii=False), encoding="utf-8")


def backtest(days, skip=0):
    """Walk-forward: παράμετροι μόνο από πριν, απόντες = όσοι δεν έπαιξαν (σαν να ξέραμε τη λίστα), νικητής από την αγορά."""
    D = Data()
    all_days = sorted(D.box.date.unique())
    test = all_days[-days - skip:len(all_days) - skip]
    J, S = Joint(D.box, test[0]), None
    S = Scenarios(J)
    print("φ", {k: round(v, 2) for k, v in J.phi.items()}, "bias", {k: round(v, 3) for k, v in J.bias.items()}, "n", len(J.r))
    print("διαφορά σκορ", J.wm.round(2), "\nίδιος\n", J.own.round(2), "\nσυμπαίκτες\n", J.same.round(2), "\nαντίπαλοι\n", J.opp.round(2))
    od = pd.read_csv(RAW / f"NBA{SEASON}_odds.csv").dropna(subset=["ml_home", "ml_away"]).drop_duplicates("gameCode", keep="first").set_index("gameCode")
    legs, sc = [], []
    for d in test:
        pr = Projection(D.box, d)
        for g in D.games[(D.games.date == d) & D.games.played].itertuples():
            if g.gameCode not in od.index:
                continue
            o, b = od.loc[g.gameCode], D.box[D.box.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid")
            pH = (1 / o.ml_home) / (1 / o.ml_home + 1 / o.ml_away)
            out = {p for t in (g.homecode, g.awaycode) for p in pr.roster(t) if p not in b.index}
            for s in S.build(pH, g.homecode, g.awaycode, *[S.cands(pr, t, out, set()) for t in (g.homecode, g.awaycode)]):
                r = [bool(b.loc[l["pid"], l["s"]] >= l["line"]) for l in s["legs"]]
                win = not s["win"] or (g.homescore > g.awayscore) == (s["win"] == g.homecode)
                sc.append((s["k"], s["p"], bool(win and all(r)), np.prod([l["p"] for l in s["legs"]]) * (s["pw"] or 1), len(r)))
                legs += [(l["s"], l["p"], x) for l, x in zip(s["legs"], r)]
    L, C = pd.DataFrame(legs, columns=["s", "p", "hit"]), pd.DataFrame(sc, columns=["k", "p", "hit", "ind", "n"])
    print("\nΣΚΕΛΗ\n", L.groupby("s").agg(n=("p", "size"), model=("p", "mean"), real=("hit", "mean")).round(3))
    print(L.groupby(pd.cut(L.p, [.4, .5, .55, .6, .65, .75]), observed=True).agg(n=("p", "size"), model=("p", "mean"), real=("hit", "mean")).round(3))
    print("\nΣΕΝΑΡΙΑ\n", C.groupby("k").agg(n=("p", "size"), legs=("n", "mean"), exp=("p", "sum"), won=("hit", "sum"), exp_indep=("ind", "sum")).round(2))
    print("σύνολο", len(C), "αναμενόμενα", round(C.p.sum(), 1), "±", round(float(np.sqrt((C.p * (1 - C.p)).sum())), 1), "πραγματικά", C.hit.sum(), "· αν ήταν ανεξάρτητα", round(C.ind.sum(), 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", type=int, default=0)
    ap.add_argument("--skip", type=int, default=0, help="backtest: άφησε έξω τις τελευταίες N μέρες")
    ap.add_argument("--hours", type=float, default=20)
    a = ap.parse_args()
    if a.backtest:
        backtest(a.backtest, a.skip)
    else:
        r = Night(a.hours).run()
        for k, g in r["games"].items():
            k2 = g.get("p2k")
            if k2:
                print(f"\npoisson2k: {g['hn']} {k2['h']} - {k2['a']} {g['an']} (νίκη γηπεδούχου {k2['p']:.0%})", end="")
            print(f"\n{g['tm']} {g['an']} – {g['hn']}  | εκτός: {', '.join(g['out']) or '-'} | αμφίβολοι: {', '.join(g['doubt']) or '-'}")
            for s in g["sc"]:
                print(f"  [{s['k']}] {s['title']} · δίκαιη {s['fair']}" + (f" · νίκη {s['wn']}" if s["win"] else ""))
                for l in s["legs"]:
                    print(f"      {l['n']} {l['line']}+ {GR[l['s']]} ({l['h']}/{l['of']}, {l['p']:.0%})")
        print("\nΔΙΠΛΟ:", r["combo"], "\nΡΕΚΟΡ:", r["record"], "\nχωρίς αποδόσεις:", r["no_odds"], "· τραυματίες ESPN:", r["inj_at"], "· overrides:", r["checked"])
        print("Για commit: site/builders.json site/p2k/ data/betbuilder/")
