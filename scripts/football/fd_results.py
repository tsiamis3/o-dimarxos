"""
Ποδόσφαιρο: αποτελέσματα, στατιστικά αγώνα και αποδόσεις από το football-data.co.uk (ελεύθερα CSV, 1993-94 έως σήμερα).

Κατηγορίες: Αγγλία (E0 Premier League, E1 Championship), Ισπανία (SP1, SP2), Ιταλία (I1, I2), Γερμανία (D1, D2),
Γαλλία (F1, F2), Ελλάδα (G1 Super League). Κάθε σεζόν είναι ένα CSV· οι στήλες αλλάζουν με τα χρόνια (π.χ. αποδόσεις
κλεισίματος από το 2019-20), οπότε κρατάμε:
  data/football/raw/fd/<div>.csv.gz      όλες οι σεζόν μιας κατηγορίας, ΟΛΕΣ οι αρχικές στήλες (+ season)
  data/football/matches.csv.gz           ενιαίος πίνακας με τις βασικές στήλες (σκορ, στατιστικά, αποδόσεις)
  data/football/fixtures.csv             οι επόμενοι αγώνες με αποδόσεις (από το fixtures.csv του site)

Πρώτη φορά κατεβάζει όλες τις σεζόν· μετά μόνο την τρέχουσα (και ό,τι λείπει).

    python scripts/football/fd_results.py            # ό,τι λείπει + τρέχουσα σεζόν
    python scripts/football/fd_results.py --all      # όλα από την αρχή
"""
import csv
import io
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "football"
RAW = OUT / "raw" / "fd"
BASE = "https://football-data.co.uk/mmz4281/{s}/{div}.csv"
DIVS = {  # κωδικός -> (χώρα, λίγκα, κατηγορία)
    "E0": ("ENG", "Premier League", 1), "E1": ("ENG", "Championship", 2),
    "SP1": ("ESP", "La Liga", 1), "SP2": ("ESP", "La Liga 2", 2),
    "I1": ("ITA", "Serie A", 1), "I2": ("ITA", "Serie B", 2),
    "D1": ("GER", "Bundesliga", 1), "D2": ("GER", "2. Bundesliga", 2),
    "F1": ("FRA", "Ligue 1", 1), "F2": ("FRA", "Ligue 2", 2),
    "G1": ("GRE", "Super League", 1),
}
FIRST = 1993
# ενιαίες στήλες: όνομα -> υποψήφιες αρχικές (η πρώτη που υπάρχει)
COLS = {
    "date": ["Date"], "time": ["Time"], "home": ["HomeTeam", "HT"], "away": ["AwayTeam", "AT"],
    "fthg": ["FTHG", "HG"], "ftag": ["FTAG", "AG"], "ftr": ["FTR", "Res"], "hthg": ["HTHG"], "htag": ["HTAG"], "htr": ["HTR"],
    "referee": ["Referee"], "attendance": ["Attendance"],
    "hs": ["HS"], "as": ["AS"], "hst": ["HST"], "ast": ["AST"], "hf": ["HF"], "af": ["AF"], "hc": ["HC"], "ac": ["AC"],
    "hy": ["HY"], "ay": ["AY"], "hr": ["HR"], "ar": ["AR"],
    # 1X2: Bet365, Pinnacle, μέσος όρος, μέγιστη (πριν το ματς) και κλεισίματος όπου υπάρχει
    "b365h": ["B365H"], "b365d": ["B365D"], "b365a": ["B365A"],
    "psh": ["PSH", "PH"], "psd": ["PSD", "PD"], "psa": ["PSA", "PA"],
    "avgh": ["AvgH", "BbAvH"], "avgd": ["AvgD", "BbAvD"], "avga": ["AvgA", "BbAvA"],
    "maxh": ["MaxH", "BbMxH"], "maxd": ["MaxD", "BbMxD"], "maxa": ["MaxA", "BbMxA"],
    "psch": ["PSCH"], "pscd": ["PSCD"], "psca": ["PSCA"], "avgch": ["AvgCH"], "avgcd": ["AvgCD"], "avgca": ["AvgCA"],
    "maxch": ["MaxCH"], "maxcd": ["MaxCD"], "maxca": ["MaxCA"],
    # σύνολο γκολ 2.5 και ασιατικό χάντικαπ
    "avg_o25": ["Avg>2.5", "BbAv>2.5"], "avg_u25": ["Avg<2.5", "BbAv<2.5"], "ps_o25": ["P>2.5"], "ps_u25": ["P<2.5"],
    "avgc_o25": ["AvgC>2.5"], "avgc_u25": ["AvgC<2.5"],
    "max_o25": ["Max>2.5", "BbMx>2.5"], "max_u25": ["Max<2.5", "BbMx<2.5"], "maxc_o25": ["MaxC>2.5"], "maxc_u25": ["MaxC<2.5"],
    "ah_line": ["AHh", "BbAHh"], "avg_ahh": ["AvgAHH", "BbAvAHH"], "avg_aha": ["AvgAHA", "BbAvAHA"], "ah_cline": ["AHCh"],
    "avgc_ahh": ["AvgCAHH"], "avgc_aha": ["AvgCAHA"],
}


