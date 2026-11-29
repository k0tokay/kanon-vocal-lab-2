"""Where the chest register stays periodic: steady vowels over F0 x TA with the pressure of the
high-level glottis (P = 800 Pa (F0/220)^1.5, at most max_ratio x 800 Pa), feedback on.

    ./run.sh stability.py [max_ratio]     -> tables, results/stability-<max_ratio>.json

Per cell (0.45-0.85 s, the voice starts at that F0 as after a voiceless consonant):
- alt: share of periods that alternate long-short by more than 4 % each (period doubling) (%),
- cq: contact quotient (share of samples with contact),
- err: F0 error (st); "off" if the folds do not vibrate.
"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag

HERE = Path(__file__).resolve().parent
SPK = HERE / "build/speakers/high-level/off.speaker"
F0 = [300, 340, 380, 420, 460]
TA = [0.455, 0.50, 0.53, 0.56, 0.60]
VOWELS = ("a", "e", "i")


def alternation(mf):
    idx = np.flatnonzero(np.diff(mf) != 0) + 1
    idx = idx[mf[idx] > 0]
    p = 1 / mf[idx]
    if len(p) < 4:
        return None
    d = np.diff(p)
    r = np.abs(d) / p[1:]
    alt = (d[1:] * d[:-1] < 0) & (r[1:] > .04) & (r[:-1] > .04)
    return float(np.mean(alt) * 100)


def job(v, f, ta, max_ratio):
    g = diag.steady(v, f, dict(name="stability"), SPK)
    static = ("s19=1.5", f"s23={max_ratio}", f"s25={ta - 0.455:.4f}", "s26=100", "s27=0.1")
    L = diag.probe(g, g.with_name(f"steady-{v}-{f}-ta{int(ta * 1000)}-r{max_ratio}.f32"), SPK, static)
    sl = slice(int(.45 * diag.FS), int(.85 * diag.FS))
    mf = L["measured_f0"][sl]
    if np.mean(mf > 0) < .9:
        return dict(alt=None, cq=None, err=None)
    return dict(alt=alternation(mf), cq=float(np.mean(L["contact"][sl] > 1e-4)),
                err=float(12 * np.log2(np.median(mf) / f)), pressure=float(np.mean(L["pressure"][sl]) / 10))


def main(max_ratio):
    for v in VOWELS:
        for f in F0:
            diag.steady(v, f, dict(name="stability"), SPK)
    keys = [(v, f, ta) for v in VOWELS for ta in TA for f in F0]
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(keys, ex.map(lambda k: job(*k, max_ratio), keys)))
    for kk, fmt in (("alt", "{:6.1f}"), ("cq", "{:6.2f}"), ("err", "{:+6.2f}")):
        for v in VOWELS:
            print(f"\n/{v}/ {kk} (max ratio {max_ratio}); rows TA, columns F0 (Hz)")
            print("TA     " + "".join(f"{f:>7}" for f in F0))
            for ta in TA:
                cells = [res[(v, f, ta)][kk] for f in F0]
                print(f"{ta:<7}" + "".join("    off" if c is None else " " + fmt.format(c) for c in cells))
    (HERE / f"results/stability-{max_ratio}.json").write_text(json.dumps({"|".join(map(str, k)): r for k, r in res.items()}, indent=0))


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 2.5)
