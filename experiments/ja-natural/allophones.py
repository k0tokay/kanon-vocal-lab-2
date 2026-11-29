"""Conditional allophones of Japanese, as rules on the segments of app_core.speak.

Three pure functions, meant to be ported into `speak.py`:

- `apply(units, spans, segments, allo)`: the segments of `speak.to_segments` -> new segments
  (renamed, split or tagged by context). Durations are kept, so `spans` stay valid.
- `write_seg(segments)`: `speak.write_seg` plus the timing labels of the tags (TAG_TIMING).
- `patch_score(seqs, segments)`: after `speak.patch_score`, the edits of the tags that the
  seg format cannot express (a fricative for a closure, an open velum on a vowel, ...).

`allo` is a settings dict (ALLO for the keys and the defaults, OFF = rules ja-1.1.4).
Every rule reads only the moras (`speak.Mora`, `speak.Pause`) and the segments.
"""
from __future__ import annotations

import copy

import numpy as np

# The settings. OFF reproduces ja-1.1.4 exactly (the segments are not changed).
OFF = {
    "g": "stop",            # g not at the start of an accent phrase: "stop" | "fric" [ɣ] | "nasal" [ŋ]
    "b": "stop",            # b between vowels: "stop" | "fric" [β]
    "z_affricate": False,   # z after a pause, N or cl: [dz] (VTL has no dz: d + z)
    "N_place": False,       # N before a vowel, s z sh h y w: a nasal vowel (not a velar closure)
    "N_vowel": "prev",      # the vowel of that nasal vowel: "prev" (the vowel before) | "M" [ɰ̃]
    "N_final": "velar",     # N before a pause: "velar" [ŋ] | "nasal-vowel" [ɯ̃]
    "r_initial": False,     # r after a pause or N: a firmer tap
    "h_voiced": False,      # h between voiced sounds: breathy [ɦ]
}
ALLO = OFF | {"z_affricate": True, "N_place": True, "N_vowel": "M"}  # proposed: the rules that came closer to JVS (README)

# Numbers (cm^2, s). The nasal velum of VTL is .3 (m N) and .2 (n), doubled by speak.VELIC.
NASAL_VOWEL_VELIC = 0.3
NASAL_VOWEL_TAU = 0.012
DZ_STOP = 0.4               # stop part of [dz], as VTL splits dZ and dz\
TAG_TIMING = {
    # an initial tap: closer and longer than the medial one (speak.TIMING["4"]: .014 s, .13 cm^2)
    "tap-firm": {"contact_s": .022, "contact_cm2": .02, "onset_tau_s": .010, "offset_tau_s": .008},
}
FRIC_OF = {"tb-velar-closure": "tb-velar-fricative", "ll-labial-closure": "ll-labial-fricative"}
SEQ_OF = {"fric-g": "tongue-body-gestures", "fric-b": "lip-gestures"}
NASAL_VOWEL_BEFORE = {"", "s", "z", "sh", "h", "f", "y", "w", "hy"}  # "": a vowel


def _mora_classes():
    from app_core.speak import Mora, Pause  # noqa: PLC0415
    return Mora, Pause


def owners(units, spans, segments) -> list[int]:
    """The unit each segment belongs to: the one its end lies in (a geminate's consonant is
    merged into the cl before it, but ends in its own mora)."""
    ends = np.array([b for _, b in spans])
    out = []
    for s in segments:
        t = s.t0 + s.duration - 1e-4
        out.append(int(min(np.searchsorted(ends, t, side="right"), len(units) - 1)))
    return out


def _before(units, i):
    """What precedes unit i: "pause" (or the start), "N", "cl", or "vowel"."""
    Mora, _ = _mora_classes()
    if i == 0 or not isinstance(units[i - 1], Mora):
        return "pause"
    v = units[i - 1].vowel
    return v if v in ("N", "cl") else "vowel"


def _after(units, i):
    """The next mora's consonant ("" = a vowel), or None before a pause or the end."""
    Mora, _ = _mora_classes()
    if i + 1 >= len(units) or not isinstance(units[i + 1], Mora):
        return None
    return units[i + 1].consonant


def _prev_vowel(units, i):
    Mora, _ = _mora_classes()
    for k in range(i - 1, -1, -1):
        u = units[k]
        if not isinstance(u, Mora):
            break
        if u.vowel.lower() in "aiueo":
            v = u.vowel.lower()
            return "M" if v == "u" else v
    return "M"


