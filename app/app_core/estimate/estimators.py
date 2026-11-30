"""The estimators of T1.

| id          | reads                    | writes                                         | kind            |
|-------------|--------------------------|------------------------------------------------|-----------------|
| `prosody`   | f0, segments             | the sentence's settings.mean, lengths, pitch   | static, series  |
| `register`  | f0, flow (+ segments)    | nothing (chest / falsetto labels, view only;   | labels          |
|             |                          | frames with 2 F0 > 0.8 F1 masked: unreliable)  |                 |
| `glottis_l2`| f0, flow                 | the speaker's glottis (c, b, L): disabled stub | static          |
"""

from __future__ import annotations

import copy

import numpy as np

from .. import speak
from . import ESTIMATORS, Estimator, Run, register  # noqa: F401
from . import features as F
from . import iaif


def _index_at(segments, t: float) -> int:
    for i, s in enumerate(segments):
        if s.t0 - 1e-9 <= t < s.t0 + s.duration:
            return i
    return len(segments) - 1


def _address(target: dict, what: str) -> str:
    return f"talk:{target['talk']}/sentence:{target['sentence']}/{what}"


def _frames(track: np.ndarray, a: float, b: float) -> np.ndarray:
    t = np.arange(len(track)) * F.STEP
    return track[(t >= a) & (t < b)]


# ---------------------------------------------------------------------------
# prosody: F0 points and mora lengths -> the Speak clip's input layer


def prosody_run(r: Run) -> dict:
    seg, f0 = r.features["segments"], r.features["f0"]
    s, tgt = r.sentence, r.target
    keys = [f"{i}:{n}" for i, n in enumerate(seg["names"])]
    lengths = {k: round(b - a, 6) for k, a, b in zip(keys, seg["t0"], seg["t1"])}
    spread = {k: round(float(u), 4) for k, u in zip(keys, seg["spread"])}
    voiced = f0[f0 > 0]
    lo, hi = speak.SETTING_RANGES["mean"]
    mean = round(float(np.clip(np.exp(np.mean(np.log(voiced))), lo, hi)), 1) if voiced.size else None
    mean_unc = round(float(np.subtract(*np.percentile(voiced, [75, 25])) / 2), 1) if voiced.size else None

    new = copy.deepcopy(s)
    new["lengths"], new["pitch"] = lengths, {}
    new["settings"] = speak.settings_of(s) | ({"mean": mean} if mean is not None else {})
    inter = speak.intermediate(new)
    moras = [u for u in inter.units if isinstance(u, speak.Mora)]
    pitch, pitch_unc, points = {}, {}, []
    for k, t in inter.points:
        i = _index_at(inter.segments, t)
        a, b = inter.segments[i].t0, inter.segments[i].t0 + inter.segments[i].duration
        sel = _frames(f0, a, b)
        sel = sel[sel > 0]
        if not sel.size:  # devoiced, or the F0 lost
            continue
        med = float(np.median(sel))
        base = float(np.asarray(inter.base_f0(np.array([t])))[0])
        key = f"{k}:{speak.mora_key(moras[k])}"
        pitch[key] = round(12 * np.log2(med / base), 3)
        q = 12 * np.log2(np.percentile(sel, [75, 25]) / med)
        pitch_unc[key] = round(float(q[0] - q[1]) / 2, 3)
        points.append([k, round(t, 4), round(med, 2), round(base, 2)])

    now = speak.intermediate_cached(s)
    cur_len = {f"{i}:{x.name}": round(x.duration, 6) for i, x in enumerate(now.segments)}
    cur_mean = speak.settings_of(s)["mean"]
    rows = [
        {"id": "mean", "label": "Mean F0", "doc": tgt["talk"], "address": _address(tgt, "settings.mean"),
         "kind": "static", "unit": "Hz", "current": cur_mean, "estimate": mean, "uncertainty": mean_unc,
         "applicable": mean is not None},
        {"id": "lengths", "label": "Phoneme lengths", "doc": tgt["talk"], "address": _address(tgt, "lengths"),
         "kind": "series", "unit": "s", "current": cur_len, "estimate": lengths, "uncertainty": spread,
         "applicable": True},
        {"id": "pitch", "label": "Mora pitch", "doc": tgt["talk"], "address": _address(tgt, "pitch"),
         "kind": "series", "unit": "st", "current": dict(s.get("pitch") or {}), "estimate": pitch,
         "uncertainty": pitch_unc, "applicable": True, "depends": ["lengths", "mean"],
         "note": "semitones from the curve made with the estimated lengths and mean"},
    ]
    view = {"segments": seg, "points": points, "f0": f0.tolist(), "step": F.STEP}
    return {"rows": rows, "view": view}


