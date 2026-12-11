"""Estructura y rasgos musicales de un audio, con Essentia.

analyze(path) divide la cancion en secciones (intro, estrofa, estribillo... sin nombre:
A, B, C segun se parezcan entre si) y describe cada una con:

- armonia:  cromagrama HPCP medio (12 notas) y tonalidad
- melodia:  la voz principal (PredominantPitchMelodia) como histograma de notas y de intervalos
- ritmo:    tempo local y densidad de ataques
- timbre:   MFCC medios
- genero:   400 estilos de Discogs (modelo Discogs-EffNet de Essentia)

Las secciones salen de la curva de novedad de Foote sobre la matriz de autosimilitud
(timbre + armonia); SBic de Essentia daba muy pocos cortes en canciones reales.
El resultado se guarda en .cache/essentia/: analizar una cancion tarda unos segundos.
"""
import json
import logging
import threading
from pathlib import Path

import numpy as np
import requests

from .config import CACHE

log = logging.getLogger(__name__)

VERSION = 2  # subir si cambian los rasgos: invalida la cache
SR = 44100
FRAME, HOP = 4096, 2048
BLOCK = 0.5               # segundos: resolucion de la segmentacion
KERNEL = 8.0              # segundos a cada lado del corte que mira la curva de novedad
MIN_SECTION = 10.0        # una seccion mas corta se une a la vecina
MAX_SECTIONS = 14
SAME_LABEL = 0.60         # dos secciones con esta similitud (0-1) llevan la misma letra
SEQ_FRAMES = 5            # la secuencia de armonia y melodia va en pasos de 5 fotogramas (~0,23 s)

MODELS = CACHE / "models"
MODEL_URL = "https://essentia.upf.edu/models"
EFFNET = "discogs-effnet-bs64-1.pb"
GENRE = "genre_discogs400-discogs-effnet-1"
KEYS = ["A", "Bb", "B", "C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab"]  # HPCP empieza en La (440 Hz)

_lock = threading.Lock()  # Essentia + TensorFlow: un analisis a la vez
_es = None
_genre_models = None


def _essentia():
    global _es
    if _es is None:
        import essentia
        import essentia.standard as es
        essentia.log.infoActive = False
        essentia.log.warningActive = False
        _es = es
    return _es


def _model(name: str) -> Path:
    """Descarga el modelo de Essentia la primera vez (~20 MB en total)."""
    path = MODELS / name
    if not path.exists():
        folder = "feature-extractors/discogs-effnet" if name.startswith("discogs-effnet") else "classification-heads/genre_discogs400"
        log.info("Descargando el modelo %s", name)
        r = requests.get(f"{MODEL_URL}/{folder}/{name}", timeout=120)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".part").write_bytes(r.content)
        path.with_suffix(".part").replace(path)
    return path


def _genres():
    global _genre_models
    if _genre_models is None:
        es = _essentia()
        meta = json.loads(_model(f"{GENRE}.json").read_text(encoding="utf-8"))
        embed = es.TensorflowPredictEffnetDiscogs(graphFilename=str(_model(EFFNET)), output="PartitionedCall:1")
        head = es.TensorflowPredict2D(graphFilename=str(_model(f"{GENRE}.pb")),
                                      input="serving_default_model_Placeholder", output="PartitionedCall:0")
        _genre_models = (embed, head, meta["classes"])
    return _genre_models


# ── Rasgos por fotograma ─────────────────────────────────────────────────────

