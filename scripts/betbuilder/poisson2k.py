"""
poisson2k: ο αγώνας σαν επιτραπέζιο (dnd). Κάθε κατοχή είναι μια μονομαχία με ζάρια.

  1. Πλήθος κατοχών: τυχαίο, από τη μέση τιμή και τη διασπορά των κατοχών των δύο ομάδων.
  2. Για κάθε κατοχή (for loop) διαλέγεται επιθετικός (ανάλογα με το πόσο τελειώνει φάσεις) και αμυντικός (ανάλογα με τα λεπτά).
  3. Ζάρι αμυντικού:   κλέβει | κάνει φάουλ (βολές, ή συνεχίζει η επίθεση)
  4. Ζάρι επιθετικού:  λάθος | σουτ για 2 | σουτ για 3. Αν μπει, αλλάζει η κατοχή (και ζάρι για την ασίστ).
  5. Αν δεν μπει, ζάρι για το ριμπάουντ: επιθετικό -> νέα προσπάθεια, αμυντικό -> αλλάζει η κατοχή.

Όλες οι πιθανότητες είναι μέσες τιμές των παικτών από προηγούμενα ματς, τραβηγμένες προς τον μέσο όρο της λίγκας όταν
το δείγμα είναι μικρό. Τα N ματς παίζονται παράλληλα (numpy): το for τρέχει στις κατοχές.

    python scripts/betbuilder/poisson2k.py --backtest 25
"""
import argparse

import numpy as np
import pandas as pd

RAWC = ["FieldGoalsMade2", "FieldGoalsAttempted2", "fg3", "FieldGoalsAttempted3", "FreeThrowsMade", "FreeThrowsAttempted",
        "OffensiveRebounds", "DefensiveRebounds", "ast", "Steals", "Turnovers", "FoulsCommited", "min"]
C = ["m2", "a2", "m3", "a3", "ftm", "fta", "orb", "drb", "ast", "stl", "tov", "pf", "min"]


class League:
    """Μέσες τιμές λίγκας, ομάδων και παικτών με ό,τι προηγείται της `day`."""

    def __init__(self, box, day="9999"):
        b = box[box.date < day].rename(columns=dict(zip(RAWC, C)))
        self.byp = {p: x for p, x in b.groupby("pid")}
        self.team = b.drop_duplicates("pid", keep="last").set_index("pid").Team
        t = b.groupby(["Gamecode", "Team"])[C].sum().reset_index()
        t["poss"] = t.a2 + t.a3 + 0.44 * t.fta + t.tov - t.orb
        self.t = t = t.merge(t, on="Gamecode", suffixes=("", "_o"))
        self.t = t = t[t.Team != t.Team_o]
        S = t[C].sum()
        self.T = 240 if t["min"].median() > 220 else 200                # λεπτά ομάδας ανά αγώνα: NBA 5x48, FIBA 5x40
        self.S, self.per_min = S, S / S["min"]
        U = S.a2 + S.a3 + 0.44 * S.fta + S.tov
        self.p_stl, self.p_trip = S.stl / U, 0.44 * S.fta / U
        self.q_ft = min(1.0, 0.44 * S.fta / S.pf)                      # πόσα φάουλ καταλήγουν σε βολές
        self.fg2, self.fg3 = S.m2 / S.a2, S.m3 / S.a3
        self.p_orb, self.p_ast = S.orb / (S.orb + S.drb), S.ast / (S.m2 + S.m3)
        miss = S.a2 - S.m2 + S.a3 - S.m3 + 0.5 * (0.88 * S.fta) * (1 - S.ftm / S.fta)
        self.credit = min(1.0, (S.orb + S.drb) / miss)                 # τα υπόλοιπα είναι «ομαδικά» (άουτ), χωρίς παίκτη
        h = b[b.Team == b.homecode][["m2", "a2", "m3", "a3"]].sum()
        a = b[b.Team != b.homecode][["m2", "a2", "m3", "a3"]].sum()
        self.home = np.sqrt(((h.m2 + 1.5 * h.m3) / (h.a2 + h.a3)) / ((a.m2 + 1.5 * a.m3) / (a.a2 + a.a3)))   # έδρα στην ευστοχία

    def poss(self, team):
        x = self.t[self.t.Team == team][["poss", "poss_o"]].mean(axis=1)
        return x.mean(), x.var()

    def defense(self, team, K=8):
        """πόσο αλλάζει η ευστοχία των αντιπάλων (1 = μέση άμυνα), με K «μέσα» ματς για απόσβεση."""
        x = self.t[self.t.Team == team]
        w = len(x) / (len(x) + K)
        return 1 + w * (x.m2_o.sum() / x.a2_o.sum() / self.fg2 - 1), 1 + 0.5 * w * (x.m3_o.sum() / x.a3_o.sum() / self.fg3 - 1)


