"""
Σελίδες ομάδας και παίκτη, και αναζήτηση.

  site/data/prof_<L>.json   ρόστερ με στατιστικά, διαθεσιμότητα και αναμενόμενα λεπτά, επόμενος αγώνας κάθε ομάδας
  site/data/logs_<L>.json   όλα τα ματς κάθε παίκτη (μόνο για τη σελίδα παίκτη)
  site/data/shots_<L><σεζόν>.json   σουτ (shots_agg.py: EuroLeague, EuroCup, NBA)
  site/data/search.json     ευρετήριο αναζήτησης: ομάδες και παίκτες όλων των λιγκών

Διαθεσιμότητα (χρώματα στο ρόστερ):
  r κόκκινο  δεν αναμένεται να παίξει     y κίτρινο  αμφίβολος
  g πράσινο  αναμένεται να πάρει περισσότερο χρόνο από τον μέσο όρο του     n  κανονικά
Πηγή: NBA -> λίστα τραυματιών ESPN. Οι υπόλοιπες λίγκες δεν έχουν τέτοια πηγή, οπότε εκτίμηση από τις σερί απουσίες
(PLAY: πόσο συχνά έπαιξε ο παίκτης στον επόμενο αγώνα μετά από k σερί απουσίες, σεζόν 2023-26).

Τρέχει μέσα από το build_dashboard.py.
"""
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

import shots_agg
import team_meta
from config import RAW_DIR, SITE_DATA
from player_cards import OUT as CARDS
from player_registry import link

# P(παίζει στον επόμενο | k σερί απουσίες). Μπάσκετ: E, U, GBL, NBA. Ποδόσφαιρο: P(στην αποστολή), 6 πρωταθλήματα
PLAY = {"basket": [.92, .50, .28, .23, .16, .13, .05], "football": [.93, .55, .34, .27, .22, .13]}
RED, YELLOW = .35, .70
# Αναμενόμενα λεπτά − μέσος όρος: [σταθ., τελ.5−Μ.Ο., τελ.3−τελ.5, V, V·Μ.Ο./20, Μ.Ο.−20, έλειψε στον τελευταίο]
# V = λεπτά που ανοίγουν από απόντες συμπαίκτες, πέρα από όσα έλειπαν ήδη στους 5 τελευταίους αγώνες.
# Εκπαίδευση σε σεζόν πριν το 2026-27, έλεγχος στο 2026-27: από όσους βγήκαν «πράσινοι», πόσοι έπαιξαν όντως παραπάνω (hit).
# Στον έλεγχο του NBA οι απόντες ήταν οι πραγματικοί του αγώνα (στην πράξη: λίστα ESPN), στις άλλες λίγκες η εκτίμηση PLAY.
MINUTES = {
    "NBA": {"co": [.047, .651, .308, .130, -.050, -.045, -.809], "green": 2.5, "hit": .755, "base": .556},
    "EU": {"co": [-.078, .437, .302, .043, -.014, -.101, -1.305], "green": 2.0, "hit": .637, "base": .530},
}
FOOT_MIN = {"co": [1.535, -.118, .591, .505], "green": 10, "hit": .67, "base": .467}
INJ_MAX_DAYS = 3                  # παλιότερη λίστα τραυματιών δεν χρησιμοποιείται
ESPN_OF = {"E0": "eng.1", "SP1": "esp.1", "I1": "ita.1", "D1": "ger.1", "F1": "fra.1", "G1": "gre.1"}
FOOT_AB = {"PAOK": "PAOK", "Panathinaikos": "PAO", "Olympiakos": "OLY", "Man City": "MCI", "Man United": "MUN", "Aston Villa": "AVL", "Nott'm Forest": "NFO",
           "Real Madrid": "RMA", "Ath Madrid": "ATM", "Ath Bilbao": "ATH", "Vallecano": "RAY", "La Coruna": "DEP", "Paris SG": "PSG", "Paris FC": "PFC",
           "Le Havre": "HAC", "Le Mans": "LEM", "Ein Frankfurt": "SGE", "FC Koln": "KOE", "RB Leipzig": "RBL", "M'gladbach": "BMG", "Crystal Palace": "CRY"}
POS = {"Guard": "Γκαρντ", "Forward": "Φόργουορντ", "Center": "Σέντερ"}
STATUS_GR = {"out": "Εκτός", "doubtful": "Μάλλον εκτός", "questionable": "Αμφίβολος", "day-to-day": "Μέρα με τη μέρα",
             "probable": "Πιθανός"}


