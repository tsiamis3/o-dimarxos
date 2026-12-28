"""
poisson2kBayes: ίδιο παιχνίδι με το poisson2k, αλλά οι πιθανότητες κάθε παίκτη είναι κατανομές που μαθαίνουν.

  Prior      κάθε παίκτης ξεκινά σαν «τζενερικ» παίκτης της λίγκας:
               ρυθμοί ανά λεπτό (σουτ, ριμπάουντ, ασίστ, κλεψίματα, λάθη, φάουλ)  Gamma(μ·K, K)   K σε λεπτά
               ευστοχία (δίποντο, τρίποντο, βολή)                                 Beta(p·K, (1-p)·K)  K σε σουτ
             Το K (πόσο δύσκολα πείθεται) δεν μπαίνει με το χέρι: το βγάζει η περσινή σεζόν (empirical Bayes, ML).
  Από ματς   posterior = prior + ό,τι έκανε ο παίκτης. Παλιά ματς ξεθωριάζουν με συντελεστή λ ανά ματς (από πέρσι).
  Στο ματς   κάθε σουτ, ριμπάουντ, ασίστ της προσομοίωσης ενημερώνει την posterior (κάλπη Pólya): όποιος βάζει, σουτάρει
             λίγο πιο συχνά και πιο εύστοχα στη συνέχεια. Η συγκέντρωση της Dirichlet για τις επιλογές βγαίνει από το πόσο
             κουνιέται πραγματικά το μερίδιο ενός παίκτη από ματς σε ματς.

Αποτέλεσμα (28/12/2026, log-score παικτών, μικρότερο = καλύτερο):
  GBL 49 ματς:   poisson2k 1.9941 | Bayes 1.9523 | Bayes χωρίς ενημέρωση στο ματς 1.9561
  NBA 389 ματς:  poisson2k 2.1313 | Bayes 2.0990 | Bayes χωρίς ενημέρωση στο ματς 2.1049
  Στον νικητή δεν υπάρχει διαφορά (Brier GBL 0.226/0.226, NBA 0.231/0.232).

    python scripts/betbuilder/bayes2k.py --league GBL      # σύγκριση poisson2k / Bayes / Bayes χωρίς ενημέρωση στο ματς
"""
import argparse

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.special import betaln, gammaln

from million import KT, NS, Engine, load, mean
from poisson2k import C, League

RATE = [c for c in C if c not in ("m2", "m3", "ftm", "min")]


