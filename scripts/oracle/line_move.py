"""
Μοντέλο «τάσης»: προβλέπει πόσο θα κινηθεί η απόδοση της Pinnacle από πριν το ματς μέχρι το κλείσιμο.

Δεδομένα: football-data.co.uk (data/football/raw/fd/*.csv.gz), σεζόν 2019-20 και μετά (υπάρχουν αποδόσεις κλεισίματος).
Για κάθε αγώνα και κάθε έκβαση (1, Χ, 2):
  στόχος   y = logit(p_close) - logit(p_pre)   της Pinnacle, χωρίς περιθώριο
  features μόνο όσα ξέρουμε πριν το ματς:
           - διαφορά κάθε στοιχηματικής από την Pinnacle (logit), μέση και μέγιστη απόδοση, διασπορά
           - η ίδια η πιθανότητα της Pinnacle, το γκανιότ της
           - over/under 2.5 και ασιατικό χάντικαπ (Pinnacle vs μέση)
           - λίγκα, κατηγορία, μήνας
Μοντέλα (walk-forward: εκπαίδευση σε όλες τις προηγούμενες σεζόν, έλεγχος στην επόμενη):
  ridge     γραμμική παλινδρόμηση (σημείο αναφοράς)
  gbm       gradient boosting (sklearn)
  nn        MLP (PyTorch), cost = -(συσχέτιση) + λ·MSE
Αξιολόγηση: συσχέτιση πρόβλεψης-πραγματικής κίνησης, και στρατηγική: όταν το μοντέλο προβλέπει ότι η πιθανότητα
θα ΑΝΕΒΕΙ (η απόδοση θα πέσει), παίζουμε τώρα στην καλύτερη απόδοση -> CLV απέναντι στο κλείσιμο της Pinnacle και ROI.

    python scripts/oracle/line_move.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parents[2]
FD = ROOT / "data" / "football" / "raw" / "fd"
OUT = ROOT / "data" / "oracle" / "line_move.json"
BOOKS = ["B365", "BW", "IW", "WH", "VC"]          # «μαλακές» στοιχηματικές με αποδόσεις πριν το ματς
SIDES = ["H", "D", "A"]


def fair(o):
    """Αποδόσεις [n,3] -> πιθανότητες χωρίς περιθώριο."""
    i = 1 / o
    return i / i.sum(1, keepdims=True)


lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))


class Dataset:
    """Ένας πίνακας: μία γραμμή ανά (αγώνας, έκβαση)."""

    def __init__(self, first=2019):
        frames = []
        for f in sorted(FD.glob("*.csv.gz")):
            d = pd.read_csv(f, low_memory=False)
            d["div"] = f.name.split(".")[0]
            frames.append(d)
        d = pd.concat(frames, ignore_index=True)
        d = d[d["season"] >= first]
        need = [f"PS{s}" for s in SIDES] + [f"PSC{s}" for s in SIDES] + ["FTHG", "FTAG"]
        d = d.dropna(subset=need)
        d = d[(d[[f"PS{s}" for s in SIDES] + [f"PSC{s}" for s in SIDES]] > 1).all(1)]
        self.m = d.reset_index(drop=True)
        self.build()

    def build(self):
        m = self.m
        ps = m[[f"PS{s}" for s in SIDES]].to_numpy(float)
        psc = m[[f"PSC{s}" for s in SIDES]].to_numpy(float)
        p0, p1 = fair(ps), fair(psc)
        mx = m[[f"Max{s}" for s in SIDES]].to_numpy(float) if "MaxH" in m else ps
        av = m[[f"Avg{s}" for s in SIDES]].to_numpy(float) if "AvgH" in m else ps
        y = np.where(m.FTHG > m.FTAG, 0, np.where(m.FTHG == m.FTAG, 1, 2))
        rows = []
        books = {b: m[[f"{b}{s}" for s in SIDES]].to_numpy(float) for b in BOOKS if f"{b}H" in m}
        bfair = {b: np.where((o > 1).all(1, keepdims=True), fair(np.where(o > 1, o, np.nan)), np.nan) for b, o in books.items()}
        avf = fair(np.where(av > 1, av, np.nan))
        # over/under 2.5 και ασιατικό: Pinnacle vs μέση (πριν)
        def pair(a, b):
            if a not in m or b not in m:
                return np.full(len(m), np.nan)
            x, z = m[a].to_numpy(float), m[b].to_numpy(float)
            return (1 / x) / (1 / x + 1 / z)
        ou_ps, ou_av = pair("P>2.5", "P<2.5"), pair("Avg>2.5", "Avg<2.5")
        ah_ps, ah_av = pair("PAHH", "PAHA"), pair("AvgAHH", "AvgAHA")
        month = pd.to_datetime(m["Date"], dayfirst=True, errors="coerce").dt.month.fillna(0).to_numpy()
        tier = m["div"].str[-1].map({"0": 1, "1": 1, "2": 2}).fillna(1).to_numpy()
        divs = sorted(m["div"].unique())
        for k, s in enumerate(SIDES):
            f = {"side": np.full(len(m), k), "p_ps": p0[:, k], "lg_ps": lg(p0[:, k]),
                 "margin_ps": (1 / ps).sum(1) - 1, "lg_avg_ps": lg(avf[:, k]) - lg(p0[:, k]),
                 "lg_maxodds_ps": np.log(mx[:, k]) - np.log(1 / p0[:, k]),
                 "disp": np.nanstd(np.c_[[lg(bfair[b][:, k]) for b in bfair]].T, 1) if bfair else 0,
                 "ou_diff": lg(ou_av) - lg(ou_ps), "ah_diff": lg(ah_av) - lg(ah_ps), "ou_ps": ou_ps,
                 "month": month, "tier": tier}
            for b in bfair:
                f[f"lg_{b}_ps"] = lg(bfair[b][:, k]) - lg(p0[:, k])
            for dv in divs:
                f[f"div_{dv}"] = (m["div"] == dv).to_numpy(float)
            f.update(y=lg(p1[:, k]) - lg(p0[:, k]), won=(y == k).astype(float), odds_max=mx[:, k], odds_ps=ps[:, k],
                     p_close=p1[:, k], season=m["season"].to_numpy(), mid=np.arange(len(m)))
            rows.append(pd.DataFrame(f))
        self.df = pd.concat(rows, ignore_index=True)
        self.features = [c for c in self.df.columns if c not in ("y", "won", "odds_max", "odds_ps", "p_close", "season", "mid")]


class CorrMLP:
    """MLP με cost = -(συσχέτιση Pearson) + λ·MSE (PyTorch)."""

    def __init__(self, hidden=(64, 32), lam=0.1, epochs=40, lr=1e-3, batch=2048, seed=0):
        self.h, self.lam, self.epochs, self.lr, self.batch, self.seed = hidden, lam, epochs, lr, batch, seed

    def fit(self, X, y):
        import torch
        torch.manual_seed(self.seed)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        self.ys = y.std() + 1e-9
        Xt = torch.tensor((X - self.mu) / self.sd, dtype=torch.float32)
        yt = torch.tensor(y / self.ys, dtype=torch.float32)
        layers, n = [], X.shape[1]
        for h in self.h:
            layers += [torch.nn.Linear(n, h), torch.nn.ReLU(), torch.nn.Dropout(0.1)]
            n = h
        layers += [torch.nn.Linear(n, 1)]
        self.net = torch.nn.Sequential(*layers)
        opt = torch.optim.Adam(self.net.parameters(), lr=self.lr, weight_decay=1e-4)
        for _ in range(self.epochs):
            perm = torch.randperm(len(Xt))
            for i in range(0, len(Xt), self.batch):
                idx = perm[i:i + self.batch]
                p = self.net(Xt[idx]).squeeze(1)
                t = yt[idx]
                pc, tc = p - p.mean(), t - t.mean()
                corr = (pc * tc).sum() / (pc.norm() * tc.norm() + 1e-9)
                loss = -corr + self.lam * ((p - t) ** 2).mean()
                opt.zero_grad(); loss.backward(); opt.step()
        return self

    def predict(self, X):
        import torch
        self.net.eval()
        with torch.no_grad():
            return self.net(torch.tensor((X - self.mu) / self.sd, dtype=torch.float32)).squeeze(1).numpy() * self.ys


def strategy(te, pred, thr):
    """Παίζουμε την έκβαση όταν προβλέπεται άνοδος της πιθανότητας > thr (σε logit) και η μέγιστη απόδοση < 4."""
    pick = (pred > thr) & (te.odds_max < 4) & (te.odds_max > 1)
    t = te[pick]
    clv = t.p_close * t.odds_max - 1
    pl = np.where(t.won == 1, t.odds_max - 1, -1)
    return {"picks": int(pick.sum()), "clv": float(clv.mean()) if len(t) else None, "roi": float(pl.mean()) if len(t) else None,
            "roi_se": float(pl.std() / np.sqrt(len(t))) if len(t) > 1 else None}


def value_strategy(te, pred, thr):
    """Πιθανότητα κλεισίματος που προβλέπουμε = Pinnacle τώρα + προβλεπόμενη κίνηση. Παίζουμε στην καλύτερη απόδοση
    όταν EV = p̂·απόδοση - 1 > thr (μόνο αποδόσεις < 4). pred=0 -> η απλή «καλύτερη απόδοση πάνω από την Pinnacle»."""
    ph = 1 / (1 + np.exp(-(te.lg_ps.to_numpy() + pred)))
    pick = (ph * te.odds_max.to_numpy() - 1 > thr) & (te.odds_max.to_numpy() < 4)
    t = te[pick]
    clv = t.p_close * t.odds_max - 1
    pl = np.where(t.won == 1, t.odds_max - 1, -1)
    n = int(pick.sum())
    return {"picks": n, "clv": float(clv.mean()) if n else None, "roi": float(pl.mean()) if n else None,
            "roi_se": float(pl.std() / np.sqrt(n)) if n > 1 else None, "units": float(pl.sum()) if n else 0.0}


def main():
    ds = Dataset()
    df, F = ds.df, ds.features
    X_all = df[F].fillna(0).to_numpy(float)
    print(f"{df.mid.nunique():,} αγώνες, {len(df):,} γραμμές, {len(F)} features")
    print(f"κίνηση Pinnacle (logit): μέση |Δ| {np.abs(df.y).mean():.3f}, sd {df.y.std():.3f}")
    res = {"n_matches": int(df.mid.nunique()), "features": F, "by_season": {}, "pooled": {}}
    preds = {m: np.full(len(df), np.nan) for m in ("ridge", "gbm", "nn")}
    for s in sorted(df.season.unique())[2:]:
        tr, te = (df.season < s).to_numpy(), (df.season == s).to_numpy()
        Xtr, ytr, Xte = X_all[tr], df.y.to_numpy()[tr], X_all[te]
        preds["ridge"][te] = Ridge(alpha=10).fit(Xtr, ytr).predict(Xte)
        preds["gbm"][te] = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0).fit(Xtr, ytr).predict(Xte)
        preds["nn"][te] = CorrMLP().fit(Xtr, ytr).predict(Xte)
        row = {m: round(float(np.corrcoef(preds[m][te], df.y[te])[0, 1]), 4) for m in preds}
        res["by_season"][int(s)] = row
        print(f"  σεζόν {s}: n={te.sum():6d}  συσχέτιση  ridge {row['ridge']:+.3f}  gbm {row['gbm']:+.3f}  nn {row['nn']:+.3f}", flush=True)
    ok = ~np.isnan(preds["ridge"])
    te = df[ok]
    for m in preds:
        p = preds[m][ok]
        res["pooled"][m] = {"corr": round(float(np.corrcoef(p, te.y)[0, 1]), 4),
                            "strategy": {str(t): strategy(te, p, t) for t in (0.0, 0.02, 0.04, 0.06)}}
        print(f"{m:5s} συσχέτιση εκτός δείγματος {res['pooled'][m]['corr']:+.3f}")
        res["pooled"][m]["value"] = {str(t): value_strategy(te, p, t) for t in (0.0, 0.02, 0.04)}
    res["pooled"]["baseline"] = {"value": {str(t): value_strategy(te, np.zeros(len(te)), t) for t in (0.0, 0.02, 0.04)}}
    print("\nΚαλύτερη απόδοση > προβλεπόμενο κλείσιμο (EV > thr), αποδόσεις < 4:")
    for m in ["baseline", "ridge", "gbm", "nn"]:
        for t, v in res["pooled"][m]["value"].items():
            if v["picks"] > 1:
                print(f"  {m:8s} EV>{t}: {v['picks']:6d} picks  CLV {100 * v['clv']:+.2f}%  ROI {100 * v['roi']:+.2f}% ± {100 * v['roi_se']:.1f}  ({v['units']:+.0f} μον.)")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
