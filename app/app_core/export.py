"""Writing sounds to WAV files: a talk's sentence (or all of them, one file each) and
an open gestural score, synthesized as they are now.

The samples are VTL's own, not normalized: the level is VTL's output (`gain` "vtl",
peaks near 0.1-0.3) or the level the app plays (`gain` "played", x SCORE_GAIN;
samples past full scale are clipped and counted, never scaled). The rate is 48 kHz
(VTL's own) or 44.1 kHz (resampled); 16-bit mono.

Paths: relative to the document's folder, ".wav" added when missing. A write is
refused when the file or a folder on its way names a protected file (hand-made,
`*intuition*`, recordings: `project.PROTECTED`) or the JVS corpus, so a synthesized
sound is never put in their place or among them; and when a file exists, unless
`overwrite`.
"""

from __future__ import annotations

import io
import math
import wave
from math import gcd
from pathlib import Path

import numpy as np

from .project import PROTECTED, Project

RATES = {"48000": 48000, "44100": 44100}
GAINS = ("vtl", "played")


def resolve(project: Project, doc: str, path: str) -> Path:
    p = Path(str(path).strip()).expanduser()
    if not str(path).strip():
        raise ValueError("no path to write to")
    if not p.is_absolute():
        d = project.doc(doc)
        p = (Path(d.path).parent if getattr(d, "path", None) else Path.cwd()) / p
    if p.suffix.lower() != ".wav":
        p = p.with_name(p.name + ".wav")
    return p


def refusal(p: Path) -> str | None:
    """"protected" for a path that names a protected file or folder or the JVS corpus."""
    parts = [p.stem] + list(p.resolve().parent.parts)
    if any(PROTECTED.search(x) for x in parts) or any("jvs" in x.lower() for x in parts):
        return "protected"
    return None


def targets(project: Project, req: dict) -> list[tuple[dict, Path]]:
    """(the request `ScoreWork.inputs` takes, the file) for each sound to write."""
    if req.get("talk"):
        tid = req["talk"]
        base = resolve(project, tid, req["path"])
        if req.get("sentence"):
            return [({"talk": tid, "sentence": req["sentence"]}, base)]
        order = [i for i in project.talks[tid].order if project.talks[tid].sentences[i].get("text", "").strip()]
        if not order:
            raise ValueError("no sentence to write")
        return [({"talk": tid, "sentence": sid}, base.with_name(f"{base.stem}-{n:02d}.wav"))
                for n, sid in enumerate(order, 1)]
    return [({"score": req["score"], "speaker": req["speaker"]}, resolve(project, req["score"], req["path"]))]


def pcm16(x: np.ndarray, sr: int) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.round(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def level(x: np.ndarray) -> dict:
    def db(v: float) -> float | None:
        return round(20 * math.log10(v), 2) if v > 0 else None
    return {"rms_db": db(float(np.sqrt(np.mean(x ** 2)))) if len(x) else None,
            "peak_db": db(float(np.max(np.abs(x)))) if len(x) else None}


def render(project: Project, inputs_req: dict, rate: str, gain: str) -> tuple[np.ndarray, int]:
    from scipy.signal import resample_poly

    from .server import SCORE, SCORE_GAIN, ScoreWork
    from .vtl import backend
    sp, text, duration, _ = ScoreWork.inputs(project, inputs_req)
    with SCORE.synth:  # one synthesis at a time, with the screen's
        x, sr = backend().score_audio(sp, text, duration)
    x = np.asarray(x, float) * (SCORE_GAIN if gain == "played" else 1.0)
    to = RATES[rate]
    if to != sr:
        g = gcd(int(to), int(sr))
        x = resample_poly(x, int(to) // g, int(sr) // g)
        sr = int(to)
    return x, sr


def export_wav(project: Project, req: dict) -> dict:
    """{"ok": True, "files": [{path, duration, rate, rms_db, peak_db, clipped}]} or
    {"ok": False, "reason": "protected" | "exists", "paths": [...]}; nothing is
    written unless every file may be."""
    rate, gain = str(req.get("rate") or "48000"), str(req.get("gain") or "vtl")
    if rate not in RATES:
        raise ValueError(f"rate is one of {list(RATES)}, not {rate!r}")
    if gain not in GAINS:
        raise ValueError(f"gain is one of {GAINS}, not {gain!r}")
    ts = targets(project, req)
    bad = [str(p) for _, p in ts if refusal(p)]
    if bad:
        return {"ok": False, "reason": "protected", "paths": bad}
    there = [str(p) for _, p in ts if p.exists()]
    if there and not req.get("overwrite"):
        return {"ok": False, "reason": "exists", "paths": there}
    files = []
    for r, p in ts:
        x, sr = render(project, r, rate, gain)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pcm16(x, sr))
        files.append({"path": str(p), "duration": round(len(x) / sr, 4), "rate": sr,
                      "clipped": int(np.sum(np.abs(x) > 1.0))} | level(x))
    return {"ok": True, "files": files}
