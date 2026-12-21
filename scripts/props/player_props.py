"""
NBA props v2: πρόβλεψη πόντων / ριμπάουντ / ασίστ ανά παίκτη για τους επόμενους αγώνες, με απόντες συμπαίκτες.
ΠΡΟΤΑΣΕΙΣ (δεν ελέγχονται με αποδόσεις): παίκτες όπου τα μοντέλα περιμένουν αισθητά περισσότερα από τον μέσο όρο τους.
(Η πρώτη, γρήγορη εκδοχή: player_props_v1.py)

Στόχος όλων των μοντέλων: Δ = (απόδοση στον αγώνα) − (μέσος όρος σεζόν πριν τον αγώνα). Πρόβλεψη = μέσος όρος + Δ̂.

Χαρακτηριστικά (μόνο από ΠΡΟΗΓΟΥΜΕΝΟΥΣ αγώνες):
  παίκτης    μέσοι όροι σεζόν, αποκλίσεις τελευταίων 5 και εκθετικού (span 6) για λεπτά, πόντους, ριμπ., ασίστ, usage
             (FGA + 0.44·FTA + TOV ανά λεπτό), ποσοστό βασικού στα τελ. 5, αγώνες, θέση (G/F/C)
  ομάδα      ρυθμός (κατοχές/αγώνα) ομάδας και αντιπάλου, πόντοι που δέχεται ο αντίπαλος, μέρες ξεκούρασης, έδρα
  απόντες    άθροισμα λεπτών / πόντων / ριμπ. / ασίστ / usage των απόντων της rotation, και μόνο της ίδιας θέσης,
             μερίδιο λεπτών του παίκτη στους παρόντες

Μοντέλα:
  1. TimeSeries   ridge στις αποκλίσεις τελ.5 / εκθετικού + μερίδιο·παραγωγή απόντων (fit, όχι με το χέρι)
  2. FeedForward  MLP (128-64) σε όλα τα χαρακτηριστικά, μέσος όρος 5 seeds
  3. GNN          2 στρώματα message passing σε γράφο ανά αγώνα: κόμβοι η rotation ΚΑΙ των δύο ομάδων (παρόντες και
                  απόντες), μηνύματα από συμπαίκτες-παρόντες (μέσος), συμπαίκτες-απόντες (άθροισμα), αντιπάλους (μέσος)·
                  5 seeds (PyTorch)
Έλεγχος: walk-forward σε 4 διαστήματα 2 εβδομάδων (εκπαίδευση μόνο με ό,τι προηγείται). Αναφέρεται το MAE και η
διαφορά από τον μέσο όρο σεζόν ανά εμφάνιση, με τυπικό σφάλμα.

    python scripts/props/player_props.py            # έλεγχος + προβλέψεις -> site/props.json
    python scripts/props/player_props.py --fast     # χωρίς walk-forward
"""
import argparse
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "site" / "props.json"
ATH, ET = ZoneInfo("Europe/Athens"), ZoneInfo("America/New_York")
STATS = ["pts", "reb", "ast"]
ROT = 10                                       # rotation: οι 10 με τα περισσότερα λεπτά
SEEDS = 5
POS = {"Guard": 0, "Forward": 1, "Center": 2}
PK = ["min", "pts", "reb", "ast", "usg"]       # ποσότητες ανά παίκτη (ίδια σειρά παντού)


