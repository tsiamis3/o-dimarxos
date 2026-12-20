"""
Σύνοψη αγώνα σε μία παράγραφο, για τους επόμενους αγώνες της αρχικής.

  1. FactSheet    μαζεύει τα γεγονότα κάθε αγώνα από ό,τι ήδη έχει το σάιτ (site/data/home.json, dash_<λίγκα>.json,
                  site/tips.json, data/raw/NBA_injuries.csv): θέση, φόρμα, αλληλοεπιδράσεις, πρόβλεψη vs αγορά,
                  καλύτερη επιλογή, απουσίες (NBA), tipsters, κορυφαίοι σκόρερ.
  2. LlmWriter    μικρό ανοιχτό LLM (Qwen2.5-3B-Instruct, GGUF, llama.cpp σε CPU) γράφει 3-4 προτάσεις στα ελληνικά
                  ΜΟΝΟ από το δελτίο.
  3. Validator    κάθε αριθμός του κειμένου πρέπει να υπάρχει στο δελτίο και να αναφέρονται και οι δύο ομάδες·
                  αλλιώς το κείμενο απορρίπτεται και μπαίνει το TemplateWriter (κανόνες, 100% ακριβές).
  4. Cache        data/notes/cache.json: ίδιο δελτίο -> ίδιο κείμενο, χωρίς νέα κλήση στο LLM.

Έξοδος: site/notes.json  {updated, model, notes: {"<λίγκα>|<ημ/νία>|<γηπ>|<φιλ>": {"t": κείμενο, "src": "llm"|"template"}}}

    python scripts/notes/build_notes.py                  # LLM αν υπάρχει το llama_cpp, αλλιώς μόνο πρότυπα
    python scripts/notes/build_notes.py --template       # μόνο πρότυπα (γρήγορο)
    python scripts/notes/build_notes.py --limit 5 --show # δοκιμή σε 5 αγώνες, τυπώνει δελτίο και κείμενο
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
CACHE = ROOT / "data" / "notes" / "cache.json"
OUT = SITE / "notes.json"
MODEL_REPO, MODEL_FILE = "Qwen/Qwen2.5-3B-Instruct-GGUF", "qwen2.5-3b-instruct-q4_k_m.gguf"
DAYS_AHEAD = 2                       # σήμερα + 2 μέρες
FOOT = {"E0", "SP1", "I1", "D1", "F1", "G1"}
LG_NAME = {"NBA": "NBA", "E": "EuroLeague", "U": "EuroCup", "GBL": "Stoiximan GBL", "WBL2": "Α2 Γυναικών",
           "E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga", "F1": "Ligue 1", "G1": "Super League"}


def pc(x):
    return f"{round(100 * x)}%"


def nik(n):
    return f"{n} νίκη" if n == 1 else f"{n} νίκες"


def sel_gr(s):
    return {"draw": "ισοπαλία", "over 2.5": "over 2.5 γκολ", "under 2.5": "under 2.5 γκολ"}.get(str(s).lower(), s)


def key(g):
    return f"{g['lg']}|{g['d']}|{g['h']}|{g['a']}"


def norm(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    return re.sub(r"[^a-z0-9α-ω ]", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).split()


def same_team(a, b):
    x, y = norm(a), norm(b)
    return bool(x and y) and (x[-1] == y[-1] or x[0] == y[0] or x == y)


# ---------------------------------------------------------------------------- 1. δελτίο γεγονότων
class FactSheet:
    """Για κάθε αγώνα: λίστα από σύντομες, αληθείς προτάσεις-γεγονότα (στα ελληνικά) + λεξικό για τα πρότυπα."""

    TIP_LG = {"NBA": "NBA", "Euroleague": "E", "EuroLeague": "E", "Euro Cup": "U", "Eurocup": "U",
              "England Premier League": "E0", "Premier League": "E0", "Spain La Liga": "SP1", "Italy Serie A": "I1",
              "Germany Bundesliga": "D1", "France Ligue 1": "F1", "Greece Super League": "G1"}

    def __init__(self):
        self.home = json.loads((SITE / "data" / "home.json").read_text())
        self.dash = {}
        tp = SITE / "tips.json"
        self.tips = json.loads(tp.read_text()).get("items", []) if tp.exists() else []
        inj = ROOT / "data" / "raw" / "NBA_injuries.csv"
        self.inj = pd.read_csv(inj) if inj.exists() else pd.DataFrame(columns=["player", "team", "status"])

    def league(self, lg):
        if lg not in self.dash:
            p = SITE / "data" / f"dash_{lg}.json"
            self.dash[lg] = json.loads(p.read_text()) if p.exists() else {}
        return self.dash[lg]

    def games(self):
        today = datetime.now(timezone(timedelta(hours=2))).date()
        last = (today + timedelta(days=DAYS_AHEAD)).isoformat()
        return [g for g in self.home["games"] if today.isoformat() <= g["d"] <= last]

    # ------------------------------------------------------------------ κομμάτια
    @staticmethod
    def form(D, t, n=5):
        out = []
        for x in D.get("results", []):
            if t in (x["h"], x["a"]):
                my, op = (x["hs"], x["as"]) if x["h"] == t else (x["as"], x["hs"])
                out.append("Ν" if my > op else "Η" if my < op else "Ι")
                if len(out) == n:
                    break
        return "".join(out)

    def build(self, g):
        D, foot = self.league(g["lg"]), g["lg"] in FOOT
        hn, an = g["hn"], g["an"]
        F = {"lg": LG_NAME.get(g["lg"], g["lg"]), "hn": hn, "an": an, "foot": foot, "lines": []}
        L = F["lines"]
        L.append(f"Αγώνας: {hn} (γηπεδούχος) – {an} (φιλοξενούμενος), {F['lg']}.")
        st = {s["t"]: (i + 1, s) for i, s in enumerate(D.get("standings", []))}
        for t, nm, where in ((g["h"], hn, "home"), (g["a"], an, "away")):
            if t not in st:
                continue
            pos, s = st[t]
            F["st_" + where] = (pos, s)
            if foot:
                L.append(f"{nm}: {pos}η θέση με {s['pts']} βαθμούς ({s['w']} νίκες, {s['dr']} ισοπαλίες, {s['l']} ήττες), "
                         f"γκολ {s['gf']}-{s['ga']}.")
            else:
                L.append(f"{nm}: {pos}η θέση, ρεκόρ {s['w']}-{s['l']}, {'εντός έδρας' if where == 'home' else 'εκτός έδρας'} "
                         f"{s[where]}, σερί {s['streak']}.")
            fm = self.form(D, t)
            if fm:
                F["form_" + where] = fm
                L.append(f"{nm}: τελευταίοι {len(fm)} αγώνες {'-'.join(fm)} (Ν=νίκη, Η=ήττα, Ι=ισοπαλία), "
                         f"{nik(fm.count('Ν'))}.")
        h2h = [x for x in D.get("results", []) if {x["h"], x["a"]} == {g["h"], g["a"]}]
        if h2h:
            x = h2h[0]
            nm = lambda c: D.get("teams", {}).get(c, {}).get("n", c)
            L.append(f"Φέτος έχουν ξαναπαίξει: {nm(x['h'])} – {nm(x['a'])} {x['hs']}-{x['as']}.")
            F["h2h"] = f"{nm(x['h'])} – {nm(x['a'])} {x['hs']}-{x['as']}"
        # μοντέλο και αγορά
        if foot:
            L.append(f"Μοντέλο: {hn} {pc(g['pH'])}, ισοπαλία {pc(g['pD'])}, {an} {pc(g['pA'])}· "
                     f"αναμενόμενο σκορ {g['eh']:.1f}-{g['ea']:.1f}· over 2.5 γκολ {pc(g['o25'])}.")
            if g.get("mH") is not None:
                L.append(f"Αγορά (αποδόσεις): {hn} {pc(g['mH'])}, ισοπαλία {pc(g['mD'])}, {an} {pc(g['mA'])}"
                         + (f", over 2.5 {pc(g['mo25'])}." if g.get("mo25") is not None else "."))
            F["fav"], F["pfav"] = max(((hn, g["pH"]), ("ισοπαλία", g["pD"]), (an, g["pA"])), key=lambda z: z[1])
            if g.get("mH") is not None:
                F["mfav"] = {hn: g["mH"], "ισοπαλία": g["mD"], an: g["mA"]}[F["fav"]]
            F["score"] = f"{g['eh']:.1f}-{g['ea']:.1f}"
            F["o25"] = (g.get("o25"), g.get("mo25"))
        else:
            p = g["p"]
            L.append(f"Μοντέλο: νίκη {hn} {pc(p)}, {an} {pc(1 - p)}· αναμενόμενο σύνολο {g['tot']:.0f} πόντοι, "
                     f"διαφορά {abs(g['line']):.0f} πόντοι υπέρ {'της ' + hn if g['line'] < 0 else 'της ' + an}.")
            if g.get("mp") is not None:
                L.append(f"Αγορά (αποδόσεις): νίκη {hn} {pc(g['mp'])}.")
            F["fav"], F["pfav"] = (hn, p) if p >= .5 else (an, 1 - p)
            if g.get("mp") is not None:
                F["mfav"] = g["mp"] if p >= .5 else 1 - g["mp"]
            if g.get("tot") is not None and g.get("line") is not None:
                F["score"] = f"{round((g['tot'] - g['line']) / 2)}-{round((g['tot'] + g['line']) / 2)}"
            # κορυφαίοι σκόρερ + απουσίες
            for t, nm in ((g["h"], hn), (g["a"], an)):
                P = sorted([x for x in D.get("players", []) if x["t"] == t and x["gp"] >= 3], key=lambda x: -x["pts"])
                out = self.inj[(self.inj.team == t) & (self.inj.status == "Out")]["player"].tolist() if g["lg"] == "NBA" else []
                avail = [x for x in P if x["n"] not in out]
                if avail:
                    L.append(f"{nm}: πρώτος σκόρερ ο {avail[0]['n']} με {avail[0]['pts']:.1f} πόντους ανά αγώνα.")
                top_out = [x["n"] for x in P[:8] if x["n"] in out]
                if top_out:
                    L.append(f"{nm}: εκτός λόγω τραυματισμού " + ", ".join(top_out) + ".")
                    F.setdefault("out", []).append((nm, top_out))
        # καλύτερη επιλογή του μοντέλου
        best = max((p for p in g.get("picks", []) if p["ev"] > 0 and p["odds"] <= 4.5), key=lambda p: p["ev"], default=None)
        if best:
            sel = {"1": hn, "Χ": "ισοπαλία", "2": an, "home": hn, "away": an, "over": "over", "under": "under"}.get(best["side"], best["side"])
            mk = {"1x2": "1Χ2:", "ml": "νίκη", "spread": "χάντικαπ", "total": ""}.get(best["k"], best["k"])
            line = (" 2.5 γκολ" if foot else f" {g['mt']} πόντων") if best["k"] == "total" else ""
            L.append(f"Επιλογή μοντέλου με αξία: {(mk + ' ' + sel).strip()}{line} σε απόδοση {best['odds']:.2f} "
                     f"(η απόδοση είναι αυτή που δίνουν οι στοιχηματικές· το μοντέλο τη θεωρεί υψηλή).")
            F["pick"] = f"{(mk + ' ' + sel).strip()}{line} σε απόδοση {best['odds']:.2f}"
        # tipsters (ταιριασμένα στο build_dashboard, και με τα ελληνικά ονόματα του Betarades)
        bt = []
        for t in g.get("tips") or []:
            if t["src"] == "olbg":
                L.append(f"Tipsters (OLBG): {t['n']} από {t['N']} επιλέγουν {sel_gr(t['sel'])} για τον νικητή.")
                F["tips"] = f"{t['n']} από {t['N']} tipsters του OLBG επιλέγουν {sel_gr(t['sel'])}"
            else:
                bt.append(t)
                L.append(f"Tip του Betarades: «{t['sel']}»" + (f" σε απόδοση {t['odds']:.2f}" if t.get("odds") else "") + ".")
        if bt:
            F["bet"] = bt[0]["sel"] + (f" ({bt[0]['odds']:.2f})" if bt[0].get("odds") else "")
        F["hash"] = hashlib.sha1("\n".join(L).encode()).hexdigest()[:12]
        return F


# ---------------------------------------------------------------------------- 2. συγγραφείς
class TemplateWriter:
    """Κανόνες: 100% ακριβές. Γραμμένο ώστε να διαβάζεται φυσικά, χωρίς άρθρα πριν από ονόματα ομάδων (το γένος
    μιας ομάδας δεν το ξέρουμε: «η Brighton», «ο Ολυμπιακός»)."""
    src = "template"

    @staticmethod
    def _wins(fm):
        w = fm.count("Ν")
        return "καμία νίκη" if w == 0 else ("μόνο μία νίκη" if w == 1 else f"{w} νίκες") + ("" if w < len(fm) else " — όλες")

    def write(self, F):
        hn, an, foot, out = F["hn"], F["an"], F["foot"], []
        sh, sa = F.get("st_home"), F.get("st_away")
        if sh and sa:
            if foot:
                out.append(f"{hn} ({sh[0]}η, {sh[1]['pts']} βαθμοί) – {an} ({sa[0]}η, {sa[1]['pts']} βαθμοί).")
            else:
                out.append(f"{hn} ({sh[0]}η, {sh[1]['w']}-{sh[1]['l']}, εντός {sh[1]['home']}) – "
                           f"{an} ({sa[0]}η, {sa[1]['w']}-{sa[1]['l']}, εκτός {sa[1]['away']}).")
        fh, fa = F.get("form_home", ""), F.get("form_away", "")
        if fh and fa:
            out.append(f"Φόρμα στα τελευταία {len(fh)}: {hn} {self._wins(fh)}, {an} {self._wins(fa)}.")
        if F.get("h2h"):
            out.append(f"Στο πρώτο φετινό ματς: {F['h2h']}.")
        for nm, pl in F.get("out", []):
            out.append(f"Εκτός {nm}: {', '.join(pl)}.")
        if F.get("fav"):
            who = "την ισοπαλία" if F["fav"] == "ισοπαλία" else F["fav"]
            s = f"Το μοντέλο προτιμά {who} ({pc(F['pfav'])}"
            s += f", σκορ περίπου {F['score']})" if F.get("score") else ")"
            m = F.get("mfav")
            if m is not None:
                d = F["pfav"] - m
                s += (", όσο περίπου και η αγορά" if abs(d) < 0.04 else
                      f", πιο σίγουρο από την αγορά ({pc(m)})" if d > 0 else f", λιγότερο σίγουρο από την αγορά ({pc(m)})")
            out.append(s + ".")
        o, mo = F.get("o25", (None, None))
        if o is not None and mo is not None and abs(o - mo) >= 0.05:
            out.append(f"Στα γκολ διαφωνεί με την αγορά: over 2.5 {pc(o)} έναντι {pc(mo)}.")
        if F.get("tips"):
            out.append(f"Στους tipsters, {F['tips']}.")
        if F.get("bet"):
            out.append(f"Το Betarades προτείνει «{F['bet']}».")
        if F.get("pick"):
            out.append(f"Επιλογή με αξία κατά το μοντέλο: {F['pick']}.")
        return " ".join(out)


class LlmWriter:
    """Qwen2.5-3B-Instruct σε llama.cpp (CPU). Ζεστή φόρτωση μία φορά, ~20-30 δευτ. ανά αγώνα."""
    src = "llm"
    SYSTEM = ("Είσαι αθλητικός συντάκτης. Γράφεις στα ελληνικά μία σύντομη παράγραφο (3-4 προτάσεις, έως 90 λέξεις) "
              "για έναν αγώνα που δεν έχει παιχτεί ακόμα. Χρησιμοποίησε ΜΟΝΟ τα στοιχεία του δελτίου: μην προσθέσεις "
              "αριθμούς, ονόματα, τραυματισμούς ή γεγονότα που δεν υπάρχουν εκεί. Γράψε τα ονόματα ομάδων και παικτών "
              "ακριβώς όπως είναι στο δελτίο, με λατινικούς χαρακτήρες αν είναι έτσι. Ξεκίνα με το πιο ενδιαφέρον στοιχείο "
              "(φόρμα, απουσία, διαφωνία μοντέλου και αγοράς). Μην γράφεις τίτλο, λίστες ή συμβουλές στοιχήματος.")

    def __init__(self, model=None):
        """model: "repo" ή "repo:αρχείο.gguf". Χωρίς αρχείο: το πρώτο *Q4_K_M.gguf του repo."""
        from huggingface_hub import HfApi, hf_hub_download
        from llama_cpp import Llama
        repo, _, fn = (model or f"{MODEL_REPO}:{MODEL_FILE}").partition(":")
        if not fn:
            fn = sorted(f for f in HfApi().list_repo_files(repo) if f.lower().endswith("q4_k_m.gguf"))[0]
        path = hf_hub_download(repo, fn)
        self.llm = Llama(model_path=path, n_ctx=2048, n_threads=4, verbose=False)
        self.name = fn

    PARA = ("Είσαι αθλητικός συντάκτης και γράφεις άψογα ελληνικά. Σου δίνεται ένα στεγνό κείμενο για έναν αγώνα. "
            "Ξαναγράψε το σαν σύντομο, φυσικό σχόλιο (3-4 προτάσεις). Κράτα ΟΛΑ τα γεγονότα, τα ονόματα και τους αριθμούς "
            "ακριβώς όπως είναι. Μην προσθέσεις τίποτα καινούργιο: ούτε αριθμούς, ούτε κρίσεις για φόρμα, ούτε προβλέψεις. "
            "Γράψε μόνο την παράγραφο, χωρίς τίτλο.")

    def write(self, F, temperature=0.3):
        if F.get("draft"):                                   # παράφραση του προτύπου (ασφαλέστερο)
            msg = [{"role": "system", "content": self.PARA}, {"role": "user", "content": F["draft"]}]
        else:
            msg = [{"role": "system", "content": self.SYSTEM},
                   {"role": "user", "content": "Δελτίο:\n- " + "\n- ".join(F["lines"]) + "\n\nΓράψε την παράγραφο."}]
        r = self.llm.create_chat_completion(messages=msg, temperature=temperature, top_p=0.9, max_tokens=260,
                                            repeat_penalty=1.1)
        return r["choices"][0]["message"]["content"].strip()


# ---------------------------------------------------------------------------- 3. έλεγχος
class Validator:
    NUM = re.compile(r"\d+(?:[.,]\d+)?")

    def __init__(self, F):
        src = "\n".join(F["lines"])
        self.allowed = {self._n(x) for x in self.NUM.findall(src)} | {str(i) for i in range(0, 11)}
        self.F = F

    @staticmethod
    def _n(x):
        x = x.replace(",", ".")
        return x.rstrip("0").rstrip(".") if "." in x else x.lstrip("0") or "0"

    def check(self, text):
        """(ok, λόγος). Απορρίπτει: αριθμούς εκτός δελτίου, απουσία ονόματος ομάδας, λάθος μήκος, μη ελληνικό κείμενο."""
        if not 100 <= len(text) <= 900:
            return False, f"μήκος {len(text)}"
        bad = [x for x in self.NUM.findall(text) if self._n(x) not in self.allowed]
        if bad:
            return False, "αριθμοί εκτός δελτίου: " + ", ".join(bad[:5])
        for nm in (self.F["hn"], self.F["an"]):
            if not any(w in norm(text) for w in norm(nm) if len(w) > 2):
                return False, f"λείπει η ομάδα {nm}"
        if self.F.get("draft"):
            need = {self._n(x) for x in self.NUM.findall(self.F["draft"])}
            have = {self._n(x) for x in self.NUM.findall(text)}
            miss = need - have
            if miss:
                return False, "χάθηκαν αριθμοί: " + ", ".join(sorted(miss)[:5])
        greek = sum("α" <= c <= "ω" or "Α" <= c <= "Ω" for c in text)
        if greek < 0.4 * sum(c.isalpha() for c in text):
            return False, "όχι ελληνικά"
        if re.search(r"(^|\n)\s*([-*#]|\d+\.)\s", text):
            return False, "λίστα / τίτλος"
        return True, ""


# ---------------------------------------------------------------------------- 4. όλη η διαδικασία
class Notes:
    def __init__(self, use_llm=True, budget_min=45, model=None, llm_top=None):
        self.llm_top = llm_top                              # LLM μόνο στους N αγώνες με την καλύτερη επιλογή (EV)
        self.cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
        self.tpl, self.llm = TemplateWriter(), None
        if use_llm:
            try:
                self.llm = LlmWriter(model)
            except Exception as e:                         # χωρίς llama_cpp / μοντέλο: μόνο πρότυπα
                print(f"LLM μη διαθέσιμο ({type(e).__name__}: {e}) -> πρότυπα", flush=True)
        self.deadline = time.time() + 60 * budget_min
        self.stats = {"llm": 0, "template": 0, "cache": 0, "rejected": 0}

    def note(self, F, show=False):
        k = F["key"]
        c = self.cache.get(k)
        if c and c["hash"] == F["hash"] and (c["src"] == "llm" or not self.llm or not F.get("llm_ok", True)):
            self.stats["cache"] += 1
            return c
        text, src = None, "template"
        F["draft"] = self.tpl.write(F)
        if self.llm and time.time() < self.deadline and F.get("llm_ok", True):
            v = Validator(F)
            for temp in (0.3, 0.6):                         # δεύτερη προσπάθεια με λίγο περισσότερη ποικιλία
                t = self.llm.write(F, temp)
                ok, why = v.check(t)
                if show:
                    print(f"  LLM (t={temp}) {'OK' if ok else 'ΑΠΟΡΡΙΦΘΗΚΕ: ' + why}\n  {t}\n", flush=True)
                if ok:
                    text, src = t, "llm"
                    break
                self.stats["rejected"] += 1
        if text is None:
            text = F["draft"]
        self.stats[src] += 1
        self.cache[k] = {"hash": F["hash"], "t": text, "src": src}
        return self.cache[k]

    def run(self, limit=None, show=False, dry=False):
        fs = FactSheet()
        games = fs.games()
        ev = lambda g: max((p["ev"] for p in g.get("picks", []) if p["ev"] > 0 and p["odds"] <= 4.5), default=-1)
        if limit:                                           # δοκιμή: πρώτα οι αγώνες με picks
            games = sorted(games, key=lambda g: -ev(g))[:limit] if self.llm_top else games[:limit]
        top = None
        if self.llm_top:                                    # οι αγώνες με τα καλύτερα picks (όπως στην αρχική)
            top = {key(g) for g in sorted(games, key=lambda g: -ev(g))[:self.llm_top] if ev(g) > 0}
        out = {}
        for i, g in enumerate(games):
            F = fs.build(g)
            F["key"] = key(g)
            F["llm_ok"] = top is None or F["key"] in top
            if show:
                print(f"=== {F['key']}\n- " + "\n- ".join(F["lines"]), flush=True)
            n = self.note(F, show)
            out[F["key"]] = {"t": n["t"], "src": n["src"]}
            if show:
                print(f"  ΤΕΛΙΚΟ ({n['src']}): {n['t']}\n", flush=True)
            elif i % 10 == 0:
                print(f"{i + 1}/{len(games)} {self.stats}", flush=True)
        if dry:                                             # δοκιμή: δεν γράφει τίποτα
            print(f"δοκιμή: {len(out)} αγώνες {self.stats}", flush=True)
            return
        if not limit:                                       # κρατάμε μόνο τους τρέχοντες αγώνες
            self.cache = {k: v for k, v in self.cache.items() if k in out}
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0))
        OUT.write_text(json.dumps({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                   "model": self.llm.name if self.llm else None, "notes": out}, ensure_ascii=False))
        print(f"έτοιμο: {len(out)} αγώνες {self.stats} -> {OUT.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", action="store_true", help="μόνο πρότυπα, χωρίς LLM")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--budget", type=int, default=45, help="λεπτά για το LLM· μετά μόνο πρότυπα")
    ap.add_argument("--model", help='HF repo ή "repo:αρχείο.gguf" (προεπιλογή Qwen2.5-3B-Instruct)')
    ap.add_argument("--dry", action="store_true", help="δοκιμή χωρίς εγγραφή αρχείων")
    ap.add_argument("--top", type=int, help="LLM μόνο στους N αγώνες με τα καλύτερα picks· οι υπόλοιποι με πρότυπο")
    a = ap.parse_args()
    Notes(use_llm=not a.template, budget_min=a.budget, model=a.model, llm_top=a.top).run(a.limit, a.show, a.dry)
