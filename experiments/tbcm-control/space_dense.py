"""The chest paths (space_listen.PATHS) and v1.4.1 modal along F0 in semitone steps, 150-460 Hz.

    ./run.sh space_dense.py      -> build/space/dense-*.txt and a table per setting
"""
import numpy as np
import space as S
from space_listen import PATHS

SETTINGS = {"modal": (800, .359, .684, 0, .455), **PATHS}
F0 = [round(150 * 2 ** (k / 12), 1) for k in range(20)]       # 150 .. 449 Hz


def main():
    pts = [(v, f, p, lca, ia, pca, ta) for (p, lca, ia, pca, ta) in SETTINGS.values() for f in F0 + [460.0]
           for v in S.VOWELS]
    S.run(pts, "dense")
    d = S.load()
    lab = S.label(d)
    for name, (p, lca, ia, pca, ta) in SETTINGS.items():
        print(f"\n{name}: {p} Pa, LCA {lca}, IA {ia}, PCA {pca}, TA {ta}")
        print("  F0 Hz   " + "  ".join(f"/{v}/ label  cqf  H1-H2 alt" for v in S.VOWELS))
        for f in F0 + [460.0]:
            cells = []
            for v in S.VOWELS:
                m = (d["vowel"] == v) & (d["f0"] == f) & (d["p"] == p) & (d["lca"] == lca) & (d["ia"] == ia) & \
                    (d["pca"] == pca) & (d["ta"] == ta)
                i = np.flatnonzero(m)[0]
                cells.append(f"{lab[i]:>8} {d['cqf'][i]:.2f} {d['h1h2'][i]:5.1f} {d['alt'][i]:3.0f}")
            print(f"  {f:6g}  " + "  ".join(cells))


if __name__ == "__main__":
    main()
