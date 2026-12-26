"""
Κάρτες παικτών για το σάιτ: βαθμολογίες (overall.py), ραντάρ στιλ, ρόλος και όμοιοι παίκτες (roles.py), φετινή σεζόν.

    python scripts/player_cards.py      # -> data/predictions/player_cards.json (καλείται και από το overall.py)

Μένει στο repo (όχι μόνο στο site/data), ώστε το γρήγορο deploy (site.yml) να το βρίσκει χωρίς να ξανατρέχει τα μοντέλα.
Το διαβάζει το profiles.py.
"""
import json

from config import ROOT, SITE_DATA

OUT = ROOT / "data" / "predictions" / "player_cards.json"
COMPS = ["E", "U", "GBL", "NBA"]
MIN_TOTAL = 250                    # λεπτά (φέτος + παρελθόν) για να δοθεί βαθμολογία: με λιγότερα βγαίνουν τυχαία νούμερα
# GBL: χωρίς θέσεις σουτ και πασέρ -> αυτοί οι άξονες / βαθμοί δεν μετριούνται
NO_AXES = {"GBL": {"Μέση απόσταση", "Δημιουργεί το σουτ του"}}
NO_SUBS = {"GBL": {"r_mid"}}
TAGS = {"Rim protector": "Προστάτης καλαθιού", "Mid-range": "Μέση απόσταση", "Self-creator": "Φτιάχνει το σουτ του"}
ROLE = {"Σουτέρ spot-up": "Σουτέρ χωρίς μπάλα"}


class PlayerCards:
    def __init__(self, comp):
        self.comp = comp
        A, R = (json.loads((SITE_DATA / f"{k}_{comp}.json").read_text()) for k in ("analytics", "roles"))
        self.season = max(A["seasons"], key=int)
        T = A["seasons"][self.season]["players"]
        self.rows = [dict(zip(T["cols"], r)) for r in T["rows"]]
        self.roles = {r[0]: dict(zip(R["cols"], r)) for r in R["players"].get(self.season, [])}
        self.R, self.subs, self.info = R, A["ratings_v3"]["subs"], A["ratings_v3"]

    def card(self, p):
        r = self.roles.get(p["pid"])
        if p.get("ovr") is None or r is None or (p["MIN"] or 0) + (p.get("prior_min") or 0) < MIN_TOTAL:
            return None
        ax = [None if a in NO_AXES.get(self.comp, ()) else round(100 * v) for a, v in zip(self.R["axes"], r["pct"])]
        order = sorted(range(len(r["probs"])), key=lambda k: -r["probs"][k])
        return {"o": p["ovr"], "q": int(p["qual"] or 0),
                "r": [None if k in NO_SUBS.get(self.comp, ()) else p.get(k) for k, _ in self.subs],
                "ax": ax, "role": [[k, round(100 * r["probs"][k])] for k in order[:2] if r["probs"][k] >= .2 or k == order[0]],
                "tags": [i for i, v in enumerate(ax) if v is not None and v >= 100 * self.R["tag_min"]],
                "sh": r["cur_share"], "sim": [[s[1], s[2], s[3], round(100 * s[4]), s[0]] for s in r["similar"]]}

    def build(self):
        P = {p["pid"]: c for p in self.rows if (c := self.card(p))}
        meta = {"axes": self.R["axes"], "short": self.R["axes_short"], "tags": [TAGS.get(t, t) for t in self.R["tags"]],
                "subs": [n for _, n in self.subs], "r2": self.info["r2_cv_capped"], "season": int(self.season),
                "roles": [{"n": ROLE.get(x["name"], x["name"]), "d": x["desc"], "c": [round(100 * v) for v in x["center_pct"]]}
                          for x in self.R["roles"]]}
        return meta, P


def main():
    out = []
    for c in COMPS:
        try:
            meta, P = PlayerCards(c).build()
        except (OSError, KeyError, ValueError) as ex:
            print(f"  κάρτες {c}: σφάλμα {ex!r}")
            continue
        # μία γραμμή ανά παίκτη: μικρά diffs στο git
        dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
        rows = ",\n".join(f"{dump(k)}:{dump(v)}" for k, v in sorted(P.items()))
        out.append(f'"{c}":{{"meta":{dump(meta)},\n"players":{{\n{rows}\n}}}}')
        print(f"  κάρτες {c}: {len(P)} παίκτες")
    if out:
        OUT.write_text("{" + ",\n".join(out) + "}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
