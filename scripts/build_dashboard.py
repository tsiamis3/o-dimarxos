"""
Δεδομένα του νέου σάιτ (αρχική + dashboard), κατευθείαν από τα data/ του repo.

  site/data/home.json        προγνωστικά των επόμενων αγώνων (όλες οι λίγκες) + ρεκόρ του μοντέλου
  site/data/prof_<L>.json, logs_<L>.json, search.json   σελίδες ομάδας/παίκτη και αναζήτηση (profiles.py)
  site/data/dash_<L>.json    ό,τι χρειάζονται τα widgets του dashboard για μία λίγκα

Λίγκες: μπάσκετ (E, U, GBL, NBA, WBL2) από data/raw + data/predictions, ποδόσφαιρο (E0, SP1, I1, D1, F1, G1)
από data/football/matches.csv.gz + site/football.json (scripts/football/score_models.py).
Τα tips (OLBG, Betarades) τα διαβάζει ο browser από το site/tips.json, ώστε να ανανεώνονται κάθε 6 ώρες.

    python scripts/build_dashboard.py
"""
import json
import re
import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import numpy as np
import pandas as pd

from config import COMPETITIONS, PRED_DIR, RAW_DIR, SITE_DATA, current_season

ROOT = Path(__file__).resolve().parents[1]
FOOT = ROOT / "data" / "football"
FOOT_JSON = ROOT / "site" / "football.json"
FOOT_LEAGUES = {"E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga", "F1": "Ligue 1",
                "G1": "Super League"}
BASKET = ["NBA", "E", "U", "GBL", "WBL2"]
HOME_DAYS = 2            # η αρχική δείχνει αγώνες από σήμερα έως +2 μέρες


