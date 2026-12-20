"""
Oracle · walk-forward αξιολόγηση όλων των λιγκών, και προβλέψεις για τους επόμενους αγώνες.

Τρέχουν δύο oracles στα ίδια δεδομένα:
  oracle     όλοι οι ειδικοί, και η αγορά (η καλύτερη δυνατή πρόβλεψη)
  model      χωρίς την αγορά: μόνο από τα αποτελέσματα. Με αυτό ελέγχεται αν υπάρχει αξία απέναντι στις αποδόσεις
             (με το «oracle» θα ήταν κυκλικό, αφού ήδη περιέχει την αγορά)

Έξοδοι:
  data/oracle/preds.csv.gz     μία γραμμή ανά αγώνα: κάθε ειδικός, τα δύο oracles, η αγορά, το αποτέλεσμα
  data/oracle/report.json      μετρικές ανά λίγκα / μοντέλο, ROI, χρονοσειρές, βάρη
  site/data/oracle.json        το ίδιο, για το dashboard (+ οι επόμενοι αγώνες)

    python scripts/oracle/run.py
"""
import json
import math
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data import Events                     # noqa: E402
from experts import EXPERTS                 # noqa: E402
from oracle import Oracle                   # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "oracle"
SITE = ROOT / "site" / "data" / "oracle.json"
EV_MIN = 0.03            # ελάχιστο αναμενόμενο κέρδος για να «παιχτεί» ένα pick στην προσομοίωση
NAMES = [E.name for E in EXPERTS]


def r(x, n=4):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), n)


class Collector:
    """Μαζεύει τις προβλέψεις κάθε αγώνα σε γραμμές."""

    def __init__(self, tag):
        self.tag, self.rows = tag, {}

    def __call__(self, ev, preds, comb):
        row = self.rows.setdefault(ev.gid, {k: getattr(ev, k) for k in ev._fields})
        if self.tag == "oracle":
            for n, p in preds.items():
                row[f"{n}_ph"] = p.p[0] if p.p else None
                row[f"{n}_pd"] = p.p[1] if p.p and len(p.p) == 3 else None
                row[f"{n}_m"], row[f"{n}_t"] = p.margin, p.total
        p = comb.get("p")
        row[f"{self.tag}_ph"] = p[0] if p else None
        row[f"{self.tag}_pd"] = p[1] if p and len(p) == 3 else None
        row[f"{self.tag}_m"], row[f"{self.tag}_t"] = comb.get("margin"), comb.get("total")
        row[f"{self.tag}_w"] = json.dumps(comb.get("w_win", {}))


def probs_of(df, prefix):
    """Πίνακας πιθανοτήτων [H, (D), A] για ένα μοντέλο."""
    ph = df[f"{prefix}_ph"].astype(float)
    pdw = df.get(f"{prefix}_pd")
    pdw = pdw.astype(float).fillna(0) if pdw is not None else 0 * ph
    return ph, pdw, 1 - ph - pdw