def rnd(x, n=1):
    return None if x is None or not np.isfinite(float(x)) else round(float(x), n)


def play_prob(sport, streak):
    t = PLAY[sport]
    return t[min(streak, len(t) - 1)]


def color(p):
    return "r" if p < RED else "y" if p < YELLOW else "n"


def age(birth):
    try:
        b = date.fromisoformat(str(birth)[:10])
    except ValueError:
        return None
    t = date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def missed(k):
    return "έλειψε στον τελευταίο αγώνα" if k == 1 else f"εκτός στους {k} τελευταίους αγώνες"


def tail_streak(a):
    k = 0
    while k < len(a) and not a[len(a) - 1 - k]:
        k += 1
    return k


class Profiles:
    """Κοινή βάση: γράψιμο αρχείων και ευρετήριο αναζήτησης."""

    def __init__(self, code, dash, to_athens):
        self.code, self.d, self.to_athens = code, dash, to_athens
        self.today = datetime.now().date().isoformat()

    def write(self, name, obj):
        p = SITE_DATA / name
        p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        print(f"  {name}: {p.stat().st_size / 1024:.0f} KB")

    def team_info(self):
        out = {}
        st = {s["t"] for s in self.d["standings"]}         # χωρίς ομάδες που δεν έχουν παίξει στη λίγκα (π.χ. φιλικά)
        for c, t in self.d["teams"].items():
            if st and c not in st:
                continue
            m = team_meta.meta_for(c, t["n"], self.d["sport"])
            out[c] = {"n": t["n"], "ab": FOOT_AB.get(c, t["ab"]) if self.d["sport"] == "football" else t["ab"], "c1": m["c1"], "c2": m["c2"], "fg": m["fg"]}
        return out

    def round(self):
        """Επόμενη αγωνιστική: ο επόμενος αγώνας κάθε ομάδας, έως 3 μέρες μετά τον πρώτο. -> [{d, tm, h, a, hn, an}]"""
        T, out = self.team_info(), {}
        for t, g in self.next_games().items():
            h, a = (t, g["o"]) if g["h"] else (g["o"], t)
            if h in T and a in T:
                out[g["d"], h, a] = {"d": g["d"], "tm": g["tm"], "h": h, "a": a, "hn": T[h]["n"], "an": T[a]["n"]}
        if not out:
            return []
        lim = (date.fromisoformat(min(k[0] for k in out)) + timedelta(days=3)).isoformat()
        return sorted((g for g in out.values() if g["d"] <= lim), key=lambda g: (g["d"], g["tm"] or "", g["hn"]))

    def search_rows(self, players):
        """[τύπος, λίγκα, κωδικός, όνομα, ομάδα, βάρος για τη σειρά]"""
        T = self.team_info()
        rows = [["t", self.code, c, t["n"], "", 100] for c, t in T.items()]
        return rows + [["p", self.code, p["id"], p["n"], T.get(p["t"], {}).get("n", p["t"]),
                        round(p["gp"] * (p["min"] or 0) / 30)] for p in players]


