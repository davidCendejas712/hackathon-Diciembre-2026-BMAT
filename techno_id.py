"""Track ID para techno: identifica los temas de un DJ set con los embeddings de BMAT.

El indice de BMAT apenas conoce el techno, asi que no usamos /v1/match: montamos
nuestro propio catalogo (los temas del tracklist del video) y comparamos los
embeddings de cada trozo del set con los de cada tema original.

Uso:
    uv run --env-file .env techno_id.py GJkuTx1DQzg

Salida: data/<id>/result.json y fullfine/<id>.html (linea de tiempo + % de acierto).
"""
import argparse
import csv
import html
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

API = "https://hackathon-api.bmat.me"
TOKEN = os.environ.get("HACKATHON_TOKEN") or os.environ["BMAT_TOKEN"]
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
PRESETS = ("attune", "hendu")
ROOT = Path(__file__).parent
DATA = ROOT / "data"
CAT = DATA / "cat"
REPORTS = ROOT / "fullfine"

TIME_RE = r"(\d{1,2}:\d{2}(?::\d{2})?)"
TRACK_RE = re.compile(rf"^\s*{TIME_RE}\s*[-–|]?\s*(.+?)\s+[-–]\s+(.+?)\s*$")
MARK_RE = re.compile(rf"^\s*{TIME_RE}\s+(.+?)\s*$")


def secs(t):
    s = 0
    for p in t.split(":"):
        s = s * 60 + int(p)
    return s


def mmss(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


# ---------- YouTube ----------

def yt_info(ref):
    out = run(["yt-dlp", "--skip-download", "--no-warnings", "-J", "--", ref])
    j = json.loads(out)
    if j.get("_type") == "playlist":
        j = j["entries"][0] if j.get("entries") else None
    return j


def yt_search(queries, exclude=(), n=5, max_len=900):
    """Primer resultado de YouTube con duracion de tema (no un DJ set), o None.

    Prueba las busquedas en orden. yt-dlp no devuelve nada si la busqueda lleva '&', y
    YouTube a veces no encuentra "artista titulo" pero si "titulo artista".
    """
    for q in queries:
        q = re.sub(r"\s+", " ", re.sub(r"[&,()\[\]]| ft\.? | feat\.? ", " ", q)).strip()
        out = json.loads(run(["yt-dlp", "--flat-playlist", "--no-warnings", "-J", "--", f"ytsearch{n}:{q}"]))
        for e in out.get("entries") or []:
            if e.get("id") not in exclude and e.get("duration") and 60 <= e["duration"] <= max_len:
                return e
    return None


def yt_audio(video_id, dest):
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        run(["yt-dlp", "-q", "--no-progress", "--no-warnings", "-f", "bestaudio", "-x",
             "--audio-format", "mp3", "--audio-quality", "5",
             "-o", str(dest.with_suffix(".%(ext)s")), "--", video_id])
    return dest


def parse_tracklist(description):
    """Lineas 'mm:ss Artista - Titulo'. Las lineas con hora sin ' - ' (p. ej. una
    entrevista) cierran el tema anterior pero no son temas."""
    rows = []
    for line in description.splitlines():
        m = TRACK_RE.match(line)
        if m:
            artist, title = m.group(2).strip(), m.group(3).strip()
            unknown = artist.upper() == "ID" or title.upper() == "ID"
            rows.append({"start": secs(m.group(1)), "artist": artist, "title": title,
                         "name": f"{artist} - {title}", "known": not unknown})
            continue
        m = MARK_RE.match(line)
        if m and rows:
            rows.append({"start": secs(m.group(1)), "artist": None, "title": m.group(2),
                         "name": m.group(2), "known": False, "marker": True})
    rows.sort(key=lambda r: r["start"])
    return rows


# ---------- BMAT ----------

def clip(src, start, dest, length=60):
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-t", str(length), "-i", str(src),
             "-c:a", "libmp3lame", "-q:a", "4", str(dest)])
    return dest


