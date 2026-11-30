"""Operations on talks (`talk.*`): the sentences and their edits.

Each changes only the sentence's input (`("sentence", id)`) or the order of
the sentences (`("order",)`); the intermediate and the score are made from it
(`speak.py`). A linked score follows (see `Project._sync_links`).

- `talk.add_sentence`, `.delete_sentence`, `.move_sentence`, `.set_text`;
- `talk.set_accent` (the nucleus of a phrase, 0 = heiban), `.toggle_cut` (a phrase
  boundary before a mora);
- `talk.set_boundary` (the boundary between two phonemes: their lengths);
- `talk.set_pitch` (semitones at a mora, 0 removes the edit);
- `talk.set_setting`, `.set_speaker`;
- `talk.set_input` (lengths, pitch and settings at once: an estimate applied);
- `talk.reset` (one kind of edit, or all), `.drop_override`.
"""

from __future__ import annotations

import difflib
import math

from . import speak
from .ops import Context, operator


def _sentence(ctx: Context, talk: str, sentence: str) -> dict:
    s = ctx.get(talk, ("sentence", sentence))
    if s is None:
        raise KeyError(f"no sentence {sentence!r}")
    return s


def _put(ctx: Context, talk: str, s: dict) -> dict:
    return ctx.set(talk, ("sentence", s["id"]), s)


def _clamp(v: float, lo: float, hi: float) -> float:
    return min(max(float(v), lo), hi)


@operator("talk.add_sentence", "Add sentence")
def add_sentence(ctx: Context, talk: str, text: str = "", after: str | None = None) -> str:
    """A new sentence after `after` (at the end without), with its speaker and settings. Returns its id."""
    tk = ctx.project.talks[talk]
    sid = tk.free_id()
    s = speak.new_sentence(sid, text)
    order = list(ctx.get(talk, ("order",)))
    if after in tk.sentences:
        src = tk.sentences[after]
        s["speaker"], s["settings"] = src.get("speaker"), dict(speak.settings_of(src))
        order.insert(order.index(after) + 1, sid)
    else:
        order.append(sid)
    ctx.set(talk, ("sentence", sid), s)
    ctx.set(talk, ("order",), order)
    return sid


@operator("talk.delete_sentence", "Delete sentence")
def delete_sentence(ctx: Context, talk: str, sentence: str) -> None:
    order = [i for i in ctx.get(talk, ("order",)) if i != sentence]
    if not order:
        raise ValueError("the last sentence stays")
    _sentence(ctx, talk, sentence)
    ctx.set(talk, ("order",), order)
    ctx.set(talk, ("sentence", sentence), None)


@operator("talk.move_sentence", "Move sentence")
def move_sentence(ctx: Context, talk: str, sentence: str, index: int) -> None:
    order = [i for i in ctx.get(talk, ("order",)) if i != sentence]
    _sentence(ctx, talk, sentence)
    order.insert(int(_clamp(index, 0, len(order))), sentence)
    ctx.set(talk, ("order",), order)


def _remap(keys: dict, old: list[str], new: list[str]) -> dict:
    """Edits keyed "index:name" moved to where the same names are in `new`."""
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    m = {}
    for tag, i1, i2, j1, _ in sm.get_opcodes():
        if tag == "equal":
            m.update({i1 + d: j1 + d for d in range(i2 - i1)})
    out = {}
    for k, v in keys.items():
        i, _, name = k.partition(":")
        j = m.get(int(i))
        if j is not None and new[j] == name:
            out[f"{j}:{name}"] = v
    return out


@operator("talk.set_text", "Edit sentence text")
def set_text(ctx: Context, talk: str, sentence: str, text: str) -> str:
    """Change the text. Lengths and pitch edits move with the phonemes and moras that
    stay; the accent edit stays only if the moras are the same. Overrides keep their
    own anchors (those that do not map any more are detached)."""
    s = _sentence(ctx, talk, sentence)
    text = str(text).strip()
    if text == s["text"]:
        return text
    old_t, s["text"] = s["text"], text
    if old_t and text and (s.get("lengths") or s.get("pitch")):
        try:
            plain = lambda t: dict(s, text=t, accent=None, lengths={}, pitch={})  # noqa: E731
            a, b = speak.intermediate(plain(old_t)), speak.intermediate(plain(text))
            s["lengths"] = _remap(s.get("lengths") or {}, [x.name for x in a.segments], [x.name for x in b.segments])
            mk = lambda i: [speak.mora_key(u) for u in i.units if isinstance(u, speak.Mora)]  # noqa: E731
            s["pitch"] = _remap(s.get("pitch") or {}, mk(a), mk(b))
        except ValueError:  # a text without moras
            s["lengths"], s["pitch"] = {}, {}
    _put(ctx, talk, s)
    return text


