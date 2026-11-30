"""Estimating values from sound: the common stages, the registry of estimators.

    source -> features (cached) -> estimator -> proposal -> check -> apply

- **source** (`sources.py`): an audio file, a JVS utterance or a model voice. Read only.
- **features** (`features.py`): F0, level, cepstra, inverse-filtered flow, and the
  source cut into a target sentence's segments. Cached; never in the history.
- **estimator**: registered in `ESTIMATORS` (like the screen's `EDITORS`). It
  declares the features it reads, the addresses it writes with their value kind
  (static / series / labels) and its run mode (immediate / background).
- **proposal**: rows of address, current value, estimate, uncertainty (a series is
  one row). Nothing changes until it is applied. Kept in `PROPOSALS`, not in
  the history.
- **check** (`check`): the target spoken with the proposal (a copy, nothing
  changes) and compared with the source: F0 RMSE [st] and a log-mel distance [dB]
  along a DTW path; before and after. Against the truth too when the source is a
  model voice.
- **apply** (`apply`): the ticked rows as one operation (one undo step) through
  `Project.call`. A document that receives values from the user's own recording
  becomes recording-derived (`Project.mark_derived`): its file is not
  overwritten; it is saved under a new name.

Targets: `{"talk": id, "sentence": id}` (the Speak clip's input layer).
"""

from __future__ import annotations

import copy
import threading
import traceback
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .. import speak
from . import features as F
from .sources import SOURCES, Source

VALUE_KINDS = ("static", "series", "labels")
MODES = ("immediate", "background")


@dataclass
class Run:
    """What an estimator's `run` sees."""
    project: Any
    source: Source
    features: dict
    target: dict | None = None
    sentence: dict | None = None   # the target sentence (a copy)
    speaker: Any = None
    options: dict = field(default_factory=dict)


@dataclass
class Estimator:
    id: str
    label: str
    reads: tuple                      # features (features.NAMES)
    writes: list                      # [{"address": pattern, "kind": static|series|labels}]
    mode: str                         # immediate | background
    run: Callable[[Run], dict] | None = None   # -> {"rows": [...], "view": {...}}
    preview: Callable[[dict, list], dict] | None = None  # (sentence, rows) -> sentence with them
    apply: Callable[[dict, list], list] | None = None    # (proposal, rows) -> [(op, args)]
    truth: Callable[[dict, Source, Any], dict] | None = None  # (proposal, source, check) -> errors
    needs_target: bool = True
    optional: tuple = ()              # features read when a target is given
    enabled: bool = True
    why: str = ""                     # why it is disabled
    note: str = ""

    def to_json(self) -> dict:
        return {"id": self.id, "label": self.label, "reads": list(self.reads), "optional": list(self.optional),
                "writes": self.writes, "mode": self.mode, "needs_target": self.needs_target,
                "enabled": self.enabled, "why": self.why, "note": self.note}


ESTIMATORS: dict[str, Estimator] = {}


def register(e: Estimator) -> Estimator:
    for w in e.writes:
        if w["kind"] not in VALUE_KINDS:
            raise ValueError(f"{e.id}: value kind {w['kind']!r}")
    if e.mode not in MODES:
        raise ValueError(f"{e.id}: mode {e.mode!r}")
    ESTIMATORS[e.id] = e
    return e


def listing() -> list[dict]:
    return [e.to_json() for e in ESTIMATORS.values()]


# ---------------------------------------------------------------------------
# proposals


class Proposals:
    def __init__(self, size: int = 32):
        self.size = size
        self.items: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()

    def put(self, p: dict) -> None:
        with self.lock:
            self.items[p["id"]] = p
            while len(self.items) > self.size:
                self.items.popitem(last=False)

    def __getitem__(self, pid: str) -> dict:
        with self.lock:
            if pid not in self.items:
                raise KeyError(f"no proposal {pid!r} (estimate again)")
            return self.items[pid]


PROPOSALS = Proposals()


def _target(project, target: dict | None):
    if not target:
        return None, None
    s = copy.deepcopy(project.sentence(target["talk"], target["sentence"]))
    return s, project.sentence_speaker(s)


def run(project, estimator: str, source: dict, target: dict | None = None, options: dict | None = None) -> dict:
    """Run an estimator: a proposal (also kept in PROPOSALS under its id)."""
    e = ESTIMATORS[estimator]
    if not e.enabled:
        raise RuntimeError(f"{e.id} is not available: {e.why}")
    if e.needs_target and not target:
        raise ValueError(f"{e.id} needs a target sentence")
    src = SOURCES.get(project, source)
    sentence, speaker = _target(project, target)
    reads = list(e.reads) + ([n for n in e.optional if n not in e.reads] if sentence is not None else [])
    feats = F.measure(src, reads, sentence, speaker)
    out = e.run(Run(project, src, feats, target, sentence, speaker, dict(options or {})))
    p = {"id": uuid.uuid4().hex[:12], "estimator": e.id, "label": e.label, "source": src.info(),
         "source_spec": dict(source), "target": dict(target) if target else None,
         "recording": src.recording, "rows": out["rows"], "view": out.get("view", {})}
    PROPOSALS.put(p)
    return p


def _rows(p: dict, ids: list | None) -> list[dict]:
    rows = [r for r in p["rows"] if r.get("applicable", True) and r.get("address")]
    if ids is not None:
        rows = [r for r in rows if r["id"] in set(ids)]
    return rows


