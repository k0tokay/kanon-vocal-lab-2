"""The local server: operations in, change notifications out.

    python -m app_core.server --speaker ../speakers/JD2.speaker [--score foo.ges] [--port 8765]

The data lives here only. A screen (or any client) sends operations and
receives every change as a notification over the WebSocket, so several
windows stay in sync. Listens on 127.0.0.1 only.

HTTP
    GET  /api/project                      the whole project (speakers, history, operations)
    POST /api/op        {op, args, drag?}  run an operation -> {result}
    POST /api/drag_end  {drag}             close the undo step of a drag
    POST /api/undo, /api/redo
    POST /api/save      {speaker | score | talk, path?, overwrite?}
                        -> {result: {ok: true, path}} or {result: {ok: false, reason, path}}
                           reason: protected | versioned | exists (see project.save_refusal)
    POST /api/open_score {path, discard?}  open a `.ges` in place of the open score
    POST /api/score_sound {score, speaker} -> the score synthesized: {key, duration,
                        sampling_rate, envelope, spectrogram} (one synthesis at a time;
                        an older request still waiting gives up: "superseded")
    GET  /api/score_wav?key=...            that sound as audio/wav
    POST /api/score_tract {score, speaker, time} -> the vocal tract at `time`:
                        {params, tube, contours} (from the score's tract parameters)
    POST /api/score_curves {score, speaker} -> f0 [st] and lung pressure [dPa] as the
                        synthesis follows them (200 per second)
    POST /api/open_talk {path}             open a `.talk.json` (sentences to speak)
    POST /api/open_talk_score {talk, sentence, discard?}  open a sentence's score, linked to it
    POST /api/talk_view {talk, sentence}   moras, accent phrases, segments, F0 and overrides
    POST /api/score_sound {talk, sentence} also works for a sentence (as its score is now)
    POST /api/open_compare {path}          open a `.compare.json` (conditions heard side by side)
    POST /api/compare_view {compare, condition, sentence} -> segments, F0, measurements
                        (no synthesis: from the intermediate layer, and the tract's formants)
    POST /api/compare_sound {compare, condition, sentence} -> as score_sound (an audio-file
                                           condition: its file), without the
                        spectrogram (each condition and sentence is a slot of its own)
    POST /api/estimators                   the estimators (registry), and the features there are
    POST /api/estimate_source {source}     a source's info and its sound (key for /api/score_wav)
    POST /api/estimate_features {source, names?, target?}  f0, level, flow (H1-H2), segments
    POST /api/estimate_run {estimator, source, target?, options?}
                        -> {proposal} (immediate) or {job} (background; an "estimate_job" event
                           tells when it is done, then /api/estimate_job gives the proposal)
    POST /api/estimate_check {proposal, rows?} -> {job}: before / after / truth, and the sound
    POST /api/estimate_apply {proposal, rows?} -> the chosen rows written, one undo step
    POST /api/estimate_flow {source, t0, t1} -> the flow of a stretch, its derivative's spectrum
    POST /api/estimate_job {job}           -> {status: running | done | error, result | error}
    POST /api/jvs {speaker?}               JVS speakers, or a speaker's utterances
    POST /api/sustained {speaker, shape | params, glottis_shape?, duration?}  -> audio/wav (a held vowel)
    POST /api/glottis_wave {speaker, tract_shape, glottis_shape, duration?}
                        -> a few periods of glottal area, glottal flow and output, and f0
    POST /api/compute   {speaker, shape | params, what?: [tube, formants, spectrum, contours]}

WebSocket /ws
    server -> client: {"type": "hello", "project": ...} first, then every event
    client -> server: {"id": ..., "kind": "op" | "drag_end" | "undo" | "redo" | "compute", ...}
                      answered by {"type": "reply", "id": ..., "result" | "error": ...}
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import threading
import traceback
from collections import OrderedDict
from pathlib import Path

import numpy as np
from aiohttp import WSMsgType, web

from .names import APP_NAME
from . import anatomy, speak
from .project import Project, SaveRefused
from .vtl import Backend, backend, glottis_vector, wav_bytes

COMPUTE_ALL = ("tube", "formants", "contours")
PLAY_GAIN = 8.0  # VTL's output peaks near 0.1; one fixed gain keeps shapes comparable


def compute(project: Project, req: dict) -> dict:
    """VTL's results for a parameter vector. `anatomy: "saved"` computes them with the
    speaker's anatomy as last saved (the dotted outline while the anatomy is edited)."""
    sp = project.speakers[req["speaker"]]
    if req.get("anatomy") == "saved":
        sp = anatomy.saved_speaker(project, req["speaker"])
    params = req.get("params") or req["shape"]
    what = req.get("what") or COMPUTE_ALL
    b = backend()
    out: dict = {}
    if "tube" in what:
        out["tube"] = b.tube(sp, params).to_json()
    if "formants" in what:
        out["formants"] = b.formants(sp, params)
    if "spectrum" in what:
        f, mag, _ = b.spectrum(sp, params, int(req.get("n", 2048)))
        keep = f <= float(req.get("fmax", f[-1]))
        out["spectrum"] = {"freq": f[keep].tolist(), "magnitude": mag[keep].tolist()}
    if "contours" in what:
        out["contours"] = {k: v.tolist() for k, v in b.contours(sp, params).items()}
    return out


