"""Comparing: the same sentences, spoken under several conditions, side by side.

A *compare* (`.compare.json`) holds:

- `sentences`: the reference set, the same sentences every time (by default 5 read
  and 5 conversational ones), so versions of a speaker are heard on the same set;
- `conditions`: what is compared, each either a speaker file and generation settings
  (rule set, F0 model, rate, mean and range of the pitch), or an audio file per sentence
  (`kind: "audio"`: recordings, corpora, experiment outputs; played and measured,
  never synthesized; see `compare_file`, which experiment scripts write them with);
- `rounds`: blind tests. A round plays the conditions of one sentence under hidden
  labels in a shuffled order; each gets a score from 1 (far) to 5 (as intended)
  and a comment; then the labels are revealed. Only revealed rounds count.

A condition names its speaker by file. When that file is open in the project, the
open speaker is used, edits included (so an edit can be heard against the saved
version, opened from another path); otherwise the file is read as it is on disk.

Saving a compare also writes, to the `.meta.json` of each speaker it compares, what
that version scored on this set (see `Project.save_speaker`).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import random
import re
from pathlib import Path
from typing import Any

import numpy as np

from . import speak
from .compare_file import read_wav, wav_bytes, write_compare  # noqa: F401  (write_compare: for scripts)
from .speaker import Speaker

COMPARE_VERSION = 2  # 2: conditions have a rule set (a version 1 file meant ja-1.1.4)

# The reference set: written for this app (not from a corpus). "read": the written
# style of narration and news; "talk": everyday speech with its sentence-final forms.
REFERENCE_SET = [
    ("read", "コーヒーを飲みながら、本を読むのが好きです。"),
    ("read", "駅の前の広場には、大きな時計が立っています。"),
    ("read", "明日の天気は、朝から雨になる見込みです。"),
    ("read", "古い図書館の窓から、静かな庭が見えました。"),
    ("read", "研究の結果は、来月の学会で発表されます。"),
    ("talk", "ねえ、それ本当に知らなかったの？"),
    ("talk", "ちょっと待って、すぐ行くから。"),
    ("talk", "えっと、たぶん大丈夫だと思うよ。"),
    ("talk", "うわあ、これすごくおいしいね！"),
    ("talk", "じゃあ、また明日ね。"),
]
GROUPS = ("read", "talk")

# The settings a condition has (a subset of the sentence's, see speak.SETTINGS).
COND_SETTINGS = ("rules", "f0", "rate", "mean", "range")
SCORES = (1, 2, 3, 4, 5)
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def new_condition(cid: str, speaker_path: str | Path) -> dict:
    return {"id": cid, "speaker": str(speaker_path),
            "settings": {k: speak.SETTINGS[k] for k in COND_SETTINGS}}


def is_audio(cond: dict) -> bool:
    return cond.get("kind") == "audio"


def audio_files(folder: str | Path, sentence_ids: list[str]) -> dict[str, str]:
    """The `<sentence id>.wav` files of a folder, by sentence id (absolute paths)."""
    d = Path(folder).expanduser().resolve()
    if not d.is_dir():
        raise KeyError(f"no folder {str(d)!r}")
    return {sid: str(d / f"{sid}.wav") for sid in sentence_ids if (d / f"{sid}.wav").is_file()}


def default_sentences() -> list[dict]:
    out, n = [], {}
    for g, text in REFERENCE_SET:
        n[g] = n.get(g, 0) + 1
        out.append({"id": f"{g[0]}{n[g]}", "group": g, "text": text})
    return out


class Compare:
    """Addresses: ("sentences",), ("conditions",), ("rounds",): each a whole list
    (an operation sets the list; the lists are short)."""

    FIELDS = ("sentences", "conditions", "rounds")

    def __init__(self, data: dict | None = None, path: Path | None = None):
        self.path = Path(path) if path else None
        data = data or {}
        self.sentences: list[dict] = copy.deepcopy(data.get("sentences") or default_sentences())
        self.conditions: list[dict] = copy.deepcopy(data.get("conditions") or [])
        self.rounds: list[dict] = copy.deepcopy(data.get("rounds") or [])
        base = self.path.resolve().parent if self.path else Path.cwd()

        def absolute(f: str) -> str:
            p = Path(f).expanduser()
            return str(p if p.is_absolute() else (base / p).resolve())
        for c in self.conditions:  # paths in the file are relative to it
            if is_audio(c):
                c["name"] = str(c.get("name") or c["id"])
                c["files"] = {str(k): absolute(f) for k, f in (c.get("files") or {}).items()}
                continue
            c["speaker"] = absolute(c["speaker"])
            got = c.get("settings") or {}  # settings no longer made (the glottis control) are dropped
            c["settings"] = {k: got.get(k, speak.SETTINGS[k]) for k in COND_SETTINGS}
            if "rules" not in got and int(data.get("version", COMPARE_VERSION)) < 2:  # saved before ja-1.2.0
                c["settings"]["rules"] = "ja-1.1.4"
            elif c["settings"]["rules"] not in speak.RULES:
                raise ValueError(f"condition {c['id']}: no rules {c['settings']['rules']!r}")

    @classmethod
    def load(cls, path: str | Path) -> "Compare":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("kind") != "compare":
            raise ValueError("not a compare file")
        return cls(data, Path(path))

    def text(self, path: Path | None = None) -> str:
        from .names import APP_ID
        f = path or self.path
        base = Path(f).resolve().parent if f else Path.cwd()
        def rel(f: str) -> str:
            try:
                return os.path.relpath(f, base)
            except ValueError:  # another drive
                return f
        conds = []
        for c in self.conditions:
            c = copy.deepcopy(c)
            if is_audio(c):
                c["files"] = {k: rel(f) for k, f in c["files"].items()}
            else:
                c["speaker"] = rel(c["speaker"])
            conds.append(c)
        return json.dumps({"kind": "compare", "version": COMPARE_VERSION, "app": APP_ID,
                           "sentences": self.sentences, "conditions": conds, "rounds": self.rounds},
                          ensure_ascii=False, indent=1) + "\n"

    def save(self, path: str | Path | None = None) -> Path:
        p = Path(path) if path else self.path
        if p is None:
            raise ValueError("no path to save to")
        p.write_text(self.text(p), encoding="utf-8")
        self.path = p
        return p

    def canonical(self, address) -> tuple:
        return tuple(address)

    def get(self, address) -> Any:
        (kind,) = address
        if kind not in self.FIELDS:
            raise KeyError(f"no such address: {address!r}")
        return copy.deepcopy(getattr(self, kind))

    def set(self, address, value) -> Any:
        (kind,) = address
        if kind not in self.FIELDS:
            raise KeyError(f"no such address: {address!r}")
        v = json.loads(json.dumps(list(value), ensure_ascii=False))  # plain JSON values only
        setattr(self, kind, v)
        return copy.deepcopy(v)

    def condition(self, cid: str) -> dict:
        for c in self.conditions:
            if c["id"] == cid:
                return c
        raise KeyError(f"no condition {cid!r}")

    def sentence(self, sid: str) -> dict:
        for s in self.sentences:
            if s["id"] == sid:
                return s
        raise KeyError(f"no sentence {sid!r}")

    def free_condition_id(self) -> str:
        taken = {c["id"] for c in self.conditions}
        for L in LETTERS:
            if L not in taken:
                return L
        n = 1
        while f"Z{n}" in taken:
            n += 1
        return f"Z{n}"

    def free_sentence_id(self, group: str) -> str:
        n = max([int(m.group(1)) for s in self.sentences
                 if (m := re.fullmatch(re.escape(group[0]) + r"(\d+)", s["id"]))] + [0])
        return f"{group[0]}{n + 1}"

    def to_json(self) -> dict:
        return {"path": str(self.path) if self.path else None, "sentences": copy.deepcopy(self.sentences),
                "conditions": copy.deepcopy(self.conditions), "rounds": copy.deepcopy(self.rounds)}

    # -- results ------------------------------------------------------------------

    def results(self) -> dict[str, dict]:
        """Per condition, the scores of the revealed rounds: {cid: {"n", "mean", "by_sentence"}}."""
        out: dict[str, dict] = {c["id"]: {"n": 0, "mean": None, "by_sentence": {}} for c in self.conditions}
        for r in self.rounds:
            if not r.get("revealed"):
                continue
            for cid, v in (r.get("scores") or {}).items():
                if cid in out and v in SCORES:
                    out[cid]["by_sentence"].setdefault(r["sentence"], []).append(v)
        for cid, o in out.items():
            vals = [v for vs in o["by_sentence"].values() for v in vs]
            o["n"] = len(vals)
            o["mean"] = round(sum(vals) / len(vals), 3) if vals else None
        return out


def shuffled(ids: list[str], rng: random.Random | None = None) -> list[str]:
    """A shuffled order, never the order given when there is another (a blind round
    in the listed order would give the labels away)."""
    ids = list(ids)
    if len(ids) < 2:
        return ids
    rng = rng or random.Random()
    while True:
        out = ids[:]
        rng.shuffle(out)
        if out != ids:
            return out


# ---------------------------------------------------------------------------
# Speakers by file


class SpeakerFiles:
    """Speakers read from files that are not open, kept while the file is unchanged."""

    def __init__(self):
        self.items: dict[str, tuple[float, Speaker]] = {}

    def get(self, path: str | Path) -> Speaker:
        p = str(Path(path).resolve())
        m = os.path.getmtime(p)
        hit = self.items.get(p)
        if hit and hit[0] == m:
            return hit[1]
        sp = Speaker.load(p)
        self.items[p] = (m, sp)
        return sp


SPEAKER_FILES = SpeakerFiles()


def speaker_of(project, cond: dict) -> tuple[Speaker, str | None]:
    """The speaker a condition is spoken with, and the id of the open speaker it is
    (None when it is read from its file)."""
    target = Path(cond["speaker"]).resolve()
    for sid, sp in project.speakers.items():
        if sp.path and Path(sp.path).resolve() == target:
            return sp, sid
    return SPEAKER_FILES.get(target), None


def sentence_input(cmp: Compare, cond: dict, sentence: dict) -> dict:
    """What `speak` makes the sound from: the reference sentence with the condition's settings."""
    s = speak.new_sentence(f"{cond['id']}-{sentence['id']}", sentence["text"])
    s["settings"] = speak.settings_of(s) | cond["settings"]
    return s


