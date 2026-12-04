"""A speaker on slow glides up and down (150 -> 480 -> 150 Hz, 4 s), /a/ /i/ /u/: per 60 ms window
the target F0, the register state (TA, LCA, pressure), H1-H2, c and the label; the glides as WAV.

    ./run.sh glide_check.py speaker.speaker out_dir
"""
import sys, wave
from pathlib import Path
import numpy as np
import diag, flips, space as S


def main():
    spk, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for v in "aiu":
        g, a, b = flips.glide_ges(v, 150, 480, spk, dur=4.0, name=f"glide-{spk.stem}")
        L = diag.probe(g, out / f"glide-{v}.log", spk)
        y = L["audio"] / (np.abs(L["audio"]).max() + 1e-9) * .89
        with wave.open(str(out / f"glide-{v}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(diag.FS)
            w.writeframes((y * 32767).astype("<i2").tobytes())
        (out / f"glide-{v}.log").unlink()
        rows = []
        for t in np.arange(a, b - .06, .06):
            m = diag.measure(L, t, t + .06)
            d = {k: np.array([x]) for k, x in dict(h1h2=m["h1h2"], ta=m["ta"]).items()}
            m["c"] = float(S.chestness(d)[0])
            m["c_sound"] = float(1 / (1 + np.exp(-(S.TH["h1h2_mid"] - m["h1h2"]) / S.TH["h1h2_scale"])))
            m["t"] = t
            rows.append(m)
        print(f"/{v}/   t s  F0 Hz  dir   TA   LCA   Pa    H1-H2  c(TA含む) c(音)")
        mid = (a + b) / 2
        for m in rows[::3]:
            print(f"      {m['t']:4.2f} {m['f0_target']:6.0f}  {'up' if m['t'] < mid else 'dn'}  {m['ta']:.2f} {m['lca']:.2f} "
                  f"{m['pressure'] / 10:5.0f}  {m['h1h2']:6.1f}   {m['c']:.2f}    {m['c_sound']:.2f}")


if __name__ == "__main__":
    main()