def prosody_preview(sentence: dict, rows: list) -> dict:
    new = copy.deepcopy(sentence)
    for r in rows:
        if r["id"] == "lengths":
            new["lengths"] = dict(r["estimate"])
        elif r["id"] == "pitch":
            new["pitch"] = dict(r["estimate"])
        elif r["id"] == "mean":
            new["settings"] = speak.settings_of(new) | {"mean": r["estimate"]}
    return new


def prosody_apply(p: dict, rows: list) -> list:
    args: dict = dict(p["target"])
    for r in rows:
        if r["id"] in ("lengths", "pitch"):
            args[r["id"]] = r["estimate"]
        elif r["id"] == "mean":
            args["settings"] = {"mean": r["estimate"]}
    return [("talk.set_input", args)]


def prosody_truth(p: dict, src, check: dict) -> dict:
    tr = src.truth
    seg = p["view"]["segments"]
    out: dict = {}
    if [n for n, _, _ in tr["segments"]] == seg["names"]:
        e = np.array(seg["t0"][1:]) - np.array([a for _, a, _ in tr["segments"]][1:])
        out["boundary_rmse_ms"] = round(float(np.sqrt(np.mean(e ** 2))) * 1000, 2) if e.size else None
        out["boundary_max_ms"] = round(float(np.max(np.abs(e))) * 1000, 2) if e.size else None
    tp = {k: t for k, t in tr["points"]}
    f0t = tr["f0"]
    e = []
    for k, _, med, _ in p["view"]["points"]:
        if k in tp:
            j = min(int(round(tp[k] / tr["f0_step"])), len(f0t) - 1)
            if f0t[j] > 0:
                e.append(12 * np.log2(med / f0t[j]))
    out["mora_f0_rmse_st"] = round(float(np.sqrt(np.mean(np.square(e)))), 3) if e else None
    if check.get("after"):
        out["resynth_f0_rmse_st"] = check["after"].get("f0_rmse_truth_st")
    return out


register(Estimator(
    id="prosody", label="Prosody",
    reads=("f0", "segments"),
    writes=[{"address": "talk:*/sentence:*/settings.mean", "kind": "static"},
            {"address": "talk:*/sentence:*/lengths", "kind": "series"},
            {"address": "talk:*/sentence:*/pitch", "kind": "series"}],
    mode="background", run=prosody_run, preview=prosody_preview, apply=prosody_apply, truth=prosody_truth,
    note="F0 points and phoneme lengths of the source, anchored to the target sentence's phonemes"))


# ---------------------------------------------------------------------------
# register: chest / falsetto labels, view only

H1H2_MID, H1H2_SCALE = 11.5, 1.25  # dB: space.chestness of tbcm-control (its TA term is not for audio)


def chestness(h1h2: np.ndarray) -> np.ndarray:
    """c in [0, 1]: 1 chest, 0 falsetto; nan where H1-H2 is."""
    return 1 / (1 + np.exp(-(H1H2_MID - np.asarray(h1h2, float)) / H1H2_SCALE))


def _per_vowel(c: np.ndarray, bad: np.ndarray, r: Run) -> list[dict]:
    seg = r.features["segments"]
    inter = speak.intermediate_cached(F.reference_sentence(r.sentence))
    moras = [u for u in inter.units if isinstance(u, speak.Mora)]
    out = []
    for k, t in inter.points:
        i = _index_at(inter.segments, t)
        a, b = seg["t0"][i], seg["t1"][i]
        v = _frames(c, a, b)
        n_bad = int(_frames(bad, a, b).sum())
        v = v[~np.isnan(v)]  # masked frames are nan in c
        base = {"mora": k, "key": speak.mora_key(moras[k]), "t0": round(a, 4), "t1": round(b, 4),
                "frames": int(v.size), "unreliable": n_bad}
        if not v.size:  # nothing reliable (or unvoiced): unknown
            if n_bad:
                out.append(base | {"c": None, "label": "unknown", "spread": None})
            continue
        med = float(np.median(v))
        out.append(base | {"c": round(med, 3), "label": "chest" if med >= 0.5 else "falsetto",
                           "spread": round(float(np.subtract(*np.percentile(v, [75, 25]))) / 2, 3)})
    return out


