"""Each allophone rule on its own, and all proposed together, against ja-1.1.4: the five sentences of
world-decomposition measured as consonant-articulation/compare.py does (z against 51 JVS women), and
by context as jvs_allophones.py.

    build-mac/py.sh experiments/ja-natural/compare_allo.py          -> results/compare-allo.json, out/compare/*.wav
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render as R                     # noqa: E402  (puts app/ on the path)
import allophones as A                 # noqa: E402
from jvs_allophones import MAIN, cats, measure_utt, summarise  # noqa: E402

sys.path.insert(0, str(R.ROOT / "experiments/consonant-articulation"))
import compare as CMP                  # noqa: E402
import common as C                     # noqa: E402

CMP.OUT = MAIN / "experiments/consonant-articulation/out"
CONDITIONS = {
    "v1.1.4": {},
    "g=fric": {"g": "fric"}, "g=nasal": {"g": "nasal"}, "b=fric": {"b": "fric"},
    "z_affricate": {"z_affricate": True}, "N_place": {"N_place": True}, "N_place+M": {"N_place": True, "N_vowel": "M"}, "N_final": {"N_final": "nasal-vowel"},
    "r_initial": {"r_initial": True}, "h_voiced": {"h_voiced": True},
    "proposed": A.ALLO,
}
CLASSES = CMP.CLASSES | {"ん N": ["N"]}
CMP.CLASSES = CLASSES


def phone_spans(b):
    """[(phone, a, b)] of OpenJTalk phones with sil (as consonant-articulation/compare.synth)."""
    out = []
    for q, (s, e) in zip(b["units"], b["spans"]):
        if not isinstance(q, R.speak.Mora):
            out.append(("sil", s, e))
            continue
        if q.consonant:
            own = [g for g in b["segments"] if s - 1e-6 <= g.t0 < e - 1e-6]
            k = own[-1]
            out += [(q.consonant, s, k.t0), (q.vowel, k.t0, e)]
        else:
            out.append((q.vowel, s, e))
    return out


def synth16(text, allo, wav=None):
    b = R.build(text, allo)
    x, sr = R.synth(b)
    if wav:
        R.write_wav(wav, x, sr)
    return C.level(C.to16(x, sr)), phone_spans(b)


if __name__ == "__main__":
    pop = CMP.collect_jvs()
    res, ctx = {}, {}
    for name, allo in CONDITIONS.items():
        S, rows = {}, []
        for u, text in C.SENTENCES.items():
            x, sp = synth16(text, allo, HERE / f"out/compare/{u}-{name}.wav")
            S[u] = CMP.measure_one((x, [p for p in sp if p[0] != "sil"]))
            rows += measure_utt(x, sp)
        res[name] = CMP.table(S, pop)
        ctx[name] = summarise(rows)
        print(name, "done", flush=True)
    out = {"z": res, "context": ctx}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/compare-allo.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    keys = ["closure_ms", "dip_full", "dip_mid", "voice_min", "burst_mid", "vot_ms", "fric_ms", "nb_0.5k", "nb_1k", "dip_500_4k"]
    for c in CLASSES:
        print(f"== {c}")
        for k in keys:
            r = [res[n][c].get(k) for n in CONDITIONS]
            if r[0]:
                print(f"  {k:11s} JVS {r[0]['jvs']:7.1f} n={r[0]['n']:2d} | " +
                      " ".join(f"{n} {q['z']:+5.1f}" for n, q in zip(CONDITIONS, r) if q))
    for n in CONDITIONS:
        m = [abs(v["z"]) for c in res[n].values() for v in c.values()]
        print(f"{n:12s} mean |z| over all {np.mean(m):.3f} (n={len(m)})")
