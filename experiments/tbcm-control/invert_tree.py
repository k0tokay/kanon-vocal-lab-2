"""Inverse lookup on a tree search (space_tree.py): F0 and the targets (c, L) -> a path of L0 points
(pressure, LCA, IA, PCA, TA), chosen for the largest stability margin m and smooth along F0.

    python3 invert_tree.py narrow [slope dB/st] [c_min] [--check]
        -> build/space_tree-<range>/invert-<slope>-<c_min>.csv, invert-....png and a printed table
           --check measures the chosen points with the probe (/a/ /i/ /u/) and prints what came out

1. Candidates: per F0 (semitone steps), an N^5 grid of the 5 low-level axes. Each candidate takes the
   linear model of the leaf box it is in (centre value + gradient): predicted c and level.
2. Feasible: the box's 13 points are all chest or falsetto (no break, off, breathy), c >= c_min (or
   c <= c_max for falsetto targets), and |level - L*(F0)| <= TOL_L. L*(F0) = level at P3 at 150 Hz
   + slope x semitones above 150 Hz.
3. m = min(m_stab, m_edge): m_stab is the distance to a box holding break or off (space_tree_margin);
   m_edge is the distance to the edge of the search range (the range is unknown beyond it, so it counts
   as a boundary here; the lower edge of PCA is the physical 0 and does not).
4. Path: among the K best candidates per F0, the one that maximises sum(m) - LAM x sum(moves), a move
   being the step distance between neighbouring F0 (dynamic programming, Viterbi).
"""
import sys
import numpy as np
import pandas as pd
import space_tree as T
from space_tree_report import P3, L0, u, boxes, find
from space_tree_margin import SCALE, BAD, margin

N = 8            # grid per axis
K = 300          # candidates kept per F0
LAM = .5         # cost of a move of 1 step between neighbouring semitones, in steps of m
TOL_L = 1.0      # dB
OKLAB = {"chest", "falsetto"}


def f0_grid(lo=150.0, hi=460.0):
    n = int(round(12 * np.log2(hi / lo)))
    return lo * 2 ** (np.arange(n + 1) / 12)


def predict(d, lo, hi, x, sub):
    """Box index, predicted c and level for 0..1 points x (n x 6) by the leaf's linear model
    (sub: indices of the boxes that can hold them)."""
    cen = (lo + hi) / 2
    idx = np.full(len(x), -1)
    ls, hs = lo[sub][None], hi[sub][None]
    for s in range(0, len(x), 500):
        m = np.all((ls <= x[s:s + 500, None] + 1e-9) & (x[s:s + 500, None] <= hs + 1e-9), 2)
        has = m.any(1)
        idx[s:s + 500][has] = sub[m.argmax(1)[has]]
    g_c = d[[f"dc_d{a}" for a in T.AX]].to_numpy()
    g_l = d[[f"dlevel_d{a}" for a in T.AX]].to_numpy()
    dx = x - cen[idx]
    c = np.clip(d["c"].to_numpy()[idx] + (g_c[idx] * dx).sum(1), 0, 1)
    lev = d["level"].to_numpy()[idx] + (g_l[idx] * dx).sum(1)
    return idx, c, lev


def m_edge(q):
    lo_d = q.copy()
    lo_d[:, L0.index("pca")] = np.inf          # PCA = 0 is physical, not a boundary
    return (np.minimum(lo_d, 1 - q) * SCALE).min(1)


def candidates(d, lo, hi, f0, Lt, c_min, c_max):
    g = np.linspace(.5 / N, 1 - .5 / N, N)
    q = np.array(np.meshgrid(*[g] * 5, indexing="ij")).reshape(5, -1).T
    x = np.concatenate([np.full((len(q), 1), u("f0", f0)), q], 1)
    xs = u("f0", f0)
    sl = (lo[:, 0] <= xs + 1e-9) & (xs <= hi[:, 0] + 1e-9)
    idx, c, lev = predict(d, lo, hi, x, np.flatnonzero(sl))
    labs = d["labels"].to_numpy()[idx]
    ok = np.array([set(s.split("|")) <= OKLAB for s in labs]) & (idx >= 0)
    ok &= (c >= c_min) & (c <= c_max) & (np.abs(lev - Lt) <= TOL_L)
    if not ok.any():
        return None
    q, c, lev = q[ok], c[ok], lev[ok]
    bad = np.array([bool(BAD & set(s.split("|"))) for s in d["labels"].to_numpy()[sl]])
    ms = margin(q, lo[sl, 1:], hi[sl, 1:], bad)
    m = np.minimum(ms, m_edge(q))
    top = np.argsort(-m)[:K]
    return dict(q=q[top], c=c[top], lev=lev[top], m=m[top], ms=ms[top])