def r(x, n=1):
    """Στρογγύλεμα που αντέχει NaN/None (-> None στο JSON)."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    return round(float(x), n)


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=lambda o: None), encoding="utf-8")
    print(f"  {path.relative_to(ROOT)}: {path.stat().st_size / 1024:.0f} KB")


def to_min(s):
    """'26:00' -> 26.0 λεπτά."""
    try:
        m, sec = str(s).split(":")[:2]
        return int(m) + int(sec) / 60
    except (ValueError, TypeError):
        return 0.0


class Record:
    """Ρεκόρ των προγνωστικών του μοντέλου (edge CSV + τελικά σκορ): για κάθε αγορά, όλα τα picks με θετικό EV."""

    MARKETS = {"ml": "Νικητής", "spread": "Χάντικαπ", "total": "Over/Under"}

    def __init__(self, edge, games):
        g = games[games["played"]][["gameCode", "homescore", "awayscore"]]
        # η τελευταία πρόβλεψη πριν από τον αγώνα (το μοντέλο τρέχει κάθε πρωί)
        a = edge[edge["made_at"] <= edge["date"]].sort_values("made_at").drop_duplicates("gameCode", keep="last")
        a = a.merge(g, on="gameCode")
        a["margin"] = a["homescore"] - a["awayscore"]
        a["tot"] = a["homescore"] + a["awayscore"]
        self.all = a                              # όλα τα προγνωστικά (νικητής, σκορ)
        self.e = a[a["mkt_p"].notna()]            # όσα είχαν και αποδόσεις (picks με EV)

    def _profit(self, row, k):
        side, odds = row[f"{k}_side"], row[f"{k}_odds"]
        if k == "ml":
            win = row.margin > 0 if side == "home" else row.margin < 0
        elif k == "spread":
            m = row.margin + row.mkt_spread
            if m == 0:
                return 0.0
            win = m > 0 if side == "home" else m < 0
        else:
            d = row.tot - row.mkt_total
            if d == 0:
                return 0.0
            win = d > 0 if side == "over" else d < 0
        return odds - 1 if win else -1.0

    def summary(self):
        out = {}
        for k, name in self.MARKETS.items():
            q = self.e[self.e[f"{k}_ev"] > 0].copy()
            if q.empty:
                out[k] = {"name": name, "n": 0}
                continue
            q["pl"] = q.apply(lambda x: self._profit(x, k), axis=1)
            q = q.sort_values("date")
            daily = q.groupby("date")["pl"].sum().cumsum()
            last30 = q[q["date"] >= (date.today() - timedelta(days=30)).isoformat()]
            out[k] = {"name": name, "n": int(len(q)), "won": int((q.pl > 0).sum()), "lost": int((q.pl < 0).sum()),
                      "units": r(q.pl.sum(), 2), "roi": r(q.pl.mean(), 4), "avg_odds": r(q[f"{k}_odds"].mean(), 2),
                      "n30": int(len(last30)), "roi30": r(last30.pl.mean(), 4) if len(last30) else None,
                      "curve": [[d, r(v, 2)] for d, v in daily.items()]}
        a = self.all
        ok = (a.p_home > .5) == (a.margin > 0)
        a30 = a[a["date"] >= (date.today() - timedelta(days=30)).isoformat()]
        ok30 = (a30.p_home > .5) == (a30.margin > 0)
        out["winner"] = {"name": "Σωστός νικητής", "n": int(len(a)), "acc": r(ok.mean(), 4) if len(a) else None,
                         "n30": int(len(a30)), "acc30": r(ok30.mean(), 4) if len(a30) else None,
                         "mae_margin": r((a.line.mul(-1) - a.margin).abs().mean(), 1) if len(a) else None,
                         "mae_total": r((a.total - a.tot).abs().mean(), 1) if len(a) else None}
        return out


class BasketLeague:
    """Όλα τα δεδομένα μιας λίγκας μπάσκετ για το dashboard."""

    def __init__(self, code, season):
        self.code, self.season, self.name = code, season, COMPETITIONS[code]
        g = pd.read_csv(RAW_DIR / f"{code}{season}_games.csv", dtype={"homecode": str, "awaycode": str})
        g["played"] = g["played"].astype(str).str.lower().isin(["true", "1"])
        self.games = g
        bp = RAW_DIR / f"{code}{season}_box.csv.gz"
        self.box = pd.read_csv(bp, dtype={"Team": str, "Player_ID": str}) if bp.exists() else None
        ep = PRED_DIR / f"{code}_edge.csv"
        self.edge = pd.read_csv(ep, dtype={"home": str, "away": str}) if ep.exists() else None
        self.names = {}
        for side in ("home", "away"):
            for c, n in zip(g[f"{side}code"], g[f"{side}team"]):
                self.names[str(c)] = str(n)

    # ------------------------------------------------------------------ ομάδες
    def abbr(self, c):
        c = str(c)
        if c.isalpha() and len(c) <= 4:
            return c.upper()
        n = self.names.get(c, c)
        w = [x for x in n.replace(".", " ").split() if x[:1].isalpha()]
        return (w[0][:3] if w else c[:3]).upper()

    def team_name(self, c):
        n = self.names.get(str(c), str(c))
        return n.title() if n.isupper() else n

    def standings(self):
        p = self.games[self.games["played"]].sort_values(["date", "time"])
        rows = {}
        for x in p.itertuples():
            for c, pf, pa, home in ((x.homecode, x.homescore, x.awayscore, 1), (x.awaycode, x.awayscore, x.homescore, 0)):
                t = rows.setdefault(c, {"w": 0, "l": 0, "pf": 0, "pa": 0, "hw": 0, "hl": 0, "aw": 0, "al": 0, "seq": []})
                win = pf > pa
                t["w" if win else "l"] += 1
                t["pf"] += pf; t["pa"] += pa
                t[("h" if home else "a") + ("w" if win else "l")] += 1
                t["seq"].append(1 if win else 0)
        out = []
        for c, t in rows.items():
            gp = t["w"] + t["l"]
            seq = t["seq"]
            k = 1
            while k < len(seq) and seq[-k - 1] == seq[-1]:
                k += 1
            out.append({"t": c, "gp": gp, "w": t["w"], "l": t["l"], "pct": r(t["w"] / gp, 3),
                        "pf": r(t["pf"] / gp), "pa": r(t["pa"] / gp), "diff": r((t["pf"] - t["pa"]) / gp),
                        "home": f'{t["hw"]}-{t["hl"]}', "away": f'{t["aw"]}-{t["al"]}',
                        "l10": seq[-10:], "streak": ("W" if seq[-1] else "L") + str(k)})
        return sorted(out, key=lambda z: (-z["pct"], -z["diff"]))

    def team_stats(self):
        """Advanced ανά ομάδα από τα box scores: ρυθμός, ORtg/DRtg, four factors."""
        if self.box is None:
            return []
        b = self.box.copy()
        num = ["Points", "FieldGoalsMade2", "FieldGoalsAttempted2", "FieldGoalsMade3", "FieldGoalsAttempted3",
               "FreeThrowsMade", "FreeThrowsAttempted", "OffensiveRebounds", "DefensiveRebounds", "TotalRebounds",
               "Assistances", "Steals", "Turnovers", "BlocksFavour"]
        for c in num:
            b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0)
        t = b.groupby(["Gamecode", "Team"], as_index=False)[num].sum()
        t["FGA"] = t.FieldGoalsAttempted2 + t.FieldGoalsAttempted3
        t["FGM"] = t.FieldGoalsMade2 + t.FieldGoalsMade3
        t["poss"] = t.FGA + 0.44 * t.FreeThrowsAttempted - t.OffensiveRebounds + t.Turnovers
        o = t.rename(columns={c: "o_" + c for c in t.columns if c not in ("Gamecode",)})
        m = t.merge(o, on="Gamecode")
        m = m[m.Team != m.o_Team]
        s = m.groupby("Team").sum(numeric_only=True)
        gp = m.groupby("Team").size()
        poss = (s.poss + s.o_poss) / 2
        out = []
        for c in s.index:
            x = s.loc[c]
            out.append({
                "t": str(c), "gp": int(gp[c]), "pace": r(poss[c] / gp[c]),
                "ortg": r(100 * x.Points / poss[c]), "drtg": r(100 * x.o_Points / poss[c]),
                "net": r(100 * (x.Points - x.o_Points) / poss[c]),
                "efg": r((x.FGM + 0.5 * x.FieldGoalsMade3) / x.FGA, 3),
                "tov": r(x.Turnovers / x.poss, 3),
                "orb": r(x.OffensiveRebounds / (x.OffensiveRebounds + x.o_DefensiveRebounds), 3),
                "ftr": r(x.FreeThrowsAttempted / x.FGA, 3),
                "par3": r(x.FieldGoalsAttempted3 / x.FGA, 3), "p3": r(x.FieldGoalsMade3 / max(1, x.FieldGoalsAttempted3), 3),
                "ast": r(x.Assistances / gp[c]), "stl": r(x.Steals / gp[c]), "blk": r(x.BlocksFavour / gp[c]),
                "o_efg": r((x.o_FGM + 0.5 * x.o_FieldGoalsMade3) / x.o_FGA, 3),
                "o_tov": r(x.o_Turnovers / x.o_poss, 3),
            })
        return out

    # ------------------------------------------------------------------ παίκτες
    def players(self, min_gp=3):
        if self.box is None:
            return [], {}
        b = self.box[pd.to_numeric(self.box["IsPlaying"], errors="coerce").fillna(1) > 0].copy()
        b["MIN"] = b["Minutes"].map(to_min)
        b = b[b.MIN > 0]
        num = {"Points": "pts", "TotalRebounds": "reb", "Assistances": "ast", "Steals": "stl", "BlocksFavour": "blk",
               "Turnovers": "tov", "FieldGoalsMade3": "tpm", "FieldGoalsAttempted3": "tpa", "Valuation": "pir",
               "FreeThrowsAttempted": "fta", "FieldGoalsAttempted2": "fga2", "Plusminus": "pm", "OffensiveRebounds": "oreb"}
        for c in num:
            b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0)
        b = b.rename(columns=num)
        b["fga"] = b.fga2 + b.tpa
        agg = b.groupby("Player_ID").agg(name=("Player", "last"), team=("Team", "last"), gp=("Gamecode", "nunique"),
                                          min=("MIN", "sum"), **{k: (k, "sum") for k in list(num.values()) + ["fga"]})
        agg = agg[agg.gp >= min_gp]
        out = []
        for pid, x in agg.iterrows():
            nm = str(x["name"])
            if "," in nm:
                last, first = [s.strip() for s in nm.split(",", 1)]
                nm = f"{first} {last}".title() if nm.isupper() else f"{first} {last}"
            ts = x.pts / (2 * (x.fga + 0.44 * x.fta)) if (x.fga + x.fta) > 0 else None
            g = x.gp
            out.append({"id": pid, "n": nm, "t": str(x.team), "gp": int(g), "min": r(x["min"] / g),
                        "pts": r(x.pts / g), "reb": r(x.reb / g), "ast": r(x.ast / g), "stl": r(x.stl / g),
                        "blk": r(x.blk / g), "tov": r(x.tov / g), "tpm": r(x.tpm / g), "pir": r(x.pir / g),
                        "pm": r(x.pm / g), "ts": r(ts, 3), "p3": r(x.tpm / x.tpa, 3) if x.tpa >= 10 else None,
                        "pts36": r(36 * x.pts / x["min"]) if x["min"] > 0 else None})
        # κορυφαίες εμφανίσεις (ένας αγώνας)
        dates = dict(zip(self.games.gameCode, self.games.date))
        tops = {}
        for k in ("pts", "reb", "ast", "pir", "tpm"):
            tt = b.nlargest(25, k)
            tops[k] = [{"n": out_name(p), "t": str(t), "v": int(v), "d": dates.get(gc), "g": int(gc)}
                       for p, t, v, gc in zip(tt.Player, tt.Team, tt[k], tt.Gamecode)]
        return out, tops

    # ------------------------------------------------------------------ αγώνες
    def results(self, n=500):  # όλη η σεζόν: χρειάζεται για φόρμα και αλληλοεπιδράσεις στο pop up αγώνα
        p = self.games[self.games["played"]].sort_values(["date", "time"]).tail(n)
        return [{"d": x.date, "h": x.homecode, "a": x.awaycode, "hs": int(x.homescore), "as": int(x.awayscore),
                 "rd": None if pd.isna(x.Round) else r(x.Round, 0)} for x in p.itertuples()][::-1]

    def upcoming(self):
        if self.edge is None:
            return []
        # η ημερομηνία της πηγής μπορεί να είναι «χθες» για αγώνα που παίζεται απόψε μετά τα μεσάνυχτα Ελλάδας
        # (NBA σε ώρα ΗΠΑ): φιλτράρουμε με την ώρα έναρξης σε ώρα Ελλάδας και κρατάμε και όσους ξεκίνησαν έως 3 ώρες πριν
        since = (date.today() - timedelta(days=1)).isoformat()
        now = datetime.now(ATH) - timedelta(hours=3)
        e = self.edge[self.edge["date"] >= since].sort_values("made_at").drop_duplicates("gameCode", keep="last")
        times = dict(zip(self.games.gameCode, self.games.time))
        played = set(self.games.loc[self.games["played"], "gameCode"])
        out = []
        for x in e.sort_values("date").itertuples():
            d, tm = to_athens(x.date, times.get(x.gameCode), self.code)
            if x.gameCode in played or d < now.strftime("%Y-%m-%d") or (
                    tm and f"{d} {tm}" < now.strftime("%Y-%m-%d %H:%M")):
                continue
            g = {"g": int(x.gameCode), "d": d, "tm": tm, "h": str(x.home), "a": str(x.away),
                 "p": r(x.p_home, 3), "line": r(x.line), "tot": r(x.total), "mp": r(x.mkt_p, 3),
                 "ms": r(x.mkt_spread), "mt": r(x.mkt_total), "picks": []}
            for k in ("ml", "spread", "total"):
                ev = getattr(x, f"{k}_ev")
                if pd.notna(ev):
                    g["picks"].append({"k": k, "side": getattr(x, f"{k}_side"), "odds": r(getattr(x, f"{k}_odds"), 2),
                                       "ev": r(ev, 3), "rec": bool(getattr(x, f"{k}_rec") is True or getattr(x, f"{k}_rec") == "True")})
            out.append(g)
        return out

    def trends(self):
        """Ανά εβδομάδα: μέσος όρος συνόλου πόντων και % νικών γηπεδούχου."""
        p = self.games[self.games["played"]].copy()
        if p.empty:
            return []
        p["wk"] = pd.to_datetime(p["date"]).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
        p["tot"] = p.homescore + p.awayscore
        p["hw"] = (p.homescore > p.awayscore).astype(int)
        p["margin"] = (p.homescore - p.awayscore).abs()
        w = p.groupby("wk").agg(n=("tot", "size"), tot=("tot", "mean"), hw=("hw", "mean"), close=("margin", lambda m: (m <= 5).mean()))
        return [{"wk": k, "n": int(v.n), "tot": r(v.tot), "hw": r(v.hw, 3), "close": r(v.close, 3)} for k, v in w.iterrows()]

    def facts(self):
        p = self.games[self.games["played"]]
        if p.empty:
            return {}
        tot = p.homescore + p.awayscore
        mg = (p.homescore - p.awayscore)
        big = p.loc[mg.abs().idxmax()]
        hi = p.loc[tot.idxmax()]
        return {"games": int(len(p)), "left": int((~self.games["played"]).sum()), "avg_tot": r(tot.mean()),
                "home_win": r((mg > 0).mean(), 3), "close": r((mg.abs() <= 5).mean(), 3),
                "blowout": {"d": big.date, "h": big.homecode, "a": big.awaycode, "hs": int(big.homescore), "as": int(big.awayscore)},
                "highest": {"d": hi.date, "h": hi.homecode, "a": hi.awaycode, "hs": int(hi.homescore), "as": int(hi.awayscore)}}

    def build(self):
        st = self.standings()
        teams = {c: {"n": self.team_name(c), "ab": self.abbr(c)} for c in self.names}
        players, tops = self.players()
        rec = Record(self.edge, self.games).summary() if self.edge is not None else None
        return {"code": self.code, "name": self.name, "sport": "basket", "season": self.season,
                "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "teams": teams,
                "standings": st, "team_stats": self.team_stats(), "players": players, "tops": tops,
                "results": self.results(), "upcoming": self.upcoming(), "trends": self.trends(),
                "facts": self.facts(), "record": rec}


def out_name(n):
    n = str(n)
    if "," in n:
        last, first = [s.strip() for s in n.split(",", 1)]
        n = f"{first} {last}"
    return n.title() if n.isupper() else n


class FootLeague:
    """Ποδοσφαιρικό πρωτάθλημα: βαθμολογία, στατιστικά αγώνων/ομάδων, επόμενοι αγώνες με τα μοντέλα σκορ."""

    def __init__(self, div, matches, fj):
        self.div, self.name = div, FOOT_LEAGUES[div]
        m = matches[matches["div"] == div]
        self.season = int(m["season"].max())
        self.m = m[m["season"] == self.season].dropna(subset=["fthg", "ftag"]).sort_values("date")
        self.fj = fj or {}

    def standings(self):
        rows = {}
        for x in self.m.itertuples():
            for t, gf, ga, home in ((x.home, x.fthg, x.ftag, 1), (x.away, x.ftag, x.fthg, 0)):
                s = rows.setdefault(t, {"p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "seq": [], "cs": 0, "fts": 0})
                s["p"] += 1; s["gf"] += gf; s["ga"] += ga
                k = "w" if gf > ga else "d" if gf == ga else "l"
                s[k] += 1; s["seq"].append(k.upper())
                s["cs"] += ga == 0; s["fts"] += gf == 0
        out = [{"t": t, "gp": s["p"], "w": s["w"], "dr": s["d"], "l": s["l"], "gf": int(s["gf"]), "ga": int(s["ga"]),
                "gd": int(s["gf"] - s["ga"]), "pts": 3 * s["w"] + s["d"], "form": s["seq"][-5:],
                "cs": int(s["cs"]), "fts": int(s["fts"])} for t, s in rows.items()]
        return sorted(out, key=lambda z: (-z["pts"], -z["gd"], -z["gf"]))

    def team_stats(self):
        out = []
        cols = [("hs", "as"), ("hst", "ast"), ("hc", "ac"), ("hy", "ay"), ("hr", "ar"), ("hf", "af")]
        for t in pd.unique(pd.concat([self.m.home, self.m.away])):
            h, a = self.m[self.m.home == t], self.m[self.m.away == t]
            n = len(h) + len(a)
            d = {"t": t, "gp": n}
            for (hc, ac), k in zip(cols, ["sh", "sot", "cor", "yel", "red", "fls"]):
                f = (h[hc].sum() + a[ac].sum()) / n if n else None
                ag = (h[ac].sum() + a[hc].sum()) / n if n else None
                d[k], d["o_" + k] = r(f, 2), r(ag, 2)
            g = pd.concat([h.fthg + h.ftag, a.fthg + a.ftag])
            d["o25"] = r((g > 2.5).mean(), 3)
            d["btts"] = r(pd.concat([(h.fthg > 0) & (h.ftag > 0), (a.fthg > 0) & (a.ftag > 0)]).mean(), 3)
            out.append(d)
        return out

    def facts(self):
        m = self.m
        if m.empty:
            return {}
        tot = m.fthg + m.ftag
        return {"games": int(len(m)), "goals": r(tot.mean(), 2), "o25": r((tot > 2.5).mean(), 3),
                "btts": r(((m.fthg > 0) & (m.ftag > 0)).mean(), 3), "home": r((m.ftr == "H").mean(), 3),
                "draw": r((m.ftr == "D").mean(), 3), "away": r((m.ftr == "A").mean(), 3),
                "nil": r((tot == 0).mean(), 3)}

    def trends(self):
        m = self.m.copy()
        if m.empty:
            return []
        m["wk"] = pd.to_datetime(m["date"]).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
        m["tot"] = m.fthg + m.ftag
        w = m.groupby("wk").agg(n=("tot", "size"), tot=("tot", "mean"), hw=("ftr", lambda s: (s == "H").mean()),
                                close=("ftr", lambda s: (s == "D").mean()))
        return [{"wk": k, "n": int(v.n), "tot": r(v.tot, 2), "hw": r(v.hw, 3), "close": r(v.close, 3)} for k, v in w.iterrows()]

    def results(self, n=500):  # όλη η σεζόν: χρειάζεται για φόρμα και αλληλοεπιδράσεις στο pop up αγώνα
        return [{"d": x.date, "h": x.home, "a": x.away, "hs": int(x.fthg), "as": int(x.ftag)}
                for x in self.m.tail(n).itertuples()][::-1]

    def upcoming(self):
        out = []
        for f in self.fj.get("fixtures", []):
            if f.get("div") != self.div:
                continue
            mdl = (f.get("models") or {}).get("nn") or {}
            mk = f.get("market") or {}
            od = f.get("odds") or {}
            mx = f.get("max") or {}
            picks = []
            for k, lab in (("H", "1"), ("D", "Χ"), ("A", "2")):
                if mdl.get(k) is not None and od.get(k):
                    picks.append({"k": "1x2", "side": lab, "odds": od[k], "max": mx.get(k), "ev": r(mdl[k] * od[k] - 1, 3), "rec": False})
            o25 = (mdl.get("o") or {}).get("2.5")
            if o25 is not None and od.get("O"):
                picks.append({"k": "total", "side": "over", "odds": od["O"], "max": mx.get("O"), "ev": r(o25 * od["O"] - 1, 3), "rec": False})
            if o25 is not None and od.get("U"):
                picks.append({"k": "total", "side": "under", "odds": od["U"], "max": mx.get("U"), "ev": r((1 - o25) * od["U"] - 1, 3), "rec": False})
            d, tm = to_athens(f.get("date"), f.get("time"), "football")
            out.append({"d": d, "tm": tm, "h": f.get("home"), "a": f.get("away"),
                        "pH": mdl.get("H"), "pD": mdl.get("D"), "pA": mdl.get("A"), "o25": o25, "btts": mdl.get("btts"),
                        "eh": mdl.get("eh"), "ea": mdl.get("ea"), "mH": mk.get("H"), "mD": mk.get("D"), "mA": mk.get("A"),
                        "mo25": mk.get("O"), "picks": picks})
        return out

    def record(self):
        b = ((self.fj.get("bets") or {}).get("nn") or {}).get("close") or {}
        out = {}
        for k, name in (("1x2", "1Χ2"), ("ou", "Over/Under 2.5")):
            x = b.get(k)
            if x:
                out[k] = {"name": name, "n": x.get("n"), "won": x.get("won"), "units": r(x.get("units"), 1),
                          "roi": r(x.get("roi"), 4), "avg_odds": r(x.get("avg_odds"), 2),
                          "curve": [[d, v] for d, v in (x.get("curve") or [])][-400:], "all_leagues": True}
        return out

    def build(self):
        st = self.standings()
        return {"code": self.div, "name": self.name, "sport": "football", "season": self.season,
                "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                "teams": {s["t"]: {"n": s["t"], "ab": s["t"][:3].upper()} for s in st},
                "standings": st, "team_stats": self.team_stats(), "results": self.results(),
                "upcoming": self.upcoming(), "trends": self.trends(), "facts": self.facts(), "record": self.record()}


# Σε ποια ζώνη ώρας δίνει κάθε πηγή την ώρα έναρξης· στο σάιτ όλα σε ώρα Ελλάδας
SRC_TZ = {"NBA": "America/New_York",            # ESPN, μετατρεπμένο σε ET από το nba_espn.py
          "E": "Europe/Berlin", "U": "Europe/Berlin",   # EuroLeague API: ώρα Κεντρικής Ευρώπης (OLY 20:15 = 21:15 Ελλάδας)
          "football": "Europe/London"}          # football-data.co.uk: ώρα Αγγλίας
ATH = ZoneInfo("Europe/Athens")
DASH = {}                                       # code -> δεδομένα dashboard (για τη NBA τριάδα)


def to_athens(d, tm, src):
    """(ημερομηνία, ώρα) της πηγής -> (ημερομηνία, ώρα) Ελλάδας. Χωρίς ώρα: όπως είναι."""
    tz = SRC_TZ.get(src)
    if not tz or not d or not isinstance(tm, str) or not re.match(r"^\d{1,2}:\d{2}", tm):
        return d, tm if isinstance(tm, str) else None
    t = datetime.strptime(f"{d} {tm[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz)).astimezone(ATH)
    return t.strftime("%Y-%m-%d"), t.strftime("%H:%M")


def home_window(up):
    """Αγώνες για την αρχική: έως +HOME_DAYS μέρες, αλλιώς οι δύο πρώτες μέρες της επόμενης αγωνιστικής."""
    today = date.today()
    up = [g for g in up if g["d"] and g["d"] >= (today - timedelta(days=1)).isoformat()]     # χθες: ματς μετά τα μεσάνυχτα
    if not up:
        return []
    first = date.fromisoformat(min(g["d"] for g in up))
    lim = max(today + timedelta(days=HOME_DAYS), first + timedelta(days=1)).isoformat()
    return [g for g in up if g["d"] <= lim]


def main():
    season = current_season()
    leagues, home = [], {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "leagues": [], "games": [], "record": {}}
    prof_b, prof_f = [], []                # για τις σελίδες ομάδας/παίκτη (profiles.py)
    for code in BASKET:
        if not (RAW_DIR / f"{code}{season}_games.csv").exists():
            continue
        try:
            lg = BasketLeague(code, season)
            d = lg.build()
        except Exception as ex:   # μία λίγκα με πρόβλημα δεν σταματά τις άλλες
            print(f"  {code}: σφάλμα {ex!r}")
            continue
        dump(SITE_DATA / f"dash_{code}.json", d)
        DASH[code] = d
        prof_b.append((code, lg, d))
        leagues.append({"code": code, "name": d["name"], "sport": "basket", "n": d["facts"].get("games", 0)})
        for g in home_window(d["upcoming"]):
            home["games"].append({"lg": code, **g, "hn": d["teams"].get(g["h"], {}).get("n", g["h"]),
                                  "an": d["teams"].get(g["a"], {}).get("n", g["a"])})
        home["record"][code] = d["record"]
    mp = FOOT / "matches.csv.gz"
    if mp.exists():
        matches = pd.read_csv(mp, low_memory=False)
        fj = json.loads(FOOT_JSON.read_text(encoding="utf-8")) if FOOT_JSON.exists() else {}
        for div in FOOT_LEAGUES:
            try:
                lg = FootLeague(div, matches, fj)
                d = lg.build()
            except Exception as ex:
                print(f"  {div}: σφάλμα {ex!r}")
                continue
            dump(SITE_DATA / f"dash_{div}.json", d)
            prof_f.append((div, lg, d))
            leagues.append({"code": div, "name": d["name"], "sport": "football", "n": d["facts"].get("games", 0)})
            home["games"] += [{"lg": div, **g, "hn": g["h"], "an": g["a"]} for g in home_window(d["upcoming"])]
            home["record"][div] = d["record"]
    home["leagues"] = leagues
    home["games"].sort(key=lambda g: (g["d"], g.get("tm") or "", g["lg"]))
    try:                                   # NBA: αποδόσεις ESPN/DraftKings + τριάδα της ημέρας με το γιατί
        from nba_tonight import NbaOdds, NbaTreble
        print(f"  NBA αποδόσεις: {NbaOdds().attach(home['games'])} αγώνες")
        home["nba_treble"] = NbaTreble(home["games"], DASH.get("NBA")).build()
        print(f"  NBA τριάδα: {len(home['nba_treble']['legs']) if home['nba_treble'] else 0} σκέλη")
    except Exception as ex:
        print(f"  NBA απόψε: σφάλμα {ex!r}")
    try:                                   # tips (OLBG, Betarades) ταιριασμένα με κάθε αγώνα, και με ελληνικά ονόματα
        from tips_match import TipMatcher
        print(f"  tips ταιριασμένα: {TipMatcher(home['games']).attach()}")
    except Exception as ex:
        print(f"  tips: σφάλμα {ex!r}")
    home["next"] = {}                      # πρόγραμμα όσων λιγκών δεν έχουν ακόμη προβλέψεις
    try:                                   # σελίδες ομάδας/παίκτη και αναζήτηση
        from profiles import build_all
        home["next"] = build_all(prof_b, prof_f, to_athens, FOOT / "espn")
    except Exception as ex:
        print(f"  προφίλ: σφάλμα {ex!r}")
    dump(SITE_DATA / "home.json", home)


if __name__ == "__main__":
    main()
