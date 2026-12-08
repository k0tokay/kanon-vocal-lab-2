"""Compensation between axes and chest paths along F0, from the coarse grid of space.py.

    ./run.sh space_paths.py     -> printed tables (README) and results/space/paths.json

Compensation: for a pair (x, y), the share of a label over x and y with the other axes pooled,
and the y at which the share crosses 50 % for each x (the boundary). A boundary that moves with x
means that y can undo x.
Chest path: settings (pressure, LCA, IA, PCA, TA) that are chest on /a/, /i/ and /u/, and whose
grid neighbours in LCA and TA are chest too (a margin). Over the F0 steps, the path with the
smallest total change (dynamic programming, axes scaled by their grid step).
"""
import json
from pathlib import Path
import numpy as np
import space as S

HERE = Path(__file__).resolve().parent
GRID = dict(f0=S.F0, p=S.P, lca=S.LCA, ia=S.IA, pca=S.PCA, ta=S.TA)
SET = ["p", "lca", "ia", "pca", "ta"]


def on_grid(d):
    m = np.ones(len(d["f0"]), bool)
    for a, g in GRID.items():
        m &= np.isin(d[a], g)
    return {k: v[m] for k, v in d.items()}


def boundary(d, lab, x, y, what):
    xs, ys = GRID[x], GRID[y]
    out = []
    for xv in xs:
        sh = [np.mean(lab[(d[x] == xv) & (d[y] == yv)] == what) for yv in ys]
        out.append(sh)
    return np.array(out)          # [x, y]


def show(d, lab, x, y, what):
    sh = boundary(d, lab, x, y, what)
    print(f"\nshare of {what} (%), rows {x}, columns {y}")
    print("        " + "".join(f"{v:>7g}" for v in GRID[y]))
    for i, xv in enumerate(GRID[x]):
        print(f"{xv:>7g} " + "".join(f"{s * 100:7.0f}" for s in sh[i]))


def chest_sets(d, lab, good_labels=("chest",), margin=True):
    """{f0: set of settings} with a good label on all vowels, and (margin) good grid neighbours
    in LCA and TA."""
    ok = {}
    for i in range(len(lab)):
        k = (d["f0"][i],) + tuple(d[a][i] for a in SET)
        ok.setdefault(k, []).append(lab[i] in good_labels)
    good = {k for k, v in ok.items() if len(v) == 3 and all(v)}
    res = {f: set() for f in S.F0}
    for k in good:
        f0, p, lca, ia, pca, ta = k
        nb = True
        for a, val in (("lca", lca), ("ta", ta)):
            g = GRID[a]
            j = g.index(val)
            for jj in (j - 1, j + 1):
                if 0 <= jj < len(g):
                    q = dict(p=p, lca=lca, ia=ia, pca=pca, ta=ta)
                    q[a] = g[jj]
                    nb &= (f0,) + tuple(q[b] for b in SET) in good
        if nb or not margin:
            res[f0].add(k[1:])
    return res


def idx(s):
    return np.array([GRID[a].index(v) for a, v in zip(SET, s)], float)


def path(sets):
    f0s = [f for f in S.F0 if sets[f]]
    if len(f0s) < len(S.F0):
        return None, [f for f in S.F0 if not sets[f]]
    layers = [sorted(sets[f]) for f in S.F0]
    cost = [np.zeros(len(layers[0]))]
    back = []
    for a, b in zip(layers, layers[1:]):
        A, B = np.array([idx(s) for s in a]), np.array([idx(s) for s in b])
        c = np.abs(B[:, None, :] - A[None, :, :]).sum(-1) + cost[-1][None, :]
        back.append(c.argmin(1))
        cost.append(c.min(1))
    j = int(cost[-1].argmin())
    out = [layers[-1][j]]
    for k in range(len(back) - 1, -1, -1):
        j = int(back[k][j])
        out.append(layers[k][j])
    return out[::-1], float(cost[-1].min())


def main():
    d = on_grid(S.load())
    lab = S.label(d)
    print(len(lab), "grid points")
    show(d, lab, "f0", "p", "chest")
    show(d, lab, "f0", "p", "off")
    show(d, lab, "pca", "lca", "breathy")
    show(d, lab, "p", "lca", "breathy")
    show(d, lab, "p", "lca", "chest")
    show(d, lab, "f0", "ta", "chest")
    show(d, lab, "f0", "lca", "chest")
    res = {}
    for name, good, margin in [("chest, margin", ("chest",), True), ("chest", ("chest",), False),
                               ("chest or falsetto, margin", ("chest", "falsetto"), True)]:
        sets = chest_sets(d, lab, good, margin)
        print(f"\n{name}: settings per F0", {f: len(s) for f, s in sets.items()})
        fixed = set.intersection(*sets.values())
        print("  one setting for every F0:", len(fixed), sorted(fixed)[:5])
        pth, c = path(sets)
        r = dict(counts={str(f): len(s) for f, s in sets.items()}, fixed=sorted(fixed))
        if pth is None:
            print("  no path: nothing at F0", c)
        else:
            print(f"  path (total change {c:g} grid steps):")
            for f, s in zip(S.F0, pth):
                print(f"    {f:6g} Hz  " + "  ".join(f"{a} {v:g}" for a, v in zip(SET, s)))
            r["path"] = [[f] + list(s) for f, s in zip(S.F0, pth)]
        res[name] = r
    # without the margin and per vowel, for the record
    for v in S.VOWELS:
        m = d["vowel"] == v
        print(f"/{v}/ chest share per F0:", " ".join(f"{np.mean(lab[m & (d['f0'] == f)] == 'chest') * 100:.0f}" for f in S.F0))
    (HERE / "results/space/paths.json").write_text(json.dumps(res, indent=0))


if __name__ == "__main__":
    main()
