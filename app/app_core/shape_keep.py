"""Keeping the vocal tract shapes when the anatomy changes (the vocal tract workspace).

The anatomy operations (`anatomy.set_params`, `anatomy.set_scale`, `anatomy.from_age`)
leave the shapes as they are. This module plans new shapes for the edited anatomy,
from the shapes as last saved, in one of three ways:

- "vtl": VTL's adaptation (AnatomyParams::adaptArticulation, as VTL's GUI does to its
  shape list), from the saved anatomy to the edited one: the shape is taken back to
  VTL's reference vocal tract under the saved 13 parameters, and forward under the
  edited ones.
- "similar": the length parameters (HY JX LD TCX TCY TTX TTY TBX TBY TRX TRY) times
  the size k, then what absolute areas disturb is put back (experiments/tract-size,
  build.py): fricatives and stops whose margin fell are fitted again (least tongue
  movement, same place, same margin), ll-labial-fricative gets the saved lip area
  back, and the taps' side gap grows with k^2.
- "formants": "similar", then each vowel follows so that F1-F3 keep their ratios
  (a common ratio r free: the median ratio after "similar"); after
  experiments/anatomy-compensation, one vowel at a time.

And it measures what an anatomy does to the shapes ("as_is": the shapes as they are
now): vowels F1-F3, consonants the closure, its place and margin (the fraction of the
way back to the vowel before the constriction opens; consonant-articulation/shapelib).
Each against the saved speaker (saved anatomy, saved shapes).

The measurements and fits call VTL many times (a tube about 10 ms): they run in a pool
of processes with VTLs of their own.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .anatomy import LENGTH_PARAMS, saved_all, scale_of
from .ops import Context, operator
from .speaker import Speaker

MODES = ("as_is", "vtl", "similar", "formants")
TARGETS = ("all", "vowels", "consonants")
FRIC_OPEN, STOP_OPEN = 0.17, 1e-3  # cm^2: above this a constriction counts as opened
TOL = 0.03
TONGUE = ["TCX", "TCY", "TTX", "TTY", "TBX", "TBY"]
VOWEL_FREE = ["TCX", "TCY", "TTX", "TTY", "TBX", "TBY", "JA", "LP", "LD"]
MIN_AREA = 0.12  # cm^2, the vowels' least area while they follow

# consonant-articulation/build.py: what each consonant asks for (place per context, margin).
SPEC = {
    "tt-alveolar-fricative": dict(kind="fric", margin=.22, halfspan=(.05, .05)),
    "tt-alveolopalatal-fricative": dict(kind="fric", margin=.22, halfspan=(.06, .05)),
    "tb-palatal-fricative": dict(kind="fric", margin=.12, halfspan=(.08, .06), weight=3.0),
    "tt-alveolar-closure": dict(kind="stop", margin=.30, halfspan=(.05, .06)),
    "tt-postalveolar-closure": dict(kind="stop", margin=.28, halfspan=(.06, .06)),
    "tb-velar-closure": dict(kind="stop", margin=.43, halfspan=(.10, .11), lo_front=.15,
                             weight=dict(i=1.0), channel=dict(i=.25)),
    "ll-labial-closure": dict(kind="stop", margin=.52),
}
LIP_FRICATIVE = "ll-labial-fricative"
CONTEXTS = "aiu"


def is_vowel(name: str) -> bool:
    return "-" not in name and "(" not in name


def consonant_of(name: str) -> tuple[str, str] | None:
    """("tt-alveolar-fricative", "a") of "tt-alveolar-fricative(a)" when SPEC has it."""
    if not name.endswith(")") or "(" not in name:
        return None
    base, ctx = name[:-1].split("(", 1)
    return (base, ctx) if base in SPEC and ctx in CONTEXTS else None


# ---------------------------------------------------------------------------
# In the worker processes: a VTL of their own, speakers by file

_SPEAKERS: dict[str, tuple[float, Speaker]] = {}


def _speaker(path: str) -> Speaker:
    m = os.path.getmtime(path)
    if path not in _SPEAKERS or _SPEAKERS[path][0] != m:
        _SPEAKERS[path] = (m, Speaker.load(path))
    return _SPEAKERS[path][1]


class Probe:
    """Area functions and formants of shapes of one speaker (shapelib's helpers)."""

    def __init__(self, path: str):
        from .vtl import backend
        self.b = backend()
        self.sp = _speaker(path)
        self.names = self.sp.tract_param_names
        info = self.b.tract_param_info(self.sp)
        self.lo, self.hi = np.asarray(info["min"]), np.asarray(info["max"])

    def index(self, *names):
        return [self.names.index(n) for n in names]

    def profile(self, x):
        x = np.array(x, float)
        vo = self.names.index("VO")
        x[vo] = min(0.0, x[vo])
        t = self.b.tube(self.sp, x)
        p = t.position_cm
        return p / p[-1], t.area_cm2, float(p[-1])

    def describe(self, x):
        r, a, L = self.profile(x)
        keep = np.flatnonzero(r > .45)
        k = keep[np.argmin(a[keep])]
        return dict(area=float(a[k]), rel=float(r[k]), length=L)

    def margin(self, x, v, rel, threshold, width=.07, step=.02):
        x, v = np.asarray(x, float), np.asarray(v, float)
        for t in np.arange(0, 1.0001, step):
            r, a, _ = self.profile(x + t * (v - x))
            if a[abs(r - rel) < width].min() > threshold:
                return float(t)
        return 1.0

    def formants(self, x):
        return self.b.formants(self.sp, np.asarray(x, float), count=3)

    def fit(self, x, v, rel, area, m, free=TONGUE, lo_front=.3, channel=None, halfspan=(.06, .06),
            stop=False, iterations=45, weight=6.0, seeds=2, rmax=.94):
        """shapelib.fit: least change so that after moving m back to the vowel v the
        section at rel has `area` (with a smaller budget)."""
        x, v = np.asarray(x, float), np.asarray(v, float)
        idx = self.index(*free)
        span = (self.hi - self.lo)[idx]
        z0 = np.clip((x[idx] - self.lo[idx]) / span, 0, 1)
        tol = .4 if stop else .15

        def full(z):
            y = x.copy()
            y[idx] = self.lo[idx] + z * span
            return y

        def cost(z):
            y = full(z)
            r, a, _ = self.profile(y + m * (v - y))
            near = np.abs(r - rel) < .025
            at = min(np.interp(rel, r, a), a[near].min() if near.any() else 9)
            c = (np.log(max(at, 2e-3) / area) / tol) ** 2
            out = (r > .45) & (np.abs(r - rel) > .05) & (r < .94)
            c += 2 * (max(0, area * 1.3 - a[out].min()) / area) ** 2
            r, a, _ = self.profile(y)
            bad = (r > .45) & (r < .94) & ((r < rel - halfspan[0]) | (r > rel + halfspan[1]))
            c += np.sum((np.maximum(0, (area if stop else .2) * 1.2 - a[bad]) / max(area, .05)) ** 2) * .5
            f = (r > rel + halfspan[1] + .02) & (r < rmax)
            if f.any() and lo_front:
                c += (max(0, lo_front - a[f].min()) / .1) ** 2
            if channel and f.any():
                c += np.sum((np.maximum(0, channel - a[f]) / .06) ** 2) * .3
            return c + weight * np.sum((z - z0) ** 2) / .02

        best_all, c_all = z0, np.inf
        for s in range(seeds):
            rng = np.random.default_rng(s)
            best, cb, sig = z0.copy(), cost(z0), .08
            for _ in range(iterations):
                cand = np.clip(best + sig * rng.standard_normal((12, len(idx))) * (rng.random((12, len(idx))) < .6), 0, 1)
                cs = [cost(c) for c in cand]
                k = int(np.argmin(cs))
                if cs[k] < cb:
                    best, cb, sig = cand[k], cs[k], sig * 1.15
                else:
                    sig *= .85
                if sig < .002:
                    break
            if cb < c_all:
                best_all, c_all = best, cb
        return full(best_all)


def _threshold(kind: str) -> float:
    return STOP_OPEN if kind == "stop" else FRIC_OPEN


def w_consonant(path: str, name: str, x, v) -> dict:
    """Closure, place and margin of a consonant shape x with its context vowel v."""
    pr = Probe(path)
    base, _ = consonant_of(name)
    thr = _threshold(SPEC[base]["kind"])
    d = pr.describe(x)
    return dict(area=d["area"], rel=d["rel"], closed=d["area"] <= thr,
                margin=pr.margin(x, v, d["rel"], thr))


def w_lips(path: str, x) -> float:
    r, a, _ = Probe(path).profile(x)
    return float(a[r > .93].min())


def w_vowel(path: str, x) -> list[float]:
    return Probe(path).formants(x)


def w_refit(path: str, name: str, x, v, rel, m) -> dict:
    """tract-size/build.py `job`: the consonant fitted back to place rel and margin m."""
    pr = Probe(path)
    base, ctx = consonant_of(name)
    s = SPEC[base]
    thr = _threshold(s["kind"])
    x, v = np.asarray(x, float), np.asarray(v, float)
    m0 = pr.margin(x, v, pr.describe(x)["rel"], thr)
    if m0 >= m - TOL:
        return dict(y=x.tolist(), margin=[m, m0, m0], moved=0.0)
    t2, t3 = pr.index("TS2", "TS3")

    def fit(goal):
        if s["kind"] == "fric":
            y, w = x.copy(), v.copy()
            y[t2], y[t3] = min(x[t2], .2), min(x[t3], .2)
            w[t2], w[t3] = y[t2], y[t3]
            y = pr.fit(y, w, rel, .15, goal, halfspan=s["halfspan"], weight=s.get("weight", 6.0))
            y[t2], y[t3] = x[t2], x[t3]
            return y
        wt = s.get("weight", 6.0)
        return pr.fit(x, v, rel, .03, goal, stop=True, halfspan=s.get("halfspan", (.06, .06)),
                      weight=wt.get(ctx, 6.0) if isinstance(wt, dict) else wt,
                      channel=s.get("channel", {}).get(ctx), lo_front=s.get("lo_front", .3))
    best = None
    for goal in (m, m + .06):
        y = fit(goal)
        my = pr.margin(y, v, pr.describe(y)["rel"], thr)
        bad = max(0, m - TOL - my) / .05 + abs(pr.describe(y)["rel"] - rel) / .03
        if best is None or bad < best[0]:
            best = bad, y, my
        if bad < .5 and my >= m - TOL:
            break
    _, y, my = best
    if my < m0 + TOL or abs(pr.describe(y)["rel"] - rel) > .03:
        return dict(y=x.tolist(), margin=[m, m0, m0], moved=0.0, failed=True)
    for t in np.arange(.1, 1, .1):  # only as far toward the fit as the margin needs
        q = x + t * (y - x)
        d = pr.describe(q)
        if pr.margin(q, v, d["rel"], thr) >= m and abs(d["rel"] - rel) <= .03:
            y, my = q, pr.margin(q, v, d["rel"], thr)
            break
    tongue = pr.index(*TONGUE)
    return dict(y=y.tolist(), margin=[m, m0, my], moved=float(np.max(np.abs(y[tongue] - x[tongue]))) * 10)


def w_lip_area(path: str, x, area: float) -> list[float]:
    """ll-labial-fricative with the lips (LD) set so that their least area is `area`."""
    pr = Probe(path)
    x = np.array(x, float)
    ld = pr.names.index("LD")
    a, b = -.3, .8
    for _ in range(24):
        x[ld] = (a + b) / 2
        r, ar, _ = pr.profile(x)
        a, b = (x[ld], b) if ar[r > .93].min() < area else (a, x[ld])
    return x.tolist()


def w_vowel_fit(path: str, x, target, iterations: int = 8) -> dict:
    """The vowel moved (VOWEL_FREE, least change) so that F1-F3 are `target`: Gauss-Newton
    on log F with a finite-difference Jacobian; the oral areas stay above MIN_AREA."""
    pr = Probe(path)
    x = np.asarray(x, float)
    idx = pr.index(*VOWEL_FREE)
    span = (pr.hi - pr.lo)[idx]
    goal = np.log(np.asarray(target, float))
    lam = 0.05

    def at(z):
        y = x.copy()
        y[idx] = np.clip(x[idx] + z * span, pr.lo[idx], pr.hi[idx])
        return y

    def resid(z):
        f = pr.formants(at(z))
        if len(f) < 3:
            return None
        r, a, _ = pr.profile(at(z))
        pen = max(0.0, MIN_AREA - float(a[(r > .05) & (r < .97)].min())) / MIN_AREA
        return np.concatenate([np.log(f) - goal, lam * z, [pen]])

    z = np.zeros(len(idx))
    e = resid(z)
    if e is None:
        return dict(y=x.tolist(), ok=False)
    for _ in range(iterations):
        J = np.empty((len(e), len(z)))
        for j in range(len(z)):
            dz = np.zeros(len(z))
            dz[j] = 0.01
            ej = resid(z + dz)
            if ej is None:
                ej = e
            J[:, j] = (ej - e) / 0.01
        if not (np.all(np.isfinite(J)) and np.all(np.isfinite(e))):
            break
        J = np.clip(J, -1e3, 1e3)  # a formant that jumps to another peak
        step = np.linalg.lstsq(J.T @ J + 1e-3 * np.eye(len(z)), -J.T @ e, rcond=None)[0]
        step = np.clip(step, -.1, .1)
        for s in (1.0, .5, .25):
            en = resid(z + s * step)
            if en is not None and en @ en < e @ e:
                z, e = z + s * step, en
                break
        else:
            break
    f = pr.formants(at(z))
    return dict(y=at(z).tolist(), ok=bool(np.max(np.abs(np.log(f) - goal)) < .02) if len(f) >= 3 else False)


# ---------------------------------------------------------------------------
# In the server: plans and their effect

_POOL: ProcessPoolExecutor | None = None
_POOL_LOCK = threading.Lock()


def pool() -> ProcessPoolExecutor:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            import multiprocessing
            _POOL = ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 2),
                                        mp_context=multiprocessing.get_context("spawn"))
        return _POOL


