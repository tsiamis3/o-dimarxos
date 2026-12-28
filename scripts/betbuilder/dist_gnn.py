"""
dist_gnn: GNN πάνω στις ΚΑΤΑΝΟΜΕΣ του poisson2k (όχι σε μέσες τιμές).

  Για κάθε παλιό ματς παίζεται το poisson2k μόνο με ό,τι προηγείται. Ο κόμβος κάθε παίκτη είναι τα 4 ιστογράμματά του
  (πόντοι, ριμπάουντ, ασίστ, τρίποντα).
  Κωδικοποιητής:  1D convolution πάνω στα κουτάκια του ιστογράμματος -> διάνυσμα κόμβου
  Γράφος:         2 στρώματα μηνυμάτων, χωριστά από συμπαίκτες και αντιπάλους (attention)
  Έξοδος:         διόρθωση στο σχήμα: log p(k) = log p_poisson2k(k) + δ(k). Ξεκινά ακριβώς από το poisson2k (δ=0).
  Στόχος:         log-score του πραγματικού αποτελέσματος (μαθαίνει ολόκληρη κατανομή, όχι μόνο τον μέσο όρο)

Αποτέλεσμα (28/12/2026, 231 φετινά ματς εκτός εκπαίδευσης, log-score, μικρότερο = καλύτερο):
  poisson2k 2.1915 | builder 2.1821 | χωρίς γράφο 2.1627 | μόνο μέσες τιμές 2.1577 | full 2.1569
  Ο γράφος βοηθά (0.0058 ± 0.0009). Οι κατανομές αντί για μέσες τιμές στους κόμβους όχι αισθητά (0.0008 ± 0.0006).

  + πραγματικά ματς του παίκτη στον κόμβο: μέση τιμή/σ 2.1529, ολόκληρο ιστόγραμμα 2.1528 (και τα δύο 0.004 ± 0.001 καλύτερα από το full)

Συγκρίσεις (ίδιο δίκτυο, ίδια εκπαίδευση): full | χωρίς γράφο | μόνο μέσες τιμές στους κόμβους.

    python scripts/betbuilder/dist_gnn.py --sim      # προσομοιώσεις -> /tmp cache (λίγα λεπτά)
    python scripts/betbuilder/dist_gnn.py --eval     # walk-forward στη φετινή σεζόν
"""
import argparse
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).parent))
from builder import RAW, SEASON, SHRINK, Projection, mins                  # noqa: E402
from poisson2k import League, Poisson2k, Side                                    # noqa: E402

ST, K = ["pts", "reb", "ast", "fg3"], [56, 24, 20, 12]                     # κουτάκια ανά στατιστικό (το τελευταίο: και πάνω)
CACHE, P, N = Path("/tmp/p2k_cache.npz"), 22, 2000                         # έως 11 παίκτες ανά ομάδα


class Sims:
    def __init__(self):
        self.box, self.games = {}, {}
        for s in (SEASON - 1, SEASON):
            b, g = pd.read_csv(RAW / f"NBA{s}_box.csv.gz"), pd.read_csv(RAW / f"NBA{s}_games.csv")
            g["played"] = g.played.astype(str).str.lower().isin(["true", "1"])
            b = b.merge(g.rename(columns={"gameCode": "Gamecode"})[["Gamecode", "date", "homecode", "homescore", "awayscore"]], on="Gamecode")
            b["min"] = b.Minutes.map(mins)
            b = b.rename(columns={"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast", "FieldGoalsMade3": "fg3", "Player_ID": "pid"})
            b["margin"] = np.where(b.Team == b.homecode, 1, -1) * (b.homescore - b.awayscore)
            self.box[s], self.games[s] = b[b["min"] > 0].sort_values(["date", "Gamecode"]).reset_index(drop=True), g[g.played]

    def day(self, a):
        s, d = a
        B, out = self.box[s], []
        L, pr = League(B, d), Projection(B, d)
        M = Poisson2k(L, N, seed=int(d.replace("-", "")))
        for g in self.games[s][self.games[s].date == d].itertuples():
            b = B[B.Gamecode == g.gameCode].drop_duplicates("pid").set_index("pid")
            gone = {p for p in L.team.index if L.team[p] in (g.homecode, g.awaycode) and p not in b.index}
            try:
                S, box = M.play(g.homecode, g.awaycode, gone)
            except Exception:                                              # π.χ. ομάδα εκτός λίγκας (All-Star)
                continue
            H = np.zeros((P, sum(K)), np.float32)
            Y, X, base = -np.ones((P, 4), np.int64), np.zeros((P, 4), np.float32), np.full((P, 4), np.nan, np.float32)
            mu = {**pr.mu(g.homecode, gone), **pr.mu(g.awaycode, gone)}
            for t, (sd, bx) in enumerate(zip(S, box)):
                for i, p in enumerate(sd.pid[:11]):
                    q, o = t * 11 + i, 0
                    for v, k in zip(ST, K):
                        H[q, o:o + k] = np.bincount(np.minimum(bx[v][:, i], k - 1), minlength=k) / N
                        o += k
                    X[q] = sd.min[i] / 30, 1 - t, len(L.byp[p]) / 40, 1
                    if p in b.index:
                        Y[q] = [min(int(b.loc[p, v]), k - 1) for v, k in zip(ST, K)]
                    if p in mu:
                        base[q] = mu[p] * SHRINK
            h, w = (x["pts"].sum(1).astype(int) for x in box)
            out.append((s, d, g.gameCode, H, X, Y, base, (h > w).mean(), g.homescore > g.awayscore))
        return out

    def run(self):
        jobs = [(s, d) for s in self.box for d in sorted(self.box[s].date.unique())[21:]]
        t = time.time()
        with Pool() as pool:
            R = [x for r in pool.imap(self.day, jobs, chunksize=2) for x in r]
        cols = list(zip(*R))
        np.savez_compressed(CACHE, s=cols[0], d=cols[1], gc=cols[2], H=np.stack(cols[3]), X=np.stack(cols[4]), Y=np.stack(cols[5]),
                            base=np.stack(cols[6]), p=cols[7], win=cols[8])
        print(len(R), "ματς", round(time.time() - t), "δευτ.")


