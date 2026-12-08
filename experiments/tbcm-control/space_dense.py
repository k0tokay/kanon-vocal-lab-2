"""The chest paths (space_listen.PATHS) and v1.4.1 modal along F0 in semitone steps, 150-460 Hz.

    ./run.sh space_dense.py          -> build/space/dense-*.txt and a table per setting
    ./run.sh space_dense.py middle   -> the same for settings between P1 and P2 (MIDDLE), with a summary
"""
import sys
import numpy as np
import space as S
from space_listen import PATHS

SETTINGS = {"modal": (800, .359, .684, 0, .455), **PATHS}
# between P1 (lively, 1100 Pa, LCA .65, IA .684, TA .455) and P2 (steady but pressed: 700 Pa, LCA .55,
# IA .8, TA .35): (pressure Pa, LCA, IA, PCA, TA)
MIDDLE = {"M1": (1000, .60, .684, 0, .455), "M2": (1000, .60, .75, 0, .455), "M3": (900, .60, .75, 0, .40),
          "M4": (1100, .60, .75, 0, .455), "M5": (900, .65, .684, 0, .40), "M6": (1000, .65, .72, 0, .42),
          # around M5, the best of M1-M6
          "M7": (900, .65, .72, 0, .40), "M8": (1000, .65, .684, 0, .40), "M9": (900, .65, .684, 0, .38),
          "M10": (900, .62, .684, 0, .40), "M11": (950, .65, .70, 0, .40)}
F0 = [round(150 * 2 ** (k / 12), 1) for k in range(20)]       # 150 .. 449 Hz


def main(settings, stage, verbose=True):
    pts = [(v, f, p, lca, ia, pca, ta) for (p, lca, ia, pca, ta) in settings.values() for f in F0 + [460.0]
           for v in S.VOWELS]
    S.run(pts, stage)
    d = S.load()
    lab = S.label(d)
    ch = S.chestness(d)
    summary = {}
    for name, (p, lca, ia, pca, ta) in settings.items():
        if verbose:
            print(f"\n{name}: {p} Pa, LCA {lca}, IA {ia}, PCA {pca}, TA {ta}")
            print("  F0 Hz   " + "  ".join(f"/{v}/ label  chest H1-H2 alt" for v in S.VOWELS))
        cs, bad, lev = [], 0, []
        for f in F0 + [460.0]:
            cells = []
            for v in S.VOWELS:
                m = (d["vowel"] == v) & (d["f0"] == f) & (d["p"] == p) & (d["lca"] == lca) & (d["ia"] == ia) & \
                    (d["pca"] == pca) & (d["ta"] == ta)
                i = np.flatnonzero(m)[0]
                cs.append(ch[i] if lab[i] in ("chest", "falsetto") else 0.0)
                bad += lab[i] != "chest"
                lev.append(d["level"][i])
                cells.append(f"{lab[i]:>8} {ch[i]:.2f} {d['h1h2'][i]:5.1f} {d['alt'][i]:3.0f}")
            if verbose:
                print(f"  {f:6g}  " + "  ".join(cells))
        summary[name] = (min(cs), float(np.mean(cs)), bad, float(np.mean(lev)))
    print("\nsetting   min chestness  mean  steps not chest (of 63)  mean level dB")
    for name, (mn, me, b, lv) in summary.items():
        print(f"  {name:6} {mn:6.2f} {me:12.2f} {b:8d} {lv:20.1f}")


if __name__ == "__main__":
    if sys.argv[1:] == ["middle"]:
        main({**MIDDLE, **{k: v for k, v in SETTINGS.items() if k != "modal"}}, "dense", verbose=False)
    else:
        main(SETTINGS, "dense")
