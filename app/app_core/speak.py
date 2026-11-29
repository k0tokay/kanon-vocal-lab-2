"""Speaking: Japanese text -> moras and accent phrases -> VTL segments -> a
gestural score, in four layers.

1. **Input** (saved, per sentence in a `.talk.json`): the text, the speaker,
   the generation settings, and the user's edits as differences: accent
   phrases and nuclei, phoneme lengths, mora pitch, and the overrides made in
   the articulation workspace.
2. **Intermediate** (`intermediate()`, made from the input every time):
   moras, phrases, segments with times, the F0 and its points.
3. **Score** (`Generator.base`): the `.ges` VTL makes from the segments, with
   the Japanese fixes. A cache.
4. **Overrides**: edits of the score, each anchored to segments (index, name,
   fraction of the segment). After a change to the sentence they are applied
   again where their segments still exist (stretched with them); the others
   are *detached* and listed.

The pipeline is a port of `experiments/japanese-accent/accent.py` and
`accent_f0.py` (rules v1.1.4 with `timing = ja`, the learned F0 by default);
with no edits it writes the same `.seg` as those scripts. The numbers are
copied as they are; see that experiment's README for where they come from.

Rule sets (the setting "rules"): `ja-1.1.4` is that port. `ja-1.2.0` (the default
for new sentences) adds the rules of `experiments/ja-natural` (copied from commit
dbd51ed, `allophones.py` and `f0_rules.py`; the order is that of its `ja120.py`):
z as [dz] after a pause, ん or っ; ん before a vowel or a fricative as a nasal
vowel; the last mora of a question longer and rising; a wider range in short
sentences. See "Japanese rules ja-1.2.0" below.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import pickle
import re
import sys
import threading
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import xmltree
from .score import SEQUENCES, Score, quantize, starts

# ---------------------------------------------------------------------------
# labels -> moras (accent.py)


@dataclass
class Mora:
    consonant: str          # OpenJTalk phoneme, "" if none
    vowel: str              # a i u e o, A I U E O (devoiced), N, cl
    accent_type: int        # F:f2, 0 = heiban
    position: int           # 1-based mora position in the accent phrase
    phrase_len: int
    phrase_id: int
    breath_id: int


@dataclass
class Pause:
    kind: str               # "sil" or "pau"


def _ojt():
    import pyopenjtalk
    return pyopenjtalk


def parse(text: str) -> list:
    """Group OpenJTalk phonemes into moras carrying accent-phrase info."""
    units, consonant = [], ""
    phrase_id, breath_id, last_key = -1, 0, None
    for label in _ojt().extract_fullcontext(text):
        phone = re.search(r"-(.+?)\+", label).group(1)
        if phone in ("sil", "pau"):
            units.append(Pause(phone))
            if phone == "pau":
                breath_id += 1
            continue
        a = re.search(r"/A:([\d\-]+)\+(\d+)\+(\d+)/", label)
        f = re.search(r"/F:(\d+)_(\d+)#", label)
        position, phrase_len, accent_type = int(a.group(2)), int(f.group(1)), int(f.group(2))
        key = (breath_id, position)
        if position == 1 and last_key != key:
            phrase_id += 1
        last_key = key
        if phone in "aiueoAIUEO" or phone in ("N", "cl"):
            units.append(Mora(consonant, phone, accent_type, position, phrase_len, phrase_id, breath_id))
            consonant = ""
        else:
            consonant = phone
    fix_heiban(text, units)
    return units


def njd_phrases(text: str) -> list:
    """(moras, accent type) per accent phrase from NJD, where 0 = heiban."""
    phrases: list = []
    for n in _ojt().run_frontend(text):
        if n["pos"] == "記号" or n["mora_size"] == 0:
            continue
        if n["chain_flag"] != 1 or not phrases:
            phrases.append([0, n["acc"]])
        phrases[-1][0] += n["mora_size"]
    return phrases


def fix_heiban(text: str, units: list) -> bool:
    """Full-context labels write heiban as type = mora count, like odaka; restore
    type 0 from NJD when its phrase list lines up with the labels."""
    moras = [u for u in units if isinstance(u, Mora)]
    ids = sorted({u.phrase_id for u in moras})
    njd = njd_phrases(text)
    lengths = [moras[[u.phrase_id for u in moras].index(i)].phrase_len for i in ids]
    if [m for m, _ in njd] != lengths:
        return False
    for i, (_, acc) in zip(ids, njd):
        if acc == 0:
            for u in moras:
                if u.phrase_id == i:
                    u.accent_type = 0
    return True


_parsed: OrderedDict[str, list] = OrderedDict()
_parse_lock = threading.Lock()


def parse_cached(text: str) -> list:
    with _parse_lock:
        if text not in _parsed:
            _parsed[text] = parse(text)
            while len(_parsed) > 64:
                _parsed.popitem(last=False)
        _parsed.move_to_end(text)
        return copy.deepcopy(_parsed[text])


# ---------------------------------------------------------------------------
# moras -> segments (accent.py, rules v1.1.4 with timing = ja)

ONSET = {
    "k": ["k"], "g": ["g"], "s": ["s"], "z": ["z"], "t": ["t"], "d": ["d"],
    "n": ["n"], "h": ["h"], "b": ["b"], "p": ["p"], "m": ["m"], "r": ["4"],
    "y": ["j"], "w": ["u"], "f": ["f"], "v": ["v"],
    "ts": ["ts"], "ch": ["tS"], "j": ["dZ"], "sh": ["S"], "hy": ["C"],
    "ky": ["k", "j"], "gy": ["g", "j"], "ny": ["n", "j"], "my": ["m", "j"],
    "ry": ["4", "j"], "by": ["b", "j"], "py": ["p", "j"], "dy": ["d", "j"],
    "ty": ["t", "j"],
}
JA_ONSET = {"sh": ["s\\"], "ch": ["ts\\"], "j": ["dz\\"], "w": ["u"]}
PALATALIZE = {"k", "g", "n", "m", "b", "p", "r"}
BASE = {"p": .075, "b": .065, "t": .07, "d": .055, "k": .08, "g": .065,
        "s": .10, "z": .095, "S": .115, "C": .105, "h": .075, "f": .085, "v": .06,
        "ts": .115, "tS": .115, "dZ": .095, "m": .065, "n": .06, "N": .06,
        "4": .035, "j": .075, "u": .065, "M": .05,
        "s\\": .115, "z\\": .105, "ts\\": .115, "dz\\": .105}
GLIDE = .04
VELIC = 2.0
JA_TIMING = {"p", "t", "k", "b", "d", "g", "s", "z", "s\\", "z\\", "C", "f", "ts", "ts\\", "dz\\", "4",
             "m", "n", "N"}
TIMING = {"t": {"glottis_end_s": -.055},
          "4": {"contact_s": .014, "contact_cm2": .13, "onset_tau_s": .010, "offset_tau_s": .006}}
FRICATIVE = {"s", "S", "C", "h", "f", "ts", "tS", "s\\", "ts\\"}
RULES = ("ja-1.1.4", "ja-1.2.0")  # the rule sets there are: the constants above, and JA_RULES


@dataclass
class Segment:
    name: str
    duration: float
    t0: float = 0.0
    f0: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    tag: str = ""           # Japanese-specific edit applied to the score


def moraic_nasal(next_onset: str) -> str:
    if next_onset in ("p", "b", "m", "py", "by", "my"):
        return "m"
    if next_onset in ("t", "d", "n", "ts", "ch", "j", "s", "z", "r", "ny"):
        return "n"
    return "N"


def onset(consonant, vowel, japanese, palatal_i=False, after_vowel=False):
    if not consonant:
        return []
    if japanese and consonant == "j" and after_vowel:
        names = ["z\\"]
    elif japanese and consonant == "h" and vowel in "iI":
        names = ["C"]
    elif japanese and consonant in JA_ONSET:
        names = JA_ONSET[consonant]
    else:
        names = ONSET.get(consonant, [])
    if japanese and palatal_i and consonant in PALATALIZE and vowel in "iI":
        names = names + ["j"]
    tag = "phi" if japanese and consonant == "f" else ""
    return [Segment(n, BASE.get(n, .04) if n != "j" or len(names) == 1 else GLIDE,
                    tag=tag if k == 0 else "") for k, n in enumerate(names)]


def vowel_symbol(v, japanese):
    return "M" if japanese and v == "u" else v


def to_segments(units, mora=0.135, rate=1.0, japanese=True, palatal_i=False, devoice="keep"):
    """Mora-timed durations. Returns the segments and, per unit, its (start, end)."""
    mora /= rate
    segments, owned = [], []
    for i, u in enumerate(units):
        if isinstance(u, Pause):
            seg = [Segment("", max(.1, 0.12 / rate) if u.kind == "sil" else 0.22 / rate)]
        else:
            nxt = units[i + 1] if i + 1 < len(units) else None
            final = nxt is None or isinstance(nxt, Pause)
            stretch = 1.35 if final else 1.0
            if u.vowel == "cl":
                seg = [Segment("cl", mora * .85)]
            elif u.vowel == "N":
                seg = [Segment(moraic_nasal(nxt.consonant if isinstance(nxt, Mora) else ""), mora * stretch)]
            else:
                prev = units[i - 1] if i else None
                seg = onset(u.consonant, u.vowel, japanese, palatal_i,
                            after_vowel=isinstance(prev, Mora) and prev.vowel in "aiueo")
                for s in seg:
                    s.duration /= rate
                vowel_time = max(.04 / rate, mora * stretch - sum(s.duration for s in seg))
                if u.vowel.isupper() and japanese and devoice == "keep":
                    seg.append(Segment(vowel_symbol(u.vowel.lower(), japanese), .75 * vowel_time, tag="devoiced"))
                    for s in seg[:-1]:
                        s.tag = s.tag or "devoiced-onset"
                elif u.vowel.isupper():
                    if seg and seg[-1].name in FRICATIVE:
                        seg[-1].duration += .7 * vowel_time
                    else:
                        seg.append(Segment("h", .6 * vowel_time))
                else:
                    seg.append(Segment(vowel_symbol(u.vowel, japanese), vowel_time))
        segments += seg
        owned.append(seg)
    for i, s in enumerate(segments):
        if s.name == "cl":
            if i + 1 < len(segments) and segments[i + 1].name:
                s.name = "_gem"
            else:
                s.name = ""
    t = 0.0
    for s in segments:
        s.t0, t = t, t + s.duration
    spans = [(seg[0].t0, seg[-1].t0 + seg[-1].duration) for seg in owned]
    out, pending = [], None
    for s in segments:
        if s.name == "_gem":
            pending = s
            continue
        if pending is not None:
            s.t0, s.duration, pending = pending.t0, pending.duration + s.duration, None
        out.append(s)
    return out, spans


# ---------------------------------------------------------------------------
# Japanese rules ja-1.2.0: copied from experiments/ja-natural (commit dbd51ed:
# allophones.py, f0_rules.py; the order of ja120.py), the rules the user adopted on
# 2026-11-29. Pure functions on the moras and segments. With every switch off they
# change nothing (the output is that of ja-1.1.4).

JA_RULES_OFF = {
    "z_affricate": False,     # z after a pause, ん or っ: [dz] (VTL has no dz: d + z)
    "N_nasal_vowel": False,   # ん before a vowel, s z sh h f y w: a nasal [ɰ̃] (M, the velum open)
    "question": False,        # the last mora of a question: longer, and rising
    "question_stretch": 1.55,  # that mora x this (to_segments gives a final mora 1.35 mora)
    "rise_st": 7.0,           # its rise: semitones at its end over its own vowel centre
    "rise_from": 0.25,        # the rise starts at this fraction of the last vowel (before: flat)
    "rise_from_no": 0.65,     # ... when the last mora is の (it rises late)
    "short": False,           # sentences shorter than the learned model's: a wider range
    "short_full": 20,         # moras: shorter than this (the shortest sentence trained on)
    "short_sd": 2.5,          # semitones: their least SD over the vowel centres
    "short_max_gain": 4.0,
}
JA_RULES = {
    "ja-1.1.4": None,
    "ja-1.2.0": JA_RULES_OFF | {"z_affricate": True, "N_nasal_vowel": True, "question": True, "short": True},
}
DZ_STOP = 0.4                 # the stop part of [dz], as VTL splits dZ and dz\
NASAL_VOWEL_VELIC = 0.3       # cm^2 (VTL's nasal velum: .3 for m and N)
NASAL_VOWEL_TAU = 0.012
NASAL_VOWEL_BEFORE = {"", "s", "z", "sh", "h", "f", "y", "w", "hy"}  # "": a vowel
TERMINALS = "、。，．,.！？!?…"


def _owners(units, spans, segments) -> list[int]:
    """The unit each segment belongs to: the one its end lies in (a geminate's consonant
    is merged into the cl before it, but ends in its own mora)."""
    ends = np.array([b for _, b in spans])
    return [int(min(np.searchsorted(ends, s.t0 + s.duration - 1e-4, side="right"), len(units) - 1))
            for s in segments]


def allophones(units, spans, segments, p: dict) -> list:
    """New segments with the allophones of `p` (z_affricate, N_nasal_vowel). Durations
    are kept, so `spans` stay valid."""
    if not (p["z_affricate"] or p["N_nasal_vowel"]):
        return segments
    own = _owners(units, spans, segments)
    out = []
    for j, s in enumerate(segments):
        s = copy.deepcopy(s)
        i = own[j]
        u = units[i]
        if not isinstance(u, Mora) or not s.name:
            out.append(s)
            continue
        last = j + 1 >= len(segments) or own[j + 1] != i
        before = "pause" if i == 0 or not isinstance(units[i - 1], Mora) else units[i - 1].vowel
        if u.consonant and not last and s.name == "z" and before in ("pause", "N", "cl") and p["z_affricate"]:
            out.append(Segment("d", DZ_STOP * s.duration, s.t0, list(s.f0), s.tag))
            s.duration *= 1 - DZ_STOP
        elif u.vowel == "N" and last and s.name in ("N", "n", "m") and p["N_nasal_vowel"]:
            nxt = units[i + 1] if i + 1 < len(units) else None
            if isinstance(nxt, Mora) and nxt.consonant in NASAL_VOWEL_BEFORE:
                s.name, s.tag = "M", "nasal-vowel"
        out.append(s)
    t = 0.0
    for s in out:
        s.t0, t = t, t + s.duration
    return out


def breath_marks(text: str, units) -> list[str]:
    """The punctuation that ends each breath group ("" when it cannot be told), from the
    text. OpenJTalk writes one pause per run of punctuation (not at the end of the text)."""
    runs = re.findall(f"[{TERMINALS}]+", text.strip())
    groups = 1 + sum(isinstance(u, Pause) and u.kind == "pau" for u in units)
    if not re.search(f"[{TERMINALS}]+$", text.strip()):
        runs.append("")
    if len(runs) != groups:
        out = [""] * groups
        out[-1] = runs[-1] if runs else ""
        return out
    return runs


def _is_question(mark: str) -> bool:
    return "？" in mark or "?" in mark


def breath_last_moras(units) -> list[int]:
    """Mora number of the last mora of each breath group."""
    out, k, cur = [], -1, None
    for u in units:
        if isinstance(u, Mora):
            k += 1
            if cur is not None and u.breath_id != cur:
                out.append(k - 1)
            cur = u.breath_id
    out.append(k)
    return out


def question_lengthen(text, units, spans, segments, p: dict):
    """(segments, spans) with the last mora of each question breath group longer: its last
    segment (the vowel, or ん) gets (question_stretch - 1) x the mora, and what follows moves."""
    if not p["question"] or p["question_stretch"] == 1.0:
        return segments, spans
    mk = breath_marks(text, units)
    idx = [i for i, u in enumerate(units) if isinstance(u, Mora)]
    last = breath_last_moras(units)
    segs = [copy.copy(s) for s in segments]
    spans = list(spans)
    for g in sorted(range(len(last)), reverse=True):
        if g >= len(mk) or not _is_question(mk[g]):
            continue
        a, b = spans[idx[last[g]]]
        own = [k for k, s in enumerate(segs) if a - 1e-6 <= s.t0 < b - 1e-6]
        if not own:
            continue
        d = (p["question_stretch"] - 1.0) * (b - a)
        segs[own[-1]].duration += d
        for s in segs[own[-1] + 1:]:
            s.t0 += d
        spans = [(x + (d if x >= b - 1e-9 else 0.0), y + (d if y >= b - 1e-9 else 0.0)) for x, y in spans]
    return segs, spans


def _knots(y, units, spans, segments) -> list[list]:
    """apply_learned's knots: [time, semitones, mora number] at the vowel centres."""
    out, k = [], -1
    for (m, (a, b)), yy in zip([(m, s) for m, s in zip(units, spans) if isinstance(m, Mora)], y):
        k += 1
        if m.vowel not in "aiueoN":
            continue
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if m.consonant and len(own) > 1 else a
        out.append([(v0 + b) / 2, float(yy), k])
    return out


