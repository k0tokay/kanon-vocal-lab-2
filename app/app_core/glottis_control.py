"""Glottis control of a generated score: what the sentence's generation settings do to
the source after VTL's rules (see `speak.Generator.generate`).

- `pressure` ("off" | "f0" | "f0sq"): the lung pressure follows the F0 target,
  p = p0 (F0 / ref)^k with k = 1 or 2, while voiced (`pressure_ref`: ref in Hz).
  The pressure gestures of the utterance are cut into 20 ms steps (time constant
  20 ms); the onset and release, and gestures shorter than two steps, keep theirs.
  From experiments/tbcm-control (variant c, on branch claude/tbcm-control).
- `glottis` (a name in `CONTROLS`): a hook for controls written as pure functions
  `.ges` text -> `.ges` text (the register control of the TBCM will be one). "none"
  leaves the score alone.

With both off the score is not touched at all (the same text, byte for byte).
Order: the `glottis` control first, then the pressure (which follows the F0 the
control leaves).
"""

from __future__ import annotations

from typing import Callable

PRESSURE = {"off": 0.0, "f0": 1.0, "f0sq": 2.0}
PRESSURE_REF = (80.0, 600.0)  # Hz, the range of `pressure_ref`
STEP = 0.02  # s
STEP_TAU = 0.02  # s

# Controls of the `glottis` setting: name -> function(ges_text) -> ges_text.
CONTROLS: dict[str, Callable[[str], str] | None] = {"none": None}


def register(name: str, fn: Callable[[str], str]) -> None:
    """Add a glottis control (a pure function on the `.ges` text)."""
    CONTROLS[name] = fn


def is_off(settings: dict) -> bool:
    return settings.get("pressure", "off") == "off" and settings.get("glottis", "none") == "none"


def f0_at(seq: tuple) -> Callable[[float], float]:
    """The F0 target (Hz) of an f0 sequence at a time: the gesture's value and slope in
    semitones (VTL's reference: 1 Hz)."""
    spans, t = [], 0.0
    for g in seq:
        spans.append((t, t + g[2], float(g[0]), g[1]))
        t += g[2]

    def f(x: float) -> float:
        for a, b, v, s in spans:
            if a <= x < b:
                return 2 ** ((v + s * (x - a)) / 12)
        a, b, v, s = spans[-1]
        return 2 ** ((v + s * (b - a)) / 12)
    return f


def pressure_follows_f0(seqs: dict, k: float, ref: float) -> dict:
    """The sequences with the lung pressure following the F0 (see the module text)."""
    from .score import SEQUENCE, make_gesture
    info = SEQUENCE["lung-pressure-gestures"]
    f = f0_at(seqs["f0-gestures"])
    out, t = [], 0.0
    for g in seqs["lung-pressure-gestures"]:
        a, b = t, t + g[2]
        t = b
        v = float(g[0])
        if g[4] or v <= 0 or b - a < 2 * STEP:
            out.append(g)
            continue
        n = int(round((b - a) / STEP))
        edges = [a + (b - a) * i / n for i in range(n + 1)]
        for i in range(n):
            mid = (edges[i] + edges[i + 1]) / 2
            out.append(make_gesture(info, v * (f(mid) / ref) ** k, 0.0, edges[i + 1] - edges[i], STEP_TAU, 0))
    return dict(seqs) | {"lung-pressure-gestures": tuple(out)}


def apply(text: str, settings: dict) -> str:
    """The score text with the settings' glottis control (the same text when off)."""
    if is_off(settings):
        return text
    name = settings.get("glottis", "none")
    if name not in CONTROLS:
        raise ValueError(f"no glottis control {name!r}")
    fn = CONTROLS[name]
    if fn is not None:
        text = fn(text)
    k = PRESSURE[settings.get("pressure", "off")]
    if k:
        from . import xmltree
        from .score import Score
        sc = Score(xmltree.parse(text))
        seqs = pressure_follows_f0(dict(sc.sequences), k, float(settings.get("pressure_ref", 220.0)))
        sc.set(("sequence", "lung-pressure-gestures"), seqs["lung-pressure-gestures"])
        text = sc.text()
    return text
