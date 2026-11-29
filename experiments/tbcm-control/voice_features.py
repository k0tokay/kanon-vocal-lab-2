"""Voice measures from audio alone (no glottal flow), for recordings and for the model alike.

    ./run.sh voice_features.py a.wav [b.wav ...]     -> one line of measures per file

From the steadiest 0.4 s (the window whose frame F0 varies least, among loud voiced frames):
f0 (Hz), h1h2 (dB, H1 - H2 of the audio, not corrected for formants), h1a1 (H1 - the strongest
harmonic in 300-1100 Hz, the F1 region of /a/), h1a3 (H1 - the strongest in 2300-3500 Hz),
hnr (dB, autocorrelation at the period), cpp (dB, cepstral peak prominence), jitter (%).
"""
import sys
import numpy as np

WIN = 0.4


def read(path):
    from scipy.io import wavfile
    fs, x = wavfile.read(str(path))
    x = x.astype(float)
    if x.ndim > 1:
        x = x.mean(1)
    return x / 32768.0, fs


def frame_f0(x, fs, lo=80, hi=1000):
    n = len(x)
    x = x - x.mean()
    r = np.correlate(x, x, "full")[n - 1:]
    if r[0] <= 0:
        return 0.0, 0.0
    r = r / r[0]
    a, b = int(fs / hi), int(fs / lo)
    k = a + int(np.argmax(r[a:b]))
    return fs / k, r[k]


def steady(x, fs):
    hop, size = int(.01 * fs), int(.04 * fs)
    f0s, rs, es = [], [], []
    for s in range(0, len(x) - size, hop):
        f, r = frame_f0(x[s:s + size], fs)
        f0s.append(f); rs.append(r); es.append(np.sqrt(np.mean(x[s:s + size] ** 2)))
    f0s, rs, es = map(np.array, (f0s, rs, es))
    ok = (rs > .6) & (es > .1 * es.max())
    n = int(WIN / .01)
    best, start = np.inf, None
    for i in range(len(f0s) - n):
        if ok[i:i + n].all():
            v = np.std(np.log(f0s[i:i + n]))
            if v < best:
                best, start = v, i
    if start is None:
        raise ValueError("no steady voiced window")
    return start * hop, start * hop + int(WIN * fs), float(np.median(f0s[start:start + n]))


def harmonic(spec, fr, f):
    m = (fr > .8 * f) & (fr < 1.2 * f)
    return 10 * np.log10(spec[m].max() + 1e-30)


def band_max(spec, fr, f0, lo, hi):
    best = -300.0
    k = int(np.ceil(lo / f0))
    while k * f0 <= hi:
        best = max(best, harmonic(spec, fr, k * f0))
        k += 1
    return best


def measures(x, fs):
    a, b, f0 = steady(x, fs)
    y = x[a:b] - x[a:b].mean()
    nfft = 1 << 18
    spec = np.abs(np.fft.rfft(y * np.hanning(len(y)), nfft)) ** 2
    fr = np.fft.rfftfreq(nfft, 1 / fs)
    h1, h2 = harmonic(spec, fr, f0), harmonic(spec, fr, 2 * f0)
    a1 = band_max(spec, fr, f0, 300, 1100)
    a3 = band_max(spec, fr, f0, 2300, 3500)
    # HNR from the normalized autocorrelation at the period
    T = int(round(fs / f0))
    best = max(np.dot(y[:-L], y[L:]) / np.sqrt(np.dot(y[:-L], y[:-L]) * np.dot(y[L:], y[L:]))
               for L in range(int(.97 * T), int(1.03 * T) + 2))
    best = min(max(best, 1e-6), .999999)
    hnr = 10 * np.log10(best / (1 - best))
    # CPP on 40 ms frames, averaged
    size, cpps = int(.04 * fs), []
    for s in range(0, len(y) - size, size // 2):
        sp = np.log(np.abs(np.fft.rfft(y[s:s + size] * np.hanning(size), 4096)) + 1e-12)
        cep = np.abs(np.fft.irfft(sp)) ** 2
        cep_db = 10 * np.log10(cep + 1e-30)
        q = np.arange(len(cep)) / fs
        m = (q > 1 / 1000) & (q < 1 / 80) & (np.arange(len(cep)) < len(cep) // 2)
        i = np.flatnonzero(m)
        k = i[np.argmax(cep_db[i])]
        line = np.polyfit(q[i], cep_db[i], 1)
        cpps.append(cep_db[k] - np.polyval(line, q[k]))
    # jitter from zero crossings of the low-passed signal
    per = []
    for s in range(0, len(y) - int(.04 * fs), int(.01 * fs)):
        f, _ = frame_f0(y[s:s + int(.04 * fs)], fs)
        per.append(1 / f)
    per = np.array(per)
    jit = 100 * np.mean(np.abs(np.diff(per))) / np.mean(per)
    return dict(f0=f0, h1h2=h1 - h2, h1a1=h1 - a1, h1a3=h1 - a3, hnr=hnr, cpp=float(np.mean(cpps)), jitter=jit)


def main(paths):
    for p in paths:
        x, fs = read(p)
        m = measures(x, fs)
        print(p.split("/")[-1], " ".join(f"{k} {v:.2f}" for k, v in m.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