def mins(s):
    try:
        m, sec = str(s).split(":")
        return int(m) + int(sec) / 60
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------- δεδομένα
class Data:
    def __init__(self):
        B, G = [], []
        for s in (2025, 2026):
            b, g = pd.read_csv(RAW / f"NBA{s}_box.csv.gz"), pd.read_csv(RAW / f"NBA{s}_games.csv")
            b["season"], g["season"] = s, s
            B.append(b), G.append(g)
        self.games = pd.concat(G, ignore_index=True)
        self.games["played"] = self.games.played.astype(str).str.lower().isin(["true", "1"])
        b = pd.concat(B, ignore_index=True)
        b = b.merge(self.games[["gameCode", "date", "homecode", "awaycode"]].rename(columns={"gameCode": "Gamecode"}),
                    on="Gamecode")
        b["min"] = b.Minutes.map(mins)
        b = b.rename(columns={"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast"})
        b["fga"] = b.FieldGoalsAttempted2 + b.FieldGoalsAttempted3
        b["usg"] = np.where(b["min"] > 0, (b.fga + 0.44 * b.FreeThrowsAttempted + b.Turnovers) / b["min"].clip(lower=1), 0)
        b["home"] = (b.Team == b.homecode).astype(int)
        b["play"] = (b.IsPlaying == 1) & (b["min"] > 0)
        self.box = b.sort_values(["date", "Gamecode"]).reset_index(drop=True)
        bio = pd.read_csv(RAW / "NBA_bio.csv")
        self.pos = {p: POS.get(x, 1) for p, x in zip(bio.pid, bio.position)}
        inj = pd.read_csv(RAW / "NBA_injuries.csv")
        self.out = inj[inj.status == "Out"]
        self.names = self.box.drop_duplicates("Player_ID", keep="last").set_index("Player_ID").Player.map(
            lambda s: " ".join(reversed(str(s).split(", "))))

    def walk(self):
        """Χρονολογικό πέρασμα. Για κάθε αγώνα και πλευρά: rotation, ποιοι έπαιξαν, χαρακτηριστικά ΠΡΙΝ τον αγώνα,
        στόχοι. Μετά τον αγώνα ενημερώνει το ιστορικό."""
        hist, team_hist, last_day, roster = {}, {}, {}, {}
        games = []
        for gc, gb in self.box.groupby("Gamecode", sort=False):
            season, day = int(gb.season.iloc[0]), gb.date.iloc[0]
            teams = list(gb.Team.unique())
            if len(teams) != 2:
                continue
            G = {"gc": gc, "date": day, "season": season, "sides": []}
            for team in teams:
                opp = teams[1] if team == teams[0] else teams[0]
                tb = gb[gb.Team == team]
                G["sides"].append(self.side(season, team, opp, int(tb.home.iloc[0]), day, hist, team_hist, last_day, roster,
                                            present={p for p, pl in zip(tb.Player_ID, tb.play) if pl},
                                            targets={x.Player_ID: (x.pts, x.reb, x.ast) for x in tb.itertuples() if x.play}))
            games.append(G)
            for x in gb.itertuples():
                if x.play:
                    hist.setdefault((season, x.Player_ID), []).append((x.min, x.pts, x.reb, x.ast, x.usg, x.IsStarter))
                    roster.setdefault((season, x.Team), set()).add(x.Player_ID)
                    for (s2, t2), ps in roster.items():          # μεταγραφή: ο παίκτης φεύγει από την παλιά ομάδα
                        if s2 == season and t2 != x.Team:
                            ps.discard(x.Player_ID)
            for team in teams:
                tb, ob = gb[gb.Team == team], gb[gb.Team != team]
                poss = tb.fga.sum() + 0.44 * tb.FreeThrowsAttempted.sum() + tb.Turnovers.sum() - tb.OffensiveRebounds.sum()
                team_hist.setdefault((season, team), []).append((poss, ob.pts.sum()))
                last_day[(season, team)] = day
        self.hist, self.team_hist, self.last_day, self.roster = hist, team_hist, last_day, roster
        return games

    def pf(self, hist, season, pid):
        h = hist.get((season, pid), [])
        if len(h) < 3:
            return None
        a = np.array(h, float)
        ew = pd.DataFrame(a[:, :5]).ewm(span=6).mean().iloc[-1].to_numpy()
        return {"n": len(a), "s": a[:, :5].mean(0), "l5": a[-5:, :5].mean(0), "ew": ew, "st": a[-5:, 5].mean(),
                "pos": self.pos.get(pid, 1)}

    def side(self, season, team, opp, home, day, hist, team_hist, last_day, roster, present, targets=None):
        feats = {p: self.pf(hist, season, p) for p in roster.get((season, team), set())}
        rot = sorted([p for p, f in feats.items() if f is not None], key=lambda p: -feats[p]["s"][0])[:ROT]
        th, oh = team_hist.get((season, team), []), team_hist.get((season, opp), [])
        ld = last_day.get((season, team))
        ctx = {"home": home,
               "pace": np.mean([x[0] for x in th]) if len(th) >= 3 else np.nan,
               "opp_pace": np.mean([x[0] for x in oh]) if len(oh) >= 3 else np.nan,
               "opp_allowed": np.mean([x[1] for x in oh]) if len(oh) >= 3 else np.nan,
               "rest": min(4, (pd.Timestamp(day) - pd.Timestamp(ld)).days) if ld else 3}
        return {"team": team, "opp": opp, "rot": rot, "present": present, "feats": feats, "ctx": ctx, "targets": targets or {}}


# ---------------------------------------------------------------------------- χαρακτηριστικά
NODE_COLS = (["n", "st"] + [f"s_{k}" for k in PK] + [f"l5d_{k}" for k in PK] + [f"ewd_{k}" for k in PK]
             + ["G", "F", "C", "home", "pace", "opp_pace", "opp_allowed", "rest"])
