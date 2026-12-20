"""
Oracle · οι «ειδικοί»: μικρά μοντέλα, το καθένα με απλή ιδέα, που μαθαίνουν αγώνα-αγώνα (online).

Κάθε ειδικός έχει δύο μεθόδους:
  predict(ev, ctx) -> Pred ή None     (None = «δεν έχω γνώμη», π.χ. η αγορά χωρίς αποδόσεις)
  update(ev, ctx)                       μετά τον αγώνα, με το τελικό σκορ

Pred: προβλεπόμενοι πόντοι/γκολ γηπεδούχου και φιλοξενούμενου (mh, ma) και/ή πιθανότητες νίκης (p = [H, A] ή [H, D, A]).
Από τα mh, ma βγαίνουν διαφορά (mh-ma) και σύνολο (mh+ma)· οι πιθανότητες, αν λείπουν, από το ctx (κανονική
κατανομή στο μπάσκετ, Poisson στο ποδόσφαιρο). Νέος ειδικός = μια κλάση εδώ + μια γραμμή στο EXPERTS.
"""
import math
from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import norm, poisson


@dataclass
class Pred:
    mh: float | None = None          # αναμενόμενοι πόντοι / γκολ γηπεδούχου
    ma: float | None = None
    p: list | None = None            # [H, A] (μπάσκετ) ή [H, D, A] (ποδόσφαιρο)

    @property
    def margin(self):
        return None if self.mh is None else self.mh - self.ma

    @property
    def total(self):
        return None if self.mh is None else self.mh + self.ma


class LeagueContext:
    """Κοινή κατάσταση ανά λίγκα: μέσοι όροι έδρας, διασπορές, ποσοστό ισοπαλιών. Εκθετικά βάρη (πρόσφατα μετράνε περισσότερο)."""

    def __init__(self, halflife=400):
        self.a = 1 - 0.5 ** (1 / halflife)
        self.s = {}

    def get(self, ev):
        lg = ev.league
        if lg not in self.s:
            b = ev.sport == "basket"
            self.s[lg] = {"mh": 82.0 if b else 1.5, "ma": 78.0 if b else 1.2, "vm": 13.0 ** 2 if b else 1.7,
                          "vt": 17.0 ** 2 if b else 2.6, "draw": 0.0 if b else 0.26, "n": 0, "sport": ev.sport}
            if lg == "NBA":
                self.s[lg].update(mh=116.0, ma=113.0, vm=13.5 ** 2, vt=19.0 ** 2)
        return self.s[lg]

    def update(self, ev):
        s, a = self.get(ev), self.a
        k = max(a, 1 / (s["n"] + 2))                # στην αρχή μαθαίνει γρήγορα
        m, t = ev.hs - ev.as_, ev.hs + ev.as_
        s["vm"] += k * ((m - (s["mh"] - s["ma"])) ** 2 - s["vm"])
        s["vt"] += k * ((t - (s["mh"] + s["ma"])) ** 2 - s["vt"])
        s["mh"] += k * (ev.hs - s["mh"])
        s["ma"] += k * (ev.as_ - s["ma"])
        s["draw"] += k * (float(ev.hs == ev.as_) - s["draw"])
        s["n"] += 1

    # ------------------------------------------------------------------ από σκορ σε πιθανότητες
    def probs(self, ev, mh, ma):
        s = self.get(ev)
        if ev.sport == "basket":
            ph = float(norm.cdf((mh - ma) / math.sqrt(s["vm"])))
            return [ph, 1 - ph]
        g = np.arange(11)
        P = np.outer(poisson.pmf(g, max(mh, 0.05)), poisson.pmf(g, max(ma, 0.05)))
        return [float(np.tril(P, -1).sum()), float(np.trace(P)), float(np.triu(P, 1).sum())]

    def p_over(self, ev, total, line):
        s = self.get(ev)
        if ev.sport == "basket":
            return float(1 - norm.cdf((line - total) / math.sqrt(s["vt"])))
        return float(1 - poisson.cdf(math.floor(line), max(total, 0.05)))


class Expert:
    name = "expert"
    def predict(self, ev, ctx): ...
    def update(self, ev, ctx): ...


class HomeBase(Expert):
    """Μόνο ο μέσος όρος της λίγκας: «ο γηπεδούχος σκοράρει τόσα, ο φιλοξενούμενος τόσα»."""
    name = "base"

    def predict(self, ev, ctx):
        s = ctx.get(ev)
        return Pred(s["mh"], s["ma"])


class Elo(Expert):
    """Elo με περιθώριο νίκης· επαναφορά προς τον μέσο όρο σε κάθε νέα σεζόν. Δίνει μόνο πιθανότητες."""
    name = "elo"

    def __init__(self, k_basket=20, k_football=22, hfa=60, regress=0.33):
        self.k = {"basket": k_basket, "football": k_football}
        self.hfa, self.regress = hfa, regress
        self.r = defaultdict(lambda: 1500.0)
        self.season = {}

    def _season(self, ev):
        key = ev.league
        if self.season.get(key) != ev.season:
            if key in self.season:   # νέα σεζόν: όλοι λίγο πιο κοντά στο 1500
                for t in [t for t in self.r if t[0] == key]:
                    self.r[t] = 1500 + (1 - self.regress) * (self.r[t] - 1500)
            self.season[key] = ev.season

    def _q(self, ev):
        self._season(ev)
        d = self.r[(ev.league, ev.home)] + self.hfa - self.r[(ev.league, ev.away)]
        return 1 / (1 + 10 ** (-d / 400)), d

    def predict(self, ev, ctx):
        q, _ = self._q(ev)
        if ev.sport == "basket":
            return Pred(p=[q, 1 - q])
        # ποδόσφαιρο: η ισοπαλία είναι πιθανότερη όταν οι ομάδες είναι κοντά
        pd_ = ctx.get(ev)["draw"] * 1.25 * (1 - abs(2 * q - 1)) ** 0.7
        return Pred(p=[max(0.02, q - pd_ / 2), pd_, max(0.02, 1 - q - pd_ / 2)])

    def update(self, ev, ctx):
        q, d = self._q(ev)
        res = 1.0 if ev.hs > ev.as_ else 0.0 if ev.hs < ev.as_ else 0.5
        mov = abs(ev.hs - ev.as_)
        mult = math.log(mov + 1) * 2.2 / ((d if res == 1 else -d) * 0.001 + 2.2) if mov else 1.0
        delta = self.k[ev.sport] * max(0.5, mult) * (res - q)
        self.r[(ev.league, ev.home)] += delta
        self.r[(ev.league, ev.away)] -= delta


