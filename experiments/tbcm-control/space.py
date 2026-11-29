"""Search of the glottis parameter space around v1.4.1 modal (TBCM, F0 control on), with labels.

    python3 space.py run coarse     -> build/space/coarse-*.txt (8 shards, appended, resumable)
    python3 space.py run fine       -> build/space/fine-*.txt (points near label boundaries)
    python3 space.py run refineN    -> build/space/refineN-*.txt (by the gradient, refine_points; repeat)
    python3 space.py table          -> build/space/all.csv (points + measures + label)

Steady vowels from build/space_probe (0.5 s, measured in 0.3-0.5 s). All measures are kept,
so the labels (label()) can be re-thresholded without running again.
"""
import itertools, subprocess, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
SPK = HERE.parents[1] / "speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker"
PROBE = HERE / "build/space_probe"
OUT = HERE / "build/space"
SHARDS = 8

TA = [.25, .35, .455, .55, .65, .75]
LCA = [.15, .25, .359, .45, .55, .65]
IA = [.40, .52, .60, .684, .80, .95]
PCA = [0, .05, .15]
F0 = [round(150 * (460 / 150) ** (k / 7), 1) for k in range(8)]
P = [400, 700, 1100, 1700]          # Pa
VOWELS = ["a", "i", "u"]
AXES = ["vowel", "f0", "p", "lca", "ia", "pca", "ta"]
MEASURES = ["voiced", "f0m", "err", "ac", "dcmin", "cq", "h1h2", "shr", "hnr", "alt", "level", "strain", "cqf", "drop", "post"]


def key(pt):
    v, f0, p, lca, ia, pca, ta = pt
    return f"{v}_{f0:g}_{p:g}_{lca:g}_{ia:g}_{pca:g}_{ta:g}"


def coarse_points():
    return list(itertools.product(VOWELS, F0, P, LCA, IA, PCA, TA))


def done_keys():
    s = set()
    for f in OUT.glob("*-*.txt"):
        for line in f.read_text().splitlines():
            w = line.split()
            if len(w) == 1 + len(MEASURES):
                s.add(w[0])
    return s


def run(points, stage):
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob(f"{stage}-*.txt"):       # a run stopped mid-line leaves a partial last line
        b = f.read_bytes()
        if b and not b.endswith(b"\n"):
            f.write_bytes(b[:b.rfind(b"\n") + 1])
    done = done_keys()
    todo = [p for p in points if key(p) not in done]
    print(f"{stage}: {len(points)} points, {len(todo)} to run", flush=True)
    procs = []
    for k in range(SHARDS):
        part = todo[k::SHARDS]
        if not part:
            continue
        src = OUT / f"{stage}-{k}.in"
        src.write_text("".join(f"{key(p)} {' '.join(map(str, p))}\n" for p in part))
        procs.append(subprocess.Popen([str(PROBE), str(SPK)], stdin=open(src), stdout=open(OUT / f"{stage}-{k}.txt", "a"),
                                      stderr=subprocess.DEVNULL))
    for pr in procs:
        pr.wait()
    print(f"{stage}: done", flush=True)


def load():
    """All points measured so far: dict of numpy arrays (axes + measures)."""
    rows = {}
    for f in sorted(OUT.glob("*-*.txt")):
        for line in f.read_text().splitlines():
            w = line.split()
            if len(w) != 1 + len(MEASURES):
                continue
            a = w[0].split("_")
            rows[w[0]] = [a[0]] + [float(x) for x in a[1:]] + [float(x) for x in w[1:]]
    cols = list(zip(*rows.values()))
    d = {n: np.array(c) for n, c in zip(AXES + MEASURES, cols)}
    d["vowel"] = d["vowel"].astype(str)
    return d


# Labels. Thresholds are first guesses, to be tuned by listening (space.compare.json).
# Order: off, then breathy (a large leak makes the period measures noisy), then break, then
# chest vs. falsetto by chestness() >= .5 (flow H1-H2 and a TA term). The contact share (cq)
# is kept but not used: it stays high while the glottis leaks.
TH = dict(voiced_off=0.5, ac_off=10.0,                    # no vibration (level is kept, not used)
          dc_breathy=60.0, hnr_breathy=8.0, dc_noisy=20.0,  # breathy: leak, or noise with some leak,
          leak_breathy=0.28, hnr_leaky=20.0,                # or a leak share dc/(dc+ac) with some noise
          alt_break=10.0, shr_break=-15.0, err_break=0.7,   # voice break (doubling, F0 lost)
          cqf_chest=0.28,                                   # kept for listen tables; not in chestness
          h1h2_mid=11.5, h1h2_scale=1.25,                   # chest vs falsetto (chestness)
          ta_free=0.455, ta_scale=0.1)                      # TA above .455 counts toward falsetto
LABELS = ["off", "break", "breathy", "falsetto", "chest"]


def leak_share(d):
    """Share of the mean glottal flow that does not oscillate: dc / (dc + ac), 0 .. 1."""
    dc = np.maximum(d["dcmin"], 0.0)
    return dc / (dc + np.maximum(d["ac"], 1e-9))


def reasons(d, th=TH):
    """Each test of label() on its own (boolean arrays), for tables and borderline picks."""
    return dict(
        off=(d["voiced"] < th["voiced_off"]) | (d["ac"] < th["ac_off"]),
        breathy=(d["dcmin"] >= th["dc_breathy"]) | ((d["hnr"] < th["hnr_breathy"]) & (d["dcmin"] >= th["dc_noisy"])) |
                ((leak_share(d) >= th["leak_breathy"]) & (d["hnr"] < th["hnr_leaky"])),
        brk=(d["alt"] >= th["alt_break"]) | (d["shr"] >= th["shr_break"]) | (np.abs(d["err"]) >= th["err_break"]),
        chest=chestness(d, th) >= 0.5)


