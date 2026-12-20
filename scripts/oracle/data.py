"""
Oracle · κοινά δεδομένα: όλοι οι αγώνες όλων των λιγκών σε ΕΝΑ format, με τις αποδόσεις κλεισίματος όπου υπάρχουν.

Στήλες του Events.df (μία γραμμή = ένας αγώνας):
  sport        "basket" | "football"
  league       κωδικός (NBA, E, U, GBL, WBL2, E0, SP1, I1, D1, F1, G1)
  season       σεζόν (2026 = 2026-27)
  date         YYYY-MM-DD
  gid          μοναδικό id αγώνα "<league>-<season>-<code>"
  home, away   κωδικοί/ονόματα ομάδων
  hs, as_      τελικό σκορ (NaN αν δεν έχει παιχτεί)
  played       bool
  mkt_ph       πιθανότητα νίκης γηπεδούχου της αγοράς (χωρίς περιθώριο)· ποδόσφαιρο: 1 του 1Χ2
  mkt_pd       ποδόσφαιρο: Χ (ισοπαλία)
  mkt_pa       φιλοξενούμενου (μπάσκετ: 1 - mkt_ph)
  odds_h/d/a   οι αποδόσεις (για ROI)
  mkt_spread   γραμμή χάντικαπ για τον γηπεδούχο (NBA)
  mkt_total    γραμμή συνόλου (NBA· ποδόσφαιρο: 2.5)
  odds_over, odds_under
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
FOOT = ROOT / "data" / "football" / "matches.csv.gz"
BASKET = ["NBA", "E", "U", "GBL", "WBL2"]
FOOTBALL = ["E0", "SP1", "I1", "D1", "F1", "G1"]
COLS = ["sport", "league", "season", "date", "gid", "home", "away", "hs", "as_", "played", "mkt_ph", "mkt_pd", "mkt_pa",
        "odds_h", "odds_d", "odds_a", "mkt_spread", "mkt_total", "odds_over", "odds_under"]


def novig(*odds):
    """Πιθανότητες χωρίς περιθώριο από δεκαδικές αποδόσεις (αναλογική μέθοδος)."""
    inv = np.array([1 / o if o and o > 1 else np.nan for o in odds], dtype=float)
    return inv / np.nansum(inv) if np.isfinite(inv).all() else [np.nan] * len(odds)


class Events:
    """Φορτώνει και ενοποιεί. Events(seasons_back=4).df -> ταξινομημένο ανά ημερομηνία."""

    def __init__(self, seasons_back=4, football_from=None):
        self.seasons_back = seasons_back
        frames = [self._basket(c) for c in BASKET] + [self._football(football_from)]
        df = pd.concat([f for f in frames if f is not None and len(f)], ignore_index=True)
        df["played"] = df["hs"].notna() & df["as_"].notna()
        self.df = df[COLS].sort_values(["date", "league", "gid"]).reset_index(drop=True)

    # ------------------------------------------------------------------ μπάσκετ
    def _basket(self, code):
        files = sorted(RAW.glob(f"{code}[0-9][0-9][0-9][0-9]_games.csv"))[-self.seasons_back:]
        out = []
        for f in files:
            season = int(f.name[len(code):len(code) + 4])
            g = pd.read_csv(f, dtype={"homecode": str, "awaycode": str})
            played = g["played"].astype(str).str.lower().isin(["true", "1"])
            d = pd.DataFrame({"sport": "basket", "league": code, "season": season, "date": g["date"].astype(str),
                              "gid": [f"{code}-{season}-{c}" for c in g["gameCode"]], "code": g["gameCode"],
                              "home": g["homecode"].astype(str), "away": g["awaycode"].astype(str),
                              "hs": g["homescore"].where(played), "as_": g["awayscore"].where(played)})
            d = self._basket_odds(d, code, season)
            out.append(d)
        return pd.concat(out, ignore_index=True) if out else None

    def _basket_odds(self, d, code, season):
        for c in ["mkt_ph", "mkt_pd", "mkt_pa", "odds_h", "odds_d", "odds_a", "mkt_spread", "mkt_total", "odds_over", "odds_under"]:
            d[c] = np.nan
        cl = RAW / f"{code}{season}_closing.csv"          # EuroLeague / EuroCup / GBL: 1-2 κλεισίματος
        if cl.exists():
            c = pd.read_csv(cl).drop_duplicates("gameCode", keep="last").set_index("gameCode")
            m = d["code"].map(c["odds_home"]), d["code"].map(c["odds_away"])
            d["odds_h"], d["odds_a"] = m
        od = RAW / f"{code}{season}_odds.csv"               # NBA: ESPN/DraftKings (νικητής, χάντικαπ, σύνολο)
        if od.exists():
            o = pd.read_csv(od).sort_values("fetched_at")
            o = o[o["kind"] == "close"] if (o["kind"] == "close").any() else o
            o = o.drop_duplicates("gameCode", keep="last").set_index("gameCode")
            d["odds_h"] = d["code"].map(o["ml_home"])
            d["odds_a"] = d["code"].map(o["ml_away"])
            d["mkt_spread"] = d["code"].map(o["spread"])
            d["mkt_total"] = d["code"].map(o["total"])
            d["odds_over"] = d["code"].map(o["over_odds"])
            d["odds_under"] = d["code"].map(o["under_odds"])
        p = [novig(h, a) for h, a in zip(d["odds_h"], d["odds_a"])]
        d["mkt_ph"] = [x[0] for x in p]
        d["mkt_pa"] = [x[1] for x in p]
        return d

    # ------------------------------------------------------------------ ποδόσφαιρο
    def _football(self, since=None):
        if not FOOT.exists():
            return None
        m = pd.read_csv(FOOT, low_memory=False)
        m = m[m["div"].isin(FOOTBALL)]
        last = m["season"].max()
        m = m[m["season"] >= (since or last - self.seasons_back + 1)]
        pick = lambda a, b: m[a].where(m[a].notna(), m[b])   # κλεισίματος, αλλιώς πριν το ματς
        d = pd.DataFrame({"sport": "football", "league": m["div"], "season": m["season"].astype(int), "date": m["date"].astype(str),
                          "home": m["home"], "away": m["away"], "hs": m["fthg"], "as_": m["ftag"],
                          "odds_h": pick("avgch", "avgh"), "odds_d": pick("avgcd", "avgd"), "odds_a": pick("avgca", "avga"),
                          "odds_over": pick("avgc_o25", "avg_o25"), "odds_under": pick("avgc_u25", "avg_u25")})
        d["gid"] = [f"{l}-{s}-{dt}-{h}-{a}" for l, s, dt, h, a in zip(d.league, d.season, d.date, d.home, d.away)]
        p = [novig(h, x, a) for h, x, a in zip(d["odds_h"], d["odds_d"], d["odds_a"])]
        d["mkt_ph"], d["mkt_pd"], d["mkt_pa"] = [x[0] for x in p], [x[1] for x in p], [x[2] for x in p]
        d["mkt_spread"] = np.nan
        d["mkt_total"] = np.where(d["odds_over"].notna(), 2.5, np.nan)
        return d


if __name__ == "__main__":
    ev = Events()
    df = ev.df
    print(df.groupby(["league"]).agg(games=("gid", "size"), played=("played", "sum"), with_odds=("mkt_ph", lambda s: s.notna().sum()),
                                     first=("date", "min"), last=("date", "max")).to_string())