def apply(units, spans, segments, allo: dict) -> list:
    """New segments with the allophones of `allo` (missing keys: OFF)."""
    from app_core.speak import Segment  # noqa: PLC0415
    Mora, _ = _mora_classes()
    a = OFF | (allo or {})
    own = owners(units, spans, segments)
    out = []
    for j, s in enumerate(segments):
        s = copy.deepcopy(s)
        i = own[j]
        u = units[i]
        if not isinstance(u, Mora) or not s.name:
            out.append(s)
            continue
        last = j + 1 >= len(segments) or own[j + 1] != i
        onset = u.consonant and not last
        first_of_onset = onset and (j == 0 or own[j - 1] != i or segments[j - 1].name == "")
        before = _before(units, i)
        medial = before == "vowel"
        # g: [ɣ] or [ŋ] inside an accent phrase (not after N or cl, where it stays a stop)
        if onset and s.name == "g" and first_of_onset and u.position > 1 and medial and not s.tag:
            if a["g"] == "fric":
                s.tag = "fric-g"
            elif a["g"] == "nasal":
                s.name = "N"
        # b: [β] between vowels
        elif onset and s.name == "b" and first_of_onset and medial and a["b"] == "fric" and not s.tag:
            s.tag = "fric-b"
        # z: [dz] after a pause, N or cl
        elif onset and s.name == "z" and before != "vowel" and a["z_affricate"]:
            d = Segment("d", DZ_STOP * s.duration, s.t0, list(s.f0), s.tag)
            s.duration *= 1 - DZ_STOP
            out.append(d)
        # r: a firmer tap after a pause or N
        elif onset and s.name == "4" and before in ("pause", "N") and a["r_initial"] and not s.tag:
            s.tag = "tap-firm"
        # h: breathy between voiced sounds
        elif onset and s.name == "h" and medial and a["h_voiced"] and not s.tag:
            s.tag = "h-voiced"
        # N: by what follows
        elif u.vowel == "N" and last and s.name in ("N", "n", "m"):
            nxt = _after(units, i)
            if nxt is None and a["N_final"] == "nasal-vowel":
                s.name, s.tag = "M", "nasal-vowel"
            elif nxt is not None and a["N_place"] and nxt in NASAL_VOWEL_BEFORE:
                s.name, s.tag = (_prev_vowel(units, i) if a["N_vowel"] == "prev" else "M"), "nasal-vowel"
        out.append(s)
    t = 0.0
    for s in out:
        s.t0, t = t, t + s.duration
    return out


def write_seg(segments) -> str:
    """speak.write_seg with the timing labels of TAG_TIMING (they replace the name's own)."""
    from app_core.speak import JA_TIMING, TIMING  # noqa: PLC0415
    lines = []
    for s in segments:
        f = s.f0 if s.name else [0, 0, 0]
        ja = " timing = ja;" if s.name in JA_TIMING else ""
        params = TIMING.get(s.name, {}) | TAG_TIMING.get(s.tag, {})
        ja += "".join(f" {k} = {v:.4f};" for k, v in params.items())
        lines.append(f"name = {s.name}; duration_s = {s.duration:.6f}; "
                     f"f0_20%_Hz = {f[0]:.2f}; f0_50%_Hz = {f[1]:.2f}; f0_80%_Hz = {f[2]:.2f};{ja}")
    return "\n".join(lines) + "\n"


LEAD = .06


def _overlap(a, b, s, lead=0.0):
    return min(b, s.t0 + s.duration) - max(a, s.t0 - lead)


def patch_score(seqs: dict, segments) -> dict:
    """The score edits of the tags, after speak.patch_score:
    fric-g / fric-b: the closure gesture of the segment becomes the fricative of the same place,
    and its `voiced-plosive` glottis `voiced-fricative`; nasal-vowel: the velum opens over the
    segment; h-voiced: the glottis of the h is `breathy`."""
    from app_core.speak import _items, paint_one  # noqa: PLC0415
    seqs = dict(seqs)
    for s in segments:
        t1 = s.t0 + s.duration
        if s.tag in SEQ_OF:
            # VTL puts the closure gesture before the segment (timing = ja): take the one gesture
            # of each kind that overlaps most with [t0 - LEAD, t1]
            for name, test, to in ((SEQ_OF[s.tag], lambda v: v in FRIC_OF, lambda v: FRIC_OF[v]),
                                   ("glottal-shape-gestures", lambda v: v == "voiced-plosive",
                                    lambda v: "voiced-fricative")):
                items = _items(seqs[name])
                ov = [(_overlap(a, b, s, LEAD), k) for k, (a, b, g) in enumerate(items) if test(g[0])]
                ov = [x for x in ov if x[0] > .005]
                if ov:
                    k = max(ov)[1]
                    seqs[name] = tuple((to(g[0]),) + tuple(g[1:]) if n == k else g
                                       for n, (a, b, g) in enumerate(items))
        elif s.tag == "nasal-vowel":
            seqs["velic-gestures"] = paint_one(seqs["velic-gestures"], s.t0, t1, f"{NASAL_VOWEL_VELIC:.6f}",
                                               tau=NASAL_VOWEL_TAU)
        elif s.tag == "h-voiced":
            seqs["glottal-shape-gestures"] = tuple(
                ("breathy",) + tuple(g[1:]) if g[0] in ("h", "voiceless-fricative") and _overlap(a, b, s) > .005 else g
                for a, b, g in _items(seqs["glottal-shape-gestures"]))
    return seqs