_TMP = tempfile.TemporaryDirectory(prefix="vtl-keep-")


def _file(sp: Speaker) -> str:
    text = sp.text()
    f = Path(_TMP.name) / (hashlib.sha256(text.encode()).hexdigest()[:24] + ".speaker")
    if not f.exists():
        f.write_text(text, encoding="utf-8", newline="")
    return str(f)


def _adapt(b, a_old, a_new, x) -> np.ndarray:
    """x moved from the anatomy of the 13 values a_old to that of a_new (through VTL's
    reference tract: invert adaptArticulation under a_old by Newton steps)."""
    x = np.asarray(x, float)
    z = x.copy()
    for _ in range(4):
        g = b.adapt_shape(a_old, z)
        J = np.empty((len(z), len(z)))
        for j in range(len(z)):
            d = np.zeros(len(z))
            d[j] = 1e-4
            J[:, j] = (b.adapt_shape(a_old, z + d) - g) / 1e-4
        z = z + np.linalg.lstsq(J, x - g, rcond=None)[0]
    return b.adapt_shape(a_new, z)


def _targets(names: list[str], target: str, selected: list[str] | None = None) -> list[str]:
    if selected:
        return [n for n in names if n in selected]
    if target == "vowels":
        return [n for n in names if is_vowel(n)]
    if target == "consonants":
        return [n for n in names if not is_vowel(n)]
    return list(names)


