"""Shared helpers: speaker variants, synthesis through the API, added noise and measurements."""
import ctypes as ct, os, re
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, lfilter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / 'out'
REC_DIR = OUT / 'rec'
LIB = Path(os.environ.get('VTL_LIB', ROOT / 'build-mac/gui/libVocalTractLabApi.dylib'))
SPK = ROOT / 'speakers/fulkhisa-kanon'
FS = 48000
BANDS = [(0, 1000), (1000, 2000), (2000, 4000), (4000, 6000), (6000, 8000), (8000, 16000)]
BAND_NAMES = ['0–1k', '1–2k', '2–4k', '4–6k', '6–8k', '8k–']

_lib = None
NEW_PARAMS = {'background_noise_highpass': ('Background noise highpass', 'Hz', 20, 20000, 50),
              'background_noise_gate_flow': ('Background noise gate flow', 'cm^3/s', 0, 2000, 0)}


def lib():
    global _lib
    if _lib is None:
        _lib = ct.CDLL(str(LIB))
    return _lib


def speaker_variant(src, dst, **values):
    """Copy a speaker file and set static params of the selected glottis model by abbr
    (e.g. aspiration_strength=-24, background_noise_level=-65)."""
    t = Path(src).read_text()
    i = t.index('selected="1"'); j = t.index('</glottis_model>', i)
    block = t[i:j]
    for abbr, v in values.items():
        pat = re.compile(r'(<param[^>]*abbr="%s"[^>]*value=")[-\d.eE+]+(")' % abbr)
        if not pat.search(block):           # params added in this branch: append all of them, in order
            for a, (name, unit, lo, hi, d) in NEW_PARAMS.items():
                if 'abbr="%s"' % a in block:
                    continue
                k = block.index('</static_params>')
                n = len(re.findall(r'<param ', block[:k]))
                ind = block[:k].rsplit('\n', 1)[1]
                block = block[:k] + '  <param index="%d" name="%s" abbr="%s" unit="%s" min="%f" max="%f" default="%f" value="%f"/>\n%s' % (
                    n, name, a, unit, lo, hi, d, d, ind) + block[k:]
        block = pat.sub(lambda m: m.group(1) + '%f' % v + m.group(2), block)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_text(t[:i] + block + t[j:])
    return Path(dst)


def ges_to_audio(ges, speaker, misc=None):
    """Raw output of the API (no normalisation). misc: per-sample glottis log (csv)."""
    L = lib()
    assert L.vtlInitialize(str(speaker).encode()) == 0
    n = ct.c_int()
    L.vtlGesturalScoreToAudio(str(ges).encode(), b'', b'', None, ct.byref(n), 0, 0)
    buf = (ct.c_double * n.value)()
    assert L.vtlGesturalScoreToAudio(str(ges).encode(), b'', (str(misc) if misc else '').encode(), buf, ct.byref(n), 0, 0) == 0
    L.vtlClose()
    return np.frombuffer(buf, dtype=float).copy()


def seg_to_ges(seg, ges, speaker):
    L = lib()
    assert L.vtlInitialize(str(speaker).encode()) == 0
    assert L.vtlSegmentSequenceToGesturalScore(str(seg).encode(), str(ges).encode()) == 0
    L.vtlClose()


def steady_a_seg(path, f0=202.6, dur=2.6, lead=0.4, tail=0.5):
    """Silence, a long /a/ at a flat F0, silence."""
    rows = [('', lead, 0), ('a', dur, f0), ('', tail, 0)]
    with open(path, 'w') as f:
        for n, d, f0_ in rows:
            f.write('name = %s; duration_s = %f; f0_20%%_Hz = %.2f; f0_50%%_Hz = %.2f; f0_80%%_Hz = %.2f;\n' % (n, d, f0_, f0_, f0_))
    return path


# ---------------------------------------------------------------- noise