def embeddings(path, preset):
    """Embeddings de un fichero (cacheados en .npz al lado). Devuelve (t, V normalizados)."""
    cache = path.with_name(f"{path.stem}.{preset}.npz")
    if cache.exists():
        z = np.load(cache)
        return z["t"], z["v"]
    for i in range(6):
        with open(path, "rb") as f:
            r = requests.post(f"{API}/v1/embeddings", headers=HEADERS, files={"file": f},
                              data={"preset": preset}, timeout=300)
        if r.status_code in (429, 502, 503, 504) and i < 5:
            time.sleep(float(r.headers.get("Retry-After", 3 * 2 ** i)))
            continue
        r.raise_for_status()
        break
    e = r.json()["embeddings"]
    t = np.array([x["t"] for x in e], dtype=np.float32)
    v = np.array([x["v"] for x in e], dtype=np.float32).reshape(len(e), -1)
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
    np.savez(cache, t=t, v=v)
    return t, v


def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


# ---------- pipeline ----------

def build_catalog(tracks, pool, n_windows, exclude=()):
    """Busca cada tema en YouTube, lo descarga y prepara hasta n_windows trozos de 60 s."""
    def find(tr):
        try:
            artists = [x.strip() for x in re.split(r"&|,| ft\.? | feat\.? ", tr["artist"]) if x.strip()]
            info = yt_search([tr["name"], f"{tr['title']} {tr['artist']}"] + [f"{tr['title']} {x}" for x in artists[1:]], exclude)
            if info is None:
                raise LookupError("ningun resultado con duracion de tema")
            vid = info["id"]
            src = yt_audio(vid, CAT / f"{vid}.mp3")
            dur = duration(src)
            first = 30 if dur > 150 else 0
            starts = [s for s in range(first, int(dur) - 20, 60)][:n_windows] or [0]
            clips = [clip(src, s, CAT / "clips" / f"{vid}_{s}.mp3") for s in starts]
            return {**tr, "yt_id": vid, "yt_title": info.get("title"), "clips": clips}
        except Exception as ex:  # tema no encontrado o no descargable: queda fuera del catalogo
            print(f"  ! {tr['name']}: {ex}", file=sys.stderr)
            return {**tr, "yt_id": None, "clips": []}
    return list(pool.map(find, tracks))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", help="id o URL del set en YouTube")
    ap.add_argument("--bucket", type=int, default=30, help="segundos por casilla de la linea de tiempo")
    ap.add_argument("--windows", type=int, default=4, help="trozos de 60 s por tema del catalogo")
    ap.add_argument("--thr-attune", type=float, default=0.70)
    ap.add_argument("--thr-hendu", type=float, default=0.62)
    ap.add_argument("--compare", type=Path, help="CSV de otro tracklist (Start,End,Artist,Title) para comparar")
    ap.add_argument("--reference", type=Path, help="CSV con tiempos exactos (de apple_ref.py) para puntuar todas las fuentes")
    ap.add_argument("--render-only", action="store_true", help="regenera el HTML desde data/<id>/result.json")
    a = ap.parse_args()

    if a.render_only:
        vid = a.video if len(a.video) == 11 else yt_info(a.video)["id"]
        result = json.loads((DATA / vid / "result.json").read_text())
        out = REPORTS / f"{vid}.html"
        out.write_text(render(result, load_compare(a.compare) if a.compare else None,
                              load_reference(a.reference) if a.reference else None))
        print(f"Informe: {out}")
        return

    info = yt_info(a.video)
    vid = info["id"]
    work = DATA / vid
    tracklist = parse_tracklist(info.get("description") or "")
    known = [t for t in tracklist if t["known"]]
    print(f"{info['title']} ({mmss(info['duration'])}) · {len(known)} temas en el tracklist")
    if not known:
        sys.exit("La descripcion no tiene tracklist 'mm:ss Artista - Titulo'.")

    pool = ThreadPoolExecutor(4)  # maximo ~4 peticiones simultaneas por equipo
    print("Descargando set y catalogo...")
    set_mp3 = pool.submit(yt_audio, vid, work / "set.mp3")
    catalog = build_catalog(known, ThreadPoolExecutor(6), a.windows, exclude={vid})
    set_mp3 = set_mp3.result()
    set_dur = duration(set_mp3)
    set_clips = [(s, clip(set_mp3, s, work / "clips" / f"set_{s:05d}.mp3")) for s in range(0, int(set_dur), 60)]
    for c in catalog:
        print(f"  {'ok' if c['yt_id'] else '--'}  {c['name']}  <-  {c.get('yt_title')}")

    jobs = [(p, preset) for c in catalog for p in c["clips"] for preset in PRESETS]
    jobs += [(p, preset) for _, p in set_clips for preset in PRESETS]
    print(f"Embeddings: {len(jobs)} llamadas a BMAT...")
    done = 0
    for _ in pool.map(lambda j: embeddings(*j), jobs):
        done += 1
        if done % 25 == 0:
            print(f"  {done}/{len(jobs)}", flush=True)

    # Catalogo: todos los frames de todos los trozos de cada tema
    names = [c["name"] for c in catalog if c["clips"]]
    cat = {preset: [np.concatenate([embeddings(p, preset)[1] for p in c["clips"]]) for c in catalog if c["clips"]]
           for preset in PRESETS}
    # Set: frames con su tiempo absoluto
    setf = {}
    for preset in PRESETS:
        ts, vs = [], []
        for s, p in set_clips:
            t, v = embeddings(p, preset)
            ts.append(t + s)  # t es relativo al trozo
            vs.append(v)
        setf[preset] = (np.concatenate(ts), np.concatenate(vs))

    # Para cada frame del set: similitud maxima con cada tema; luego media por casilla
    n_buckets = int(np.ceil(set_dur / a.bucket))
    score = {}
    for preset in PRESETS:
        t, v = setf[preset]
        per_track = np.stack([(v @ m.T).max(1) for m in cat[preset]], 1)  # frames x temas
        b = np.minimum((t // a.bucket).astype(int), n_buckets - 1)
        S = np.full((n_buckets, len(names)), np.nan, dtype=np.float32)
        for i in range(n_buckets):
            if (b == i).any():
                S[i] = per_track[b == i].mean(0)
        score[preset] = S

    def truth_at(sec):
        cur = None
        for r in tracklist:
            if r["start"] <= sec:
                cur = r
        return cur

    rows, hits, scored = [], 0, 0
    for i in range(n_buckets):
        sa, sh = score["attune"][i], score["hendu"][i]
        pred, how, conf = None, None, None
        if not np.isnan(sa).all() and np.nanmax(sa) >= a.thr_attune:
            k = int(np.nanargmax(sa)); pred, how, conf = names[k], "attune", float(sa[k])
        elif not np.isnan(sh).all() and np.nanmax(sh) >= a.thr_hendu:
            k = int(np.nanargmax(sh)); pred, how, conf = names[k], "hendu", float(sh[k])
        rows.append({"t": i * a.bucket, "pred": pred, "how": how, "conf": conf,
                     "best_attune": float(np.nanmax(sa)) if not np.isnan(sa).all() else None,
                     "best_hendu": float(np.nanmax(sh)) if not np.isnan(sh).all() else None})

    # Suavizado: una casilla aislada entre dos iguales toma su valor
    for i in range(1, len(rows) - 1):
        if rows[i - 1]["pred"] and rows[i - 1]["pred"] == rows[i + 1]["pred"] != rows[i]["pred"]:
            rows[i]["pred"], rows[i]["how"] = rows[i - 1]["pred"], "smooth"

    in_catalog = set(names)
    for r in rows:
        gt = truth_at(r["t"] + a.bucket / 2)
        r["truth"] = gt["name"] if gt else None
        r["truth_known"] = bool(gt and gt["known"] and gt["name"] in in_catalog)
        if r["truth_known"]:
            scored += 1
            hits += r["pred"] == r["truth"]
    acc = hits / scored if scored else 0.0
    false_pos = sum(1 for r in rows if r["pred"] and not r["truth_known"])

    # Tracklist detectado: tramos consecutivos con la misma prediccion
    segs = []
    for r in rows:
        if segs and segs[-1]["name"] == r["pred"]:
            segs[-1]["end"] = r["t"] + a.bucket
        else:
            segs.append({"name": r["pred"], "start": r["t"], "end": r["t"] + a.bucket})
    detected = [s for s in segs if s["name"] and s["end"] - s["start"] >= 2 * a.bucket]

    result = {"video": vid, "title": info["title"], "duration": set_dur, "bucket": a.bucket,
              "accuracy": acc, "scored_buckets": scored, "false_positive_buckets": false_pos,
              "catalog": [{k: c.get(k) for k in ("name", "start", "yt_id", "yt_title")} for c in catalog],
              "tracklist": tracklist, "detected": detected, "rows": rows,
              "params": vars(a)}
    work.mkdir(parents=True, exist_ok=True)
    (work / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str))
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"{vid}.html"
    out.write_text(render(result, load_compare(a.compare) if a.compare else None,
                          load_reference(a.reference) if a.reference else None))

    print(f"\nAcierto: {acc:.0%} de {scored} casillas de {a.bucket}s con tema en el catalogo · "
          f"{false_pos} casillas con prediccion donde no habia tema conocido")
    print("\nTracklist detectado:")
    for s in detected:
        print(f"  {mmss(s['start'])}  {s['name']}")
    print(f"\nInforme: {out}")


# ---------- informe HTML ----------

def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def load_compare(path):
    """Tracklist externo en CSV (columnas Start, End, Artist, Title; tiempos h:mm:ss)."""
    with open(path, newline="", encoding="utf-8") as f:
        return [{"start": secs(row["Start"]), "end": secs(row["End"]),
                 "artist": row["Artist"], "title": row["Title"],
                 "name": f"{row['Artist']} - {row['Title']}"} for row in csv.DictReader(f)]


def load_reference(path):
    """Tracklist con tiempos exactos en segundos del video (CSV de apple_ref.py)."""
    with open(path, newline="", encoding="utf-8") as f:
        return [{"start": float(row["Start"]), "end": float(row["End"]),
                 "name": f"{row['Artist']} - {row['Title']}" if row["Artist"] else row["Title"]}
                for row in csv.DictReader(f)]


def evaluate(ref, source, in_cat, knows=None, tol=30):
    """Puntua una fuente segundo a segundo contra la referencia.

    En los tol segundos a cada lado de un corte suenan los dos temas mezclados, asi que
    cualquiera de los dos cuenta como acierto. Las cifras se calculan solo sobre los
    segundos en que suena un tema del catalogo, igual para todas las fuentes. knows: temas
    que la fuente puede nombrar (nuestro catalogo); fuera de ellos, no nombrar nada es lo
    correcto y se pinta en blanco.
    """
    status, n = [], {"ok": 0, "id": 0, "bad": 0}
    for sec in range(int(ref[0]["start"]) + 1, int(ref[-1]["end"])):
        i = max(k for k, t in enumerate(ref) if t["start"] <= sec)
        cur = ref[i]
        ok = {cur["name"]}
        if i + 1 < len(ref) and ref[i + 1]["start"] - sec <= tol:
            ok.add(ref[i + 1]["name"])
        if i > 0 and sec - cur["start"] <= tol:
            ok.add(ref[i - 1]["name"])
        p = source(sec)
        st = "ok" if p in ok else ("bad" if p else "id")
        if st == "id" and knows is not None and cur["name"] not in knows:
            st = "none"
        status.append((sec, st))
        if cur["name"] in in_cat:
            n[st] += 1
    total = sum(n.values())
    return status, {k: v / total for k, v in n.items()}


def match_name(row, tracklist):
    """Nombre del tracklist que corresponde a una fila del CSV externo, o None."""
    title = norm(re.sub(r"\(.*?\)", "", row["title"]))
    artists = [norm(x) for x in re.split(r"[,&]| ft\.? | feat\.? ", row["artist"]) if len(norm(x)) > 2]
    for t in tracklist:
        if t.get("artist") and title and title in norm(t["title"]) and any(x in norm(t["artist"]) for x in artists):
            return t["name"]
    return None


def stats(r, ext=None):
    """Cifras del informe: lo que hay en el catalogo primero."""
    known = [x for x in r["rows"] if x["truth_known"]]
    in_cat = [c["name"] for c in r["catalog"] if c["yt_id"]]
    found = {x["truth"] for x in known if x["pred"] == x["truth"]}
    st = {"in_catalog": len(in_cat), "found": len([n for n in in_cat if n in found]),
          "time_acc": r["accuracy"], "err_id": sum(x["pred"] is None for x in known),
          "err_wrong": sum(x["pred"] is not None and x["pred"] != x["truth"] for x in known),
          "outside": sum(not x["truth_known"] for x in r["rows"]),
          "outside_id": sum(not x["truth_known"] and x["pred"] is None for x in r["rows"])}
    if ext is not None:
        st["ext_found"] = len({e["match"] for e in ext if e["match"]})
        st["ext_invented"] = sum(1 for e in ext if not e["match"])
        st["ext_total"] = len([t for t in r["tracklist"] if t["known"]])
    return st


def render(r, ext=None, ref=None):
    dur, b = r["duration"], r["bucket"]
    if ext is not None:
        for e in ext:
            e["match"] = match_name(e, r["tracklist"])
        for row in r["rows"]:
            mid = row["t"] + b / 2
            hit = next((e for e in ext if e["start"] <= mid < e["end"]), None)
            row["ext"] = (hit["match"] or hit["name"]) if hit else None
    st = stats(r, ext)
    in_cat = {c["name"] for c in r["catalog"] if c["yt_id"]}
    w = lambda secs_: f"{secs_ / dur * 100:.4f}%"

    def real_lane():
        """Tracklist real: un tramo por tema, tonos neutros y el titulo escrito encima."""
        tl = r["tracklist"]
        cells, k = [], 0
        first = tl[0]["start"] if tl else dur
        if first > 0:
            cells.append(f'<div class="seg gap" style="width:{w(first)}"></div>')
        for n, t in enumerate(tl):
            end = tl[n + 1]["start"] if n + 1 < len(tl) else dur
            cls = "seg " + (("a", "b")[k % 2] if t["name"] in in_cat else "out")
            k += t["name"] in in_cat
            label = re.sub(r"\s*\(.*?\)", "", t["title"] or "")
            cells.append(f'<div class="{cls}" style="width:{w(end - t["start"])}" '
                         f'title="{html.escape(mmss(t["start"]) + " · " + t["name"])}"><span>{html.escape(label)}</span></div>')
        return "".join(cells)

    def status_lane(key):
        """Una casilla por cada 30 s, coloreada por resultado: acierto, error o ID."""
        cells = []
        for row in r["rows"]:
            n = row.get(key)
            if row["truth_known"]:
                cls = "ok" if n == row["truth"] else ("id" if n is None else "bad")
            else:
                cls = "none" if n is None else "bad"
            tip = f"{mmss(row['t'])} · {n or 'ID'}"
            if key == "pred" and row["conf"]:
                tip += f" ({row['how']} {row['conf']:.2f})"
            cells.append(f'<div class="c {cls}" style="width:{w(b)}" title="{html.escape(tip)}"></div>')
        return "".join(cells)

    def run_lane(status):
        """Tramos consecutivos con el mismo resultado, a resolucion de 1 s."""
        segs = []
        for sec, st_ in status:
            if segs and segs[-1][1] == st_:
                segs[-1][2] = sec + 1
            else:
                segs.append([sec, st_, sec + 1])
        lead = f'<div class="c none" style="width:{w(segs[0][0])}"></div>' if segs else ""
        return lead + "".join(f'<div class="c {k}" style="width:{w(e - s)}" title="{mmss(s)}–{mmss(e)}"></div>'
                              for s, k, e in segs)

    lanes, score_rows = "", ""
    if ref is not None:
        rows_at = lambda sec: r["rows"][min(int(sec // b), len(r["rows"]) - 1)]["pred"]
        desc = [t for t in r["tracklist"] if not t.get("marker")]
        desc_at = lambda sec: max((t for t in desc if t["start"] <= sec), key=lambda t: t["start"])["name"]
        sources = [("Nuestra herramienta", rows_at, in_cat), ("Descripcion de YouTube", desc_at, None)]
        if ext is not None:
            ext_at = lambda sec: next(((e["match"] or e["name"]) for e in ext if e["start"] <= sec < e["end"]), None)
            sources.append(("Identificador automatico (CSV)", ext_at, None))
        for label, fn, knows in sources:
            status, sc = evaluate(ref, fn, in_cat, knows)
            if label == sources[0][0]:
                st["time_acc"] = sc["ok"]
            lanes += f'<div class="label">{label} · {sc["ok"]:.0%}</div><div class="lane">{run_lane(status)}</div>'
            score_rows += (f'<tr><td>{label}</td><td><b>{sc["ok"]:.0%}</b></td>'
                           f'<td>{sc["id"] + sc.get("none", 0):.0%}</td><td>{sc["bad"]:.0%}</td></tr>')
        r = {**r, "tracklist": [{"start": t["start"], "name": t["name"], "known": True,
                                 "title": t["name"].split(" - ", 1)[-1]} for t in ref]
                         + [{"start": ref[-1]["end"], "name": "fin del mix", "title": "fin del mix", "known": False}]}
    else:
        lanes = f'<div class="label">Nuestra herramienta</div><div class="lane">{status_lane("pred")}</div>'
        if ext is not None:
            lanes += (f'<div class="label">Tracklist externo (CSV) · {st["ext_found"]}/{st["ext_total"]} temas</div>'
                      f'<div class="lane">{status_lane("ext")}</div>')
    real_label = ("Referencia: album oficial (Apple Music), cortes exactos" if ref is not None
                  else "Tracklist publicado (descripcion del video)")
    score_table = (f'<h3>Contra la referencia</h3><table><tr class="muted"><td></td><td>acierto</td>'
                   f'<td>sin respuesta</td><td>error</td></tr>{score_rows}</table>'
                   f'<p class="muted">Segundo a segundo, solo donde suena un tema del catalogo. En los 30 s a cada '
                   f'lado de un corte suenan dos temas mezclados y cualquiera de los dos cuenta como acierto.</p>'
                   ) if ref is not None else ""
    ticks = "".join(f'<span style="left:{m * 60 / dur * 100:.3f}%">{mmss(m * 60)}</span>'
                    for m in range(0, int(dur // 60) + 1, 10))
    det = "".join(f"<tr><td>{mmss(s['start'])}</td><td>{html.escape(s['name'])}</td></tr>" for s in r["detected"])
    return f"""<!doctype html><meta charset="utf-8"><title>Track ID · {html.escape(r['title'])}</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;margin:0;background:#f5f4f4;color:#1d1c1c}}
.strip{{height:7px;background:linear-gradient(90deg,#395fff,#9d3abb,#ff456d,#f9c433,#2ee78d,#1fcfed)}}
main{{max-width:1200px;margin:0 auto;padding:28px}} h1{{font-weight:500;margin:0 0 4px}}
.kpi{{display:flex;gap:16px;margin:20px 0}} .kpi div{{background:#fff;border-radius:14px;padding:14px 20px}}
.kpi b{{display:block;font-size:30px;font-weight:600}}
.lane{{display:flex;height:30px;border-radius:8px;overflow:hidden;background:#fff}}
.lane.real{{height:44px}} .c{{height:100%}}
.ok{{background:#2ee78d}} .bad{{background:#ff456d}} .id{{background:#bdbbbb}} .none{{background:#fff}}
.seg{{height:100%;display:flex;align-items:center;overflow:hidden;border-right:1px solid #fff}}
.seg span{{font-size:11px;line-height:1.1;padding:0 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.seg.a{{background:#dcdada}} .seg.b{{background:#c4c2c2}} .seg.out{{background:#fff;color:#888;font-style:italic}} .seg.gap{{background:#fff}}
.label{{font-size:12px;text-transform:uppercase;letter-spacing:.08em;margin:14px 0 4px}}
.legend{{display:flex;gap:20px;font-size:13px;margin:18px 0 0}} .legend i{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
.ticks{{position:relative;height:18px;font-size:11px;color:#666}} .ticks span{{position:absolute;transform:translateX(-50%)}}
table{{border-collapse:collapse;background:#fff;border-radius:14px}} td{{padding:5px 14px}} .muted{{color:#666}}
</style><div class="strip"></div><main>
<h1>Track ID para techno</h1>
<div class="muted">{html.escape(r['title'])} · {mmss(dur)} · embeddings BMAT (attune + hendu) contra un catalogo propio</div>
<div class="kpi"><div><b>{st['found']}/{st['in_catalog']}</b>temas del catalogo reconocidos en el set</div>
<div><b>{st['time_acc']:.0%}</b>del tiempo en que suenan, bien identificados{" (±30 s en los cambios)" if ref is not None else ""}</div></div>
<div class="legend"><span><i class="ok"></i>acierto</span><span><i class="bad"></i>tema equivocado</span>
<span><i class="id"></i>"ID" (no se atreve)</span><span class="muted">blanco: tema fuera del catalogo, bien marcado como ID</span></div>
<div class="label">{real_label}</div><div class="lane real">{real_lane()}</div>
{lanes}
<div class="ticks">{ticks}</div>
{score_table}
<h3>Tracklist detectado</h3><table>{det}</table>
<p class="muted">Casillas de {b} s · umbrales: attune ≥ {r['params']['thr_attune']}, hendu ≥ {r['params']['thr_hendu']}.
{"" if ref is not None else f"Fallos: {st['err_id']} casillas \"ID\" y {st['err_wrong']} con el tema vecino, casi todas en transiciones."}</p>
</main>"""


if __name__ == "__main__":
    main()