# ---------------------------------------------------------------------------
# Measurements


def measure(inter: speak.Intermediate) -> dict:
    """F0 (mean in Hz and range in semitones, over the voiced part) and the speech
    rate (moras per second, pauses left out), from the intermediate layer."""
    dur = inter.duration
    t = np.arange(0.0, dur, 0.005)
    moras = [sp for u, sp in zip(inter.units, inter.spans) if isinstance(u, speak.Mora)]
    voiced = np.zeros(len(t), bool)
    for a, b in moras:
        voiced |= (t >= a) & (t < b)
    for s in inter.segments:
        if s.tag in ("devoiced", "devoiced-onset"):
            voiced &= ~((t >= s.t0) & (t < s.t0 + s.duration))
    f = np.asarray(inter.f0(t), float)
    v = f[voiced & (f > 0)]
    pauses = sum(sp[1] - sp[0] for u, sp in zip(inter.units, inter.spans) if isinstance(u, speak.Pause))
    speaking = max(dur - pauses, 1e-6)
    out: dict = {"moras": len(moras), "rate": round(len(moras) / speaking, 2)}
    if len(v):
        st = 12 * np.log2(v)
        out["f0_mean"] = round(float(2 ** (st.mean() / 12)), 1)
        out["f0_range"] = round(float(np.percentile(st, 95) - np.percentile(st, 5)), 2)
    return out


