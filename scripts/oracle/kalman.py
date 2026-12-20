"""
Oracle · ειδικοί Kalman και σύγκρισή τους με τους υπάρχοντες (Elo, Ratings, Oracle, αγορά).

Δύο ειδικοί, κάθε ομάδα έχει εκτίμηση ΚΑΙ αβεβαιότητα (διασπορά P):
  KalmanWin   δύναμη μ ανά ομάδα (logit). p = σ(μ_h − μ_a + h). Μέτρηση: νίκη/ισοπαλία/ήττα (extended Kalman,
              θόρυβος μέτρησης 1/(p(1−p)) = 1/πληροφορία Fisher). Το «Elo με αβεβαιότητα».
  KalmanPts   επίθεση o και άμυνα d ανά ομάδα (πόντοι/γκολ πάνω από τον μέσο όρο της λίγκας). Μετρήσεις: πόντοι
              γηπεδούχου = βάση + o_h + d_a + θόρυβος, φιλοξενούμενου = βάση + o_a + d_h + θόρυβος (γραμμικό Kalman).
              Το «Ratings με αβεβαιότητα»: το βήμα μάθησης είναι K = P/(P+R) και όχι σταθερό.

Υπερπαράμετροι (fit με walk-forward log-loss, ξεχωριστά ανά ομάδα λιγκών):
  P0    αρχική διασπορά νέας ομάδας         q     αύξηση διασποράς ανά μέρα χωρίς αγώνα
  rho   επαναφορά προς τον μέσο όρο σε νέα σεζόν (μ ← rho·μ)     qoff  επιπλέον διασπορά σε νέα σεζόν
  h     πλεονέκτημα έδρας (KalmanWin)        R     διασπορά θορύβου μέτρησης (KalmanPts, ως κλάσμα της διασποράς της λίγκας)

Fit: στην πρώτη αξιολογούμενη σεζόν κάθε λίγκας. Test: οι επόμενες σεζόν, στους ΙΔΙΟΥΣ αγώνες με τα υπάρχοντα μοντέλα
(data/oracle/preds.csv.gz). Έξοδος: data/oracle/kalman.json

    python scripts/oracle/kalman.py
"""
import itertools
import json
import math
import sys
from collections import defaultdict
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import Events                       # noqa: E402
from experts import Expert, LeagueContext, Pred  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "oracle" / "kalman.json"
GROUPS = {"NBA": ["NBA"], "Ευρώπη μπάσκετ": ["E", "U", "GBL", "WBL2"], "Ποδόσφαιρο": ["E0", "SP1", "I1", "D1", "F1", "G1"]}


def days(d):
    return date.fromisoformat(d[:10]).toordinal()


class TeamState:
    """Εκτίμηση + διασπορά ανά ομάδα, με αύξηση διασποράς στον χρόνο και επαναφορά σε νέα σεζόν."""

    def __init__(self, P0, q, rho, qoff, keys=("x",)):
        self.P0, self.q, self.rho, self.qoff, self.keys = P0, q, rho, qoff, keys
        self.x = defaultdict(float)          # (λίγκα, ομάδα, κλειδί) -> εκτίμηση
        self.P = {}                          # (λίγκα, ομάδα, κλειδί) -> διασπορά
        self.last = {}                       # (λίγκα, ομάδα) -> (ημέρα, σεζόν) τελευταίου αγώνα

    def touch(self, lg, team, day, season):
        """Βήμα πρόβλεψης: πριν από κάθε αγώνα η διασπορά μεγαλώνει ανάλογα με τον χρόνο που πέρασε."""
        k = (lg, team)
        if k not in self.last:
            for c in self.keys:
                self.P[(lg, team, c)] = self.P0
        else:
            d0, s0 = self.last[k]
            for c in self.keys:
                kk = (lg, team, c)
                if season != s0:             # νέα σεζόν: πιο κοντά στον μέσο όρο, πιο αβέβαιοι
                    self.x[kk] *= self.rho
                    self.P[kk] += self.qoff
                else:
                    self.P[kk] += self.q * max(0, day - d0)
        self.last[k] = (day, season)


class KalmanWin(Expert):
    name = "kwin"

    def __init__(self, P0=0.3, q=2e-4, rho=0.7, qoff=0.05, h=0.15):
        self.s = TeamState(P0, q, rho, qoff)
        self.h = h

    def _get(self, ev):
        day = days(ev.date)
        for t in (ev.home, ev.away):
            self.s.touch(ev.league, t, day, ev.season)
        kh, ka = (ev.league, ev.home, "x"), (ev.league, ev.away, "x")
        return kh, ka, self.s.x[kh] - self.s.x[ka] + self.h, self.s.P[kh] + self.s.P[ka]

    def predict(self, ev, ctx):
        _, _, z, v = self._get(ev)
        z /= math.sqrt(1 + math.pi * v / 8)  # αβεβαιότητα στη διαφορά -> πιο «μαλακή» πιθανότητα (προσέγγιση probit)
        q = 1 / (1 + math.exp(-z))
        if ev.sport == "basket":
            return Pred(p=[q, 1 - q])
        pd_ = ctx.get(ev)["draw"] * 1.25 * (1 - abs(2 * q - 1)) ** 0.7     # όπως στο Elo
        return Pred(p=[max(0.02, q - pd_ / 2), pd_, max(0.02, 1 - q - pd_ / 2)])

    def update(self, ev, ctx):
        kh, ka, z, v = self._get(ev)
        p = 1 / (1 + math.exp(-z))
        y = 1.0 if ev.hs > ev.as_ else 0.0 if ev.hs < ev.as_ else 0.5
        F = p * (1 - p)                                  # πληροφορία Fisher του αγώνα
        for k, sgn in ((kh, 1), (ka, -1)):
            P = self.s.P[k]
            K = P / (F * v + 1)                          # Kalman gain
            self.s.x[k] += sgn * K * (y - p)
            self.s.P[k] = P - P * P * F / (F * v + 1)


