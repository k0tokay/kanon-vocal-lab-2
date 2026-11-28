"""Register candidates of glottal_control on slow glides (150 -> 480 Hz, /a/ and /i/), with the
pressure law of the candidate. Speaker: v1.4.1-register with the TA ladder (make_ladder.py).

    ./run.sh reg_eval.py [name ...]     -> per F0 band: contact, H1-H2, AC, F0 error; results/reg-eval.json
"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import diag, flips, glottal_control as gc

HERE = Path(__file__).resolve().parent
LADDER = HERE / "build/speakers/ladder.speaker"
PRESS = {"k": 1.5, "smooth_s": .1, "step_s": .01, "consonant_floor": 1.0}
CANDS = {
    "modal": {"pressure": PRESS},
    "chest-keep": {"pressure": PRESS, "register": {"enabled": True, "ta_high": .60, "break_hz": 330, "width_st": 2}},
    "chest-hold": {"pressure": PRESS, "register": {"enabled": True, "ta_high": .55, "break_hz": 380, "width_st": 2}},
    "mix": {"pressure": PRESS, "register": {"enabled": True, "ta_high": .30, "break_hz": 380, "width_st": 2}},
    "falsetto": {"pressure": PRESS, "register": {"enabled": True, "ta_high": .15, "break_hz": 330, "width_st": 1.5,
                                                 "hysteresis_st": 2}},
    "modal-k0": {"pressure": {"enabled": False}},
}
BANDS = [180, 220, 260, 300, 340, 380, 420, 460]


def glide(vowel, params, name):
    g, a, b = flips.glide_ges(vowel, 150, 480, LADDER, dur=3.0, name=f"reg-{name}")
    t = g.read_text()
    g.write_text(gc.write_ges(t, gc.control(gc.read_ges(t), params)))
    return g, a, b


def bands(L, g, a, b):
    want = gc.f0_function(gc.read_ges(g.read_text()))     # after control: the f0 tier is unchanged here
    mid = a + (b - a) / 2
    out = {}
    for c in BANDS:
        # the time on the way up where the target passes c (st linear in time)
        t = a + (np.log2(c / 150) / np.log2(480 / 150)) * (mid - a)
        m = diag.measure(L, t - .02, t + .02)
        mf = np.median(L["measured_f0"][int((t - .02) * diag.FS):int((t + .02) * diag.FS)])
        out[c] = dict(cq=float(np.mean(L["contact"][int((t - .02) * diag.FS):int((t + .02) * diag.FS)] > 1e-4)),
                      h1h2=float(m["h1h2"]), ac=float(m["ac"]), ta=float(m["ta"]), pressure=float(m["pressure"]),
                      err=float(12 * np.log2(mf / float(want(t)[0]))) if mf > 0 else None)
    return out


def main(names):
    path = HERE / "results/reg-eval.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    for n in names or CANDS:
        made = [(v, *glide(v, CANDS[n], n)) for v in ("a", "i")]
        with ThreadPoolExecutor(2) as ex:
            logs = list(ex.map(lambda x: diag.probe(x[1], x[1].with_suffix(".f32"), LADDER), made))
        res[n] = {v: {str(c): d for c, d in bands(L, g, a, b).items()} for (v, g, a, b), L in zip(made, logs)}
        print(f"\n== {n}")
        print("F0   " + "".join(f"{'/' + v + '/ cq  H1-H2   AC  err':>32}" for v in ("a", "i")))
        for c in BANDS:
            cells = []
            for v in ("a", "i"):
                d = res[n][v][str(c)]
                e = "  off" if d["err"] is None else f"{d['err']:+5.2f}"
                cells.append(f"   TA {d['ta']:.2f} {d['cq']:.2f} {d['h1h2']:6.1f} {d['ac']:5.0f} {e}")
            print(f"{c:<5}" + "".join(cells))
    path.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
