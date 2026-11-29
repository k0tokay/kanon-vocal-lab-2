"""The speaker's anatomy through the 13 parameters of VTL's GUI (`AnatomyParams`).

VTL builds an anatomy from the 13 parameters by stretching its reference
speaker (`setFor`). That anatomy is not the speaker's own: the speakers here
were made otherwise (scaled as a whole, edited by hand), and building theirs
from their own 13 values changes almost every value of the file.

So a change of the parameters is applied as a difference:

    file' = file + (anatomy(new values) - anatomy(old values))

Values that do not depend on the changed parameters stay as written, byte for
byte, and the parameters read back from the result are the new values (VTL's
reading, `getFrom`, is affine in the file's values). The shapes are not
adapted: they keep their values.

Addresses written: ("anatomy", element..., attribute) and
("tract_param", name, "min" | "max" | "neutral").
"""

from __future__ import annotations

from . import xmltree
from .ops import Context, operator
from .speaker import Speaker, format_like

# The editor's order and groups (VTL's names; README: 声道ワークスペース).
GROUPS = [
    ("mouth", ["W0", "H5", "H4", "H3"]),
    ("palate", ["H2", "D0", "W1", "W2"]),
    ("pharynx", ["H0", "A0"]),
    ("larynx", ["H1", "W4", "W3"]),
]


def _backend():
    from .vtl import backend
    return backend()


def params(sp: Speaker) -> dict:
    """{"names", "values", "min", "max"} of the speaker (lists)."""
    p = _backend().anatomy_params(sp)
    return {k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in p.items()}


def _walk(e: xmltree.Element, path: tuple = ()):
    """(address, element) of every element under <anatomy>; params by name."""
    for c in e.elements():
        if c.tag == "param":
            yield ("tract_param", c.get("name")), c
        else:
            a = path + (c.tag,)
            yield ("anatomy",) + a, c
            yield from _walk(c, a)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _shift(file_text: str, a0: str, a1: str):
    """The file's value moved by a1 - a0: a number, or a list of numbers ("points")."""
    x0, x1, f = _number(a0), _number(a1), _number(file_text)
    if x0 is not None and x1 is not None and f is not None:
        return f + (x1 - x0)
    t0, t1, tf = a0.split(), a1.split(), file_text.split()
    if len(t0) != len(t1) or len(t0) != len(tf):
        return a1  # a list of another length: VTL's own
    out = []
    for p, q, r in zip(t0, t1, tf):
        out.append(format_like(r, float(r) + float(q) - float(p)) if p != q else r)
    lead = file_text[: len(file_text) - len(file_text.lstrip())]
    trail = file_text[len(file_text.rstrip()):]
    return lead + " ".join(out) + trail


def differences(sp: Speaker, old: str, new: str) -> list[tuple[tuple, object]]:
    """(address, value) of the speaker's anatomy moved by new - old (two <anatomy> texts)."""
    e0 = dict(_walk(xmltree.parse(old).root))
    out = []
    for addr, e1 in _walk(xmltree.parse(new).root):
        e = e0.get(addr)
        if e is None:
            continue
        for a in e1.attrs:
            v0, v1 = e.get(a.name), a.value
            if v0 is None or v0 == v1 or a.name in ("index", "name"):
                continue
            full = addr + (a.name,)
            try:
                cur = sp.get(full)
            except (KeyError, AttributeError):
                continue  # not in this file
            value = _shift(str(cur) if not isinstance(cur, str) else cur, v0, v1)
            out.append((full, value))
    return out