def season_code(y):
    return f"{y % 100:02d}{(y + 1) % 100:02d}"


def current_season(today=None):
    t = today or date.today()
    return t.year if t.month >= 7 else t.year - 1


def read_csv_text(raw: bytes) -> pd.DataFrame:
    """Τα παλιά αρχεία έχουν latin-1, BOM, κενές στήλες/γραμμές και γραμμές με παραπάνω κόμματα."""
    for enc in ("utf-8-sig", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(txt)))
    if not rows:
        return pd.DataFrame()
    head, seen = [], {}
    for h in (h.strip() for h in rows[0]):                  # διπλά ονόματα στηλών σε κάποιες παλιές σεζόν
        if h and h in seen:
            seen[h] += 1
            h = f"{h}.{seen[h]}"
        elif h:
            seen[h] = 0
        head.append(h)
    keep = [i for i, h in enumerate(head) if h]
    data = [[r[i].strip() if i < len(r) else "" for i in keep] for r in rows[1:] if any(c.strip() for c in r)]
    return pd.DataFrame(data, columns=[head[i] for i in keep])


def parse_date(s: str):
    s = str(s).strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return pd.to_datetime(s, format=fmt).date().isoformat()
        except ValueError:
            continue
    return None


def main():
    full = "--all" in sys.argv
    RAW.mkdir(parents=True, exist_ok=True)
    cur = current_season()
    http = requests.Session()
    http.headers["User-Agent"] = "o-dimarxos data pipeline"
    norm = []
    for div, (country, name, tier) in DIVS.items():
        path = RAW / f"{div}.csv.gz"
        old = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() and not full else pd.DataFrame()
        have = set(old["season"].astype(int)) if len(old) else set()
        parts = [old] if len(old) else []
        if len(old):
            parts = [old[old["season"].astype(int) != cur]]          # η τρέχουσα σεζόν πάντα ξανά
        got = []
        for y in range(FIRST, cur + 1):
            if y in have and y != cur:
                continue
            r = http.get(BASE.format(s=season_code(y), div=div), timeout=30)
            time.sleep(0.4)
            if r.status_code != 200 or len(r.content) < 200:
                continue
            df = read_csv_text(r.content)
            if not len(df) or "HomeTeam" not in df.columns and "HT" not in df.columns:
                continue
            df.insert(0, "season", str(y))
            parts.append(df)
            got.append(y)
        allf = pd.concat(parts, ignore_index=True, sort=False).fillna("") if parts else pd.DataFrame()
        if not len(allf):
            print(f"== {div}: τίποτα")
            continue
        allf.to_csv(path, index=False, compression="gzip")
        # ενιαίος πίνακας
        n = pd.DataFrame({"div": div, "country": country, "league": name, "tier": tier, "season": allf["season"].astype(int)})
        for k, cands in COLS.items():
            col = next((c for c in cands if c in allf.columns), None)
            n[k] = allf[col] if col else ""
            # η πρώτη στήλη μπορεί να είναι άδεια σε κάποιες σεζόν: συμπλήρωσε από τις υπόλοιπες
            for c in cands[1:]:
                if c in allf.columns and c != col:
                    n[k] = n[k].where(n[k].astype(str).str.len() > 0, allf[c])
        n["date"] = n["date"].map(parse_date)
        n = n[n["date"].notna() & (n["home"].astype(str).str.len() > 0)]
        norm.append(n)
        print(f"== {div} {name}: {len(allf)} αγώνες σε {allf['season'].nunique()} σεζόν"
              f" ({int(allf['season'].astype(int).min())}–{int(allf['season'].astype(int).max())}), νέες: {got or '–'}")
    M = pd.concat(norm, ignore_index=True)
    num = [c for c in COLS if c not in ("date", "time", "home", "away", "ftr", "htr", "referee")]
    for c in num:
        M[c] = pd.to_numeric(M[c], errors="coerce")
    M = M.sort_values(["date", "div", "home"]).reset_index(drop=True)
    M.to_csv(OUT / "matches.csv.gz", index=False, compression="gzip")
    r = http.get("https://football-data.co.uk/fixtures.csv", timeout=30)
    if r.status_code == 200:
        fx = read_csv_text(r.content)
        if "Div" in fx.columns:
            fx = fx[fx["Div"].isin(DIVS)]
            fx.to_csv(OUT / "fixtures.csv", index=False)
            print(f"== επόμενοι αγώνες: {len(fx)}")
    print(f"-> data/football/matches.csv.gz: {len(M)} αγώνες, {M['div'].nunique()} κατηγορίες, {M['season'].min()}–{M['season'].max()}")


if __name__ == "__main__":
    main()