class KalmanPts(Expert):
    name = "kpts"

    def __init__(self, P0=0.3, q=2e-4, rho=0.6, qoff=0.05, R=1.0):
        # οι διασπορές είναι σε μονάδες «διασπορά λίγκας» (vm/2): ίδιες τιμές για μπάσκετ και ποδόσφαιρο
        self.s = TeamState(P0, q, rho, qoff, keys=("o", "d"))
        self.R = R

    def _get(self, ev, ctx):
        day = days(ev.date)
        for t in (ev.home, ev.away):
            self.s.touch(ev.league, t, day, ev.season)
        c = ctx.get(ev)
        L, x, P = ev.league, self.s.x, self.s.P
        oh, dh, oa, da = (L, ev.home, "o"), (L, ev.home, "d"), (L, ev.away, "o"), (L, ev.away, "d")
        mh, ma = c["mh"] + x[oh] + x[da], c["ma"] + x[oa] + x[dh]
        return c, (oh, da, oa, dh), mh, ma

    def predict(self, ev, ctx):
        c, (oh, da, oa, dh), mh, ma = self._get(ev, ctx)
        lo = 0.15 if ev.sport == "football" else 30
        mh, ma = max(lo, mh), max(lo, ma)
        if ev.sport == "basket":
            u = c["vm"] / 2
            P = self.s.P
            sd = math.sqrt(c["vm"] + u * (P[oh] + P[da] + P[oa] + P[dh]))   # θόρυβος αγώνα + αβεβαιότητα ratings
            ph = float(norm.cdf((mh - ma) / sd))
            return Pred(mh, ma, [ph, 1 - ph])
        return Pred(mh, ma, ctx.probs(ev, mh, ma))

    def update(self, ev, ctx):
        c, (oh, da, oa, dh), mh, ma = self._get(ev, ctx)
        u = c["vm"] / 2                                  # μονάδα διασποράς: ο θόρυβος ενός σκορ
        x, P = self.s.x, self.s.P
        for (a, b), z, m in (((oh, da), ev.hs, mh), ((oa, dh), ev.as_, ma)):
            S = P[a] + P[b] + self.R                     # διασπορά της πρόβλεψης (σε μονάδες u)
            e = (z - m) / math.sqrt(u)                   # λάθος πρόβλεψης, κανονικοποιημένο
            for k in (a, b):
                K = P[k] / S
                x[k] += K * e * math.sqrt(u)
                P[k] -= K * P[k]


# ---------------------------------------------------------------------------- walk-forward
def run_expert(df, make):
    """Ίδια λογική με το Oracle: ανά μέρα πρώτα όλες οι προβλέψεις, μετά η μάθηση. Επιστρέφει {gid: Pred}."""
    ctx, ex, out = LeagueContext(), make(), {}
    for _, day in df.groupby("date", sort=True):
        done = []
        for ev in day.itertuples(index=False):
            out[ev.gid] = ex.predict(ev, ctx)
            if ev.played:
                done.append(ev)
        for ev in done:
            ex.update(ev, ctx)
            ctx.update(ev)
    return out


def losses(df, ph, pdw=None):
    """log-loss ανά αγώνα."""
    y = np.where(df.hs > df.as_, 0, np.where(df.hs == df.as_, 1, 2))
    pdw = np.zeros(len(df)) if pdw is None else pdw
    pa = 1 - ph - pdw
    py = np.where(y == 0, ph, np.where(y == 1, pdw, pa))
    return -np.log(np.clip(py, 1e-6, 1))


def logloss(df, ph, pdw=None):
    return float(losses(df, ph, pdw).mean())


def score(df, preds):
    """log-loss των προβλέψεων ενός ειδικού στο df (μόνο παιγμένοι αγώνες)."""
    P = [preds[g] for g in df.gid]
    ph = np.array([p.p[0] for p in P])
    pdw = np.array([p.p[1] if len(p.p) == 3 else 0 for p in P])
    return logloss(df, ph, pdw)


