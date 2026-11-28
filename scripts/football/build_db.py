"""
Ενιαία βάση ποδοσφαίρου (SQLite): data/football/football.sqlite  (φτιάχνεται από τα CSV· δεν μπαίνει στο git)

Πίνακες
  matches         football-data.co.uk: 1993–σήμερα, 1η–2η κατηγορία ENG/ESP/ITA/GER/FRA + Super League:
                  σκορ (τελικό, ημίχρονο), σουτ, κόρνερ, φάουλ, κάρτες, διαιτητής, αποδόσεις 1X2 / 2.5 / ασιατικό
                  (Bet365, Pinnacle, μέσος, μέγιστη, κλεισίματος) + elo_home, elo_away, espn_event
  fixtures        επόμενοι αγώνες με αποδόσεις
  elo             Elo κάθε ομάδας μετά από κάθε αγώνα (δικός μας υπολογισμός, δες παρακάτω)
  teams           ομάδα (όπως στο football-data) ↔ ESPN id/όνομα, χώρα, τελευταία κατηγορία, τρέχον Elo
  espn_matches    ESPN: αγώνες με γήπεδο, θεατές, διαιτητή, συστήματα
  espn_teamstats  ESPN: στατιστικά ομάδας ανά αγώνα (κατοχή, πάσες, σέντρες, τάκλιν…)
  espn_players    ESPN: παίκτης × αγώνας (βασικός/αλλαγή, θέση, γκολ, ασίστ, σουτ, κάρτες, αποκρούσεις…)
  espn_events     ESPN: γκολ (σκόρερ, ασίστ), κάρτες, αλλαγές, με το λεπτό
Όψεις
  v_match_full    matches + espn_matches + στατιστικά ESPN των δύο ομάδων
  v_player_season σύνολα παίκτη ανά σεζόν (αγώνες, βασικός, γκολ, ασίστ, σουτ, κάρτες)

Elo (τύπου World Football Elo / ClubElo): αρχικό 1500 (1350 όταν εμφανίζεται πρώτη φορά σε 2η κατηγορία),
K = 20, έδρα +65, πολλαπλασιαστής διαφοράς γκολ (1, 1.5, (11+Δ)/8), επιστροφή 20% προς τον μέσο της λίγκας στην αρχή
κάθε σεζόν. Οι ομάδες κρατούν το Elo τους όταν ανεβαίνουν/πέφτουν κατηγορία (ίδια χώρα).

    python scripts/football/build_db.py
"""
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FB = ROOT / "data" / "football"
DB = FB / "football.sqlite"
ESPN_OF = {"E0": "eng.1", "SP1": "esp.1", "I1": "ita.1", "D1": "ger.1", "F1": "fra.1", "G1": "gre.1"}


def elo(M):
    """Elo ανά χώρα (κοινό για 1η και 2η κατηγορία), χρονολογικά. Επιστρέφει (elo_home, elo_away πριν από τον αγώνα, ιστορικό)."""
    R, last_season, hist = {}, {}, []
    eh, ea = np.zeros(len(M)), np.zeros(len(M))
    for i, g in enumerate(M.itertuples(index=False)):
        key_h, key_a = (g.country, g.home), (g.country, g.away)
        for k in (key_h, key_a):
            if k not in R:
                R[k] = 1500.0 if g.tier == 1 else 1350.0
            if last_season.get(k) not in (None, g.season):              # νέα σεζόν: λίγη επιστροφή προς τον μέσο
                R[k] = 0.8 * R[k] + 0.2 * (1500.0 if g.tier == 1 else 1350.0)
            last_season[k] = g.season
        rh, ra = R[key_h], R[key_a]
        eh[i], ea[i] = rh, ra
        if pd.isna(g.fthg) or pd.isna(g.ftag):
            continue
        dr = rh + 65 - ra
        we = 1 / (10 ** (-dr / 400) + 1)
        w = 1.0 if g.fthg > g.ftag else 0.5 if g.fthg == g.ftag else 0.0
        gd = abs(g.fthg - g.ftag)
        mult = 1 if gd <= 1 else 1.5 if gd == 2 else (11 + gd) / 8
        d = 20 * mult * (w - we)
        R[key_h] = rh + d; R[key_a] = ra - d
        hist.append((g.date, g.country, g.home, round(R[key_h], 1))); hist.append((g.date, g.country, g.away, round(R[key_a], 1)))
    return eh, ea, pd.DataFrame(hist, columns=["date", "country", "team", "elo"])


