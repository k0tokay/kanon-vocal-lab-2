"""Light phrase-final rules on top of the learned F0 of app_core.speak (pure functions, for speak.py).

The learned model (accent_f0) only saw read declaratives of 20-82 moras. Three rules cover what it
cannot have learned:

- `question_lengthen`: the last mora of a breath group that ends in ？/? is longer (its vowel takes
  `question_stretch` x the mora it already has; on segments, before the F0).
- `question_rise`: that mora rises (the model gives every breath group a declarative fall).
- `short_range`: a sentence shorter than the training sentences keeps its learned shape but gets at
  least `short_sd` semitones of SD (the model gives "はい" a range of 1.4 semitones).

`learned_f0(units, spans, segments, settings)` = speak.apply_learned with the two F0 rules; it
returns t -> Hz like speak.apply_learned. All numbers are in F0_RULES; question-rec.json (a
recording of the user) and JVS set them (README, ja-1.2.0).
"""
from __future__ import annotations

import re

import numpy as np

F0_RULES = {
    "question": True,
    "rise_st": 7.0,          # end of the last mora of a question re its own vowel centre
    "rise_from": 0.25,       # the rise starts at this fraction of the last vowel (before: flat)
    "rise_from_no": 0.65,    # ... when the last mora is の (it rises late)
    "question_stretch": 1.55,# the last mora of a question x this (speak.to_segments gives it 1.35 mora)
    "short": True,
    "short_full": 20,        # moras: shorter sentences than this (the shortest one trained on)
    "short_sd": 2.5,         # semitones: their least SD over the vowel centres
    "short_max_gain": 4.0,
    "mean": 218.0,
}
TERMINALS = "、。，．,.！？!?…"


def marks(text: str, units) -> list[str]:
    """The punctuation that ends each breath group ("" when none can be told), from the text.
    OpenJTalk writes one pause per run of punctuation (not at the end of the text)."""
    from app_core.speak import Mora, Pause  # noqa: PLC0415
    runs = re.findall(f"[{TERMINALS}]+", text.strip())
    groups = 1 + sum(isinstance(u, Pause) and u.kind == "pau" for u in units)
    ends_with = bool(re.search(f"[{TERMINALS}]+$", text.strip()))
    if not ends_with:
        runs.append("")
    if len(runs) != groups:
        out = [""] * groups
        out[-1] = runs[-1] if runs else ""
        return out
    return runs


def _is_question(mark: str) -> bool:
    return "？" in mark or "?" in mark


def knots(y, units, spans, segments):
    """speak.apply_learned's knots: [(time, semitones, mora number)] at the vowel centres."""
    from app_core.speak import Mora  # noqa: PLC0415
    out, k = [], -1
    moras = [(m, s) for m, s in zip(units, spans) if isinstance(m, Mora)]
    for (m, (a, b)), yy in zip(moras, y):
        k += 1
        if m.vowel not in "aiueoN":
            continue
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if m.consonant and len(own) > 1 else a
        out.append([(v0 + b) / 2, float(yy), k])
    return out


def breath_last_moras(units) -> list[int]:
    """Mora number of the last mora of each breath group."""
    from app_core.speak import Mora  # noqa: PLC0415
    out, k, cur = [], -1, None
    for u in units:
        if isinstance(u, Mora):
            k += 1
            if cur is not None and u.breath_id != cur:
                out.append(k - 1)
            cur = u.breath_id
    out.append(k)
    return out