def formants_of(sp: Speaker) -> dict:
    """F1 of /a/ and F2 of /i/ (the tract shapes of those names), when the speaker has them."""
    from .vtl import backend
    out: dict = {}
    for shape, k, key in (("a", 0, "f1_a"), ("i", 1, "f2_i")):
        if shape not in sp.tract_shapes:
            continue
        try:
            fs = backend().formants(sp, shape)
        except (KeyError, ValueError):
            continue
        if len(fs) > k and math.isfinite(fs[k]):
            out[key] = round(float(fs[k]))
    return out


# ---------------------------------------------------------------------------
# Audio-file conditions: measured from the sound (display only)


class AudioFiles:
    """Sounds and measurements of audio files, kept while the file is unchanged."""

    def __init__(self, size: int = 64):
        self.size = size
        self.items: dict[tuple[str, float], dict] = {}

    def get(self, path: str | Path) -> dict:
        p = str(Path(path).resolve())
        k = (p, os.path.getmtime(p))
        if k not in self.items:
            x, sr = read_wav(p)
            self.items[k] = {"x": x, "sr": sr, "key": hashlib.sha256(f"{k}".encode()).hexdigest()}
            while len(self.items) > self.size:
                self.items.pop(next(iter(self.items)))
        return self.items[k]


AUDIO_FILES = AudioFiles()


