"""ja-1.2.0: the rules the user adopted (2026-11-29), in the order speak.py runs them.

    ja-1.1.4 (speak.to_segments, speak.patch_score)
    + allophones.ALLO        z after a pause, ん or っ as [dz]; ん before a vowel or fricative as a nasal
                             [ɰ̃] (allophones.apply on segments, allophones.patch_score on the score)
    + f0_rules.F0_RULES      questions: last mora longer and rising; short sentences: wider range

`intermediate(text, model)` is the pipeline as pure steps (units -> segments -> F0), for gui-core
to copy into speak.intermediate. Every setting is in ALLO and F0_RULES.
"""
from __future__ import annotations

import numpy as np

import allophones as A
import f0_rules as F

NAME = "ja-1.2.0"
ALLO = A.ALLO
F0 = F.F0_RULES


def intermediate(text, model, rate=1.0, allo=ALLO, f0=F0, units=None):
    """{units, spans, segments (with f0), seg_text, f0}: what render.build returns."""
    from app_core import speak  # noqa: PLC0415
    units = units if units is not None else speak.parse_cached(text)
    segments, spans = speak.to_segments(units, rate=rate, japanese=True)
    segments, spans = F.question_lengthen(text, units, spans, segments, f0)        # 1. durations
    segments = A.apply(units, spans, segments, allo)                                 # 2. allophones
    fn = F.learned_f0(text, units, spans, segments, model, f0)                       # 3. F0
    for s in segments:
        s.f0 = list(fn(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    return dict(units=units, spans=spans, segments=segments, seg_text=A.write_seg(segments), f0=fn)