def glottis_wave(project: Project, req: dict) -> dict:
    sp = project.speakers[req["speaker"]]
    w = backend().glottis_wave(sp, req["tract_shape"], req.get("glottis_shape") or "modal",
                               min(max(float(req.get("duration", 0.3)), 0.1), 1.0))
    return {k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in w.items()}


def handle(project: Project, msg: dict):
    """One request, shared by HTTP and WebSocket."""
    kind = msg["kind"]
    if kind == "op":
        return project.call(msg["op"], msg.get("args") or {}, drag=msg.get("drag"))
    if kind == "drag_end":
        return project.end_drag(msg["drag"])
    if kind == "undo":
        return project.undo()
    if kind == "redo":
        return project.redo()
    if kind == "open_score":
        return project.open_score(Path(msg["path"]).expanduser(), discard=bool(msg.get("discard")))
    if kind == "open_talk":
        return project.open_talk(Path(msg["path"]).expanduser())
    if kind == "open_compare":
        return project.open_compare(Path(msg["path"]).expanduser())
    if kind == "compare_view":
        return compare_view(project, msg)
    if kind == "compare_sound":
        v = dict(SCORE.audio(project, msg)[1] if SCORE.is_audio(project, msg) else SCORE.sound(project, msg)[1])
        v.pop("spectrogram", None)
        return v
    if kind == "open_talk_score":
        return project.open_talk_score(msg["talk"], msg["sentence"], discard=bool(msg.get("discard")))
    if kind == "talk_view":
        try:
            return talk_view(project, msg)
        except ValueError as e:  # a text with nothing to speak
            return {"error": str(e)}
    if kind == "save":
        try:
            doc = msg.get("talk") or msg.get("score") or msg["speaker"]
            out = project.save_speaker(doc, msg.get("path"), overwrite=bool(msg.get("overwrite")))
        except SaveRefused as e:
            return {"ok": False, "reason": e.reason, "path": str(e.path)}
        return {"ok": True, "path": str(out)}
    if kind == "export_wav":
        from .export import export_wav
        return export_wav(project, msg)
    if kind == "compute":
        return compute(project, msg)
    if kind == "glottis_wave":
        return glottis_wave(project, msg)
    if kind == "anatomy_params":
        sid = msg["speaker"]
        out = anatomy.params(project.speakers[sid])
        out["groups"] = anatomy.GROUPS
        out["saved"] = (anatomy.params(anatomy.saved_speaker(project, sid))["values"]
                        if anatomy.anatomy_edited(project, sid) else None)
        out["scale"] = anatomy.scale_of(project.speakers[sid], anatomy.saved_all(project, sid))
        out["scale_range"] = list(anatomy.SCALE_RANGE)
        return out
    if kind == "anatomy_age":
        return {"values": anatomy.age_params(msg["years"], msg.get("male", False))}
    if kind == "anatomy_file":
        sid = msg["speaker"]
        return {"rows": anatomy.file_values(project.speakers[sid], anatomy.saved_all(project, sid))}
    if kind == "anatomy_keep":
        from . import shape_keep
        p = shape_keep.plan(project, msg["speaker"], msg.get("mode", "as_is"), msg.get("target", "all"),
                            msg.get("selected"))
        return {k: v for k, v in p.items() if k != "shapes"} | {"changed": sorted(p["shapes"])}
    if kind == "score_sound":
        return SCORE.sound(project, msg)[1]
    if kind == "score_tract":
        return SCORE.tract(project, msg)
    if kind == "score_curves":
        return SCORE.curves(project, msg)
    if kind.startswith("estimate") or kind in ("estimators", "jvs"):
        return estimate_request(project, kind, msg)
    if kind == "project":
        return project.to_json()
    raise KeyError(f"unknown request kind {kind!r}")