def audio_file(cond: dict, sentence: dict) -> str:
    f = cond["files"].get(sentence["id"])
    if not f:
        raise FileNotFoundError(f"{cond['name']}: no audio file for {sentence['id']}")
    if not Path(f).is_file():
        raise FileNotFoundError(f"no file {f}")
    return f


def f0_track(x: np.ndarray, sr: int, step: float = 0.005) -> np.ndarray:
    """F0 [Hz] every `step` s, 0 where unvoiced: WORLD's Harvest when pyworld is
    installed, else a plain normalized autocorrelation."""
    try:
        import pyworld
        f0, _ = pyworld.harvest(np.ascontiguousarray(x, np.float64), sr, f0_floor=70.0, f0_ceil=800.0,
                                frame_period=step * 1000)
        return np.asarray(f0, float)
    except ImportError:
        pass
    hop, win = int(sr * step), int(sr * 0.04)
    lo, hi = int(sr / 800), int(sr / 70)
    out = np.zeros(int(len(x) / hop) + 1)
    top = np.max(np.abs(x)) if len(x) else 0.0
    for i in range(len(out)):
        a = i * hop - win // 2
        seg = x[max(0, a):a + win]
        if len(seg) < win or np.max(np.abs(seg)) < top * 0.03:
            continue
        seg = seg - seg.mean()
        r = np.correlate(seg, seg, "full")[win - 1:]
        if r[0] <= 0:
            continue
        r = r / r[0]
        k = lo + int(np.argmax(r[lo:hi]))
        if r[k] > 0.5:
            out[i] = sr / k
    return out


def audio_view(cond: dict, sentence: dict) -> dict:
    """What the compare workspace draws of an audio file: no segments, the F0
    measured from the sound, and the measurements (F0 mean and range; the speech
    rate with the moras of the sentence's text over the time with sound)."""
    a = AUDIO_FILES.get(audio_file(cond, sentence))
    if "view" not in a:
        x, sr = a["x"], a["sr"]
        f0 = f0_track(x, sr)
        voiced = f0 > 0
        out: dict = {}
        if voiced.any():
            st = 12 * np.log2(f0[voiced])
            out["f0_mean"] = round(float(2 ** (st.mean() / 12)), 1)
            out["f0_range"] = round(float(np.percentile(st, 95) - np.percentile(st, 5)), 2)
        try:
            inter = speak.intermediate_cached(speak.new_sentence("audio", sentence["text"]))
            moras = sum(isinstance(u, speak.Mora) for u in inter.units)
        except ValueError:
            moras = 0
        speaking = sounding_time(x, sr)
        out |= {"moras": moras, "rate": round(moras / max(speaking, 1e-6), 2)}
        a["view"] = {"duration": len(x) / sr, "segments": [],
                     "f0": {"step": 0.005, "voiced": voiced.astype(int).tolist(),
                            "curve": np.round(f0, 1).tolist(), "source": "file"},
                     "measure": out}
    return a["view"] | {"speaker": None, "name": cond["name"]}


def sounding_time(x: np.ndarray, sr: int, pause: float = 0.15) -> float:
    """Seconds with sound: 10 ms blocks within 40 dB of the loudest, without the
    silence before, after, and pauses of `pause` s or more."""
    n = int(sr * 0.01)
    if len(x) < n:
        return 0.0
    e = (x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1)
    on = e > e.max() * 1e-4
    idx = np.flatnonzero(on)
    if not len(idx):
        return 0.0
    on = on[idx[0]: idx[-1] + 1]
    off, run = 0, 0
    for v in list(on) + [True]:
        if v:
            off += run if run * 0.01 >= pause else 0
            run = 0
        else:
            run += 1
    return (len(on) - off) * 0.01


def file_sha256(path: str | Path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None