class Real:
    """Πραγματικό ιστόγραμμα κάθε κόμβου: τα τελευταία LAST ματς του παίκτη πριν τον αγώνα (και από πέρσι)."""
    LAST, F = 30, Path("/tmp/p2k_real.npz")

    def __init__(self):
        self.S = Sims()
        self.all = pd.concat(self.S.box.values()).sort_values(["date", "Gamecode"])
        self.by = {p: (x.date.to_numpy(), x[ST].to_numpy()) for p, x in self.all.groupby("pid")}

    def hist(self, pid, day):
        d, v = self.by[pid]
        v = v[:np.searchsorted(d, day)][-self.LAST:]
        return np.concatenate([np.bincount(np.minimum(v[:, i], k - 1), minlength=k) / max(1, len(v)) for i, k in enumerate(K)]), len(v)

    def run(self):
        z = np.load(CACHE)
        R, n, last, L = np.zeros_like(z["H"]), np.zeros(z["X"].shape[:2], np.float32), None, None
        for q, (s, d, gc) in enumerate(zip(z["s"], z["d"], z["gc"])):
            if (s, d) != last:
                last, L = (s, d), League(self.S.box[s], d)
            g = self.S.games[s].set_index("gameCode").loc[gc]
            here = set(self.S.box[s][self.S.box[s].Gamecode == gc].pid)
            gone = {p for p in L.team.index if L.team[p] in (g.homecode, g.awaycode) and p not in here}
            for t, c in enumerate((g.homecode, g.awaycode)):
                sd = Side(L, c, gone)
                assert np.allclose(sd.min[:11] / 30, z["X"][q, t * 11:t * 11 + len(sd.pid[:11]), 0], atol=1e-4)   # ίδιοι κόμβοι
                for i, p in enumerate(sd.pid[:11]):
                    R[q, t * 11 + i], n[q, t * 11 + i] = self.hist(p, d)
        np.savez_compressed(self.F, R=R, n=n)
        print("πραγματικά ιστογράμματα:", R.shape)


