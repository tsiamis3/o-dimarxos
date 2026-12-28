"""
poisson2k με 1.000.000 παρτίδες ανά ματς (πυρήνας C, p2k.c) και οι κατανομές για τη σελίδα site/p2k.html.

    python scripts/betbuilder/million.py --league GBL --game 1705550771 --out "CHEEKS, ENOCH;JOVIC, STEFAN"
    python scripts/betbuilder/million.py --league GBL --backtest       # έλεγχος: κάθε φετινό ματς μόνο με τα προηγούμενα

Παλιό ματς: μπαίνουν μόνο αγώνες πριν την ημέρα του, και το πραγματικό αποτέλεσμα αποθηκεύεται δίπλα, για σύγκριση.
Έξοδος: site/p2k/<λίγκα>_<κωδικός>.json και site/p2k/index.json
"""
import argparse
import ctypes
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from poisson2k import League, Side

HERE, ROOT = Path(__file__).parent, Path(__file__).resolve().parents[2]
RAW, DIR = ROOT / "data" / "raw", ROOT / "site" / "p2k"
MP, NS, KB, KT = 12, 4, 80, 400
ST = ["pts", "reb", "ast", "fg3"]


def load(league, season=2026):
    """box (όπως το θέλει το League) και πρόγραμμα μιας λίγκας."""
    b, g = pd.read_csv(RAW / f"{league}{season}_box.csv.gz"), pd.read_csv(RAW / f"{league}{season}_games.csv")
    g["played"] = g.played.astype(str).str.lower().isin(["true", "1"])
    b = b.merge(g.rename(columns={"gameCode": "Gamecode"})[["Gamecode", "date", "homecode"]], on="Gamecode")
    m = b.Minutes.astype(str).str.extract(r"^(\d+):(\d+)$").astype(float)
    b["min"] = (m[0] + m[1] / 60).fillna(0)
    b = b.rename(columns={"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast", "FieldGoalsMade3": "fg3", "Player_ID": "pid"})
    return b[b["min"] > 0].sort_values(["date", "Gamecode"]).reset_index(drop=True), g


class Engine:
    _lib = None

    def __init__(self):
        if Engine._lib is None:
            so = Path(tempfile.mkdtemp()) / "p2k.so"
            subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(HERE / "p2k.c"), "-o", str(so), "-lm"], check=True)
            Engine._lib = ctypes.CDLL(str(so))

    def play(self, L, home, away, out=(), n=1_000_000, seed=1, B=None, ingame=True):
        S = [Side(L, t, out, B) for t in (home, away)]
        P, T = np.zeros((2, MP, 16)), np.zeros((2, 6))
        for t, (s, c) in enumerate(zip(S, (home, away))):
            k = len(s.pid)
            P[t, :k] = np.stack([s.w_att, s.w_def, s.w_ast, s.w_orb, s.w_drb, s.trip, s.tov, s.p3, s.fg2, s.fg3, s.ft, s.stl, s.pf, s.n2, s.n3, s.nf], 1)
            T[t] = [*L.defense(c), s.orb_team, s.drb_team, s.ast_team, L.home if t == 0 else 1 / L.home]
        (m1, v1), (m2, v2), lg = L.poss(home), L.poss(away), L.t.poss.mean()
        sd = np.sqrt((v1 + v2) / 2)
        q = L.S.tov / (L.S.a2 + L.S.a3 + .44 * L.S.fta + L.S.tov)
        G = np.array([L.p_stl, L.p_trip, L.q_ft, q, L.p_orb, L.p_ast, L.credit, m1 + m2 - lg, sd, .75 * lg, 1.35 * lg, round(lg * 5 / (L.T / 5)), .25,
                      1 if B and ingame else 0, *(B.conc if B else [1] * 5)])
        H, sc = np.zeros((2, MP, NS, KB), np.int64), np.zeros((2, KT), np.int64)
        M, Tt = np.zeros(KT, np.int64), np.zeros(KT, np.int64)
        ptr = lambda a: a.ctypes.data_as(ctypes.c_void_p)
        np_ = np.array([len(s.pid) for s in S], np.int32)
        P, T, G = (np.ascontiguousarray(a, float) for a in (P, T, G))
        Engine._lib.run(ctypes.c_long(n), ctypes.c_uint64(seed), ptr(np_), ptr(P), ptr(G), ptr(T), ptr(H), ptr(sc), ptr(M), ptr(Tt))
        return S, H / n, sc / n, M / n, Tt / n