GRID = {
    "kwin": {"P0": [0.3, 0.7, 1.2], "q": [0, 5e-4, 2e-3], "rho": [0.3, 0.6, 0.9], "qoff": [0.0, 0.1, 0.3], "h": [0.15, 0.3, 0.45]},
    "kpts": {"P0": [0.3, 0.8, 1.5], "q": [0, 1e-3, 4e-3], "rho": [0.3, 0.6, 0.9], "qoff": [0.0, 0.1, 0.3], "R": [1.0]},
}
CLS = {"kwin": KalmanWin, "kpts": KalmanPts}


def _try(args):
    name, params, df, tune = args
    pr = run_expert(df, lambda: CLS[name](**params))
    return params, score(tune, pr)


def fit(name, df, tune, pool):
    keys = list(GRID[name])
    combos = [dict(zip(keys, v)) for v in itertools.product(*GRID[name].values())]
    res = pool.map(_try, [(name, c, df, tune) for c in combos])
    return min(res, key=lambda r: r[1])


def main():
    ev = Events().df
    old = pd.read_csv(ROOT / "data" / "oracle" / "preds.csv.gz")
    old = old[old.played].set_index("gid")
    report = {}
    with Pool(2) as pool:
        for grp, lgs in GROUPS.items():
            df = ev[ev.league.isin(lgs)].reset_index(drop=True)
            pl = df[df.played]
            first = pl.groupby("league").season.transform("min")
            tune = pl[pl.season == first + 1]                    # σεζόν για fit (η πρώτη είναι «ζέσταμα»)
            test = pl[pl.season > first + 1]
            if grp == "NBA":                                     # NBA: μόνο 2 σεζόν -> fit στο 1ο μισό της τρέχουσας
                tune = pl[pl.season == first]
                test = pl[pl.season > first]
            best, fitted = {}, {}
            for name in ("kwin", "kpts"):
                params, ll = fit(name, df, tune, pool)
                best[name] = params
                fitted[name] = run_expert(df, lambda: CLS[name](**params))
                print(f"{grp:15s} {name}: fit log-loss {ll:.4f}  {params}", flush=True)
            # σύγκριση στους ίδιους αγώνες του test
            t = test[test.gid.isin(old.index)]
            o = old.loc[t.gid]
            rows = {}
            for col, lab in (("elo", "Elo"), ("ratings", "Ratings"), ("model", "Oracle χωρίς αγορά"), ("oracle", "Oracle"), ("market", "Αγορά")):
                ok = o[f"{col}_ph"].notna().to_numpy()
                rows[lab] = (o[f"{col}_ph"].to_numpy(), o[f"{col}_pd"].fillna(0).to_numpy(), ok)
            for name, lab in (("kwin", "Kalman νίκης"), ("kpts", "Kalman πόντων")):
                P = [fitted[name][g] for g in t.gid]
                rows[lab] = (np.array([p.p[0] for p in P]), np.array([p.p[1] if len(p.p) == 3 else 0 for p in P]), np.ones(len(t), bool))
            mk = rows["Αγορά"][2]
            res = {"n": int(len(t)), "n_market": int(mk.sum()), "params": best, "all": {}, "with_market": {}}
            for lab, (ph, pdw, ok) in rows.items():
                if lab != "Αγορά":
                    res["all"][lab] = round(logloss(t[ok], ph[ok], pdw[ok]), 4)
                if mk.any():
                    m2 = mk & ok
                    res["with_market"][lab] = round(logloss(t[m2], ph[m2], pdw[m2]), 4)
            # MAE διαφοράς και συνόλου (όπου υπάρχει)
            mae = {}
            for col, lab in (("ratings", "Ratings"), ("model", "Oracle χωρίς αγορά"), ("market", "Αγορά")):
                for tg, sc in (("m", t.hs - t.as_), ("t", t.hs + t.as_)):
                    v = o[f"{col}_{tg}"].to_numpy()
                    ok = ~np.isnan(v)
                    if ok.any():
                        mae.setdefault(lab, {})[tg] = round(float(np.abs(v[ok] - sc.to_numpy()[ok]).mean()), 2)
            P = [fitted["kpts"][g] for g in t.gid]
            mae["Kalman πόντων"] = {"m": round(float(np.mean(np.abs(np.array([p.margin for p in P]) - (t.hs - t.as_)))), 2),
                                    "t": round(float(np.mean(np.abs(np.array([p.total for p in P]) - (t.hs + t.as_)))), 2)}
            res["mae"] = mae
            # σημαντικότητα: διαφορά log-loss ανά αγώνα (ίδιοι αγώνες), μέση τιμή ± τυπικό σφάλμα
            sig = {}
            for a in ("Kalman νίκης", "Kalman πόντων"):
                for b in ("Elo", "Ratings", "Oracle χωρίς αγορά"):
                    ok = rows[b][2]
                    dl = losses(t[ok], rows[a][0][ok], rows[a][1][ok]) - losses(t[ok], rows[b][0][ok], rows[b][1][ok])
                    sig[f"{a} − {b}"] = [round(float(dl.mean()), 4), round(float(dl.std() / math.sqrt(len(dl))), 4)]
            res["diff"] = sig
            report[grp] = res
            print(json.dumps({grp: {k: res[k] for k in ("n", "params", "all", "with_market", "diff")}}, ensure_ascii=False, indent=1), flush=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