class Net(nn.Module):
    """mode: full | nograph | means | real (full + πραγματικό ιστόγραμμα) | realms (full + μόνο μέση τιμή/σ του πραγματικού)"""

    def __init__(self, mode="full", h=48):
        super().__init__()
        self.mode = mode
        self.conv = nn.ModuleList(nn.Sequential(nn.Conv1d(5 if mode == "real" else 3, 12, 5, padding=2), nn.GELU(), nn.Conv1d(12, 12, 5, padding=2), nn.GELU()) for _ in K)
        self.inp = nn.Linear((4 if mode == "means" else 24 * 4 + 4) + 4 + (12 * 4 * 2 + 9 if mode == "real" else 9 if mode == "realms" else 0), h)
        self.att = nn.ModuleList(nn.ModuleList(nn.MultiheadAttention(h, 4, dropout=0.1, batch_first=True) for _ in range(2)) for _ in range(2))
        self.up = nn.ModuleList(nn.Sequential(nn.Linear(3 * h, h), nn.GELU(), nn.Dropout(0.15)) for _ in range(2))
        # διόρθωση σχήματος: λείες συναρτήσεις του k (πολυώνυμα στο τυποποιημένο k), όχι ελεύθερα κουτάκια
        self.out = nn.Linear(h, 4 * 4)
        nn.init.zeros_(self.out.weight), nn.init.zeros_(self.out.bias)
        self.scale = torch.tensor([4., 2., 2., 1.])
        t = torch.arange(P) // 11
        same = t[:, None] == t[None]
        self.register_buffer("m_same", ~same), self.register_buffer("m_opp", same)

    def forward(self, H, X, Q=None, nq=None):
        B, mask = len(H), X[..., 3] < 0.5
        parts, mus, sds = [], [], []
        rm = []
        for h, r, cv, k in zip(H.split(K, -1), (H if Q is None else Q).split(K, -1), self.conv, K):
            g = torch.arange(k, dtype=H.dtype)
            mu = (h * g).sum(-1)
            sd = ((h * (g - mu[..., None]) ** 2).sum(-1) + 0.3).sqrt()
            mus.append(mu), sds.append(sd)
            if self.mode != "means":
                z = torch.stack([h * 10, h.cumsum(-1), g.expand_as(h) / k], 2).flatten(0, 1)        # pmf, αθροιστική, θέση
                w = [h]
                if self.mode in ("real", "realms"):                       # πόσο διαφέρει το πραγματικό από το simulation
                    mr = (r * g).sum(-1)
                    sr = ((r * (g - mr[..., None]) ** 2).sum(-1) + 0.3).sqrt()
                    rm += [(mr - mu) / sd, torch.log(sr / sd)]
                if self.mode == "real":                                   # δύο κανάλια μαζί: convolution σε generated ΚΑΙ πραγματικό
                    z = torch.cat([z, torch.stack([r * 10, r.cumsum(-1)], 2).flatten(0, 1)], 1)
                    w = [h, r, r - h]
                c = cv(z)
                parts.append(torch.cat([(c * v.flatten(0, 1)[:, None]).sum(-1) for v in w] + [c.mean(-1)], -1).view(B, P, -1))
        M = torch.stack(mus, -1) / torch.tensor([12., 5., 3., 1.5])
        x = F.gelu(self.inp(torch.cat(parts + [M, X] + ([torch.stack(rm + [nq / 30], -1).clamp(-4, 4)] if rm else []), -1)))
        if self.mode != "nograph":
            for att, up in zip(self.att, self.up):
                ms = [a(x, x, x, key_padding_mask=mask, attn_mask=m, need_weights=False)[0] for a, m in zip(att, (self.m_same, self.m_opp))]
                x = x + up(torch.cat([x, *ms], -1))
        th, L = self.out(x).view(B, P, 4, 4), []
        for i, (h, k) in enumerate(zip(H.split(K, -1), K)):
            g = torch.arange(k, dtype=H.dtype)
            z = ((g - mus[i][..., None]) / sds[i][..., None]).clamp(-3, 4)
            d = th[..., i, 0:1] * z + 0.3 * th[..., i, 1:2] * z ** 2 + 0.1 * th[..., i, 2:3] * z ** 3 + th[..., i, 3:4] * (g == 0)
            L.append(F.log_softmax(torch.log(h * 0.98 + 0.02 * smooth(h)) + d, -1))
        return L


def smooth(h):
    """μικρή απόσβεση ώστε κανένα κουτάκι να μην έχει μηδενική πιθανότητα"""
    k = h.shape[-1]
    return F.avg_pool1d(h.flatten(0, 1)[:, None], 9, 1, 4)[:, 0].view_as(h) * 0.9 + 0.1 / k


def nll(L, Y):
    ok = Y[..., 0] >= 0
    return torch.stack([-l.gather(-1, Y[..., i:i + 1].clamp(min=0))[..., 0][ok] for i, l in enumerate(L)], -1)


def crps(L, Y):
    ok, R = Y[..., 0] >= 0, []
    for i, l in enumerate(L):
        c = l.exp().cumsum(-1)
        R.append(((c - (torch.arange(l.shape[-1]) >= Y[..., i:i + 1]).float()) ** 2).sum(-1)[ok])
    return torch.stack(R, -1)


def fit(mode, H, X, Y, tr, va, seed, Q=None, nq=None):
    torch.manual_seed(seed)
    net = Net(mode)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=1e-2)
    best, state, bad = 1e9, None, 0
    for ep in range(40):
        net.train()
        for ix in torch.randperm(len(tr)).split(48):
            j = tr[ix]
            loss = nll(net(H[j], X[j], Q[j], nq[j]), Y[j]).mean()
            opt.zero_grad(), loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
        net.eval()
        with torch.no_grad():
            v = nll(net(H[va], X[va], Q[va], nq[va]), Y[va]).mean().item()
        if v < best - 1e-4:
            best, state, bad = v, {k: x.clone() for k, x in net.state_dict().items()}, 0
        else:
            bad += 1
            if bad >= 6:
                break
    net.load_state_dict(state)
    return net.eval()


