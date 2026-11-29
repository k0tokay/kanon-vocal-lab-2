"""Places recordings of a sustained /a/ in the model's parameter space by audio measures alone.

    ./run.sh rec_match.py F0_HZ [--ta 0,0.08,...] rec.wav [rec.wav ...]

The model's /a/ at F0_HZ over the whole coarse grid of muscles and lung pressure (space.py axes,
F0 fixed) is synthesized by build/space_wav (1.2 s, 8 shards), measured with voice_features.py
like the recordings, and each recording gets its nearest model points (z-scores of h1h2, hnr, cpp;
h1a3 is left out, as the microphone changes the tilt). The model points keep their flow measures
and label (space.py), so a recording gets a chestness. Recordings are read, never copied.
Output: build/space/rec-match/ (WAVs, metrics, features).
"""
import itertools, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import space as S
import voice_features as V

HERE = Path(__file__).resolve().parent
OUT = S.OUT / "rec-match"          # one folder per F0 (below)
KEYS = ["h1h2", "hnr", "cpp"]


def synth(f0, ta=None):
    global OUT
    OUT = S.OUT / ("rec-match" if f0 == 274 and ta is None else f"rec-match-{f0:g}" + ("" if ta is None else "-ta"))
    OUT.mkdir(parents=True, exist_ok=True)
    pts = list(itertools.product(["a"], [f0], S.P, S.LCA, S.IA, S.PCA, ta or S.TA))
    if all((OUT / f"{S.key(p)}.wav").exists() for p in pts):      # made before: reuse
        return pts
    procs = []
    for k in range(8):
        part = pts[k::8]
        src = OUT / f"in-{k}.txt"
        src.write_text("".join(f"{S.key(p)} {' '.join(map(str, p))}\n" for p in part))
        procs.append(subprocess.Popen([str(HERE / "build/space_wav"), str(S.SPK), str(OUT), "1.2"],
                                      stdin=open(src), stdout=open(OUT / f"metrics-{k}.txt", "w"),
                                      stderr=subprocess.DEVNULL))
    for p in procs:
        p.wait()
    return pts


def feat(path):
    try:
        x, fs = V.read(path)
        return V.measures(x, fs)
    except Exception:
        return None


def main(f0, recs, ta=None):
    pts = synth(f0, ta)
    rows = {}
    for f in OUT.glob("metrics-*.txt"):
        for line in f.read_text().splitlines():
            w = line.split()
            if len(w) == 1 + len(S.MEASURES):
                rows[w[0]] = dict(zip(S.MEASURES, map(float, w[1:])))
    keys = [S.key(p) for p in pts]
    with ProcessPoolExecutor(8) as ex:
        feats = dict(zip(keys, ex.map(feat, [OUT / f"{k}.wav" for k in keys])))
    ok = [k for k in keys if feats[k] and k in rows]
    d = {m: np.array([rows[k][m] for k in ok]) for m in S.MEASURES}
    d["ta"] = np.array([float(k.split("_")[-1]) for k in ok])
    lab = S.label(d)
    ch = S.chestness(d)
    F = np.array([[feats[k][m] for m in KEYS] for k in ok])
    mu, sd = F.mean(0), F.std(0)
    print(f"model /a/ at {f0} Hz: {len(ok)} points; audio measures mean " +
          " ".join(f"{m} {a:.1f}±{s:.1f}" for m, a, s in zip(KEYS, mu, sd)))
    for r in recs:
        m = feat(r)
        z = (np.array([m[k] for k in KEYS]) - mu) / sd
        dist = np.sqrt((((F - mu) / sd - z) ** 2).sum(1))
        best = np.argsort(dist)[:10]
        print(f"\n{Path(r).name}: " + " ".join(f"{k} {v:.1f}" for k, v in m.items()))
        print(f"  nearest 10: chestness median {np.median(ch[best]):.2f}, labels " +
              ", ".join(f"{l} {np.sum(lab[best] == l)}" for l in S.LABELS if np.sum(lab[best] == l)))
        for i in best[:5]:
            v, f, p, lca, ia, pca, ta = ok[i].split("_")
            print(f"    d {dist[i]:.2f}  P {p} Pa  LCA {lca}  IA {ia}  PCA {pca}  TA {ta}  -> {lab[i]}, chestness "
                  f"{ch[i]:.2f}; audio " + " ".join(f"{k} {feats[ok[i]][k]:.1f}" for k in KEYS + ['h1a3']))


if __name__ == "__main__":
    a = sys.argv[2:]
    ta = None
    if a and a[0] == "--ta":
        ta, a = [float(x) for x in a[1].split(",")], a[2:]
    main(float(sys.argv[1]), a, ta)