def talk_view(project: Project, req: dict) -> dict:
    """What the speak workspace draws of a sentence: the moras and accent phrases, the
    segments, the F0 (as made, before the pitch edits, and by the rules) with its points,
    and the overrides that apply and those that are detached."""
    s_in = project.sentence(req["talk"], req["sentence"])
    i = speak.intermediate_cached(s_in)  # no VTL here: the view does not wait for a synthesis
    ovs = s_in.get("overrides") or []
    applied = [k for k, o in enumerate(ovs) if speak.mappable(o, i.segments)]
    detached = [k for k in range(len(ovs)) if k not in applied]
    moras, k = [], -1
    spans = [sp for u, sp in zip(i.units, i.spans) if isinstance(u, speak.Mora)]
    for u in i.units:
        if isinstance(u, speak.Mora):
            k += 1
            moras.append({"c": u.consonant, "v": u.vowel, "phrase": u.phrase_id, "breath": u.breath_id,
                          "t0": spans[k][0], "t1": spans[k][1]})
    pauses = [{"kind": u.kind, "t0": sp[0], "t1": sp[1]} for u, sp in zip(i.units, i.spans)
              if isinstance(u, speak.Pause)]
    phrases = speak.phrases_of(i.units)
    orig = {p0: typ for p0, typ in i.orig_phrases}
    dur = i.duration
    t = np.arange(0.0, dur, 0.005)
    voiced = np.zeros(len(t), bool)
    for m in moras:
        voiced |= (t >= m["t0"]) & (t < m["t1"])
    for s in i.segments:
        if s.tag == "devoiced" or s.tag == "devoiced-onset":
            voiced &= ~((t >= s.t0) & (t < s.t0 + s.duration))
    r = lambda a: np.round(np.asarray(a, float), 2).tolist()  # noqa: E731
    return {
        "duration": dur,
        "moras": moras,
        "pauses": pauses,
        "breaths": sorted(speak.breath_starts(i.units)),
        "phrases": [{"start": p0, "type": typ, "orig": orig.get(p0)} for p0, typ in phrases],
        "segments": [{"name": s.name, "t0": s.t0, "dur": s.duration, "tag": s.tag} for s in i.segments],
        "f0": {"source": i.source, "why": i.why, "step": 0.005, "voiced": voiced.astype(int).tolist(),
               "curve": r(i.f0(t)), "base": r(i.base_f0(t)), "rule": r(i.rule_f0(t)),
               "points": [{"mora": m, "t": tt, "hz": float(i.f0(np.array([tt]))[0]),
                           "base": float(i.base_f0(np.array([tt]))[0])} for m, tt in i.points]},
        "edited": {"accent": i.edited["accent"], "lengths": sorted(i.edited["lengths"]),
                   "pitch": sorted(i.edited["pitch"])},
        "overrides": {"count": len(s_in.get("overrides") or []), "applied": applied, "detached": detached,
                      "items": [{"seq": o["seq"], "start": o["start"], "end": o["gestures"][-1][4],
                                 "values": [x[0] for x in o["gestures"]]}
                                for o in s_in.get("overrides") or []]},
        "model": str(speak.model_path()),
    }