def question_rise(kn, text, units, spans, segments, p: dict) -> list[list]:
    """Knots with the last mora of each question breath group rising by rise_st."""
    mk = breath_marks(text, units)
    moras = [u for u in units if isinstance(u, Mora)]
    mspans = [s for m, s in zip(units, spans) if isinstance(m, Mora)]
    kn = [list(x) for x in kn]
    for g, m in enumerate(breath_last_moras(units)):
        if g >= len(mk) or not _is_question(mk[g]):
            continue
        a, b = mspans[m]
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if len(own) > 1 else a
        at = [x for x in kn if x[2] == m]
        if at:
            base = at[0][1]
            kn.remove(at[0])
        else:  # a devoiced last mora: from the last knot before it
            prev = [x for x in kn if x[2] < m]
            base = prev[-1][1] if prev else 0.0
        late = moras[m].consonant == "n" and moras[m].vowel == "o"
        t_from = v0 + p["rise_from_no" if late else "rise_from"] * (b - v0)
        kn += [[t_from, base, m], [b - .01, base + p["rise_st"], m]]
    kn.sort(key=lambda x: x[0])
    return kn


def short_range(kn, units, p: dict) -> list[list]:
    """The knots of a short sentence stretched around their mean up to short_sd of SD."""
    n = sum(isinstance(u, Mora) for u in units)
    if not p["short"] or n >= p["short_full"] or len(kn) < 2:
        return kn
    y = np.array([x[1] for x in kn])
    g = float(np.clip(p["short_sd"] / max(y.std(), 1e-6), 1.0, p["short_max_gain"]))
    return [[x[0], float(y.mean() + g * (x[1] - y.mean())), x[2]] for x in kn]