def DAYS(L):
    if not hasattr(L, "_days"):
        L._days = pd.concat(L.byp.values())[["Gamecode", "date"]].drop_duplicates("Gamecode")
    return L._days


class Side:
    """Οι διαθέσιμοι παίκτες μιας ομάδας, σαν φύλλα χαρακτήρων."""

    def __init__(self, L, team, out, B=None):
        """B: Bayes (bayes2k.Prior) με ισχύ prior ανά στατιστικό και λήθη· None: σταθερή απόσβεση."""
        P = [p for p in L.team[L.team == team].index if p not in out and len(L.byp[p]) >= 3]
        m = np.array([0.5 * L.byp[p]["min"].tail(10).mean() + 0.5 * L.byp[p]["min"].tail(5).mean() for p in P])
        rec = np.array([L.byp[p].date.iloc[-1] for p in P])
        last = sorted(L.t[L.t.Team == team].merge(DAYS(L), on="Gamecode").date)[-8:]
        k = np.isin(rec, last) & (m >= 6)
        order = [i for i in np.argsort(-m) if k[i]][:11]
        self.pid, m = [P[i] for i in order], m[order]
        for _ in range(20):                                            # μοίρασμα των λεπτών της ομάδας, έως 38/48 ο καθένας
            m = np.minimum(38 / 48 * L.T / 5, m * L.T / m.sum())
        X = np.array([B.seen(L.byp[p]) if B else L.byp[p][C].sum().to_numpy(float) for p in self.pid])
        pr = L.per_min[C].to_numpy()
        K = B.K if B else 150.0                                                       # λεπτά «μέσου παίκτη» για απόσβεση
        r = (X + K * pr) / (X[:, [-1]] + K)                             # ανά λεπτό
        d = dict(zip(C, r.T))
        U = d["a2"] + d["a3"] + 0.44 * d["fta"] + d["tov"]
        self.team, self.min = team, m
        self.w_att, self.w_def = U * m, m
        self.w_ast, self.w_orb, self.w_drb = d["ast"] * m, d["orb"] * m, d["drb"] * m
        self.trip = 0.44 * d["fta"] / U / L.p_trip                      # πόσα φάουλ κερδίζει σε σχέση με τη λίγκα
        self.tov = d["tov"] / U                                         # λάθη ανά τελείωμα φάσης (μαζί με τα κλεψίματα)
        self.p3 = d["a3"] / (d["a2"] + d["a3"])
        t = dict(zip(C, X.T))
        k2, k3, kf = B.shot if B else (120, 200, 40)
        self.n2, self.n3, self.nf = t["a2"] + k2, t["a3"] + k3, t["fta"] + kf
        self.fg2 = (t["m2"] + k2 * L.fg2) / self.n2
        self.fg3 = (t["m3"] + k3 * L.fg3) / self.n3
        self.ft = (t["ftm"] + kf * (L.S.ftm / L.S.fta if B else 0.78)) / self.nf
        self.stl = d["stl"] / L.per_min.stl                             # κλέφτης: >1 κλέβει πάνω από τον μέσο όρο
        self.pf = d["pf"] / L.per_min.pf
        self.orb_team = (self.w_orb.sum() / L.T) / L.per_min.orb
        self.drb_team = (self.w_drb.sum() / L.T) / L.per_min.drb
        self.ast_team = (self.w_ast.sum() / L.T) / L.per_min.ast