class Prior:
    """Όλα τα υπερπαραμετρικά μιας λίγκας, μόνο από την περσινή σεζόν."""

    def __init__(self, league, season=2025, lam=None):
        self.box, self.G = load(league, season)
        L = self.L = League(self.box)
        T = pd.DataFrame({p: x[C].sum() for p, x in L.byp.items() if len(x) >= 3}).T
        self.K = np.full(len(C), 150.0)
        for i, c in enumerate(C):
            if c in RATE:                                             # Gamma-Poisson: x ~ NB
                x, m, mu = T[c].to_numpy(), T["min"].to_numpy(), L.per_min[c]
                f = lambda lk: -np.sum(gammaln(x + mu * np.exp(lk)) - gammaln(mu * np.exp(lk)) + mu * np.exp(lk) * (lk - np.log(np.exp(lk) + m))
                                       - x * np.log(np.exp(lk) + m))
                self.K[i] = np.exp(minimize_scalar(f, bounds=(np.log(5), np.log(3000)), method="bounded").x)
        # τα λεπτά και τα εύστοχα δεν είναι ρυθμοί: κρατούν ουδέτερη απόσβεση
        S = []
        for m, a in (("m2", "a2"), ("m3", "a3"), ("ftm", "fta")):     # Beta-Binomial
            y, n, p = T[m].to_numpy(), T[a].to_numpy(), L.S[m] / L.S[a]
            f = lambda lk: -np.sum(betaln(y + p * np.exp(lk), n - y + (1 - p) * np.exp(lk)) - betaln(p * np.exp(lk), (1 - p) * np.exp(lk)))
            S.append(float(np.exp(minimize_scalar(f, bounds=(np.log(5), np.log(3000)), method="bounded").x)))
        self.shot, self.conc = S, self.concentration()
        self.lam = 1.0
        self.lam = lam or self.forget()

    def concentration(self):
        """Dirichlet-multinomial με ροπές: πόσο κουνιέται το μερίδιο του παίκτη στην ομάδα του."""
        b = self.box.rename(columns={"OffensiveRebounds": "orb", "DefensiveRebounds": "drb"})
        b = b.assign(att=b.FieldGoalsAttempted2 + b.FieldGoalsAttempted3 + .44 * b.FreeThrowsAttempted + b.Turnovers)
        r = []
        for c in ("att", None, "ast", "orb", "drb"):
            if c is None:
                r.append(1.0)                                         # αμυντικός: δεν ενημερώνεται
                continue
            n = b.groupby(["Gamecode", "Team"])[c].transform("sum")
            # αναμενόμενο μερίδιο: ρυθμός παίκτη x μέσα λεπτά, κανονικοποιημένο στους παρόντες
            w = b.groupby("pid")[c].transform("mean")
            p = w / w.groupby([b.Gamecode, b.Team]).transform("sum")
            v, bi = ((b[c] - n * p) ** 2).sum(), (n * p * (1 - p)).sum()
            f = lambda k: ((n * p * (1 - p) * (k + n) / (k + 1)).sum() - v) ** 2 / bi
            r.append(float(np.exp(minimize_scalar(lambda q: f(np.exp(q)), bounds=(np.log(3), np.log(2000)), method="bounded").x)))
        return r

    def seen(self, x):
        """τι έχει δει η posterior: άθροισμα με λήθη λ^(ματς πριν)"""
        w = self.lam ** np.arange(len(x) - 1, -1, -1)
        return (x[C].to_numpy(float) * w[:, None]).sum(0)

    def forget(self):
        """λ που προβλέπει καλύτερα τους πόντους ανά λεπτό του επόμενου ματς, πέρσι."""
        i, best = C.index("min"), None
        mu = (self.L.S.m2 * 2 + self.L.S.m3 * 3 + self.L.S.ftm) / self.L.S["min"]
        for lam in (1.0, .99, .98, .97, .95, .92):
            e = 0
            for x in self.L.byp.values():
                a = x[C].to_numpy(float)
                P, M, s, t = a[:, 0] * 2 + a[:, 2] * 3 + a[:, 4], a[:, i], 0, 0
                for g in range(len(a)):
                    if g >= 5:
                        e += (P[g] - M[g] * (s + 60 * mu) / (t + 60)) ** 2
                    s, t = s * lam + P[g], t * lam + M[g]
            if best is None or e < best[0]:
                best = (e, lam)
        return best[1]

    def trail(self, L, x):
        """πώς μαθαίνει το μοντέλο έναν παίκτη: πόντοι ανά 30' (μέση τιμή) και τρίποντο (μέση τιμή, σ) μετά από κάθε ματς."""
        r, pr = [], L.per_min[C].to_numpy()
        for g in range(len(x) + 1):
            X = self.seen(x.iloc[:g]) if g else np.zeros(len(C))
            d = dict(zip(C, (X + self.K * pr) / (X[-1] + self.K)))
            q = [(X[C.index(m)] + k * p) / (X[C.index(a)] + k) for m, a, k, p in
                 (("m2", "a2", self.shot[0], L.fg2), ("m3", "a3", self.shot[1], L.fg3), ("ftm", "fta", self.shot[2], L.S.ftm / L.S.fta))]
            n = X[C.index("a3")] + self.shot[1]
            r.append([round(30 * (2 * d["a2"] * q[0] + 3 * d["a3"] * q[1] + d["fta"] * q[2]), 2), round(100 * q[1], 1), round(100 * float(np.sqrt(q[1] * (1 - q[1]) / (n + 1))), 1)])
        return r

    def __str__(self):
        k = dict(zip(C, self.K))
        return (f"K σε λεπτά: " + ", ".join(f"{c} {k[c]:.0f}" for c in RATE) + f" · K σε σουτ: 2π {self.shot[0]:.0f}, 3π {self.shot[1]:.0f}, βολές {self.shot[2]:.0f}"
                f" · συγκέντρωση: σουτ {self.conc[0]:.0f}, ασίστ {self.conc[2]:.0f}, ριμπ. {self.conc[3]:.0f}/{self.conc[4]:.0f} · λ {self.lam}")


