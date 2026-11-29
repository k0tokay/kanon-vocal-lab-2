# Copied from experiments/tbcm-control/glottal_control.py at commit b788ee6 of branch
# claude/tbcm-control (unchanged below this header). The app uses `control`, `CANDIDATES`,
# `merged` and `register_shape` through app_core.glottis_control; edit the original first.
"""Control of the TBCM voice from the gestural score: lung pressure from F0, register from F0,
and a feedforward correction of the F0 targets. Pure functions on the score; numpy and the
standard library only (no VTL calls, no speaker files).

A score is a dict {sequence type: tuple of gestures}, a gesture the tuple
(value: str, slope: float, duration_s: float, time_constant_s: float, neutral: int), as in
app/app_core/score.py. `read_ges` and `write_ges` convert from and to the .ges text.

    seqs = read_ges(text)
    seqs = control(seqs, params)        # params: a dict like DEFAULT (missing keys: DEFAULT)
    text = write_ges(text, seqs)

Only three sequences change: "lung-pressure-gestures" (pressure), "glottal-shape-gestures"
(register) and "f0-gestures" (F0 correction). Each part can be switched off with
"enabled": False.

Pressure. While the lung pressure gesture is positive and longer than two steps, its value p0
becomes p0 (F0 / ref_hz)^k, F0 averaged over smooth_s, the ratio limited to
[min_ratio, max_ratio], in steps of step_s with the time constant tau_s. In consonants (the
glottal shape is one of consonant_shapes) the ratio is at least consonant_floor (1 = the
nominal pressure; None = no floor), so that low-pitched fricatives keep their noise. The onset
and release ramps of the pressure stay as they are.

Register. With the F0 control the TBCM sets the strain (the CT side) itself, so the register
is the TA activity (and with it the thickness and contact of the folds): TA .1-.25 gives
almost no contact (falsetto-like), modal .455 contact about .35, .65 more. Modal gestures
(value == chest_shape) are cut into steps of step_s; each step gets the TA
    ta(F0) = ta_low + (ta_high - ta_low) / (1 + exp(-(st(F0) - st(break_hz)) / width_st)),
rounded to ta_step, and the shape f"{prefix}{round(1000 ta):03d}" (the modal shape with only TA
changed; make_ladder.py adds them to a speaker). A step whose TA rounds to ta_low keeps
chest_shape itself. ta_high > ta_low keeps (or strengthens) the chest voice at high F0,
ta_high < ta_low lets it go towards falsetto. With hysteresis_st > 0 the break is
break_hz + hysteresis/2 while the voice is nearer ta_low and break_hz - hysteresis/2 while it
is nearer ta_high (a register keeps itself a little, as voices do).

F0 correction. The TBCM's F0 control misses its targets by a few tenths of a semitone to 2.5
st without its feedback, and the feedback (gain 0.3 per period) overshoots after consonants:
pitch jumps of 1-5 st. Writing the targets shifted by the measured open-loop error lets the
feedback stay small. table: [(Hz, error in st), ...], the error of the realised F0 against the
target (negative = too low); the target becomes desired - error(desired).
"""
from __future__ import annotations

import copy
import math
import re
import xml.etree.ElementTree as ET

import numpy as np

CONSONANT_SHAPES = ("voiced-plosive", "voiced-fricative", "voiceless-plosive", "voiceless-fricative")

# Open-loop error of the realised F0 (st) at the pressure p ~ F0^1 (ref 220 Hz), mean of
# a i u e o, steady glides with the feedback off (flips.py, gain s18=0).
OPEN_LOOP_K1 = [(130, 1.3), (150, .5), (175, -.6), (200, -1.3), (225, -1.7), (250, -2.2), (275, -2.1),
                (300, -1.7), (325, -1.5), (350, -1.3), (375, -1.3), (400, -1.2), (450, -.5)]

DEFAULT = {
    "pressure": {"enabled": True, "k": 1.5, "ref_hz": 220.0, "smooth_s": .1, "min_ratio": .5, "max_ratio": 2.5,
                 "step_s": .01, "tau_s": .02, "consonant_floor": 1.0, "consonant_shapes": list(CONSONANT_SHAPES)},
    "register": {"enabled": True, "chest_shape": "modal", "prefix": "modal-ta", "ta_low": .455, "ta_high": .60,
                 "ta_step": .05, "break_hz": 330.0, "width_st": 2.0, "hysteresis_st": 0.0, "step_s": .02},
    "f0": {"enabled": False, "table": OPEN_LOOP_K1},
}