class BasketProfiles(Profiles):
    REN = {"Points": "pts", "TotalRebounds": "reb", "OffensiveRebounds": "oreb", "Assistances": "ast", "Steals": "stl",
           "BlocksFavour": "blk", "Turnovers": "tov", "Valuation": "pir", "Plusminus": "pm", "FoulsCommited": "pf",
           "FieldGoalsMade2": "m2", "FieldGoalsAttempted2": "a2", "FieldGoalsMade3": "m3", "FieldGoalsAttempted3": "a3",
           "FreeThrowsMade": "mf", "FreeThrowsAttempted": "af"}
    LOG = ["min", "pts", "reb", "ast", "stl", "blk", "tov", "pir", "pm", "m2", "a2", "m3", "a3", "mf", "af"]

    def __init__(self, code, lg, dash, to_athens):
        super().__init__(code, dash, to_athens)
        self.cards = None
        self.lg = lg                                   # BasketLeague: games, box, season
        self.mm = MINUTES["NBA" if code == "NBA" else "EU"]
        self.box = self._box() if lg.box is not None else None
        self.inj, self.inj_at = self._injuries()

    # ------------------------------------------------------------------ φόρτωση
    def _box(self):
        from build_dashboard import to_min
        b = self.lg.box.rename(columns=self.REN).copy()
        b["Player_ID"] = b["Player_ID"].str.strip()
        b["min"] = b["Minutes"].map(to_min)
        for c in self.REN.values():
            b[c] = pd.to_numeric(b[c], errors="coerce")
        nopm = b["pm"].isna().all()
        b[list(self.REN.values())] = b[list(self.REN.values())].fillna(0)
        if nopm:
            b["pm"] = np.nan
        g = self.lg.games[["gameCode", "date", "time", "homecode", "awaycode", "homescore", "awayscore"]]
        b = b.merge(g, left_on="Gamecode", right_on="gameCode").sort_values(["date", "time", "Gamecode"])
        h = b["Team"] == b["homecode"]
        b["home"], b["opp"] = h.astype(int), np.where(h, b["awaycode"], b["homecode"])
        b["ts_"], b["os_"] = np.where(h, b["homescore"], b["awayscore"]), np.where(h, b["awayscore"], b["homescore"])
        return b

    def _injuries(self):
        p = RAW_DIR / "NBA_injuries.csv"
        if self.code != "NBA" or not p.exists():
            return {}, None
        d = pd.read_csv(p)
        if d.empty or str(d.fetched_at.max())[:10] < (date.today() - timedelta(days=INJ_MAX_DAYS)).isoformat():
            return {}, None
        return {x.pid: x for x in d.itertuples()}, str(d.fetched_at.max())

    def bio(self, pids):
        """Ύψος, βάρος, γέννηση, θέση. Ελληνική λίγκα: μέσω του ενιαίου μητρώου (ίδιος παίκτης σε EuroLeague/EuroCup)."""
        fs = [RAW_DIR / "NBA_bio.csv"] if self.code == "NBA" else sorted(RAW_DIR.glob("[EU]20*_bio.csv"))
        fs = [f for f in fs if f.exists()]
        if not fs:
            return {}
        b = pd.concat([pd.read_csv(f) for f in fs], ignore_index=True)
        b["pid"] = b.pid.astype(str).str.strip()
        b.loc[~b.height.between(160, 235), "height"] = np.nan
        b = b.groupby("pid")[[c for c in ("height", "birth_date", "position") if c in b]].last()
        out = {}
        for pid in pids:
            u = self.uid.get((self.code, pid), pid)
            if u in b.index:
                x = b.loc[u]
                out[pid] = {"h": rnd(x.height, 0), "age": age(x.birth_date),
                            "pos": POS.get(str(x.position).split()[0].title()) if pd.notna(x.position) else None}
        return out

    def link_leagues(self, others):
        """uid: ο ίδιος παίκτης σε E / U / GBL (π.χ. Ολυμπιακός: EuroLeague και GBL)."""
        self.uid = {}
        if self.code == "NBA" or self.box is None:
            return
        tabs = {(o.code, o.lg.season): o.box.drop_duplicates("Player_ID", keep="last")
                .rename(columns={"Player_ID": "pid", "Player": "player", "Team": "team"})[["pid", "player", "team"]]
                for o in others if o.box is not None and o.code != "NBA"}
        self.uid = link(tabs)

    # ------------------------------------------------------------------ διαθεσιμότητα και λεπτά
    def _state(self, pid, streak, avg, dressed):
        """-> (χρώμα, P(παίζει), αιτιολογία)"""
        x = self.inj.get(pid)
        if x is not None and x.weight > 0:
            s = STATUS_GR.get(str(x.status).lower(), x.status)
            c = "r" if x.weight >= .75 else "y" if x.weight >= .25 else "n"
            return c, 1 - x.weight, f"{s} (λίστα ESPN)"
        p = play_prob("basket", streak)
        if not streak:
            return "n", p, ""
        why = missed(streak)
        if dressed:
            return color(p), p, f"στην αποστολή χωρίς να παίξει, {why}"
        if self.inj and avg >= 12 and streak <= 3:                 # NBA: βασικός που έλειπε και δεν είναι πια στη λίστα τραυματιών
            return "y", max(p, .5), f"{why}, αλλά όχι στη λίστα τραυματιών"
        return color(p), p, why

    def roster(self, team, last_team):
        b = self.box[self.box.Team == team]
        games = b.drop_duplicates("Gamecode").Gamecode.tolist()
        M = b.pivot_table(index="Gamecode", columns="Player_ID", values="min", aggfunc="max").reindex(games)
        rows = []
        for pid in M.columns:
            a = M[pid].to_numpy()
            on = np.nan_to_num(a) > 0
            if not on.any():
                continue
            pl = a[on]
            first = int(np.argmax(on))
            st = tail_streak(on)
            gone = last_team.get(pid) != team      # έφυγε σε άλλη ομάδα της ίδιας λίγκας
            c, p, why = self._state(pid, st, pl.mean(), st > 0 and not np.isnan(a[-1]))
            rows.append({"pid": pid, "avg": pl.mean(), "l5": pl[-5:].mean(), "l3": pl[-3:].mean(), "n": len(pl), "st": st,
                         "m5": float((~on[first:][-5:]).mean()), "c": "r" if gone else c, "p": 0. if gone else p,
                         "why": why, "gone": gone})
        vv = [r["avg"] * ((1 - r["p"] if r["c"] != "n" else 0) - r["m5"]) for r in rows]
        out = {}
        for r, v in zip(rows, vv):
            V = sum(vv) - v
            x = np.array([1, r["l5"] - r["avg"], r["l3"] - r["l5"], V, V * r["avg"] / 20, r["avg"] - 20, float(r["st"] == 1)])
            em = float(np.clip(r["avg"] + x @ np.array(self.mm["co"]), 0, 42))
            if r["n"] < 3:
                em = r["avg"]
            c, why = r["c"], r["why"]
            if c == "n" and r["st"] == 0 and r["n"] >= 5 and em - r["avg"] >= self.mm["green"]:
                c = "g"
                why = "ανεβασμένα λεπτά τελευταία" if r["l5"] - r["avg"] >= 2 else "λεπτά από απόντες συμπαίκτες"
            if not r["gone"]:
                out[r["pid"]] = {"s": c, "pp": rnd(r["p"], 2), "why": why, "em": 0 if c == "r" else rnd(em)}
        return out

    def players(self):
        b = self.box
        P = b[b["min"] > 0]
        last_team = b.drop_duplicates("Player_ID", keep="last").set_index("Player_ID").Team.to_dict()
        state = {}
        for t in P.Team.unique():
            state.update(self.roster(t, last_team))
        bio = self.bio(P.Player_ID.unique())
        tm = P.groupby(["Gamecode", "Team"])[["a2", "a3", "af", "tov"]].sum()
        tm["pl"] = tm.a2 + tm.a3 + .44 * tm.af + tm.tov
        dur = P.groupby(["Gamecode", "Team"])["min"].sum() / 5
        from build_dashboard import out_name
        out = []
        for pid, x in P.groupby("Player_ID"):
            s, n = x[["min", *self.REN.values()]].sum(min_count=1), len(x)
            k = list(zip(x.Gamecode, x.Team))
            den = s["min"] * tm.pl.loc[k].sum()
            fga = s.a2 + s.a3
            l5 = x.tail(5)
            q = {"id": pid, "n": out_name(x.Player.iloc[-1]), "t": last_team[pid], "gp": n,
                 "gs": int(pd.to_numeric(x.IsStarter, errors="coerce").fillna(0).sum()), "min": rnd(s["min"] / n),
                 **{c: rnd(s[c] / n) for c in ("pts", "reb", "oreb", "ast", "stl", "blk", "tov", "pir", "pm", "pf")},
                 "m3": rnd(s.m3 / n), "a3": rnd(s.a3 / n),
                 "p2": rnd(s.m2 / s.a2, 3) if s.a2 >= 10 else None, "p3": rnd(s.m3 / s.a3, 3) if s.a3 >= 10 else None,
                 "ft": rnd(s.mf / s.af, 3) if s.af >= 10 else None,
                 "ts": rnd(s.pts / (2 * (fga + .44 * s.af)), 3) if fga + s.af > 0 else None,
                 "usg": rnd((fga + .44 * s.af + s.tov) * dur.loc[k].sum() / den, 3) if den > 0 else None,
                 "l5": {c: rnd(l5[c].mean()) for c in ("min", "pts", "reb", "ast", "pir")},
                 **state.get(pid, {"s": "n", "pp": None, "why": "", "em": None}), **bio.get(pid, {})}
            out.append(q)
        # NBA: τραυματίες που δεν έχουν παίξει καθόλου φέτος
        have = {q["id"] for q in out}
        for pid, x in self.inj.items():
            if pid not in have and x.team in self.d["teams"]:
                out.append({"id": pid, "n": x.player, "t": x.team, "gp": 0, "gs": 0, "min": None, "em": 0, "l5": {},
                            "s": "r" if x.weight >= .75 else "y", "pp": rnd(1 - x.weight, 2),
                            "why": f"{STATUS_GR.get(str(x.status).lower(), x.status)} (λίστα ESPN), χωρίς αγώνα φέτος"})
        return out

    def add_cards(self, players):
        """Βαθμολογίες, ραντάρ και ρόλος (player_cards.py) πάνω στους παίκτες· self.cards: ονόματα αξόνων και ρόλων."""
        if not CARDS.exists():
            return
        from build_dashboard import out_name
        c = json.loads(CARDS.read_text(encoding="utf-8")).get(self.code)
        if not c or c["meta"]["season"] != self.lg.season:      # νέα σεζόν: περιμένουμε τα καινούργια
            return
        self.cards = c["meta"]
        for p in players:
            if x := c["players"].get(p["id"]):
                p["rt"] = {**x, "sim": [[out_name(s[0]), *s[1:]] for s in x["sim"]]}

    def next_games(self):
        up = {}
        for g in self.d["upcoming"]:
            for t, o, h in ((g["h"], g["a"], 1), (g["a"], g["h"], 0)):
                up.setdefault(t, {"d": g["d"], "tm": g["tm"], "o": o, "h": h,
                                  "p": rnd(g["p"] if h else 1 - g["p"], 3) if g["p"] is not None else None,
                                  "line": rnd(g["line"] if h else -g["line"]) if g["line"] is not None else None, "tot": g["tot"]})
        nx = self.lg.games[~self.lg.games.played & (self.lg.games.date >= self.today)].sort_values(["date", "time"])
        for x in nx.itertuples():
            d, tm = self.to_athens(x.date, x.time, self.code)
            for t, o, h in ((x.homecode, x.awaycode, 1), (x.awaycode, x.homecode, 0)):
                if t not in up or d < up[t]["d"]:
                    up[t] = {"d": d, "tm": tm, "o": o, "h": h, "p": None}
        return up

    def build(self, others):
        self.link_leagues(others)
        T, nx = self.team_info(), self.next_games()
        for c, t in T.items():
            t["next"] = nx.get(c)
        P = self.players() if self.box is not None else []
        if self.box is not None:
            twin = defaultdict(list)                       # ο ίδιος παίκτης στις άλλες λίγκες
            for (lg, pid), u in self.uid.items():
                twin[u].append([lg, pid])
            for p in P:
                a = [x for x in twin.get(self.uid.get((self.code, p["id"])), []) if x[0] != self.code]
                if a:
                    p["also"] = a
            self.add_cards(P)
            shot = shots_agg.build(self.code, self.lg.season)
            B = self.box[self.box["min"] > 0]
            logs = {pid: [[x.date, x.opp, x.home, int(x.ts_), int(x.os_), int(float(x.IsStarter or 0)) if pd.notna(x.IsStarter) else 0]
                          + [rnd(getattr(x, c)) for c in self.LOG] for x in g.itertuples()] for pid, g in B.groupby("Player_ID")}
            self.write(f"logs_{self.code}.json", {"cols": ["d", "o", "h", "ts", "os", "st", *self.LOG], "logs": logs})
        self.write(f"prof_{self.code}.json", {
            "code": self.code, "sport": "basket", "season": self.lg.season, "updated": self.d["updated"],
            "src": "injury" if self.inj else "history", "inj_at": self.inj_at, "green": self.mm["green"], "hit": self.mm["hit"],
            "base": self.mm["base"], "play": PLAY["basket"], "shots": bool(self.box is not None and shot), "cards": self.cards, "teams": T, "players": P})
        return self.search_rows(P)


