"""Automatic naturalness score (UTMOS22 strong) of the candidates and of JVS.

    build-mac/mos-venv/bin/python mos.py      -> results/mos.json, printed table

UTMOS22 strong (Saeki et al. 2022) is read from the reviewed copy of tarepan/SpeechMOS v1.2.0
in build-mac/third-party/SpeechMOS and its weights in build-mac/third-party/weights (no
torch.hub, weights_only loading). It was trained on English TTS and VC (BVCC), so the scores
of articulatory synthesis are out of its domain: they serve to rank variants, and only as far
as they agree with listening.

References: 51 JVS women (3 utterances each), and the same utterances degraded (low pass at
4 kHz, noise at 20 dB SNR, the F0 period jittered by resampling chunks) to see that the score
reacts at all.
"""
import json, sys
from pathlib import Path
import numpy as np
import torch
from scipy.signal import butter, sosfiltfilt, resample_poly

HERE = Path(__file__).resolve().parent
ROOT = Path("/Users/kohigen/Documents/vocal-tract-lab-2")
sys.path.insert(0, str(ROOT / "build-mac/third-party/SpeechMOS"))
from speechmos.utmos22.strong.model import UTMOS22Strong      # noqa: E402

WEIGHTS = ROOT / "build-mac/third-party/weights/utmos22_strong_step7459_v1.pt"
JVS = ROOT / ".claude/worktrees/voice-articulation-parameter-estimation-89f316/experiments/anatomy-inversion/data/jvs-v1"
DIAG = HERE / "build/diag"
VARIANTS = ["base", "a_matched", "e_fastclose_late15", "c_press1", "ace_all", "a_register",
            "a_allmodal", "b_flatf0", "c_press2", "d_speed4", "d_speed20", "d_tau5", "d_tau20", "n_quiet"]
SENT = ["tenki", "ame", "kanon"]


def model():
    m = UTMOS22Strong()
    m.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True))
    return m.eval()


SHIFTS = (0, .013, .031, .057, .1)     # s of leading silence; one utterance varies by SD ~.05 over these


def score(m, x, sr, shifts=SHIFTS):
    """Mean over a few leading silences (the score of one rendering jitters by about .05)."""
    x = np.asarray(x, dtype=np.float32)
    x = x / max(1e-9, np.sqrt(np.mean(x ** 2))) * .05          # same level for all
    out = []
    with torch.no_grad():
        for d in shifts:
            y = np.concatenate([np.zeros(int(sr * d), dtype=np.float32), x])
            out.append(float(m(torch.from_numpy(y)[None], sr)[0]))
    return float(np.mean(out))


def jvs_women(n_utt=3):
    meta = json.loads((JVS / "meta.json").read_text())
    names = [k for k, v in meta["tags"].items() if v["gender"] == "F"]
    for i, name in enumerate(meta["speaker_names"]):
        if name not in names:
            continue
        d = np.load(JVS / f"spk{i:03d}.npz")
        ends = np.cumsum(d["audio_len"])
        for j in range(n_utt):
            yield name, d["audio"][ends[j] - d["audio_len"][j]:ends[j]]


def degrade(x, kind, sr=16000, rng=np.random.default_rng(0)):
    if kind == "lp4k":
        return sosfiltfilt(butter(8, 4000, fs=sr, output="sos"), x)
    if kind == "noise20":
        return x + rng.normal(0, np.sqrt(np.mean(x ** 2)) / 10, len(x))
    if kind == "jitter":      # chunks of 10 ms resampled by +-3 %
        out, n = [], 160
        for i in range(0, len(x), n):
            r = int(rng.integers(97, 104))
            out.append(resample_poly(x[i:i + n], r, 100))
        return np.concatenate(out)
    raise ValueError(kind)


def main():
    torch.set_num_threads(8)
    m = model()
    res = {"jvs": {}, "jvs_degraded": {}, "kanon": {}}
    for name, x in jvs_women():
        res["jvs"].setdefault(name, []).append(score(m, x, 16000, shifts=(0,)))
        if len(res["jvs"]) <= 10:
            for k in ("lp4k", "noise20", "jitter"):
                res["jvs_degraded"].setdefault(k, []).append(score(m, degrade(x, k), 16000, shifts=(0,)))
    for v in VARIANTS:
        for s in SENT:
            p = DIAG / v / f"{s}.f32"      # the probe log; the .wav there is before the score edits
            if p.exists():
                x = np.fromfile(p, dtype=np.float32).reshape(-1, 17)[:, 0]
                res["kanon"].setdefault(v, {})[s] = score(m, x, 48000)
    # pairs the user has judged by listening (first = preferred): accent vs monotone, TBCM vs v1.1.0
    from scipy.io import wavfile
    pairs = {"accent>monotone": [(ROOT / f"experiments/japanese-accent/results/{k}.wav",
                                  ROOT / f"experiments/japanese-accent/results/{k}-monotone.wav")
                                 for k in ("tenki", "ame", "hashi-bridge", "hashi-chopsticks", "hashi-edge")],
             "TBCM>v1.1.0": [(ROOT / f"experiments/tbcm-glottis/results/{b}", ROOT / f"experiments/tbcm-glottis/results/{a}")
                             for b, a in (("02_文_tenki_TBCM.wav", "01_文_tenki_v1.1.0.wav"),
                                          ("04_文_ame_TBCM.wav", "03_文_ame_v1.1.0.wav"))]}
    res["judged"] = {}
    for k, ps in pairs.items():
        for good, bad in ps:
            sc = []
            for q in (good, bad):
                sr, x = wavfile.read(q)
                x = x.astype(float) / 32768
                sc.append(score(m, x if x.ndim == 1 else x.mean(1), sr))
            res["judged"].setdefault(k, []).append([good.stem, *sc])
    (HERE / "results/mos.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))

    j = np.array([np.mean(v) for v in res["jvs"].values()])
    print(f"JVS women ({len(j)}): mean {j.mean():.2f}, min {j.min():.2f}, max {j.max():.2f}")
    for k, v in res["jvs_degraded"].items():
        print(f"  degraded {k:8} {np.mean(v):.2f}  (first 10 speakers)")
    for k, v in res["judged"].items():
        for name, g, b in v:
            print(f"  judged {k:16} {name:22} {g:.2f} vs {b:.2f}  {'agrees' if g > b else 'DISAGREES'}")
    print(f"{'variant':20} " + " ".join(f"{s:>6}" for s in SENT) + "   mean")
    for v, d in res["kanon"].items():
        print(f"{v:20} " + " ".join(f"{d.get(s, np.nan):6.2f}" for s in SENT) + f"  {np.mean(list(d.values())):5.2f}")


if __name__ == "__main__":
    main()