def question_lengthen(text, units, spans, segments, p=F0_RULES):
    """(segments, spans) with the last mora of each question breath group lengthened: its last
    segment (the vowel, or ん) gets (question_stretch - 1) x the mora's duration, and everything
    after it moves. Pure: new Segment objects; run after speak.to_segments, before the allophones."""
    from dataclasses import replace  # noqa: PLC0415
    from app_core.speak import Mora  # noqa: PLC0415
    if not p.get("question") or p.get("question_stretch", 1.0) == 1.0:
        return segments, spans
    mk = marks(text, units)
    idx = [i for i, u in enumerate(units) if isinstance(u, Mora)]
    last = breath_last_moras(units)
    segs = [replace(s) for s in segments]
    spans = list(spans)
    for g in sorted(range(len(last)), reverse=True):
        if g >= len(mk) or not _is_question(mk[g]):
            continue
        i = idx[last[g]]
        a, b = spans[i]
        own = [k for k, s in enumerate(segs) if a - 1e-6 <= s.t0 < b - 1e-6]
        if not own:
            continue
        d = (p["question_stretch"] - 1.0) * (b - a)
        segs[own[-1]].duration += d
        for s in segs[own[-1] + 1:]:
            s.t0 += d
        spans = [(x + (d if x >= b - 1e-9 else 0.0), y + (d if y >= b - 1e-9 else 0.0)) for x, y in spans]
    return segs, spans


def units_of(units):
    """The moras of units, in order."""
    from app_core.speak import Mora  # noqa: PLC0415
    return [u for u in units if isinstance(u, Mora)]


def question_rise(kn, units, spans, segments, mk, p=F0_RULES):
    """Add knots so that the last mora of each question breath group rises by rise_st."""
    from app_core.speak import Mora  # noqa: PLC0415
    moras = [s for m, s in zip(units, spans) if isinstance(m, Mora)]
    last = breath_last_moras(units)
    kn = [list(x) for x in kn]
    for g, m in enumerate(last):
        if g >= len(mk) or not _is_question(mk[g]):
            continue
        a, b = moras[m]
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if len(own) > 1 else a
        at = [x for x in kn if x[2] == m]
        if at:
            base = at[0][1]
            kn.remove(at[0])
        else:  # a devoiced last mora: from the last knot before it
            prev = [x for x in kn if x[2] < m]
            base = prev[-1][1] if prev else 0.0
        late = units_of(units)[m].consonant == "n" and units_of(units)[m].vowel == "o"
        t_from = v0 + p["rise_from_no" if late else "rise_from"] * (b - v0)
        kn += [[t_from, base, m], [b - .01, base + p["rise_st"], m]]
    kn.sort(key=lambda x: x[0])
    return kn


def short_range(kn, units, p=F0_RULES):
    """Stretch the knots of a short sentence around their mean up to p["short_sd"] of SD."""
    from app_core.speak import Mora  # noqa: PLC0415
    n = sum(isinstance(u, Mora) for u in units)
    if not p["short"] or n >= p["short_full"] or len(kn) < 2:
        return kn
    y = np.array([x[1] for x in kn])
    sd = y.std()
    g = float(np.clip(p["short_sd"] / max(sd, 1e-6), 1.0, p["short_max_gain"]))
    return [[x[0], float(y.mean() + g * (x[1] - y.mean())), x[2]] for x in kn]


def learned_f0(text, units, spans, segments, model, p=F0_RULES, rng=1.0):
    """t -> Hz: the learned F0 with the rules of p (speak.apply_learned when both are off)."""
    from app_core import speak  # noqa: PLC0415
    y = speak.predict(model, units) * rng
    kn = knots(y, units, spans, segments)
    kn = short_range(kn, units, p)
    centre_mean = np.mean([x[1] for x in kn]) if kn else 0.0
    if p["question"]:
        kn = question_rise(kn, units, spans, segments, marks(text, units), p)
    kn = [[x[0], x[1] - centre_mean, x[2]] for x in kn]
    from scipy.interpolate import PchipInterpolator  # noqa: PLC0415
    kx = np.array([x[0] for x in kn]); ky = np.array([x[1] for x in kn])  # noqa: E702
    c = PchipInterpolator(kx, ky) if len(kx) > 1 else (lambda t: np.full(np.shape(t), ky[0]))
    return lambda t: p["mean"] * 2 ** (c(np.clip(t, kx[0], kx[-1])) / 12)