def learned_with_rules(y, text, units, spans, segments, p: dict, mean=218.0):
    """apply_learned with the F0 rules of `p` (short range, question rise): writes F0 (Hz)
    into the segments. When neither applies to the sentence, apply_learned itself."""
    n = sum(isinstance(u, Mora) for u in units)
    question = p["question"] and any(_is_question(m) for m in breath_marks(text, units))
    if not question and not (p["short"] and n < p["short_full"]):
        return apply_learned(y, units, spans, segments, mean)
    from scipy.interpolate import PchipInterpolator
    kn = short_range(_knots(y, units, spans, segments), units, p)
    centre = float(np.mean([x[1] for x in kn])) if kn else 0.0
    if question:
        kn = question_rise(kn, text, units, spans, segments, p)
    kx = np.array([x[0] for x in kn])
    ky = np.array([x[1] - centre for x in kn])
    curve = PchipInterpolator(kx, ky) if len(kx) > 1 else (lambda t: np.full(np.shape(t), ky[0]))
    f0 = lambda t: mean * 2 ** (curve(np.clip(t, kx[0], kx[-1])) / 12)  # noqa: E731
    for s in segments:
        s.f0 = list(f0(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    return f0


# ---------------------------------------------------------------------------
# F0: Fujisaki rules (accent.py)


@dataclass
class Fujisaki:
    fb: float = 170.0
    ap_first: float = .32
    ap_next: float = .22
    aa: float = .30
    alpha: float = 3.0
    beta: float = 20.0
    gamma: float = .9
    lead: float = .05


def commands(units, spans, p):
    phrases, accents = [], []
    by_phrase: dict = {}
    for u, span in zip(units, spans):
        if isinstance(u, Mora):
            by_phrase.setdefault(u.phrase_id, []).append((u, span))
    seen_breath = set()
    for pid in sorted(by_phrase):
        moras = by_phrase[pid]
        u0 = moras[0][0]
        start, end = moras[0][1][0], moras[-1][1][1]
        if u0.breath_id not in seen_breath:
            seen_breath.add(u0.breath_id)
            phrases.append((start - .2, p.ap_first if not phrases else p.ap_next))
        typ = u0.accent_type
        on = moras[0][1][0] if typ == 1 or len(moras) == 1 else moras[1][1][0]
        off = end if typ == 0 else moras[min(typ, len(moras)) - 1][1][1]
        amp = p.aa * (0.8 if typ == 0 else 1.0)
        if off > on:
            accents.append((on - p.lead, off - p.lead, amp))
    return phrases, accents


def f0_curve(t, phrases, accents, p):
    log = np.full_like(t, np.log(p.fb))
    for t0, ap in phrases:
        x = np.clip(t - t0, 0, None)
        log += ap * p.alpha**2 * x * np.exp(-p.alpha * x)
    ga = lambda x: np.minimum(1 - (1 + p.beta * x) * np.exp(-p.beta * x), p.gamma) * (x > 0)  # noqa: E731
    for t1, t2, aa in accents:
        log += aa * (ga(t - t1) - ga(t - t2))
    return np.exp(log)


# ---------------------------------------------------------------------------
# F0: learned from accent features (accent_f0.py)

VOICED = {"g", "z", "d", "b", "n", "m", "r", "y", "w", "j", "gy", "ny", "my", "ry", "by", "dy", "v", ""}


def features(units):
    """(moras, feature matrix) of the output of `parse`."""
    ph, br, cur = [], [], None
    for m in units:
        if isinstance(m, Pause):
            continue
        if cur != (m.breath_id, m.phrase_id):
            ph.append([]); br.append(m.breath_id); cur = (m.breath_id, m.phrase_id)  # noqa: E702
        ph[-1].append(m)
    moras = [m for p in ph for m in p]
    rows = []
    n, nb = len(moras), max(br) + 1 if br else 1
    hl = []
    for p in ph:
        t = p[0].accent_type; L = len(p)  # noqa: E702
        for k in range(1, L + 1):
            hl.append(int(k == 1 and (t == 1 or L == 1) or k > 1 and (t == 0 or k <= t)))
    i = 0
    for q, p in enumerate(ph):
        t, L = p[0].accent_type, len(p)
        same = [x for x in range(len(ph)) if br[x] == br[q]]
        for k, m in enumerate(p, 1):
            nuc = t if t else L + 1
            b0 = sum(len(ph[x]) for x in same if x < q); bn = sum(len(ph[x]) for x in same)  # noqa: E702
            pv, nx = ((ph[q - 1] if q and br[q - 1] == br[q] else None),
                      (ph[q + 1] if q + 1 < len(ph) and br[q + 1] == br[q] else None))
            acc = [x for x in same if x < q and ph[x][0].accent_type]
            v = "aiueoN".find(m.vowel.lower() if m.vowel != "N" else "N")
            rows.append([k, L - k, L, t, int(t == 0), k - nuc, int(k > nuc), int(k == nuc), hl[i],
                         hl[i - 1] if i else 0, hl[i + 1] if i + 1 < n else 0,
                         min(k, 4), int(k == 1), int(k == 2), q, len(ph) - q, same.index(q), len(same),
                         len(same) - same.index(q), br[q], nb, b0 + k, bn - b0 - k, bn, i / n,
                         len(acc), len(pv) if pv else 0, (pv[0].accent_type if pv else -1),
                         int(pv is not None and pv[0].accent_type > 0), len(nx) if nx else 0,
                         nx[0].accent_type if nx else -1,
                         int(m.consonant in VOICED), int(bool(m.consonant)), *(int(v == z) for z in range(6)),
                         int(m.vowel.isupper())])
            i += 1
    return moras, np.array(rows, float)


def _main_checkout() -> Path:
    """The main checkout of this repository (a worktree's `.git` is a file naming it)."""
    root = Path(__file__).resolve().parents[2]
    g = root / ".git"
    if g.is_file():
        m = re.match(r"gitdir:\s*(.+)", g.read_text().strip())
        if m:
            return Path(m.group(1)).resolve().parents[2]
    return root


def model_path() -> Path:
    """`VTL_F0_MODEL`, else experiments/world-decomposition/out/f0-model.pkl of the main checkout."""
    p = os.environ.get("VTL_F0_MODEL")
    return Path(p) if p else _main_checkout() / "experiments/world-decomposition/out/f0-model.pkl"


_model: dict = {}


def load_model() -> tuple[Any, str]:
    """(model or None, why not). The file is a pickle trained from the JVS corpus (kept out
    of git; research / non-commercial use): only a file the user made is read."""
    p = model_path()
    if not p.exists():
        return None, f"no model at {p}"
    mt = p.stat().st_mtime
    if _model.get("key") != (str(p), mt):
        try:
            with open(p, "rb") as f:
                _model.update(key=(str(p), mt), model=pickle.load(f), why="")
        except Exception as e:  # noqa: BLE001  (missing scikit-learn, a broken file)
            _model.update(key=(str(p), mt), model=None, why=f"{type(e).__name__}: {e}")
    return _model["model"], _model["why"]


def predict(model, units) -> np.ndarray:
    """Semitones per mora around the sentence mean (`gain` restores the range lost to averaging)."""
    _, f = features(units)
    return np.mean([m.predict(f) for m in model["models"]], 0) * model["gain"]


def vowel_centres(units, spans, segments) -> list[tuple[int, float]]:
    """(mora number, time) of the vowel centre of each voiced mora (the F0 points)."""
    out, k = [], -1
    for u, (a, b) in zip(units, spans):
        if not isinstance(u, Mora):
            continue
        k += 1
        if u.vowel not in "aiueoN":
            continue
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if u.consonant and len(own) > 1 else a
        out.append((k, (v0 + b) / 2))
    return out


def apply_learned(y, units, spans, segments, mean=218.0):
    """accent_f0.apply with the predictions given: writes F0 (Hz) into the segments."""
    from scipy.interpolate import PchipInterpolator
    moras = [(m, s) for m, s in zip(units, spans) if isinstance(m, Mora)]
    kx, ky = [], []
    for (m, (a, b)), yy in zip(moras, y):
        if m.vowel not in "aiueoN":
            continue
        own = [s for s in segments if a - 1e-6 <= s.t0 < b - 1e-6]
        v0 = own[-1].t0 if m.consonant and len(own) > 1 else a
        kx.append((v0 + b) / 2); ky.append(float(yy))  # noqa: E702
    ky = np.array(ky) - np.mean(ky)
    curve = PchipInterpolator(kx, ky) if len(kx) > 1 else (lambda t: np.full(np.shape(t), ky[0]))
    f0 = lambda t: mean * 2 ** (curve(np.clip(t, kx[0], kx[-1])) / 12)  # noqa: E731
    for s in segments:
        s.f0 = list(f0(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    return f0


def write_seg(segments) -> str:
    lines = []
    for s in segments:
        f = s.f0 if s.name else [0, 0, 0]
        ja = " timing = ja;" if s.name in JA_TIMING else ""
        ja += "".join(f" {k} = {v:.4f};" for k, v in TIMING.get(s.name, {}).items())
        lines.append(f"name = {s.name}; duration_s = {s.duration:.6f}; "
                     f"f0_20%_Hz = {f[0]:.2f}; f0_50%_Hz = {f[1]:.2f}; f0_80%_Hz = {f[2]:.2f};{ja}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Painting time spans of a gesture sequence (gestures.py's Tier.paint)

EPS = 2e-6  # boundaries closer than this are the same (durations have six decimals)


def _items(gs) -> list:
    out, t = [], 0.0
    for g in gs:
        out.append([t, t + g[2], g])
        t += g[2]
    return out


def _gestures(items) -> tuple:
    items = sorted([x for x in items if x[1] - x[0] > EPS / 2], key=lambda x: x[0])
    return tuple((g[0], g[1], quantize(e - s), g[3], g[4]) for s, e, g in items)


def paint(gs, t0: float, t1: float, pieces, *, clip_end=True) -> tuple:
    """Overwrite [t0, t1) of a sequence with `pieces` [(end time, (value, slope, tau, neutral)), ...]
    (the last end is t1), splitting the gestures at the edges. With `clip_end` (as
    Tier.paint), nothing goes past the end of the sequence."""
    items = _items(gs)
    end = items[-1][1] if items else 0.0
    t0 = max(t0, 0.0)
    if clip_end:
        t1 = min(t1, end)
        pieces = [(min(e, t1), v) for e, v in pieces]
    if t1 <= t0:
        return tuple(gs)
    for s, e, _ in items:  # snap to the boundaries there are
        if abs(s - t0) < EPS: t0 = s  # noqa: E701
        if abs(e - t1) < EPS: t1 = e  # noqa: E701
    out = []
    for s, e, g in items:
        if e <= t0 + EPS / 2 or s >= t1 - EPS / 2:
            out.append([s, e, g])
            continue
        if s < t0:
            out.append([s, t0, g])
        if e > t1:
            out.append([t1, e, g])
    prev = t0
    for k, (e, (v, slope, tau, neutral)) in enumerate(pieces):
        e = t1 if k == len(pieces) - 1 else min(max(e, prev), t1)
        out.append([prev, e, (v, slope, 0.0, tau, neutral)])
        prev = e
    return _gestures(out)


def paint_one(gs, t0, t1, value, neutral=False, tau=None) -> tuple:
    """Tier.paint: one gesture over [t0, t1); slope and time constant from the first gesture it covers."""
    items = _items(gs)
    template = next((g for s, e, g in items if not (e <= max(t0, 0.0) or s >= t1)), None)
    slope = template[1] if template else 0.0
    t = tau if tau is not None else (template[3] if template else 0.01)
    return paint(gs, t0, t1, [(t1, (value, slope, t, 1 if neutral else 0))])


def patch_score(seqs: dict, segments) -> dict:
    """The Japanese fixes the seg format cannot express (accent.patch_score): a devoiced
    vowel and its onset get an open glottis; fu is bilabial; nasals open the velum wider."""
    seqs = dict(seqs)
    for i, s in enumerate(segments):
        t1 = s.t0 + s.duration
        if s.tag == "devoiced":
            start, k = s.t0, i - 1
            while k >= 0 and segments[k].tag == "devoiced-onset":
                start = segments[k].t0
                k -= 1
            seqs["glottal-shape-gestures"] = paint_one(seqs["glottal-shape-gestures"], start, t1, "voiceless-fricative")
        elif s.tag == "phi":
            seqs["lip-gestures"] = tuple(
                (g[0].replace("ll-dental-fricative", "ll-labial-fricative"),) + tuple(g[1:])
                if a < t1 and b > s.t0 - .06 else g
                for a, b, g in _items(seqs["lip-gestures"]))
    nasal = [s for s in segments if s.name in ("m", "n", "N")]
    seqs["velic-gestures"] = tuple(
        (f"{float(g[0]) * VELIC:.6f}",) + tuple(g[1:])
        if any(min(b, s.t0 + s.duration) - max(a, s.t0) > .005 for s in nasal) else g
        for a, b, g in _items(seqs["velic-gestures"]))
    for s in segments:  # ja-1.2.0: ん as a nasal vowel opens the velum over it
        if s.tag == "nasal-vowel":
            seqs["velic-gestures"] = paint_one(seqs["velic-gestures"], s.t0, s.t0 + s.duration,
                                               f"{NASAL_VOWEL_VELIC:.6f}", tau=NASAL_VOWEL_TAU)
    return seqs


# ---------------------------------------------------------------------------
# The input layer: a sentence and its edits

SETTINGS = {
    "rules": "ja-1.2.0",       # a rule set of RULES; a sentence saved without one is ja-1.1.4
    "f0": "learned",       # "learned" | "rule"
    "rate": 1.0,           # speech rate (x)
    "mean": None,          # Hz; None: the model's own level (218 Hz learned, the rules' own)
    "range": 1.0,          # pitch range (x, around the mean)
    "devoice": "keep",     # "keep" | "drop"
    "palatal_i": False,
}
SETTING_RANGES = {"rate": (0.5, 2.0), "mean": (100.0, 400.0), "range": (0.0, 2.5)}
MIN_SEGMENT = 0.005


def new_sentence(sid: str, text: str, speaker: str | None = None) -> dict:
    return {"id": sid, "text": text, "speaker": speaker, "settings": dict(SETTINGS),
            "accent": None, "lengths": {}, "pitch": {}, "overrides": []}


def settings_of(sentence: dict) -> dict:
    return SETTINGS | (sentence.get("settings") or {})


def mora_key(m: Mora) -> str:
    return f"{m.consonant}{m.vowel}"


def accent_sig(units) -> str:
    return " ".join(mora_key(m) for m in units if isinstance(m, Mora))


def phrases_of(units) -> list[list[int]]:
    """[[first mora, accent type], ...] of the accent phrases."""
    out, cur = [], None
    k = -1
    for u in units:
        if not isinstance(u, Mora):
            continue
        k += 1
        if (u.breath_id, u.phrase_id) != cur:
            out.append([k, u.accent_type])
            cur = (u.breath_id, u.phrase_id)
    return out


def breath_starts(units) -> set[int]:
    """Moras that begin a breath group (after a pause): a phrase always starts there."""
    out, k, cur = set(), -1, None
    for u in units:
        if isinstance(u, Mora):
            k += 1
            if u.breath_id != cur:
                out.add(k)
                cur = u.breath_id
    return out


def set_phrases(units, phrases) -> None:
    """Give the moras the phrases [[first mora, type], ...] (types clipped to the phrase)."""
    moras = [u for u in units if isinstance(u, Mora)]
    starts_ = [p[0] for p in phrases]
    for q, (s, typ) in enumerate(phrases):
        e = starts_[q + 1] if q + 1 < len(phrases) else len(moras)
        n = e - s
        for k in range(s, e):
            m = moras[k]
            m.phrase_id, m.position, m.phrase_len = q, k - s + 1, n
            m.accent_type = int(min(max(typ, 0), n))


def valid_phrases(units, phrases) -> list[list[int]]:
    n = sum(isinstance(u, Mora) for u in units)
    starts_ = sorted({int(p[0]) for p in phrases if 0 <= int(p[0]) < n} | breath_starts(units))
    types = {int(p[0]): int(p[1]) for p in phrases}
    return [[s, types.get(s, 0)] for s in starts_]


# ---------------------------------------------------------------------------
# The intermediate layer


@dataclass
class Intermediate:
    units: list
    spans: list
    segments: list
    seg_text: str
    f0: Any                 # t -> Hz, as written into the segments
    base_f0: Any            # before the pitch edits
    rule_f0: Any            # Fujisaki rules, for comparison
    points: list            # [(mora number, time)]
    source: str             # "learned" | "rule"
    why: str                # why the rules, when learned was asked for
    orig_phrases: list
    edited: dict

    @property
    def duration(self) -> float:
        s = self.segments[-1]
        return s.t0 + s.duration


def _apply_lengths(segments, spans, lengths: dict) -> tuple[list, list, set]:
    old = [s.t0 for s in segments] + [segments[-1].t0 + segments[-1].duration]
    done = set()
    for k, v in lengths.items():
        i, _, name = k.partition(":")
        i = int(i)
        if 0 <= i < len(segments) and segments[i].name == name:
            segments[i].duration = max(MIN_SEGMENT, float(v))
            done.add(i)
    t = 0.0
    for s in segments:
        s.t0, t = t, t + s.duration
    new = [s.t0 for s in segments] + [t]
    spans = [tuple(float(x) for x in np.interp(sp, old, new)) for sp in spans]
    return segments, spans, done


def intermediate(sentence: dict) -> Intermediate:
    st = settings_of(sentence)
    units = parse_cached(sentence["text"])
    if not any(isinstance(u, Mora) for u in units):
        raise ValueError("no moras in the text")
    orig = phrases_of(units)
    edited = {"accent": False, "lengths": set(), "pitch": set()}
    acc = sentence.get("accent")
    if acc and acc.get("sig") == accent_sig(units):
        ph = valid_phrases(units, acc["phrases"])
        set_phrases(units, ph)
        edited["accent"] = ph != orig
    segments, spans = to_segments(units, rate=float(st["rate"]), japanese=True,
                                  palatal_i=bool(st["palatal_i"]), devoice=st["devoice"])
    jr = JA_RULES[st["rules"]]
    if jr is not None:  # ja-1.2.0: durations, then the allophones (ja120.intermediate)
        segments, spans = question_lengthen(sentence["text"], units, spans, segments, jr)
        segments = allophones(units, spans, segments, jr)
    if sentence.get("lengths"):
        segments, spans, edited["lengths"] = _apply_lengths(segments, spans, sentence["lengths"])
    p = Fujisaki()
    phrases, accents = commands(units, spans, p)
    rule = lambda t: f0_curve(np.asarray(t, float), phrases, accents, p)  # noqa: E731
    for s in segments:
        s.f0 = list(rule(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    source, why, f0 = "rule", "", rule
    if st["f0"] == "learned":
        model, why = load_model()
        if model is not None:
            y = predict(model, units) * float(st["range"])
            if jr is None:
                f0 = apply_learned(y, units, spans, segments, float(st["mean"] or 218.0))
            else:
                f0 = learned_with_rules(y, sentence["text"], units, spans, segments, jr, float(st["mean"] or 218.0))
            source = "learned"
    points = vowel_centres(units, spans, segments)
    written = base = f0  # the curve whose values the segments hold
    if source == "rule" and (st["mean"] is not None or float(st["range"]) != 1.0) and points:
        # the rules' level and range: scaled around the mean over the F0 points
        gm = float(np.exp(np.mean(np.log(rule(np.array([t for _, t in points]))))))
        target, r = float(st["mean"] or gm), float(st["range"])
        base = lambda t, gm=gm: target * (rule(t) / gm) ** r  # noqa: E731
    moras = [u for u in units if isinstance(u, Mora)]
    pitch = {}
    for k, v in (sentence.get("pitch") or {}).items():
        i, _, key = k.partition(":")
        i = int(i)
        if 0 <= i < len(moras) and mora_key(moras[i]) == key and float(v) != 0.0:
            pitch[i] = float(v)
    edited["pitch"] = set(pitch)
    f0 = base
    if pitch and points:
        px = np.array([t for _, t in points])
        py = np.array([pitch.get(k, 0.0) for k, _ in points])
        f0 = lambda t, base=base: base(t) * 2 ** (np.interp(t, px, py) / 12)  # noqa: E731
    if f0 is not written:
        for s in segments:
            s.f0 = list(f0(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)])))
    return Intermediate(units, spans, segments, write_seg(segments), f0, base, rule, points,
                        source, why if st["f0"] == "learned" and source == "rule" else "", orig, edited)


_inters: OrderedDict[str, Intermediate] = OrderedDict()
_inter_lock = threading.Lock()


def intermediate_cached(sentence: dict) -> Intermediate:
    """`intermediate`, kept for the last sentences asked (by what it depends on; do not change the result)."""
    st = settings_of(sentence)
    why = load_model()[1] if st["f0"] == "learned" else ""
    k = json.dumps([{x: sentence.get(x) for x in ("text", "accent", "lengths", "pitch")}, st, str(model_path()), why],
                   sort_keys=True, ensure_ascii=False)
    with _inter_lock:
        if k in _inters:
            _inters.move_to_end(k)
            return _inters[k]
    i = intermediate(sentence)
    with _inter_lock:
        _inters[k] = i
        while len(_inters) > 64:
            _inters.popitem(last=False)
    return i


# ---------------------------------------------------------------------------
# The score layer and the overrides


def anchor(t: float, segments) -> list:
    """A time as [segment index, segment name, fraction of the segment]."""
    t0s = [s.t0 for s in segments]
    k = max(0, bisect_right(t0s, t) - 1)
    s = segments[k]
    return [k, s.name, (t - s.t0) / s.duration if s.duration > 0 else 0.0]


def _index_map(old_names: list, new_names: list) -> dict[int, int]:
    m: dict[int, int] = {}
    if old_names == new_names:
        return {i: i for i in range(len(old_names))}
    sm = difflib.SequenceMatcher(None, old_names, new_names, autojunk=False)
    for tag, i1, i2, j1, _ in sm.get_opcodes():
        if tag == "equal":
            for d in range(i2 - i1):
                m[i1 + d] = j1 + d
    return m


def _resolve(a: list, imap: dict, segments) -> float | None:
    j = imap.get(a[0])
    if j is None or segments[j].name != a[1]:
        return None
    s = segments[j]
    return s.t0 + a[2] * s.duration


def derive(base: dict, edited: dict, segments) -> list[dict]:
    """The overrides that turn the generated score `base` into `edited`: one per changed
    run of gestures, its boundaries anchored to the segments."""
    names = [s.name for s in segments]
    out = []
    for info in SEQUENCES:
        b, e = tuple(base[info.type]), tuple(edited[info.type])
        if b == e:
            continue
        se = starts(e)
        sm = difflib.SequenceMatcher(None, b, e, autojunk=False)
        for tag, _, _, j1, j2 in sm.get_opcodes():
            if tag == "equal" or j1 == j2:
                continue
            out.append({
                "seq": info.type, "segs": names, "start": anchor(se[j1], segments),
                "gestures": [[g[0], g[1], g[3], g[4], anchor(se[j] + g[2], segments)]
                             for j, g in zip(range(j1, j2), e[j1:j2])],
            })
    return out


def apply_overrides(seqs: dict, overrides: list, segments) -> tuple[dict, list[int], list[int]]:
    """Apply the overrides where their segments still exist; (sequences, applied, detached)."""
    seqs = dict(seqs)
    names = [s.name for s in segments]
    maps: dict = {}
    applied, detached = [], []
    for n, ov in enumerate(overrides):
        key = tuple(ov["segs"])
        if key not in maps:
            maps[key] = _index_map(list(key), names)
        imap = maps[key]
        t0 = _resolve(ov["start"], imap, segments)
        ends = [_resolve(g[4], imap, segments) for g in ov["gestures"]]
        if t0 is None or any(e is None for e in ends) or ov["seq"] not in seqs:
            detached.append(n)
            continue
        pieces = [(e, (g[0], g[1], g[2], g[3])) for e, g in zip(ends, ov["gestures"])]
        seqs[ov["seq"]] = paint(seqs[ov["seq"]], t0, ends[-1], pieces, clip_end=False)
        applied.append(n)
    return seqs, applied, detached


def mappable(ov: dict, segments) -> bool:
    imap = _index_map(list(ov["segs"]), [s.name for s in segments])
    return all(_resolve(a, imap, segments) is not None for a in [ov["start"]] + [g[4] for g in ov["gestures"]])


@dataclass
class Generated:
    inter: Intermediate
    base_text: str
    base: dict          # sequence type -> gestures


class Generator:
    """Sentence input -> intermediate and the generated score, cached by what they depend on."""

    def __init__(self, size: int = 96):
        self.size = size
        self.items: OrderedDict[str, Generated] = OrderedDict()
        self.lock = threading.Lock()

    @staticmethod
    def key(sentence: dict, speaker_key: str) -> str:
        d = {k: sentence.get(k) for k in ("text", "settings", "accent", "lengths", "pitch")}
        d["settings"] = settings_of(sentence)
        _, why = load_model() if d["settings"]["f0"] == "learned" else (None, "")
        return hashlib.sha256(json.dumps([d, speaker_key, str(model_path()), why], sort_keys=True,
                                         ensure_ascii=False).encode()).hexdigest()

    def generate(self, sentence: dict, speaker) -> Generated:
        from .vtl import Backend, backend
        k = self.key(sentence, Backend._key_of(speaker))
        with self.lock:
            if k in self.items:
                self.items.move_to_end(k)
                return self.items[k]
        inter = intermediate_cached(sentence)
        text = backend().segments_to_score(speaker, inter.seg_text)
        sc = Score(xmltree.parse(text))
        patched = patch_score(dict(sc.sequences), inter.segments)
        for t, gs in patched.items():
            if gs != sc.sequences[t]:
                sc.set(("sequence", t), gs)
        g = Generated(inter, sc.text(), dict(sc.sequences))
        with self.lock:
            self.items[k] = g
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return g

    def final(self, sentence: dict, speaker) -> tuple[str, Generated, list[int], list[int]]:
        """The score of the sentence with its overrides: (text, generated, applied, detached)."""
        g = self.generate(sentence, speaker)
        ovs = sentence.get("overrides") or []
        if not ovs:
            return g.base_text, g, [], []
        seqs, applied, detached = apply_overrides(g.base, ovs, g.inter.segments)
        sc = Score(xmltree.parse(g.base_text))
        for t, gs in seqs.items():
            if gs != sc.sequences[t]:
                sc.set(("sequence", t), gs)
        return sc.text(), g, applied, detached


GENERATOR = Generator()


# ---------------------------------------------------------------------------
# The document: a list of sentences (`.talk.json`)

TALK_VERSION = 1


class Talk:
    """Sentences in order. Addresses: ("order",) -> tuple of ids; ("sentence", id) -> the
    sentence's input (a dict; None when there is none)."""

    def __init__(self, data: dict | None = None, path: Path | None = None):
        self.path = Path(path) if path else None
        data = data or {}
        self.sentences: dict[str, dict] = {}
        for s in data.get("sentences", []):
            saved = s.get("settings") or {}
            s = new_sentence(str(s["id"]), s.get("text", ""), s.get("speaker")) | s
            # a sentence keeps its rule set; one saved without (before ja-1.2.0) is ja-1.1.4
            rules = saved.get("rules", "ja-1.1.4")
            s["settings"] = {k: v for k, v in settings_of(s).items() if k in SETTINGS} | {
                "rules": rules if rules in RULES else "ja-1.1.4"}
            self.sentences[s["id"]] = s
        self.order: list[str] = list(self.sentences)

    @classmethod
    def load(cls, path: str | Path) -> "Talk":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("kind") != "talk":
            raise ValueError("not a talk file")
        return cls(data, Path(path))

    def text(self) -> str:
        from .names import APP_ID
        return json.dumps({"kind": "talk", "version": TALK_VERSION, "app": APP_ID,
                           "sentences": [self.sentences[i] for i in self.order]},
                          ensure_ascii=False, indent=1) + "\n"

    def save(self, path: str | Path | None = None) -> Path:
        p = Path(path) if path else self.path
        if p is None:
            raise ValueError("no path to save to")
        p.write_text(self.text(), encoding="utf-8")
        self.path = p
        return p

    def free_id(self) -> str:
        n = max([int(m.group(1)) for i in self.sentences if (m := re.fullmatch(r"s(\d+)", i))] + [0])
        return f"s{n + 1}"

    def canonical(self, address) -> tuple:
        return tuple(address)

    def get(self, address) -> Any:
        kind, *rest = address
        if kind == "order":
            return tuple(self.order)
        if kind == "sentence":
            s = self.sentences.get(rest[0])
            return copy.deepcopy(s) if s is not None else None
        raise KeyError(f"no such address: {address!r}")

    def set(self, address, value) -> Any:
        kind, *rest = address
        if kind == "order":
            self.order = [str(i) for i in value]
            return tuple(self.order)
        if kind == "sentence":
            if value is None:
                self.sentences.pop(rest[0], None)
                return None
            v = json.loads(json.dumps(value, ensure_ascii=False))  # plain JSON values only
            v["id"] = rest[0]
            self.sentences[rest[0]] = v
            return copy.deepcopy(v)
        raise KeyError(f"no such address: {address!r}")

    def to_json(self) -> dict:
        return {"path": str(self.path) if self.path else None, "order": list(self.order),
                "sentences": copy.deepcopy(self.sentences)}


def _stderr(msg: str) -> None:
    print(msg, file=sys.stderr)