def label(d, th=TH):
    r = reasons(d, th)
    lab = np.where(r["chest"], "chest", "falsetto").astype(object)
    lab[r["brk"]] = "break"
    lab[r["breathy"]] = "breathy"
    lab[r["off"]] = "off"
    return lab


def chestness(d, th=TH):
    """Graded register, 0 (falsetto) .. 1 (chest): a sigmoid of
        (h1h2_mid - H1-H2) / h1h2_scale  -  max(0, TA - ta_free) / ta_scale.
    H1-H2 of the flow derivative is the measure that inverse filtering recovers from recordings
    (iaif_check.py); the user's chest /a/ at 274 Hz lies at 4-6 dB, the higher normal and falsetto
    at 11-15 dB. With mid 11.5 dB and scale 1.25 dB: 9 dB -> .88, 14 dB -> .12.
    The TA term is the user's sense (2026-11-30): imitating a high-TA point (M, TA .75) recruits the
    muscles of their falsetto. Set ta_scale to inf to drop it. The closed quotient is not used (it
    cannot be checked on recordings); the leak is judged by the breathy test."""
    m = (th["h1h2_mid"] - d["h1h2"]) / th["h1h2_scale"]
    if "ta" in d and np.isfinite(th["ta_scale"]):
        m = m - np.maximum(0.0, d["ta"] - th["ta_free"]) / th["ta_scale"]
    return 1 / (1 + np.exp(-m))


FINE_PAIRS = {frozenset(("chest", "break")), frozenset(("chest", "falsetto")), frozenset(("falsetto", "break"))}


def fine_points(d, lab):
    """Midpoints between grid neighbours (one axis apart) across a register boundary
    (FINE_PAIRS: chest, falsetto, break; the off and breathy boundaries are not refined)."""
    grids = dict(f0=F0, p=P, lca=LCA, ia=IA, pca=PCA, ta=TA)
    index = {key((d["vowel"][i], d["f0"][i], d["p"][i], d["lca"][i], d["ia"][i], d["pca"][i], d["ta"][i])): i
             for i in range(len(d["f0"]))}
    pts = set()
    for i in range(len(d["f0"])):
        pt = [d["vowel"][i]] + [d[a][i] for a in AXES[1:]]
        for j, a in enumerate(AXES[1:], 1):
            g = grids[a]
            if pt[j] not in g:
                continue
            k = g.index(pt[j])
            if k + 1 >= len(g):
                continue
            q = list(pt)
            q[j] = g[k + 1]
            o = index.get(key(q))
            if o is None or frozenset((lab[o], lab[i])) not in FINE_PAIRS:
                continue
            m = list(pt)
            m[j] = round(np.sqrt(g[k] * g[k + 1]), 1) if a in ("f0", "p") else round((g[k] + g[k + 1]) / 2, 4)
            pts.add(tuple(m))
    return sorted(pts)


# Refinement by the gradient: neighbours = adjacent measured values along one axis (the others equal),
# so repeated passes subdivide further. A pair is split when the chestness changes by REFINE_DC or
# more between two chest/falsetto points, or when one side is falsetto and the other another label.
REFINE_DC = 0.3
MIN_GAP = dict(f0=2 ** (0.25 / 12), p=1.05, lca=.02, ia=.02, pca=.012, ta=.02)   # stop below these


def refine_points(d, lab, ch):
    n = len(lab)
    vals = {a: d[a] for a in AXES[1:]}
    pts = set()
    for j, a in enumerate(AXES[1:]):
        others = [b for b in AXES[1:] if b != a]
        groups = {}
        for i in range(n):
            groups.setdefault((d["vowel"][i],) + tuple(vals[b][i] for b in others), []).append(i)
        for k, idx in groups.items():
            idx = sorted(idx, key=lambda i: vals[a][i])
            for i0, i1 in zip(idx, idx[1:]):
                x0, x1 = vals[a][i0], vals[a][i1]
                if a in ("f0", "p"):
                    if x1 / x0 < MIN_GAP[a]:
                        continue
                    mid = round(float(np.sqrt(x0 * x1)), 1)
                else:
                    if x1 - x0 < MIN_GAP[a]:
                        continue
                    mid = round(float((x0 + x1) / 2), 4)
                l0, l1 = lab[i0], lab[i1]
                reg = {"chest", "falsetto"}
                steep = l0 in reg and l1 in reg and abs(ch[i0] - ch[i1]) >= REFINE_DC
                edge = ("falsetto" in (l0, l1)) and l0 != l1
                if not (steep or edge):
                    continue
                pt = dict(zip(others, k[1:]))
                pt[a] = mid
                pts.add((k[0],) + tuple(pt[b] for b in AXES[1:]))
    return sorted(pts)


def main():
    cmd = sys.argv[1]
    if cmd == "run":
        stage = sys.argv[2]
        if stage == "coarse":
            run(coarse_points(), stage)
        elif stage.startswith("refine"):
            d = load()
            run(refine_points(d, label(d), chestness(d)), stage)
        else:
            d = load()
            run(fine_points(d, label(d)), stage)
    elif cmd == "table":
        d = load()
        lab = label(d)
        with open(OUT / "all.csv", "w") as f:
            f.write(",".join(AXES + MEASURES + ["label"]) + "\n")
            for i in range(len(lab)):
                f.write(",".join(str(d[c][i]) for c in AXES + MEASURES) + f",{lab[i]}\n")
        for l in LABELS:
            print(f"{l:9} {np.mean(lab == l) * 100:5.1f} %")


if __name__ == "__main__":
    main()
