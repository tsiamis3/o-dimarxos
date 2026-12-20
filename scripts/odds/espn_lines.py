"""
Αποδόσεις ανοίγματος και κλεισίματος + στιγμιότυπα της κίνησης τους, από το scoreboard του ESPN (DraftKings).

Ένα αίτημα ανά λίγκα ανά μέρα (NBA) ή ανά μήνα (ποδόσφαιρο) δίνει για κάθε αγώνα:
  νικητής (1-2 ή 1-Χ-2), χάντικαπ (γραμμή + αποδόσεις) και σύνολο (γραμμή + over/under),
  και για το καθένα την απόδοση ΑΝΟΙΓΜΑΤΟΣ (open) και την ΤΡΕΧΟΥΣΑ (close: παγώνει στην έναρξη του αγώνα).
Έτσι έχουμε την κίνηση της γραμμής και για τους αγώνες που έχουν ήδη παιχτεί (backfill), και για τους
επερχόμενους κρατάμε στιγμιότυπα σε κάθε run (π.χ. κάθε 3 ώρες) για να φαίνεται η πορεία μέσα στη μέρα.

Έξοδος: data/odds/espn_<λίγκα>.csv.gz, μία γραμμή ανά (αγώνας, στιγμιότυπο), μόνο όταν κάτι άλλαξε.

    python scripts/odds/espn_lines.py              # χθες έως +3 μέρες (κανονικό run)
    python scripts/odds/espn_lines.py --backfill   # όλη η τρέχουσα σεζόν (μία φορά)
"""
import argparse
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "odds"
API = "https://site.api.espn.com/apis/site/v2/sports/{sport}/{lg}/scoreboard"
# κωδικός μας -> (άθλημα ESPN, λίγκα ESPN, «ανά μέρα» ή «ανά μήνα», αρχή σεζόν)
LEAGUES = {
    "NBA": ("basketball", "nba", "day", (10, 1)),
    "E0": ("soccer", "eng.1", "month", (8, 1)), "SP1": ("soccer", "esp.1", "month", (8, 1)),
    "I1": ("soccer", "ita.1", "month", (8, 1)), "D1": ("soccer", "ger.1", "month", (8, 1)),
    "F1": ("soccer", "fra.1", "month", (8, 1)), "G1": ("soccer", "gre.1", "month", (8, 1)),
}
COLS = ["fetched_at", "league", "eid", "start", "state", "home", "away", "home_ab", "away_ab", "hs", "as_", "provider",
        "ml_h_o", "ml_d_o", "ml_a_o", "ml_h_c", "ml_d_c", "ml_a_c",
        "sp_o", "sp_h_o", "sp_a_o", "sp_c", "sp_h_c", "sp_a_c",
        "tot_o", "ov_o", "un_o", "tot_c", "ov_c", "un_c"]
VALUE_COLS = [c for c in COLS if c not in ("fetched_at",)]


def dec(v):
    """Αμερικάνικη απόδοση ('+150', '-110', 'EVEN', 150) -> δεκαδική."""
    if v is None or v == "":
        return None
    s = str(v).strip().upper().replace("−", "-")
    if s in ("EVEN", "EV", "PK"):
        return 2.0
    try:
        x = float(s)
    except ValueError:
        return None
    if -100 < x < 100:
        return None
    return round(1 + (x / 100 if x > 0 else 100 / -x), 4)