def register_run(r: Run) -> dict:
    fl = r.features["flow"]
    h, bad = fl["h1h2"], np.asarray(fl["unreliable"], bool)
    c = chestness(h)
    c[bad] = np.nan  # the inverse filter fails there: no c (shown as unreliable, not falsetto)
    ok = ~np.isnan(c)
    state = np.where(bad, "unreliable", np.where(ok, "ok", "unvoiced"))
    view = {"c": [None if np.isnan(x) else round(float(x), 3) for x in c],
            "h1h2": [None if np.isnan(x) else round(float(x), 2) for x in h],
            "f1": [None if np.isnan(x) else round(float(x), 1) for x in fl["f1"]],
            "state": state.tolist(), "step": F.STEP,
            # drawn on the timeline: a frame track, hollow where its state is "unreliable"
            "tracks": [{"id": "c", "label": "c", "min": 0, "max": 1, "mid": 0.5, "state": "state"}],
            "mask": f"unreliable where 2 F0 > {iaif.MASK_RATIO} F1 (F1 from the frame's LPC)"}
    summary = {"voiced_frames": int(ok.sum() + bad.sum()), "reliable_frames": int(ok.sum()),
               "unreliable_frames": int(bad.sum()),
               "chest_share": round(float(np.mean(c[ok] >= 0.5)), 3) if ok.any() else None,
               "median_c": round(float(np.median(c[ok])), 3) if ok.any() else None}
    vowels = _per_vowel(c, bad, r) if r.sentence is not None and "segments" in r.features else None
    row = {"id": "register", "label": "Chest / falsetto", "doc": None, "address": None, "kind": "labels",
           "unit": "c", "current": None, "applicable": False,
           "estimate": vowels if vowels is not None else summary,
           "uncertainty": [v["spread"] for v in vowels] if vowels is not None else None,
           "note": "c = sigmoid((11.5 dB - flow H1-H2) / 1.25 dB) per reliable voiced frame (not where "
                   "2 F0 > 0.8 F1); per vowel the median of those, unknown when there are none"}
    view["summary"] = summary
    if "segments" in r.features:
        view["segments"] = r.features["segments"]
    return {"rows": [row], "view": view}


def register_truth(p: dict, src, check: dict) -> dict:
    tr = src.truth
    f0 = F.f0(src)
    ct = chestness(iaif.h1h2_of_flow(tr["flow"], tr["flow_rate"], f0, F.STEP))
    ce = np.array([np.nan if v is None else v for v in p["view"]["c"]], float)
    n = min(len(ct), len(ce))
    ok = ~np.isnan(ct[:n]) & ~np.isnan(ce[:n])
    out = {"frames": int(ok.sum()),
           "c_mae": round(float(np.mean(np.abs(ct[:n][ok] - ce[:n][ok]))), 3) if ok.any() else None,
           "label_agreement": round(float(np.mean((ct[:n][ok] >= .5) == (ce[:n][ok] >= .5))), 3) if ok.any() else None}
    est = p["rows"][0]["estimate"]
    if isinstance(est, list):
        e = []
        for v in est:
            if v["c"] is None:
                continue
            w = _frames(ct, v["t0"], v["t1"])
            w = w[~np.isnan(w)]
            if w.size:
                e.append(abs(float(np.median(w)) - v["c"]))
        out["vowel_c_mae"] = round(float(np.mean(e)), 3) if e else None
    return out


register(Estimator(
    id="register", label="Chest / falsetto",
    reads=("f0", "flow"), optional=("segments",),
    writes=[{"address": None, "kind": "labels"}],
    mode="background", run=register_run, truth=register_truth, needs_target=False,
    note="labels per voiced frame from the inverse-filtered flow; per vowel with a target sentence"))


# ---------------------------------------------------------------------------
# glottis: waits for the high-level coordinates

register(Estimator(
    id="glottis_l2", label="Glottis (c, b, L)",
    reads=("f0", "flow"),
    writes=[{"address": "speaker:*/glottis.high_level", "kind": "static"}],
    mode="background", needs_target=False, enabled=False,
    why="waits for the glottis's high-level coordinates (c, b, L)"))