class Poisson2k:
    SK = ["pts", "reb", "ast", "fg3", "stl", "tov"]

    def __init__(self, L, n=6000, seed=0):
        self.L, self.n, self.rng = L, n, np.random.default_rng(seed)

    def pick(self, W):
        """διαλέγει παίκτη ανά ματς με βάρη W (N x παίκτες)."""
        c = W.cumsum(1)
        return (self.rng.random((len(W), 1)) * c[:, -1:] > c).sum(1).clip(0, W.shape[1] - 1)

    def play(self, home, away, out=()):
        L, n, R = self.L, self.n, self.rng
        S = [Side(L, home, out), Side(L, away, out)]
        D = [L.defense(home), L.defense(away)]
        # η μέρα του καθενός: τα λεπτά/ρόλος κουνιούνται από ματς σε ματς
        day = [np.exp(R.normal(0, 0.25, (n, len(s.pid)))) for s in S]
        W = [{k: getattr(s, k) * d for k in ("w_att", "w_def", "w_ast", "w_orb", "w_drb")} for s, d in zip(S, day)]
        box = [{k: np.zeros((n, len(s.pid)), np.int16) for k in self.SK} for s in S]
        (m1, v1), (m2, v2) = L.poss(home), L.poss(away)
        lg = L.t.poss.mean()
        N = np.rint(R.normal(m1 + m2 - lg, np.sqrt((v1 + v2) / 2), n)).clip(75, 135).astype(int)
        for k in range(N.max()):
            for a in (0, 1):
                self.possession(np.flatnonzero(N > k), S[a], S[1 - a], W[a], W[1 - a], box[a], box[1 - a], D[1 - a],
                                L.home if a == 0 else 1 / L.home)
        for _ in range(4):                                             # παρατάσεις: 11 κατοχές
            tie = np.flatnonzero(box[0]["pts"].sum(1) == box[1]["pts"].sum(1))
            for _ in range(11 if len(tie) else 0):
                for a in (0, 1):
                    self.possession(tie, S[a], S[1 - a], W[a], W[1 - a], box[a], box[1 - a], D[1 - a], L.home if a == 0 else 1 / L.home)
        return S, box

    def possession(self, g, A, B, WA, WB, xa, xb, dfn, hm):
        """μία κατοχή για τα ματς g· όσα κρατούν την μπάλα (φάουλ, επιθετικό ριμπάουντ) ξαναπαίζουν."""
        L, R = self.L, self.rng
        for _ in range(12):
            if not len(g):
                return
            i, j = self.pick(WA["w_att"][g]), self.pick(WB["w_def"][g])           # επιθετικός, αμυντικός
            # --- ζάρι αμυντικού
            u = R.random(len(g))
            stl = np.minimum(0.5, L.p_stl * B.stl[j] * A.tov[i] / (L.S.tov / (L.S.a2 + L.S.a3 + .44 * L.S.fta + L.S.tov)))
            foul = np.minimum(0.6, L.p_trip / L.q_ft * B.pf[j] * A.trip[i])
            # τα φάουλ χωρίς βολές ξαναπαίζουν τη φάση, άρα οι πιθανότητες διαιρούνται με το ίδιο βάρος
            z = 1 / (1 + foul * (1 - L.q_ft))
            s, f = u < stl * z, (u >= stl * z) & (u < (stl + foul) * z)
            np.add.at(xb["stl"], (g[s], j[s]), 1), np.add.at(xa["tov"], (g[s], i[s]), 1)
            ft = f & (R.random(len(g)) < L.q_ft)
            made = R.binomial(2, A.ft[i[ft]])
            np.add.at(xa["pts"], (g[ft], i[ft]), made)
            again = f & ~ft
            missft = np.zeros(len(g), bool)
            missft[np.flatnonzero(ft)] = (made < 2) & (R.random(ft.sum()) < 0.5)      # η τελευταία βολή άστοχη
            # --- ζάρι επιθετικού
            c = ~s & ~f
            rest = np.maximum(0.3, 1 - stl - foul * L.q_ft)
            tov = c & (R.random(len(g)) < np.maximum(0, A.tov[i] - stl) / rest)
            np.add.at(xa["tov"], (g[tov], i[tov]), 1)
            c &= ~tov
            three = R.random(len(g)) < A.p3[i]
            p = np.where(three, A.fg3[i] * dfn[1], A.fg2[i] * dfn[0]) * hm
            hit = c & (R.random(len(g)) < p)
            np.add.at(xa["pts"], (g[hit], i[hit]), np.where(three[hit], 3, 2))
            t = hit & three
            np.add.at(xa["fg3"], (g[t], i[t]), 1)
            h = np.flatnonzero(hit)
            if len(h):
                w = WA["w_ast"][g[h]].copy()
                w[np.arange(len(h)), i[h]] = 0                                        # όχι ασίστ στον εαυτό του
                y = R.random(len(h)) < min(0.9, L.p_ast * A.ast_team)
                np.add.at(xa["ast"], (g[h[y]], self.pick(w)[y]), 1)
            # --- ζάρι ριμπάουντ
            r = np.flatnonzero((c & ~hit) | missft)
            o, d = L.p_orb * A.orb_team, (1 - L.p_orb) * B.drb_team
            off = R.random(len(r)) < o / (o + d)
            cr = R.random(len(r)) < L.credit
            q = r[off & cr]                                  # άουτ -> μπάλα στην άμυνα, χωρίς ριμπάουντ σε παίκτη
            if len(q):
                np.add.at(xa["reb"], (g[q], self.pick(WA["w_orb"][g[q]])), 1)
            q2 = r[~off & cr]
            if len(q2):
                np.add.at(xb["reb"], (g[q2], self.pick(WB["w_drb"][g[q2]])), 1)
            again[q] = True
            g = g[again]

    def summary(self, home, away, names, out=()):
        S, box = self.play(home, away, out)
        h, a = (b["pts"].sum(1).astype(int) for b in box)
        pl = [{"pid": p, "n": names[p], "t": s.team, **{k: round(float(b[k][:, i].mean()), 1) for k in ("pts", "reb", "ast", "fg3")}}
              for s, b in zip(S, box) for i, p in enumerate(s.pid)]
        q = lambda x: [int(v) for v in np.percentile(x, [10, 90])]
        return {"p": round(float((h > a).mean()), 3), "h": round(float(h.mean()), 1), "a": round(float(a.mean()), 1), "n": self.n,
                "tot": q(h + a), "margin": q(h - a), "pl": sorted(pl, key=lambda x: -x["pts"])}


