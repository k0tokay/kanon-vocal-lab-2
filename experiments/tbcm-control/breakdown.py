"""Where and how the chest-keep control breaks: the .ges version (glottal_control, TA ladder of
20 ms steps) against the high-level glottis (make_high_level.py, continuous TA), on the 7
sentences of flips.MORE with the learned F0, as they are and 5 st higher.

    VTL_F0_MODEL=... ./run.sh breakdown.py [name ...]   -> table, results/breakdown.json

Per candidate, in vowels:
- jump1: share of 10 ms windows whose F0 is off the vowel's own median by more than 1 st (%).
- jitter: mean relative change of successive periods (measured_f0 of the model) (%).
- shimmer: mean relative change of successive flow peaks (%).
- dta: largest rate of change of the TA activation (1/s); the ladder has steps.
- clicks: 2 ms frames of the audio above 8 kHz more than 12 dB over the median of 40 ms around (per s).
- unvoiced: share of vowel time without a measured F0 (%).
- bias: median over vowels of |the vowel's median F0 error| (st); mean: mean error (st).
- lag: delay of the measured F0 contour behind the target in voiced stretches (ms, by cross-correlation
  of the st contours' derivatives); accent falls and phrase-final falls that come late show here.
- alt: share of periods that alternate long-short by more than 4 % each (period doubling) (%).
The worst events (time, sentence, kind) are listed for each candidate.
"""
import json, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from scipy.signal import butter, sosfilt
from scipy.ndimage import median_filter
import diag, flips, glottal_control as gc
import ctl_eval

HERE = Path(__file__).resolve().parent
HL = HERE / "build/speakers/high-level"
LADDER = HERE / "build/speakers/ladder.speaker"
OFF = gc.CANDIDATES["off"]
P15 = {"k": 1.5, "smooth_s": .1, "step_s": .01, "consonant_floor": 1.0}
CANDS = {}
for sh in (0, 5):
    s = f"+{sh}st" if sh else ""
    CANDS[f"v1.4.1{s}"] = dict(params=OFF, shift=sh)
    CANDS[f"ges-chest-keep{s}"] = dict(params={"pressure": P15}, shift=sh, speaker=LADDER)
    CANDS[f"hl-pressure{s}"] = dict(params=OFF, shift=sh, speaker=HL / "pressure.speaker")
    CANDS[f"hl-chest-keep{s}"] = dict(params=OFF, shift=sh, speaker=HL / "chest-keep.speaker")
    # variants of the high-level chest-keep (static parameters of make_high_level.py)
    for tag, st in (("g.15", ("s18=0.15",)), ("g.1", ("s18=0.1",)), ("nofloor", ("s24=0",)),
                    ("smooth.15", ("s21=0.15",)), ("smooth.01", ("s21=0.01",)), ("k1", ("s19=1",)), ("k0", ("s19=0",)),
                    ("ta53-r1.8", ("s25=0.075", "s23=1.8")), ("ta53-r2.0", ("s25=0.075", "s23=2.0")),
                    ("ta55-r1.8", ("s25=0.095", "s23=1.8")), ("ta53-r1.8-nofloor", ("s25=0.075", "s23=1.8", "s24=0"))):
        CANDS[f"hl-chest-keep-{tag}{s}"] = dict(params=OFF, shift=sh, speaker=HL / "chest-keep.speaker", static=st)
    # plan 2: the register with LCA (and IA), on chest-keep-2 (pressure at most 1.8 x)
    CANDS[f"hl-chest-keep-2{s}"] = dict(params=OFF, shift=sh, speaker=HL / "chest-keep-2.speaker")
    for tag, st in (("lca15", ("s25=0", "s32=0.15")), ("ta53-lca15-ia15", ("s32=0.15", "s33=0.15")),
                    ("lca15-ia15", ("s25=0", "s32=0.15", "s33=0.15"))):
        CANDS[f"hl-ck3-{tag}{s}"] = dict(params=OFF, shift=sh, speaker=HL / "chest-keep-2.speaker", static=st)
    # plan 1: physiological F0 (strain from the posture), CT from the F0 target by the table
    PHYS = ("s12=0", "s34=1")
    for tag, st in (("ff", ()), ("fb", ("s49=1",)), ("fb2", ("s49=2",)), ("fb-k0", ("s49=1", "s19=0")),
                    ("fb-tau.1", ("s49=1", "s50=0.1")), ("fb-tau.2", ("s49=1", "s50=0.2"))):
        CANDS[f"phys-{tag}{s}"] = dict(params=OFF, shift=sh, speaker=HL / "chest-keep-2.speaker", static=PHYS + st)
    # chest paths of the parameter search (space_listen.py: fixed muscles and lung pressure)
    for tag in ("P1", "P2", "P3"):
        CANDS[f"space-{tag}{s}"] = dict(params=OFF, shift=sh, speaker=HERE / f"build/speakers/space/{tag}.speaker")
HOP = 1 / 48000


def periods(L, a, b):
    """Successive periods (s) and flow peaks from the lower-mass crossings that measured_f0 reports."""
    sl = slice(int(a * diag.FS), int(b * diag.FS))
    mf, fl = L["measured_f0"][sl], L["flow"][sl]
    idx = np.flatnonzero(np.diff(mf) != 0) + 1            # a new period was measured here
    p = 1 / mf[idx][mf[idx] > 0]
    peaks = [fl[i:j].max() for i, j in zip(idx[:-1], idx[1:])]
    return p, np.array(peaks)