class Report:
    def __init__(self, df):
        self.df = df
        d = df[df.played].copy()
        d["y"] = np.where(d.hs > d.as_, 0, np.where(d.hs == d.as_, 1, 2))
        d["m"], d["t"] = d.hs - d.as_, d.hs + d.as_
        self.d = d

    def metrics(self, d, prefix):
        ph, pdw, pa = probs_of(d, prefix)
        ok = ph.notna()
        if not ok.any():
            return None
        dd, ph, pdw, pa = d[ok], ph[ok], pdw[ok], pa[ok]
        py = np.where(dd.y == 0, ph, np.where(dd.y == 1, pdw, pa))
        fav = np.where((ph >= pa) & (ph >= pdw), 0, np.where(pa >= pdw, 2, 1))
        out = {"n": int(len(dd)), "logloss": r(-np.log(np.clip(py, 1e-6, 1)).mean()), "acc": r((fav == dd.y).mean()),
               "brier": r((((dd.y == 0) - ph) ** 2).mean())}
        for tgt, col in (("m", "mae_margin"), ("t", "mae_total")):
            c = f"{prefix}_{tgt}"
            if c in d and d[c].notna().any():
                e = (d[c] - d[tgt]).abs()
                out[col] = r(e[d[c].notna()].mean(), 2)
        return out

    # ------------------------------------------------------------------ ROI απέναντι στις αποδόσεις κλεισίματος
    def bets(self, d, sd_m, sd_t):
        """Picks του «model» (χωρίς αγορά) όπου EV > EV_MIN. 1 μονάδα το καθένα."""
        rows = []
        ph, pdw, pa = probs_of(d, "model")
        for i, x in enumerate(d.itertuples(index=False)):
            cand = []
            if x.sport == "basket":
                cand += [("ml", "H", ph.iat[i], x.odds_h, x.y == 0), ("ml", "A", pa.iat[i], x.odds_a, x.y == 2)]
                if x.mkt_spread == x.mkt_spread and x.model_m == x.model_m:      # χάντικαπ (NBA)
                    pc = float(norm.cdf((x.model_m + x.mkt_spread) / sd_m[x.league]))
                    cov = x.m + x.mkt_spread
                    cand += [("spread", "H", pc, 1.91, cov > 0 if cov else None), ("spread", "A", 1 - pc, 1.91, cov < 0 if cov else None)]
                if x.mkt_total == x.mkt_total and x.model_t == x.model_t and x.odds_over == x.odds_over:
                    po = float(1 - norm.cdf((x.mkt_total - x.model_t) / sd_t[x.league]))
                    dt = x.t - x.mkt_total
                    cand += [("total", "O", po, x.odds_over, dt > 0 if dt else None), ("total", "U", 1 - po, x.odds_under, dt < 0 if dt else None)]
            else:
                cand += [("ml", "H", ph.iat[i], x.odds_h, x.y == 0), ("ml", "D", pdw.iat[i], x.odds_d, x.y == 1), ("ml", "A", pa.iat[i], x.odds_a, x.y == 2)]
                if x.model_t == x.model_t and x.odds_over == x.odds_over:
                    from scipy.stats import poisson
                    po = float(1 - poisson.cdf(2, max(x.model_t, 0.05)))
                    cand += [("total", "O", po, x.odds_over, x.t > 2.5), ("total", "U", 1 - po, x.odds_under, x.t < 2.5)]
            for mk, side, p, o, win in cand:
                if p == p and o == o and o and o > 1 and p * o - 1 > EV_MIN:
                    pl = 0.0 if win is None else (o - 1 if win else -1.0)
                    rows.append({"league": x.league, "date": x.date, "season": x.season, "mk": mk, "side": side, "p": p, "odds": o, "ev": p * o - 1, "pl": pl})
        return pd.DataFrame(rows)

    def build(self, hedge_weights):
        d = self.d
        res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "ev_min": EV_MIN, "leagues": {}}
        sd_m = d.groupby("league").apply(lambda g: (g.base_m - g.m).std()).to_dict()
        sd_t = d.groupby("league").apply(lambda g: (g.base_t - g.t).std()).to_dict()
        bets = self.bets(d, sd_m, sd_t)
        for lg, g in d.groupby("league"):
            L = {"sport": g.sport.iat[0], "games": int(len(g)), "seasons": sorted(int(s) for s in g.season.unique())}
            # όλοι οι αγώνες, και μόνο όσοι έχουν αποδόσεις (σύγκριση με την αγορά στα ίδια ματς)
            L["all"] = {m: self.metrics(g, m) for m in NAMES + ["model", "oracle"]}
            gm = g[g.market_ph.notna()] if "market_ph" in g else g.iloc[:0]
            L["vs_market"] = {m: self.metrics(gm, m) for m in ["market", "model", "oracle", "elo", "ratings"]} if len(gm) else None
            # χρονοσειρά: μηνιαίο log-loss και ακρίβεια
            g = g.assign(month=g.date.str[:7])
            ts = []
            for mo, gg in g.groupby("month"):
                row = {"m": mo, "n": int(len(gg))}
                for mdl in ("model", "oracle", "market", "elo"):
                    mt = self.metrics(gg, mdl)
                    if mt:
                        row[mdl] = {"ll": mt["logloss"], "acc": mt["acc"], "mae": mt.get("mae_margin")}
                ts.append(row)
            L["monthly"] = ts
            # ROI του «model» απέναντι στην αγορά
            b = bets[bets.league == lg] if len(bets) else bets
            L["bets"] = {}
            for mk, bb in (b.groupby("mk") if len(b) else []):
                bb = bb.sort_values("date")
                cur = bb.groupby("date").pl.sum().cumsum()
                L["bets"][mk] = {"n": int(len(bb)), "won": int((bb.pl > 0).sum()), "units": r(bb.pl.sum(), 2), "roi": r(bb.pl.mean()),
                                 "avg_odds": r(bb.odds.mean(), 2), "by_season": {int(s): r(x.pl.mean()) for s, x in bb.groupby("season")},
                                 "curve": [[k, r(v, 2)] for k, v in cur.items()]}
            L["weights"] = hedge_weights.get(lg, {})
            res["leagues"][lg] = L
        return res, bets


