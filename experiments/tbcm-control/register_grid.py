"""Register by TA x LCA x IA at high F0 (plan 2): steady vowels /a/ /e/ /i/ at 300-460 Hz with the
pressure of chest-keep-2 (800 Pa (F0/220)^1.5, at most 1.8 x), feedback on.

    ./run.sh register_grid.py      -> summary per combination, results/register-grid.json

TA, LCA and IA are raised by the register rule of the high-level glottis with the break far
below (the full rise at every F0): modal is TA .455, LCA .359, IA .684. Per cell (0.45-0.85 s):
alt (period doubling, %), cq (contact quotient), h1h2 (dB, of the flow derivative), ac (flow
amplitude, cm^3/s), err (F0 error, st); "off" if the folds do not vibrate.
"""
import itertools, json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag
from stability import alternation

HERE = Path(__file__).resolve().parent
SPK = HERE / "build/speakers/high-level/off.speaker"
F0 = [300, 340, 380, 420, 460]
VOWELS = ("a", "e", "i")
TA = [0.455, 0.53, 0.60]
LCA = [0.0, 0.15, 0.30]          # rise over .359
IA = [0.0, 0.15]                 # rise over .684


def job(v, f, ta, lca, ia):
    g = diag.steady(v, f, dict(name="register-grid"), SPK)
    static = ("s19=1.5", "s23=1.8", f"s25={ta - 0.455:.4f}", "s26=100", "s27=0.1", f"s32={lca}", f"s33={ia}")
    L = diag.probe(g, g.with_name(f"steady-{v}-{f}-ta{int(ta * 1000)}-l{lca}-i{ia}.f32"), SPK, static)
    sl = slice(int(.45 * diag.FS), int(.85 * diag.FS))
    mf = L["measured_f0"][sl]
    if np.mean(mf > 0) < .9:
        return None
    m = diag.measure(L, .45, .85)
    return dict(alt=alternation(mf) or 0.0, cq=float(np.mean(L["contact"][sl] > 1e-4)), h1h2=float(m["h1h2"]),
                ac=float(m["ac"]), err=float(12 * np.log2(np.median(mf) / f)))


def main():
    for v in VOWELS:
        for f in F0:
            diag.steady(v, f, dict(name="register-grid"), SPK)
    keys = [(v, f, ta, l, i) for v in VOWELS for f in F0 for ta in TA for l in LCA for i in IA]
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(keys, ex.map(lambda k: job(*k), keys)))
    print(f"{'TA':>5} {'+LCA':>5} {'+IA':>4} | {'off':>3} {'alt max':>7} {'alt mean':>8} {'cq':>5} {'H1-H2':>6} {'AC':>5} {'|err| max':>9}")
    rows = {}
    for ta, l, i in itertools.product(TA, LCA, IA):
        cells = [res[(v, f, ta, l, i)] for v in VOWELS for f in F0]
        ok = [c for c in cells if c]
        r = dict(off=len(cells) - len(ok), alt_max=max(c["alt"] for c in ok), alt_mean=float(np.mean([c["alt"] for c in ok])),
                 cq=float(np.mean([c["cq"] for c in ok])), h1h2=float(np.mean([c["h1h2"] for c in ok])),
                 ac=float(np.mean([c["ac"] for c in ok])), err=max(abs(c["err"]) for c in ok))
        rows[f"{ta}|{l}|{i}"] = r
        print(f"{ta:5.3f} {l:5.2f} {i:4.2f} | {r['off']:3d} {r['alt_max']:7.1f} {r['alt_mean']:8.2f} {r['cq']:5.2f} {r['h1h2']:6.1f} {r['ac']:5.0f} {r['err']:9.2f}")
    (HERE / "results/register-grid.json").write_text(json.dumps(
        dict(summary=rows, cells={"|".join(map(str, k)): c for k, c in res.items()}), indent=0))


if __name__ == "__main__":
    main()