def compare_view(project: Project, req: dict) -> dict:
    """What the compare workspace draws of a condition and sentence besides the sound."""
    from . import compare as cm
    c = project.compares[req["compare"]]
    cond, sent = c.condition(req["condition"]), c.sentence(req["sentence"])
    if cm.is_audio(cond):
        try:
            return cm.audio_view(cond, sent)
        except (OSError, ValueError, EOFError) as e:  # no file, or not a WAV read here
            return {"error": str(e)}
    sp, open_id = cm.speaker_of(project, cond)
    s = cm.sentence_input(c, cond, sent)
    try:
        i = speak.intermediate_cached(s)
    except ValueError as e:  # nothing to speak
        return {"error": str(e)}
    t = np.arange(0.0, i.duration, 0.005)
    m = cm.measure(i)
    voiced = np.zeros(len(t), bool)
    for u, (a, b) in zip(i.units, i.spans):
        if isinstance(u, speak.Mora):
            voiced |= (t >= a) & (t < b)
    for g in i.segments:
        if g.tag in ("devoiced", "devoiced-onset"):
            voiced &= ~((t >= g.t0) & (t < g.t0 + g.duration))
    return {
        "duration": i.duration, "speaker": open_id, "name": Path(cond["speaker"]).stem,
        "segments": [{"name": g.name, "t0": g.t0, "dur": g.duration} for g in i.segments],
        "f0": {"step": 0.005, "voiced": voiced.astype(int).tolist(),
               "curve": np.round(np.asarray(i.f0(t), float), 1).tolist(), "source": i.source},
        "measure": m | cm.formants_of(sp),
    }


class SoundCache:
    """Synthesized sounds by what they depend on: the speaker's anatomy and glottis
    models, the tract parameters, the glottis shape and the duration. View data:
    never part of the history."""

    def __init__(self, size: int = 32):
        self.size = size
        self.items: OrderedDict[str, bytes] = OrderedDict()

    @staticmethod
    def key(project: Project, req: dict) -> str:
        sp = project.speakers[req["speaker"]]
        params = req.get("params") or sp.tract_shape(req["shape"])
        h = hashlib.sha256(Backend._key_of(sp).encode())
        g = req.get("glottis_shape") or "modal"
        h.update(json.dumps([list(map(float, params)), g, glottis_vector(sp, g),
                             float(req.get("duration", 1.0))]).encode())
        return h.hexdigest()

    def get(self, k: str) -> bytes | None:
        if k in self.items:
            self.items.move_to_end(k)
        return self.items.get(k)

    def put(self, k: str, v: bytes) -> None:
        self.items[k] = v
        while len(self.items) > self.size:
            self.items.popitem(last=False)


def sustained_wav(project: Project, req: dict) -> bytes:
    sp = project.speakers[req["speaker"]]
    params = req.get("params") or req["shape"]
    duration = min(max(float(req.get("duration", 1.0)), 0.1), 5.0)
    x, sr = backend().sustained(sp, params, duration, req.get("glottis_shape") or "modal")
    return wav_bytes(x * PLAY_GAIN, sr)


class Superseded(Exception):
    """A synthesis that gave up because a newer one was asked for."""