def load_espn(kind):
    fs = sorted((FB / "espn").glob(f"*_{kind}.csv.gz"))
    return pd.concat([pd.read_csv(f, low_memory=False) for f in fs], ignore_index=True) if fs else pd.DataFrame()


def main():
    M = pd.read_csv(FB / "matches.csv.gz", low_memory=False).sort_values(["date", "div", "home"]).reset_index(drop=True)
    M["elo_home"], M["elo_away"], E = elo(M)
    M["elo_home"] = M["elo_home"].round(1); M["elo_away"] = M["elo_away"].round(1)

    em, ets, epl, eev = load_espn("matches"), load_espn("teamstats"), load_espn("players"), load_espn("events")
    # ---- αντιστοίχιση football-data ↔ ESPN: ίδια ημέρα (±1) και ίδιο σκορ, μετά «ψήφοι» ανά όνομα ομάδας
    M["espn_event"] = pd.NA
    team_map = {}
    if len(em):
        em = em[em["completed"].astype(str) == "True"].copy()
        em["d"] = pd.to_datetime(em["date"])
        votes = defaultdict(Counter)
        for div, lg in ESPN_OF.items():
            A, B = M[M["div"] == div], em[em["league"] == lg]
            if not len(B):
                continue
            idx = {}
            for r in B.itertuples(index=False):
                for dd in (-1, 0, 1):
                    idx.setdefault(((r.d + pd.Timedelta(days=dd)).date().isoformat(), int(r.hg), int(r.ag)), []).append(r)
            for i, g in A[A["date"] >= B["date"].min()].iterrows():
                if pd.isna(g.fthg):
                    continue
                c = idx.get((g.date, int(g.fthg), int(g.ftag)), [])
                if len(c) == 1:
                    votes[(div, g.home)][(c[0].home_id, c[0].home)] += 1; votes[(div, g.away)][(c[0].away_id, c[0].away)] += 1
        for (div, name), cnt in votes.items():
            (tid, tname), n = cnt.most_common(1)[0]
            if n >= 2:
                team_map[(div, name)] = (int(tid), tname)
        # με τον χάρτη ομάδων, ο αγώνας: ίδια ημέρα (±1) και ίδιες ομάδες
        key = {}
        for r in em.itertuples(index=False):
            for dd in (-1, 0, 1):
                key[((r.d + pd.Timedelta(days=dd)).date().isoformat(), int(r.home_id), int(r.away_id))] = r.event
        for i, g in M[M["div"].isin(ESPN_OF)].iterrows():
            h, a = team_map.get((g["div"], g["home"])), team_map.get((g["div"], g["away"]))
            if h and a:
                ev = key.get((g["date"], h[0], a[0]))
                if ev is not None:
                    M.at[i, "espn_event"] = int(ev)

    # ---- ομάδες
    last = M.sort_values("date").groupby(["country", "home"]).agg(league=("league", "last"), div=("div", "last"), last_season=("season", "max"), first_season=("season", "min")).reset_index()
    cur_elo = E.sort_values("date").groupby(["country", "team"])["elo"].last()
    T = pd.DataFrame([{"country": r.country, "team": r.home, "league": r.league, "div": r.div, "first_season": r.first_season, "last_season": r.last_season,
                       "elo": cur_elo.get((r.country, r.home)), "espn_id": team_map.get((r.div, r.home), (None, None))[0], "espn_name": team_map.get((r.div, r.home), (None, None))[1]}
                      for r in last.itertuples()])

    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    M.to_sql("matches", con, index=False)
    fx = FB / "fixtures.csv"
    if fx.exists():
        pd.read_csv(fx).to_sql("fixtures", con, index=False)
    E.to_sql("elo", con, index=False)
    T.to_sql("teams", con, index=False)
    for name, df in (("espn_matches", em.drop(columns=["d"], errors="ignore")), ("espn_teamstats", ets), ("espn_players", epl), ("espn_events", eev)):
        if len(df):
            df.to_sql(name, con, index=False)
    cur = con.cursor()
    for sql in [
        "CREATE INDEX ix_m_date ON matches(date)", "CREATE INDEX ix_m_div ON matches(div, season)", "CREATE INDEX ix_m_home ON matches(home)", "CREATE INDEX ix_m_away ON matches(away)",
        "CREATE INDEX ix_m_ev ON matches(espn_event)", "CREATE INDEX ix_elo ON elo(team, date)",
    ] + ([
        "CREATE INDEX ix_em ON espn_matches(event)", "CREATE INDEX ix_ets ON espn_teamstats(event)", "CREATE INDEX ix_epl ON espn_players(event)",
        "CREATE INDEX ix_epl_p ON espn_players(player_id)", "CREATE INDEX ix_eev ON espn_events(event)",
        """CREATE VIEW v_match_full AS SELECT m.*, e.venue, e.attendance AS espn_attendance, e.referee AS espn_referee, e.home_formation, e.away_formation,
             th.possessionPct AS h_possession, ta.possessionPct AS a_possession, th.totalPasses AS h_passes, ta.totalPasses AS a_passes,
             th.accuratePasses AS h_acc_passes, ta.accuratePasses AS a_acc_passes, th.totalCrosses AS h_crosses, ta.totalCrosses AS a_crosses,
             th.totalTackles AS h_tackles, ta.totalTackles AS a_tackles, th.interceptions AS h_interceptions, ta.interceptions AS a_interceptions,
             th.offsides AS h_offsides, ta.offsides AS a_offsides, th.saves AS h_saves, ta.saves AS a_saves
           FROM matches m LEFT JOIN espn_matches e ON e.event = m.espn_event
           LEFT JOIN espn_teamstats th ON th.event = m.espn_event AND th.home = 1
           LEFT JOIN espn_teamstats ta ON ta.event = m.espn_event AND ta.home = 0""",
        """CREATE VIEW v_player_season AS SELECT e.league, e.season, p.player_id, p.player, p.team_id,
             COUNT(*) AS squad, SUM(p.starter = 1) AS starts, SUM(COALESCE(p.appearances, 0)) AS apps, SUM(COALESCE(p.totalGoals, 0)) AS goals,
             SUM(COALESCE(p.goalAssists, 0)) AS assists, SUM(COALESCE(p.totalShots, 0)) AS shots, SUM(COALESCE(p.shotsOnTarget, 0)) AS shots_on_target,
             SUM(COALESCE(p.yellowCards, 0)) AS yellow, SUM(COALESCE(p.redCards, 0)) AS red, SUM(COALESCE(p.saves, 0)) AS saves
           FROM espn_players p JOIN espn_matches e ON e.event = p.event GROUP BY e.league, e.season, p.player_id""",
    ] if len(em) else []):
        cur.execute(sql)
    con.commit()
    # ---- σύνοψη (και για το σάιτ)
    linked = M[M["div"].isin(ESPN_OF)]
    summ = {"matches": int(len(M)), "seasons": [int(M.season.min()), int(M.season.max())], "divisions": int(M["div"].nunique()), "teams": int(len(T)),
            "elo_rows": int(len(E)), "espn_matches": int(len(em)), "espn_players_rows": int(len(epl)), "espn_events": int(len(eev)),
            "espn_linked": int(linked["espn_event"].notna().sum()), "espn_linkable": int((linked["date"] >= (em["date"].min() if len(em) else "9")).sum()),
            "teams_mapped": len(team_map), "db_mb": round(DB.stat().st_size / 1e6, 1)}
    (FB / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False))
    top = T[T["last_season"] == T["last_season"].max()].sort_values("elo", ascending=False).head(10)
    print("κορυφαίοι σε Elo:", ", ".join(f"{r.team} ({r.country}) {r.elo:.0f}" for r in top.itertuples()))


if __name__ == "__main__":
    main()