def compare(league, n=20_000, after=5):
    box, G = load(league)
    B, E = Prior(league), Engine()
    print(B)
    V = {"poisson2k": {}, "Bayes": {"B": B}, "Bayes χωρίς ματς": {"B": B, "ingame": False}}
    R, Q, k = {v: [] for v in V}, {v: [] for v in V}, np.arange(KT)
    for d in sorted(G[G.played].date.unique()):
        L, prev = None, G[(G.date < d) & G.played]
        for g in G[(G.date == d) & G.played].itertuples():
            if min((prev.homecode.eq(c) | prev.awaycode.eq(c)).sum() for c in (g.homecode, g.awaycode)) < after:
                continue
            L = L or League(box, d)
            y = box[box.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid")
            out = {p for p in L.team.index if L.team[p] in (g.homecode, g.awaycode) and p not in y.index}
            for v, kw in V.items():
                S, H, sc, M, T = E.play(L, g.homecode, g.awaycode, out, n, seed=int(g.gameCode) % 10**6, **kw)
                m = (M * (k - 200)).sum()
                R[v].append((g.gameCode, M[201:].sum(), m, mean(T), g.homescore - g.awayscore, g.homescore + g.awayscore))
                for t, s in enumerate(S):
                    for i, p in enumerate(s.pid):
                        if p in y.index:
                            a = [int(y.loc[p, c]) for c in ("pts", "reb", "ast", "fg3")]
                            h = H[t, i] * .995 + .005 / 80
                            Q[v].append((g.gameCode, *[-np.log(h[j, min(a[j], 79)]) for j in range(NS)], abs(mean(H[t, i, 0]) - a[0]),
                                         *(lambda c: (c[a[0]] >= .1, (c[a[0] - 1] if a[0] else 0) <= .9))(H[t, i, 0].cumsum())))
    print(f"\n{league} · {len(R['Bayes'])} ματς, {len(Q['Bayes'])} παίκτες-ματς · μικρότερο = καλύτερο\n{'':18s}log-score  (π / ρ / α / 3π)            MAE πόντων  80%   νικητής  Brier  MAE διαφοράς")
    base = np.array(Q["poisson2k"], float)
    for v in V:
        q, r = np.array(Q[v], float), np.array(R[v], float)
        w = r[:, 4] > 0
        x = pd.Series(q[:, 1:5].mean(1) - base[:, 1:5].mean(1)).groupby(q[:, 0]).agg(["sum", "size"])
        dlt = x["sum"].sum() / x["size"].sum()
        se = np.sqrt(((x["sum"] - dlt * x["size"]) ** 2).sum()) / x["size"].sum()
        print(f"{v:18s}{q[:, 1:5].mean():.4f}   {' / '.join(f'{z:.3f}' for z in q[:, 1:5].mean(0))}   {q[:, 5].mean():.3f}   {(q[:, 6] * q[:, 7]).mean():.0%}   {((r[:, 1] > .5) == w).mean():.1%}   "
              f"{((r[:, 1] - w) ** 2).mean():.4f}   {np.abs(r[:, 2] - r[:, 4]).mean():.2f}" + ("" if v == "poisson2k" else f"   Δ {dlt:+.4f} ± {se:.4f}"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", default="GBL")
    compare(ap.parse_args().league)
