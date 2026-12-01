"""Reads a tree search (space_tree.py) and shows it.

    ./run.sh space_tree_report.py narrow   -> build/space_tree-narrow/maps.png and a printed summary

1. Label maps: LCA x TA slices at P3's pressure, IA and PCA, for several F0 (the box containing each pixel
   gives its centre label), with the box edges drawn, so the refinement can be seen.
2. Around P3 along F0: the box containing P3, its labels, c, level, HNR, and the 2 directions of the
   5 low-level axes (pressure, LCA, IA, PCA, TA) that keep c, level and HNR (the null space of their
   gradients in the box): the candidates for m and r.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import space_tree as T

P3 = dict(p=900.0, lca=.65, ia=.684, pca=0.0, ta=.40)
L0 = ["p", "lca", "ia", "pca", "ta"]
COLORS = dict(chest="#c8553d", falsetto="#3d7ec8", breathy="#8fb35a", brk="#8a5ac8", off="#bbbbbb")


def u(a, x):
    x = np.asarray(x, float)
    if a in T.LOG:
        return np.log(x / T.LO[a]) / np.log(T.HI[a] / T.LO[a])
    return (x - T.LO[a]) / (T.HI[a] - T.LO[a])


def boxes(d):
    lo = np.stack([u(a, d[a + "_lo"]) for a in T.AX], 1)
    hi = np.stack([u(a, d[a + "_hi"]) for a in T.AX], 1)
    return lo, hi


def find(lo, hi, q):
    """Index of the box containing the 0..1 point q (the first, on a shared face)."""
    m = np.all((lo <= q + 1e-9) & (q <= hi + 1e-9), 1)
    i = np.flatnonzero(m)
    return i[0] if len(i) else None


def maps(d, lo, hi, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    f0s = [150, 200, 250, 300, 350, 420, 500]
    fig, axs = plt.subplots(1, len(f0s), figsize=(3 * len(f0s), 3.4), sharey=True)
    n = 120
    xs, ys = np.linspace(0, 1, n), np.linspace(0, 1, n)
    for ax, f0 in zip(axs, f0s):
        img = np.ones((n, n, 3))
        base = np.array([u("f0", f0)] + [u(a, P3[a]) for a in L0])
        seen = set()
        for yi, y in enumerate(ys):
            for xi, x in enumerate(xs):
                q = base.copy()
                q[T.AX.index("lca")] = x
                q[T.AX.index("ta")] = y
                i = find(lo, hi, q)
                if i is None:
                    continue
                seen.add(i)
                lab = d["label"].iat[i]
                c = COLORS["brk" if lab == "break" else lab]
                img[yi, xi] = [int(c[k:k + 2], 16) / 255 for k in (1, 3, 5)]
        ext = [T.LO["lca"], T.HI["lca"], T.LO["ta"], T.HI["ta"]]
        ax.imshow(img, origin="lower", extent=ext, aspect="auto", interpolation="nearest")
        for i in seen:   # box edges in this slice
            x0, x1 = d["lca_lo"].iat[i], d["lca_hi"].iat[i]
            y0, y1 = d["ta_lo"].iat[i], d["ta_hi"].iat[i]
            ax.plot([x0, x1, x1, x0, x0], [y0, y0, y1, y1, y0], color="k", lw=.3, alpha=.4)
        ax.plot(P3["lca"], P3["ta"], "k*", ms=9)
        ax.set_title(f"F0 {f0} Hz")
        ax.set_xlabel("LCA")
    axs[0].set_ylabel("TA")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in COLORS.values()]
    fig.legend(handles, ["chest", "falsetto", "breathy", "break", "off"], loc="upper center", ncol=5, frameon=False)
    fig.suptitle(f"{P3['p']:g} Pa, IA {P3['ia']}, PCA {P3['pca']}  (star: P3)", y=.02, fontsize=9)
    fig.tight_layout(rect=(0, .04, 1, .92))
    fig.savefig(out, dpi=110)


def nullspace(d, lo, hi):
    """Along F0 at P3: the box, its values and the 2 directions that keep c, level and HNR."""
    span = np.array([np.log(T.HI[a] / T.LO[a]) if a in T.LOG else T.HI[a] - T.LO[a] for a in L0])
    # scales of the axes for a fair SVD: a step of 1 in each = a tenth of its range
    print("F0 Hz  box kind     labels                 c     level  HNR   box width (0..1) p/lca/ia/pca/ta"
          "     null directions (real units for +1 step of 0.1 range): p(ratio) lca ia pca ta")
    for f0 in [150, 180, 210, 250, 300, 350, 420, 500]:
        q = np.array([u("f0", f0)] + [u(a, P3[a]) for a in L0])
        i = find(lo, hi, q)
        r = d.iloc[i]
        J = np.array([[r[f"{m}_d{a}"] for a in L0] for m in ("dc", "dlevel", "dhnr")])
        J = J / np.array([[.08], [1.0], [2.0]])        # in units of the tolerances
        _, s, vt = np.linalg.svd(J)
        N = vt[3:]                                       # 2 x 5, in 0..1 units
        w = (hi[i] - lo[i])[1:]
        dirs = []
        for v in N:
            v = v / np.max(np.abs(v)) * .1
            v = v * np.sign(v[np.argmax(np.abs(v))])
            real = [np.exp(v[0] * span[0])] + list(v[1:] * span[1:])
            dirs.append(f"[x{real[0]:.2f} {real[1]:+.3f} {real[2]:+.3f} {real[3]:+.4f} {real[4]:+.3f}]")
        print(f"{f0:5d}  {r['kind']:10} {r['labels']:22} {r['c']:.2f} {r['level']:6.1f} {r['hnr']:5.1f}   "
              + "/".join(f"{x:.3f}" for x in w) + "   " + "  ".join(dirs) + f"   sv {np.round(s, 1)}")


def main():
    name = sys.argv[1]
    T.use_range(name)
    d = pd.read_csv(T.OUT / "leaves.csv")
    lo, hi = boxes(d)
    vol = np.prod(hi - lo, 1)
    for k in ["leaf", "unfinished", "off"]:
        m = (d["kind"] == k).to_numpy()
        print(f"{k:10} {m.sum():6d} boxes {vol[m].sum() * 100:5.1f} % of the volume")
    for lab in ["chest", "falsetto", "breathy", "break", "off"]:
        m = (d["label"] == lab).to_numpy()
        print(f"centre {lab:9} {vol[m].sum() * 100:5.1f} % of the volume")
    print()
    nullspace(d, lo, hi)
    maps(d, lo, hi, T.OUT / "maps.png")
    print(f"\n{T.OUT / 'maps.png'}")


if __name__ == "__main__":
    main()