_CACHE: dict[str, dict] = {}


def plan(project, speaker_id: str, mode: str, target: str = "all", selected: list[str] | None = None) -> dict:
    """New shapes for the edited anatomy and their effect (see the module text).
    {"mode", "scale", "shapes": {name: values} (those that change), "vowels": [...],
     "consonants": [...], "edited_shapes": [names whose saved values are replaced]}."""
    from .vtl import backend
    if mode not in MODES:
        raise ValueError(f"mode is one of {MODES}")
    if target not in TARGETS:
        raise ValueError(f"target is one of {TARGETS}")
    now = project.speakers[speaker_id]
    saved = saved_all(project, speaker_id)
    key = hashlib.sha256("\0".join([now.text(), saved.text(), mode, target, ",".join(selected or [])]).encode()).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    b = backend()
    names = list(now.tract_shapes)
    pnames = now.tract_param_names
    x_saved = {n: np.array(saved.tract_shape(n)) for n in names if n in saved.tract_shapes}
    x_now = {n: np.array(now.tract_shape(n)) for n in names}
    k = scale_of(now, saved)
    goal = _targets(names, target, selected)
    new = dict(x_now)
    log: dict[str, dict] = {}
    f_now, f_saved = _file(now), _file(saved)
    ex = pool()

    if mode == "vtl":
        from .anatomy import params as aparams
        a_old, a_new = aparams(saved)["values"], aparams(now)["values"]
        for n in goal:
            if n in x_saved:
                new[n] = _adapt(b, a_old, a_new, x_saved[n])
    elif mode in ("similar", "formants"):
        lens = [pnames.index(p) for p in LENGTH_PARAMS]
        for n in goal:
            if n in x_saved:
                y = x_saved[n].copy()
                y[lens] *= k
                if n.startswith("tt-tap-"):
                    t3 = pnames.index("TS3")
                    y[t3] = -.2 + k * k * (y[t3] + .2)
                new[n] = y
        # the consonants whose margin fell: fitted back to the saved place and margin
        work = []
        for n in goal:
            c = consonant_of(n)
            if c and c[1] in x_saved and n in x_saved:
                work.append(n)
        before = {n: ex.submit(w_consonant, f_saved, n, x_saved[n].tolist(), x_saved[consonant_of(n)[1]].tolist())
                  for n in work}
        fits = {}
        for n in work:
            base, ctx = consonant_of(n)
            d = before[n].result()
            m = min(d["margin"], SPEC[base]["margin"])
            v = new.get(ctx, x_now[ctx])
            fits[n] = ex.submit(w_refit, f_now, n, new[n].tolist(), np.asarray(v).tolist(), d["rel"], m)
        for c in CONTEXTS:
            n = f"{LIP_FRICATIVE}({c})"
            if n in goal and n in x_saved:
                area = ex.submit(w_lips, f_saved, x_saved[n].tolist()).result()
                fits[n] = ex.submit(w_lip_area, f_now, new[n].tolist(), area)
        for n, fu in fits.items():
            r = fu.result()
            if isinstance(r, list):
                new[n] = np.array(r)
                log[n] = {"lips_fit": True}
            else:
                new[n] = np.array(r["y"])
                log[n] = {"refit_mm": round(r["moved"], 2), "failed": bool(r.get("failed"))}
        if mode == "formants":
            vowels = [n for n in goal if is_vowel(n) and n in x_saved]
            fs = {n: ex.submit(w_vowel, f_saved, x_saved[n].tolist()) for n in vowels}
            fn = {n: ex.submit(w_vowel, f_now, new[n].tolist()) for n in vowels}
            ratios = []
            for n in vowels:
                a, c = fs[n].result(), fn[n].result()
                if len(a) >= 3 and len(c) >= 3:
                    ratios += [c[i] / a[i] for i in range(3)]
            r = float(np.median(ratios)) if ratios else 1.0
            fit = {n: ex.submit(w_vowel_fit, f_now, new[n].tolist(), [r * f for f in fs[n].result()[:3]])
                   for n in vowels if len(fs[n].result()) >= 3}
            for n, fu in fit.items():
                o = fu.result()
                new[n] = np.array(o["y"])
                log[n] = {"formants": o["ok"]}

    changed = {n: new[n].tolist() for n in names if not np.allclose(new[n], x_now[n], atol=5e-5)}
    out = {"mode": mode, "target": target, "scale": k, "shapes": changed, "log": log,
           "edited_shapes": sorted({a[1] for a in project.edited(speaker_id) if a[0] == "tract_shape"} & set(goal))
           if mode != "as_is" else []}
    out |= effect(now, saved, new, x_saved, f_now, f_saved, mode=mode, log=log)
    _CACHE[key] = out
    while len(_CACHE) > 16:
        _CACHE.pop(next(iter(_CACHE)))
    return out