@operator("anatomy.set_params", "Set anatomy parameters")
def anatomy_set_params(ctx: Context, speaker: str, values: dict | None = None,
                       param: str | None = None, value: float | None = None) -> dict:
    """Set some of the 13 anatomy parameters (`values` = {"H0": 5.2, ...}, or one as
    `param` and `value`); the others keep theirs.
    The anatomy of the file moves by the difference VTL's `setFor` gives (see the module).
    Returns all 13 as VTL clipped them."""
    sp = ctx.speaker(speaker)
    b = _backend()
    info = b.anatomy_params(sp)
    names = info["names"]
    cur = info["values"]
    values = dict(values or {})
    if param is not None:
        values[param] = value
    new = cur.copy()
    for k, v in values.items():
        if k not in names:
            raise KeyError(f"no anatomy parameter {k!r}")
        i = names.index(k)
        new[i] = min(max(float(v), info["min"][i]), info["max"][i])
    old_xml, old_c = b.anatomy_for(sp, cur)
    new_xml, new_c = b.anatomy_for(sp, new)
    for addr, value in differences(sp, old_xml, new_xml):
        ctx.set(speaker, addr, value)
    return {n: float(cur[i] + new_c[i] - old_c[i]) for i, n in enumerate(names)}


def saved_speaker(project, speaker_id: str) -> Speaker:
    """A copy of the speaker with its anatomy as last saved (for the dotted outline)."""
    sp = project.speakers[speaker_id]
    copy = Speaker(sp.text(), sp.path)
    for addr, v in project.edited(speaker_id).items():
        if addr[0] in ("anatomy", "tract_param"):
            copy.set(addr, v)
    return copy


def anatomy_edited(project, speaker_id: str) -> bool:
    return any(a[0] in ("anatomy", "tract_param") for a in project.edited(speaker_id))


# ---------------------------------------------------------------------------
# The size as a whole (experiments/tract-size/scale.py)

# Lengths of the anatomy (element tag pattern -> attributes) and the length-valued
# tract parameters. Angles, TS1-3, VO, VS, LP, HX, the piriform fossa, the nasal
# cavity, the trachea and the glottis are not lengths of the scaling.
LENGTHS = {
    r"p\d": ["x", "z", "teeth_height", "top_teeth_width", "bottom_teeth_width", "palate_height", "jaw_height"],
    "jaw": ["fulcrum_x", "fulcrum_y", "rest_pos_x", "rest_pos_y", "tooth_root_length"],
    "lips": ["width"], "tip": ["radius"], "body": ["radius_x", "radius_y"], "root": ["trx_intercept", "try_intercept"],
    "tonsil": ["length", "height"], "velum": ["uvula_width", "uvula_height", "uvula_depth"],
    "low|mid|high|narrow|wide": ["points"],
    "pharynx": ["fulcrum_x", "fulcrum_y", "top_rib_y", "upper_depth", "lower_depth", "back_side_width"],
    "larynx": ["upper_depth", "lower_depth", "epiglottis_width", "epiglottis_height", "epiglottis_depth"],
}
LENGTH_PARAMS = ["HY", "JX", "LD", "TCX", "TCY", "TTX", "TTY", "TBX", "TBY", "TRX", "TRY"]
LIP_OFFSET = 0.4  # VocalTract::calcLips uses width - 0.4 as a radius
SCALE_RANGE = (0.7, 1.5)


def length_addresses(sp: Speaker) -> list[tuple]:
    """The addresses the scaling multiplies: anatomy lengths, then the length
    parameters' min, max and neutral."""
    import re
    out = []
    for addr, e in _walk(sp.anatomy):
        if addr[0] != "anatomy":
            continue
        for pat, attrs in LENGTHS.items():
            if re.fullmatch(pat, addr[-1]):
                out += [addr + (a,) for a in attrs if e.get(a) is not None]
    out += [("tract_param", p, f) for p in LENGTH_PARAMS for f in ("min", "max", "neutral")]
    return out


def _scaled(addr: tuple, value, f: float):
    lips = addr[-2:] == ("lips", "width")
    g = (lambda v: f * (v - LIP_OFFSET) + LIP_OFFSET) if lips else (lambda v: f * v)
    if isinstance(value, str):
        toks = value.split()
        lead = value[: len(value) - len(value.lstrip())]
        trail = value[len(value.rstrip()):]
        return lead + " ".join(format_like(t, g(float(t))) for t in toks) + trail
    return g(float(value))


