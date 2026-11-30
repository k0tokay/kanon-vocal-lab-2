"""Sources: the sound an estimate starts from. Each is read only and never
copied (the samples are held in memory, in a cache).

A source is given as a dict (the screen sends it as it is):

    {"kind": "audio", "path": "~/rec/a.wav", "recording"?: true}
        a WAV, or any file ffmpeg reads (m4a, mp3, ...). By default it is one of
        the user's own recordings: what is estimated from it is recording-derived.
    {"kind": "jvs", "speaker": "jvs001", "set": "parallel100", "file": "VOICEACTRESS100_001"}
        a JVS utterance, from the arrays of `JVS_NPZ` (as build-mac/py.sh sets it).
        Phoneme labels are read when the corpus itself is at `JVS_ROOT`
        (`<speaker>/<set>/lab/mon/<file>.lab`).
    {"kind": "model", "speaker": id, "sentence": {...sentence input...}}
    {"kind": "model", "speaker"?: id, "talk": id, "sentence": id}
        a model voice: the sentence spoken by an open speaker (by the sentence's own
        speaker when none is given). Its truth is kept: the segments, the F0 and
        the glottal flow.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .. import speak
from ..compare_file import read_wav

KINDS = ("audio", "jvs", "model")


@dataclass
class Source:
    kind: str
    key: str                 # what the features are cached by
    name: str
    x: np.ndarray            # mono samples (VTL's or the file's scale)
    sr: int
    recording: bool = False  # the user's own recording: what comes from it is recording-derived
    labels: list | None = None   # [(phoneme, t0, t1)] from the corpus
    truth: dict | None = None    # a model voice: {"sentence", "segments", "f0", "flow", "flow_rate"}
    spec: dict = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return len(self.x) / self.sr

    def info(self) -> dict:
        return {"kind": self.kind, "key": self.key, "name": self.name, "duration": self.duration,
                "sampling_rate": self.sr, "recording": self.recording,
                "labels": [list(l) for l in self.labels] if self.labels else None,
                "truth": self.truth is not None}


# ---------------------------------------------------------------------------
# audio files


FFMPEG_RATE = 44100  # what ffmpeg is asked to decode to


def _ffmpeg_read(path: Path) -> tuple[np.ndarray, int]:
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise RuntimeError(f"{path.suffix} needs ffmpeg, which is not installed")
    r = subprocess.run([exe, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                        "-ar", str(FFMPEG_RATE), "-"], capture_output=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read {path}: {r.stderr.decode(errors='replace').strip()}")
    return np.frombuffer(r.stdout, "<f4").astype(np.float64), FFMPEG_RATE


def _file_digest(p: Path) -> str:
    st = p.stat()
    h = hashlib.sha256(f"{p.resolve()}\0{st.st_size}\0{st.st_mtime_ns}".encode())
    return h.hexdigest()


def _audio(spec: dict) -> Source:
    p = Path(str(spec["path"])).expanduser()
    if not p.exists():
        raise FileNotFoundError(p)
    x, sr = read_wav(p) if p.suffix.lower() == ".wav" else _ffmpeg_read(p)
    return Source("audio", "audio:" + _file_digest(p), p.name, x, sr,
                  recording=bool(spec.get("recording", True)), spec=dict(spec))


# ---------------------------------------------------------------------------
# JVS


def jvs_npz() -> Path:
    """`JVS_NPZ`, else where build-mac/py.sh points it (in the main checkout)."""
    p = os.environ.get("JVS_NPZ")
    if p:
        return Path(p)
    return (speak._main_checkout() / ".claude/worktrees/voice-articulation-parameter-estimation-89f316"
            / "experiments/anatomy-inversion/data/jvs-v1")


_jvs: dict = {}


def jvs_index(speaker: str) -> tuple[Any, list[str], np.ndarray, int]:
    """(npz, utterance names "set/file", offsets, rate) of a JVS speaker."""
    d = jvs_npz()
    if speaker not in _jvs:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        k = meta["speaker_names"].index(speaker)
        z = np.load(d / f"spk{k:03d}.npz")
        offs = np.concatenate([[0], np.cumsum(z["audio_len"])])
        _jvs[speaker] = (z, [str(t) for t in z["text"]], offs, int(meta.get("audio_rate", 16000)))
    return _jvs[speaker]


def jvs_utterances(speaker: str) -> list[str]:
    return jvs_index(speaker)[1]


def _jvs_labels(speaker: str, subset: str, file: str) -> list | None:
    root = os.environ.get("JVS_ROOT")
    if not root:
        return None
    p = Path(root) / speaker / subset / "lab" / "mon" / f"{file}.lab"
    if not p.exists():
        return None
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        a = line.split()
        if len(a) >= 3:
            out.append((a[2], int(a[0]) * 1e-7, int(a[1]) * 1e-7))  # HTK: 100 ns
    return out


def _jvs(spec: dict) -> Source:
    spk, subset, file = str(spec["speaker"]), str(spec.get("set", "parallel100")), str(spec["file"])
    z, names, offs, sr = jvs_index(spk)
    name = f"{subset}/{file}"
    if name not in names:
        raise KeyError(f"{spk}: no utterance {name}")
    k = names.index(name)
    x = z["audio"][offs[k]:offs[k + 1]].astype(np.float64)
    return Source("jvs", f"jvs:{spk}:{name}", f"{spk} {file}", x, sr, recording=False,
                  labels=_jvs_labels(spk, subset, file), spec=dict(spec))


# ---------------------------------------------------------------------------
# model voices

TRUTH_STEP = 0.005


def _model(project, spec: dict) -> Source:
    from ..vtl import backend
    if isinstance(spec.get("sentence"), dict):
        sentence = copy.deepcopy(spec["sentence"])
        sentence = speak.new_sentence(str(sentence.get("id", "m1")), sentence.get("text", "")) | sentence
    else:
        sentence = copy.deepcopy(project.sentence(spec["talk"], spec["sentence"]))
    sp = project.speakers[spec["speaker"]] if spec.get("speaker") else project.sentence_speaker(sentence)
    text, g, _, _ = speak.GENERATOR.final(sentence, sp)
    x, sr, flow = backend().score_audio_flow(sp, text, g.inter.duration)
    inter = g.inter
    t = np.arange(int(len(x) / sr / TRUTH_STEP)) * TRUTH_STEP
    f0 = np.asarray(inter.f0(t), np.float64)
    segs = [(s.name, s.t0, s.t0 + s.duration) for s in inter.segments]
    truth = {"sentence": sentence, "segments": segs, "f0": f0, "f0_step": TRUTH_STEP,
             "points": [list(p) for p in inter.points], "flow": flow, "flow_rate": sr}
    key = "model:" + hashlib.sha256((sp.text() + "\0" + text).encode()).hexdigest()
    return Source("model", key, f"{sentence.get('text', '')[:16]} (model)", x, sr, recording=False,
                  truth=truth, spec={k: v for k, v in spec.items()})


# ---------------------------------------------------------------------------


class Sources:
    """Sources by their spec, kept for the last ones asked (read once)."""

    def __init__(self, size: int = 16):
        self.size = size
        self.items: OrderedDict[str, Source] = OrderedDict()
        self.lock = threading.Lock()

    @staticmethod
    def spec_key(project, spec: dict) -> str:
        kind = spec.get("kind")
        if kind == "audio":
            p = Path(str(spec["path"])).expanduser()
            return f"audio:{_file_digest(p) if p.exists() else p}:{bool(spec.get('recording', True))}"
        if kind == "model":
            s = spec.get("sentence")
            if not isinstance(s, dict):
                s = project.sentence(spec["talk"], s)
            sp = project.speakers[spec["speaker"]] if spec.get("speaker") else project.sentence_speaker(s)
            from ..vtl import Backend
            d = {k: s.get(k) for k in ("text", "settings", "accent", "lengths", "pitch", "overrides")}
            return "model:" + hashlib.sha256(json.dumps([d, Backend._key_of(sp)], sort_keys=True,
                                                        ensure_ascii=False, default=str).encode()).hexdigest()
        return json.dumps(spec, sort_keys=True, ensure_ascii=False)

    def get(self, project, spec: dict) -> Source:
        kind = spec.get("kind")
        if kind not in KINDS:
            raise ValueError(f"a source is one of {KINDS}, not {kind!r}")
        k = self.spec_key(project, spec)
        with self.lock:
            if k in self.items:
                self.items.move_to_end(k)
                return self.items[k]
        src = _audio(spec) if kind == "audio" else _jvs(spec) if kind == "jvs" else _model(project, spec)
        with self.lock:
            self.items[k] = src
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return src


SOURCES = Sources()