def line(v):
    """'o220.5' / '-6.5' / 'PK' -> float."""
    if v is None:
        return None
    s = str(v).strip().lower().lstrip("ou").replace("−", "-")
    if s in ("pk", "even"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return None


def g(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


class EspnLines:
    def __init__(self, pause=0.25):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "o-dimarxos data pipeline"
        self.pause = pause
        self.now = datetime.now(timezone.utc)

    def get(self, sport, lg, dates):
        for attempt in range(3):
            try:
                r = self.s.get(API.format(sport=sport, lg=lg), params={"dates": dates, "limit": 500}, timeout=30)
                if r.status_code == 200:
                    time.sleep(self.pause)
                    return r.json()
                print(f"    ! {r.status_code} {lg} {dates}")
            except requests.RequestException as e:
                print(f"    ! {type(e).__name__} {lg} {dates}")
            time.sleep(2 * (attempt + 1))
        return None

    # ------------------------------------------------------------------ ένας αγώνας
    def parse(self, code, ev):
        comp = (ev.get("competitions") or [{}])[0]
        teams = {c.get("homeAway"): c for c in comp.get("competitors", [])}
        h, a = teams.get("home", {}), teams.get("away", {})
        row = {c: None for c in COLS}
        row.update(fetched_at=self.now.strftime("%Y-%m-%dT%H:%MZ"), league=code, eid=str(ev.get("id")), start=ev.get("date"),
                   state=g(ev, "status", "type", "state"), home=g(h, "team", "displayName"), away=g(a, "team", "displayName"),
                   home_ab=g(h, "team", "abbreviation"), away_ab=g(a, "team", "abbreviation"))
        if row["state"] == "post":
            row["hs"], row["as_"] = h.get("score"), a.get("score")
        odds = [o for o in (comp.get("odds") or []) if isinstance(o, dict)]
        if not odds:
            return row
        o = odds[0]
        row["provider"] = g(o, "provider", "name")
        for side, k in (("home", "h"), ("draw", "d"), ("away", "a")):
            for t in ("open", "close"):
                row[f"ml_{k}_{t[0]}"] = dec(g(o, "moneyline", side, t, "odds"))
        for t in ("open", "close"):
            row[f"sp_{t[0]}"] = line(g(o, "pointSpread", "home", t, "line"))
            row[f"sp_h_{t[0]}"] = dec(g(o, "pointSpread", "home", t, "odds"))
            row[f"sp_a_{t[0]}"] = dec(g(o, "pointSpread", "away", t, "odds"))
            row[f"tot_{t[0]}"] = line(g(o, "total", "over", t, "line"))
            row[f"ov_{t[0]}"] = dec(g(o, "total", "over", t, "odds"))
            row[f"un_{t[0]}"] = dec(g(o, "total", "under", t, "odds"))
        # παλιότερη μορφή του ESPN (homeTeamOdds / overUnder): μόνο τρέχουσα γραμμή
        if row["ml_h_c"] is None:
            row["ml_h_c"] = dec(g(o, "homeTeamOdds", "moneyLine"))
            row["ml_a_c"] = dec(g(o, "awayTeamOdds", "moneyLine"))
            row["ml_d_c"] = dec(g(o, "drawOdds", "moneyLine"))
        if row["tot_c"] is None:
            row["tot_c"] = line(o.get("overUnder"))
        if row["sp_c"] is None and o.get("spread") is not None:
            row["sp_c"] = line(o.get("spread"))
        return row

    # ------------------------------------------------------------------ ημερομηνίες
    def dates(self, code, backfill):
        sport, lg, unit, (m0, d0) = LEAGUES[code]
        today = self.now.date()
        if backfill:
            start = date(today.year if today.month >= m0 else today.year - 1, m0, d0)
        else:
            start = today - timedelta(days=1)
        end = today + timedelta(days=3)
        if unit == "month":
            out, d = [], date(start.year, start.month, 1)
            while d <= end:
                out.append(d.strftime("%Y%m"))
                d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            return out
        return [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range((end - start).days + 1)]

    def run(self, leagues, backfill=False):
        OUT.mkdir(parents=True, exist_ok=True)
        for code in leagues:
            try:
                self.run_league(code, backfill)
            except Exception as e:
                print(f"  {code}: σφάλμα {e!r}")

    def run_league(self, code, backfill):
        sport, lg, _, _ = LEAGUES[code]
        rows, seen = [], set()
        for d in self.dates(code, backfill):
            j = self.get(sport, lg, d)
            for ev in (j or {}).get("events", []):
                if ev.get("id") in seen:
                    continue
                seen.add(ev.get("id"))
                rows.append(self.parse(code, ev))
        self.save(code, rows)

    def save(self, code, rows):
        path = OUT / f"espn_{code}.csv.gz"
        new = pd.DataFrame(rows, columns=COLS)
        old = pd.read_csv(path, dtype={"eid": str}) if path.exists() else pd.DataFrame(columns=COLS)
        if len(old):
            # γράφουμε μόνο ό,τι άλλαξε από το τελευταίο στιγμιότυπο του ίδιου αγώνα
            def key(r):
                out = []
                for c in VALUE_COLS:
                    v = r[c]
                    if v is None or (isinstance(v, float) and v != v):
                        out.append("")
                        continue
                    try:
                        out.append(f"{float(v):.4f}")
                    except (TypeError, ValueError):
                        out.append(str(v))
                return "|".join(out)
            last = {r["eid"]: key(r) for r in old.sort_values("fetched_at").drop_duplicates("eid", keep="last").to_dict("records")}
            changed = lambda r: last.get(r["eid"]) != key(r)
            new = new[[changed(r) for r in new.to_dict("records")]]
        out = pd.concat([old, new], ignore_index=True) if len(old) else new
        out.to_csv(path, index=False)
        n_odds = new["ml_h_c"].notna().sum() if len(new) else 0
        print(f"  {code}: +{len(new)} στιγμιότυπα ({n_odds} με αποδόσεις) · σύνολο {len(out):,} γραμμές, {out.eid.nunique():,} αγώνες")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true", help="όλη η τρέχουσα σεζόν")
    ap.add_argument("--league", nargs="*", default=list(LEAGUES))
    a = ap.parse_args()
    EspnLines().run(a.league, a.backfill)
