"""Candidates of glottal_control on sentences with the learned F0 (flips.MORE, 7 sentences).

    VTL_F0_MODEL=.../f0-model.pkl ./run.sh ctl_eval.py [name ...]   -> table, results/ctl-eval.json

Per candidate: F0 error inside vowels (share of 10 ms windows off by more than 1 st, 95th
percentile, maximum, mean), the slope of the level on F0 (dB/st, as jvs_level_f0.py: JVS women
+0.70), and the AC of the flow in vowels above 300 Hz. The scores are those of flips.learned
(v1.4.1, learned F0) edited by glottal_control.
"""
import json, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import diag, flips, glottal_control as gc
import jvs_level_f0

HERE = Path(__file__).resolve().parent
SRC = diag.OUT / "learned-fulkhisa-kanon-v1-4-1"
OUT = diag.OUT / "ctl"
SPK = HERE.parents[1] / "speakers/fulkhisa-kanon"

K1 = gc.OPEN_LOOP_K1
CANDS = {
    "base": dict(params={"pressure": {"enabled": False}}),
    "k1": dict(params={}),
    "k1-precomp": dict(params={"f0": {"enabled": True}}),
    "k1-precomp-g01": dict(params={"f0": {"enabled": True}}, static=("s18=0.1",)),
    "k1-precomp-g0": dict(params={"f0": {"enabled": True}}, static=("s18=0",)),
    "k1-g01": dict(params={}, static=("s18=0.1",)),
    "k1-smooth": dict(params={"pressure": {"smooth_s": .1, "step_s": .01}}),
    "k1.5-smooth": dict(params={"pressure": {"k": 1.5, "smooth_s": .1, "step_s": .01}}),
    "k2-smooth": dict(params={"pressure": {"k": 2.0, "smooth_s": .1, "step_s": .01}}),
    "k1-smooth-floor": dict(params={"pressure": {"smooth_s": .1, "step_s": .01, "consonant_floor": 1.0}}),
}
P15 = {"k": 1.5, "smooth_s": .1, "step_s": .01, "consonant_floor": 1.0}
LADDER = HERE / "build/speakers/ladder.speaker"
CANDS["k1.5-nofloor"] = dict(params={"pressure": dict(P15, consonant_floor=None)}, speaker=LADDER)
for sh in (0, 5):
    sfx = f"+{sh}st" if sh else ""
    CANDS[f"base{sfx}"] = dict(params={"pressure": {"enabled": False}}, shift=sh)
    CANDS[f"k1.5{sfx}"] = dict(params={"pressure": P15}, shift=sh, speaker=LADDER)
    CANDS[f"k1.5-chestkeep{sfx}"] = dict(params={"pressure": P15, "register": {"enabled": True, "ta_high": .60, "break_hz": 330}},
                                         shift=sh, speaker=LADDER)
    CANDS[f"k1.5-chesthold{sfx}"] = dict(params={"pressure": P15, "register": {"enabled": True, "ta_high": .55, "break_hz": 380}},
                                         shift=sh, speaker=LADDER)


def shifted(seqs, st):
    if not st:
        return seqs
    seqs = dict(seqs)
    seqs["f0-gestures"] = tuple((f"{float(g[0]) + st:.6f}",) + tuple(g[1:]) for g in seqs["f0-gestures"])
    return seqs


def run(name, c):
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    speaker = Path(c.get("speaker", diag.SPEAKER))
    for k in flips.MORE:
        t = (SRC / f"{k}.ges").read_text()
        src = shifted(gc.read_ges(t), c.get("shift", 0))
        (d / f"{k}.want.ges").write_text(gc.write_ges(t, src))
        (d / f"{k}.ges").write_text(gc.write_ges(t, gc.control(src, c["params"])))
        shutil.copy(SRC / f"{k}.seg", d / f"{k}.seg")
    with ThreadPoolExecutor(7) as ex:
        logs = dict(zip(flips.MORE, ex.map(lambda k: diag.probe(d / f"{k}.ges", d / f"{k}.f32", speaker, c.get("static", ())), flips.MORE)))
    errs, slopes, ac_hi, jumps, bias = [], [], [], [], []
    for k, L in logs.items():
        seg = diag.read_seg(d / f"{k}.seg")
        want = gc.f0_function(gc.read_ges((d / f"{k}.want.ges").read_text()))   # desired F0, before the correction
        for n, a, b in seg:
            if n in "aieoM" and b - a > .05:
                ev = []
                for r in flips.cycles(L, a + .01, b - .01, win=.01, hop=.005):
                    if r["f0"] > 0:
                        ev.append(12 * np.log2(r["f0"] / float(want(r["t"] + .005)[0])))
                        if r["target"] > 300:
                            ac_hi.append(r["ac"])
                if ev:
                    errs += ev
                    m = float(np.median(ev))
                    bias.append(m)
                    jumps += [x - m for x in ev]        # deviation from the vowel's own offset
        slopes.append(jvs_level_f0.slope(resample_poly(L["audio"], 1, 3)))
    e = np.array(errs)
    j = np.array(jumps)
    return dict(jump1=float(np.mean(abs(j) > 1) * 100), jump_p95=float(np.percentile(abs(j), 95)),
                bias=float(np.median(np.abs(bias))), over1=float(np.mean(abs(e) > 1) * 100), p95=float(np.percentile(abs(e), 95)), max=float(abs(e).max()),
                mean=float(e.mean()), level_slope=float(np.nanmedian(slopes)), ac_hi=float(np.median(ac_hi)) if ac_hi else None)


def main(names):
    res = {}
    path = HERE / "results/ctl-eval.json"
    if path.exists():
        res = json.loads(path.read_text())
    for n in names or CANDS:
        res[n] = run(n, CANDS[n])
        r = res[n]
        print(f"{n:22} jumps>1st {r['jump1']:4.1f}% p95 {r['jump_p95']:.2f} | vowel offset {r['bias']:.2f} | "
              f"|err|>1st {r['over1']:5.1f}%  max {r['max']:5.1f}  mean {r['mean']:+.2f} st  "
              f"level/F0 {r['level_slope']:+.2f} dB/st  AC>300Hz {r['ac_hi']}", flush=True)
    path.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