def _inter(s: dict) -> speak.Intermediate:
    return speak.intermediate(s)


@operator("talk.set_accent", "Set accent nucleus")
def set_accent(ctx: Context, talk: str, sentence: str, phrase: int, type: int) -> None:  # noqa: A002
    """Accent type of the phrase starting at mora `phrase`: the mora the pitch falls
    after (1 = atamadaka), 0 = heiban."""
    s = _sentence(ctx, talk, sentence)
    i = _inter(s)
    ph = speak.phrases_of(i.units)
    for p in ph:
        if p[0] == int(phrase):
            p[1] = int(type)
            break
    else:
        raise KeyError(f"no phrase starts at mora {phrase}")
    s["accent"] = {"sig": speak.accent_sig(i.units), "phrases": ph}
    _put(ctx, talk, s)


@operator("talk.toggle_cut", "Toggle accent phrase boundary")
def toggle_cut(ctx: Context, talk: str, sentence: str, mora: int) -> bool:
    """Start or stop an accent phrase at mora `mora`. Joined phrases keep the first
    phrase's nucleus (or the second's when the first is heiban). Returns whether a phrase starts there now."""
    s = _sentence(ctx, talk, sentence)
    i = _inter(s)
    ph = speak.phrases_of(i.units)
    n = sum(isinstance(u, speak.Mora) for u in i.units)
    k = int(mora)
    if not 0 < k < n or k in speak.breath_starts(i.units):
        raise ValueError("a phrase always starts there")
    starts = [p[0] for p in ph]
    if k in starts:
        q = starts.index(k)
        a, b = ph[q - 1], ph[q]
        a[1] = a[1] if a[1] else (b[1] + (b[0] - a[0]) if b[1] else 0)
        del ph[q]
        now = False
    else:
        q = max(j for j, x in enumerate(starts) if x < k)
        a = ph[q]
        # the nucleus goes with the part it is in
        if a[1] and a[0] + a[1] - 1 >= k:  # in the second part
            b = [k, a[1] - (k - a[0])]
            a[1] = 0
        else:
            b = [k, 0]
        ph.insert(q + 1, b)
        now = True
    s["accent"] = {"sig": speak.accent_sig(i.units), "phrases": ph}
    _put(ctx, talk, s)
    return now


@operator("talk.set_boundary", "Move phoneme boundary")
def set_boundary(ctx: Context, talk: str, sentence: str, index: int, time: float) -> float:
    """Move the boundary between segments `index` and `index + 1` to `time` (s): the
    two lengths change, the rest stays. Returns the time it went to."""
    s = _sentence(ctx, talk, sentence)
    segs = _inter(s).segments
    k = int(index)
    if not 0 <= k < len(segs) - 1:
        raise IndexError(f"no boundary after segment {index}")
    a, b = segs[k], segs[k + 1]
    lo, hi = a.t0 + speak.MIN_SEGMENT, b.t0 + b.duration - speak.MIN_SEGMENT
    t = _clamp(time, lo, hi)
    if not math.isfinite(t):
        raise ValueError("not a time")
    lengths = dict(s.get("lengths") or {})
    lengths[f"{k}:{a.name}"] = round(t - a.t0, 6)
    lengths[f"{k + 1}:{b.name}"] = round(b.t0 + b.duration - t, 6)
    s["lengths"] = lengths
    _put(ctx, talk, s)
    return t


@operator("talk.set_pitch", "Set mora pitch")
def set_pitch(ctx: Context, talk: str, sentence: str, mora: int, value: float) -> float:
    """Raise (or lower) the F0 at mora `mora` by `value` semitones from the generated
    curve; 0 removes the edit. Between the points the change goes linearly."""
    s = _sentence(ctx, talk, sentence)
    moras = [u for u in speak.parse_cached(s["text"]) if isinstance(u, speak.Mora)]
    k = int(mora)
    if not 0 <= k < len(moras):
        raise IndexError(f"no mora {mora}")
    v = round(_clamp(value, -24.0, 24.0), 3)
    pitch = {kk: vv for kk, vv in (s.get("pitch") or {}).items() if int(kk.split(":")[0]) != k}
    if v != 0.0:
        pitch[f"{k}:{speak.mora_key(moras[k])}"] = v
    s["pitch"] = pitch
    _put(ctx, talk, s)
    return v