def background_noise(n, level_dB, cutoff=300.0, seed=1, band=None, highpass=50.0):
    """The noise of Synthesizer::getBackgroundNoiseSample (1st-order lowpass at cutoff, 50 Hz highpass,
    RMS = level), optionally restricted afterwards to band=('hp'|'lp', f) by an 8th-order Butterworth.
    Restricting keeps the spectral density of the full noise in the band that is left."""
    rng = np.random.default_rng(seed)
    w = rng.standard_normal(n)
    p = np.exp(-2*np.pi*cutoff/FS); q = np.exp(-2*np.pi*highpass/FS)
    low = lfilter([1 - p], [1, -p], w)
    out = lfilter([1, -1], [1, -q], low)
    var = 2*(1 - p)**2/((1 + p)*(1 + q)*(1 - p*q))
    out *= 10**(level_dB/20)/np.sqrt(var)
    if band is not None:
        kind, f = band
        out = sosfilt(butter(8, f, {'hp': 'high', 'lp': 'low'}[kind], fs=FS, output='sos'), out)
    return out


# ---------------------------------------------------------------- measurements

def voiced_span(x, rel_dB=-15, win=0.05):
    """First and last sample where the 50 ms RMS is within rel_dB of the loudest frame."""
    h = int(win*FS); r = np.array([np.sqrt(np.mean(x[i:i+h]**2)) + 1e-12 for i in range(0, len(x) - h, h)])
    on = np.where(20*np.log10(r/r.max()) > rel_dB)[0]
    return on[0]*h, (on[-1] + 1)*h


def band_levels(x, fs=FS):
    """Band energies in dB relative to the total energy (Welch, 8192 points)."""
    from scipy.signal import welch
    f, P = welch(x, fs, nperseg=8192)
    tot = P[(f > 50)].sum()
    return np.array([10*np.log10(P[(f >= a) & (f < b)].sum()/tot + 1e-20) for a, b in BANDS]), f, P


def f0_of(x, fs=FS, lo=150, hi=300):
    """F0 from the harmonic sum of a long spectrum (fine search)."""
    n = len(x); X = np.abs(np.fft.rfft(x*np.hanning(n), 8*n)); f = np.fft.rfftfreq(8*n, 1/fs)
    def score(f0):
        k = np.arange(1, 12); return np.sum(np.log(np.interp(k*f0, f, X) + 1e-12))
    c = np.arange(lo, hi, .5); f0 = c[np.argmax([score(v) for v in c])]
    c = np.arange(f0 - 1, f0 + 1, .02); return c[np.argmax([score(v) for v in c])]


def harmonic_noise(x, fs=FS, win=0.08, hop=0.04):
    """Per band: harmonic power and inter-harmonic (noise) power, summed over frames.
    Each frame: F0 from its own harmonic sum; harmonic bins = within 0.2 F0 of k F0,
    noise bins = 0.35-0.65 F0 off the harmonics (scaled to the full band width)."""
    N = int(win*fs); H = np.zeros(len(BANDS)); Nn = np.zeros(len(BANDS))
    nfft = 4*N; f = np.fft.rfftfreq(nfft, 1/fs); w = np.hanning(N)
    for i in range(0, len(x) - N, int(hop*fs)):
        seg = x[i:i+N]
        if np.sqrt(np.mean(seg**2)) < 1e-6:
            continue
        f0 = f0_of(seg, fs)
        P = np.abs(np.fft.rfft(seg*w, nfft))**2
        ph = (f/f0) % 1.0; d = np.minimum(ph, 1 - ph)          # distance to the nearest harmonic, in F0
        hb = d < .2; nb = (d > .35) & (d < .65)
        for b, (a, c) in enumerate(BANDS):
            m = (f >= max(a, f0*.5)) & (f < c)
            # noise density from the inter-harmonic bins times all bins of the band
            dens = P[m & nb].mean() if (m & nb).any() else 0
            Nn[b] += dens*m.sum()
            H[b] += max(P[m & hb].sum() - dens*(m & hb).sum(), 1e-30)
    return 10*np.log10(H/np.maximum(Nn, 1e-30)), 10*np.log10(Nn)


def save(path, x, fs=FS, gain=None):
    """16-bit WAV. gain=None: peak at 0.9."""
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    g = 0.9/np.abs(x).max() if gain is None else gain
    wavfile.write(path, fs, np.clip(x*g*32767, -32767, 32767).astype(np.int16))


def read(path):
    fs, x = wavfile.read(path); x = x.astype(float)/32768
    if fs != FS:
        from scipy.signal import resample_poly
        x = resample_poly(x, FS, fs)
    return x
