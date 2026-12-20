"""
Ποδόσφαιρο: tips από tipsters (το «σμήνος» για το μελλοντικό μοντέλο swarm / ant colony).

Πηγές: OLBG (olbg.com, ψήφοι κοινότητας) και Betarades.gr (tips με stake και αποτέλεσμα). Για κάθε αγώνα η OLBG δείχνει την επιλογή με τα περισσότερα tips της
κοινότητας: π.χ. «Liverpool, Full Time Result, 1.90, 24/38 Win Tips (63%), 1 expert». Αυτά είναι ακριβώς οι ψήφοι
πολλών «χαζών» πρακτόρων που θέλουμε να συνδυάσουμε αργότερα.

Κάθε run κρατά ένα στιγμιότυπο (snapshot), ώστε να βλέπουμε και πώς αλλάζει η συναίνεση μέχρι τη σέντρα:
  data/football/tips/olbg.csv      όλα τα στιγμιότυπα (γραμμή μόνο όταν κάτι άλλαξε για τον αγώνα/επιλογή)
  site/tips.json                   η τελευταία εικόνα ανά αγώνα, για τη σελίδα #/tips

Νέα πηγή: μια κλάση με τις μεθόδους fetch() και parse(html) που επιστρέφει γραμμές με τις στήλες COLS,
και μια εγγραφή στο SOURCES.

    python scripts/football/tipsters.py              # κατέβασμα + αποθήκευση + site/tips.json
    python scripts/football/tipsters.py --html f.html  # parse από αποθηκευμένο HTML (για έλεγχο του parser)
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "football" / "tips"
SITE_JSON = ROOT / "site" / "tips.json"

COLS = ["fetched_at", "source", "event_id", "league", "event", "home", "away", "kickoff", "market", "selection",
        "odds", "win_tips", "total_tips", "pct", "experts", "comments", "url",
        # πηγές με έναν tipster (π.χ. Betarades): όνομα, μονάδες πονταρίσματος, κέρδος/ζημιά όταν κριθεί, bookmaker
        "tipster", "stake", "profit", "bookmaker"]
# αν αλλάξει κάποιο από αυτά, γράφουμε νέο στιγμιότυπο (profit: όταν κρίνεται το tip)
CHANGE_KEYS = ["selection", "odds", "win_tips", "total_tips", "experts", "kickoff", "profit"]
KEY = ["source", "event_id", "market"]
SITE_DAYS = 7                       # πόσες μέρες πίσω δείχνει η σελίδα
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def to_decimal(s):
    """Απόδοση σε δεκαδική μορφή: '1.90' -> 1.9, '9/10' -> 1.9, 'evs' -> 2.0."""
    s = (s or "").strip().lower()
    if s in ("evs", "evens"):
        return 2.0
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", s)
    if m:
        return round(1 + int(m.group(1)) / int(m.group(2)), 3)
    try:
        return float(s)
    except ValueError:
        return None


class OLBG:
    """Scraper της OLBG: λίστα με τα κορυφαία tips ανά αγώνα (όλα τα πρωταθλήματα)."""

    name = "olbg"
    base = "https://www.olbg.com"
    # η γενική λίστα ποδοσφαίρου + σελίδες ανά πρωτάθλημα (αν κάποια δεν υπάρχει, απλώς παραλείπεται)
    pages = [
        "/betting-tips/Football/1",
        "/betting-tips/Football/UK/England_Premier_League/1",
        "/betting-tips/Basketball/NBA/4",
        "/betting-tips/Basketball/4",
    ]
    tz = ZoneInfo("Europe/London")  # οι ώρες της OLBG είναι ώρα Ηνωμένου Βασιλείου

    def __init__(self, pause=2.0):
        self.pause = pause
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9",
                                     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
        # δεκαδικές αποδόσεις, όπου το site το σέβεται (αλλιώς τις μετατρέπει το to_decimal)
        self.session.cookies.set("odds_format", "decimal", domain="www.olbg.com")

    def fetch(self):
        """Επιστρέφει λίστα (url, html) για όσες σελίδες απάντησαν."""
        out = []
        for i, p in enumerate(self.pages):
            url = self.base + p
            try:
                r = self.session.get(url, timeout=30)
            except requests.RequestException as e:
                print(f"  {url}: {e}")
                continue
            print(f"  {url}: HTTP {r.status_code}, {len(r.text):,} χαρακτήρες")
            if r.ok:
                out.append((url, r.text))
            if i < len(self.pages) - 1:
                time.sleep(self.pause)
        return out

    # ------------------------------------------------------------------ parsing
    def kickoff(self, text, now):
        """'Today 15:00', 'Tomorrow 14:00', 'Sun 21 Dec 16:30', '21/12 16:30' -> ISO σε ώρα UTC (ή None)."""
        t = " ".join(text.split())
        hm = re.search(r"(\d{1,2}):(\d{2})", t)
        if not hm:
            return None
        local = now.astimezone(self.tz)
        day = None
        if re.search(r"\btoday\b", t, re.I):
            day = local.date()
        elif re.search(r"\btomorrow\b", t, re.I):
            day = local.date() + timedelta(days=1)
        else:
            m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})", t) or re.search(r"(\d{1,2})/(\d{1,2})", t)
            if m:
                d = int(m.group(1))
                mo = MONTHS.get(m.group(2).lower()[:3]) if m.group(2).isalpha() else int(m.group(2))
                if mo:
                    y = local.year + (1 if mo < local.month - 6 else 0)   # Δεκέμβρη -> Ιανουάριος του επόμενου έτους
                    try:
                        day = datetime(y, mo, d).date()
                    except ValueError:
                        day = None
        if day is None:
            return None
        k = datetime(day.year, day.month, day.day, int(hm.group(1)), int(hm.group(2)), tzinfo=self.tz)
        return k.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    def parse(self, html, now=None, url=""):
        """Μια γραμμή ανά tip της λίστας. Δεν βασίζεται σε ονόματα κλάσεων (αλλάζουν), μόνο στη δομή:
        link με event_id + h5 «Home v Away», h4 με την επιλογή, <time>, και κείμενα τύπου «24/38 Win Tips», «63%»."""
        now = now or datetime.now(timezone.utc)
        soup = BeautifulSoup(html, "html.parser")
        rows, seen = [], set()
        for a in soup.select('a[href*="event_id="]'):
            h5 = a.find("h5")
            if not h5:
                continue
            li = a.find_parent("li") or a.find_parent(["article", "div"])
            if li is None or id(li) in seen:
                continue
            seen.add(id(li))
            ev = " ".join(h5.get_text(" ").split())
            m = re.search(r"event_id=(\d+)", a["href"])
            href = a["href"] if a["href"].startswith("http") else self.base + a["href"]
            text = " ".join(li.get_text(" ").split())
            wt = re.search(r"(\d+)\s*/\s*(\d+)\s*Win Tips", text, re.I)
            h4 = li.find("h4")
            if not (m and wt and h4):
                continue
            ps = [" ".join(p.get_text(" ").split()) for p in li.find_all("p")]
            ps = [p for p in ps if p and not re.search(r"\bexperts?\b", p, re.I)]
            # η απόδοση: στοιχείο που περιέχει ΜΟΝΟ έναν αριθμό (1.90) ή κλάσμα (9/10)
            odds = None
            for el in li.find_all(string=True):
                s = el.strip()
                if re.fullmatch(r"\d+\.\d+|\d+/\d+|evs|evens", s, re.I) and s != f"{wt.group(1)}/{wt.group(2)}":
                    odds = to_decimal(s)
                    break
            tm = li.find("time")
            pct = re.search(r"(\d{1,3})\s*%", text)
            exp = re.search(r"(\d+)\s*experts?", text, re.I)
            com = re.search(r"(\d+)\s*comments?", text, re.I)
            # league = αποκωδικοποίηση από το URL αν λείπει (…/England_Premier_League/Home_v_Away/…)
            lg_url = re.search(r"/betting-tips/[A-Za-z_]+/[^/]+/([^/]+)/", href)
            league = ps[0] if ps else (lg_url.group(1).replace("_", " ") if lg_url else "")
            if " @ " in ev:                       # ΗΠΑ: «Φιλοξενούμενος @ Γηπεδούχος»
                away, _, home = ev.partition(" @ ")
            else:
                home, _, away = ev.partition(" v ") if " v " in ev else ev.partition(" vs ")
            rows.append({
                "fetched_at": now.strftime("%Y-%m-%dT%H:%MZ"), "source": self.name, "event_id": m.group(1),
                "league": league, "event": ev, "home": home.strip(), "away": away.strip(),
                "kickoff": self.kickoff(tm.get_text(" ") if tm else text, now),
                "market": ps[1] if len(ps) > 1 else "", "selection": " ".join(h4.get_text(" ").split()),
                "odds": odds, "win_tips": int(wt.group(1)), "total_tips": int(wt.group(2)),
                "pct": int(pct.group(1)) if pct else round(100 * int(wt.group(1)) / max(1, int(wt.group(2)))),
                "experts": int(exp.group(1)) if exp else 0, "comments": int(com.group(1)) if com else 0,
                "url": href,
            })
        return rows


class Betarades:
    """Scraper του Betarades.gr: προγνωστικά της συντακτικής ομάδας, με stake και αποτέλεσμα (κέρδος σε μονάδες).

    Κάθε tip είναι ένα <article>: link κατηγορίας (π.χ. «NBA»), <time> «19/12 03:00» (ώρα Ελλάδας),
    «ΜΙΛΓΟΥΟΚΙ ΜΠΑΚΣ - ΦΟΙΝΙΞ ΣΑΝΣ», η επιλογή («Μπρουκς over 18.5 πόντοι»), απόδοση + bookmaker (alt εικόνας),
    και τα πεδία ΣΚΟΡ / STAKE / ΑΠΟΤ («+39», «-50» ή κενό αν δεν έχει κριθεί).
    Το ιστορικό (archive) δίνει και τα κριμένα tips: το «σήμα» που θα χρειαστεί το μοντέλο σμήνους."""

    name = "betarades"
    base = "https://www.betarades.gr"
    pages = ["/prognostika-nba/", "/prognostika-basket/", "/prognostika-podosfairo/", "/prognostika-value-bets/"]
    archive = ["/archive-prognostika/nba/", "/archive-prognostika/basket/", "/archive-prognostika/podosfairo/",
               "/archive-prognostika/value-bets/"]
    tz = ZoneInfo("Europe/Athens")
    SEP = re.compile(r"\s+(?:-|–|—|Vs\.?|vs\.?)\s+")

    def __init__(self, pause=2.0):
        self.pause = pause
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Language": "el-GR,el;q=0.9,en;q=0.8"})

    def urls(self):
        """Τρέχουσες σελίδες + το ιστορικό (μία σελίδα ανά κατηγορία, με τα πρόσφατα κριμένα tips)."""
        return [self.base + p for p in self.pages + self.archive]

    def fetch(self):
        out = []
        for url in self.urls():
            try:
                r = self.session.get(url, timeout=30)
            except requests.RequestException as e:
                print(f"  {url}: {e}")
                continue
            print(f"  {url}: HTTP {r.status_code}, {len(r.text):,} χαρακτήρες")
            if r.ok:
                out.append((url, r.text))
            time.sleep(self.pause)
        return out

    def kickoff(self, text, now):
        m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\s+(\d{1,2}):(\d{2})", text or "")
        if not m:
            return None
        d, mo, y, hh, mm = m.groups()
        local = now.astimezone(self.tz)
        if y:
            y = int(y) + (2000 if len(y) == 2 else 0)
        else:   # χωρίς έτος: το πιο κοντινό στο σήμερα (Δεκέμβρης/Ιανουάριος)
            y = local.year + (1 if int(mo) < local.month - 6 else -1 if int(mo) > local.month + 6 else 0)
        try:
            k = datetime(int(y), int(mo), int(d), int(hh), int(mm), tzinfo=self.tz)
        except ValueError:
            return None
        return k.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    @staticmethod
    def _field(art, label):
        """Τιμή δίπλα σε ετικέτα (ΣΚΟΡ / STAKE / ΑΠΟΤ): το κείμενο του γονέα χωρίς την ετικέτα."""
        lab = art.find(string=re.compile(rf"^\s*{label}\s*$"))
        if not lab:
            return None
        box = lab.parent.parent if lab.parent is not None else None
        t = " ".join(box.get_text(" ").split()) if box is not None else ""
        t = t.replace(label, "", 1).strip()
        return t or None

    def parse(self, html, now=None, url=""):
        now = now or datetime.now(timezone.utc)
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for art in soup.find_all("article"):
            tm = art.find("time")
            if not tm or not art.find(string=re.compile(r"^\s*STAKE\s*$")):
                continue
            cat = art.find("a", href=re.compile(r"/prognostika-"))
            # όνομα κατηγορίας: alt της εικόνας («Προγνωστικά Α' Ισπανίας»), αλλιώς το κείμενο του link
            img = cat.find("img") if cat else None
            league = (img.get("alt") if img is not None and img.get("alt") else (cat.get_text(" ") if cat else ""))
            league = re.sub(r"^Προγνωστικά\s+", "", " ".join(league.split()))
            # τα πρώτα «φύλλα» κειμένου μετά το <time>: αγώνας, επιλογή, απόδοση
            texts = []
            for s_ in tm.find_all_next(string=True):
                if art not in s_.parents:
                    break
                t = " ".join(s_.split())
                if t:
                    texts.append(t)
                if len(texts) >= 10:
                    break
            # χωρίζουμε την αντίστροφη μέτρηση («ΕΝΑΡΞΗ ΣΕ:», «02:15:33») και άλλες ετικέτες
            texts = [t for t in texts if t != tm.get_text(strip=True) and not t.endswith(":")
                     and not re.fullmatch(r"[\d:\s'΄hmsΩΛΔ.]+", t) and t.upper() not in ("ΩΡΕΣ", "ΛΕΠΤΑ", "ΔΕΥΤ", "LIVE")]
            if len(texts) < 2:
                continue
            ev = texts[0]
            # η επιλογή: μία γραμμή ή λίστα (<li>) για συνδυαστικά
            lis = [" ".join(li.get_text(" ").split()) for li in art.find_all("li")]
            sel = " & ".join(lis) if lis else texts[1]
            # απόδοση: ο πρώτος δεκαδικός αριθμός του tip έξω από τα <strong> (ΣΚΟΡ / STAKE / ΑΠΟΤ)
            odds = next((to_decimal(x.strip().replace(",", ".")) for x in art.find_all(string=re.compile(r"^\s*\d+[.,]\d+\s*$"))
                         if x.find_parent("strong") is None and x.find_parent("time") is None), None)
            bk = None
            for img in art.find_all("img"):
                alt = (img.get("alt") or "").strip()
                if alt and not alt.startswith("Προγνωστικά") and img.find_parent("a", href=re.compile(r"/prognostika-")) is None:
                    bk = alt
                    break
            stake = self._field(art, "STAKE")
            res = self._field(art, "ΑΠΟΤ")
            score = self._field(art, "ΣΚΟΡ")
            parts = self.SEP.split(ev, maxsplit=1)
            home, away = (parts + [""])[:2]
            ko = self.kickoff(tm.get_text(" "), now)
            eid = re.sub(r"\W+", "_", f"{(ko or '')[:10]}_{ev}_{sel}".lower())[:120]
            rows.append({
                "fetched_at": now.strftime("%Y-%m-%dT%H:%MZ"), "source": self.name, "event_id": eid,
                "league": league, "event": ev, "home": home.strip(), "away": away.strip(), "kickoff": ko,
                "market": sel, "selection": sel, "odds": odds, "win_tips": None, "total_tips": None, "pct": None,
                "experts": None, "comments": None, "url": url,
                "tipster": "Betarades", "stake": float(stake) if stake and re.fullmatch(r"[\d.]+", stake) else None,
                "profit": float(res.replace("+", "")) if res and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", res) else None,
                "bookmaker": bk,
            })
        # το ίδιο tip μπορεί να εμφανίζεται σε δύο σελίδες (NBA και Μπάσκετ)
        seen, out = set(), []
        for r in rows:
            if r["event_id"] not in seen:
                seen.add(r["event_id"]); out.append(r)
        return out


SOURCES = {"olbg": OLBG, "betarades": Betarades}


class TipsStore:
    """Το αρχείο στιγμιοτύπων ανά πηγή και η εξαγωγή για τη σελίδα."""

    def __init__(self, folder=OUT):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def path(self, source):
        return self.folder / f"{source}.csv"

    def load(self, source):
        p = self.path(source)
        return pd.read_csv(p, dtype={"event_id": str}) if p.exists() else pd.DataFrame(columns=COLS)

    def append(self, source, rows):
        """Γράφει μόνο όσες γραμμές διαφέρουν από το τελευταίο στιγμιότυπο του ίδιου αγώνα/αγοράς."""
        old = self.load(source)
        new = pd.DataFrame(rows, columns=COLS).drop_duplicates(KEY, keep="first")
        if not old.empty:
            last = old.sort_values("fetched_at").drop_duplicates(KEY, keep="last")
            mg = new.merge(last[KEY + CHANGE_KEYS], on=KEY, how="left", suffixes=("", "_old"), indicator=True)
            same = (mg["_merge"] == "both")
            for c in CHANGE_KEYS:
                a, b = mg[c], mg[c + "_old"]
                same &= (a == b) | (a.isna() & b.isna())
            new = new[~same.values]
        if new.empty:
            print(f"  {source}: καμία αλλαγή από το προηγούμενο στιγμιότυπο")
            return old
        allr = pd.concat([old, new], ignore_index=True)[COLS]
        allr.to_csv(self.path(source), index=False)
        print(f"  {source}: +{len(new)} γραμμές (σύνολο {len(allr):,})")
        return allr

    def export_site(self, now=None):
        """site/tips.json: τελευταία εικόνα ανά αγώνα (τελευταίες SITE_DAYS μέρες) + ιστορικό της συναίνεσης."""
        now = now or datetime.now(timezone.utc)
        frames = [self.load(s) for s in SOURCES if self.path(s).exists()]
        if not frames:   # κενό αρχείο, ώστε η σελίδα να λέει «δεν υπάρχουν ακόμα tips»
            SITE_JSON.write_text(json.dumps({"updated": None, "runs": 0, "sources": sorted(SOURCES), "leagues": {}, "items": []}), encoding="utf-8")
            return
        df = pd.concat(frames, ignore_index=True).sort_values("fetched_at")
        since = (now - timedelta(days=SITE_DAYS)).strftime("%Y-%m-%dT%H:%MZ")
        df = df[(df["kickoff"].fillna(df["fetched_at"]) >= since)]
        items = []
        for _, g in df.groupby(KEY, sort=False):
            last = g.iloc[-1]
            items.append({
                **{k: (None if pd.isna(last[k]) else (last[k].item() if hasattr(last[k], "item") else last[k]))
                   for k in COLS if k != "fetched_at"},
                "first_seen": g["fetched_at"].iloc[0], "last_seen": last["fetched_at"],
                "hist": [[r.fetched_at, None if pd.isna(r.win_tips) else int(r.win_tips), None if pd.isna(r.total_tips) else int(r.total_tips),
                          None if pd.isna(r.odds) else float(r.odds), r.selection]
                         for r in g.itertuples()],
            })
        items.sort(key=lambda x: (x["kickoff"] or "", x["league"], x["event"]))
        allfetch = pd.concat(frames)["fetched_at"]
        out = {"updated": allfetch.max(), "runs": int(allfetch.nunique()), "sources": sorted(SOURCES),
               "leagues": pd.Series([x["league"] for x in items]).value_counts().to_dict(), "items": items}
        SITE_JSON.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  site/tips.json: {len(items)} αγώνες, {len(out['leagues'])} πρωταθλήματα")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", help="parse αποθηκευμένου HTML αντί για κατέβασμα (μόνο εκτύπωση)")
    ap.add_argument("--source", choices=list(SOURCES), help="μόνο αυτή η πηγή (και για το --html)")
    a = ap.parse_args()
    if a.html:
        rows = SOURCES[a.source or "olbg"]().parse(Path(a.html).read_text(encoding="utf-8"))
        print(pd.DataFrame(rows, columns=COLS).to_string())
        return
    store, total = TipsStore(), 0
    for name, cls in SOURCES.items():
        if a.source and name != a.source:
            continue
        src = cls()
        print(f"{name}:")
        rows, src_pages = [], src.fetch()
        for url, html in src_pages:
            r = src.parse(html, url=url)
            print(f"  {url}: {len(r)} tips")
            rows += r
        if not rows and src_pages:
            print("  (0 tips: πιθανή αλλαγή στη δομή της σελίδας· αρχή του HTML)\n" + src_pages[-1][1][:1500])
        if rows:
            store.append(name, rows)
        else:
            print(f"  {name}: 0 tips")
        total += len(rows)
    store.export_site()
    if total == 0:
        sys.exit("Κανένα tip από καμία πηγή")


if __name__ == "__main__":
    main()
