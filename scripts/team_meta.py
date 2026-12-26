"""
«Βάση» σημάτων ομάδων για το site: συντομογραφία + χρώματα ανά ομάδα (site/data/teams_meta.json).

Τα σήματα σχεδιάζονται στον browser σε SVG από αυτά τα στοιχεία (δεν χρησιμοποιούνται επίσημα logos).
Το πεδίο "img" είναι κενό: αν στο μέλλον προστεθούν εικόνες (π.χ. site/img/teams/{comp}/{code}.png),
συμπληρώνεται εδώ και το site τις δείχνει αντί για το σήμα.

Χρώματα: γνωστές ομάδες από τον πίνακα KNOWN (με λέξη-κλειδί στο όνομα), οι υπόλοιπες παίρνουν
σταθερό χρώμα από το hash του κωδικού (ίδιο σε κάθε build).
"""
import colorsys
import hashlib
import json
import re
import unicodedata

from config import COMPETITIONS, SITE_DATA
from dataset import CompetitionData

# λέξη-κλειδί στο όνομα (χωρίς τόνους, κεφαλαία) -> (κύριο χρώμα, δεύτερο χρώμα, συντομογραφία ή None)
KNOWN = [
    ("PANATHINA", "#00843d", "#ffffff", "ΠΑΟ"), ("ΠΑΝΑΘΗΝΑ", "#00843d", "#ffffff", "ΠΑΟ"),
    ("OLYMPIACOS", "#c8102e", "#ffffff", None), ("ΟΛΥΜΠΙΑΚΟΣ", "#c8102e", "#ffffff", "ΟΣΦΠ"),
    ("REAL MADRID", "#f4f4f4", "#3d195b", None), ("BARCELONA", "#a50044", "#004d98", None),
    ("FENERBAHCE", "#002d72", "#ffed00", None), ("ANADOLU EFES", "#003a70", "#ffffff", None),
    ("ZALGIRIS", "#006a44", "#ffffff", None), ("MACCABI", "#ffd200", "#0038a8", None),
    ("HAPOEL IBI", "#d50032", "#ffffff", None), ("PARTIZAN", "#111111", "#ffffff", None),
    ("CRVENA ZVEZDA", "#d2042d", "#ffffff", None), ("BASKONIA", "#0a2240", "#c8102e", None),
    ("VALENCIA", "#f47b20", "#111111", None), ("OLIMPIA MILAN", "#cc0000", "#ffffff", None),
    ("BAYERN", "#dc052d", "#ffffff", None), ("VIRTUS", "#111111", "#ffffff", None),
    ("ASVEL", "#00843d", "#ffffff", None), ("PARIS BASKETBALL", "#1d1d1b", "#e4c58a", None),
    ("DUBAI", "#0b6e4f", "#ffffff", None), ("BESIKTAS", "#111111", "#ffffff", None),
    ("MONACO", "#e2001a", "#ffffff", None),
    ("ARIS", "#ffd200", "#111111", None), ("ΑΡΗΣ", "#ffd200", "#111111", None),
    ("PAOK", "#111111", "#ffffff", None), ("ΠΑΟΚ", "#111111", "#ffffff", "ΠΑΟΚ"),
    ("ΑΕΚ", "#ffd200", "#111111", "ΑΕΚ"), ("ΠΕΡΙΣΤΕΡΙ", "#0055a5", "#ffffff", "ΠΕΡ"),
    ("ΗΡΑΚΛΗΣ", "#0047ab", "#ffffff", "ΗΡΑ"), ("ΠΡΟΜΗΘΕΑΣ", "#6b2c91", "#ffffff", "ΠΡΟ"),
    ("ΚΟΛΟΣΣΟΣ", "#0a3d91", "#ffffff", "ΚΟΛ"), ("ΜΑΡΟΥΣΙ", "#e30613", "#ffffff", "ΜΑΡ"),
    ("ΚΑΡΔΙΤΣΑ", "#005eb8", "#ffffff", "ΚΑΡ"), ("ΜΥΚΟΝΟΣ", "#00a3e0", "#ffffff", "ΜΥΚ"),
    ("ΛΕΥΚΑΔΑΣ", "#1e3f8f", "#ffffff", "ΛΕΥ"), ("FALCONS", "#111111", "#d4af37", "ΦΑΛ"),
    # NBA
    ("ATLANTA", "#e03a3e", "#c1d32f", None), ("BOSTON", "#007a33", "#ba9653", None),
    ("BROOKLYN", "#111111", "#ffffff", None), ("CHARLOTTE", "#1d1160", "#00788c", None),
    ("CHICAGO", "#ce1141", "#111111", None), ("CLEVELAND", "#860038", "#fdbb30", None),
    ("DALLAS", "#00538c", "#b8c4ca", None), ("DENVER", "#0e2240", "#fec524", None),
    ("DETROIT", "#c8102e", "#1d42ba", None), ("GOLDEN STATE", "#1d428a", "#ffc72c", None),
    ("HOUSTON", "#ce1141", "#111111", None), ("INDIANA", "#002d62", "#fdbb30", None),
    ("CLIPPERS", "#c8102e", "#1d428a", None), ("LAKERS", "#552583", "#fdb927", None),
    ("MEMPHIS", "#5d76a9", "#12173f", None), ("MIAMI", "#98002e", "#f9a01b", None),
    ("MILWAUKEE", "#00471b", "#eee1c6", None), ("MINNESOTA", "#0c2340", "#78be20", None),
    ("NEW ORLEANS", "#0c2340", "#c8102e", None), ("NEW YORK", "#006bb6", "#f58426", None),
    ("OKLAHOMA", "#007ac1", "#ef3b24", None), ("ORLANDO", "#0077c0", "#c4ced4", None),
    ("PHILADELPHIA", "#006bb6", "#ed174c", None), ("PHOENIX", "#1d1160", "#e56020", None),
    ("PORTLAND", "#e03a3e", "#111111", None), ("SACRAMENTO", "#5a2d81", "#63727a", None),
    ("SAN ANTONIO", "#c4ced4", "#111111", None), ("TORONTO", "#ce1141", "#111111", None),
    ("UTAH", "#002b5c", "#f9a01b", None), ("WASHINGTON", "#002b5c", "#e31837", None),
]
PREFIX = {"ΑΟ", "ΓΑΣ", "ΜΓΣ", "ΚΑΟ", "ΑΣ", "ΣΦΚ", "ΠΚΑΟ", "ΑΚΟ", "ΓΣ", "ΑΠΣ", "BC", "KK", "FC", "CB", "ΝΟ"}


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s))
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").upper()


