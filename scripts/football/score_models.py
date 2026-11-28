"""
Ποδόσφαιρο: πρόβλεψη του σκορ με τρία μοντέλα και σύγκριση με την αγορά (5 μεγάλα πρωταθλήματα + Super League).

Κάθε μοντέλο δίνει μια κατανομή πάνω στα σκορ: πλέγμα 7×7 (γκολ 0…5 και «6+» για κάθε ομάδα). Από το πλέγμα
βγαίνουν όλες οι αγορές: 1Χ2, over/under (0.5…4.5), «γκολ-γκολ», ακριβές σκορ.

  1. Poisson + Monte Carlo   λ_γηπ = exp(μ + έδρα + επίθεση_γηπ + άμυνα_φιλ + νεοφώτιστος), λ_φιλ αντίστοιχα.
                             Επίθεση/άμυνα ανά ομάδα, προσαρμογή μέγιστης πιθανοφάνειας με χρονική απόσβεση
                             (πρόσφατοι αγώνες μετράνε περισσότερο) και ridge. Ξαναπροσαρμόζεται κάθε εβδομάδα,
                             μόνο με τους προηγούμενους αγώνες. Το σκορ κληρώνεται 20.000 φορές ανά αγώνα.
  2. Γραμμική παλινδρόμηση   δύο εξισώσεις (γκολ γηπεδούχου, γκολ φιλοξενούμενου) πάνω σε χαρακτηριστικά φόρμας
                             (Elo, κινητοί μέσοι γκολ/σουτ, μέσος όρος λίγκας…). Δίνει τον μέσο· την κατανομή γύρω
                             του την παίρνουμε από Poisson με αυτόν τον μέσο.
  3. Νευρωνικό δίκτυο        τα ίδια χαρακτηριστικά → 64 → 32 → 49 έξοδοι (softmax): απευθείας πιθανότητα για κάθε
                             σκορ, χωρίς υπόθεση Poisson (μπορεί να μάθει π.χ. ότι οι ισοπαλίες είναι πιο συχνές).
  + Αγορά                    αποδόσεις κλεισίματος (μέσος όρος bookmakers), χωρίς περιθώριο· και ένα «πλέγμα της
                             αγοράς»: τα λ Poisson που αναπαράγουν τις τιμές της για 1, 2 και over 2.5.

Αξιολόγηση walk-forward: κάθε σεζόν δοκιμής (2023-24 … φετινή) προβλέπεται μόνο με όσα έγιναν πριν από αυτήν.
Γράφει site/football.json (αποτελέσματα, κατανομές, επόμενοι αγώνες με τα πλέγματα όλων των μοντέλων).

    python scripts/football/score_models.py
    python scripts/football/score_models.py --tune     # επιλογή απόσβεσης/ridge του Poisson στη σεζόν 2022-23
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import least_squares, minimize
from scipy.stats import poisson

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_db import elo  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FB = ROOT / "data" / "football"
OUT = ROOT / "site" / "football.json"
TOP = {"E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga", "F1": "Ligue 1", "G1": "Super League"}
G = 7                     # πλέγμα: 0…5 και 6+
TESTS = [2023, 2024, 2025, 2026]
FIRST_TRAIN = 2005        # από εδώ υπάρχουν σουτ σχεδόν παντού
MC_N = 20000
HALF_LIFE, RIDGE, WINDOW = 270, 4.0, 3 * 365    # Poisson (από --tune)
LINES = [0.5, 1.5, 2.5, 3.5, 4.5]
rng = np.random.default_rng(7)


def current_season(t=None):
    t = t or date.today()
    return t.year if t.month >= 7 else t.year - 1


# ============================================================================ πλέγμα σκορ → αγορές
def markets(P):
    """P: (n, 7, 7). Επιστρέφει dict με 1Χ2, over ανά γραμμή, γκολ-γκολ."""
    h, a = np.meshgrid(np.arange(G), np.arange(G), indexing="ij")
    tot = h + a
    out = {"H": (P * (h > a)).sum((1, 2)), "D": (P * (h == a)).sum((1, 2)), "A": (P * (h < a)).sum((1, 2)),
           "btts": (P * ((h > 0) & (a > 0))).sum((1, 2))}
    for L in LINES:
        out[f"o{L}"] = (P * (tot > L)).sum((1, 2))       # κελί με 6+ έχει σύνολο ≥ 6: over σε κάθε γραμμή ≤ 4.5
    return out


def poisson_grid(lh, la):
    k = np.arange(G - 1)
    ph = poisson.pmf(k[None, :], np.asarray(lh)[:, None]); pa = poisson.pmf(k[None, :], np.asarray(la)[:, None])
    ph = np.hstack([ph, 1 - ph.sum(1, keepdims=True)]); pa = np.hstack([pa, 1 - pa.sum(1, keepdims=True)])
    return ph[:, :, None] * pa[:, None, :]


def mc_grid(lh, la, n=MC_N):
    """Monte Carlo: n κληρώσεις σκορ ανά αγώνα (γκολ ~ Poisson(λ)), συχνότητα κάθε κελιού."""
    P = np.zeros((len(lh), G, G))
    for s in range(0, len(lh), 500):
        e = min(len(lh), s + 500)
        gh = np.minimum(rng.poisson(np.repeat(lh[s:e], n)), G - 1); ga = np.minimum(rng.poisson(np.repeat(la[s:e], n)), G - 1)
        idx = np.repeat(np.arange(e - s), n) * G * G + gh * G + ga
        P[s:e] = np.bincount(idx, minlength=(e - s) * G * G).reshape(e - s, G, G) / n
    return P


# ============================================================================ δεδομένα και χαρακτηριστικά
FEATS = ["elo_diff", "elo_h", "elo_a", "h_gf", "h_ga", "h_sf", "h_sa", "h_stf", "h_sta", "a_gf", "a_ga", "a_sf", "a_sa", "a_stf", "a_sta",
         "h_hgf", "h_hga", "a_agf", "a_aga", "lg_hg", "lg_ag", "h_new", "a_new", "tier2", "h_n", "a_n"]
FEAT_LABEL = {"elo_diff": "Διαφορά Elo", "elo_h": "Elo γηπεδούχου", "elo_a": "Elo φιλοξενούμενου", "h_gf": "Γκολ υπέρ (γηπ.)", "h_ga": "Γκολ κατά (γηπ.)",
              "h_sf": "Σουτ υπέρ (γηπ.)", "h_sa": "Σουτ κατά (γηπ.)", "h_stf": "Στην εστία υπέρ (γηπ.)", "h_sta": "Στην εστία κατά (γηπ.)",
              "a_gf": "Γκολ υπέρ (φιλ.)", "a_ga": "Γκολ κατά (φιλ.)", "a_sf": "Σουτ υπέρ (φιλ.)", "a_sa": "Σουτ κατά (φιλ.)", "a_stf": "Στην εστία υπέρ (φιλ.)",
              "a_sta": "Στην εστία κατά (φιλ.)", "h_hgf": "Γκολ υπέρ στην έδρα", "h_hga": "Γκολ κατά στην έδρα", "a_agf": "Γκολ υπέρ εκτός (φιλ.)",
              "a_aga": "Γκολ κατά εκτός (φιλ.)", "lg_hg": "Μ.Ο. λίγκας γηπεδούχων", "lg_ag": "Μ.Ο. λίγκας φιλοξενούμενων", "h_new": "Νεοφώτιστος γηπ.",
              "a_new": "Νεοφώτιστος φιλ.", "tier2": "2η κατηγορία", "h_n": "Εμπειρία γηπ. (log αγώνων)", "a_n": "Εμπειρία φιλ. (log αγώνων)"}
ALPHA, ALPHA_LG = 0.1, 0.004


def load():
    M = pd.read_csv(FB / "matches.csv.gz", low_memory=False)
    M = M[M["fthg"].notna() & M["ftag"].notna()].sort_values(["date", "div", "home"]).reset_index(drop=True)
    M["elo_home"], M["elo_away"], EH = elo(M)
    seen = set(zip(M["div"], M["season"], M["home"])) | set(zip(M["div"], M["season"], M["away"]))
    first = M.groupby("div")["season"].min().to_dict()
    M["h_new"] = [int(s > first[d] and (d, s - 1, t) not in seen) for d, s, t in zip(M["div"], M["season"], M["home"])]
    M["a_new"] = [int(s > first[d] and (d, s - 1, t) not in seen) for d, s, t in zip(M["div"], M["season"], M["away"])]
    return M, seen, first, EH.groupby(["country", "team"])["elo"].last().to_dict()


class Form:
    """Κινητοί (εκθετικοί) μέσοι ανά ομάδα και ανά λίγκα, ενημερώνονται μετά από κάθε αγώνα."""

    def __init__(self):
        self.T, self.L = {}, {}

    def lg(self, d):
        return self.L.setdefault(d, {"hg": 1.5, "ag": 1.15, "hs": 13.0, "as": 10.5, "hst": 5.0, "ast": 4.0})

    def tm(self, c, t, d):
        if (c, t) not in self.T:
            L = self.lg(d); g, s, st = (L["hg"] + L["ag"]) / 2, (L["hs"] + L["as"]) / 2, (L["hst"] + L["ast"]) / 2
            self.T[(c, t)] = {"gf": g, "ga": g, "sf": s, "sa": s, "stf": st, "sta": st, "hgf": L["hg"], "hga": L["ag"], "agf": L["ag"], "aga": L["hg"], "n": 0}
        return self.T[(c, t)]

    def feats(self, c, d, tier, home, away, eh, ea, hn, an):
        L, H, A = self.lg(d), self.tm(c, home, d), self.tm(c, away, d)
        return [eh - ea, eh - 1500, ea - 1500, H["gf"], H["ga"], H["sf"], H["sa"], H["stf"], H["sta"], A["gf"], A["ga"], A["sf"], A["sa"], A["stf"], A["sta"],
                H["hgf"], H["hga"], A["agf"], A["aga"], L["hg"], L["ag"], hn, an, int(tier == 2), np.log1p(H["n"]), np.log1p(A["n"])]

    def update(self, c, d, home, away, hg, ag, hs, as_, hst, ast):
        L, H, A, a = self.lg(d), self.tm(c, home, d), self.tm(c, away, d), ALPHA
        for k, v in (("hg", hg), ("ag", ag), ("hs", hs), ("as", as_), ("hst", hst), ("ast", ast)):
            if v == v:
                L[k] += ALPHA_LG * (v - L[k])
        for X, f, g in ((H, hg, ag), (A, ag, hg)):
            X["gf"] += a * (f - X["gf"]); X["ga"] += a * (g - X["ga"]); X["n"] += 1
        H["hgf"] += 2 * a * (hg - H["hgf"]); H["hga"] += 2 * a * (ag - H["hga"]); A["agf"] += 2 * a * (ag - A["agf"]); A["aga"] += 2 * a * (hg - A["aga"])
        if hs == hs and as_ == as_:
            H["sf"] += a * (hs - H["sf"]); H["sa"] += a * (as_ - H["sa"]); A["sf"] += a * (as_ - A["sf"]); A["sa"] += a * (hs - A["sa"])
        if hst == hst and ast == ast:
            H["stf"] += a * (hst - H["stf"]); H["sta"] += a * (ast - H["sta"]); A["stf"] += a * (ast - A["stf"]); A["sta"] += a * (hst - A["sta"])


def features(M):
    F, X = Form(), np.zeros((len(M), len(FEATS)))
    cols = [M[c].to_numpy() for c in ("country", "div", "tier", "home", "away", "elo_home", "elo_away", "h_new", "a_new", "fthg", "ftag", "hs", "as", "hst", "ast")]
    for i, (c, d, tr, h, a, eh, ea, hn, an, hg, ag, hs, as_, hst, ast) in enumerate(zip(*cols)):
        X[i] = F.feats(c, d, tr, h, a, eh, ea, hn, an)
        F.update(c, d, h, a, hg, ag, hs, as_, hst, ast)
    return X, F


# ============================================================================ 1. Poisson
def fit_poisson(D, cut, teams, x0=None, half=HALF_LIFE, ridge=RIDGE):
    W = D[(D["date"] < cut) & (D["date"] >= cut - pd.Timedelta(days=WINDOW))]
    T = len(teams)
    hi, ai = W["home"].map(teams).to_numpy(), W["away"].map(teams).to_numpy()
    nh, na = W["h_new"].to_numpy(float), W["a_new"].to_numpy(float)
    yh, ya = W["fthg"].to_numpy(float), W["ftag"].to_numpy(float)
    w = np.exp(-np.log(2) * (cut - W["date"]).dt.days.to_numpy() / half)

    def f(x):
        mu, H, pa, pd_ = x[:4]; att, dfn = x[4:4 + T], x[4 + T:]
        eh = mu + H + att[hi] + dfn[ai] + pa * nh + pd_ * na
        ea = mu + att[ai] + dfn[hi] + pa * na + pd_ * nh
        lh, la = np.exp(eh), np.exp(ea)
        rh, ra = w * (lh - yh), w * (la - ya)
        nll = (w * (lh - yh * eh)).sum() + (w * (la - ya * ea)).sum() + ridge / 2 * (att @ att + dfn @ dfn)
        g = np.empty_like(x)
        g[0] = rh.sum() + ra.sum(); g[1] = rh.sum(); g[2] = (rh * nh).sum() + (ra * na).sum(); g[3] = (rh * na).sum() + (ra * nh).sum()
        g[4:4 + T] = np.bincount(hi, rh, T) + np.bincount(ai, ra, T) + ridge * att
        g[4 + T:] = np.bincount(ai, rh, T) + np.bincount(hi, ra, T) + ridge * dfn
        return nll, g

    if x0 is None:
        x0 = np.zeros(4 + 2 * T); x0[0] = np.log(max(0.5, (yh.mean() + ya.mean()) / 2)) if len(W) else 0.3
    return minimize(f, x0, jac=True, method="L-BFGS-B").x


def pois_lambda(x, teams, home, away, hn, an):
    T = len(teams); att, dfn = x[4:4 + T], x[4 + T:]
    hi, ai = np.array([teams[t] for t in home]), np.array([teams[t] for t in away])
    lh = np.exp(x[0] + x[1] + att[hi] + dfn[ai] + x[2] * hn + x[3] * an)
    la = np.exp(x[0] + att[ai] + dfn[hi] + x[2] * an + x[3] * hn)
    return lh, la


def poisson_walk(M, seasons, half=HALF_LIFE, ridge=RIDGE):
    """Για κάθε λίγκα και κάθε εβδομάδα των σεζόν δοκιμής: προσαρμογή με τους αγώνες πριν τη Δευτέρα, πρόβλεψη της εβδομάδας."""
    lam = pd.DataFrame(index=M.index, columns=["lh", "la"], dtype=float)
    for d in TOP:
        D = M[M["div"] == d]
        teams = {t: i for i, t in enumerate(sorted(set(D["home"]) | set(D["away"])))}
        x = None
        Q = D[D["season"].isin(seasons)]
        wk = Q["date"] - pd.to_timedelta(Q["date"].dt.weekday, unit="D")
        for cut, idx in Q.groupby(wk).groups.items():
            x = fit_poisson(D, cut, teams, x, half, ridge)
            R = D.loc[idx]
            lam.loc[idx, "lh"], lam.loc[idx, "la"] = pois_lambda(x, teams, R["home"], R["away"], R["h_new"].to_numpy(), R["a_new"].to_numpy())
    return lam


# ============================================================================ 2. Γραμμική παλινδρόμηση
def ridge_fit(X, y, alpha=1.0):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.hstack([np.ones((len(X), 1)), (X - mu) / sd])
    A = Z.T @ Z + alpha * np.diag([0] + [1] * X.shape[1])
    b = np.linalg.solve(A, Z.T @ y)
    return {"mu": mu, "sd": sd, "b": b}


def ridge_pred(m, X):
    return m["b"][0] + ((X - m["mu"]) / m["sd"]) @ m["b"][1:]


# ============================================================================ 3. Νευρωνικό δίκτυο (numpy)
class MLP:
    def __init__(self, sizes, seed, lr=1e-3, l2=1e-4):
        r = np.random.default_rng(seed)
        self.W = [r.normal(0, np.sqrt(2 / a), (a, b)) for a, b in zip(sizes[:-1], sizes[1:])]
        self.b = [np.zeros(b) for b in sizes[1:]]
        self.lr, self.l2, self.t = lr, l2, 0
        self.m = [np.zeros_like(p) for p in self.W + self.b]; self.v = [np.zeros_like(p) for p in self.W + self.b]

    def forward(self, X):
        H = [X]
        for i, (W, b) in enumerate(zip(self.W, self.b)):
            z = H[-1] @ W + b
            H.append(np.maximum(z, 0) if i < len(self.W) - 1 else z)
        z = H[-1] - H[-1].max(1, keepdims=True); e = np.exp(z)
        return H, e / e.sum(1, keepdims=True)

    def predict(self, X):
        return self.forward(X)[1]

    def step(self, X, y):
        H, P = self.forward(X)
        d = P.copy(); d[np.arange(len(y)), y] -= 1; d /= len(y)
        gW, gb = [], []
        for i in range(len(self.W) - 1, -1, -1):
            gW.insert(0, H[i].T @ d + self.l2 * self.W[i]); gb.insert(0, d.sum(0))
            if i:
                d = (d @ self.W[i].T) * (H[i] > 0)
        self.t += 1
        for j, (p, g) in enumerate(zip(self.W + self.b, gW + gb)):
            self.m[j] = 0.9 * self.m[j] + 0.1 * g; self.v[j] = 0.999 * self.v[j] + 0.001 * g * g
            p -= self.lr * (self.m[j] / (1 - 0.9 ** self.t)) / (np.sqrt(self.v[j] / (1 - 0.999 ** self.t)) + 1e-8)


def nll(P, y):
    return float(-np.log(np.clip(P[np.arange(len(y)), y], 1e-9, 1)).mean())


NN_SIZES, NN_SEEDS, NN_BATCH, NN_MAXEP, NN_PAT = [len(FEATS), 64, 32, G * G], 5, 256, 60, 6


def train_nn(Xtr, ytr, Xva, yva):
    nets, curves, best_ep = [], [], []
    for s in range(NN_SEEDS):
        net, r = MLP(NN_SIZES, 100 + s), np.random.default_rng(s)
        best, keep, bad, cur = 1e9, None, 0, []
        for ep in range(NN_MAXEP):
            perm = r.permutation(len(Xtr))
            for k in range(0, len(perm), NN_BATCH):
                j = perm[k:k + NN_BATCH]; net.step(Xtr[j], ytr[j])
            lt, lv = nll(net.predict(Xtr[::5]), ytr[::5]), nll(net.predict(Xva), yva)
            cur.append([round(lt, 4), round(lv, 4)])
            if lv < best - 1e-5:
                best, bad, keep = lv, 0, ([W.copy() for W in net.W], [b.copy() for b in net.b], ep + 1)
            else:
                bad += 1
                if bad >= NN_PAT:
                    break
        net.W, net.b = keep[0], keep[1]; best_ep.append(keep[2])
        nets.append(net); curves.append(cur)
    return nets, curves, best_ep


# ============================================================================ αγορά
def implied(*odds):
    inv = np.vstack([1 / np.asarray(o, float) for o in odds])
    return inv / inv.sum(0), inv.sum(0) - 1


def market_lambdas(pH, pA, pO):
    """λ Poisson που αναπαράγουν τις πιθανότητες της αγοράς για 1, 2 και over 2.5 (ελάχιστα τετράγωνα)."""
    out = np.full((len(pH), 2), np.nan)
    for i, (h, a, o) in enumerate(zip(pH, pA, pO)):
        if not (h == h and a == a and o == o):
            continue
        def r(x):
            m = markets(poisson_grid([np.exp(x[0])], [np.exp(x[1])]))
            return [m["H"][0] - h, m["A"][0] - a, m["o2.5"][0] - o]
        out[i] = np.exp(least_squares(r, [np.log(1.45), np.log(1.15)], method="lm").x)
    return out


# ============================================================================ αξιολόγηση
def scores(P, y_cell):
    m = markets(P)
    return m, np.clip(P.reshape(len(P), -1)[np.arange(len(P)), y_cell], 1e-6, 1)


def metrics(p3, res, po=None, over=None, pcell=None):
    """p3: (n,3) Η/Ι/Α, res: 0/1/2. po: P(over 2.5), over: 0/1. pcell: πιθανότητα του σκορ που έγινε."""
    p3 = np.clip(p3, 1e-6, 1); oh = np.eye(3)[res]
    cum, cumy = np.cumsum(p3, 1)[:, :2], np.cumsum(oh, 1)[:, :2]
    out = {"n": int(len(res)), "ll": float(-np.log(p3[np.arange(len(res)), res]).mean()), "brier": float(((p3 - oh) ** 2).sum(1).mean()),
           "rps": float(((cum - cumy) ** 2).sum(1).mean() / 2), "acc": float((p3.argmax(1) == res).mean())}
    if po is not None:
        po = np.clip(po, 1e-6, 1 - 1e-6)
        out["ou_ll"] = float(-(over * np.log(po) + (1 - over) * np.log(1 - po)).mean()); out["ou_brier"] = float(((po - over) ** 2).mean())
    if pcell is not None:
        out["score_ll"] = float(-np.log(pcell).mean())
    return out


def boot_diff(a, b, n=1000):
    d, r = a - b, np.random.default_rng(1)
    bs = [d[r.integers(0, len(d), len(d))].mean() for _ in range(n)]
    return [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)), float(np.mean(np.array(bs) < 0))]


def bets(p, odds, won, dates, ev_min=0.05, max_odds=5.0):
    """Σταθερό ποντάρισμα 1 μονάδας όταν EV = p·απόδοση − 1 ≥ 5% (απόδοση ≤ 5). Όλες οι αγορές μαζί."""
    p, odds, won = np.asarray(p, float), np.asarray(odds, float), np.asarray(won, float)
    ok = (odds == odds) & (p * odds - 1 >= ev_min) & (odds <= max_odds)
    pr = np.where(won[ok] == 1, odds[ok] - 1, -1.0)
    if not ok.sum():
        return {"n": 0}
    r = np.random.default_rng(2)
    bs = [pr[r.integers(0, len(pr), len(pr))].mean() for _ in range(1000)]
    o = np.argsort(dates[ok], kind="stable"); cum = np.cumsum(pr[o])
    step = max(1, len(cum) // 150)
    return {"n": int(ok.sum()), "won": int((won[ok] == 1).sum()), "roi": float(pr.mean()), "ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "units": float(pr.sum()), "avg_odds": float(odds[ok].mean()), "curve": [[str(dates[ok][o][k])[:10], round(float(cum[k]), 1)] for k in range(0, len(cum), step)] + [[str(dates[ok][o][-1])[:10], round(float(cum[-1]), 1)]]}


def calib(p, y, bins=10):
    e = np.linspace(0, 1, bins + 1); out = []
    for lo, hi in zip(e[:-1], e[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum() >= 15:
            out.append([round(float(p[m].mean()), 3), round(float(y[m].mean()), 3), int(m.sum())])
    return out


def r3(a, k=3):
    return np.round(np.asarray(a, float), k).tolist()


# ============================================================================ κύριο
def main():
    t0 = time.time()
    M, seen, first, cur_elo = load()
    M["date"] = pd.to_datetime(M["date"])
    X, FORM = features(M)
    print(f"αγώνες {len(M)}, χαρακτηριστικά {X.shape[1]} ({time.time() - t0:.0f}s)", flush=True)
    cell = (np.minimum(M["fthg"], G - 1) * G + np.minimum(M["ftag"], G - 1)).astype(int).to_numpy()

    if "--tune" in sys.argv:
        V = M[(M["season"] == 2022) & M["div"].isin(TOP)]
        for half in (120, 180, 270, 365, 540):
            for ridge in (1.0, 4.0, 10.0):
                lam = poisson_walk(M, [2022], half, ridge).loc[V.index]
                P = poisson_grid(lam["lh"].to_numpy(), lam["la"].to_numpy()); m = markets(P)
                res = np.where(V["fthg"] > V["ftag"], 0, np.where(V["fthg"] == V["ftag"], 1, 2))
                x = metrics(np.vstack([m["H"], m["D"], m["A"]]).T, res, pcell=np.clip(P.reshape(len(P), -1)[np.arange(len(P)), cell[V.index]], 1e-6, 1))
                print(f"half {half:4d} ridge {ridge:5.1f}: 1X2 ll {x['ll']:.4f}  rps {x['rps']:.4f}  score ll {x['score_ll']:.4f}", flush=True)
        return

    cur = current_season()
    tests = [s for s in TESTS if s <= cur]
    test_mask = M["div"].isin(TOP) & M["season"].isin(tests)
    TI = M.index[test_mask]

    # ---- 1. Poisson + Monte Carlo
    lam = poisson_walk(M, tests).loc[TI]
    P_pois = mc_grid(lam["lh"].to_numpy(), lam["la"].to_numpy())
    mc_err = float(np.abs(P_pois - poisson_grid(lam["lh"].to_numpy(), lam["la"].to_numpy())).max())
    print(f"Poisson: {len(TI)} αγώνες, μέγιστη διαφορά Monte Carlo από ακριβές {mc_err:.4f} ({time.time() - t0:.0f}s)", flush=True)

    # ---- 2. Γραμμική και 3. νευρωνικό: ένα μοντέλο ανά σεζόν δοκιμής
    P_lin, P_nn = np.zeros((len(TI), G, G)), np.zeros((len(TI), G, G))
    lin_lam = np.zeros((len(TI), 2)); lin_info, nn_info = {}, {}
    pos = {ix: k for k, ix in enumerate(TI)}
    for S in tests:
        tr = (M["season"] >= FIRST_TRAIN) & (M["season"] < S)
        te = test_mask & (M["season"] == S)
        k = [pos[i] for i in M.index[te]]
        mh, ma = ridge_fit(X[tr], M.loc[tr, "fthg"].to_numpy(float)), ridge_fit(X[tr], M.loc[tr, "ftag"].to_numpy(float))
        lh, la = np.clip(ridge_pred(mh, X[te]), 0.1, None), np.clip(ridge_pred(ma, X[te]), 0.1, None)
        lin_lam[k] = np.vstack([lh, la]).T; P_lin[k] = poisson_grid(lh, la)
        rh, ra = M.loc[tr, "fthg"].to_numpy() - ridge_pred(mh, X[tr]), M.loc[tr, "ftag"].to_numpy() - ridge_pred(ma, X[tr])
        lin_info[S] = {"mh": mh, "ma": ma, "disp_h": float(rh.var() / M.loc[tr, "fthg"].mean()), "disp_a": float(ra.var() / M.loc[tr, "ftag"].mean()),
                       "r2_h": float(1 - rh.var() / M.loc[tr, "fthg"].var()), "r2_a": float(1 - ra.var() / M.loc[tr, "ftag"].var()), "n": int(tr.sum())}
        # νευρωνικό: εκπαίδευση έως S-2, έλεγχος (early stopping) στη S-1
        trn, val = (M["season"] >= FIRST_TRAIN) & (M["season"] < S - 1), M["season"] == S - 1
        mu, sd = X[trn].mean(0), X[trn].std(0) + 1e-9
        Z = lambda A: (A - mu) / sd  # noqa: E731
        nets, curves, ep = train_nn(Z(X[trn]), cell[trn.to_numpy()], Z(X[val]), cell[val.to_numpy()])
        P_nn[k] = np.mean([n.predict(Z(X[te])) for n in nets], 0).reshape(-1, G, G)
        nn_info[S] = {"nets": nets, "mu": mu, "sd": sd, "curves": curves, "epochs": ep, "n_train": int(trn.sum()), "n_val": int(val.sum())}
        print(f"  σεζόν {S}: γραμμική {lin_info[S]['n']} αγώνες εκπαίδευσης, νευρωνικό εποχές {ep} ({time.time() - t0:.0f}s)", flush=True)

    # ---- αγορά
    T = M.loc[TI].reset_index(drop=True)
    pm, marg = implied(T["avgch"], T["avgcd"], T["avgca"])
    pou, marg_ou = implied(T["avgc_o25"], T["avgc_u25"])
    T["mH"], T["mD"], T["mA"], T["mO"] = pm[0], pm[1], pm[2], pou[0]
    ok = T[["mH", "mO"]].notna().all(axis=1).to_numpy()
    mlam = market_lambdas(T["mH"].to_numpy(), T["mA"].to_numpy(), T["mO"].to_numpy())
    P_mkt = np.where(np.isnan(mlam[:, :1, None]), np.nan, poisson_grid(np.nan_to_num(mlam[:, 0], nan=1.0), np.nan_to_num(mlam[:, 1], nan=1.0)))
    print(f"αγορά: {ok.sum()} αγώνες με αποδόσεις κλεισίματος ({time.time() - t0:.0f}s)", flush=True)

    res = np.where(T["fthg"] > T["ftag"], 0, np.where(T["fthg"] == T["ftag"], 1, 2))
    over = (T["fthg"] + T["ftag"] > 2.5).astype(int).to_numpy()
    yc = cell[TI]
    MODELS = {"poisson": ("Poisson + Monte Carlo", P_pois), "linear": ("Γραμμική παλινδρόμηση", P_lin), "nn": ("Νευρωνικό δίκτυο", P_nn), "mkt_grid": ("Πλέγμα της αγοράς", P_mkt)}
    PR = {}
    for key, (_, P) in MODELS.items():
        m, pc = scores(np.nan_to_num(P), yc)
        PR[key] = {"p3": np.vstack([m["H"], m["D"], m["A"]]).T, "po": m["o2.5"], "pc": pc, "m": m, "P": P}
    PR["market"] = {"p3": np.vstack([T["mH"], T["mD"], T["mA"]]).T, "po": T["mO"].to_numpy()}

    def ev(key, mask):
        x = PR[key]
        return metrics(x["p3"][mask], res[mask], x["po"][mask], over[mask], x["pc"][mask] if "pc" in x else None)

    E = {"all": {}, "season": {}, "league": {}}
    for key in PR:
        E["all"][key] = ev(key, ok)
        E["season"][key] = {str(S): ev(key, ok & (T["season"] == S).to_numpy()) for S in tests}
        E["league"][key] = {d: ev(key, ok & (T["div"] == d).to_numpy()) for d in TOP}
    # διαφορά από την αγορά (log-loss ανά αγώνα), bootstrap
    def ll_vec(key):
        p3 = np.clip(PR[key]["p3"][ok], 1e-6, 1); po = np.clip(PR[key]["po"][ok], 1e-6, 1 - 1e-6)
        return -np.log(p3[np.arange(ok.sum()), res[ok]]), -(over[ok] * np.log(po) + (1 - over[ok]) * np.log(1 - po))
    mk = ll_vec("market")
    VS = {}
    for key in ("poisson", "linear", "nn", "mkt_grid"):
        a = ll_vec(key)
        VS[key] = {"x12": {"diff": float((a[0] - mk[0]).mean()), "ci": boot_diff(a[0], mk[0])}, "ou": {"diff": float((a[1] - mk[1]).mean()), "ci": boot_diff(a[1], mk[1])}}

    # ---- έλεγχος κατανομής: προβλεπόμενα vs πραγματικά
    th, ta = np.minimum(T["fthg"], G - 1).to_numpy().astype(int), np.minimum(T["ftag"], G - 1).to_numpy().astype(int)
    tot = np.minimum(T["fthg"] + T["ftag"], 7).to_numpy().astype(int)
    hh, aa = np.meshgrid(np.arange(G), np.arange(G), indexing="ij")
    DIST = {"actual": {"home": r3(np.bincount(th[ok], minlength=G) / ok.sum(), 4), "away": r3(np.bincount(ta[ok], minlength=G) / ok.sum(), 4),
                       "total": r3(np.bincount(tot[ok], minlength=8) / ok.sum(), 4), "grid": r3((np.bincount(yc[ok], minlength=G * G) / ok.sum()).reshape(G, G), 4)}}
    for key in ("poisson", "linear", "nn", "mkt_grid"):
        P = PR[key]["P"][ok]; Pm = P.mean(0)
        totd = [float(P[:, (hh + aa) == t].sum(1).mean()) for t in range(7)] + [float(P[:, (hh + aa) >= 7].sum(1).mean())]
        DIST[key] = {"home": r3(Pm.sum(1), 4), "away": r3(Pm.sum(0), 4), "total": r3(totd, 4), "grid": r3(Pm, 4)}
    # ποια σκορ: οι 12 συχνότερες πραγματικές
    freq = np.bincount(yc[ok], minlength=G * G) / ok.sum()
    top_cells = np.argsort(-freq)[:12]
    DIST["top"] = [{"score": f"{c // G}-{c % G}", "actual": round(float(freq[c]), 4), **{k: round(float(PR[k]["P"][ok].reshape(ok.sum(), -1)[:, c].mean()), 4) for k in ("poisson", "linear", "nn", "mkt_grid")}} for c in top_cells]

    CAL = {k: {"H": calib(PR[k]["p3"][ok, 0], (res[ok] == 0).astype(float)), "D": calib(PR[k]["p3"][ok, 1], (res[ok] == 1).astype(float)),
               "O": calib(PR[k]["po"][ok], over[ok].astype(float))} for k in ("poisson", "linear", "nn", "market")}

    # ---- στοιχήματα: κλείσιμο (μέσος όρος) και καλύτερη απόδοση πριν το ματς (μέγιστη)
    dts = T["date"].to_numpy()
    won = {"H": res == 0, "D": res == 1, "A": res == 2, "O": over == 1, "U": over == 0}
    BETS = {}
    for key in ("poisson", "linear", "nn"):
        p = {"H": PR[key]["p3"][:, 0], "D": PR[key]["p3"][:, 1], "A": PR[key]["p3"][:, 2], "O": PR[key]["po"], "U": 1 - PR[key]["po"]}
        BETS[key] = {}
        for book, cols in (("close", {"H": "avgch", "D": "avgcd", "A": "avgca", "O": "avgc_o25", "U": "avgc_u25"}),
                           ("best", {"H": "maxh", "D": "maxd", "A": "maxa", "O": "max_o25", "U": "max_u25"})):
            sel = lambda ks: (np.concatenate([p[k][ok] for k in ks]), np.concatenate([T[cols[k]].to_numpy(float)[ok] for k in ks]),  # noqa: E731
                              np.concatenate([won[k][ok] for k in ks]), np.concatenate([dts[ok]] * len(ks)))
            BETS[key][book] = {"1x2": bets(*sel("HDA")), "ou": bets(*sel("OU"))}
    print(f"αξιολόγηση έτοιμη ({time.time() - t0:.0f}s)", flush=True)

    # ---- επόμενοι αγώνες (fixtures.csv): όλα τα μοντέλα με τα δεδομένα μέχρι σήμερα
    FX = []
    fx = pd.read_csv(FB / "fixtures.csv", dtype=str) if (FB / "fixtures.csv").exists() else pd.DataFrame()
    if len(fx):
        fx = fx[fx["Div"].isin(TOP)].copy()
        fx["date"] = pd.to_datetime(fx["Date"], format="%d/%m/%Y", errors="coerce")
        fx = fx[fx["date"] >= pd.Timestamp(date.today())]          # όσοι έχουν ήδη παιχτεί φεύγουν
        country = M.drop_duplicates("div").set_index("div")["country"].to_dict()
        S, NI = cur, nn_info[max(nn_info)]
        rows = []
        for r in fx.itertuples():
            c = country[r.Div]
            if (c, r.HomeTeam) not in FORM.T or (c, r.AwayTeam) not in FORM.T:
                continue
            hn, an = int((r.Div, S - 1, r.HomeTeam) not in seen), int((r.Div, S - 1, r.AwayTeam) not in seen)
            f = FORM.feats(c, r.Div, 1, r.HomeTeam, r.AwayTeam, cur_elo.get((c, r.HomeTeam), 1500), cur_elo.get((c, r.AwayTeam), 1500), hn, an)
            rows.append((r, f, hn, an))
        if rows:
            XF = np.array([f for _, f, _, _ in rows])
            LI = lin_info[max(lin_info)]
            llh, lla = np.clip(ridge_pred(LI["mh"], XF), 0.1, None), np.clip(ridge_pred(LI["ma"], XF), 0.1, None)
            PNN = np.mean([n.predict((XF - NI["mu"]) / NI["sd"]) for n in NI["nets"]], 0).reshape(-1, G, G)
            plh, pla = np.zeros(len(rows)), np.zeros(len(rows))
            today = pd.Timestamp(date.today())
            for d in TOP:
                ii = [k for k, (r, _, _, _) in enumerate(rows) if r.Div == d]
                if not ii:
                    continue
                D = M[M["div"] == d]
                teams = {t: i for i, t in enumerate(sorted(set(D["home"]) | set(D["away"]) | {rows[k][0].HomeTeam for k in ii} | {rows[k][0].AwayTeam for k in ii}))}
                x = fit_poisson(D, today + pd.Timedelta(days=1), teams)
                plh[ii], pla[ii] = pois_lambda(x, teams, [rows[k][0].HomeTeam for k in ii], [rows[k][0].AwayTeam for k in ii],
                                               np.array([rows[k][2] for k in ii]), np.array([rows[k][3] for k in ii]))
            PP, PL = mc_grid(plh, pla), poisson_grid(llh, lla)
            def num(row, c):
                v = row.get(c)
                return float(v) if isinstance(v, str) and v.strip() else None
            for k, (r, _, _, _) in enumerate(rows):
                row = fx.loc[r.Index]
                odds = {a: num(row, c) for a, c in (("H", "AvgH"), ("D", "AvgD"), ("A", "AvgA"), ("O", "Avg>2.5"), ("U", "Avg<2.5"))}
                mx = {a: num(row, c) for a, c in (("H", "MaxH"), ("D", "MaxD"), ("A", "MaxA"), ("O", "Max>2.5"), ("U", "Max<2.5"))}
                grids = {"poisson": PP[k], "linear": PL[k], "nn": PNN[k]}
                if odds["H"] and odds["A"] and odds["D"] and odds["O"] and odds["U"]:
                    p3, _ = implied([odds["H"]], [odds["D"]], [odds["A"]]); po, _ = implied([odds["O"]], [odds["U"]])
                    ml = market_lambdas(p3[0], p3[2], po[0])[0]
                    grids["mkt_grid"] = poisson_grid([ml[0]], [ml[1]])[0]
                    mkt = {"H": float(p3[0][0]), "D": float(p3[1][0]), "A": float(p3[2][0]), "O": float(po[0][0]), "lam": r3(ml, 2)}
                else:
                    mkt = None
                out = {"div": r.Div, "date": r.date.strftime("%Y-%m-%d") if r.date == r.date else None, "time": r.Time, "home": r.HomeTeam, "away": r.AwayTeam,
                       "odds": odds, "max": mx, "market": mkt, "lam": {"poisson": r3([plh[k], pla[k]], 2), "linear": r3([llh[k], lla[k]], 2)}, "models": {}}
                for key, P in grids.items():
                    mm = markets(P[None])
                    out["models"][key] = {"grid": r3(P, 3), "H": round(float(mm["H"][0]), 3), "D": round(float(mm["D"][0]), 3), "A": round(float(mm["A"][0]), 3),
                                          "o": {str(L): round(float(mm[f"o{L}"][0]), 3) for L in LINES}, "btts": round(float(mm["btts"][0]), 3),
                                          "eh": round(float((P.sum(1) * np.arange(G)).sum()), 2), "ea": round(float((P.sum(0) * np.arange(G)).sum()), 2)}
                FX.append(out)
        FX.sort(key=lambda f: (f["date"] or "", f["time"] or "", f["div"]))

    # ---- ratings ομάδων (Poisson, σήμερα) ανά λίγκα
    RAT = {}
    today = pd.Timestamp(date.today())
    for d in TOP:
        D = M[M["div"] == d]
        teams = {t: i for i, t in enumerate(sorted(set(D["home"]) | set(D["away"])))}
        x = fit_poisson(D, today + pd.Timedelta(days=1), teams); Tn = len(teams)
        now = D[D["season"] == D["season"].max()]
        cur_t = sorted(set(now["home"]) | set(now["away"]))
        RAT[d] = {"mu": round(float(np.exp(x[0])), 3), "home": round(float(np.exp(x[1])), 3), "new_att": round(float(np.exp(x[2])), 3), "new_def": round(float(np.exp(x[3])), 3),
                  "teams": sorted([{"team": t, "new": nw, "att": round(float(np.exp(x[4 + teams[t]] + nw * x[2])), 3), "def": round(float(np.exp(x[4 + Tn + teams[t]] + nw * x[3])), 3),
                                   "n": int(((now["home"] == t) | (now["away"] == t)).sum())}
                                  for t in cur_t for nw in [int((d, cur - 1, t) not in seen)]],
                                  key=lambda r: -(r["att"] / r["def"]))}

    # ---- έξοδος
    LS = lin_info[max(lin_info)]
    coef = [{"feat": f, "label": FEAT_LABEL[f], "h": round(float(LS["mh"]["b"][i + 1]), 3), "a": round(float(LS["ma"]["b"][i + 1]), 3)} for i, f in enumerate(FEATS)]
    NI = nn_info[max(nn_info)]
    seasons_n = {str(S): int((ok & (T["season"] == S).to_numpy()).sum()) for S in tests}
    J = {"updated": date.today().isoformat(), "tests": tests, "seasons_n": seasons_n, "leagues": TOP, "n_matches": int(len(M)), "n_eval": int(ok.sum()),
         "first_train": FIRST_TRAIN, "margin": {"x12": float(np.nanmean(marg[ok])), "ou": float(np.nanmean(marg_ou[ok]))},
         "names": {k: v[0] for k, v in MODELS.items()} | {"market": "Αγορά (κλείσιμο)"},
         "poisson": {"half_life": HALF_LIFE, "ridge": RIDGE, "window_days": WINDOW, "mc_n": MC_N, "mc_err": mc_err, "ratings": RAT},
         "linear": {"coef": coef, "disp_h": LS["disp_h"], "disp_a": LS["disp_a"], "r2_h": LS["r2_h"], "r2_a": LS["r2_a"], "n_train": LS["n"]},
         "nn": {"sizes": NN_SIZES, "params": int(sum(W.size + b.size for W, b in zip(NI["nets"][0].W, NI["nets"][0].b))), "seeds": NN_SEEDS, "batch": NN_BATCH,
                "lr": 1e-3, "l2": 1e-4, "patience": NN_PAT, "epochs": {str(S): nn_info[S]["epochs"] for S in nn_info}, "curve": NI["curves"][0],
                "n_train": NI["n_train"], "n_val": NI["n_val"]},
         "features": [{"feat": f, "label": FEAT_LABEL[f]} for f in FEATS],
         "eval": E, "vs_market": VS, "dist": DIST, "calib": CAL, "bets": BETS, "fixtures": FX}
    OUT.write_text(json.dumps(J, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=lambda o: None if o != o else float(o)))
    print(f"-> {OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB, {len(FX)} επόμενοι αγώνες ({time.time() - t0:.0f}s)")
    for key in ("market", "poisson", "linear", "nn", "mkt_grid"):
        a = E["all"][key]
        print(f"  {key:9s} 1X2 ll {a['ll']:.4f} rps {a['rps']:.4f} brier {a['brier']:.4f} | O/U ll {a['ou_ll']:.4f} | σκορ ll {a.get('score_ll', float('nan')):.4f}")
    for key in BETS:
        b = BETS[key]
        print(f"  {key:9s} ROI κλείσιμο 1Χ2 {b['close']['1x2'].get('roi', 0):+.3f} ({b['close']['1x2']['n']}) O/U {b['close']['ou'].get('roi', 0):+.3f} ({b['close']['ou']['n']})"
              f" | καλύτερη 1Χ2 {b['best']['1x2'].get('roi', 0):+.3f} ({b['best']['1x2']['n']}) O/U {b['best']['ou'].get('roi', 0):+.3f} ({b['best']['ou']['n']})")


if __name__ == "__main__":
    main()
