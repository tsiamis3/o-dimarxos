"""
Αποδόσεις ΠΟΛΛΩΝ στοιχηματικών (για line shopping και για σύγκριση με την «έξυπνη» Pinnacle), από το The Odds API.

Χρειάζεται κλειδί ως GitHub secret ODDS_API_KEY (δωρεάν: 500 credits/μήνα· επί πληρωμή από ~30$/μήνα: 20.000).
Χωρίς κλειδί δεν κάνει τίποτα. Κόστος ανά αίτημα: (αριθμός αγορών) x (αριθμός περιοχών) credits.
Ο προϋπολογισμός ελέγχεται από το ODDS_API_BUDGET (credits ανά run, default 12): οι λίγκες με τη σειρά του SPORTS
μέχρι να εξαντληθεί.

Έξοδος: data/odds/oddsapi.csv.gz, μία γραμμή ανά (στιγμιότυπο, αγώνας, στοιχηματική, αγορά, επιλογή).

    ODDS_API_KEY=... python scripts/odds/oddsapi_lines.py
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "odds" / "oddsapi.csv.gz"
API = "https://api.the-odds-api.com/v4/sports/{key}/odds"
# κωδικός μας -> (κλειδί του API, αγορές). Με αυτή τη σειρά ξοδεύεται ο προϋπολογισμός.
SPORTS = [("NBA", "basketball_nba", "h2h,spreads,totals"), ("E", "basketball_euroleague", "h2h,totals"),
          ("E0", "soccer_epl", "h2h,totals"), ("G1", "soccer_greece_super_league", "h2h,totals"),
          ("SP1", "soccer_spain_la_liga", "h2h,totals"), ("I1", "soccer_italy_serie_a", "h2h,totals"),
          ("D1", "soccer_germany_bundesliga", "h2h,totals"), ("F1", "soccer_france_ligue_one", "h2h,totals")]
REGIONS = "eu"
COLS = ["fetched_at", "league", "eid", "start", "home", "away", "bookmaker", "market", "outcome", "point", "price"]


class OddsApiLines:
    def __init__(self, key, budget=12):
        self.key, self.budget = key, budget
        self.now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    def run(self):
        rows, spent = [], 0
        for code, sport, markets in SPORTS:
            cost = len(markets.split(",")) * len(REGIONS.split(","))
            if spent + cost > self.budget:
                break
            r = requests.get(API.format(key=sport), timeout=30, params={"apiKey": self.key, "regions": REGIONS, "markets": markets,
                                                                       "oddsFormat": "decimal", "dateFormat": "iso"})
            spent += cost
            if r.status_code != 200:
                print(f"  {code}: HTTP {r.status_code} {r.text[:200]}")
                continue
            print(f"  {code}: {len(r.json())} αγώνες · credits που απομένουν {r.headers.get('x-requests-remaining')}")
            for ev in r.json():
                for bk in ev.get("bookmakers", []):
                    for m in bk.get("markets", []):
                        for o in m.get("outcomes", []):
                            name = o.get("name")
                            side = "home" if name == ev["home_team"] else "away" if name == ev["away_team"] else name.lower()
                            rows.append({"fetched_at": self.now, "league": code, "eid": ev["id"], "start": ev["commence_time"],
                                         "home": ev["home_team"], "away": ev["away_team"], "bookmaker": bk["key"],
                                         "market": m["key"], "outcome": side, "point": o.get("point"), "price": o.get("price")})
        if not rows:
            return
        OUT.parent.mkdir(parents=True, exist_ok=True)
        new = pd.DataFrame(rows, columns=COLS)
        old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=COLS)
        pd.concat([old, new], ignore_index=True).to_csv(OUT, index=False)
        print(f"  oddsapi.csv.gz: +{len(new):,} γραμμές ({new.bookmaker.nunique()} στοιχηματικές), {spent} credits")


if __name__ == "__main__":
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        print("ODDS_API_KEY δεν υπάρχει -> παράλειψη")
        sys.exit(0)
    OddsApiLines(key, int(os.environ.get("ODDS_API_BUDGET", "12"))).run()