def lag_ms(L, step=48):
    """Lag (ms) of the measured F0 behind the target over voiced samples, 1 ms grid, +-60 ms."""
    mf, tg = L["measured_f0"][::step], L["f0"][::step]
    ok = (mf > 0) & (tg > 0)
    a = np.where(ok, 12 * np.log2(np.where(ok, mf, 1) / np.where(ok, tg, 1)) + 12 * np.log2(np.where(ok, tg, 1)), 0)
    b = np.where(ok, 12 * np.log2(np.where(ok, tg, 1)), 0)
    da, db = np.diff(a) * ok[1:] * ok[:-1], np.diff(b) * ok[1:] * ok[:-1]
    da, db = np.clip(da, -2, 2), np.clip(db, -2, 2)        # no jumps at voicing edges
    best, arg = -np.inf, 0
    for k in range(-20, 61):
        x = np.sum(da[max(k, 0):len(da) + min(k, 0)] * db[max(-k, 0):len(db) - max(k, 0)])
        if x > best:
            best, arg = x, k
    return float(arg)


def clicks(audio):
    sos = butter(4, 8000, "highpass", fs=diag.FS, output="sos")
    h = sosfilt(sos, audio)
    n = int(.002 * diag.FS)
    e = 10 * np.log10(np.add.reduceat(h ** 2, np.arange(0, len(h) - n, n)) + 1e-20)
    ref = median_filter(e, size=21, mode="nearest")
    return np.flatnonzero(e - ref > 12) * .002


def measure(name, c):
    d = ctl_eval.OUT.parent / "breakdown" / name
    d.mkdir(parents=True, exist_ok=True)
    speaker = Path(c.get("speaker", diag.SPEAKER))
    for k in flips.MORE:
        t = (ctl_eval.SRC / f"{k}.ges").read_text()
        src = ctl_eval.shifted(gc.read_ges(t), c.get("shift", 0))
        (d / f"{k}.ges").write_text(gc.write_ges(t, gc.control(src, c["params"])))
        shutil.copy(ctl_eval.SRC / f"{k}.seg", d / f"{k}.seg")
    with ThreadPoolExecutor(7) as ex:
        logs = dict(zip(flips.MORE, ex.map(lambda k: diag.probe(d / f"{k}.ges", d / f"{k}.f32", speaker, c.get("static", ())), flips.MORE)))
    dev, jit, shim, unv, dta, ncl, events = [], [], [], [], [], 0, []
    nalt = nper = 0
    offs, errs, lags = [], [], []
    total = 0.0
    for k, L in logs.items():
        cl = clicks(L["audio"])
        ncl += len(cl)
        total += len(L["audio"]) / diag.FS
        events += [(float(t), k, "click") for t in cl]
        lags.append(lag_ms(L))
        ta = L["ta"]
        dta.append(float(np.max(np.abs(np.diff(ta))) / HOP))
        for n, a, b in diag.read_seg(d / f"{k}.seg"):
            if n not in "aieoM" or b - a <= .05:
                continue
            ev = [(r["t"], 12 * np.log2(r["f0"] / r["target"])) for r in flips.cycles(L, a + .01, b - .01, win=.01, hop=.005) if r["f0"] > 0]
            if ev:
                m = np.median([e for _, e in ev])
                offs.append(abs(m))
                errs += [e for _, e in ev]
                for t, e in ev:
                    dev.append(e - m)
                    if abs(e - m) > 1:
                        events.append((float(t), k, f"F0 {e - m:+.1f} st"))
            sl = slice(int((a + .01) * diag.FS), int((b - .01) * diag.FS))
            unv.append(float(np.mean(L["measured_f0"][sl] <= 0)))
            p, pk = periods(L, a + .01, b - .01)
            if len(p) > 3:
                dp = np.diff(p)
                r = np.abs(dp) / p[1:]
                alt = (dp[1:] * dp[:-1] < 0) & (r[1:] > .04) & (r[:-1] > .04)
                nalt += int(alt.sum())
                nper += len(alt)
            if len(p) > 2:
                jit.append(np.mean(np.abs(np.diff(p))) / np.mean(p))
            if len(pk) > 2:
                shim.append(np.mean(np.abs(np.diff(pk))) / max(np.mean(pk), 1e-9))
    dev = np.abs(np.array(dev))
    return dict(jump1=float(np.mean(dev > 1) * 100), jitter=float(np.median(jit) * 100), shimmer=float(np.median(shim) * 100),
                dta=float(max(dta)), clicks=ncl / total, bias=float(np.median(offs)), mean=float(np.mean(errs)),
                lag=float(np.median(lags)), alt=100 * nalt / max(nper, 1), unvoiced=float(np.mean(unv) * 100),
                worst=sorted(events, key=lambda e: e[1])[:40])


def main(names):
    path = HERE / "results/breakdown.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    for n in names or CANDS:
        r = res[n] = measure(n, CANDS[n])
        print(f"{n:22} jumps>1st {r['jump1']:4.1f}%  jitter {r['jitter']:4.2f}%  shimmer {r['shimmer']:5.2f}%  "
              f"max dTA/dt {r['dta']:6.1f}/s  clicks {r['clicks']:5.2f}/s  unvoiced {r['unvoiced']:4.1f}%  alt {r.get('alt', float('nan')):4.2f}%  bias {r['bias']:.2f}  mean {r['mean']:+.2f} st  lag {r['lag']:3.0f} ms", flush=True)
    path.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
