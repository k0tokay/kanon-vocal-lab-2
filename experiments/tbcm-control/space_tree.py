"""Adaptive search of the glottis parameter space by a tree of boxes (after Ouni & Laprie's hypercube codebook).

    ./run.sh space_tree.py run [hours]   -> build/space_tree/pts-*.txt (all measured points, resumable)
    ./run.sh space_tree.py leaves        -> build/space_tree/leaves.csv (one row per leaf box) and a summary
    ./run.sh space_tree.py --range narrow run [hours]   -> the same for a range (RANGES), in build/space_tree-<range>/

Per vowel, the box is the 6 axes F0, pressure, LCA, IA, PCA, TA (F0 and pressure on a log scale; all
axes mapped to 0..1). Each box is measured at its centre and at the centres of its 12 faces (shared
with the neighbours). Along each axis, the centre is compared with the mean of the two face centres
(the linearity test of Ouni & Laprie, done per axis): the box is split in two across the axis where
the error, in units of TOL, is largest, if that is above 1 and the box is still wider than MIN_W.
A label change along an axis (space.label: off, break, breathy, falsetto, chest) counts as non-linear.
Boxes whose 13 points are all "off" are not split.

The 6-D boundaries between labels never become linear, so the threshold alone does not stop the
splitting. The boxes are therefore split best first, by error x mean width, BATCH per round, until
the time is up: the budget goes evenly to the boundaries and the steep regions.

A leaf is then a box where the measures are close to linear: its centre and the central differences
give a local linear model (value and gradient), which the inverse lookup (F0, c, b, L -> L0 point,
with the 2 remaining directions m and r) can solve inside the leaf.

The tree is rebuilt from the measured points each time (the splits are deterministic), so a stopped
run resumes where it was, and a rerun with a smaller TOL or MIN_W only measures the new points.
"""
import subprocess, sys, time
from pathlib import Path
import numpy as np
import space as S

OUT = S.HERE / "build/space_tree"
SHARDS = 8
VOWELS = ["a", "i", "u"]
AX = ["f0", "p", "lca", "ia", "pca", "ta"]
LO = dict(f0=130.0, p=300.0, lca=.15, ia=.40, pca=0.0, ta=.20)
HI = dict(f0=520.0, p=2000.0, lca=.85, ia=.95, pca=.15, ta=.80)
# Narrower ranges (vowels, low and high ends). "narrow": around the voices in use (P3: 900 Pa, LCA .65,
# IA .684, PCA 0, TA .40), from chest to falsetto and a light leak; /a/ only (the recordings measure c on /a/).
# The deep breathy and off regions are left to the grid search (space.py).
RANGES = dict(narrow=(["a"], dict(f0=130.0, p=500.0, lca=.40, ia=.55, pca=0.0, ta=.25),
                      dict(f0=520.0, p=1500.0, lca=.85, ia=.85, pca=.05, ta=.60)))
# "reg": registers only, over the whole range of F0, LCA and TA, with pressure, IA and PCA fixed at P3's
# (an axis with LO == HI is fixed: it is not cut, and its face points are the centre). Boxes are split
# only where the label changes (LABELS_ONLY): differences of timbre inside a register are not resolved.
RANGES["reg"] = (["a", "i", "u"], dict(f0=130.0, p=900.0, lca=.15, ia=.684, pca=0.0, ta=.20),
                 dict(f0=520.0, p=900.0, lca=.85, ia=.684, pca=0.0, ta=.80))
# "regp": as "reg", but the pressure follows F0, p = P_F0[0] x (F0 / P_F0[1]) ** P_F0[2] (900 Pa at 250 Hz,
# exponent 1.3): about 1.3 x the pressure below which the voice stops (off), estimated from all the points
# measured so far (LCA .5+, IA .55+, PCA .05-, TA .25-.65). Boxes are split where the label changes or
# where c is not linear (TOL c): the register and the mix between registers are resolved, the level and
# HNR inside a register are not.
RANGES["regp"] = RANGES["reg"]
REG_RANGES = {"reg": dict(c_too=False), "regp": dict(c_too=True, p_f0=(900.0, 250.0, 1.3))}
LABELS_ONLY = False      # split only on labels (and on c with C_TOO)
C_TOO = False
P_F0 = None