class ScoreWork:
    """Sounds and tract parameter sequences of gestural scores, cached by what they
    depend on (the whole speaker text and the score text). View data: never part
    of the history. Synthesis runs one at a time; a request still waiting when a
    newer one for the same score arrives gives up."""

    def __init__(self, size: int = 64):  # a compare's set: 4 conditions x 10 sentences and more
        self.size = size
        self.sounds: OrderedDict[str, tuple[bytes, dict]] = OrderedDict()
        self.params: OrderedDict[str, tuple[np.ndarray, np.ndarray]] = OrderedDict()  # tract, glottis
        self.synth = threading.Lock()
        self.params_lock = threading.Lock()
        self.latest: dict[str, int] = {}
        self.counter = 0
        self.guard = threading.Lock()

    @staticmethod
    def inputs(project: Project, req: dict):
        """(speaker, score text, duration, slot): an open score, a talk's sentence, or a
        compare's sentence under one condition."""
        if req.get("compare"):
            from . import compare as cm
            c = project.compares[req["compare"]]
            cond, sent = c.condition(req["condition"]), c.sentence(req["sentence"])
            sp, _ = cm.speaker_of(project, cond)
            s = cm.sentence_input(c, cond, sent)
            text, g, _, _ = speak.GENERATOR.final(s, sp)
            return sp, text, g.inter.duration, f"compare:{req['compare']}:{cond['id']}:{sent['id']}"
        if req.get("talk"):
            s = project.sentence(req["talk"], req["sentence"])
            text, g, _, _ = project.talk_score(req["talk"], req["sentence"])
            return project.sentence_speaker(s), text, g.inter.duration, f"talk:{req['talk']}"
        sc = project.scores[req["score"]]
        return project.speakers[req["speaker"]], sc.text(), sc.duration(), req["score"]

    @classmethod
    def key(cls, project: Project, req: dict) -> str:
        sp, text, _, _ = cls.inputs(project, req)
        return hashlib.sha256((sp.text() + "\0" + text).encode()).hexdigest()

    def _put(self, cache: OrderedDict, k: str, v) -> None:
        cache[k] = v
        cache.move_to_end(k)
        while len(cache) > self.size:
            cache.popitem(last=False)

    def sound(self, project: Project, req: dict) -> tuple[bytes, dict]:
        k = self.key(project, req)
        if k in self.sounds:
            self.sounds.move_to_end(k)
            return self.sounds[k]
        sp, text, duration, slot = self.inputs(project, req)
        with self.guard:
            self.counter += 1
            me = self.latest[slot] = self.counter
        with self.synth:
            if k in self.sounds:
                return self.sounds[k]
            if self.latest.get(slot) != me:
                raise Superseded("superseded")
            x, sr = backend().score_audio(sp, text, duration)
            out = (wav_bytes(x * SCORE_GAIN, sr), sound_view(x, sr) | {"key": k})
            self._put(self.sounds, k, out)
            return out

    @staticmethod
    def is_audio(project: Project, req: dict) -> bool:
        from . import compare as cm
        return cm.is_audio(project.compares[req["compare"]].condition(req["condition"]))

    def audio(self, project: Project, req: dict) -> tuple[bytes, dict]:
        """A compare's audio-file condition: the file as it is (played from here like
        a synthesized sound)."""
        from . import compare as cm
        c = project.compares[req["compare"]]
        a = cm.AUDIO_FILES.get(cm.audio_file(c.condition(req["condition"]), c.sentence(req["sentence"])))
        k = a["key"]
        if k not in self.sounds:
            self._put(self.sounds, k, (cm.wav_bytes(a["x"], a["sr"]), sound_view(a["x"], a["sr"]) | {"key": k}))
        self.sounds.move_to_end(k)
        return self.sounds[k]

    def wav(self, k: str) -> bytes | None:
        v = self.sounds.get(k)
        return v[0] if v else None

    def _params(self, project: Project, req: dict) -> tuple[np.ndarray, np.ndarray]:
        k = self.key(project, req)
        # the curves and the tract at the playhead ask at the same moment: compute once
        with self.params_lock:
            if k not in self.params:
                sp, text, _, _ = self.inputs(project, req)
                self._put(self.params, k, backend().score_tract_params(sp, text, TRACT_RATE, glottis=True))
            return self.params[k]

    def curves(self, project: Project, req: dict) -> dict:
        _, g = self._params(project, req)
        m = self.inputs(project, req)[0].selected_glottis
        idx = {p.abbr: p.index for p in m.control}
        out: dict = {"rate": TRACT_RATE, "count": len(g)}
        if "f0" in idx:
            out["f0"] = np.round(12 * np.log2(np.maximum(g[:, idx["f0"]], 1.0)), 3).tolist()
        if "pressure" in idx:
            out["pressure"] = np.round(g[:, idx["pressure"]], 1).tolist()
        return out

    def tract(self, project: Project, req: dict) -> dict:
        seq, _ = self._params(project, req)
        # between two frames: linear (the frames are 5 ms apart)
        x = min(max(float(req["time"]), 0.0), (len(seq) - 1) / TRACT_RATE) * TRACT_RATE
        i = min(int(x), len(seq) - 2) if len(seq) > 1 else 0
        a = x - i
        params = seq[i] * (1 - a) + seq[min(i + 1, len(seq) - 1)] * a
        out = compute(project, {"speaker": req["speaker"], "params": params.tolist(),
                                "what": ["tube", "contours"]})
        return out | {"params": params.tolist(), "time": x / TRACT_RATE}


def _f(a) -> list:
    return [None if not np.isfinite(v) else round(float(v), 4) for v in np.asarray(a, float)]


