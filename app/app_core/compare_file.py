"""Writing `.compare.json` files from outside the app (experiment scripts), and
reading and writing the WAV files they point to. Only numpy and the standard
library: `from app_core.compare_file import write_compare` works without VTL,
OpenJTalk or the rest of the app (`app_core/__init__.py` imports nothing).

A condition is one of two kinds:

- a speaker: `{"id", "speaker": path, "settings": {...}}`, spoken by the app;
- an audio file per sentence: `{"id", "kind": "audio", "name", "files": {sentence id: path}}`,
  for recordings, corpora and experiment outputs a speaker file cannot express.
  The app plays them and measures them (display only); it synthesizes nothing.

Paths in the file are relative to it.
"""

from __future__ import annotations

import io
import json
import os
import wave
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GROUPS = ("read", "talk")


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Mono float samples in [-1, 1] and the sampling rate, from a PCM WAV
    (8, 16, 24 or 32 bit; channels are averaged)."""
    with wave.open(str(path), "rb") as w:
        n, ch, width, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float64) - 128) / 128
    elif width == 2:
        x = np.frombuffer(raw, "<i2") / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)
    elif width == 4:
        x = np.frombuffer(raw, "<i4") / float(1 << 31)
    else:
        raise ValueError(f"{path}: {8 * width}-bit samples are not read")
    x = np.asarray(x, np.float64)
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(1)
    return x, sr


def wav_bytes(x: np.ndarray, sr: int) -> bytes:
    """16-bit mono WAV of `x` (clipped to [-1, 1], not rescaled)."""
    pcm = np.round(np.clip(np.asarray(x, np.float64), -1, 1) * 32767).astype("<i2")
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return b.getvalue()


def write_wav(path: str | Path, x: np.ndarray, sr: int) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(wav_bytes(x, sr))
    return p


def _sentences(items: Iterable) -> list[dict]:
    """Sentences as given (a text, (group, text) or a dict), with ids r1, r2, ...
    and t1, t2, ... where none is given."""
    out: list[dict] = []
    for it in items:
        if isinstance(it, str):
            s = {"group": "read", "text": it}
        elif isinstance(it, Mapping):
            s = {"group": "read"} | dict(it)
        else:
            g, text = it
            s = {"group": g, "text": text}
        if s["group"] not in GROUPS:
            raise ValueError(f"group is one of {GROUPS}, not {s['group']!r}")
        out.append(s)
    taken = {s["id"] for s in out if s.get("id")}
    n: dict[str, int] = {}
    for s in out:
        if not s.get("id"):
            g = s["group"][0]
            while True:
                n[g] = n.get(g, 0) + 1
                if f"{g}{n[g]}" not in taken:
                    break
            s["id"] = f"{g}{n[g]}"
            taken.add(s["id"])
    return [{"id": s["id"], "group": s["group"], "text": s["text"]} for s in out]


def _rel(p: str | Path, base: Path) -> str:
    try:
        return os.path.relpath(Path(p).expanduser().resolve(), base)
    except ValueError:  # another drive
        return str(Path(p).expanduser().resolve())


def write_compare(path: str | Path, sentences: Iterable, conditions: Iterable[Mapping[str, Any]]) -> Path:
    """Write a `.compare.json` the app opens (no rounds yet).

    sentences: texts, (group, text) pairs or {"id"?, "group"?, "text"} (group "read" or "talk").
    conditions, each one of:
      {"speaker": path, "settings"?: {f0, rate, mean, range}}           spoken by the app
      {"name": str, "files": {sentence id: path} | [path per sentence]}  audio files
      {"name": str, "audio": {sentence id: (samples, rate)} | [...]}     written as WAVs
                                                                         next to the file
    An "id" may be given (else A, B, C, ...). Returns the path written."""
    p = Path(path)
    if not p.name.endswith(".compare.json"):
        raise ValueError("the file name ends with .compare.json")
    base = p.resolve().parent
    sents = _sentences(sentences)
    sids = [s["id"] for s in sents]
    conds: list[dict] = []
    free = iter(L for L in LETTERS)
    given = {c.get("id") for c in conditions if isinstance(c, Mapping)}
    for c in conditions:
        cid = c.get("id") or next(L for L in free if L not in given)
        if "speaker" in c:
            conds.append({"id": cid, "speaker": _rel(c["speaker"], base), "settings": dict(c.get("settings") or {})})
            continue
        if "files" in c:
            src = c["files"]
            files = dict(zip(sids, src)) if not isinstance(src, Mapping) else dict(src)
        elif "audio" in c:
            src = c["audio"]
            src = dict(zip(sids, src)) if not isinstance(src, Mapping) else dict(src)
            folder = base / (p.name.removesuffix(".compare.json") + ".audio") / cid
            files = {sid: write_wav(folder / f"{sid}.wav", x, sr) for sid, (x, sr) in src.items()}
        else:
            raise ValueError(f"condition {cid}: give 'speaker', 'files' or 'audio'")
        unknown = set(files) - set(sids)
        if unknown:
            raise ValueError(f"condition {cid}: no sentence {sorted(unknown)}")
        conds.append({"id": cid, "kind": "audio", "name": str(c.get("name") or cid),
                      "files": {sid: _rel(f, base) for sid, f in files.items()}})
    if len({c["id"] for c in conds}) != len(conds):
        raise ValueError("condition ids repeat")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"kind": "compare", "version": 1, "app": "write_compare", "sentences": sents,
                             "conditions": conds, "rounds": []}, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")
    return p