def scale_of(sp: Speaker, saved: Speaker) -> float:
    """The size of the speaker against the saved one: the median ratio of the
    anatomy's scalar lengths (exactly k after a scaling by k)."""
    import statistics
    r = []
    for addr in length_addresses(sp):
        if addr[0] != "anatomy" or addr[-1] == "points" or addr[-2:] == ("lips", "width"):
            continue
        try:
            a, b = float(sp.get(addr)), float(saved.get(addr))
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
        if abs(b) > 0.05:
            r.append(a / b)
    return statistics.median(r) if r else 1.0


@operator("anatomy.set_scale", "Set the size")
def anatomy_set_scale(ctx: Context, speaker: str, value: float) -> dict:
    """The size as a whole against the saved speaker (k): every length of the anatomy
    and the length parameters' ranges times k / (the size now). The shapes keep their
    values (see `anatomy.keep_shapes`)."""
    sp = ctx.speaker(speaker)
    k = min(max(float(value), SCALE_RANGE[0]), SCALE_RANGE[1])
    now = scale_of(sp, saved_all(ctx.project, speaker))
    f = k / now
    if abs(k - 1) < 1e-6:  # back to the saved size: the saved values themselves
        saved = saved_all(ctx.project, speaker)
        for addr in length_addresses(sp):
            try:
                if sp.get(addr) != saved.get(addr):
                    ctx.set(speaker, addr, saved.get(addr))
            except (KeyError, AttributeError):
                continue
    elif abs(f - 1) > 1e-9:
        for addr in length_addresses(sp):
            try:
                v = sp.get(addr)
            except (KeyError, AttributeError):
                continue
            ctx.set(speaker, addr, _scaled(addr, v, f))
    return {"scale": k}


@operator("anatomy.from_age", "Anatomy from age and sex")
def anatomy_from_age(ctx: Context, speaker: str, years: float, male: bool = False) -> dict:
    """The 13 parameters VTL's GUI gives for the age and sex (calcFromAge), set as
    `anatomy.set_params` does (the file moves by the difference)."""
    v = _backend().anatomy_for_age(int(round(float(years) * 12)), bool(male))
    names = _backend().anatomy_params(ctx.speaker(speaker))["names"]
    return anatomy_set_params(ctx, speaker, values=dict(zip(names, map(float, v))))


def age_params(years: float, male: bool) -> list[float]:
    return _backend().anatomy_for_age(int(round(float(years) * 12)), bool(male)).tolist()


def saved_all(project, speaker_id: str) -> Speaker:
    """A copy of the speaker as last saved (anatomy and shapes)."""
    sp = project.speakers[speaker_id]
    copy = Speaker(sp.text(), sp.path)
    for addr, v in project.edited(speaker_id).items():
        if addr[0] in ("anatomy", "tract_param", "tract_shape"):
            try:
                copy.set(addr, v)
            except KeyError:
                pass
    return copy


def file_values(sp: Speaker, saved: Speaker | None = None) -> list[dict]:
    """The <anatomy> of the file, one row per element: its attributes as written
    (and as saved, when they differ)."""
    rows = []
    for addr, e in _walk(sp.anatomy):
        attrs = [(a.name, a.value) for a in e.attrs if a.name not in ("index",)]
        if not attrs:
            continue
        row = {"path": list(addr[1:]) if addr[0] == "anatomy" else ["param", addr[1]],
               "values": [[n, v] for n, v in attrs]}
        if saved is not None:
            try:
                old = {n: str(saved.get(addr + (n,))) for n, _ in attrs}
                cur = {n: str(sp.get(addr + (n,))) for n, _ in attrs}
                row["edited"] = [n for n in old if old[n] != cur[n]]
            except (KeyError, AttributeError):
                row["edited"] = []
        rows.append(row)
    return rows