def effect(now: Speaker, saved: Speaker, new: dict, x_saved: dict, f_now: str, f_saved: str,
           mode: str = "as_is", log: dict | None = None) -> dict:
    """Vowel formants and consonant closures, saved -> after (the edited anatomy with
    the shapes `new`). ok: "kept" | "off" (beyond the tolerance) | "lost"."""
    ex = pool()
    if mode == "as_is":
        pass
    log = log or {}
    vowels = [n for n in new if is_vowel(n) and n in x_saved]
    fa = {n: ex.submit(w_vowel, f_saved, x_saved[n].tolist()) for n in vowels}
    fb = {n: ex.submit(w_vowel, f_now, np.asarray(new[n]).tolist()) for n in vowels}
    vrows = []
    ratios = []
    for n in vowels:
        a, b = fa[n].result(), fb[n].result()
        vrows.append({"name": n, "before": a, "after": b})
        if len(a) >= 3 and len(b) >= 3:
            ratios += [b[i] / a[i] for i in range(3)]
    common = float(np.median(ratios)) if ratios else 1.0
    for row in vrows:
        a, b = row["before"], row["after"]
        if len(a) < 3 or len(b) < 3:
            row["ok"] = "lost"
            continue
        q = [b[i] / a[i] / common for i in range(3)]
        row["ratio"] = float(np.exp(np.mean(np.log([b[i] / a[i] for i in range(3)]))))
        row["ok"] = "kept" if max(abs(x - 1) for x in q) <= .02 else "off"
    cons = [n for n in new if consonant_of(n) and n in x_saved and consonant_of(n)[1] in new]
    ca = {n: ex.submit(w_consonant, f_saved, n, x_saved[n].tolist(), x_saved[consonant_of(n)[1]].tolist()) for n in cons}
    cb = {n: ex.submit(w_consonant, f_now, n, np.asarray(new[n]).tolist(),
                       np.asarray(new[consonant_of(n)[1]]).tolist()) for n in cons}
    crows = []
    for n in cons:
        a, b = ca[n].result(), cb[n].result()
        if a["closed"] and not b["closed"]:
            ok = "lost"
        elif b["margin"] < min(a["margin"], SPEC[consonant_of(n)[0]]["margin"]) - TOL or abs(a["rel"] - b["rel"]) > .03:
            ok = "off"
        else:
            ok = "kept"
        crows.append({"name": n, "before": a, "after": b, "ok": ok} | log.get(n, {}))
    for c in CONTEXTS:
        n = f"{LIP_FRICATIVE}({c})"
        if n in new and n in x_saved:
            a = ex.submit(w_lips, f_saved, x_saved[n].tolist()).result()
            b = ex.submit(w_lips, f_now, np.asarray(new[n]).tolist()).result()
            crows.append({"name": n, "lips": [a, b], "ok": "kept" if abs(b - a) <= .02 else "off"} | log.get(n, {}))
    return {"vowels": vrows, "common_ratio": common, "consonants": crows}


@operator("anatomy.keep_shapes", "Keep the shapes")
def anatomy_keep_shapes(ctx: Context, speaker: str, mode: str, target: str = "all",
                        selected: list | None = None) -> dict:
    """Write the shapes `plan` gives for the edited anatomy (one undo step)."""
    if mode == "as_is":
        return {"shapes": 0}
    p = plan(ctx.project, speaker, mode, target, selected)
    sp = ctx.speaker(speaker)
    names = sp.tract_param_names
    for shape, values in p["shapes"].items():
        cur = sp.tract_shape(shape)
        for n, a, v in zip(names, cur, values):
            if abs(a - v) > 5e-5:
                ctx.set(speaker, ("tract_shape", shape, n), float(v))
    return {"shapes": len(p["shapes"])}
