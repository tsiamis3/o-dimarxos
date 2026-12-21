"""
NBA props: πρόβλεψη πόντων / ριμπάουντ / ασίστ ανά παίκτη για τους αγώνες απόψε, με απόντες συμπαίκτες.
Δεν ελέγχεται με αποδόσεις: βγάζει ΠΡΟΤΑΣΕΙΣ όπου το μοντέλο περιμένει αισθητά περισσότερα από τον μέσο όρο του παίκτη.

Τρία μοντέλα (ίδια χαρακτηριστικά, μόνο από ΠΡΟΗΓΟΥΜΕΝΟΥΣ αγώνες):
  1. TimeSeries   εκθετικός κινητός μέσος (span 6) αναμειγμένος με τον μέσο όρο σεζόν + διόρθωση για απόντες:
                  μοιράζει τους πόντους/λεπτά των απόντων στους υπόλοιπους αναλογικά με τα λεπτά τους
  2. FeedForward  MLP (sklearn) σε: μέσοι όροι σεζόν/5 αγώνων, λεπτά, βασικός, έδρα, άμυνα αντιπάλου,
                  άθροισμα πόντων/λεπτών απόντων συμπαικτών
  3. GNN          ένα στρώμα τύπου GraphSAGE στον γράφο της ομάδας: κόμβοι οι παίκτες του ρόστερ, ακμές μεταξύ
                  συμπαικτών· ο κόμβος παίρνει τον μέσο όρο των παρόντων γειτόνων και το άθροισμα των απόντων
                  (μάσκα παρουσίας), μετά MLP (PyTorch)
Έξοδος: data/props/tonight.json + τύπωμα των outliers.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "props" / "tonight.json"
ATH = ZoneInfo("Europe/Athens")
STATS = ["pts", "reb", "ast"]
TOP = 10                                       # ρόστερ ομάδας για τον γράφο: οι 10 με τα περισσότερα λεπτά


def mins(s):
    try:
        m, sec = str(s).split(":")
        return int(m) + int(sec) / 60
    except Exception:
        return 0.0


class Data:
    def __init__(self):
        B, G = [], []
        for s in (2025, 2026):
            b = pd.read_csv(RAW / f"NBA{s}_box.csv.gz")
            g = pd.read_csv(RAW / f"NBA{s}_games.csv")
            b["season"], g["season"] = s, s
            B.append(b), G.append(g)
        self.games = pd.concat(G)
        b = pd.concat(B)
        b = b.merge(self.games[["gameCode", "date", "homecode", "awaycode"]].rename(columns={"gameCode": "Gamecode"}), on="Gamecode")
        b["min"] = b.Minutes.map(mins)
        b = b.rename(columns={"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast"})
        b["opp"] = np.where(b.Team == b.homecode, b.awaycode, b.homecode)
        b["home"] = (b.Team == b.homecode).astype(int)
        b["play"] = (b.IsPlaying == 1) & (b["min"] > 0)
        self.box = b.sort_values(["date", "Gamecode"]).reset_index(drop=True)
        inj = pd.read_csv(RAW / "NBA_injuries.csv")
        self.out = inj[inj.status == "Out"]

    # ------------------------------------------------------------------ χαρακτηριστικά
    def features(self):
        """Μία γραμμή ανά (παίκτης, αγώνας) με μέσους όρους ΠΡΙΝ από τον αγώνα, και ο γράφος ομάδας."""
        b = self.box
        rows, state = [], {}                       # state[(season, player)] = λίστα προηγούμενων (min, pts, reb, ast)
        opp_allowed = {}                           # (season, team) -> λίστα πόντων που δέχτηκε
        team_pts = b[b.play].groupby(["Gamecode", "Team"]).pts.sum()
        for gc, gb in b.groupby("Gamecode", sort=False):
            season = gb.season.iloc[0]
            for team, tb in gb.groupby("Team"):
                ro = self._roster(state, season, team)
                present = set(tb.loc[tb.play, "Player_ID"])
                feats = {pid: self._pfeat(state, season, pid) for pid in ro}
                for x in tb.itertuples():
                    f = self._pfeat(state, season, x.Player_ID)
                    if f is None or not x.play:
                        continue
                    opp = x.opp
                    oa = opp_allowed.get((season, opp), [])
                    rows.append(self._row(f, feats, ro, present, x.Player_ID, x.home, np.mean(oa) if len(oa) >= 3 else np.nan)
                                | {"pid": x.Player_ID, "player": x.Player, "team": team, "gc": gc, "date": x.date,
                                   "y_pts": x.pts, "y_reb": x.reb, "y_ast": x.ast})
            for x in gb.itertuples():              # ενημέρωση ΜΕΤΑ τον αγώνα
                if x.play:
                    state.setdefault((season, x.Player_ID), []).append((x.min, x.pts, x.reb, x.ast))
            for team in gb.Team.unique():
                opp = [t for t in gb.Team.unique() if t != team]
                if opp and (gc, opp[0]) in team_pts:
                    opp_allowed.setdefault((season, team), []).append(team_pts[(gc, opp[0])])
        self.state, self.opp_allowed = state, opp_allowed
        return pd.DataFrame(rows)

    def _roster(self, state, season, team):
        if not hasattr(self, "_cand"):
            self._cand = self.box.groupby(["season", "Team"]).Player_ID.unique().to_dict()
        cand = self._cand.get((season, team), [])
        avg = [(pid, np.mean([g[0] for g in state.get((season, pid), [])]) if state.get((season, pid)) else 0) for pid in cand]
        return [pid for pid, m in sorted(avg, key=lambda z: -z[1])[:TOP] if m > 0]

    @staticmethod
    def _pfeat(state, season, pid):
        h = state.get((season, pid), [])
        if len(h) < 3:
            return None
        a = np.array(h)
        l5 = a[-5:]
        ew = pd.DataFrame(a).ewm(span=6).mean().iloc[-1].to_numpy()
        return {"n": len(a), "s": a.mean(0), "l5": l5.mean(0), "ew": ew}

    @staticmethod
    def _row(f, feats, roster, present, pid, home, opp_allowed):
        mates = [q for q in roster if q != pid and feats.get(q) is not None]
        pres = [feats[q]["s"] for q in mates if q in present]
        absn = [feats[q]["s"] for q in mates if q not in present]
        mp = np.mean(pres, 0) if pres else np.zeros(4)
        sa = np.sum(absn, 0) if absn else np.zeros(4)
        r = {"home": home, "n": f["n"], "opp_allowed": opp_allowed}
        for i, k in enumerate(["min", "pts", "reb", "ast"]):
            r[f"s_{k}"], r[f"l5_{k}"], r[f"ew_{k}"] = f["s"][i], f["l5"][i], f["ew"][i]
            r[f"mate_{k}"], r[f"abs_{k}"] = mp[i], sa[i]           # μηνύματα γράφου: παρόντες (μέσος) / απόντες (άθροισμα)
        return r


# ---------------------------------------------------------------------------- μοντέλα
BASE = ["home", "n", "opp_allowed"] + [f"{a}_{k}" for k in ["min", "pts", "reb", "ast"] for a in ("s", "l5", "ew")]
FF_X = BASE + ["abs_min", "abs_pts"]                               # feedforward: μόνο το σύνολο των απόντων
GNN_SELF = BASE
GNN_NB = [f"{a}_{k}" for k in ["min", "pts", "reb", "ast"] for a in ("mate", "abs")]


class TimeSeries:
    name = "Χρονοσειρά"

    def predict(self, X):
        out = []
        for st in STATS:
            base = 0.6 * X[f"ew_{st}"] + 0.4 * X[f"s_{st}"]
            # οι πόντοι/λεπτά των απόντων μοιράζονται στους υπόλοιπους (περίπου 8 παίκτες) αναλογικά με τα λεπτά
            share = X["s_min"] / 240
            boost = X[f"abs_{st}"] * share * 0.5                     # μόνο το μισό: η ομάδα παίζει και πιο αργά
            out.append(base + boost)
        return np.column_stack(out)


class FeedForward:
    name = "Feedforward"

    def fit(self, D):
        from sklearn.neural_network import MLPRegressor
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        X = D[FF_X].fillna(D[FF_X].median())
        self.med = D[FF_X].median()
        self.m = make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-3, max_iter=300, early_stopping=True,
                                                              random_state=0))
        self.m.fit(X, D[[f"y_{s}" for s in STATS]])
        return self

    def predict(self, X):
        return self.m.predict(X[FF_X].fillna(self.med))


class GNN:
    """1 στρώμα GraphSAGE: h = MLP([x_self, mean(x_παρόντων γειτόνων), sum(x_απόντων γειτόνων)])."""
    name = "GNN"

    def fit(self, D, epochs=60):
        import torch
        self.t = torch
        cols = GNN_SELF + GNN_NB
        self.med = D[cols].median()
        X = D[cols].fillna(self.med).to_numpy(np.float32)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-6
        X = torch.tensor((X - self.mu) / self.sd)
        Y = torch.tensor(D[[f"y_{s}" for s in STATS]].to_numpy(np.float32))
        ns = len(GNN_SELF)
        self.net = torch.nn.ModuleDict({
            "self": torch.nn.Linear(ns, 32), "nb": torch.nn.Linear(len(GNN_NB), 32),     # μετασχηματισμοί κόμβου / μηνυμάτων
            "out": torch.nn.Sequential(torch.nn.ReLU(), torch.nn.Linear(32, 32), torch.nn.ReLU(), torch.nn.Linear(32, 3))})
        opt = torch.optim.Adam(self.net.parameters(), 3e-3, weight_decay=1e-4)
        torch.manual_seed(0)
        for _ in range(epochs):
            perm = torch.randperm(len(X))
            for i in range(0, len(X), 512):
                j = perm[i:i + 512]
                loss = torch.nn.functional.mse_loss(self._fwd(X[j], ns), Y[j])
                opt.zero_grad(), loss.backward(), opt.step()
        self.ns = ns
        return self

    def _fwd(self, X, ns):
        return self.net["out"](self.net["self"](X[:, :ns]) + self.net["nb"](X[:, ns:]))

    def predict(self, X):
        cols = GNN_SELF + GNN_NB
        Z = self.t.tensor(((X[cols].fillna(self.med).to_numpy(np.float32)) - self.mu) / self.sd)
        with self.t.no_grad():
            return self._fwd(Z, self.ns).numpy()


# ---------------------------------------------------------------------------- απόψε
def tonight(data, hours=8):
    now = datetime.now(ATH)
    g = data.games[(data.games.season == 2026) & (~data.games.played.astype(str).str.lower().isin(["true", "1"]))]
    rows = []
    for x in g.itertuples():
        t = datetime.strptime(f"{x.date} {x.time}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/New_York")).astimezone(ATH)
        if now - timedelta(minutes=30) <= t <= now + timedelta(hours=hours):
            rows.append((x, t))
    return rows


def main():
    import time
    t0 = time.time()
    data = Data()
    D = data.features()
    print(f"γραμμές εκπαίδευσης {len(D)} ({time.time() - t0:.0f}s)", flush=True)
    # αξιολόγηση: εκπαίδευση πριν από τις τελευταίες 3 εβδομάδες, έλεγχος σε αυτές
    cut = (pd.to_datetime(D.date.max()) - pd.Timedelta(days=21)).strftime("%Y-%m-%d")
    tr, te = D[D.date < cut], D[D.date >= cut]
    models = [TimeSeries(), FeedForward().fit(tr), GNN().fit(tr)]
    Y = te[[f"y_{s}" for s in STATS]].to_numpy()
    rep = {"Μέσος όρος σεζόν": np.abs(te[[f"s_{s}" for s in STATS]].to_numpy() - Y).mean(0)}
    for m in models:
        rep[m.name] = np.abs(m.predict(te) - Y).mean(0)
    for k, v in rep.items():
        print(f"  MAE {k:18s} πόντοι {v[0]:.2f}  ριμπ. {v[1]:.2f}  ασίστ {v[2]:.2f}", flush=True)
    models = [TimeSeries(), FeedForward().fit(D), GNN().fit(D)]   # τελικά: όλα τα δεδομένα
    # γραμμές για απόψε
    st, oa = data.state, data.opp_allowed
    R = []
    for g, t in tonight(data):
        for team, opp, home in ((g.homecode, g.awaycode, 1), (g.awaycode, g.homecode, 0)):
            ro = data._roster(st, 2026, team)
            outs = set(data.out[data.out.team == team].player)
            names = data.box[(data.box.season == 2026) & (data.box.Team == team)].drop_duplicates("Player_ID").set_index("Player_ID").Player
            nice = {pid: " ".join(reversed(str(names.get(pid, pid)).split(", "))) for pid in ro}
            present = {pid for pid in ro if nice[pid] not in outs}
            feats = {pid: data._pfeat(st, 2026, pid) for pid in ro}
            o = oa.get((2026, opp), [])
            for pid in present:
                f = feats.get(pid)
                if f is None or f["s"][0] < 15:
                    continue
                R.append(data._row(f, feats, ro, present, pid, home, np.mean(o) if len(o) >= 3 else np.nan)
                         | {"player": nice[pid], "team": team, "opp": opp, "time": t.strftime("%H:%M"),
                            "absent": ", ".join(sorted(nice[q] for q in ro if q not in present))})
    T = pd.DataFrame(R)
    for m in models:
        P = m.predict(T)
        for i, s in enumerate(STATS):
            T[f"{m.name}_{s}"] = P[:, i]
    # outliers: πρόβλεψη πάνω από τον μέσο όρο σεζόν (που περίπου ακολουθούν οι γραμμές των στοιχηματικών)
    out = []
    for s, thr in (("pts", 3.0), ("reb", 1.5), ("ast", 1.5)):
        for m in models:
            d = T[f"{m.name}_{s}"] - T[f"s_{s}"]
            T[f"d_{m.name}_{s}"] = d
        D3 = T[[f"d_{m.name}_{s}" for m in models]]
        T[f"agree_{s}"] = (D3 >= thr).sum(1)
        T[f"mean_d_{s}"] = D3.mean(1)
        for _, x in T.sort_values(f"mean_d_{s}", ascending=False).iterrows():
            if x[f"agree_{s}"] >= 1 and x[f"mean_d_{s}"] >= thr * 0.6:
                out.append({"stat": s, "player": x.player, "team": x.team, "opp": x.opp, "time": x.time,
                            "avg": round(x[f"s_{s}"], 1), "l5": round(x[f"l5_{s}"], 1), "abs": x.absent,
                            **{m.name: round(float(x[f"{m.name}_{s}"]), 1) for m in models}, "agree": int(x[f"agree_{s}"])})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"made": datetime.now(ATH).strftime("%Y-%m-%d %H:%M"), "mae": {k: list(map(float, v)) for k, v in rep.items()},
                               "outliers": out}, ensure_ascii=False, indent=1))
    lab = {"pts": "πόντοι", "reb": "ριμπάουντ", "ast": "ασίστ"}
    for s in STATS:
        print(f"\n== {lab[s]}")
        for o in [o for o in out if o["stat"] == s][:8]:
            print(f"  {o['time']} {o['player']:24s} {o['team']}-{o['opp']}  μ.ο. {o['avg']:5.1f}  τελ.5 {o['l5']:5.1f} | "
                  f"ΧΣ {o['Χρονοσειρά']:5.1f}  FF {o['Feedforward']:5.1f}  GNN {o['GNN']:5.1f}  συμφωνούν {o['agree']}/3 | απόντες: {o['abs'][:60]}")
    print(f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