class Ratings(Expert):
    """Επίθεση/άμυνα κάθε ομάδας (πόντοι πάνω/κάτω από τον μέσο όρο της λίγκας), διορθώνεται μετά από κάθε αγώνα."""
    name = "ratings"

    def __init__(self, lr_basket=0.06, lr_football=0.035, regress=0.5):
        self.lr = {"basket": lr_basket, "football": lr_football}
        self.regress = regress
        self.o, self.d = defaultdict(float), defaultdict(float)
        self.season = {}

    def _season(self, ev):
        if self.season.get(ev.league) != ev.season:
            if ev.league in self.season:
                for D in (self.o, self.d):
                    for t in [t for t in D if t[0] == ev.league]:
                        D[t] *= (1 - self.regress)
            self.season[ev.league] = ev.season

    def _pts(self, ev, ctx):
        self._season(ev)
        s = ctx.get(ev)
        h, a = (ev.league, ev.home), (ev.league, ev.away)
        mh = s["mh"] + self.o[h] + self.d[a]
        ma = s["ma"] + self.o[a] + self.d[h]
        lo = 0.15 if ev.sport == "football" else 30
        return max(lo, mh), max(lo, ma)

    def predict(self, ev, ctx):
        return Pred(*self._pts(ev, ctx))

    def update(self, ev, ctx):
        mh, ma = self._pts(ev, ctx)
        lr = self.lr[ev.sport]
        h, a = (ev.league, ev.home), (ev.league, ev.away)
        eh, ea = ev.hs - mh, ev.as_ - ma
        self.o[h] += lr * eh; self.d[a] += lr * eh
        self.o[a] += lr * ea; self.d[h] += lr * ea


class Form(Expert):
    """Φόρμα: μέσος όρος (υπέρ - κατά) και συνόλου στους τελευταίους N αγώνες κάθε ομάδας."""
    name = "form"

    def __init__(self, n=8):
        self.hist = defaultdict(lambda: deque(maxlen=n))

    def predict(self, ev, ctx):
        s = ctx.get(ev)
        h, a = self.hist[(ev.league, ev.home)], self.hist[(ev.league, ev.away)]
        if len(h) < 3 or len(a) < 3:
            return None
        nh = np.mean([x[0] for x in h]); na = np.mean([x[0] for x in a])      # καθαρή διαφορά ανά αγώνα
        th = np.mean([x[1] for x in h]); ta = np.mean([x[1] for x in a])      # σύνολο ανά αγώνα
        hfa = s["mh"] - s["ma"]
        m = hfa + 0.5 * (nh - na)
        t = 0.5 * (th + ta)
        return Pred(max(0.1, (t + m) / 2), max(0.1, (t - m) / 2))

    def update(self, ev, ctx):
        self.hist[(ev.league, ev.home)].append((ev.hs - ev.as_, ev.hs + ev.as_))
        self.hist[(ev.league, ev.away)].append((ev.as_ - ev.hs, ev.hs + ev.as_))


class Market(Expert):
    """Η αγορά (αποδόσεις κλεισίματος) σαν ένας ακόμα ειδικός. Χωρίς αποδόσεις: καμία γνώμη."""
    name = "market"

    def predict(self, ev, ctx):
        if not (ev.mkt_ph == ev.mkt_ph):          # NaN
            return None
        s = ctx.get(ev)
        p = [ev.mkt_ph, ev.mkt_pd, ev.mkt_pa] if ev.sport == "football" else [ev.mkt_ph, ev.mkt_pa]
        mh = ma = None
        if ev.sport == "basket":
            m = -ev.mkt_spread if ev.mkt_spread == ev.mkt_spread else float(norm.ppf(min(max(ev.mkt_ph, 1e-3), 1 - 1e-3)) * math.sqrt(s["vm"]))
            t = ev.mkt_total if ev.mkt_total == ev.mkt_total else s["mh"] + s["ma"]
            mh, ma = (t + m) / 2, (t - m) / 2
        elif ev.odds_over == ev.odds_over and ev.odds_under == ev.odds_under:
            po = (1 / ev.odds_over) / (1 / ev.odds_over + 1 / ev.odds_under)
            lo, hi = 0.3, 6.0                        # σύνολο γκολ λ ώστε P(>2.5) = po
            for _ in range(40):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if 1 - poisson.cdf(2, mid) < po else (lo, mid)
            t = (lo + hi) / 2
            share = 0.5 + 0.5 * (ev.mkt_ph - ev.mkt_pa)       # περίπου πόσα από τα γκολ είναι του γηπεδούχου
            mh, ma = t * share, t * (1 - share)
        return Pred(mh, ma, p)


EXPERTS = [HomeBase, Elo, Ratings, Form, Market]