def _lum(hexc: str) -> float:
    r, g, b = (int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _hash_color(code: str) -> tuple[str, str]:
    h = int(hashlib.md5(code.encode()).hexdigest()[:8], 16)
    hue = (h % 360) / 360
    r, g, b = colorsys.hls_to_rgb(hue, 0.38, 0.55)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)), "#ffffff"


def abbr(code: str, name: str) -> str:
    if re.fullmatch(r"[A-Z]{2,4}", str(code)):
        return code
    words = [w for w in re.split(r"[\s.\-]+", _plain(name)) if w and w not in PREFIX]
    if not words:
        return str(code)[:3]
    w = words[0]
    return w if len(w) <= 4 else w[:3]


# Ποδόσφαιρο: ακριβές όνομα football-data -> (κύριο χρώμα, δεύτερο χρώμα)
FOOT = {k: v.split() for k, v in {
    "Arsenal": "#ef0107 #ffffff", "Aston Villa": "#670e36 #95bfe5", "Bournemouth": "#da291c #111111", "Brentford": "#e30613 #ffffff",
    "Brighton": "#0057b8 #ffffff", "Chelsea": "#034694 #ffffff", "Coventry": "#59cbe8 #111111", "Crystal Palace": "#1b458f #c4122e",
    "Everton": "#003399 #ffffff", "Fulham": "#ffffff #111111", "Hull": "#f5971d #111111", "Ipswich": "#0044a9 #ffffff",
    "Leeds": "#ffffff #1d428a", "Liverpool": "#c8102e #ffffff", "Man City": "#6cabdd #1c2c5b", "Man United": "#da291c #fbe122",
    "Newcastle": "#241f20 #ffffff", "Nott'm Forest": "#dd0000 #ffffff", "Sunderland": "#eb172b #ffffff", "Tottenham": "#ffffff #132257",
    "Alaves": "#0761af #ffffff", "Ath Bilbao": "#ee2523 #ffffff", "Ath Madrid": "#cb3524 #ffffff", "Barcelona": "#a50044 #004d98",
    "Betis": "#0bb363 #ffffff", "Celta": "#8ac3ee #111111", "Elche": "#05642c #ffffff", "Espanol": "#007fc8 #ffffff",
    "Getafe": "#005999 #ffffff", "La Coruna": "#0072ce #ffffff", "Levante": "#b4053f #005ca5", "Malaga": "#0099dc #ffffff",
    "Osasuna": "#d91a21 #0a346f", "Real Madrid": "#ffffff #3d195b", "Santander": "#00843d #ffffff", "Sevilla": "#ffffff #d81e05",
    "Sociedad": "#0067b1 #ffffff", "Valencia": "#ffffff #111111", "Vallecano": "#ffffff #e53027", "Villarreal": "#ffe667 #111111",
    "Atalanta": "#1e71b8 #111111", "Bologna": "#1a2f48 #a21c26", "Cagliari": "#b01028 #002350", "Como": "#003f87 #ffffff",
    "Fiorentina": "#482e92 #ffffff", "Frosinone": "#ffe500 #004292", "Genoa": "#ad1919 #002039", "Inter": "#0068a8 #111111",
    "Juventus": "#111111 #ffffff", "Lazio": "#87d8f7 #15366f", "Lecce": "#ffe600 #db2f1d", "Milan": "#fb090b #111111",
    "Monza": "#e4032e #ffffff", "Napoli": "#12a0d7 #ffffff", "Parma": "#ffffff #ffd200", "Roma": "#8e1f2f #f0bc42",
    "Sassuolo": "#00a752 #111111", "Torino": "#8a1e03 #ffffff", "Udinese": "#111111 #ffffff", "Venezia": "#111111 #ff6600",
    "Augsburg": "#ba3733 #46714d", "Bayern Munich": "#dc052d #ffffff", "Dortmund": "#fde100 #111111", "Ein Frankfurt": "#111111 #e1000f",
    "Elversberg": "#111111 #ffffff", "FC Koln": "#ed1c24 #ffffff", "Freiburg": "#e2001a #111111", "Hamburg": "#0a3f86 #ffffff",
    "Hoffenheim": "#1961b5 #ffffff", "Leverkusen": "#e32221 #111111", "M'gladbach": "#111111 #00a13a", "Mainz": "#c3141e #ffffff",
    "Paderborn": "#005ca8 #111111", "RB Leipzig": "#ffffff #dd0741", "Schalke 04": "#004d9d #ffffff", "Stuttgart": "#ffffff #e32219",
    "Union Berlin": "#eb1923 #ffffff", "Werder Bremen": "#1d9053 #ffffff",
    "Angers": "#111111 #ffffff", "Auxerre": "#ffffff #0055a4", "Brest": "#ed1c24 #ffffff", "Le Havre": "#79bde8 #0a2240",
    "Le Mans": "#c8102e #ffd200", "Lens": "#ffe500 #e30613", "Lille": "#e01e13 #20325f", "Lorient": "#f58113 #111111",
    "Lyon": "#ffffff #14387f", "Marseille": "#2faee0 #ffffff", "Monaco": "#e2001a #ffffff", "Nice": "#111111 #c8102e",
    "Paris FC": "#0a2240 #ffffff", "Paris SG": "#004170 #da291c", "Rennes": "#e13327 #111111", "Strasbourg": "#0095da #ffffff",
    "Toulouse": "#5b2c86 #ffffff", "Troyes": "#0053a0 #ffffff",
    "AEK": "#ffd200 #111111", "Aris": "#ffd200 #111111", "Asteras Tripolis": "#ffd200 #0a3d91", "Atromitos": "#0a3d91 #ffffff",
    "Iraklis": "#0047ab #ffffff", "Kalamata": "#111111 #ffffff", "Kifisia": "#c8102e #ffffff", "Levadeiakos": "#0b6e4f #0a3d91",
    "OFI Crete": "#111111 #ffffff", "Olympiakos": "#c8102e #ffffff", "PAOK": "#111111 #ffffff", "Panathinaikos": "#00843d #ffffff",
    "Panetolikos": "#ffd200 #0a3d91", "Volos NFC": "#c8102e #0a3d91"}.items()}