def upcoming(df, n_days=7):
    today = date.today().isoformat()
    u = df[(~df.played) & (df.date >= today)].sort_values("date")
    u = u[u.date <= (pd.Timestamp(today) + pd.Timedelta(days=n_days)).strftime("%Y-%m-%d")]
    keep = ["league", "date", "home", "away", "oracle_ph", "oracle_pd", "oracle_m", "oracle_t", "model_ph", "model_pd", "model_m", "model_t", "market_ph", "market_pd", "oracle_w"]
    out = []
    for x in u[[c for c in keep if c in u]].itertuples(index=False):
        out.append({k: (r(v) if isinstance(v, float) else v) for k, v in x._asdict().items()})
    return out


def main():
    t0 = datetime.now()
    ev = Events()
    df = ev.df
    print(f"{len(df):,} αγώνες, {df.played.sum():,} με αποτέλεσμα, {df.league.nunique()} λίγκες")
    c1, c2 = Collector("oracle"), Collector("model")
    full = Oracle().run(df, c1)
    Oracle(use=[n for n in NAMES if n != "market"]).run(df, c2)
    rows = {g: {**c1.rows[g], **{k: v for k, v in c2.rows[g].items() if k.startswith("model_")}} for g in c1.rows}
    P = pd.DataFrame(rows.values())
    OUT.mkdir(parents=True, exist_ok=True)
    P.to_csv(OUT / "preds.csv.gz", index=False)
    # τα τελικά βάρη του oracle ανά λίγκα/στόχο
    W = {}
    for tgt, h in full.hedge.items():
        for (lg, t, n) in h.lw:
            W.setdefault(lg, {}).setdefault(tgt, {})
        for lg in W:
            names = [n for (l, t, n) in h.lw if l == lg and t == tgt]
            if names:
                W[lg][tgt] = dict(zip(names, np.round(h.weights(lg, tgt, names), 3).tolist()))
    rep, bets = Report(P).build(W)
    rep["upcoming"] = upcoming(P)
    (OUT / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str))
    SITE.parent.mkdir(parents=True, exist_ok=True)
    SITE.write_text(json.dumps(rep, ensure_ascii=False, separators=(",", ":"), default=str))
    print(f"έτοιμο σε {(datetime.now() - t0).seconds}s -> data/oracle/, site/data/oracle.json")
    for lg, L in rep["leagues"].items():
        a, v = L["all"], L["vs_market"]
        f = lambda m: f"{(a.get(m) or {}).get('logloss')}"
        line = f"{lg:5s} n={L['games']:5d}  ll: base {f('base')}  elo {f('elo')}  ratings {f('ratings')}  model {f('model')}  oracle {f('oracle')}"
        if v:
            line += f" | ίδια ματς: market {v['market']['logloss']} model {v['model']['logloss']} oracle {v['oracle']['logloss']}"
        print(line)
        for mk, b in L["bets"].items():
            print(f"        {mk:6s} {b['n']:4d} picks  ROI {100 * b['roi']:+.1f}%  ανά σεζόν {b['by_season']}")


if __name__ == "__main__":
    main()