ABS_COLS = ["abs_min", "abs_pts", "abs_reb", "abs_ast", "abs_usg", "same_min", "same_pts", "share"]
FF_COLS = NODE_COLS + ABS_COLS


def node_vec(f, ctx):
    return np.array([f["n"], f["st"], *f["s"], *(f["l5"] - f["s"]), *(f["ew"] - f["s"]), *np.eye(3)[f["pos"]],
                     ctx["home"], ctx["pace"], ctx["opp_pace"], ctx["opp_allowed"], ctx["rest"]], float)


def table(games):
    """Μία γραμμή ανά παίκτη της rotation που έπαιξε."""
    rows = []
    for G in games:
        for S in G["sides"]:
            rot, pres, F = S["rot"], S["present"], S["feats"]
            absent = [q for q in rot if q not in pres]
            pres_min = max(1.0, sum(F[q]["s"][0] for q in rot if q in pres))
            for p in rot:
                if p not in pres or p not in S["targets"]:
                    continue
                f = F[p]
                a = np.sum([F[q]["s"] for q in absent], 0) if absent else np.zeros(5)
                same = [q for q in absent if F[q]["pos"] == f["pos"]]
                sp = np.sum([F[q]["s"] for q in same], 0) if same else np.zeros(5)
                r = dict(zip(NODE_COLS, node_vec(f, S["ctx"])))
                r.update(dict(zip(ABS_COLS, [*a, sp[0], sp[1], f["s"][0] / pres_min])))
                r.update({"date": G["date"], "pid": p, "team": S["team"]})
                for i, s in enumerate(STATS):
                    r[f"y_{s}"] = S["targets"][p][i] - f["s"][i + 1]
                rows.append(r)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------- μοντέλα
class TimeSeries:
    name = "Χρονοσειρά"

    @staticmethod
    def _x(D, k):
        return np.column_stack([D[f"l5d_{k}"], D[f"ewd_{k}"], D["share"] * D[f"abs_{k}"], D["share"] * D["same_pts"],
                                D["l5d_min"], D["ewd_min"]])

    def fit(self, D):
        from sklearn.linear_model import Ridge
        self.m = {s: Ridge(alpha=1.0).fit(self._x(D, PK[i + 1]), D[f"y_{s}"]) for i, s in enumerate(STATS)}
        return self

    def predict(self, D):
        return np.column_stack([self.m[s].predict(self._x(D, PK[i + 1])) for i, s in enumerate(STATS)])


class FeedForward:
    name = "Feedforward"

    def fit(self, D):
        from sklearn.neural_network import MLPRegressor
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        self.med = D[FF_COLS].median()
        X, Y = D[FF_COLS].fillna(self.med), D[[f"y_{s}" for s in STATS]]
        self.ms = [make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(128, 64), alpha=1e-2, max_iter=200,
                                                                early_stopping=True, random_state=sd)).fit(X, Y)
                   for sd in range(SEEDS)]
        return self

    def predict(self, D):
        X = D[FF_COLS].fillna(self.med)
        return np.mean([m.predict(X) for m in self.ms], 0)


