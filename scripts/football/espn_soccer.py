"""
Ποδόσφαιρο: λεπτομέρειες αγώνων από το ESPN (το ίδιο API που χρησιμοποιεί το project για το NBA).

Λίγκες: Premier League (eng.1), La Liga (esp.1), Serie A (ita.1), Bundesliga (ger.1), Ligue 1 (fra.1), Super League (gre.1).
Για κάθε σεζόν: το πρόγραμμα ανά μήνα (scoreboard?dates=YYYYMM) και για κάθε αγώνα η σύνοψη (summary?event=…):
  <lg>_<σεζόν>_matches.csv.gz    αγώνας: ημ/νία, ομάδες, σκορ, κατάσταση, γήπεδο, θεατές, διαιτητής, συστήματα
  <lg>_<σεζόν>_teamstats.csv.gz  ομάδα × αγώνας: κατοχή, σουτ, πάσες, σέντρες, τάκλιν, επεμβάσεις… (έως 28)
  <lg>_<σεζόν>_players.csv.gz    παίκτης × αγώνας: βασικός/αλλαγή, θέση, γκολ, ασίστ, σουτ, κάρτες, αποκρούσεις… (14)
  <lg>_<σεζόν>_events.csv.gz     γεγονότα με το λεπτό: γκολ (σκόρερ, ασίστ), κάρτες, αλλαγές
(Super League: συνθέσεις και γεγονότα, αλλά το ESPN δεν δίνει στατιστικά ομάδας/παικτών.)
Αγώνες που έχουν τελειώσει και υπάρχουν ήδη δεν ξανακατεβαίνουν.

    python scripts/football/espn_soccer.py                  # οι 5 τελευταίες σεζόν
    python scripts/football/espn_soccer.py --from 2010      # από το 2010-11
    python scripts/football/espn_soccer.py --current        # μόνο η τρέχουσα σεζόν (καθημερινή ενημέρωση)
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "football" / "espn"
API = "https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/{ep}"
LEAGUES = {"eng.1": "Premier League", "esp.1": "La Liga", "ita.1": "Serie A", "ger.1": "Bundesliga", "fra.1": "Ligue 1", "gre.1": "Super League"}
S = requests.Session()
S.headers["User-Agent"] = "o-dimarxos data pipeline"


def get(lg, ep, **params):
    for k in range(4):
        try:
            r = S.get(API.format(lg=lg, ep=ep), params=params, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (400, 404):
                return None
        except requests.RequestException:
            pass
        time.sleep(1.5 * (k + 1))
    return None


def current_season(t=None):
    t = t or date.today()
    return t.year if t.month >= 7 else t.year - 1


def schedule(lg, season):
    """Όλοι οι αγώνες της σεζόν (Ιούλιος–Ιούνιος), ανά μήνα."""
    ev = {}
    for y, m in [(season, m) for m in range(7, 13)] + [(season + 1, m) for m in range(1, 7)]:
        j = get(lg, "scoreboard", dates=f"{y}{m:02d}", limit=500)
        for e in (j or {}).get("events", []):
            ev[e["id"]] = e
        time.sleep(0.2)
    return list(ev.values())


def num(v):
    try:
        return float(str(v).replace("%", ""))
    except (TypeError, ValueError):
        return None


def parse(lg, season, e, d):
    c = e["competitions"][0]
    comp = {x["homeAway"]: x for x in c["competitors"]}
    gi = (d or {}).get("gameInfo", {})
    ros = {r.get("homeAway"): r for r in (d or {}).get("rosters", [])}
    st = c.get("status", {}).get("type", {})
    m = {"league": lg, "season": season, "event": e["id"], "date": e["date"][:10], "kickoff": e["date"], "status": st.get("name"), "completed": st.get("completed"),
         "home_id": comp["home"]["team"]["id"], "home": comp["home"]["team"]["displayName"], "home_abbr": comp["home"]["team"].get("abbreviation"),
         "away_id": comp["away"]["team"]["id"], "away": comp["away"]["team"]["displayName"], "away_abbr": comp["away"]["team"].get("abbreviation"),
         "hg": num(comp["home"].get("score")), "ag": num(comp["away"].get("score")),
         "venue": gi.get("venue", {}).get("fullName"), "city": gi.get("venue", {}).get("address", {}).get("city"), "attendance": gi.get("attendance"),
         "referee": next((o.get("fullName") for o in gi.get("officials", [])), None),
         "home_formation": ros.get("home", {}).get("formation"), "away_formation": ros.get("away", {}).get("formation")}
    ts, pl, evs = [], [], []
    for t in (d or {}).get("boxscore", {}).get("teams", []):
        row = {"event": e["id"], "team_id": t["team"]["id"], "team": t["team"]["displayName"], "home": t.get("homeAway") == "home"}
        for s in t.get("statistics", []):
            row[s["name"]] = num(s.get("displayValue"))
        ts.append(row)
    for side, r in ros.items():
        for p in r.get("roster", []):
            a = p.get("athlete", {})
            row = {"event": e["id"], "team_id": r.get("team", {}).get("id"), "home": side == "home", "player_id": a.get("id"), "player": a.get("displayName"),
                   "jersey": p.get("jersey"), "position": (p.get("position") or {}).get("abbreviation"), "starter": p.get("starter"),
                   "subbed_in": p.get("subbedIn"), "subbed_out": p.get("subbedOut"), "formation_place": p.get("formationPlace")}
            for s in p.get("stats", []):
                row[s["name"]] = s.get("value")
            pl.append(row)
    for k in (d or {}).get("keyEvents", []):
        typ = k.get("type", {}).get("text")
        if typ in ("Kickoff", "Halftime", "Start 2nd Half", "End Regular Time", "Full Time", None):
            continue
        parts = [x.get("athlete", {}) for x in k.get("participants", [])]
        evs.append({"event": e["id"], "type": typ, "clock": k.get("clock", {}).get("displayValue"), "minute": num(str(k.get("clock", {}).get("value", "")).split(".")[0]) and round(k["clock"]["value"] / 60, 1),
                    "team_id": (k.get("team") or {}).get("id"), "player_id": parts[0].get("id") if parts else None, "player": parts[0].get("displayName") if parts else None,
                    "player2_id": parts[1].get("id") if len(parts) > 1 else None, "player2": parts[1].get("displayName") if len(parts) > 1 else None,
                    "scoring": k.get("scoringPlay"), "text": k.get("text")})
    return m, ts, pl, evs


def season_job(lg, season):
    base = OUT / f"{lg}_{season}"
    old = {}
    for kind in ("matches", "teamstats", "players", "events"):
        f = Path(f"{base}_{kind}.csv.gz")
        old[kind] = pd.read_csv(f, dtype=str) if f.exists() else pd.DataFrame()
    done = set(old["matches"].loc[old["matches"].get("completed", pd.Series(dtype=str)).astype(str) == "True", "event"]) if len(old["matches"]) else set()
    ev = schedule(lg, season)
    todo = [e for e in ev if e["id"] not in done]
    M, T, P, E = [], [], [], []
    for e in todo:
        fin = e["competitions"][0].get("status", {}).get("type", {}).get("completed")
        d = get(lg, "summary", event=e["id"]) if fin else None
        m, ts, pl, evs = parse(lg, season, e, d)
        M.append(m); T += ts; P += pl; E += evs
        time.sleep(0.15)
    keep = lambda df, ids: df[df["event"].isin(ids)] if len(df) else df
    for kind, new in (("matches", M), ("teamstats", T), ("players", P), ("events", E)):
        out = pd.concat([keep(old[kind], done), pd.DataFrame(new).astype(str)], ignore_index=True) if new else keep(old[kind], done)
        if len(out):
            out.to_csv(f"{base}_{kind}.csv.gz", index=False, compression="gzip")
    nm = len(done) + len(M)
    print(f"  {LEAGUES[lg]:15s} {season}-{(season + 1) % 100:02d}: {nm} αγώνες ({len(todo)} νέοι/ενημερ.), {len(P)} γραμμές παικτών, {len(E)} γεγονότα", flush=True)
    return nm


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cur = current_season()
    first = cur if "--current" in sys.argv else int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else cur - 4
    jobs = [(lg, s) for s in range(cur, first - 1, -1) for lg in LEAGUES]
    with ThreadPoolExecutor(max_workers=4) as ex:
        total = sum(ex.map(lambda j: season_job(*j), jobs))
    print(f"-> data/football/espn: {total} αγώνες σε {len(jobs)} λίγκες-σεζόν")


if __name__ == "__main__":
    main()