def path(cands):
    """Viterbi over the F0 with candidates; a gap (no candidate) cuts the path in pieces."""
    out = [None] * len(cands)
    i = 0
    while i < len(cands):
        if cands[i] is None:
            i += 1
            continue
        j = i
        while j + 1 < len(cands) and cands[j + 1] is not None:
            j += 1
        score = cands[i]["m"].copy()
        back = []
        for k in range(i + 1, j + 1):
            a, b = cands[k - 1]["q"], cands[k]["q"]
            mv = np.sqrt((((b[None] - a[:, None]) * SCALE) ** 2).sum(-1))   # prev x cur
            tot = score[:, None] - LAM * mv
            back.append(tot.argmax(0))
            score = tot.max(0) + cands[k]["m"]
        s = int(score.argmax())
        for k in range(j, i - 1, -1):
            out[k] = s
            if k > i:
                s = int(back[k - i - 1][s])
        i = j + 1
    return out


def real5(q):
    out = []
    for a, x in zip(L0, q):
        out.append(T.LO[a] * (T.HI[a] / T.LO[a]) ** x if a in T.LOG else T.LO[a] + (T.HI[a] - T.LO[a]) * x)
    return out


def check(rows):
    """Measures the chosen points with the probe for /a/ /i/ /u/."""
    import space as S
    T.OUT = T.OUT / "invert-check"
    T.VOWELS = ["a", "i", "u"]
    st = T.Store()
    us = [np.array([u("f0", r["f0"])] + [u(a, r[a]) for a in L0]) for r in rows]
    keys = [T.pkey(v, x) for v in T.VOWELS for x in us]
    print(f"measuring {st.measure(keys)} points")
    res = {}
    for v in T.VOWELS:
        dd, lab, ch = st.values(v, us)
        res[v] = (lab, ch, dd["level"], dd["hnr"])
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    T.use_range(args[0])
    slope = float(args[1]) if len(args) > 1 else 0.0
    c_min = float(args[2]) if len(args) > 2 else .8
    c_max = 1.0 if c_min > 0 else .3
    d = pd.read_csv(T.OUT / "leaves.csv")
    lo, hi = boxes(d)
    p3 = np.array([u("f0", 150.0)] + [u(a, P3[a]) for a in L0])
    L150 = d["level"].iat[find(lo, hi, p3)]
    f0s = f0_grid()
    cands = []
    for f0 in f0s:
        Lt = L150 + slope * 12 * np.log2(f0 / 150)
        cands.append(candidates(d, lo, hi, f0, Lt, c_min, c_max))
    sel = path(cands)
    rows = []
    for f0, cd, s in zip(f0s, cands, sel):
        Lt = L150 + slope * 12 * np.log2(f0 / 150)
        if cd is None:
            rows.append(dict(f0=round(f0, 1), Lt=round(Lt, 1)))
            continue
        r = dict(f0=round(f0, 1), Lt=round(Lt, 1), n=len(cd["m"]), m=round(cd["m"][s], 1),
                 m_best=round(cd["m"][0], 1), m_stab=round(cd["ms"][s], 1), c=round(cd["c"][s], 2),
                 level=round(cd["lev"][s], 1))
        r.update({a: round(v, 4 if a != "p" else 0) for a, v in zip(L0, real5(cd["q"][s]))})
        rows.append(r)
    df = pd.DataFrame(rows)
    tag = f"{slope:+g}-{c_min:g}"
    if "--check" in sys.argv:
        ok = [r for r in rows if "p" in r]
        res = check(ok)
        for v, (lab, ch, lev, hnr) in res.items():
            m = df["p"].notna().to_numpy()
            df.loc[m, f"{v}_label"] = lab
            df.loc[m, f"{v}_c"] = np.round(ch, 2)
            df.loc[m, f"{v}_level"] = np.round(lev, 1)
    out = T.OUT.parent if T.OUT.name == "invert-check" else T.OUT
    df.to_csv(out / f"invert{tag}.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 40):
        print(df.to_string(index=False))
    print(out / f"invert{tag}.csv")


if __name__ == "__main__":
    main()
