"""Glottal flow from audio by inverse filtering (IAIF, Alku 1992, simplified).

`lpc`, `integrate`, `iaif` and `harmonic` are copied from
`experiments/tbcm-control/iaif.py` and `voice_features.py` of commit e6b5597
(branch claude/tbcm-control); see there for the checks (ORDER 8 recovers the
model's H1-H2 best). `flow_track` is new: the same IAIF in short windows along
a whole utterance, giving H1-H2 of the flow derivative per frame and the flow
(overlap-added) for display. The flow loses its DC (high-pass), so the leak is
not measured.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, filtfilt, lfilter, resample_poly

FS = 16000
ORDER = 8  # vocal tract LPC order


def lpc(x, order):
    x = x * np.hanning(len(x))
    r = np.correlate(x, x, "full")[len(x) - 1:len(x) + order]
    r[0] *= 1 + 1e-9
    a = np.zeros(order + 1)
    a[0] = 1.0
    e = r[0]
    for i in range(1, order + 1):
        k = -(r[i] + np.dot(a[1:i], r[i - 1:0:-1])) / e
        a[1:i + 1] = a[1:i + 1] + k * np.r_[a[i - 1:0:-1], 1.0]
        e *= 1 - k * k
    return a


def integrate(x):
    return lfilter([1.0], [1.0, -0.99], x)


def iaif(x, fs=FS, p=18, g=4):
    b, a = butter(4, 50 / (fs / 2), "high")
    x = filtfilt(b, a, x)
    a1 = lpc(x, 1)
    y = lfilter(a1, [1.0], x)
    vt = lpc(y, p)
    g1 = integrate(lfilter(vt, [1.0], x))
    ag = lpc(g1, g)
    y = integrate(lfilter(ag, [1.0], x))
    vt = lpc(y, p)
    flow = integrate(integrate(lfilter(vt, [1.0], x)))
    flow = filtfilt(b, a, flow)
    return flow


def harmonic(spec, fr, f):
    m = (fr > .8 * f) & (fr < 1.2 * f)
    return 10 * np.log10(spec[m].max() + 1e-30)


# ---------------------------------------------------------------------------
# along an utterance (new)

WINDOW = 0.05  # s, at least 4 periods
# The inverse filter fails where the 2nd harmonic nears F1 (measured on glides,
# 2026-11-30): for /i/ and /u/ from about 190 Hz. Such frames are unreliable.
MASK_RATIO = 0.8  # unreliable where 2 F0 > MASK_RATIO * F1


def f1(x: np.ndarray, fs: int = FS, order: int | None = None) -> float:
    """F1 [Hz] of a frame from the roots of its LPC (pre-emphasized, order 2 + fs/1000):
    the lowest resonance above 150 Hz narrower than 600 Hz; nan if none."""
    order = order or 2 + fs // 1000
    y = lfilter([1.0, -0.97], [1.0], x)
    a = lpc(y, order)
    r = np.roots(a)
    r = r[np.imag(r) > 0]
    f = np.angle(r) * fs / (2 * np.pi)
    bw = -np.log(np.abs(r)) * fs / np.pi
    ok = (f > 150) & (bw < 600)
    return float(np.min(f[ok])) if ok.any() else float("nan")


def h1h2(flow: np.ndarray, f0: float, fs: int = FS) -> float:
    """H1 - H2 [dB] of the flow derivative (as space_probe)."""
    d = np.diff(flow)
    nfft = 1 << 15
    spec = np.abs(np.fft.rfft(d * np.hanning(len(d)), nfft)) ** 2
    fr = np.fft.rfftfreq(nfft, 1 / fs)
    return float(harmonic(spec, fr, f0) - harmonic(spec, fr, 2 * f0))


def flow_track(x: np.ndarray, sr: int, f0: np.ndarray, step: float, order: int = ORDER) -> dict:
    """IAIF in windows of max(WINDOW, 4 periods) around every voiced frame of `f0`
    (one value every `step` s, 0 unvoiced). Returns {"h1h2": dB per frame (nan
    unvoiced), "f1": Hz per frame (nan unvoiced), "unreliable": bool per frame
    (2 F0 > MASK_RATIO F1: the inverse filter fails there), "flow": the flow at
    FS, overlap-added (arbitrary scale), "rate": FS}."""
    y = resample_poly(np.asarray(x, np.float64), FS, sr) if sr != FS else np.asarray(x, np.float64)
    out = np.full(len(f0), np.nan)
    formant = np.full(len(f0), np.nan)
    flow = np.zeros(len(y))
    weight = np.zeros(len(y))
    for i, f in enumerate(f0):
        if not f > 0:
            continue
        half = int(max(WINDOW, 4.0 / f) * FS / 2)
        c = int(round(i * step * FS))
        a, b = c - half, c + half
        if a < 0 or b > len(y):
            continue
        seg = y[a:b]
        if not np.any(seg):
            continue
        g = iaif(seg, p=order)
        out[i] = h1h2(g, float(f))
        formant[i] = f1(seg)
        w = np.hanning(len(g))
        flow[a:b] += (g - g.mean()) * w
        weight[a:b] += w
    flow = np.where(weight > 1e-6, flow / np.maximum(weight, 1e-6), 0.0)
    f0a = np.asarray(f0, float)
    with np.errstate(invalid="ignore"):
        bad = ~np.isnan(out) & ~(2 * f0a <= MASK_RATIO * formant)  # no F1 found: unreliable too
    return {"h1h2": out, "f1": formant, "unreliable": bad, "flow": flow, "rate": FS}


def h1h2_of_flow(flow: np.ndarray, rate: int, f0: np.ndarray, step: float) -> np.ndarray:
    """H1 - H2 [dB] per frame of a flow already known (a model voice's truth), in the
    same windows as `flow_track` (nan unvoiced)."""
    flow = np.asarray(flow, np.float64)
    out = np.full(len(f0), np.nan)
    for i, f in enumerate(f0):
        if not f > 0:
            continue
        half = int(max(WINDOW, 4.0 / f) * rate / 2)
        c = int(round(i * step * rate))
        a, b = c - half, c + half
        if a < 0 or b > len(flow):
            continue
        g = flow[a:b]
        if np.ptp(g) <= 0:
            continue
        out[i] = h1h2(g - g.mean(), float(f), rate)
    return out
