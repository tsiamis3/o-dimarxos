"""
Oracle · ο συνδυαστής: Hedge (multiplicative weights) ανά λίγκα και στόχο, με «εξάτμιση» των βαρών.

Για κάθε (λίγκα, στόχο) κάθε ειδικός έχει log-βάρος. Μετά από κάθε αγώνα:
  log w_i  <-  (1 - evap) * log w_i  -  eta * loss_i
δηλαδή όποιος έπεσε έξω χάνει βάρος, και όλα τα βάρη ξεθωριάζουν σιγά σιγά προς το ίσο (ant colony: η φερομόνη
εξατμίζεται, ενισχύεται ό,τι δουλεύει τώρα). Όποιος ειδικός δεν έδωσε γνώμη σε έναν αγώνα δεν κρίνεται.

Στόχοι:
  win     πιθανότητες νίκης (log-loss)· συνδυασμός: λογαριθμικό pool (σταθμισμένος μέσος των log-πιθανοτήτων)
  margin  διαφορά (τετραγωνικό σφάλμα / διασπορά της λίγκας)· συνδυασμός: σταθμισμένος μέσος
  total   σύνολο (όμοια)
"""
import math
from collections import defaultdict

import numpy as np

from experts import EXPERTS, LeagueContext, Pred

TARGETS = ("win", "margin", "total")


class Hedge:
    def __init__(self, eta=1.0, evap=0.01):
        self.eta, self.evap = eta, evap
        self.lw = defaultdict(float)             # (λίγκα, στόχος, ειδικός) -> log-βάρος

    def weights(self, lg, tgt, names):
        lw = np.array([self.lw[(lg, tgt, n)] for n in names])
        w = np.exp(lw - lw.max())
        return w / w.sum()

    def update(self, lg, tgt, losses):
        for n in list(self.lw):
            if n[0] == lg and n[1] == tgt:
                self.lw[n] *= (1 - self.evap)
        for n, l in losses.items():
            self.lw[(lg, tgt, n)] -= self.eta * l


def logloss(p, y):
    return -math.log(max(p[y], 1e-6))


class Oracle:
    """Τρέχει όλους τους ειδικούς αγώνα-αγώνα (walk-forward) και τους συνδυάζει.

    use=None: όλοι οι ειδικοί· use=[...] μόνο αυτοί (π.χ. χωρίς την αγορά, για να συγκριθεί μαζί της)."""

    def __init__(self, use=None, eta=None, evap=0.01):
        self.experts = [E() for E in EXPERTS if use is None or E.name in use]
        self.ctx = LeagueContext()
        etas = eta if isinstance(eta, dict) else {t: eta for t in TARGETS} if eta else {"win": 2.0, "margin": 0.5, "total": 0.5}
        self.hedge = {t: Hedge(eta=etas[t], evap=evap) for t in TARGETS}
        self.name = "oracle" if use is None else "oracle_" + "_".join(sorted(use))

    # ------------------------------------------------------------------ πρόβλεψη ενός αγώνα
    def predict(self, ev):
        preds = {}
        for e in self.experts:
            try:
                p = e.predict(ev, self.ctx)
            except Exception:
                p = None
            if p is not None:
                if p.p is None and p.mh is not None:
                    p.p = self.ctx.probs(ev, p.mh, p.ma)
                preds[e.name] = p
        return preds, self.combine(ev, preds)

    def combine(self, ev, preds):
        out = {}
        names = [n for n, p in preds.items() if p.p is not None]
        if names:
            w = self.hedge["win"].weights(ev.league, "win", names)
            L = np.array([np.log(np.clip(preds[n].p, 1e-6, 1)) for n in names])
            z = (w[:, None] * L).sum(0)
            pr = np.exp(z - z.max()); pr /= pr.sum()
            out["p"] = pr.tolist(); out["w_win"] = dict(zip(names, np.round(w, 3).tolist()))
        for tgt in ("margin", "total"):
            nm = [n for n, p in preds.items() if getattr(p, tgt) is not None]
            if nm:
                w = self.hedge[tgt].weights(ev.league, tgt, nm)
                out[tgt] = float(sum(wi * getattr(preds[n], tgt) for wi, n in zip(w, nm)))
                out["w_" + tgt] = dict(zip(nm, np.round(w, 3).tolist()))
        return out

    # ------------------------------------------------------------------ μετά τον αγώνα
    def update(self, ev, preds):
        s = self.ctx.get(ev)
        y = (0 if ev.hs > ev.as_ else 1) if ev.sport == "basket" else (0 if ev.hs > ev.as_ else 1 if ev.hs == ev.as_ else 2)
        if ev.sport == "basket" and ev.hs == ev.as_:
            y = None
        if y is not None:
            self.hedge["win"].update(ev.league, "win", {n: logloss(p.p, y) for n, p in preds.items() if p.p is not None})
        m, t = ev.hs - ev.as_, ev.hs + ev.as_
        self.hedge["margin"].update(ev.league, "margin", {n: (p.margin - m) ** 2 / (2 * s["vm"]) for n, p in preds.items() if p.margin is not None})
        self.hedge["total"].update(ev.league, "total", {n: (p.total - t) ** 2 / (2 * s["vt"]) for n, p in preds.items() if p.total is not None})
        for e in self.experts:
            e.update(ev, self.ctx)
        self.ctx.update(ev)

    # ------------------------------------------------------------------ όλη η ιστορία
    def run(self, df, on_pred=None):
        """Για κάθε αγώνα με τη σειρά: πρόβλεψη (μόνο με το παρελθόν) και, αν έχει παιχτεί, μάθηση.
        on_pred(ev, preds, comb) καλείται για κάθε αγώνα (και τους επερχόμενους)."""
        # ανά ημέρα: πρώτα όλες οι προβλέψεις της μέρας, μετά η μάθηση (κανένας αγώνας δεν «βλέπει» άλλον της ίδιας μέρας)
        for _, day in df.groupby("date", sort=True):
            done = []
            for ev in day.itertuples(index=False):
                preds, comb = self.predict(ev)
                if on_pred:
                    on_pred(ev, preds, comb)
                if ev.played:
                    done.append((ev, preds))
            for ev, preds in done:
                self.update(ev, preds)
        return self