class FootProfiles(Profiles):
    LOG = ["min", "g", "a", "sh", "sot", "yc", "rc", "sv", "gc"]
    REN = {"totalGoals": "g", "goalAssists": "a", "totalShots": "sh", "shotsOnTarget": "sot", "yellowCards": "yc", "redCards": "rc",
           "foulsCommitted": "fc", "foulsSuffered": "fs", "saves": "sv", "goalsConceded": "gc"}

    def __init__(self, code, lg, dash, to_athens, folder):
        super().__init__(code, dash, to_athens)
        self.lg = lg                                   # FootLeague: m (αγώνες football-data), season
        pre = folder / f"{ESPN_OF[code]}_{lg.season}"
        self.m, self.p, self.e = (pd.read_csv(f"{pre}_{k}.csv.gz", low_memory=False) for k in ("matches", "players", "events"))
        self.m["done"] = self.m.completed.astype(str) == "True"
        self.tmap = self._team_map()

    def _team_map(self):
        """ESPN id -> όνομα football-data: ίδια μέρα (±1) και ίδιο σκορ, με πλειοψηφία."""
        idx = defaultdict(list)
        for x in self.m[self.m.done].itertuples():
            for k in (-1, 0, 1):
                idx[((date.fromisoformat(x.date) + timedelta(days=k)).isoformat(), int(x.hg), int(x.ag))].append(x)
        votes = defaultdict(Counter)
        for g in self.lg.m.itertuples():
            c = idx.get((g.date, int(g.fthg), int(g.ftag)), [])
            if len(c) == 1:
                votes[c[0].home_id][g.home] += 1
                votes[c[0].away_id][g.away] += 1
        return {i: v.most_common(1)[0][0] for i, v in votes.items()}

    @staticmethod
    def _pos(codes):
        c = [x for x in codes if isinstance(x, str) and x != "SUB"]
        if not c:
            return None
        k = Counter(c).most_common(1)[0][0]
        if k == "G":
            return "Τερματοφύλακας"
        if k.startswith(("CD", "LB", "RB", "SW", "LWB", "RWB")):
            return "Αμυντικός"
        return "Επιθετικός" if k.split("-")[0] in ("F", "CF", "LF", "RF", "ST", "LW", "RW") else "Μέσος"

    def _minutes(self):
        p, su = self.p, self.e[self.e.type == "Substitution"]
        on, off = su.groupby(["event", "player_id"]).minute.first(), su.groupby(["event", "player2_id"]).minute.first()
        rc = self.e[self.e.type == "Red Card"].groupby(["event", "player_id"]).minute.first()
        out = []
        for ev, pid, st, si in zip(p.event, p.player_id.astype(float), p.starter, p.subbed_in):
            end = min(off.get((ev, pid), 90), rc.get((ev, pid), 90), 90)
            out.append(end if bool(st) else max(end - min(on.get((ev, pid), 75), 89), 1) if bool(si) else 0)
        p["min"] = out

    def players(self):
        self._minutes()
        p = self.p.rename(columns=self.REN)
        for c in self.REN.values():
            p[c] = pd.to_numeric(p.get(c, 0), errors="coerce").fillna(0)
        p = p.merge(self.m[["event", "date", "kickoff", "home_id", "away_id", "hg", "ag"]], on="event").sort_values(["kickoff", "event"])
        p = p[p.team_id.isin(self.tmap)]
        self.logs, out = {}, []
        last_team = p.drop_duplicates("player_id", keep="last").set_index("player_id").team_id.to_dict()
        for t, x in p.groupby("team_id"):
            games = x.event.drop_duplicates().tolist()
            pos = {e: i for i, e in enumerate(games)}
            for pid, a in x.groupby("player_id"):
                if last_team[pid] != t:
                    continue
                full = p[p.player_id == pid]                 # όλη η σεζόν (και με άλλη ομάδα της λίγκας)
                pl = full[full["min"] > 0]
                st = len(games) - 1 - max(pos[e] for e in a.event)
                red = a.rc.iloc[-1] > 0 and st == 0
                pp = .04 if red else play_prob("football", st)
                c = "r" if red else color(pp)
                why = "κόκκινη κάρτα στον τελευταίο αγώνα" if red else missed(st) if st else ""
                h = a["min"].to_numpy(float)
                em = h.mean()
                if len(h) >= 4:
                    l5, l3 = h[-5:].mean(), h[-3:].mean()
                    em = float(np.clip(em + np.array([1, em - 45, l5 - em, l3 - l5]) @ np.array(FOOT_MIN["co"]), 0, 90))
                if c == "n" and len(h) >= 4 and em - h.mean() >= FOOT_MIN["green"]:
                    c, why = "g", "ανεβασμένα λεπτά τελευταία"
                n, mt = len(pl), pl["min"].sum()
                s = pl[list(self.REN.values())].sum()
                q = {"id": str(int(pid)), "n": a.player.iloc[-1], "t": self.tmap[t], "gp": n, "gs": int(pl.starter.astype(bool).sum()),
                     "sq": len(full), "min": rnd(full["min"].mean()), "mt": int(mt), "pos": self._pos(full.position),
                     **{k: int(s[k]) for k in ("g", "a", "sh", "sot", "yc", "rc", "sv", "gc")},
                     **{k + "90": rnd(90 * s[k] / mt, 2) if mt >= 180 else None for k in ("g", "a", "sh", "sot", "fc", "fs", "sv", "gc")},
                     "ga90": rnd(90 * (s.g + s.a) / mt, 2) if mt >= 180 else None,
                     "l5": {"min": rnd(h[-5:].mean())}, "s": c, "pp": pp, "why": why, "em": 0 if c == "r" else rnd(em)}
                out.append(q)
                if n:
                    lg = []
                    for y in pl.itertuples():
                        hm = y.team_id == y.home_id
                        lg.append([y.date, self.tmap.get(y.away_id if hm else y.home_id, "?"), int(hm), int(y.hg if hm else y.ag),
                                   int(y.ag if hm else y.hg), int(bool(y.starter))] + [int(round(getattr(y, k))) for k in self.LOG])
                    self.logs[q["id"]] = lg
        return out

    def next_games(self):
        up = {}
        for g in self.d["upcoming"]:
            for t, o, h in ((g["h"], g["a"], 1), (g["a"], g["h"], 0)):
                if g["d"] and g["d"] >= self.today:
                    up.setdefault(t, {"d": g["d"], "tm": g["tm"], "o": o, "h": h, "p": g["pH"] if h else g["pA"], "pd": g["pD"]})
        nx = self.m[~self.m.done & (self.m.date >= self.today)].sort_values("kickoff")
        for x in nx.itertuples():
            k = pd.Timestamp(x.kickoff).tz_convert("Europe/Athens")
            H, A = self.tmap.get(x.home_id), self.tmap.get(x.away_id)
            for t, o, h in ((H, A, 1), (A, H, 0)):
                if t and o and (t not in up or k.strftime("%Y-%m-%d") < up[t]["d"]):
                    up[t] = {"d": k.strftime("%Y-%m-%d"), "tm": k.strftime("%H:%M"), "o": o, "h": h, "p": None}
        return up

    def build(self):
        T, nx = self.team_info(), self.next_games()
        for c, t in T.items():
            t["next"] = nx.get(c)
        P = self.players()
        self.write(f"logs_{self.code}.json", {"cols": ["d", "o", "h", "ts", "os", "st", *self.LOG], "logs": self.logs})
        self.write(f"prof_{self.code}.json", {
            "code": self.code, "sport": "football", "season": self.lg.season, "updated": self.d["updated"], "src": "history",
            "inj_at": None, "green": FOOT_MIN["green"], "hit": FOOT_MIN["hit"], "base": FOOT_MIN["base"], "play": PLAY["football"],
            "shots": False, "teams": T, "players": P})
        return self.search_rows(P)


def build_all(basket, foot, to_athens, espn_dir):
    """basket: [(code, BasketLeague, dash)], foot: [(div, FootLeague, dash)]. Μία λίγκα με πρόβλημα δεν σταματά τις άλλες."""
    rows, nxt = [], {}
    B = []
    for code, lg, d in basket:
        try:
            B.append(BasketProfiles(code, lg, d, to_athens))
        except Exception as ex:
            print(f"  προφίλ {code}: σφάλμα {ex!r}")
    for b in B:
        try:
            rows += b.build(B)
            nxt[b.code] = b.round()
        except Exception as ex:
            print(f"  προφίλ {b.code}: σφάλμα {ex!r}")
    for div, lg, d in foot:
        try:
            f = FootProfiles(div, lg, d, to_athens, espn_dir)
            rows += f.build()
            nxt[div] = f.round()
        except Exception as ex:
            print(f"  προφίλ {div}: σφάλμα {ex!r}")
    nxt = {k: v for k, v in nxt.items() if v}
    p = SITE_DATA / "search.json"
    p.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  search.json: {len(rows)} ομάδες και παίκτες, {p.stat().st_size / 1024:.0f} KB")
    return nxt
