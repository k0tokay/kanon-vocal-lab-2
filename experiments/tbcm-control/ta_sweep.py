"""Register by TA at fixed F0: steady vowels at several F0 and TA of the modal shape, with the
lung pressure following F0 (k = 1). How chest-like (high TA) can the voice stay at high F0?

    ./run.sh ta_sweep.py [k] [vowels]     -> table, build/ta-sweep.json
"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import diag, variants

F0 = [180, 220, 270, 320, 380, 440]
TA = [0.10, 0.25, 0.455, 0.65, 0.85]


def main(k=1.0, vowels=("a", "i")):
    jobs = {}
    spk = {ta: variants.make_speaker(f"ta{int(ta*1000):03d}", {"modal": dict(ta=ta)}) for ta in TA}
    for ta in TA:
        for v in vowels:
            for f in F0:
                g = diag.steady(v, f, dict(name=f"ta-sweep/ta{int(ta*1000):03d}-k{k}"), spk[ta])
                if k:
                    variants.edit_xml(variants.pressure_follows_f0(k))(g, None)
                jobs[(ta, v, f)] = g
    with ThreadPoolExecutor(8) as ex:
        fut = {key: ex.submit(diag.probe, g, g.with_suffix(".f32"), spk[key[0]]) for key, g in jobs.items()}
        res = {key: diag.measure(f.result(), .45, .85) for key, f in fut.items()}
    for kk in ("f0_err", "cq", "h1h2", "drop", "level", "ac", "strain"):
        print(f"\n== {kk} (mean over {', '.join(vowels)}), rows TA, columns F0")
        print("TA     " + "".join(f"{f:>8}" for f in F0))
        for ta in TA:
            print(f"{ta:<7}" + "".join(f"{np.mean([res[(ta, v, f)][kk] for v in vowels]):8.2f}" for f in F0))
    (diag.HERE / "build/ta-sweep.json").write_text(json.dumps({f"{a}|{b}|{c}": r for (a, b, c), r in res.items()}))
    return res


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 1.0, tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else ("a", "i"))
