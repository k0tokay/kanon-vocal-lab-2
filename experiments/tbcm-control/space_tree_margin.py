"""Stability margin m from a tree search (space_tree.py): the distance, at the same F0, to the nearest box
that holds a point of another kind.

    python3 space_tree_margin.py narrow   -> build/space_tree-narrow/margin.png and printed tables

Two margins, both in STEP units of the 5 low-level axes (pressure, LCA, IA, PCA, TA):
    m_stab  distance to a box holding a "break" or "off" point (the voice breaks or stops)
    m_reg   distance to a box holding a point of the other register (from chest: falsetto; from falsetto: chest)
A box "holds" a kind when any of its 13 measured points has that label (leaves.csv: labels), so the
boundary is placed conservatively, within the box size (about 1/8 of each range at the boundaries).
The distance is taken to the box itself (0 inside it); the edge of the search range is not a boundary.
"""
import sys
import numpy as np
import pandas as pd
import space_tree as T
from space_tree_report import P3, L0, u, boxes

# One step on each axis: pressure x1.1, LCA/IA/TA .05, PCA .01.
STEP = dict(p=np.log(1.1), lca=.05, ia=.05, pca=.01, ta=.05)
BAD = {"break", "off"}


def span(a):
    return np.log(T.HI[a] / T.LO[a]) if a in T.LOG else T.HI[a] - T.LO[a]


SCALE = np.array([span(a) / STEP[a] for a in L0])     # 0..1 units -> steps


def slice_boxes(d, lo, hi, f0):
    x = u("f0", f0)
    m = (lo[:, 0] <= x + 1e-9) & (x <= hi[:, 0] + 1e-9)
    labs = d["labels"].to_numpy()[m]
    bad = np.array([bool(BAD & set(s.split("|"))) for s in labs])
    fal = np.array(["falsetto" in s.split("|") for s in labs])
    chs = np.array(["chest" in s.split("|") for s in labs])
    return lo[m, 1:], hi[m, 1:], bad, fal, chs


def dist(q, blo, bhi):
    """Distances (steps) from points q (n x 5, 0..1 units) to boxes (k x 5): n x k, chunked min later."""
    g = np.maximum(0.0, np.maximum(blo[None] - q[:, None], q[:, None] - bhi[None]))
    return np.sqrt(((g * SCALE) ** 2).sum(-1))


def margin(q, blo, bhi, sel):
    if not sel.any():
        return np.full(len(q), np.inf)
    out = np.empty(len(q))
    for s in range(0, len(q), 2000):
        out[s:s + 2000] = dist(q[s:s + 2000], blo[sel], bhi[sel]).min(1)
    return out


def label_at(d, lo, hi, f0, q):
    x = np.concatenate([np.full((len(q), 1), u("f0", f0)), q], 1)
    labs = d["label"].to_numpy()
    out = []
    for p in x:
        i = np.flatnonzero(np.all((lo <= p + 1e-9) & (p <= hi + 1e-9), 1))
        out.append(labs[i[0]] if len(i) else "?")
    return np.array(out)


F0S = [150, 180, 210, 250, 300, 350, 420, 500]


def p3_table(d, lo, hi):
    q = np.array([[u(a, P3[a]) for a in L0]])
    print("P3 along F0 (steps: pressure x1.1, LCA/IA/TA .05, PCA .01)")
    print("F0 Hz  label     m_stab  m_reg")
    for f0 in F0S:
        blo, bhi, bad, fal, chs = slice_boxes(d, lo, hi, f0)
        lab = label_at(d, lo, hi, f0, q)[0]
        reg = fal if lab == "chest" else chs
        print(f"{f0:5d}  {lab:9} {margin(q, blo, bhi, bad)[0]:6.1f} {margin(q, blo, bhi, reg)[0]:6.1f}")


def shares(d, lo, hi, n=7):
    """Per F0, on an n^5 grid of the range: the share of chest, and how much of the chest is stable.
    (The point of the largest m is not shown: the edge of the range is not a boundary, so it sits at the edge.)"""
    g = np.linspace(.5 / n, 1 - .5 / n, n)
    q = np.array(np.meshgrid(*[g] * 5, indexing="ij")).reshape(5, -1).T
    print(f"\nPer F0, an {n}^5 grid of the range")
    print("F0 Hz  chest %   of the chest: median m_stab   m_stab >= 3   m_reg >= 3")
    for f0 in F0S:
        blo, bhi, bad, fal, chs = slice_boxes(d, lo, hi, f0)
        ch = label_at(d, lo, hi, f0, q) == "chest"
        if not ch.any():
            print(f"{f0:5d}  {0:6.0f}")
            continue
        ms = margin(q[ch], blo, bhi, bad)
        mr = margin(q[ch], blo, bhi, fal)
        print(f"{f0:5d}  {ch.mean() * 100:6.0f}   {np.median(ms):22.1f}   {np.mean(ms >= 3) * 100:9.0f} %"
              f"   {np.mean(mr >= 3) * 100:8.0f} %")


def maps(d, lo, hi, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = 60
    xs = np.linspace(0, 1, n)
    X, Y = np.meshgrid(xs, xs)
    base = np.array([u(a, P3[a]) for a in L0])
    q = np.tile(base, (n * n, 1))
    q[:, L0.index("lca")] = X.ravel()
    q[:, L0.index("ta")] = Y.ravel()
    f0s = [150, 200, 250, 300, 350, 420, 500]
    fig, axs = plt.subplots(2, len(f0s), figsize=(3 * len(f0s), 6.4), sharex=True, sharey=True)
    ext = [T.LO["lca"], T.HI["lca"], T.LO["ta"], T.HI["ta"]]
    for k, f0 in enumerate(f0s):
        blo, bhi, bad, fal, chs = slice_boxes(d, lo, hi, f0)
        lab = label_at(d, lo, hi, f0, q)
        ms = margin(q, blo, bhi, bad)
        mr = np.where(lab == "chest", margin(q, blo, bhi, fal), np.nan)
        for row, (val, name) in enumerate([(ms, "m_stab"), (mr, "m_reg (chest)")]):
            ax = axs[row, k]
            v = np.minimum(val, 8).reshape(n, n)
            im = ax.imshow(v, origin="lower", extent=ext, aspect="auto", vmin=0, vmax=8, cmap="viridis")
            ax.contour(X * (ext[1] - ext[0]) + ext[0], Y * (ext[3] - ext[2]) + ext[2], v, levels=[1, 3, 5], colors="w",
                       linewidths=.6)
            ax.plot(P3["lca"], P3["ta"], "r*", ms=9)
            if row == 0:
                ax.set_title(f"F0 {f0} Hz")
            if k == 0:
                ax.set_ylabel(f"{name}\nTA")
            if row == 1:
                ax.set_xlabel("LCA")
    fig.colorbar(im, ax=axs, shrink=.6, label="steps (capped at 8)")
    fig.suptitle(f"margins at {P3['p']:g} Pa, IA {P3['ia']}, PCA {P3['pca']} (star: P3; white: 1, 3, 5 steps)", fontsize=10)
    fig.savefig(out, dpi=110, bbox_inches="tight")


def main():
    T.use_range(sys.argv[1])
    d = pd.read_csv(T.OUT / "leaves.csv")
    lo, hi = boxes(d)
    p3_table(d, lo, hi)
    shares(d, lo, hi)
    maps(d, lo, hi, T.OUT / "margin.png")
    print(f"\n{T.OUT / 'margin.png'}")


if __name__ == "__main__":
    main()