def _setting(key: str, value) -> object:
    """A generation setting checked (and clamped) as it is stored."""
    if key not in speak.SETTINGS:
        raise KeyError(f"no setting {key!r}")
    if key == "f0":
        if value not in ("learned", "rule"):
            raise ValueError(f"F0 is 'learned' or 'rule', not {value!r}")
    elif key == "devoice":
        if value not in ("keep", "drop"):
            raise ValueError(f"devoice is 'keep' or 'drop', not {value!r}")
    elif key == "rules":
        if value not in speak.RULES:
            raise ValueError(f"no rules {value!r}")
    elif key == "palatal_i":
        value = bool(value)
    elif key == "mean" and value is None:
        pass
    else:
        lo, hi = speak.SETTING_RANGES[key]
        value = round(_clamp(value, lo, hi), 4)
    return value


@operator("talk.set_setting", "Set generation setting")
def set_setting(ctx: Context, talk: str, sentence: str, key: str, value) -> object:
    """One generation setting (see `speak.SETTINGS`). A new speech rate scales the
    length edits with it."""
    s = _sentence(ctx, talk, sentence)
    st = dict(speak.settings_of(s))
    value = _setting(key, value)
    if key == "rate" and s.get("lengths"):
        f = float(st["rate"]) / float(value)
        s["lengths"] = {k: round(v * f, 6) for k, v in s["lengths"].items()}
    st[key] = value
    s["settings"] = st
    _put(ctx, talk, s)
    return value


@operator("talk.set_input", "Set sentence input")
def set_input(ctx: Context, talk: str, sentence: str, lengths: dict | None = None,
              pitch: dict | None = None, settings: dict | None = None) -> None:
    """Several kinds of input at once (an estimate applied): `lengths` and `pitch`
    replace the sentence's length and pitch edits (keys as they store them:
    "segment:name" and "mora:kana"), `settings` sets some generation settings
    (a speech rate here does not scale the lengths)."""
    s = _sentence(ctx, talk, sentence)
    if lengths is not None:
        out = {}
        for k, v in lengths.items():
            i, sep, name = str(k).partition(":")  # a pause has no name: "0:"
            if not i.isdigit() or not sep or not math.isfinite(float(v)):
                raise ValueError(f"not a length {k!r}: {v!r}")
            out[f"{int(i)}:{name}"] = round(max(float(v), speak.MIN_SEGMENT), 6)
        s["lengths"] = out
    if pitch is not None:
        out = {}
        for k, v in pitch.items():
            i, _, key = str(k).partition(":")
            if not i.isdigit() or not key or not math.isfinite(float(v)):
                raise ValueError(f"not a pitch {k!r}: {v!r}")
            v = round(_clamp(v, -24.0, 24.0), 3)
            if v != 0.0:
                out[f"{int(i)}:{key}"] = v
        s["pitch"] = out
    if settings:
        st = dict(speak.settings_of(s))
        for k, v in settings.items():
            st[k] = _setting(k, v)
        s["settings"] = st
    _put(ctx, talk, s)


@operator("talk.set_speaker", "Set sentence speaker")
def set_speaker(ctx: Context, talk: str, sentence: str, speaker: str | None) -> None:
    s = _sentence(ctx, talk, sentence)
    if speaker is not None and speaker not in ctx.project.speakers:
        raise KeyError(f"no speaker {speaker!r}")
    s["speaker"] = speaker
    _put(ctx, talk, s)


RESETS = {"accent": None, "lengths": {}, "pitch": {}, "overrides": []}


@operator("talk.reset", "Reset sentence edits")
def reset(ctx: Context, talk: str, sentence: str, what: str = "all") -> None:
    """Drop one kind of edit ("accent", "lengths", "pitch", "overrides", "settings") or "all"."""
    s = _sentence(ctx, talk, sentence)
    kinds = list(RESETS) + ["settings"] if what == "all" else [what]
    for k in kinds:
        if k == "settings":
            s["settings"] = dict(speak.SETTINGS)
        elif k in RESETS:
            s[k] = RESETS[k]
        else:
            raise KeyError(f"no kind of edit {k!r}")
    _put(ctx, talk, s)


@operator("talk.drop_override", "Drop articulation override")
def drop_override(ctx: Context, talk: str, sentence: str, index: int) -> None:
    s = _sentence(ctx, talk, sentence)
    ovs = list(s.get("overrides") or [])
    if not 0 <= int(index) < len(ovs):
        raise IndexError(f"no override {index}")
    del ovs[int(index)]
    s["overrides"] = ovs
    _put(ctx, talk, s)