def dist(p, lo=0):
    """κόβει τα άδεια άκρα: {o: αρχή, p: [πιθανότητες]}"""
    k = np.flatnonzero(p > 5e-6)
    a, b = k[0], k[-1]
    return {"o": int(a + lo), "p": [float(f"{x:.3g}") for x in p[a:b + 1]]}


def mean(p):
    return float((p * np.arange(len(p))).sum())


class Page:
    """γράφει τις κατανομές ενός αγώνα για το p2k.html"""

    @staticmethod
    def model(S, H, sc, M, T, L, B=None):
        pl = [{"t": t, "pid": p, "h": [dist(H[t, i, k]) for k in range(NS)], "mu": [round(mean(H[t, i, k]), 2) for k in range(NS)],
               **({"trail": B.trail(L, L.byp[p])} if B else {})} for t, s in enumerate(S) for i, p in enumerate(s.pid)]
        return {"p": round(float(M[201:].sum()), 4), "h": round(mean(sc[0]), 1), "a": round(mean(sc[1]), 1),
                "margin": dist(M, -200), "total": dist(T), "sh": dist(sc[0]), "sa": dist(sc[1]), "pl": pl}

    @staticmethod
    def save(league, g, box, L, names, B, out=(), n=1_000_000, tm=None, d=None, E=None):
        """παίζει και τα δύο μοντέλα από n φορές και γράφει τη σελίδα του αγώνα"""
        E = E or Engine()
        r = E.play(L, g.homecode, g.awaycode, out, n)
        S = r[0]
        real = box[box.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid") if g.played else box.iloc[:0].set_index("pid")
        P = {p: {"n": names[p], "min": round(float(s.min[i]), 1), "past": [L.byp[p][{"fg3": "m3"}.get(x, x)].astype(int).tolist()[-30:] for x in ST],
                 "act": [int(real.loc[p, x]) for x in ST] if p in real.index else None} for s in S for i, p in enumerate(s.pid)}
        J = {"lg": league, "id": int(g.gameCode), "d": d or g.date, "tm": tm or str(g.time)[:5], "hn": g.hometeam, "an": g.awayteam, "n": n,
             "out": [names[p] for p in out if L.team.get(p) in (g.homecode, g.awaycode)], "P": P,
             "final": [int(g.homescore), int(g.awayscore)] if g.played else None,
             "models": {"p2k": Page.model(*r, L), "bayes": Page.model(*E.play(L, g.homecode, g.awaycode, out, n, seed=2, B=B), L, B)}}
        DIR.mkdir(exist_ok=True)
        (DIR / f"{league}_{J['id']}.json").write_text(json.dumps(J, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        Page.index(J)
        return J

    @staticmethod
    def index(J, keep_days=7):
        f = DIR / "index.json"
        I = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
        I = [x for x in I if (x["lg"], x["id"]) != (J["lg"], J["id"])] + [{k: J[k] for k in ("lg", "id", "d", "tm", "hn", "an")}]
        # τα βραδινά του NBA σβήνουν μετά από μία εβδομάδα· τα υπόλοιπα μένουν
        lim = str(pd.Timestamp.now().date() - pd.Timedelta(days=keep_days))
        for x in [x for x in I if x["lg"] == "NBA" and x["d"] < lim]:
            (DIR / f"NBA_{x['id']}.json").unlink(missing_ok=True)
            I.remove(x)
        f.write_text(json.dumps(sorted(I, key=lambda x: (x["d"], x["tm"]), reverse=True), ensure_ascii=False), encoding="utf-8")


def backtest(league, n=20_000, start=21):
    box, G = load(league)
    E, R, Q = Engine(), [], []
    days = sorted(G[G.played].date.unique())
    for d in days:
        L = None
        for g in G[(G.date == d) & G.played].itertuples():
            prev = G[(G.date < d) & G.played]
            if min((prev.homecode.eq(c) | prev.awaycode.eq(c)).sum() for c in (g.homecode, g.awaycode)) < 5:
                continue
            L = L or League(box, d)
            here = box[box.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid")
            out = {p for p in L.team.index if L.team[p] in (g.homecode, g.awaycode) and p not in here.index}
            S, H, sc, M, T = E.play(L, g.homecode, g.awaycode, out, n)
            k = np.arange(KT)
            m = (M * (k - 200)).sum()
            R.append((M[201:].sum(), m, np.sqrt((M * (k - 200 - m) ** 2).sum()), mean(T), g.homescore - g.awayscore, g.homescore + g.awayscore))
            for t, s in enumerate(S):
                for i, p in enumerate(s.pid):
                    if p in here.index:
                        Q.append((mean(H[t, i, 0]), here.loc[p, "pts"], H[t, i, 0].cumsum()[max(0, here.loc[p, "pts"] - 1)] if here.loc[p, "pts"] else 0, H[t, i, 0].cumsum()[here.loc[p, "pts"]],
                                  L.byp[p].pts.mean(), mean(H[t, i, 1]), here.loc[p, "reb"]))
    r, q = pd.DataFrame(R, columns=["p", "m", "s", "t", "M", "T"]), pd.DataFrame(Q, columns=["mu", "y", "lo", "hi", "avg", "rmu", "r"])
    print(f"{league}: {len(r)} ματς · νικητής {((r.p > .5) == (r.M > 0)).mean():.0%} (πάντα ο γηπεδούχος {(r.M > 0).mean():.0%}) · Brier {((r.p - (r.M > 0)) ** 2).mean():.3f}")
    print(f"  διαφορά: μέση {r.m.mean():.1f} πραγμ. {r.M.mean():.1f}, MAE {(r.m - r.M).abs().mean():.1f}, σ {r.s.mean():.1f} · σύνολο: {r.t.mean():.1f} πραγμ. {r['T'].mean():.1f}, MAE {(r.t - r['T']).abs().mean():.1f}")
    print(f"  πόντοι παικτών ({len(q)}): μέσο {q.mu.mean():.1f} πραγμ. {q.y.mean():.1f}, MAE {(q.mu - q.y).abs().mean():.2f} (μέσος όρος σεζόν {(q.avg - q.y).abs().mean():.2f}) · ριμπ. {q.rmu.mean():.1f} πραγμ. {q.r.mean():.1f}")
    u = (q.lo + q.hi) / 2
    print("  μέσα στο 80%:", f"{((q.hi >= .1) & (q.lo <= .9)).mean():.0%}", "· ουρές <10%:", f"{(u < .1).mean():.0%}", ">90%:", f"{(u > .9).mean():.0%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", default="GBL"), ap.add_argument("--game", type=int), ap.add_argument("--out", default="")
    ap.add_argument("--n", type=int, default=1_000_000), ap.add_argument("--backtest", action="store_true")
    a = ap.parse_args()
    if a.backtest:
        backtest(a.league)
    if a.game:
        box, G = load(a.league)
        g = next(G[G.gameCode == a.game].itertuples())
        L, nm = League(box, g.date), box.drop_duplicates("pid", keep="last").set_index("pid").Player
        o = [x.strip() for x in a.out.split(";") if x.strip()]
        ids = set(nm[nm.isin(o)].index)
        assert len(ids) == len(o), f"άγνωστο όνομα: {set(o) - set(nm)}"
        names = nm.map(lambda s: " ".join(w[:1].upper() + w[1:].lower() if "." not in w else w for w in " ".join(reversed(s.split(", "))).replace("-", "- ").split()).replace("- ", "-"))
        from bayes2k import Prior
        B = Prior(a.league)
        J = Page.save(a.league, g, box, L, names, B, ids, a.n)
        for k, m in J["models"].items():
            print(k, J["hn"], m["h"], "-", m["a"], J["an"], "νίκη γηπ.", m["p"], "τελικό", J["final"])
            for x in m["pl"]:
                print(f"  {x['t']} {J['P'][x['pid']]['n']:26s} μ.ο. {x['mu']} έγινε {J['P'][x['pid']]['act']}")
