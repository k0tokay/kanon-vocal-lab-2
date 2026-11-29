"""How well iaif.py recovers the flow measures, on model voices whose flow is known, and where
recordings fall by the estimated H1-H2.

    ./run.sh iaif_check.py F0_DIR [--order=N] rec.wav [rec.wav ...]

F0_DIR: a build/space/rec-match* folder (WAVs and metrics of the model's /a/ at one F0, made by
rec_match.py). Prints the correlation of estimated vs. true cqf and H1-H2 over its points, a
linear map true = a + b * estimated for H1-H2, and for each recording its estimated H1-H2, the
mapped true-scale value, and the chestness of the model points with the nearest estimated H1-H2.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import space as S
import iaif
import voice_features as V


def est(path, order=None):
    try:
        x, fs = V.read(path)
        return iaif.measures(x, fs, order)
    except Exception:
        return None


def main(folder, recs):
    folder = Path(folder)
    if recs and recs[0].startswith("--order="):
        iaif.ORDER = int(recs[0].split("=")[1])
        recs = recs[1:]
    rows = {}
    for f in folder.glob("metrics-*.txt"):
        for line in f.read_text().splitlines():
            w = line.split()
            if len(w) == 1 + len(S.MEASURES):
                rows[w[0]] = dict(zip(S.MEASURES, map(float, w[1:])))
    keys = sorted(rows)
    with ProcessPoolExecutor(8) as ex:
        e = dict(zip(keys, ex.map(est, [folder / f"{k}.wav" for k in keys], [iaif.ORDER] * len(keys))))
    keys = [k for k in keys if e[k]]
    d = {m: np.array([rows[k][m] for k in keys]) for m in S.MEASURES}
    d["ta"] = np.array([float(k.split("_")[-1]) for k in keys])
    lab = S.label(d)
    ch = S.chestness(d)
    voiced = np.isin(lab, ["chest", "falsetto", "breathy"])
    h_est = np.array([e[k]["h1h2_est"] for k in keys])
    c_est = np.array([e[k]["cqf_est"] for k in keys])
    v = voiced
    print(f"{len(keys)} model points, {v.sum()} chest/falsetto/breathy")
    print(f"  H1-H2: r = {np.corrcoef(h_est[v], d['h1h2'][v])[0, 1]:.2f};  cqf: r = {np.corrcoef(c_est[v], d['cqf'][v])[0, 1]:.2f}")
    print(f"  chestness vs estimated H1-H2: r = {np.corrcoef(h_est[v], ch[v])[0, 1]:.2f}")
    b, a = np.polyfit(h_est[v], d["h1h2"][v], 1)
    res = d["h1h2"][v] - (a + b * h_est[v])
    print(f"  true H1-H2 = {a:.2f} + {b:.2f} * estimated  (rms {np.sqrt(np.mean(res ** 2)):.2f} dB)")
    for r in recs:
        m = est(r)
        near = np.argsort(np.abs(h_est[v] - m["h1h2_est"]))[:20]
        print(f"{Path(r).name}: F0 {m['f0']:.0f}, estimated H1-H2 {m['h1h2_est']:.1f} dB -> true scale "
              f"{a + b * m['h1h2_est']:.1f} dB; 20 model points with the nearest estimate: chestness median "
              f"{np.median(ch[v][near]):.2f}, labels " +
              ", ".join(f"{l} {np.sum(lab[v][near] == l)}" for l in S.LABELS if np.sum(lab[v][near] == l)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
