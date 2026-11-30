"""Features of a source, measured once and cached by the source and the settings.
View data: never part of the history.

| feature    | what                                                         | per          |
|------------|--------------------------------------------------------------|--------------|
| `f0`       | F0 [Hz], 0 unvoiced (Harvest)                                 | STEP frame   |
| `level`    | RMS level [dB] re the loudest frame (30 ms window)            | STEP frame   |
| `mel`      | log-mel cepstra for alignment (16 coefficients and deltas)    | ALIGN_STEP   |
| `flow`     | IAIF: H1-H2 of the flow derivative [dB], and the flow itself  | STEP frame   |
| `segments` | the source cut into a sentence's segments (needs a target)    | segment      |

`segments` aligns the source to the target sentence spoken by its speaker as it
is generated without length and pitch edits (DTW on the cepstra); corpus labels,
when there are any, are shown but not yet used for it (design note, §6).
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections import OrderedDict
from typing import Any, Callable

import numpy as np
from scipy.fft import dct
from scipy.signal import resample_poly

from .. import speak
from . import iaif as _iaif
from .sources import Source

STEP = 0.005        # s, the frame of f0, level and flow
ALIGN_STEP = 0.01   # s, the frame of the alignment
ALIGN_FS = 16000
NAMES = ("f0", "level", "mel", "flow", "segments")


class FeatureCache:
    def __init__(self, size: int = 96):
        self.size = size
        self.items: OrderedDict[str, Any] = OrderedDict()
        self.lock = threading.Lock()
        self.busy: dict[str, threading.Lock] = {}

    def get(self, key: str, make: Callable[[], Any]) -> Any:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
            lk = self.busy.setdefault(key, threading.Lock())
        with lk:  # two asking at once: measured once
            with self.lock:
                if key in self.items:
                    return self.items[key]
            v = make()
            with self.lock:
                self.items[key] = v
                while len(self.items) > self.size:
                    self.items.popitem(last=False)
                self.busy.pop(key, None)
            return v

    def __contains__(self, key: str) -> bool:
        return key in self.items

    def clear(self) -> None:
        with self.lock:
            self.items.clear()


CACHE = FeatureCache()


def _key(name: str, src: Source, settings: Any = None) -> str:
    h = hashlib.sha256(json.dumps(settings, sort_keys=True, ensure_ascii=False, default=str).encode())
    return f"{name}:{src.key}:{h.hexdigest()[:20]}"


# ---------------------------------------------------------------------------


def f0(src: Source) -> np.ndarray:
    def make():
        from ..compare import f0_track
        return f0_track(src.x, src.sr, STEP)
    return CACHE.get(_key("f0", src), make)


def level(src: Source) -> np.ndarray:
    def make():
        hop, win = int(src.sr * STEP), int(src.sr * 0.03)
        n = int(len(src.x) / hop) + 1
        p = np.pad(src.x, (win // 2, win))
        e = np.array([np.sqrt(np.mean(p[i * hop:i * hop + win] ** 2)) for i in range(n)])
        db = 20 * np.log10(e + 1e-12)
        return np.maximum(db - db.max(), -60.0) if n else db
    return CACHE.get(_key("level", src), make)


def _to16(x: np.ndarray, sr: int) -> np.ndarray:
    return resample_poly(np.asarray(x, np.float64), ALIGN_FS, sr) if sr != ALIGN_FS else np.asarray(x, np.float64)


def _mel_matrix(n=40, lo=60.0, hi=7600.0, nfft=512):
    mel = lambda f: 2595 * np.log10(1 + f / 700)  # noqa: E731
    inv = lambda m: 700 * (10 ** (m / 2595) - 1)  # noqa: E731
    c = inv(np.linspace(mel(lo), mel(hi), n + 2))
    f = np.arange(nfft // 2 + 1) * ALIGN_FS / nfft
    m = np.array([np.clip(np.minimum((f - c[i]) / (c[i + 1] - c[i]), (c[i + 2] - f) / (c[i + 2] - c[i + 1])), 0, None)
                  for i in range(n)])
    return m / m.sum(1, keepdims=True)


MEL = _mel_matrix()


def logmel(x: np.ndarray, sr: int) -> np.ndarray:
    """dB in 40 mel bands, frames of ALIGN_STEP (25 ms window), 70 dB below the top at most."""
    y = _to16(x, sr)
    hop, win, nfft = int(ALIGN_FS * ALIGN_STEP), int(ALIGN_FS * 0.025), 512
    n = max(1, int(len(y) / hop))
    p = np.pad(y, (win // 2, win))
    w = np.hanning(win)
    fr = np.stack([p[i * hop:i * hop + win] * w for i in range(n)])
    sp = np.abs(np.fft.rfft(fr, nfft)) ** 2
    with np.errstate(all="ignore"):  # numpy 2.2 with Accelerate warns spuriously in matmul
        m = 10 * np.log10(sp @ MEL.T + 1e-12)
    return np.maximum(m, m.max() - 70)


def cepstra(m: np.ndarray) -> np.ndarray:
    """Alignment features of a log-mel: 16 cepstra and their deltas, each normalized."""
    c = dct(m, norm="ortho", axis=1)[:, :16]
    d = np.gradient(c, axis=0) * 3
    z = lambda a: (a - a.mean(0)) / (a.std(0) + 1e-9)  # noqa: E731
    w = np.array([1.5] + [1.0] * 8 + [.6] * 7)
    return np.hstack([z(c) * w, .6 * z(d) * w])


def mel(src: Source) -> np.ndarray:
    return CACHE.get(_key("mel", src), lambda: logmel(src.x, src.sr))


def flow(src: Source) -> dict:
    def make():
        return _iaif.flow_track(src.x, src.sr, f0(src), STEP)
    return CACHE.get(_key("flow", src), make)


# ---------------------------------------------------------------------------
# alignment


def dtw(a: np.ndarray, b: np.ndarray, band: float = 0.25) -> tuple[np.ndarray, np.ndarray]:
    """Monotone map from the frames of `a` to `b`: for every frame of a, the
    (fractional) frame of b, and the spread of the frames of b it met [frames]."""
    n, m = len(a), len(b)
    with np.errstate(all="ignore"):  # as in logmel
        cost = np.sqrt(np.maximum((a * a).sum(1)[:, None] + (b * b).sum(1)[None] - 2 * a @ b.T, 0))
    slack = band + 30 / max(n, m)
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0.0
    back = np.zeros((n + 1, m + 1), np.int8)
    for i in range(1, n + 1):
        lo = max(1, int((i / n - slack) * m))
        hi = min(m, int((i / n + slack) * m) + 1)
        Di, Dp, ci = D[i], D[i - 1], cost[i - 1]
        bi = back[i]
        for j in range(lo, hi + 1):
            c = ci[j - 1]
            d0, d1, d2 = Dp[j - 1] + c, Dp[j] + 1.15 * c, Di[j - 1] + 1.15 * c
            if d0 <= d1 and d0 <= d2:
                Di[j] = d0
            elif d1 <= d2:
                Di[j], bi[j] = d1, 1
            else:
                Di[j], bi[j] = d2, 2
    i, j = n, m
    acc: list[list[int]] = [[] for _ in range(n)]
    while i > 0 and j > 0:
        acc[i - 1].append(j - 1)
        k = back[i, j]
        i, j = (i - 1, j - 1) if k == 0 else (i - 1, j) if k == 1 else (i, j - 1)
    path = np.array([np.mean(q) if q else np.nan for q in acc])
    spread = np.array([(max(q) - min(q)) if q else 0 for q in acc], float)
    ok = ~np.isnan(path)
    path = np.interp(np.arange(n), np.flatnonzero(ok), path[ok])
    path = np.convolve(np.pad(path, 2, mode="edge"), np.ones(5) / 5, "valid")
    return np.maximum.accumulate(path), spread


def reference_sentence(sentence: dict) -> dict:
    """The target sentence as the alignment hears it: no length, pitch or score edits."""
    s = copy.deepcopy(sentence)
    s["lengths"], s["pitch"], s["overrides"] = {}, {}, []
    return s


def reference_key(sentence: dict, speaker) -> dict:
    from ..vtl import Backend
    s = reference_sentence(sentence)
    return {"s": {k: s.get(k) for k in ("text", "accent")}, "st": speak.settings_of(s),
            "sp": Backend._key_of(speaker)}


def synthesize(sentence: dict, speaker) -> tuple[np.ndarray, int, Any]:
    """(samples, rate, intermediate) of a sentence spoken by `speaker` (not cached here)."""
    from ..vtl import backend
    text, g, _, _ = speak.GENERATOR.final(sentence, speaker)
    x, sr = backend().score_audio(speaker, text, g.inter.duration)
    return x, sr, g.inter


def align(x_ref: np.ndarray, sr_ref: int, x: np.ndarray, sr: int, m: np.ndarray | None = None):
    """DTW from a reference to a sound: (path ref frame -> sound frame, spread), both at ALIGN_STEP."""
    a = cepstra(logmel(x_ref, sr_ref))
    b = cepstra(m if m is not None else logmel(x, sr))
    return dtw(a, b)


def segments(src: Source, sentence: dict, speaker) -> dict:
    """The source cut into the target sentence's segments. Returns {"names",
    "t0", "t1" (s, in the source), "spread" (s, how sure each boundary is: the
    stretch of the source one reference frame met), "reference": the reference's
    own [t0, t1]}."""
    def make():
        ref = reference_sentence(sentence)
        xr, srr, inter = synthesize(ref, speaker)
        path, spread = align(xr, srr, src.x, src.sr, mel(src))
        segs = inter.segments
        bounds = np.array([s.t0 for s in segs] + [segs[-1].t0 + segs[-1].duration])
        f = np.clip(bounds / ALIGN_STEP, 0, len(path) - 1)
        tb = np.interp(f, np.arange(len(path)), path) * ALIGN_STEP
        sp = np.interp(f, np.arange(len(path)), spread) * ALIGN_STEP / 2
        tb[0] = 0.0
        tb = np.minimum(np.maximum.accumulate(tb), src.duration)
        for i in range(1, len(tb)):  # every segment at least MIN_SEGMENT
            tb[i] = max(tb[i], tb[i - 1] + speak.MIN_SEGMENT)
        return {"names": [s.name for s in segs], "t0": tb[:-1].tolist(), "t1": tb[1:].tolist(),
                "spread": np.maximum(sp[:-1], sp[1:]).tolist(),
                "reference": [[s.t0, s.t0 + s.duration] for s in segs]}
    return CACHE.get(_key("segments", src, reference_key(sentence, speaker)), make)


def measure(src: Source, names, sentence: dict | None = None, speaker=None) -> dict:
    """The named features of a source (those that need a target get it here)."""
    out = {}
    for n in names:
        if n == "segments":
            if sentence is None:
                raise ValueError("the segments need a target sentence")
            out[n] = segments(src, sentence, speaker)
        else:
            out[n] = {"f0": f0, "level": level, "mel": mel, "flow": flow}[n](src)
    return out