def backtest(days, skip, n=1500):
    from builder import RAW, SEASON, SHRINK, Data, Projection
    D = Data()
    al = sorted(D.box.date.unique())
    od = pd.read_csv(RAW / f"NBA{SEASON}_odds.csv").dropna(subset=["ml_home", "ml_away", "spread", "total"]).drop_duplicates("gameCode").set_index("gameCode")
    R, P = [], []
    for d in al[len(al) - days - skip:len(al) - skip]:
        L, pr = League(D.box, d), Projection(D.box, d)
        M = Poisson2k(L, n)
        for g in D.games[(D.games.date == d) & D.games.played].itertuples():
            b = D.box[D.box.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid")
            out = {p for p in L.team.index if L.team[p] in (g.homecode, g.awaycode) and p not in b.index}
            S, box = M.play(g.homecode, g.awaycode, out)
            h, a = (x["pts"].sum(1).astype(int) for x in box)
            o = od.loc[g.gameCode] if g.gameCode in od.index else None
            R.append((h.mean() - a.mean(), (h - a).std(), h.mean() + a.mean(), (h + a).std(), (h > a).mean(), g.homescore - g.awayscore,
                      g.homescore + g.awayscore, *((-o.spread, o.total, (1 / o.ml_home) / (1 / o.ml_home + 1 / o.ml_away)) if o is not None else (np.nan,) * 3)))
            base = {**pr.mu(g.homecode, out), **pr.mu(g.awaycode, out)}
            for s, x in zip(S, box):
                for i, p in enumerate(s.pid):
                    if p in base:
                        for k, st in enumerate(("pts", "reb", "ast", "fg3")):
                            v = x[st][:, i]
                            P.append((st, v.mean(), v.std(), b.loc[p, st], base[p][k] * SHRINK))
    r = pd.DataFrame(R, columns=["m", "sm", "t", "st", "p", "M", "T", "km", "kt", "kp"])
    print("ματς", len(r), "· μέσο σύνολο", r.t.mean().round(1), "πραγματικό", r["T"].mean().round(1), "· διαφορά γηπ.", r.m.mean().round(1), "πραγματική", r.M.mean().round(1),
          "· σ διαφοράς", r.sm.mean().round(1), "σ συνόλου", r.st.mean().round(1))
    k = r.dropna()
    w = (k.M > 0)
    f = lambda q: (((q > .5) == w).mean().round(3), ((q - w) ** 2).mean().round(4))
    print(f"με αποδόσεις {len(k)}: νικητής/Brier  poisson2k {f(k.p)}  αγορά {f(k.kp)}")
    print(f"MAE διαφοράς: poisson2k {(k.m - k.M).abs().mean():.2f}  αγορά {(k.km - k.M).abs().mean():.2f} · MAE συνόλου: {(k.t - k['T']).abs().mean():.2f}  αγορά {(k.kt - k['T']).abs().mean():.2f}")
    q = pd.DataFrame(P, columns=["s", "mu", "sd", "y", "base"])
    print(q.groupby("s").apply(lambda x: pd.Series({"n": len(x), "μέσο": x.mu.mean(), "πραγμ.": x.y.mean(), "MAE": (x.mu - x.y).abs().mean(),
          "MAE builder": (x.base - x.y).abs().mean(), "σ": np.sqrt((x.sd ** 2).mean()), "σ πραγμ.": np.sqrt(((x.y - x.mu) ** 2).mean())}), include_groups=False).round(2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", type=int, default=25)
    ap.add_argument("--skip", type=int, default=0)
    a = ap.parse_args()
    backtest(a.backtest, a.skip)