def use_range(name):
    global OUT, VOWELS, LO, HI, LABELS_ONLY, C_TOO, P_F0
    VOWELS, LO, HI = RANGES[name]
    LABELS_ONLY = name in REG_RANGES
    C_TOO = LABELS_ONLY and REG_RANGES[name]["c_too"]
    P_F0 = REG_RANGES.get(name, {}).get("p_f0")
    if LABELS_ONLY:
        global START
        START = 8           # labels only: a box whose points agree is never cut, so start finer
    OUT = S.HERE / f"build/space_tree-{name}"
LOG = {"f0", "p"}
# Splitting stops below these widths (0..1 units): F0 about 1/3 semitone, LCA/IA/TA about .02, PCA .005.
MIN_W = dict(f0=1 / 64, p=1 / 32, lca=1 / 32, ia=1 / 32, pca=1 / 32, ta=1 / 32)
# Non-linearity tolerances (centre minus the mean of the face centres).
TOL = dict(c=.08, level=1.0, hnr=2.0, err=.25)
TOL_ROUGH = dict(level=1.5, hnr=4.0)       # boxes with no chest or falsetto point
HNR_CAP = 35.0
START = 2          # the root is first cut into START parts per axis (2 -> 64 boxes per vowel)


def real(u):
    """0..1 coordinates -> (f0, p, lca, ia, pca, ta), rounded as space.key rounds them."""
    out = []
    for a, x in zip(AX, u):
        if a in LOG:
            v = LO[a] * (HI[a] / LO[a]) ** x
            out.append(round(v, 1) if a == "f0" else round(v))
        else:
            out.append(round(LO[a] + (HI[a] - LO[a]) * x, 4))
    if P_F0 is not None:
        out[1] = round(P_F0[0] * (out[0] / P_F0[1]) ** P_F0[2])
    return tuple(out)


def pkey(v, u):
    return S.key((v,) + real(u))


class Store:
    def __init__(self):
        self.m = {}
        OUT.mkdir(parents=True, exist_ok=True)
        self.pos = {}                # file -> bytes read so far
        for f in sorted(OUT.glob("pts-*.txt")):
            b = f.read_bytes()
            if b and not b.endswith(b"\n"):
                f.write_bytes(b[:b.rfind(b"\n") + 1])
        self.read_new()

    def read_new(self):
        for f in sorted(OUT.glob("pts-*.txt")):
            with open(f, "rb") as fo:
                fo.seek(self.pos.get(f, 0))
                b = fo.read()
            end = b.rfind(b"\n") + 1
            self.pos[f] = self.pos.get(f, 0) + end
            for line in b[:end].decode().splitlines():
                w = line.split()
                if len(w) == 1 + len(S.MEASURES):
                    self.m[w[0]] = [float(x) for x in w[1:]]

    def measure(self, keys):
        todo = sorted(set(k for k in keys if k not in self.m))
        if not todo:
            return 0
        procs = []
        for k in range(SHARDS):
            part = todo[k::SHARDS]
            if not part:
                continue
            src = OUT / f"pts-{k}.in"
            src.write_text("".join(f"{q} {' '.join(q.split('_'))}\n" for q in part))
            procs.append(subprocess.Popen([str(S.PROBE), str(S.SPK)], stdin=open(src),
                                          stdout=open(OUT / f"pts-{k}.txt", "a"), stderr=subprocess.DEVNULL))
        for pr in procs:
            pr.wait()
        self.read_new()
        return len(todo)

    def values(self, v, us):
        """Measures, label and chestness for points (rows of 0..1 coordinates) of vowel v."""
        rows = [self.m.get(pkey(v, u)) for u in us]
        ok = np.array([r is not None for r in rows])
        filler = [0.0] * len(S.MEASURES)
        cols = list(zip(*[r if r is not None else filler for r in rows]))
        d = {n: np.array(c) for n, c in zip(S.MEASURES, cols)}
        for a, col in zip(AX, zip(*[real(u) for u in us])):
            d[a] = np.array(col)
        lab = S.label(d)
        lab[~ok] = "missing"
        return d, lab, S.chestness(d)


def box_points(lo, hi):
    """Centre, then for each axis the low and high face centres: 1 + 2*6 rows."""
    c = (lo + hi) / 2
    pts = [c]
    for j in range(len(AX)):
        for e in (lo[j], hi[j]):
            q = c.copy()
            q[j] = e
            pts.append(q)
    return np.array(pts)