def _frames(audio: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """MFCC (13), HPCP (12) y energia (dB) cada HOP muestras."""
    es = _essentia()
    window, spectrum = es.Windowing(type="blackmanharris62"), es.Spectrum(size=FRAME)
    mfcc = es.MFCC(numberCoefficients=13, inputSize=FRAME // 2 + 1)
    peaks = es.SpectralPeaks(orderBy="magnitude", magnitudeThreshold=1e-5, minFrequency=40, maxFrequency=5000, maxPeaks=60)
    hpcp = es.HPCP(size=12, referenceFrequency=440, nonLinear=False, normalized="unitMax")
    rms = es.RMS()
    M, C, E = [], [], []
    for frame in es.FrameGenerator(audio, frameSize=FRAME, hopSize=HOP, startFromZero=True):
        spec = spectrum(window(frame))
        M.append(mfcc(spec)[1])
        C.append(hpcp(*peaks(spec)))
        E.append(20 * np.log10(rms(frame) + 1e-9))
    return np.array(M), np.array(C), np.array(E)


def _melody(audio: np.ndarray) -> tuple[np.ndarray, float]:
    """Frecuencia de la voz principal (Hz, 0 = sin melodia) y el salto entre valores en segundos."""
    es = _essentia()
    hop = 256
    pitch, _ = es.PredominantPitchMelodia(frameSize=2048, hopSize=hop, sampleRate=SR)(es.EqualLoudness()(audio))
    return np.asarray(pitch), hop / SR


def _rhythm(audio: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    es = _essentia()
    bpm, beats, *_ = es.RhythmExtractor2013(method="degara")(audio)
    onsets, _ = es.OnsetRate()(audio)
    return float(bpm), np.asarray(beats), np.asarray(onsets)


def _genre_track(path: Path) -> tuple[np.ndarray, float, list[str]]:
    """Activaciones de los 400 generos por parche de ~2 s (un parche cada ~1 s)."""
    es = _essentia()
    embed, head, classes = _genres()
    audio16 = es.MonoLoader(filename=str(path), sampleRate=16000, resampleQuality=4)()
    activations = head(embed(audio16))
    return np.asarray(activations), 62 * 256 / 16000, classes


# ── Segmentacion ─────────────────────────────────────────────────────────────

def _blocks(features: np.ndarray, per_block: int) -> np.ndarray:
    n = len(features) // per_block
    return features[: n * per_block].reshape(n, per_block, -1).mean(1)


def _unit(rows: np.ndarray) -> np.ndarray:
    return rows / (np.linalg.norm(rows, axis=-1, keepdims=True) + 1e-9)


def _novelty(S: np.ndarray, half: int) -> np.ndarray:
    """Curva de novedad de Foote: kernel en tablero de ajedrez sobre la diagonal."""
    taper = np.outer(np.hanning(2 * half), np.hanning(2 * half))
    sign = np.ones((2 * half, 2 * half))
    sign[:half, half:] = sign[half:, :half] = -1
    kernel = taper * sign
    padded = np.pad(S, half, mode="edge")
    curve = np.array([(padded[i:i + 2 * half, i:i + 2 * half] * kernel).sum() for i in range(len(S))])
    curve = np.maximum(curve, 0)
    return curve / (curve.max() + 1e-9)


def _boundaries(M: np.ndarray, C: np.ndarray, duration: float) -> list[float]:
    per_block = max(1, round(BLOCK * SR / HOP))
    block_s = per_block * HOP / SR
    feats = np.hstack([_blocks(M[:, 1:], per_block), 3 * _blocks(C, per_block)])
    feats = _unit((feats - feats.mean(0)) / (feats.std(0) + 1e-9))
    curve = _novelty(feats @ feats.T, max(2, round(KERNEL / 2 / block_s)))
    min_gap = round(MIN_SECTION / block_s)
    candidates = [i for i in range(1, len(curve) - 1) if curve[i] >= curve[i - 1] and curve[i] > curve[i + 1] and curve[i] > 0.1]
    chosen: list[int] = []
    for i in sorted(candidates, key=lambda i: -curve[i]):
        if len(chosen) >= MAX_SECTIONS - 1:
            break
        if i * block_s >= MIN_SECTION and duration - i * block_s >= MIN_SECTION and all(abs(i - j) >= min_gap for j in chosen):
            chosen.append(i)
    return [0.0, *sorted(round(i * block_s, 1) for i in chosen), round(duration, 1)]


# ── Rasgos por seccion ───────────────────────────────────────────────────────

def _span(times_step: float, start: float, end: float, n: int) -> slice:
    return slice(min(n, int(start / times_step)), max(min(n, int(end / times_step)), min(n, int(start / times_step)) + 1))


def _melody_profile(pitch: np.ndarray) -> dict:
    """Histograma de notas (12) e intervalos entre notas (-7..+7 semitonos) de la voz principal."""
    voiced = pitch[pitch > 0]
    ratio = len(voiced) / max(1, len(pitch))
    if len(voiced) < 50:
        return {"voiced": round(ratio, 3), "notes": None, "intervals": None}
    semis = np.round(12 * np.log2(voiced / 440.0)).astype(int)   # 0 = La
    notes = np.bincount(semis % 12, minlength=12).astype(float)
    # Notas: se quedan los cambios de nota que duran (evita el temblor del vibrato).
    changes = semis[np.r_[True, semis[1:] != semis[:-1]]]
    steps = np.diff(changes)
    steps = steps[(np.abs(steps) <= 7) & (steps != 0)]
    intervals = np.bincount(steps + 7, minlength=15).astype(float)
    return {"voiced": round(ratio, 3), "notes": _round(notes / notes.sum()),
            "intervals": _round(intervals / intervals.sum()) if intervals.sum() else None}


def _round(values, digits: int = 4) -> list[float]:
    return [round(float(v), digits) for v in values]


def _key(chroma: np.ndarray) -> dict:
    key, scale, strength, _ = _essentia().Key(profileType="edma", pcpSize=12)(chroma.astype(np.float32))
    return {"key": key, "scale": scale, "strength": round(float(strength), 3)}


def _sequences(C: np.ndarray, pitch: np.ndarray, pitch_step: float) -> dict:
    """Armonia y melodia como secuencias de vectores de 12 notas, un paso cada ~0,23 s.

    Es lo que se alinea con DTW para comparar secciones: el orden de los acordes y de las
    notas importa, no solo cuales suenan.
    """
    chroma = _unit(_blocks(C, SEQ_FRAMES))
    step = SEQ_FRAMES * HOP / SR
    per = max(1, round(step / pitch_step))
    melody = np.zeros_like(chroma)
    for i in range(len(chroma)):
        voiced = pitch[i * per:(i + 1) * per]
        voiced = voiced[voiced > 0]
        if len(voiced) >= per // 3:  # al menos un tercio del paso con voz
            notes = np.round(12 * np.log2(voiced / 440.0)).astype(int) % 12
            melody[i] = np.bincount(notes, minlength=12) / len(notes)
    return {"step": round(step, 5), "chroma": [_round(v, 3) for v in chroma], "melody": [_round(v, 3) for v in melody]}


def _letters(result: dict) -> None:
    """A, B, C...: secciones que se parecen entre si (armonia y melodia alineadas) comparten letra."""
    from .similarity import self_similarity
    S = self_similarity(result)
    labels: list[int] = []
    for i in range(len(S)):
        best = max(range(i), key=lambda j: S[i][j], default=None)
        labels.append(labels[best] if best is not None and S[i][best] >= SAME_LABEL else max(labels, default=-1) + 1)
    for s, n in zip(result["sections"], labels):
        s["label"] = chr(ord("A") + n) if n < 26 else f"S{n}"


def analyze(path: Path, key: str) -> dict:
    """Secciones y rasgos de un audio. `key` identifica el audio en la cache (p. ej. el id de YouTube)."""
    cached = CACHE / "essentia" / f"{key}.v{VERSION}.json"
    if cached.exists():
        result = json.loads(cached.read_text(encoding="utf-8"))
        _letters(result)  # barato: se recalcula para que siga a la calibracion actual
        return result

    with _lock:
        es = _essentia()
        audio = es.MonoLoader(filename=str(path), sampleRate=SR)()
        duration = len(audio) / SR
        M, C, E = _frames(audio)
        pitch, pitch_step = _melody(audio)
        bpm, beats, onsets = _rhythm(audio)
        try:
            genres, genre_step, classes = _genre_track(path)
        except Exception:  # sin modelo de genero se compara igual, sin esa dimension
            log.exception("Genero no disponible")
            genres, genre_step, classes = None, 1.0, []

    frame_step = HOP / SR
    bounds = _boundaries(M, C, duration)
    sections = []
    for start, end in zip(bounds[:-1], bounds[1:]):
        fr = _span(frame_step, start, end, len(M))
        chroma = C[fr].mean(0)
        chroma = chroma / (chroma.max() + 1e-9)
        local_beats = beats[(beats >= start) & (beats < end)]
        section = {
            "start": start, "end": end,
            "chroma": _round(chroma),
            **_key(chroma),
            "mfcc": _round(M[fr, 1:].mean(0), 2),
            "loudness": round(float(np.median(E[fr])), 1),
            "melody": _melody_profile(pitch[_span(pitch_step, start, end, len(pitch))]),
            "bpm": round(60 / float(np.median(np.diff(local_beats))), 1) if len(local_beats) > 3 else round(bpm, 1),
            "onset_rate": round(float(((onsets >= start) & (onsets < end)).sum() / (end - start)), 2),
            "genre": None,
        }
        if genres is not None and len(genres):
            g = genres[_span(genre_step, start, end, len(genres))].mean(0)
            section["genre"] = _round(g)
        sections.append(section)

    whole_chroma = C.mean(0) / (C.mean(0).max() + 1e-9)
    result = {
        "version": VERSION,
        "duration": round(duration, 1),
        "bpm": round(bpm, 1),
        **_key(whole_chroma),
        "chroma": _round(whole_chroma),
        "genres": _top_genres(genres.mean(0), classes) if genres is not None and len(genres) else [],
        "genre_mean": _round(genres.mean(0)) if genres is not None and len(genres) else None,
        "seq": _sequences(C, pitch, pitch_step),
        "sections": sections,
    }
    for s in sections:
        s["genres"] = _top_genres(np.array(s["genre"]), classes, 3) if s["genre"] else []
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    _letters(result)
    return result


def _top_genres(activations: np.ndarray, classes: list[str], n: int = 5) -> list[dict]:
    """«Rock---Psychedelic Rock» → {"genre": "Rock", "style": "Psychedelic Rock", "score": 0.42}"""
    order = np.argsort(-activations)[:n]
    out = []
    for i in order:
        genre, _, style = classes[i].partition("---")
        out.append({"genre": genre, "style": style or genre, "score": round(float(activations[i]), 3)})
    return out
