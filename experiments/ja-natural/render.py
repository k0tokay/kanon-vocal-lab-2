"""Text -> wav with app_core.speak (rules ja-1.1.4, the learned F0) and the allophones of `allophones.py`.

    build-mac/py.sh experiments/ja-natural/render.py "<text>" out.wav [key=value ...]   e.g. g=nasal N_place=1
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(HERE))

from app_core import speak, xmltree          # noqa: E402
from app_core.score import Score             # noqa: E402
from app_core.speaker import Speaker         # noqa: E402
from app_core.vtl import backend             # noqa: E402

import allophones                            # noqa: E402

SPEAKER = Path(os.environ.get("VTL_SPEAKER", ROOT / "speakers/noygmae-a/noygmae-a-v1-0-0.speaker"))
_speakers: dict = {}


def speaker(path=SPEAKER):
    p = str(path)
    if p not in _speakers:
        _speakers[p] = Speaker.load(p)
    return _speakers[p]


def build(text, allo=None, rate=1.0, f0="learned", f0_fn=None, units=None, lengthen=None):
    """The intermediate of speak.intermediate (no edits), with the allophones.
    f0_fn(units, spans, segments) -> t -> Hz replaces the F0 when given.
    lengthen: F0_RULES-like settings for f0_rules.question_lengthen (None: none)."""
    units = units if units is not None else speak.parse_cached(text)
    segments, spans = speak.to_segments(units, rate=rate, japanese=True)
    if lengthen:
        import f0_rules  # noqa: PLC0415
        segments, spans = f0_rules.question_lengthen(text, units, spans, segments, lengthen)
    segments = allophones.apply(units, spans, segments, allo or {})
    if f0_fn is not None:
        fn = f0_fn(units, spans, segments)
    else:
        p = speak.Fujisaki()
        ph, ac = speak.commands(units, spans, p)
        fn = lambda t: speak.f0_curve(np.asarray(t, float), ph, ac, p)  # noqa: E731
        if f0 == "learned":
            model, why = speak.load_model()
            if model is None:
                raise RuntimeError(why)
            fn = speak.apply_learned(speak.predict(model, units), units, spans, segments, 218.0)
    for s in segments:
        s.f0 = list(fn(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    return dict(units=units, spans=spans, segments=segments, seg_text=allophones.write_seg(segments), f0=fn)


def score_text(b, spk=None):
    spk = spk or speaker()
    text = backend().segments_to_score(spk, b["seg_text"])
    sc = Score(xmltree.parse(text))
    seqs = speak.patch_score(dict(sc.sequences), b["segments"])
    seqs = allophones.patch_score(seqs, b["segments"])
    for t, gs in seqs.items():
        if gs != sc.sequences[t]:
            sc.set(("sequence", t), gs)
    return sc.text()


def synth(b, spk=None):
    """(audio at VTL's rate, rate)."""
    spk = spk or speaker()
    s = b["segments"][-1]
    return backend().score_audio(spk, score_text(b, spk), s.t0 + s.duration)


def write_wav(path, x, sr, peak=.8):
    from scipy.io import wavfile
    y = x / max(1e-9, np.abs(x).max()) * peak
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(path, sr, (y * 32767).astype(np.int16))


def parse_allo(args):
    out = {}
    for a in args:
        k, v = a.split("=")
        out[k] = {"1": True, "0": False}.get(v, v)
    return out


if __name__ == "__main__":
    b = build(sys.argv[1], parse_allo(sys.argv[3:]))
    print(" ".join(f"{s.name}{'/' + s.tag if s.tag else ''}" for s in b["segments"]))
    write_wav(sys.argv[2], *synth(b))
