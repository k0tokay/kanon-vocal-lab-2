"""How the level follows F0 in JVS women: within each utterance, the regression slope of the
frame level (dB) on F0 (st), voiced frames only. The target for the pressure law p ~ F0^k.

    ./run.sh jvs_level_f0.py      -> slopes (dB/st): median over speakers, quartiles
"""
import json
from pathlib import Path
import numpy as np
import pyworld

ROOT = Path(__file__).resolve().parents[2]
JVS = Path("/Users/kohigen/Documents/vocal-tract-lab-2/.claude/worktrees/voice-articulation-parameter-estimation-89f316/experiments/anatomy-inversion/data/jvs-v1")
SR = 16000


def slope(x):
    x = x.astype(np.float64)
    f0, t = pyworld.dio(x, SR, frame_period=10, f0_floor=100, f0_ceil=600)
    f0 = pyworld.stonemask(x, f0, t, SR)
    n = int(.025 * SR)
    lev = np.array([10 * np.log10(np.mean(x[int(tt * SR) - n // 2:int(tt * SR) + n // 2] ** 2) + 1e-12)
                    if int(tt * SR) - n // 2 >= 0 else -120 for tt in t])
    v = (f0 > 0) & (lev > lev.max() - 30)
    if v.sum() < 30:
        return np.nan
    st = 12 * np.log2(f0[v])
    return np.polyfit(st - st.mean(), lev[v], 1)[0]


def main(n_utt=20):
    meta = json.loads((JVS / "meta.json").read_text())
    per = {}
    for i, name in enumerate(meta["speaker_names"]):
        if meta["tags"][name]["gender"] != "F":
            continue
        d = np.load(JVS / f"spk{i:03d}.npz")
        ends = np.cumsum(d["audio_len"])
        s = [slope(d["audio"][ends[j] - d["audio_len"][j]:ends[j]]) for j in range(n_utt)]
        per[name] = float(np.nanmedian(s))
    v = np.array(list(per.values()))
    print(f"JVS women {len(v)}: level vs F0 within utterances, median {np.median(v):+.2f} dB/st, "
          f"quartiles {np.percentile(v, 25):+.2f} / {np.percentile(v, 75):+.2f}")
    (Path(__file__).parent / "results/jvs-level-f0.json").write_text(json.dumps(per, indent=1))


if __name__ == "__main__":
    main()