# Candidates (see README). Keys not given are those of DEFAULT; DEFAULT is "chest-keep".
CANDIDATES = {
    "off": {"pressure": {"enabled": False}, "register": {"enabled": False}},     # v1.4.1 as it is
    "pressure-only": {"register": {"enabled": False}},                          # (c) adopted, register as now
    "pressure-k1": {"pressure": {"k": 1.0}, "register": {"enabled": False}},
    "chest-keep": {},                                                           # TA .455 -> .60 around 330 Hz
    "chest-hold": {"register": {"ta_high": .55, "break_hz": 380.0}},            # later and less
    "chest-keep-hyst": {"register": {"hysteresis_st": 2.0}},                    # the break moves 1 st each way
    "falsetto-high": {"register": {"ta_high": .15, "break_hz": 380.0, "width_st": 1.5, "hysteresis_st": 2.0}},  # for comparison: unstable on /i/
}


def merged(params: dict | None) -> dict:
    p = copy.deepcopy(DEFAULT)
    for part, d in (params or {}).items():
        p.setdefault(part, {}).update(d)
    return p


# ---------------------------------------------------------------- score helpers

def _spans(gs):
    t, out = 0.0, []
    for g in gs:
        out.append((t, t + float(g[2]), g))
        t += float(g[2])
    return out


def f0_function(seqs):
    """Target F0 (Hz) at the times t (array): the f0 gestures, value + slope (t - start) in st
    (VTL: semitones re 1 Hz)."""
    sp = _spans(seqs["f0-gestures"])
    starts = np.array([a for a, _, _ in sp])
    vals = np.array([float(g[0]) for _, _, g in sp])
    slopes = np.array([float(g[1]) for _, _, g in sp])

    def f(t):
        t = np.atleast_1d(np.asarray(t, float))
        i = np.clip(np.searchsorted(starts, t, side="right") - 1, 0, len(starts) - 1)
        return 2 ** ((vals[i] + slopes[i] * (t - starts[i])) / 12)
    return f


def shape_function(seqs):
    sp = _spans(seqs["glottal-shape-gestures"])
    starts = np.array([a for a, _, _ in sp])
    names = [g[0] for _, _, g in sp]

    def f(t):
        return names[int(np.clip(np.searchsorted(starts, t, side="right") - 1, 0, len(names) - 1))]
    return f


def _smoothed(f, width):
    if width <= 0:
        return f
    off = np.linspace(-width / 2, width / 2, 9)

    def g(t):
        t = np.atleast_1d(np.asarray(t, float))
        return 2 ** np.mean(np.log2(f(t[:, None] + off[None, :])), axis=1)
    return g


def _steps(a, b, step):
    n = max(1, int(round((b - a) / step)))
    edges = np.linspace(a, b, n + 1)
    return edges[:-1], edges[1:]


def _q(x):
    return float(f"{x:.6f}")


# ---------------------------------------------------------------- the three parts

def follow_pressure(seqs, p):
    if not p["enabled"]:
        return seqs
    f0 = _smoothed(f0_function(seqs), p["smooth_s"])
    shape = shape_function(seqs)
    floor = p.get("consonant_floor")
    cons = set(p.get("consonant_shapes") or ())
    out = []
    for a, b, g in _spans(seqs["lung-pressure-gestures"]):
        v = float(g[0])
        if v <= 0 or b - a < 2 * p["step_s"]:
            out.append(g)
            continue
        s0, s1 = _steps(a, b, p["step_s"])
        mid = (s0 + s1) / 2
        r = np.clip((f0(mid) / p["ref_hz"]) ** p["k"], p["min_ratio"], p["max_ratio"])
        if floor is not None:
            r = np.array([max(x, floor) if shape(t) in cons else x for x, t in zip(r, mid)])
        for x, d in zip(r, s1 - s0):
            out.append((f"{v * x:.6f}", 0.0, _q(d), p["tau_s"], 0))
    seqs = dict(seqs)
    seqs["lung-pressure-gestures"] = tuple(out)
    return seqs


def register_ta(st, p, near_high=False):
    c = 12 * math.log2(p["break_hz"])
    if p["hysteresis_st"]:
        c += -p["hysteresis_st"] / 2 if near_high else p["hysteresis_st"] / 2
    return p["ta_low"] + (p["ta_high"] - p["ta_low"]) / (1 + math.exp(-(st - c) / p["width_st"]))