def evaluate(seeds=3, folds=3, modes=("full", "realms", "real")):
    from scipy.stats import nbinom
    z = np.load(CACHE)
    H, X, Y = torch.tensor(z["H"]), torch.tensor(z["X"]), torch.tensor(z["Y"])
    r = np.load(Real.F)
    Q, nq = torch.tensor(r["R"], dtype=torch.float32), torch.tensor(r["n"])
    d, s = z["d"], z["s"]
    print(len(d), "ματς ·", {int(k): int((s == k).sum()) for k in np.unique(s)}, "·", int((Y[..., 0] >= 0).sum()), "παίκτες-ματς")
    cur = np.unique(d[s == SEASON])
    cuts = [cur[int(len(cur) * f)] for f in np.linspace(0.25, 1, folds + 1)[:-1]] + ["9999"]
    res, gid = {}, []
    for a, b in zip(cuts, cuts[1:]):
        te = torch.tensor(np.flatnonzero((d >= a) & (d < b)))
        past = np.flatnonzero(d < a)
        past = past[np.argsort(d[past], kind="stable")]
        c = int(len(past) * 0.88)
        tr, va = torch.tensor(past[:c]), torch.tensor(past[c:])
        ok = Y[te][..., 0] >= 0
        gid.append(torch.arange(len(te))[:, None].expand(-1, P)[ok].numpy() + 10_000 * len(gid))
        with torch.no_grad():
            sim = Net("nograph").eval()(H[te], X[te])                       # αεκπαίδευτο = σκέτο poisson2k
        # σταθερά του builder: αρνητική διωνυμική γύρω από τη δική του πρόβλεψη (φ από τα προηγούμενα ματς)
        nb = []
        for i, k in enumerate(K):
            pmf = lambda m, phi: np.maximum(nbinom.pmf(np.arange(k), np.maximum(m, .05)[..., None] / (phi - 1), 1 / phi), 1e-6)
            bp, yp = z["base"][past][..., i], z["Y"][past][..., i]
            q = np.isfinite(bp) & (yp >= 0)
            phi = max(1.05, ((yp[q] - bp[q]) ** 2).sum() / bp[q].sum())
            f = pmf(np.nan_to_num(z["base"][te][..., i], nan=1.0), phi)
            nb.append(torch.tensor(np.log(f / f.sum(-1, keepdims=True)), dtype=torch.float32))
        has = torch.tensor(np.isfinite(z["base"][te][..., 0]))[ok].numpy()
        out = {"poisson2k": sim, "builder": nb}
        for mode in modes:
            nets = [fit(mode, H, X, Y, tr, va, 10 + q, Q, nq) for q in range(seeds)]
            with torch.no_grad():
                Ls = [net(H[te], X[te], Q[te], nq[te]) for net in nets]
            out[mode] = [torch.logsumexp(torch.stack([l[i] for l in Ls]), 0) - np.log(seeds) for i in range(4)]
        for m, L in out.items():
            ks = torch.arange(max(K), dtype=torch.float32)
            mae = torch.stack([((l.exp() * ks[:l.shape[-1]]).sum(-1) - Y[te][..., i]).abs()[ok] for i, l in enumerate(L)], -1)
            res.setdefault(m, []).append((nll(L, Y[te]).numpy(), crps(L, Y[te]).numpy(), mae.numpy(), has))
        print("  fold", a, "->", b, "εκπαίδευση", len(tr), "έλεγχος", len(te), {m: round(float(res[m][-1][0].mean()), 4) for m in res}, flush=True)
    R = {m: [np.concatenate(x) for x in zip(*v)] for m, v in res.items()}
    gid, has = np.concatenate(gid), R["poisson2k"][3]
    print("\nίδιοι παίκτες για όλα:", int(has.sum()), "\n            log-score  CRPS(π/ρ/α/3)                 MAE πόντων")
    for m, (n, c, a, _) in R.items():
        print(f"  {m:10s} {n[has].mean():.4f}     {'  '.join(f'{v:.3f}' for v in c[has].mean(0))}     {a[has][:, 0].mean():.3f}")
    print("\nδιαφορά log-score από το full (θετικό = το full είναι καλύτερο), σφάλμα με ομαδοποίηση ανά ματς")
    for m in R:
        if m != "full":
            x = pd.Series((R[m][0] - R["full"][0]).mean(1)[has]).groupby(gid[has]).agg(["sum", "size"])
            r = x["sum"].sum() / x["size"].sum()
            se = np.sqrt(((x["sum"] - r * x["size"]) ** 2).sum()) / x["size"].sum()
            print(f"  {m:10s} {r:+.4f} ± {se:.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", action="store_true"), ap.add_argument("--eval", action="store_true")
    a = ap.parse_args()
    if a.sim:
        Sims().run()
        Real().run()
    if a.eval:
        evaluate()