# Boxes with only breathy and off points matter less: their priority is weighted down (the regions are
# wide, and their inner boundaries are not what the high-level coordinates are built on).
LOW_PAIRS = {"breathy", "off"}
LOW_WEIGHT = .3
E_CAP = 10.0       # a label change counts as this error
BATCH = 1500       # boxes split per round (best first)


def judge(store, v, lo, hi):
    """(axis to split or None, priority, kind): kind is leaf, off or missing.
    Priority = min(error, E_CAP) x the box's mean width (x LOW_WEIGHT for breathy/off boxes)."""
    pts = box_points(lo, hi)
    d, lab, ch = store.values(v, pts)
    if np.any(lab == "missing"):
        return None, 0.0, "missing"
    if np.all(lab == "off"):
        return None, 0.0, "off"
    f = dict(c=ch, level=d["level"], hnr=np.minimum(d["hnr"], HNR_CAP), err=d["err"])
    # Inside the breathy and break regions the oscillation is irregular: F0 error, chestness and HNR
    # are rough at any scale (LCA +.001 moves HNR by 2 dB), so there only the level and a coarse HNR count.
    rough = not ({"chest", "falsetto"} & set(lab))
    tol = TOL_ROUGH if rough else TOL
    if LABELS_ONLY:
        tol = {} if rough or not C_TOO else dict(c=TOL["c"])
    err = np.zeros(len(AX))
    for j in range(len(AX)):
        i0, i1 = 1 + 2 * j, 2 + 2 * j
        s = {lab[0], lab[i0], lab[i1]}
        if len(s) > 1:
            err[j] = E_CAP
            continue
        if lab[0] == "off" or not tol:
            continue
        err[j] = min(E_CAP, max(abs(f[n][0] - (f[n][i0] + f[n][i1]) / 2) / tol[n] for n in tol))
    w = hi - lo
    wide = np.array([w[j] > MIN_W[a] * 1.0001 for j, a in enumerate(AX)])
    if not np.any(wide & (err > 1.0)):
        return None, 0.0, "leaf"
    # The axis to split: the largest error x width (ties go to the widest axis), so a box at a
    # boundary is cut across all the axes that cross it, not along the first one.
    score = np.where(wide & (err > 1.0), err * w, -1.0)
    j = int(np.argmax(score + 1e-9 * w))
    weight = LOW_WEIGHT if set(lab) <= LOW_PAIRS else 1.0
    return j, float(weight * err[j] * np.exp(np.mean(np.log(w)))), "leaf"


def start_boxes():
    """The root cut into START parts along each free axis (a fixed axis, LO == HI, stays 0..1)."""
    n = np.array([START if HI[a] > LO[a] else 1 for a in AX])
    grid = np.array(np.meshgrid(*[np.arange(k) for k in n], indexing="ij")).reshape(len(AX), -1).T
    return [(v, g / n, (g + 1) / n) for v in VOWELS for g in grid]


def grow(store, hours=None, measure=True, log=True):
    """Best first: each round, measure the new boxes, then split the BATCH boxes of highest priority.
    With measure=False, replays the tree as far as the measured points reach. Returns the leaves
    (v, lo, hi, kind): kind leaf (linear enough or at the smallest width), off, or unfinished
    (still non-linear when the time ran out)."""
    t0 = time.time()
    boxes = {}                       # id -> (v, lo, hi)
    info = {}                        # id -> (axis, priority, kind)
    new = list(range(len(start_boxes())))
    for i, b in enumerate(start_boxes()):
        boxes[i] = b
    nid = len(boxes)
    rnd = 0
    while True:
        if measure:
            tm = time.time()
            n = store.measure([pkey(v, u) for i in new for v, lo, hi in [boxes[i]] for u in box_points(lo, hi)])
        for i in new:
            info[i] = judge(store, *boxes[i])
        if any(info[i][2] == "missing" for i in new):
            for i in new:
                if info[i][2] == "missing":
                    info[i] = (None, 0.0, "unfinished")
            break
        cand = sorted((i for i in boxes if info[i][0] is not None), key=lambda i: (-info[i][1], i))
        if log and measure:
            print(f"round {rnd:3d}: {n:6d} new points in {time.time() - tm:5.0f} s, {len(store.m):8d} points, "
                  f"{len(boxes):7d} boxes, {len(cand):7d} to split, top priority {info[cand[0]][1] if cand else 0:.3g}, "
                  f"{(time.time() - t0) / 3600:.2f} h", flush=True)
        if not cand or (hours is not None and time.time() - t0 > hours * 3600):
            break
        new = []
        for i in cand[:BATCH]:
            v, lo, hi = boxes.pop(i)
            j = info.pop(i)[0]
            mid = (lo[j] + hi[j]) / 2
            hi1, lo2 = hi.copy(), lo.copy()
            hi1[j] = mid
            lo2[j] = mid
            for b in ((v, lo, hi1), (v, lo2, hi)):
                boxes[nid] = b
                new.append(nid)
                nid += 1
        rnd += 1
    out = []
    for i, (v, lo, hi) in boxes.items():
        ax, pr, kind = info[i]
        out.append((v, lo, hi, "unfinished" if ax is not None else kind))
    return out


