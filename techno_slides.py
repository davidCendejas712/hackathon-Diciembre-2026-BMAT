"""Presentacion HTML de Track ID para techno (ver techno_id.py y apple_ref.py).

Uso:
    uv run --env-file .env python techno_slides.py      # escribe fullfine/techno_id_slides.html
    xdg-open fullfine/techno_id_slides.html

Las cifras se calculan aqui desde data/<id>/result.json, la referencia de Apple Music
(fullfine/<id>.apple.csv) y el CSV del identificador automatico, asi que la presentacion no
se desincroniza de los datos; el diseno esta en techno_slides_template.html. El audio sale de
data/<id>/set.mp3 con ruta relativa: abre el HTML desde fullfine/ dentro del repo.
"""
import json
import re
import statistics
from pathlib import Path

from techno_id import evaluate, load_compare, load_reference, match_name

VID = "GJkuTx1DQzg"
ROOT = Path(__file__).parent
OUT = ROOT / "fullfine" / "techno_id_slides.html"

# Pruebas a mano con /v1/match (no quedan en result.json): trozos de 60 s del set de
# Amelie Lens y del set de vinilo, preset hendu y attune. Ninguno devolvio el tema correcto.
MATCH_API = [{"name": "Set de Amelie Lens (Cercle)", "hits": 0, "total": 21},
             {"name": "Set de vinilo", "hits": 0, "total": 17}]
# Salida de apple_ref.py: previews de 90 s localizadas en el audio del set.
APPLE = {"offset": 21.3, "agree": 22, "previews": 26}


def short(title):
    return re.sub(r"\s*\(.*?\)", "", title or "").strip()


def build():
    r = json.loads((ROOT / "data" / VID / "result.json").read_text())
    ref = load_reference(ROOT / "fullfine" / f"{VID}.apple.csv")
    ext = load_compare(ROOT / "fullfine" / f"{VID}.external.csv")
    for e in ext:
        e["match"] = match_name(e, r["tracklist"])
    b = r["bucket"]
    in_cat = {c["name"] for c in r["catalog"] if c["yt_id"]}
    desc = [t for t in r["tracklist"] if not t.get("marker")]

    ours = lambda s: r["rows"][min(int(s // b), len(r["rows"]) - 1)]["pred"]
    sources = {
        "ours": ("Nuestra herramienta", ours, in_cat),
        "desc": ("Descripción de YouTube", lambda s: max((t for t in desc if t["start"] <= s), key=lambda t: t["start"])["name"], None),
        "ext": ("Identificador automático", lambda s: next(((e["match"] or e["name"]) for e in ext if e["start"] <= s < e["end"]), None), None),
    }
    scores, lanes = [], {}
    for key, (name, fn, knows) in sources.items():
        status, sc = evaluate(ref, fn, in_cat, knows)
        scores.append({"key": key, "name": name, **sc})
        runs = []
        for sec, st in status:
            if runs and runs[-1][2] == st:
                runs[-1][1] = sec + 1
            else:
                runs.append([sec, sec + 1, st])
        lanes[key] = runs

    # Cuanto antes (o despues) del corte oficial marcamos cada tema
    idx = {t["name"]: i for i, t in enumerate(desc)}
    lead = [d["start"] - ref[idx[d["name"]]]["start"] for d in r["detected"] if d["name"] in idx]

    # Gancho: el momento en que estamos mas seguros (attune, lejos de un corte)
    def far(row):
        mid = row["t"] + b / 2
        return min(abs(mid - t["start"]) for t in ref) > 60
    best = max((x for x in r["rows"] if x["how"] == "attune" and x["pred"] == x["truth"] and far(x)), key=lambda x: x["conf"])
    found = {x["truth"] for x in r["rows"] if x["truth_known"] and x["pred"] == x["truth"]}

    return {
        "title": r["title"], "duration": r["duration"],
        "mix": {"start": ref[0]["start"], "end": ref[-1]["end"]},
        "counts": {"tracks": len(ref), "catalog": len(in_cat), "found": len(in_cat & found),
                   "missing": len([t for t in desc if t["known"] and t["name"] not in in_cat]),
                   "unknown": len([t for t in desc if not t["known"]])},
        "match_api": MATCH_API, "apple": APPLE,
        "ref": [{"start": t["start"], "end": t["end"], "title": short(t["name"].split(" - ", 1)[-1]),
                 "name": t["name"], "cat": t["name"] in in_cat} for t in ref],
        "rows": [{"t": x["t"], "pred": x["pred"], "conf": x["conf"]} for x in r["rows"]],
        "bucket": b, "lanes": lanes, "scores": scores,
        "lead_median": statistics.median(lead),
        "hook": {"t": best["t"], "name": best["pred"], "conf": best["conf"], "src": f"../data/{VID}/set.mp3"},
    }


def main():
    html = (ROOT / "techno_slides_template.html").read_text()
    OUT.write_text(html.replace("/*DATA*/null", json.dumps(build(), ensure_ascii=False)))
    print(OUT)


if __name__ == "__main__":
    main()
