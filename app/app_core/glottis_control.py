"""Glottis control of a generated score: what the sentence's generation settings do to
the source after VTL's rules (see `speak.Generator.generate`). The work is done by
`tbcm_control` (copied from experiments/tbcm-control, commit b788ee6).

- `pressure` ("off" | "f0" | "f0sq" | "f0k"): the lung pressure follows the F0 target,
  p = p0 (F0 / ref)^k with k = 1, 2 or `pressure_k` (`pressure_ref`: ref in Hz). The
  F0 is averaged over 100 ms, the ratio kept in [0.5, 2.5], and in consonants the
  pressure is not lowered below the rules' own; steps of 10 ms (time constant 20 ms).
  The onset and release, and gestures shorter than two steps, keep theirs.
- `glottis` (a name in `CONTROLS`): a control written as a pure function on the
  sequences (`{type: gestures}` -> the same). The registers of the TBCM are such
  controls: the modal gestures become shapes with only TA changed, following the F0
  ("modal-ta500", ...). A control can name the glottal shapes it needs: with a speaker
  that lacks them it is left out (`missing` says which), so that VTL does not fall back
  to a default shape. "none" leaves the score alone.

With both off the score is not touched at all (the same text, byte for byte). Order:
the `glottis` control, then the pressure; both follow the F0 targets of the score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import tbcm_control as tbcm

PRESSURE = {"off": 0.0, "f0": 1.0, "f0sq": 2.0, "f0k": None}  # None: the `pressure_k` setting
PRESSURE_REF = (80.0, 600.0)  # Hz, the range of `pressure_ref`
PRESSURE_K = (0.25, 3.0)      # the range of `pressure_k`

Sequences = dict


@dataclass
class Control:
    fn: Callable[[Sequences], Sequences]
    needs: frozenset = field(default_factory=frozenset)  # glottal shapes the speaker must have


# Controls of the `glottis` setting.
CONTROLS: dict[str, Control | None] = {"none": None}


def register(name: str, fn: Callable[[Sequences], Sequences], needs=()) -> None:
    """Add a glottis control (a pure function on the sequences)."""
    CONTROLS[name] = Control(fn, frozenset(needs))


def register_shapes(params: dict) -> frozenset:
    """The glottal shapes a register setting of `tbcm_control` writes."""
    p = tbcm.merged({"register": params})["register"]
    tas = np.linspace(min(p["ta_low"], p["ta_high"]), max(p["ta_low"], p["ta_high"]), 2001)
    return frozenset({p["chest_shape"]} | {tbcm.register_shape(float(ta), p) for ta in tas})


def _register_control(params: dict) -> Callable[[Sequences], Sequences]:
    only = {"pressure": {"enabled": False}, "register": params, "f0": {"enabled": False}}
    return lambda seqs: tbcm.control(seqs, only)


# The registers among the TBCM candidates (their pressure part is the `pressure` setting's).
REGISTERS = [n for n, c in tbcm.CANDIDATES.items() if tbcm.merged(c)["register"]["enabled"]]
for _n in REGISTERS:
    _p = tbcm.CANDIDATES[_n].get("register", {})
    register(_n, _register_control(_p), register_shapes(_p))


def missing(name: str, shapes) -> list[str]:
    """The glottal shapes control `name` needs and a speaker with `shapes` lacks."""
    c = CONTROLS.get(name)
    return sorted(c.needs - set(shapes)) if c else []


def is_off(settings: dict) -> bool:
    return settings.get("pressure", "off") == "off" and settings.get("glottis", "none") == "none"


def exponent(settings: dict) -> float:
    k = PRESSURE[settings.get("pressure", "off")]
    return float(settings.get("pressure_k", 1.5)) if k is None else k


def apply(text: str, settings: dict, shapes=None) -> str:
    """The score text with the settings' glottis control (the same text when off).
    `shapes`: the glottal shapes of the speaker (None: not checked)."""
    if is_off(settings):
        return text
    name = settings.get("glottis", "none")
    if name not in CONTROLS:
        raise ValueError(f"no glottis control {name!r}")
    ctl = CONTROLS[name]
    if ctl is not None and shapes is not None and missing(name, shapes):
        ctl = None
    k = exponent(settings)
    if ctl is None and not k:
        return text
    from . import xmltree
    from .score import SEQUENCE, Score, make_gesture
    sc = Score(xmltree.parse(text))
    seqs = dict(sc.sequences)
    if ctl is not None:
        seqs = ctl.fn(seqs)
    if k:
        p = tbcm.merged({"pressure": {"k": k, "ref_hz": float(settings.get("pressure_ref", 220.0))}})
        seqs = tbcm.follow_pressure(seqs, p["pressure"])
    for t, gs in seqs.items():
        if gs != sc.sequences[t]:
            sc.set(("sequence", t), tuple(make_gesture(SEQUENCE[t], *g) for g in gs))
    return sc.text()