def estimate_request(project: Project, kind: str, msg: dict):
    from . import estimate as est
    from .estimate import features as F
    from .estimate import sources as S
    if kind == "estimators":
        return {"estimators": est.listing(), "features": list(F.NAMES), "step": F.STEP}
    if kind == "jvs":
        if msg.get("speaker"):
            return {"utterances": S.jvs_utterances(msg["speaker"])}
        meta = json.loads((S.jvs_npz() / "meta.json").read_text(encoding="utf-8"))
        return {"speakers": meta["speaker_names"], "path": str(S.jvs_npz())}
    if kind == "estimate_source":
        src = S.SOURCES.get(project, msg["source"])
        k = "estimate-source:" + src.key
        if k not in SCORE.sounds:
            g = SCORE_GAIN if src.kind == "model" else 1.0
            SCORE._put(SCORE.sounds, k, (wav_bytes(src.x * g, src.sr), sound_view(src.x, src.sr) | {"key": k}))
        return src.info() | {"sound": SCORE.sounds[k][1]}
    if kind == "estimate_features":
        src = S.SOURCES.get(project, msg["source"])
        names = msg.get("names") or ["f0", "level", "flow"]
        sentence, speaker = est._target(project, msg.get("target"))
        m = F.measure(src, names, sentence, speaker)
        out: dict = {"step": F.STEP}
        for n, v in m.items():
            if n == "flow":
                out["flow"] = {"h1h2": _f(v["h1h2"]), "f1": _f(v["f1"]),
                               "unreliable": [bool(b) for b in v["unreliable"]],
                               "wave": sound_view(v["flow"], v["rate"])["envelope"]}
            elif n == "mel":
                out["mel"] = {"frames": len(v), "step": F.ALIGN_STEP}
            elif n == "segments":
                out["segments"] = v
            else:
                out[n] = _f(v)
        return out
    if kind == "estimate_run":
        e = est.ESTIMATORS[msg["estimator"]]
        call = lambda: est.run(project, msg["estimator"], msg["source"], msg.get("target"),  # noqa: E731
                               msg.get("options"))
        if e.mode == "immediate":
            return {"proposal": call()}
        return {"job": est.JOBS.start("run", call, lambda p: {"proposal": p})}
    if kind == "estimate_check":
        def post(r: dict) -> dict:
            if "sound" in r:
                x, sr = r.pop("sound")
                k = "estimate-check:" + hashlib.sha256(x.tobytes()).hexdigest()
                SCORE._put(SCORE.sounds, k, (wav_bytes(x * SCORE_GAIN, sr), sound_view(x, sr) | {"key": k}))
                r["sound"] = SCORE.sounds[k][1]
            return r
        return {"job": est.JOBS.start("check", lambda: est.check(project, msg["proposal"], msg.get("rows")), post)}
    if kind == "estimate_flow":
        return estimate_flow(S.SOURCES.get(project, msg["source"]), float(msg["t0"]), float(msg["t1"]))
    if kind == "estimate_apply":
        return est.apply(project, msg["proposal"], msg.get("rows"))
    if kind == "estimate_job":
        return est.JOBS.get(msg["job"])
    raise KeyError(f"unknown request kind {kind!r}")


