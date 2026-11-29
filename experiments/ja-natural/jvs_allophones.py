"""Which allophones do the 51 JVS women use? Measures by context over voiceactress100 (100 sentences).

    build-mac/py.sh experiments/ja-natural/jvs_allophones.py [synth.pkl ...]   -> results/jvs-allophones.json

Boundaries: world-decomposition/out/prosody-jvs.pkl (forced alignment). Per token (consonant, context):
- closure: share of tokens with a closure (measure.token: a run >= 12 dB below the next vowel, 1-7.8 kHz)
  and its length; dip_full / dip_mid / voice_min as measure.token.
- N: the lowest 500-4000 Hz level within the N re the previous vowel (an oral closure: a deep dip),
  and 80-500 Hz re the previous vowel.
A synth.pkl (from compare_allo.py) is measured the same way for the same contexts.
"""
from __future__ import annotations

import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAIN = Path("/Users/kohigen/Documents/vocal-tract-lab-2")
sys.path.insert(0, str(ROOT / "experiments/consonant-articulation"))
sys.path.insert(0, str(ROOT / "experiments/world-decomposition"))
import measure as M          # noqa: E402

VOW = set("aiueoAIUEO")
PKL = MAIN / "experiments/world-decomposition/out/prosody-jvs.pkl"


def context(seq, i):
    p = seq[i - 1][0] if i else "sil"
    if p in VOW:
        return "V"
    return {"sil": "#", "pau": "#"}.get(p, p)


def cats(seq):
    """[(category, i)] of the tokens of interest; seq = [(phone, a, b)] including sil."""
    out = []
    for i, (p, a, b) in enumerate(seq):
        nxt = seq[i + 1][0] if i + 1 < len(seq) else "sil"
        c = context(seq, i)
        if p in ("g", "gy", "b", "z", "j", "r", "h", "d", "m", "n") and nxt in "aiueo":
            out.append((f"{p[0]}|{'V' if c == 'V' else ('N' if c == 'N' else ('#' if c == '#' else 'other'))}", i))
        if p == "N":
            n = nxt if nxt in ("sil", "pau") else ("V" if nxt in VOW else nxt)
            grp = ("#" if n in ("sil", "pau") else "V" if n == "V" else
                   "kg" if n in ("k", "g", "ky", "gy") else "pbm" if n in ("p", "b", "m", "py", "by", "my") else
                   "tdnr" if n in ("t", "d", "n", "r", "ts", "ny", "ch", "j", "ry") else "s-h-y-w" if n in ("s", "sh", "h", "hy", "f", "y", "w", "z") else "other")
            out.append((f"N|{grp}", i))
    return out


def measure_utt(x, seq):
    sp = M.Spec(x)
    res = []
    for cat, i in cats(seq):
        p, a, b = seq[i]
        if p == "N":
            pv = seq[i - 1]
            if pv[0] not in VOW or b - a < .03:
                continue
            ms = lambda t: int(np.clip(round(t * 1000), 0, sp.n - 1))  # noqa: E731
            q = slice(ms(pv[1] + .3 * (pv[2] - pv[1])), max(ms(pv[1] + .8 * (pv[2] - pv[1])), ms(pv[1] + .3 * (pv[2] - pv[1])) + 3))
            c = slice(ms(a + .2 * (b - a)), max(ms(a + .8 * (b - a)), ms(a + .2 * (b - a)) + 3))
            m5, lo = sp.band(500, 4000), sp.band(80, 500, "lo")
            res.append((cat, {"N_dip_500_4k": float(m5[c].min() - np.median(m5[q])),
                              "N_low": float(np.median(lo[c]) - np.median(lo[q])), "dur_ms": 1000 * (b - a)}))
            continue
        v1 = seq[i + 1][2]
        o = M.token(sp, a, b, v1, {"r": "d", "h": "g", "j": "j", "z": "z"}.get(p, p if p in M.STOPS else "g"))
        o["closure"] = float("closure_ms" in o)
        if "dip_mid" in o:
            o["lenited"] = float(o["dip_mid"] > -25)
        if p in ("g", "gy", "b", "m", "n"):
            nas = M.token(sp, a, b, v1, "n")
            o |= {f"nas_{k}": v for k, v in nas.items() if k.startswith("nb_") or k == "dip_500_4k"}
        res.append((cat, o))
    return res


def speaker_job(name):
    import common as C  # noqa: PLC0415
    d = pickle.load(open(PKL, "rb"))
    rec = d["jvs"][name]
    xs = C.load_jvs(name, list(rec))
    out = []
    for u, x in xs.items():
        seq = [(p, float(a), float(b)) for p, a, b in rec[u]["spans"]]
        out += [(u, c, o) for c, o in measure_utt(x, seq)]
    return name, out


KEYS = ["closure_ms", "dip_full", "dip_mid", "lenited", "voice_min", "nas_nb_0.08k", "nas_nb_0.5k", "nas_nb_1k", "nas_nb_2k", "nas_dip_500_4k", "N_dip_500_4k", "N_low", "dur_ms"]


def summarise(rows):
    """rows: [(category, measures)] -> {category: {key: (median, n)}}"""
    by = {}
    for c, o in rows:
        for k in KEYS:
            if k in o:
                by.setdefault(c, {}).setdefault(k, []).append(o[k])
    return {c: {k: [float(np.median(v)) if k != "lenited" else float(np.mean(v)), len(v)] for k, v in d.items()}
            for c, d in sorted(by.items())}


if __name__ == "__main__":
    d = pickle.load(open(PKL, "rb"))
    names = sorted(d["jvs"])
    with ProcessPoolExecutor(8) as ex:
        res = dict(ex.map(speaker_job, names))
    rows = [(c, o) for n in res for _, c, o in res[n]]
    S = summarise(rows)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/jvs-allophones.json").write_text(json.dumps(S, ensure_ascii=False, indent=1))
    for c, v in S.items():
        print(f"{c:10s} " + "  ".join(f"{k} {m:7.1f} (n={n})" for k, (m, n) in v.items()))
