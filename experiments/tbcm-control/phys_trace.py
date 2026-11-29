"""Where the physiological-mode F0 leaves the target in one sentence, with the glottis behind it.

    ./run.sh phys_trace.py           -> per-vowel error and 10 ms traces around chosen syllables

The sentence is rendered with the learned F0 (flips/accent), shifted by 0 and +5 semitones, and
synthesized with noygmae-b phys (CT from the F0 table, feedback) and v1.4.1 (F0 control).
"""
import numpy as np
from pathlib import Path
import diag, flips, ctl_eval
import glottal_control as gc

HERE = Path(__file__).resolve().parent
TEXT = "コーヒーを飲みながら、本を読むのが好きです。"
SPK = {"phys": HERE.parents[1] / "speakers/noygmae-b/noygmae-b-v1-0-0-phys.speaker",
       "v1.4.1": diag.SPEAKER}
OUT = diag.OUT / "phys-trace"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / "src"
    diag.accent.render(TEXT, stem, speaker=diag.SPEAKER, f0_model="auto")
    seg = diag.read_seg(stem.with_suffix(".seg"))
    t = stem.with_suffix(".ges").read_text()
    logs = {}
    for sh in (0, 5):
        g = OUT / f"s{sh}.ges"
        g.write_text(gc.write_ges(t, ctl_eval.shifted(gc.read_ges(t), sh)))
        for name, spk in SPK.items():
            logs[(name, sh)] = diag.probe(g, OUT / f"{name}-{sh}.f32", spk)
    print("segments:", " ".join(f"{n}" for n, a, b in seg))
    print("\nper vowel: median error st  (phys +0, phys +5, v1.4.1 +0)")
    for j, (n, a, b) in enumerate(seg):
        if n not in "aieoM" or b - a < .04:
            continue
        cells = []
        for key in (("phys", 0), ("phys", 5), ("v1.4.1", 0)):
            ev = [12 * np.log2(r["f0"] / r["target"]) for r in flips.cycles(logs[key], a + .01, b - .01, win=.01, hop=.005) if r["f0"] > 0]
            cells.append(f"{np.median(ev):+5.2f}" if ev else "  -  ")
        prev = seg[j - 1][0] if j else ""
        print(f"  {prev:>3}+{n:<2} {a:5.2f}-{b:5.2f}  " + "  ".join(cells))
    return logs, seg


def trace(logs, seg, a, b, key):
    L = logs[key]
    print(f"\n{key}: {a:.2f}-{b:.2f} s  (time, segment, target Hz, F0 Hz, err st, TA, LCA, IA, PCA, CT, strain, pressure Pa)")
    for t in np.arange(a, b, .01):
        i = int(t * diag.FS)
        s = next((n for n, x, y in seg if x <= t < y), "")
        f0 = L["measured_f0"][i]
        tg = L["f0"][i]
        err = 12 * np.log2(f0 / tg) if f0 > 0 and tg > 0 else float("nan")
        print(f"  {t:5.2f} {s:>3} {tg:6.1f} {f0:6.1f} {err:+5.2f}  {L['ta'][i]:.3f} {L['lca'][i]:.3f} {L['ia'][i]:.3f} "
              f"{L['pca'][i]:.3f} {L['ct'][i]:.3f} {L['strain'][i]:+.3f} {L['pressure'][i] / 10:6.0f}")


if __name__ == "__main__":
    logs, seg = main()
    import sys
    for w in sys.argv[1:]:
        a, b, k, sh = w.split(":")
        trace(logs, seg, float(a), float(b), (k, int(sh)))