def estimate_flow(src, t0: float, t1: float, points: int = 600) -> dict:
    """The inverse-filtered flow of a source in [t0, t1] (at most `points` samples, the
    middle 3 periods when the selection is longer), the spectrum of its derivative
    in dB up to 8 F0 with H1 and H2 marked, and the median F0 and F1 of the frames."""
    from .estimate import features as F
    fl, f0 = F.flow(src), F.f0(src)
    i0, i1 = int(t0 / F.STEP), max(int(t0 / F.STEP) + 1, int(t1 / F.STEP))
    f = f0[i0:i1]
    f = f[f > 0]
    out: dict = {"t0": t0, "t1": t1, "f0": float(np.median(f)) if f.size else None}
    v = fl["f1"][i0:i1]
    v = v[np.isfinite(v)]
    out["f1"] = float(np.median(v)) if v.size else None
    out["unreliable"] = int(np.sum(fl["unreliable"][i0:i1]))
    rate, y = fl["rate"], fl["flow"]
    a, b = int(t0 * rate), int(t1 * rate)
    if out["f0"]:
        mid, half = (a + b) // 2, int(1.5 * rate / out["f0"])
        a, b = max(a, mid - half), min(b, mid + half)
    seg = y[max(0, a):max(0, b)]
    k = max(1, len(seg) // points)
    out["flow"] = _f(seg[::k])
    out["flow_step"] = k / rate
    if out["f0"] and len(y[int(t0 * rate):int(t1 * rate)]) > 8:
        d = np.diff(y[int(t0 * rate):int(t1 * rate)])
        nfft = 1 << 15
        sp = 20 * np.log10(np.abs(np.fft.rfft(d * np.hanning(len(d)), nfft)) + 1e-12)
        fr = np.fft.rfftfreq(nfft, 1 / rate)
        m = fr <= 8 * out["f0"]
        q = max(1, int(m.sum() / 400))
        out["spectrum"] = {"hz": _f(fr[m][::q]), "db": _f(sp[m][::q] - sp[m].max())}
        from .estimate import iaif
        out["h1h2"] = float(iaif.harmonic(10 ** (sp / 10), fr, out["f0"]) - iaif.harmonic(10 ** (sp / 10), fr, 2 * out["f0"]))
    return out


SAMPLE_SENTENCE = "コーヒーを飲みながら、本を読むのが好きです。"
TRACT_RATE = 200.0  # frames per second of the tract parameter sequence
SCORE_GAIN = 2.0  # speech from a score peaks near 0.3; wav_bytes scales down what would clip


def sound_view(x: np.ndarray, sr: int, fmax: float = 8000.0) -> dict:
    """What the screen draws of a sound: the envelope (min and max per 2 ms, int8)
    and a spectrogram (5 ms hop, 20 ms Hann window, 0-fmax in 96 bands, 70 dB in uint8),
    both base64."""
    b = int(sr * 0.002)
    n = len(x) // b
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    scale = 127 / peak if peak > 0 else 0.0
    e = x[: n * b].reshape(n, b) if n else np.zeros((0, b))
    env = np.stack([e.min(1), e.max(1)], 1) * scale if n else np.zeros((0, 2))
    env = np.clip(np.round(env), -127, 127).astype(np.int8)
    hop, win, nfft, bands = int(sr * 0.005), int(sr * 0.02), 4096, 96
    w = np.hanning(win)
    top = int(fmax / sr * nfft)
    top -= top % bands
    frames = []
    for i in range(0, max(0, len(x) - win), hop):
        S = np.abs(np.fft.rfft(x[i:i + win] * w, nfft))[:top].reshape(bands, -1).mean(1)
        frames.append(20 * np.log10(S + 1e-12))
    spec = np.array(frames) if frames else np.zeros((0, bands))
    hi = spec.max() if spec.size else 0.0
    spec = np.clip((spec - (hi - 70)) / 70 * 255, 0, 255).astype(np.uint8)
    enc = lambda a: base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()  # noqa: E731
    return {
        "sampling_rate": sr, "duration": len(x) / sr,
        "envelope": {"data": enc(env), "count": int(n), "step": b / sr},
        "spectrogram": {"data": enc(spec), "frames": len(spec), "bands": bands, "step": hop / sr,
                        "start": win / 2 / sr, "fmax": top * sr / nfft},
    }


SCORE = ScoreWork()


def _error(e: Exception) -> dict:
    return {"error": f"{type(e).__name__}: {e}"}


def make_app(project: Project) -> web.Application:
    app = web.Application()
    clients: set[asyncio.Queue] = set()

    def broadcast(event: dict) -> None:
        for q in clients:
            q.put_nowait(event)

    project.subscribe(broadcast)

    async def on_startup(app: web.Application) -> None:
        from .estimate import JOBS
        loop = asyncio.get_running_loop()
        JOBS.notify = lambda ev: loop.call_soon_threadsafe(broadcast, ev)

    app.on_startup.append(on_startup)

    def route(kind: str):
        async def h(request: web.Request) -> web.Response:
            body = await request.json() if request.can_read_body else {}
            try:
                result = handle(project, {**body, "kind": kind})
            except Exception as e:  # noqa: BLE001  (reported to the client)
                return web.json_response(_error(e), status=400)
            return web.json_response({"result": result})
        return h

    async def get_project(request: web.Request) -> web.Response:
        return web.json_response(project.to_json())

    sounds = SoundCache()

    async def sustained(request: web.Request) -> web.Response:
        try:
            req = await request.json()
            k = SoundCache.key(project, req)
            data = sounds.get(k)
            if data is None:
                # VTL takes about as long as the sound; keep the WebSocket answering meanwhile
                data = await asyncio.get_running_loop().run_in_executor(None, sustained_wav, project, req)
                sounds.put(k, data)
        except Exception as e:  # noqa: BLE001
            return web.json_response(_error(e), status=400)
        return web.Response(body=data, content_type="audio/wav", headers={"X-Sound-Key": k})

    async def ws_handler(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        q: asyncio.Queue = asyncio.Queue()
        q.put_nowait({"type": "hello", "app": APP_NAME, "project": project.to_json()})
        clients.add(q)

        async def sender():
            while True:
                await ws.send_json(await q.get())

        task = asyncio.create_task(sender())
        tasks: set[asyncio.Task] = set()

        async def compute_reply(msg: dict) -> None:
            try:
                r = await asyncio.get_running_loop().run_in_executor(None, handle, project, msg)
                q.put_nowait({"type": "reply", "id": msg.get("id"), "result": r})
            except Exception as e:  # noqa: BLE001
                q.put_nowait({"type": "reply", "id": msg.get("id"), **_error(e)})
        try:
            async for m in ws:
                if m.type != WSMsgType.TEXT:
                    continue
                try:
                    msg = json.loads(m.data)
                    if msg.get("kind") in ("compute", "glottis_wave", "score_sound", "score_tract", "score_curves",
                                           "talk_view", "open_talk_score", "compare_view", "compare_sound", "export_wav",
                                           "anatomy_keep", "anatomy_file", "jvs", "estimate_source",
                                           "estimate_features", "estimate_flow"):
                        # off the event loop: a synthesis may hold VTL for a second
                        tasks.add(t := asyncio.create_task(compute_reply(msg)))
                        t.add_done_callback(tasks.discard)
                        continue
                    reply = {"type": "reply", "id": msg.get("id"), "result": handle(project, msg)}
                except Exception as e:  # noqa: BLE001
                    reply = {"type": "reply", "id": msg.get("id") if isinstance(msg, dict) else None,
                             **_error(e)}
                    if not isinstance(e, (KeyError, ValueError, TypeError)):
                        traceback.print_exc()
                q.put_nowait(reply)  # after the events this request caused
        finally:
            clients.discard(q)
            task.cancel()
        return ws

    app.router.add_get("/api/project", get_project)
    for kind in ("op", "drag_end", "undo", "redo", "save", "open_score", "compute", "glottis_wave",
                 "score_sound", "score_tract", "score_curves", "open_talk", "open_talk_score", "talk_view",
                 "open_compare", "compare_view", "compare_sound", "export_wav", "estimators", "jvs",
                 "estimate_source", "estimate_features", "estimate_run", "estimate_check", "estimate_apply",
                 "estimate_flow",
                 "estimate_job"):
        app.router.add_post(f"/api/{kind}", route(kind))
    app.router.add_post("/api/sustained", sustained)

    async def score_wav(request: web.Request) -> web.Response:
        data = SCORE.wav(request.query.get("key", ""))
        if data is None:
            return web.json_response({"error": "no such sound (synthesize it first)"}, status=404)
        return web.Response(body=data, content_type="audio/wav")
    app.router.add_get("/api/score_wav", score_wav)
    app.router.add_get("/ws", ws_handler)

    # The built screen (`npm run build` in app/web). In development Vite serves
    # it instead and forwards /api and /ws here.
    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if (dist / "index.html").exists():
        async def index(request: web.Request) -> web.FileResponse:
            return web.FileResponse(dist / "index.html")
        app.router.add_get("/", index)
        app.router.add_static("/assets", dist / "assets")
    return app


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=f"{APP_NAME}: local server")
    ap.add_argument("--speaker", action="append", default=[], metavar="[ID=]PATH",
                    help="open a .speaker file (repeatable)")
    ap.add_argument("--score", metavar="PATH", help="open a gestural score (.ges)")
    ap.add_argument("--talk", metavar="PATH", help="open sentences to speak (.talk.json); without, a new one")
    ap.add_argument("--compare", metavar="PATH",
                    help="open a compare (.compare.json); without, a new one with the open speakers")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args(argv)
    project = Project()
    for s in a.speaker:
        sid, _, path = s.rpartition("=")
        print("opened", project.open_speaker(Path(path), sid or None))
    if a.score:
        print("opened", project.open_score(Path(a.score)))
    if a.talk:
        print("opened", project.open_talk(Path(a.talk)))
    else:
        project.new_talk(SAMPLE_SENTENCE)
    if a.compare:
        print("opened", project.open_compare(Path(a.compare)))
    else:
        project.new_compare()
    web.run_app(make_app(project), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
