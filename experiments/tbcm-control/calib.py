"""Open-loop F0 error of the TBCM F0 control over lung pressure, F0 and TA (steady vowels).

    ./run.sh calib.py [vowels [sK=value ...]]     -> tables, results/calib[-sK=value...].json

The F0 feedback is off (static 18 = 0), so the error is that of the prediction alone: the
strain is chosen so that the small-signal eigenfrequency is sqrt(f^2 - 35 (P - 450)) (see
方程式.md §4). The speaker is the high-level glottis with the pressure rule off; TA is set by
its register rule with the break far below (rise = TA - 0.455 at every F0). Per cell: the
error (st) of the measured F0 in 0.45-0.85 s, and the period irregularity (jitter, %).
"""
import json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag

HERE = Path(__file__).resolve().parent
SPK = HERE / "build/speakers/high-level/off.speaker"
P = [400, 600, 800, 1100, 1500, 2000]          # Pa
F0 = [150, 200, 260, 330, 400, 460]
TA = [0.455, 0.60]


EXTRA = tuple(sys.argv[2:])


def job(v, f, p, ta):
    g = diag.steady(v, f, dict(name="calib"), SPK)
    t = re.sub(r'value="8000\.000000"', f'value="{10 * p:.6f}"', g.read_text())
    out = g.with_name(f"steady-{v}-{f}-p{p}-ta{int(ta * 1000)}{''.join(EXTRA)}.ges")
    out.write_text(t)
    static = ("s18=0", f"s25={ta - 0.455:.4f}", "s26=100", "s27=0.1") + EXTRA
    L = diag.probe(out, out.with_suffix(".f32"), SPK, static)
    sl = slice(int(.45 * diag.FS), int(.85 * diag.FS))
    mf = L["measured_f0"][sl]
    if np.mean(mf > 0) < .9:
        return dict(err=None, jitter=None)
    idx = np.flatnonzero(np.diff(mf) != 0) + 1
    per = 1 / mf[idx]
    return dict(err=float(12 * np.log2(np.median(mf) / f)), jitter=float(np.mean(np.abs(np.diff(per))) / np.mean(per) * 100))


def main(vowels):
    keys = [(v, f, p, ta) for v in vowels for ta in TA for p in P for f in F0]
    for v in vowels:     # score creation is not thread-safe: make the steady scores first
        for f in F0:
            diag.steady(v, f, dict(name="calib"), SPK)
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(keys, ex.map(lambda k: job(*k), keys)))
    for v in vowels:
        for ta in TA:
            for kk, fmt in (("err", "{:+6.2f}"), ("jitter", "{:6.2f}")):
                print(f"\n/{v}/ TA {ta}: {kk}; rows P (Pa), columns F0 (Hz)")
                print("P      " + "".join(f"{f:>7}" for f in F0))
                for p in P:
                    cells = [res[(v, f, p, ta)][kk] for f in F0]
                    print(f"{p:<7}" + "".join("    off" if c is None else " " + fmt.format(c) for c in cells))
    (HERE / f"results/calib{''.join('-' + e for e in EXTRA)}.json").write_text(json.dumps({"|".join(map(str, k)): r for k, r in res.items()}, indent=0))


if __name__ == "__main__":
    main(tuple(sys.argv[1].split(",")) if len(sys.argv) > 1 else ("a", "i"))
