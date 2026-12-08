"""Glottal flow from audio by inverse filtering (IAIF, Alku 1992, simplified), and the flow measures
of space.py estimated from it, so that recordings and the model can be compared at the source.

    ./run.sh iaif.py a.wav [b.wav ...]       -> estimated cqf and H1-H2 per file

Steps, on the steadiest 0.4 s (voice_features.steady), resampled to 16 kHz:
1. high-pass at 50 Hz; 2. order-1 LPC (the glottal tilt) removed; 3. vocal tract LPC (order ORDER, 8) of
that, inverse-filtered from the signal, integrated (lip radiation) -> flow estimate g1;
4. order-4 LPC of g1 (the glottal shape) removed from the signal; 5. vocal tract LPC again,
inverse filter, integrate -> flow g. The flow loses its DC (high-pass), so the leak is not
measured. cqf is taken per period (share of each period within 10 % of its own range above its
minimum), averaged; h1h2 is H1 - H2 of the flow derivative (as space_probe).
"""
import sys
import numpy as np
from scipy.signal import lfilter, butter, filtfilt, resample_poly
import voice_features as V

FS = 16000
ORDER = 8                  # vocal tract LPC order: 8 recovers the model's H1-H2 best (r .95 at 274 Hz, .89 at 350 Hz)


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


def measures(x, fs, order=None):
    s0, s1, f0 = V.steady(x, fs)
    y = resample_poly(x[s0:s1], FS, fs)
    flow = iaif(y, p=order or ORDER)
    n = len(flow)
    T = FS / f0
    cq = []
    k = 0
    while (k + 2) * T < n:
        seg = flow[int(k * T):int((k + 1) * T)]
        lo, hi = seg.min(), seg.max()
        cq.append(np.mean(seg < lo + .1 * (hi - lo)))
        k += 1
    d = np.diff(flow)
    nfft = 1 << 17
    spec = np.abs(np.fft.rfft(d * np.hanning(len(d)), nfft)) ** 2
    fr = np.fft.rfftfreq(nfft, 1 / FS)
    h1h2 = V.harmonic(spec, fr, f0) - V.harmonic(spec, fr, 2 * f0)
    return dict(f0=f0, cqf_est=float(np.median(cq[1:-1] if len(cq) > 4 else cq)), h1h2_est=float(h1h2))


def main(paths):
    for p in paths:
        x, fs = V.read(p)
        m = measures(x, fs)
        print(p.split("/")[-1], " ".join(f"{k} {v:.2f}" for k, v in m.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