def write_leaves(store, leaves):
    cols = ["vowel", "kind"] + [f"{a}_lo" for a in AX] + [f"{a}_hi" for a in AX] + AX + \
           ["label", "labels", "c", "level", "hnr", "err", "h1h2", "dcmin", "ac"] + \
           [f"share_{k}" for k in S.LABELS] + \
           [f"dc_d{a}" for a in AX] + [f"dlevel_d{a}" for a in AX] + [f"dhnr_d{a}" for a in AX]
    rows = []
    for v, lo, hi, kind in leaves:
        pts = box_points(lo, hi)
        d, lab, ch = store.values(v, pts)
        r0, r1 = real(lo), real(hi)
        row = [v, kind] + list(r0) + list(r1) + [d[a][0] for a in AX] + \
              [lab[0], "|".join(sorted(set(lab))), ch[0], d["level"][0], d["hnr"][0], d["err"][0], d["h1h2"][0],
               d["dcmin"][0], d["ac"][0]]
        _, first = np.unique([pkey(v, q) for q in pts], return_index=True)   # distinct points
        row += [float(np.mean(lab[first] == k)) for k in S.LABELS]
        hnr = np.minimum(d["hnr"], HNR_CAP)
        for f in (ch, d["level"], hnr):    # gradients per 0..1 unit of each axis (central differences)
            row += [(f[2 + 2 * j] - f[1 + 2 * j]) / (hi[j] - lo[j]) for j in range(len(AX))]
        rows.append(row)
    with open(OUT / "leaves.csv", "w") as fo:
        fo.write(",".join(cols) + "\n")
        for r in rows:
            fo.write(",".join(f"{x:.6g}" if isinstance(x, (float, np.floating)) else str(x) for x in r) + "\n")
    return rows


def summary(leaves):
    vol = lambda lo, hi: float(np.prod(hi - lo))
    kinds = {}
    for v, lo, hi, k in leaves:
        kinds.setdefault(k, [0, 0.0])
        kinds[k][0] += 1
        kinds[k][1] += vol(lo, hi) / len(VOWELS)
    for k, (n, w) in kinds.items():
        print(f"{k:10} {n:7d} boxes  {w * 100:5.1f} % of the volume")
    widths = np.array([hi - lo for v, lo, hi, k in leaves if k == "leaf"])
    if len(widths):
        print("leaf width (0..1), median per axis: " + "  ".join(f"{a} {np.median(widths[:, j]):.3f}"
                                                                for j, a in enumerate(AX)))
        print("leaves at the smallest width, per axis: " + "  ".join(
            f"{a} {np.mean(widths[:, j] <= MIN_W[a] * 1.0001) * 100:.0f}%" for j, a in enumerate(AX)))


def main():
    args = sys.argv[1:]
    if args[:1] == ["--range"]:
        use_range(args[1])
        args = args[2:]
    sys.argv[1:] = args
    cmd = sys.argv[1]
    store = Store()
    if cmd == "run":
        hours = float(sys.argv[2]) if len(sys.argv) > 2 else None
        leaves = grow(store, hours)
        write_leaves(store, leaves)
        summary(leaves)
    elif cmd == "leaves":
        leaves = grow(store, measure=False, log=False)
        write_leaves(store, leaves)
        summary(leaves)


if __name__ == "__main__":
    main()
