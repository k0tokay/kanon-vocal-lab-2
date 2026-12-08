"""Plan 1: F0 from the CT activation in the physiological mode (static 12 "F0 control" = 0), the
strain from the posture model. Steady vowels at a constant CT (the CT map of the high-level
glottis with only its offset), over CT x TA x lung pressure x vowel.

    ./run.sh ct_sweep.py          -> tables, results/ct-sweep.json, and a fit of the CT map

The fit: CT = c0 + c1 s + c2 s^2 + c3 (TA - .455) + c4 log2(P/800 Pa), s = log2(F0/220 Hz),
least squares over the cells that vibrate without period doubling, all vowels together
(the glottis does not know the vowel). The spread over vowels is reported.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag
from stability import alternation

HERE = Path(__file__).resolve().parent
SPK = HERE / "build/speakers/high-level/off.speaker"
CT = [round(x, 2) for x in np.arange(0, 1.01, .1)]
TA = [0.455, 0.53]
P = [500, 800, 1200, 1600]       # Pa
VOWELS = ("a", "e", "i")


def job(v, ct, ta, p):
    g = diag.OUT / "ct-sweep" / f"steady-{v}-220.ges"      # made in main (score creation is not thread-safe)
    t = g.read_text().replace('value="8000.000000"', f'value="{10 * p:.6f}"')
    out = g.with_name(f"steady-{v}-ct{ct}-ta{int(ta * 1000)}-p{p}.ges")
    out.write_text(t)
    static = ("s12=0", "s34=1", f"s35={ct}", f"s25={ta - 0.455:.4f}", "s26=100", "s27=0.1")
    L = diag.probe(out, out.with_suffix(".f32"), SPK, static)
    sl = slice(int(.45 * diag.FS), int(.85 * diag.FS))
    mf = L["measured_f0"][sl]
    if np.mean(mf > 0) < .9:
        return None
    return dict(f0=float(np.median(mf)), alt=alternation(mf) or 0.0, strain=float(np.mean(L["strain"][sl])))


def main():
    for v in VOWELS:
        diag.steady(v, 220, dict(name="ct-sweep"), SPK)
    keys = [(v, ct, ta, p) for v in VOWELS for ct in CT for ta in TA for p in P]
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(keys, ex.map(lambda k: job(*k), keys)))
    for ta in TA:
        for p in P:
            print(f"\nTA {ta}, {p} Pa: F0 (Hz) [alt %] per CT")
            print("     " + "".join(f"{c:>11}" for c in CT))
            for v in VOWELS:
                cells = [res[(v, c, ta, p)] for c in CT]
                print(f"/{v}/  " + "".join("        off" if x is None else f"{x['f0']:6.0f}[{x['alt']:3.0f}]" for x in cells))
    X, y, vow = [], [], []
    for (v, ct, ta, p), r in res.items():
        if r and r["alt"] < 1:
            s = np.log2(r["f0"] / 220)
            X.append([1, s, s * s, ta - .455, np.log2(p / 800)])
            y.append(ct)
            vow.append(v)
    X, y = np.array(X), np.array(y)
    c, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ c
    print("\nfit: c0..c4 =", " ".join(f"{x:+.4f}" for x in c), f" rms {np.sqrt(np.mean(resid ** 2)):.3f} CT")
    for v in VOWELS:
        m = np.array(vow) == v
        print(f"  /{v}/ mean residual {resid[m].mean():+.3f} CT")
    (HERE / "results/ct-sweep.json").write_text(json.dumps(
        dict(fit=list(map(float, c)), cells={"|".join(map(str, k)): r for k, r in res.items()}), indent=0))


if __name__ == "__main__":
    main()