def meta_for(code: str, name: str, sport: str = "basket") -> dict:
    p = _plain(name)
    if sport == "football":                              # χωρίς λέξεις-κλειδιά: «Paris FC» περιέχει το «ARIS»
        c1, c2 = FOOT.get(name) or _hash_color(code)
        return {"abbr": abbr(code, name), "c1": c1, "c2": c2, "fg": "#111111" if _lum(c1) > 0.6 else "#ffffff", "img": None}
    for key, c1, c2, ab in KNOWN:
        if _plain(key) in p:
            fg = "#111111" if _lum(c1) > 0.6 else "#ffffff"
            ab = code if re.fullmatch(r"[A-Z]{2,4}", str(code)) else (ab or abbr(code, name))
            return {"abbr": ab, "c1": c1, "c2": c2, "fg": fg, "img": None}
    c1, c2 = _hash_color(code)
    return {"abbr": abbr(code, name), "c1": c1, "c2": c2, "fg": "#ffffff", "img": None}


def build() -> dict:
    out = {}
    for comp in COMPETITIONS:
        try:
            names = CompetitionData(comp).team_names()
        except (FileNotFoundError, ValueError):
            continue
        out[comp] = {code: meta_for(code, name) for code, name in names.items()}
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "teams_meta.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return out


if __name__ == "__main__":
    m = build()
    for c, t in m.items():
        print(c, " ".join(f"{k}:{v['abbr']}" for k, v in list(t.items())[:12]))
