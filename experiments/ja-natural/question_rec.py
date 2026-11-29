"""The ends of questions in a recording of the user (not in git), against the rules.

    build-mac/py.sh experiments/ja-natural/question_rec.py <recording.m4a>   -> results/question-rec.json

Boundaries are set by hand (LABELS) from the spectrogram, the 0-400 Hz / 1-4 kHz band energies
and the F0: the HMMs of consonant-articulation/align.py (trained on JVS) did not align this
recording, which is noisier. Measured per question:

- durations: the last mora (from its consonant) and the one before it, against the mean mora of
  the rest of the breath group;
- F0 (Harvest + StoneMask, frames within 30 dB of the loudest kept) in semitones re the breath
  group's median, in the last vowel only: at its centre, its lowest point, its end (median of the
  last 30 ms), where the rise starts (the last frame within 1 st of the lowest) as a fraction of
  the vowel.

The same numbers are taken from the synthesized F0 (rules before and ja-1.2.0, by their segment
times). Only numbers are written.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyworld as pw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# text of the question breath group: (start of the group, start of the mora before the last,
# start of the last mora, start of its vowel, end of its vowel), s in kotokay-question-ending.m4a
QUESTIONS = ["そうですか？", "本当に？", "え、そうなの？それ、誰から聞いたの？", "それで、どうしたの？"]
CUTS = [(1.55, 2.50), (3.30, 4.15), (6.60, 9.20), (10.75, 12.25)]
LABELS = [
    # sentence, group, moras, times
    (0, "そうですか？", 5, (1.63, 1.99, 2.065, 2.135, 2.35)),
    (1, "本当に？", 5, (3.39, 3.65, 3.745, 3.80, 3.955)),
    (2, "そうなの？", 4, (6.97, 7.17, 7.275, 7.33, 7.49)),
    (2, "誰から聞いたの？", 8, (7.98, 8.70, 8.79, 8.84, 8.965)),
    (3, "どうしたの？", 5, (11.37, 11.705, 11.845, 11.87, 12.075)),
]


def read(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "44100",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64), 44100


def f0_track(x, sr):
    f0, t = pw.harvest(x, sr, f0_floor=90, f0_ceil=700, frame_period=2.5)
    f0 = pw.stonemask(x, f0, t, sr)
    h = int(.01 * sr)
    e = np.array([np.sqrt(np.mean(x[max(0, int(tt * sr) - h // 2):int(tt * sr) + h // 2] ** 2) + 1e-12) for tt in t])
    db = 20 * np.log10(e)
    f0[db < db.max() - 30] = 0
    return t, f0


def contour(t, f0, g0, pv, a, va, b):
    """The F0 numbers of one question end, from a track t -> Hz (0: unvoiced), median-smoothed
    over 5 frames. "end" is the median of the last 30 ms of the vowel; "tail" the same over the
    voiced frames up to 60 ms after it (the decaying voice, kept by the 30 dB gate; Harvest is
    less sure there)."""
    from scipy.signal import medfilt  # noqa: PLC0415
    v = f0 > 0
    ref = np.median(f0[v & (t >= g0) & (t <= b)])
    wt = v & (t >= va) & (t <= b + .06)
    tt, y = t[wt], medfilt(12 * np.log2(f0[wt] / ref), 5)
    yt = float(np.median(y[tt >= tt[-1] - .03]))
    tt, y = tt[tt <= b], y[tt <= b]
    near = np.abs(tt - (va + b) / 2) < .015
    yc = float(np.median(y[near])) if near.any() else float("nan")
    ye = float(np.median(y[tt >= b - .03]))
    k_lo = int(np.argmin(y[tt < b - .03])) if (tt < b - .03).any() else 0
    lo = float(y[k_lo])
    k0 = max(i for i in range(k_lo, len(y)) if y[i] <= lo + 1.0 and tt[i] < b - .03)
    vowel = b - va
    return {"f0_centre_st": round(yc, 1), "f0_low_st": round(lo, 1), "f0_end_st": round(ye, 1),
            "rise_st": round(ye - lo, 1), "end_re_centre_st": round(ye - yc, 1),
            "rise_from": round((tt[k0] - va) / vowel, 2),
            "f0_tail_st": round(yt, 1), "tail_re_centre_st": round(yt - yc, 1)}


def durations(g0, n, pv, a, b):
    rest = (pv - g0) / (n - 2)
    return {"last_ms": round(1000 * (b - a)), "prev_ms": round(1000 * (a - pv)), "mean_other_ms": round(1000 * rest),
            "last_ratio": round((b - a) / rest, 2), "prev_ratio": round((a - pv) / rest, 2)}


def synth_rows(p, label):
    """The same numbers from the synthesized F0 (no audio needed): segment times give the labels."""
    import render as R  # noqa: PLC0415
    import ja120  # noqa: PLC0415
    import f0_rules as F  # noqa: PLC0415
    model, _ = R.speak.load_model()
    out = []
    for si, group, n, _ in LABELS:
        text = QUESTIONS[si]
        b = ja120.intermediate(text, model, f0=p)
        moras = [(u, s) for u, s in zip(b["units"], b["spans"]) if isinstance(u, R.speak.Mora)]
        ends = F.breath_last_moras(b["units"])
        q = [k for g, k in enumerate(ends) if F._is_question(F.marks(text, b["units"])[g])]
        k = q[0] if group in ("そうですか？", "本当に？", "そうなの？", "どうしたの？") else q[-1]
        (_, (a, e)), (_, (pv, _)), (_, (g0, _)) = moras[k], moras[k - 1], moras[k - n + 1]
        own = [s for s in b["segments"] if a - 1e-6 <= s.t0 < e - 1e-6]
        va = own[-1].t0
        t = np.arange(g0, e, .0025)
        f0 = b["f0"](t)
        out.append({"rules": label, "group": group} | durations(g0, n, pv, a, e) | contour(t, f0, g0, pv, a, va, e))
    return out


def main():
    import f0_rules as F  # noqa: PLC0415
    x, sr = read(Path(sys.argv[1]))
    rows = []
    for si, group, n, (g0, pv, a, va, b) in LABELS:
        c0, c1 = CUTS[si]
        t, f0 = f0_track(x[int(c0 * sr):int(c1 * sr)], sr)
        t = t + c0
        rows.append({"rules": "録音", "group": group} | durations(g0, n, pv, a, b) | contour(t, f0, g0, pv, a, va, b))
    before = F.F0_RULES | {"question_stretch": 1.0, "rise_from": .35, "rise_from_no": .35}
    rows += synth_rows(before, "前") + synth_rows(F.F0_RULES, "ja-1.2.0")
    for r in rows:
        print(f"{r['rules']:8s} {r['group']:10s} last {r['last_ms']:3d} ms {r['last_ratio']:4.2f}x prev {r['prev_ratio']:4.2f}x | "
              f"centre {r['f0_centre_st']:+5.1f} low {r['f0_low_st']:+5.1f} end {r['f0_end_st']:+5.1f} "
              f"end-centre {r['end_re_centre_st']:+5.1f} tail-centre {r['tail_re_centre_st']:+5.1f} rise {r['rise_st']:4.1f} from {r['rise_from']:+.2f}")
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/question-rec.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