# ---------------------------------------------------------------------------
# check


def compare_sounds(x: np.ndarray, sr: int, src: Source, truth_f0: np.ndarray | None = None) -> dict:
    """A sound against the source along a DTW path: F0 RMSE [st] over frames voiced in
    both, and the log-mel distance [dB, RMS over bands, each sound's mean removed]."""
    mx, ms = F.logmel(x, sr), F.mel(src)
    path, _ = F.dtw(F.cepstra(mx), F.cepstra(ms))
    from ..compare import f0_track
    fx, fs = f0_track(x, sr, F.STEP), F.f0(src)
    t = np.arange(len(fx)) * F.STEP
    ts = np.interp(t / F.ALIGN_STEP, np.arange(len(path)), path) * F.ALIGN_STEP
    j = np.clip(np.round(ts / F.STEP).astype(int), 0, len(fs) - 1)
    ok = (fx > 0) & (fs[j] > 0)
    st = 12 * np.log2(fx[ok] / fs[j][ok]) if ok.any() else np.array([])
    a = mx - mx.mean(0)
    b = ms - ms.mean(0)
    k = np.clip(np.round(path).astype(int), 0, len(b) - 1)
    d = np.sqrt(np.mean((a - b[k]) ** 2, axis=1))
    out = {"f0_rmse_st": float(np.sqrt(np.mean(st ** 2))) if st.size else None,
           "f0_bias_st": float(np.mean(st)) if st.size else None,
           "voiced_frames": int(ok.sum()), "mel_distance_db": float(np.mean(d))}
    if truth_f0 is not None:
        jt = np.clip(np.round(ts / F.STEP).astype(int), 0, len(truth_f0) - 1)
        okt = (fx > 0) & (truth_f0[jt] > 0)
        e = 12 * np.log2(fx[okt] / truth_f0[jt][okt]) if okt.any() else np.array([])
        out["f0_rmse_truth_st"] = float(np.sqrt(np.mean(e ** 2))) if e.size else None
    return out


def check(project, proposal: str, rows: list | None = None) -> dict:
    """The target spoken with the chosen rows (all applicable rows without `rows`) and
    as it is now, each compared with the source; the error against the truth for a
    model voice. Nothing changes. `sound`: (samples, rate) of the version with the rows."""
    p = PROPOSALS[proposal]
    e = ESTIMATORS[p["estimator"]]
    src = SOURCES.get(project, p["source_spec"])
    out: dict = {"proposal": p["id"], "rows": [r["id"] for r in _rows(p, rows)]}
    sentence, speaker = _target(project, p["target"])
    truth_f0 = src.truth["f0"] if src.truth else None
    if sentence is not None and e.preview is not None:
        new = e.preview(sentence, _rows(p, rows))
        x0, sr0, _ = F.synthesize(sentence, speaker)
        x1, sr1, inter = F.synthesize(new, speaker)
        out["before"] = compare_sounds(x0, sr0, src, truth_f0)
        out["after"] = compare_sounds(x1, sr1, src, truth_f0)
        out["sound"] = (x1, sr1)
        out["_inter"] = inter
    if src.truth and e.truth is not None:
        out["truth"] = e.truth(p, src, out)
    out.pop("_inter", None)
    return out


# ---------------------------------------------------------------------------
# apply


def apply(project, proposal: str, rows: list | None = None) -> dict:
    """Write the chosen rows (all applicable rows without `rows`): one undo step."""
    p = PROPOSALS[proposal]
    e = ESTIMATORS[p["estimator"]]
    chosen = _rows(p, rows)
    if not chosen:
        raise ValueError("no row to apply")
    calls = e.apply(p, chosen)
    docs = sorted({r["doc"] for r in chosen if r.get("doc")})
    with project.group(f"Apply estimate: {e.label}"):
        for op, args in calls:
            project.call(op, args)
    if p["recording"]:
        for d in docs:
            project.mark_derived(d, f"{p['source']['name']} ({e.id})")
    return {"applied": [r["id"] for r in chosen], "docs": docs, "recording_derived": bool(p["recording"])}


# ---------------------------------------------------------------------------
# jobs: background runs


class Jobs:
    """Background runs and checks. `notify(event)` is set by the server (thread safe)."""

    def __init__(self):
        self.items: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()
        self.notify: Callable[[dict], None] = lambda ev: None

    def start(self, kind: str, fn: Callable[[], Any], post: Callable[[Any], Any] = lambda r: r) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.lock:
            self.items[jid] = {"id": jid, "kind": kind, "status": "running"}
            while len(self.items) > 64:
                self.items.popitem(last=False)

        def work():
            try:
                r = post(fn())
                upd = {"status": "done", "result": r}
            except Exception as ex:  # noqa: BLE001  (reported to the client)
                traceback.print_exc()
                upd = {"status": "error", "error": f"{type(ex).__name__}: {ex}"}
            with self.lock:
                self.items[jid].update(upd)
            self.notify({"type": "estimate_job", "job": jid, "kind": kind, "status": upd["status"]})

        threading.Thread(target=work, daemon=True).start()
        return jid

    def get(self, jid: str) -> dict:
        with self.lock:
            if jid not in self.items:
                raise KeyError(f"no job {jid!r}")
            return dict(self.items[jid])


JOBS = Jobs()


from . import estimators  # noqa: E402,F401  (registers the estimators)