class GNN:
    """2 στρώματα: h' = ReLU(W_s h + W_t·mean(συμπαίκτες παρόντες) + W_a·sum(συμπαίκτες απόντες) + W_o·mean(αντίπαλοι))."""
    name = "GNN"

    def __init__(self, hidden=48, epochs=25):
        import torch
        torch.set_num_threads(2)
        self.t, self.H, self.E = torch, hidden, epochs

    def graphs(self, games, train=True):
        out = []
        for G in games:
            X, side, pres, Y, mask, keys = [], [], [], [], [], []
            for si, S in enumerate(G["sides"]):
                for p in S["rot"]:
                    f = S["feats"][p]
                    tg = S["targets"].get(p)
                    X.append(node_vec(f, S["ctx"]))
                    side.append(si)
                    pres.append(p in S["present"])
                    Y.append([tg[i] - f["s"][i + 1] for i in range(3)] if tg else [0, 0, 0])
                    mask.append(bool(p in S["present"] and (tg is not None or not train)))
                    keys.append((S["team"], p))
            if len(X) >= 4:
                out.append({"X": np.array(X, float), "side": np.array(side), "pres": np.array(pres, float),
                            "Y": np.array(Y, float), "mask": np.array(mask), "keys": keys})
        return out

    def _adj(self, g):
        t = self.t
        side, pres = t.tensor(g["side"]), t.tensor(g["pres"], dtype=t.float32)
        same = (side[:, None] == side[None, :]).float()
        tm = same - t.eye(len(side))
        norm = lambda A: A / A.sum(1, keepdim=True).clamp(min=1)
        return norm(tm * pres[None, :]), tm * (1 - pres[None, :]), norm((1 - same) * pres[None, :])

    def _net(self, d_in):
        nn = self.t.nn
        return nn.ModuleList([nn.ModuleDict({k: nn.Linear(d_in if l == 0 else self.H, self.H) for k in "stao"})
                              for l in range(2)] + [nn.Linear(self.H, 3)])

    def _fwd(self, net, X, A):
        h = X
        for l in range(2):
            m = net[l]
            h = self.t.relu(m["s"](h) + A[0] @ m["t"](h) + 0.3 * (A[1] @ m["a"](h)) + A[2] @ m["o"](h))
        return net[2](h)

    def fit(self, games):
        t = self.t
        gs = self.graphs(games)
        allX = np.concatenate([g["X"] for g in gs])
        self.med = np.nanmedian(allX, 0)
        Xf = np.where(np.isnan(allX), self.med, allX)
        self.mu, self.sd = Xf.mean(0), Xf.std(0) + 1e-6
        data = [(self.prep(g["X"]), self._adj(g), t.tensor(g["Y"], dtype=t.float32), t.tensor(g["mask"])) for g in gs]
        self.nets = []
        for sd in range(SEEDS):
            t.manual_seed(sd)
            net = self._net(allX.shape[1])
            opt = t.optim.Adam(net.parameters(), 2e-3, weight_decay=1e-4)
            rng = np.random.default_rng(sd)
            for _ in range(self.E):
                for idx in np.array_split(rng.permutation(len(data)), max(1, len(data) // 32)):
                    loss = sum(((self._fwd(net, X, A) - Y)[M] ** 2).mean() for X, A, Y, M in (data[i] for i in idx) if M.any())
                    opt.zero_grad(), (loss / len(idx)).backward(), opt.step()
            self.nets.append(net)
        return self

    def prep(self, X):
        return self.t.tensor((np.where(np.isnan(X), self.med, X) - self.mu) / self.sd, dtype=self.t.float32)

    def predict_graphs(self, gs):
        """{(ομάδα, παίκτης): Δ̂} για κάθε παρόντα κόμβο."""
        out = {}
        with self.t.no_grad():
            for g in gs:
                X, A = self.prep(g["X"]), self._adj(g)
                P = np.mean([self._fwd(n, X, A).numpy() for n in self.nets], 0)
                out.update({k: p for k, pr, p in zip(g["keys"], g["pres"], P) if pr})
        return out


# ---------------------------------------------------------------------------- έλεγχος
def evaluate(games, D, folds=4, days=14):
    end = pd.Timestamp(D.date.max())
    start = (end - pd.Timedelta(days=days * folds)).strftime("%Y-%m-%d")
    diffs = {k: [] for k in ("Χρονοσειρά", "Feedforward", "GNN")}
    for f in range(folds, 0, -1):
        a = (end - pd.Timedelta(days=days * f)).strftime("%Y-%m-%d")
        b = (end - pd.Timedelta(days=days * (f - 1)) + pd.Timedelta(days=1 if f == 1 else 0)).strftime("%Y-%m-%d")
        tr, te = D[D.date < a], D[(D.date >= a) & (D.date < b)]
        Y = te[[f"y_{s}" for s in STATS]].to_numpy()
        gnn = GNN().fit([G for G in games if G["date"] < a])
        PG = gnn.predict_graphs(gnn.graphs([G for G in games if a <= G["date"] < b]))
        P = {"Χρονοσειρά": TimeSeries().fit(tr).predict(te), "Feedforward": FeedForward().fit(tr).predict(te),
             "GNN": np.array([PG.get((r.team, r.pid), np.zeros(3)) for r in te.itertuples()])}
        for k, p in P.items():
            diffs[k].append(np.abs(p - Y) - np.abs(Y))       # < 0: καλύτερο από τον μέσο όρο σεζόν
        print(f"  διάστημα {a} – {b}: {len(te)} εμφανίσεις", flush=True)
    base = np.abs(D[D.date >= start][[f"y_{s}" for s in STATS]].to_numpy()).mean(0)
    rep = {"mae": {"Μέσος όρος σεζόν": [round(float(x), 3) for x in base]}, "diff": {}}
    for k, v in diffs.items():
        d = np.concatenate(v)
        rep["mae"][k] = [round(float(base[i] + d[:, i].mean()), 3) for i in range(3)]
        rep["diff"][k] = [[round(float(d[:, i].mean()), 3), round(float(d[:, i].std() / np.sqrt(len(d))), 3)] for i in range(3)]
    rep["n"] = int(sum(len(x) for x in diffs["GNN"]))
    return rep


# ---------------------------------------------------------------------------- επόμενοι αγώνες
def main(fast=False, hours=30):
    t0 = time.time()
    data = Data()
    games = data.walk()
    D = table(games)
    print(f"εμφανίσεις {len(D)}, αγώνες {len(games)} ({time.time() - t0:.0f}s)", flush=True)
    rep = None if fast else evaluate(games, D)
    if rep:
        print(json.dumps(rep, ensure_ascii=False), flush=True)
    ts, ff, gnn = TimeSeries().fit(D), FeedForward().fit(D), GNN().fit(games)
    print(f"τελική εκπαίδευση ({time.time() - t0:.0f}s)", flush=True)
    now, sides = datetime.now(ATH), []
    for x in data.games[(data.games.season == 2026) & ~data.games.played].itertuples():
        if not isinstance(x.time, str):
            continue
        t = datetime.strptime(f"{x.date} {x.time}", "%Y-%m-%d %H:%M").replace(tzinfo=ET).astimezone(ATH)
        if not (now - timedelta(minutes=30) <= t <= now + timedelta(hours=hours)):
            continue
        G = {"gc": x.gameCode, "date": x.date, "season": 2026, "sides": [], "t": t}
        for team, opp, home in ((x.homecode, x.awaycode, 1), (x.awaycode, x.homecode, 0)):
            S = data.side(2026, team, opp, home, x.date, data.hist, data.team_hist, data.last_day, data.roster, present=set())
            outs = set(data.out[data.out.team == team].player)
            S["present"] = {p for p in S["rot"] if data.names.get(p, p) not in outs}
            S["targets"] = {p: (0, 0, 0) for p in S["present"]}
            G["sides"].append(S)
        sides.append(G)
    out = []
    if sides:
        T = table(sides)
        PG = gnn.predict_graphs(gnn.graphs(sides, train=False))
        P = {"Χρονοσειρά": ts.predict(T), "Feedforward": ff.predict(T),
             "GNN": np.array([PG.get((r.team, r.pid), np.zeros(3)) for r in T.itertuples()])}
        info = {S["team"]: (S["opp"], G["t"], ", ".join(sorted(data.names.get(q, q) for q in S["rot"] if q not in S["present"])))
                for G in sides for S in G["sides"]}
        THR = {"pts": 2.5, "reb": 1.2, "ast": 1.2}
        for i, r in enumerate(T.itertuples()):
            if r.s_min < 15:
                continue
            opp, t, ab = info[r.team]
            for j, s in enumerate(STATS):
                d = {k: float(v[i, j]) for k, v in P.items()}
                agree, md = sum(v >= THR[s] for v in d.values()), float(np.mean(list(d.values())))
                if agree >= 1 and md >= THR[s] * 0.6:
                    avg = getattr(r, f"s_{PK[j + 1]}")
                    out.append({"stat": s, "player": data.names.get(r.pid, r.pid), "team": r.team, "opp": opp,
                                "time": t.strftime("%H:%M"), "d": t.strftime("%Y-%m-%d"), "avg": round(avg, 1),
                                "l5": round(avg + getattr(r, f"l5d_{PK[j + 1]}"), 1), "abs": ab,
                                **{k: round(avg + v, 1) for k, v in d.items()}, "agree": agree, "md": round(md / THR[s], 2)})
        out.sort(key=lambda o: (-o["agree"], -o["md"]))
    OUT.write_text(json.dumps({"made": now.strftime("%d/%m %H:%M"), "version": 2, "mae": (rep or {}).get("mae"),
                               "diff": (rep or {}).get("diff"), "n_eval": (rep or {}).get("n"), "outliers": out},
                              ensure_ascii=False, indent=1))
    print(f"outliers {len(out)} -> {OUT.relative_to(ROOT)} ({time.time() - t0:.0f}s)")
    for o in out[:15]:
        print(f"  {o['d']} {o['time']} {o['player']:24s} {o['stat']} μ.ο. {o['avg']:5.1f} | ΧΣ {o['Χρονοσειρά']:5.1f} "
              f"FF {o['Feedforward']:5.1f} GNN {o['GNN']:5.1f} | {o['agree']}/3 | απόντες: {o['abs'][:50]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    main(**vars(ap.parse_args()))