def register_shape(ta, p):
    q = round(ta / p["ta_step"]) * p["ta_step"]
    if abs(ta - p["ta_low"]) < p["ta_step"] / 2:
        return p["chest_shape"]
    return f"{p['prefix']}{int(round(1000 * q)):03d}"


def register(seqs, p):
    if not p["enabled"] or p["ta_high"] == p["ta_low"]:
        return seqs
    f0 = f0_function(seqs)
    out, near_high = [], False
    for a, b, g in _spans(seqs["glottal-shape-gestures"]):
        if g[0] != p["chest_shape"]:
            out.append(g)
            continue
        s0, s1 = _steps(a, b, p["step_s"])
        for x0, x1 in zip(s0, s1):
            st = 12 * math.log2(float(f0((x0 + x1) / 2)[0]))
            ta = register_ta(st, p, near_high)
            near_high = abs(ta - p["ta_high"]) < abs(ta - p["ta_low"])
            name = register_shape(ta, p)
            if out and out[-1][0] == name and out[-1][3] == float(g[3]):   # one gesture while the shape stays
                prev = out.pop()
                out.append((name, prev[1], _q(prev[2] + (x1 - x0)), prev[3], prev[4]))
            else:
                out.append((name, float(g[1]), _q(x1 - x0), float(g[3]), int(g[4])))
    seqs = dict(seqs)
    seqs["glottal-shape-gestures"] = tuple(out)
    return seqs


def ladder_tas(p=None):
    """The TA values whose shapes a speaker needs for the register settings p."""
    p = merged({"register": p or {}})["register"]
    lo, hi = sorted((p["ta_low"], p["ta_high"]))
    n0, n1 = int(round(lo / p["ta_step"])), int(round(hi / p["ta_step"]))
    return [k * p["ta_step"] for k in range(n0, n1 + 1)]


def correct_f0(seqs, p):
    if not p["enabled"]:
        return seqs
    hz = np.array([h for h, _ in p["table"]], float)
    err = np.array([e for _, e in p["table"]], float)
    st_t = 12 * np.log2(hz)
    e = lambda st: float(np.interp(st, st_t, err))      # noqa: E731
    out = []
    for g in seqs["f0-gestures"]:
        v, s, d = float(g[0]), float(g[1]), float(g[2])
        v1 = v + s * d
        nv, nv1 = v - e(v), v1 - e(v1)
        ns = (nv1 - nv) / d if d > 0 else s
        out.append((f"{nv:.6f}", _q(ns), d, g[3], g[4]))
    seqs = dict(seqs)
    seqs["f0-gestures"] = tuple(out)
    return seqs


def control(seqs: dict, params: dict | None = None) -> dict:
    """Pressure from the F0 that the score asks for, then the register, then the F0 targets
    (the pressure and the register follow the desired F0, not the corrected one)."""
    p = merged(params)
    seqs = follow_pressure(seqs, p["pressure"])
    seqs = register(seqs, p["register"])
    seqs = correct_f0(seqs, p["f0"])
    return seqs


# ---------------------------------------------------------------- .ges text

def read_ges(text: str) -> dict:
    root = ET.fromstring(text)
    out = {}
    for s in root.iter("gesture_sequence"):
        out[s.get("type")] = tuple((g.get("value", ""), float(g.get("slope", "0") or 0), float(g.get("duration_s", "0")),
                                    float(g.get("time_constant_s", "0.01")), int(float(g.get("neutral", "0") or 0)))
                                   for g in s.findall("gesture"))
    return out


def write_ges(text: str, seqs: dict) -> str:
    """The .ges text with the given sequences replaced (others as they were)."""
    def gest(g):
        return (f'<gesture value="{g[0]}" slope="{float(g[1]):.6f}" duration_s="{float(g[2]):.6f}" '
                f'time_constant_s="{float(g[3]):.6f}" neutral="{int(g[4])}" />')
    for t, gs in seqs.items():
        pat = re.compile(r'(<gesture_sequence type="%s"[^>]*>)(.*?)(</gesture_sequence>)' % re.escape(t), re.S)
        text = pat.sub(lambda m: m.group(1) + "\n    " + "".join(gest(g) for g in gs) + m.group(3), text, count=1)
    return text
